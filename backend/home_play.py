"""Persisted casual play and original virtual-pet activities in Émoi."""
import asyncio
import json
import math
import re
import secrets
import time
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

if __package__:
    from . import home_adventure as adventure, home_poker as poker
else:
    import home_adventure as adventure
    import home_poker as poker


HANDS = {"石头": "剪刀", "剪刀": "布", "布": "石头"}
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))


class NewGame(BaseModel):
    kind: str
    contact_id: str = Field(min_length=1, max_length=64)
    topic: str = Field(default="", max_length=200)
    focus: str = Field(default="observe", max_length=12)
    second_contact_id: str = Field(default="", max_length=64)
    buy_in: int = Field(default=50, ge=poker.MIN_POINTS, le=500, strict=True)
    request_id: uuid.UUID | None = None
    character_name: str = Field(default="", max_length=48)
    character_background: str = Field(default="", max_length=450)


class Move(BaseModel):
    version: int = Field(ge=1, strict=True)
    hand: str = Field(default="", max_length=8)
    cell: int | None = Field(default=None, ge=0, le=8, strict=True)
    choice: int | None = Field(default=None, ge=0, le=2, strict=True)
    bid_quantity: int | None = Field(default=None, ge=1, le=15, strict=True)
    bid_face: int | None = Field(default=None, ge=1, le=6, strict=True)
    challenge: bool = Field(default=False, strict=True)
    poker_action: str = Field(default="", max_length=12)
    action_text: str = Field(default="", max_length=220)
    approach: str = Field(default="", max_length=12)
    item: str = Field(default="", max_length=12)


class PetAction(BaseModel):
    version: int = Field(ge=1, strict=True)
    action: str
    name: str = Field(default="", max_length=32)


class PetMessage(BaseModel):
    contact_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=500)
    request_id: uuid.UUID


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_play_games (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, contact_id TEXT NOT NULL, contact_name TEXT NOT NULL,
            topic TEXT NOT NULL, data TEXT NOT NULL, version INTEGER NOT NULL, winner TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS emoi_play_recency ON emoi_play_games(updated_at DESC);
        CREATE TABLE IF NOT EXISTS emoi_play_leases (
            game_id TEXT PRIMARY KEY, token TEXT NOT NULL, expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS emoi_home_pet (
            id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL, fed_at TEXT NOT NULL, cleaned_at TEXT NOT NULL,
            affection INTEGER NOT NULL, version INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS emoi_pet_chat (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT NOT NULL UNIQUE, contact_id TEXT NOT NULL,
            text TEXT NOT NULL, reply TEXT, status TEXT NOT NULL, started_at INTEGER NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS emoi_pet_chat_contact ON emoi_pet_chat(contact_id, seq);
        CREATE TABLE IF NOT EXISTS emoi_pet_events (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, pet_name TEXT NOT NULL, created_at TEXT NOT NULL
        );
    """)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _game_view(row):
    keys = ("id", "kind", "contact_id", "contact_name", "topic", "version", "winner", "created_at", "updated_at")
    view = {key: row[key] for key in keys}
    state = json.loads(row["data"])
    state.pop("seed", None)
    if row["kind"] == "poker":
        view["data"] = poker.public(state)
    elif row["kind"] == "round" and row["winner"] is None:
        view["data"] = {"selection": state["selection"]}
    else:
        if row["kind"] == "liar_dice" and row["winner"] is None:
            state["dice"] = state["dice"][:1]
        view["data"] = state
    return view


def _dice_state(person, second):
    players = [{"name": "我"}, {"id": person["id"], "name": person["name"]}]
    if second:
        players.append({"id": second["id"], "name": second["name"]})
    return {"players": players, "dice": [[secrets.randbelow(6) + 1 for _ in range(5)] for _ in players],
            "log": [], "bid": None, "selection": "rules"}


def _dice_bid(data, seat, quantity, face):
    data["bid"] = {"seat": seat, "quantity": quantity, "face": face}
    data["log"].append({"action": "bid", **data["bid"]})


def _dice_challenge(data, seat):
    bid = data["bid"]
    actual = sum(hand.count(bid["face"]) for hand in data["dice"])
    winner, loser = (bid["seat"], seat) if actual >= bid["quantity"] else (seat, bid["seat"])
    data["reveal"] = {"challenger": seat, "winner": winner, "loser": loser, "actual": actual}
    return "owner" if winner == 0 else "contact" if loser == 0 else "draw"


def _dice_turn(data, body):
    current = data["bid"]
    if body.challenge:
        if current is None or body.bid_quantity is not None or body.bid_face is not None:
            raise HTTPException(422, "当前没有可以质疑的叫数")
        return _dice_challenge(data, 0)
    quantity, face = body.bid_quantity, body.bid_face
    total = len(data["dice"]) * 5
    if quantity is None or face is None or quantity > total or (
        current and (quantity, face) <= (current["quantity"], current["face"])
    ):
        raise HTTPException(422, "请选择比上一次更高的叫数")
    _dice_bid(data, 0, quantity, face)
    unseen = total - 5
    for seat, hand in enumerate(data["dice"][1:], start=1):
        # Each rule-based opponent considers only its own hand and public bids.
        called = data["bid"]
        missing = max(0, called["quantity"] - hand.count(called["face"]))
        likelihood = sum(math.comb(unseen, i) * 5**(unseen-i) for i in range(missing, unseen+1)) / 6**unseen
        options = [(q, f) for q in range(called["quantity"], total+1) for f in range(1,7)
                   if (q,f) > (called["quantity"], called["face"])]
        if likelihood < 0.26 or not options:
            return _dice_challenge(data, seat)
        q, f = max(options[:6], key=lambda pair: (hand.count(pair[1])-pair[0], -pair[0], -pair[1]))
        _dice_bid(data, seat, q, f)
    return None


def _board_winner(board):
    for a, b, c in LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return "owner" if board[a] == "X" else "contact"
    return "draw" if all(board) else None


def _board_move(board):
    free = [index for index, value in enumerate(board) if not value]
    for piece, winner in (("O", "contact"), ("X", "owner")):
        for index in free:
            trial = board.copy()
            trial[index] = piece
            if _board_winner(trial) == winner:
                return index
    return 4 if 4 in free else secrets.choice(free)


def _pet_view(row):
    stamp = datetime.now(timezone.utc)
    elapsed = [(stamp - datetime.fromisoformat(row[key])).total_seconds() for key in ("fed_at", "cleaned_at")]
    return {"name": row["name"], "version": row["version"], "affection": row["affection"],
            "fullness": max(0, 100 - int(elapsed[0] // 360)),
            "cleanliness": max(0, 100 - int(elapsed[1] // 1080))}


def _pet_row(db):
    return db.execute("SELECT * FROM emoi_home_pet WHERE id=1").fetchone()


def family_events(db, since, until=None):
    return [dict(row) for row in db.execute("""
        SELECT seq,action,pet_name,created_at FROM emoi_pet_events WHERE created_at>=? AND created_at<?
        ORDER BY seq DESC LIMIT 100
    """, (since, until or "9999"))]


def register(app, relay, connect, active_contact, ask, publish):
    @app.get("/emoi/workspace/play/games")
    def games(request: Request):
        relay["check_auth"](request)
        with connect() as db:
            rows = db.execute("SELECT * FROM emoi_play_games ORDER BY (kind='poker' AND winner IS NULL) DESC,updated_at DESC,rowid DESC LIMIT 100").fetchall()
        return {"games": [_game_view(row) for row in rows]}

    @app.get("/emoi/workspace/play/games/{ident}")
    def game_by_id(ident: str, request: Request):
        relay["check_auth"](request)
        with connect() as db:
            row = db.execute("SELECT * FROM emoi_play_games WHERE id=?", (ident,)).fetchone()
        if not row:
            raise HTTPException(404, "这场游戏已不可用")
        return {"game": _game_view(row)}

    @app.post("/emoi/workspace/play/games")
    async def new_game(request: Request, body: NewGame):
        relay["check_auth"](request)
        if body.kind not in ("round", "grid", "adventure", "liar_dice", "poker"):
            raise HTTPException(422, "玩法不可用")
        if body.kind == "poker":
            game = start_poker(body)
            await publish("play")
            return {"game": game}
        with connect() as db:
            person = active_contact(db, body.contact_id)
            second = None
            if body.kind == "liar_dice" and body.second_contact_id:
                if body.second_contact_id == body.contact_id:
                    raise HTTPException(422, "请为第三个座位选另一位联系人")
                second = active_contact(db, body.second_contact_id)
        topic = body.topic.strip() or ("雨后小站" if body.kind == "adventure" else "来玩一局")
        if body.kind == "round":
            hand, selection = secrets.choice(tuple(HANDS)), "random"
            if person["model_route"]:
                text = await ask(person, [
                    {"role": "system", "content": "你是 " + person["name"] + "。现在玩石头剪刀布。请只选石头、剪刀、布中的一个。你看不到对方的选择。"},
                    {"role": "user", "content": "这一局的约定：" + topic},
                ])
                match = re.fullmatch(r"(?:我选)?(石头|剪刀|布)[。！!]?", text.strip())
                if not match:
                    raise HTTPException(502, "联系人暂未选出拳型，请重试")
                hand, selection = match[1], "model"
            data = {"contact_hand": hand, "selection": selection}
        elif body.kind == "grid":
            data = {"board": [None] * 9, "selection": "rules"}
        elif body.kind == "liar_dice":
            data = _dice_state(person, second)
        else:
            if body.focus not in adventure.APPROACHES:
                raise HTTPException(422, "请选择一项专长")
            name = body.character_name.strip()
            sheet = adventure.campaign(name, body.character_background.strip()) if name else None
            scene = await adventure.narrate(ask, person, topic, body.focus, sheet=sheet)
            data = {**scene, "seed": secrets.token_hex(32), "focus": body.focus,
                    "opening": scene["story"], "turns": [], "successes": 0}
            if sheet:
                data["campaign"] = sheet
        ident, stamp = uuid.uuid4().hex, _now()
        with connect() as db:
            db.execute("INSERT INTO emoi_play_games VALUES(?,?,?,?,?,?,1,NULL,?,?)",
                       (ident, body.kind, person["id"], person["name"], topic, json.dumps(data, ensure_ascii=False), stamp, stamp))
            game = _game_view(db.execute("SELECT * FROM emoi_play_games WHERE id=?", (ident,)).fetchone())
        await publish("play")
        return {"game": game}

    def start_poker(body):
        if body.request_id is None:
            raise HTTPException(422, "缺少开桌请求编号")
        ident = body.request_id.hex
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM emoi_play_games WHERE id=?", (ident,)).fetchone()
            if existing:
                if existing["kind"] != "poker":
                    raise HTTPException(409, "开桌请求编号已使用")
                return _game_view(existing)
            person = active_contact(db, body.contact_id)
            if body.second_contact_id == person["id"]:
                raise HTTPException(422, "请为第三个座位选另一位联系人")
            second = active_contact(db, body.second_contact_id) if body.second_contact_id else None
            data, winner = poker.new_game(db, ident, person, second, body.buy_in)
            if winner:
                poker.settle(db, ident, data)
            stamp = _now()
            db.execute("INSERT INTO emoi_play_games VALUES(?,?,?,?,?,?,1,?,?,?)",
                       (ident, "poker", person["id"], person["name"], body.topic.strip() or "来玩一局",
                        json.dumps(data, ensure_ascii=False), winner, stamp, stamp))
            return _game_view(db.execute("SELECT * FROM emoi_play_games WHERE id=?", (ident,)).fetchone())

    async def adventure_move(ident, body):
        token, stamp = uuid.uuid4().hex, int(time.time())
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM emoi_play_games WHERE id=?", (ident,)).fetchone()
            if row["version"] != body.version or row["winner"] is not None:
                raise HTTPException(409, "这局游戏已更新")
            person = active_contact(db, row["contact_id"])
            if not db.execute("""
                INSERT INTO emoi_play_leases VALUES(?,?,?) ON CONFLICT(game_id) DO UPDATE SET
                token=excluded.token,expires=excluded.expires WHERE expires<=?
            """, (ident, token, stamp + 120, stamp)).rowcount:
                raise HTTPException(409, "这一步正在生成，请稍后刷新")

        try:
            data = json.loads(row["data"])
            turn, successes, winner = adventure.resolve_turn(data, body)
            turns = data["turns"] + [turn]
            scene = await adventure.narrate(ask, person, row["topic"], data["focus"], data["opening"], turns,
                                           bool(winner), data.get("campaign"), winner)
            turns[-1]["story"] = scene["story"]
            data.update(scene, turns=turns, successes=successes)
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if not db.execute("""
                    UPDATE emoi_play_games SET data=?,winner=?,version=version+1,updated_at=?
                    WHERE id=? AND version=? AND EXISTS (
                        SELECT 1 FROM emoi_play_leases WHERE game_id=? AND token=?
                    )
                """, (json.dumps(data, ensure_ascii=False), winner, _now(), ident, body.version, ident, token)).rowcount:
                    raise HTTPException(409, "这局游戏已更新")
                return _game_view(db.execute("SELECT * FROM emoi_play_games WHERE id=?", (ident,)).fetchone())
        finally:
            with connect() as db:
                db.execute("DELETE FROM emoi_play_leases WHERE game_id=? AND token=?", (ident, token))

    @app.post("/emoi/workspace/play/games/{ident}/move")
    async def move_game(request: Request, ident: str, body: Move):
        relay["check_auth"](request)
        with connect() as db:
            game_kind = db.execute("SELECT kind FROM emoi_play_games WHERE id=?", (ident,)).fetchone()
        if game_kind is None:
            raise HTTPException(404, "没有找到这局游戏")
        if game_kind["kind"] == "adventure":
            game = await adventure_move(ident, body)
            await publish("play")
            return {"game": game}
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM emoi_play_games WHERE id=?", (ident,)).fetchone()
            if row["version"] != body.version or row["winner"] is not None:
                raise HTTPException(409, "这局游戏已更新")
            data = json.loads(row["data"])
            if row["kind"] == "round":
                hand = body.hand
                if hand not in HANDS:
                    raise HTTPException(422, "请选择石头、剪刀或布")
                other = data["contact_hand"]
                data["owner_hand"] = hand
                winner = "draw" if hand == other else "owner" if HANDS[hand] == other else "contact"
            elif row["kind"] == "liar_dice":
                winner = _dice_turn(data, body)
            elif row["kind"] == "poker":
                winner = poker.turn(data, body.poker_action)
                if winner:
                    poker.settle(db, ident, data)
            else:
                board = data["board"]
                if body.cell is None or board[body.cell] is not None:
                    raise HTTPException(422, "请选择空格")
                board[body.cell] = "X"
                if not _board_winner(board):
                    board[_board_move(board)] = "O"
                winner = _board_winner(board)
            db.execute("UPDATE emoi_play_games SET data=?,winner=?,version=version+1,updated_at=? WHERE id=?",
                       (json.dumps(data, ensure_ascii=False), winner, _now(), ident))
            game = _game_view(db.execute("SELECT * FROM emoi_play_games WHERE id=?", (ident,)).fetchone())
        await publish("play")
        return {"game": game}

    @app.get("/emoi/workspace/play/pet")
    def pet(request: Request):
        relay["check_auth"](request)
        with connect() as db:
            row = _pet_row(db)
        return {"pet": _pet_view(row) if row else None}

    @app.post("/emoi/workspace/play/pet")
    async def adopt(request: Request, body: PetAction):
        relay["check_auth"](request)
        name = body.name.strip()
        if body.action != "adopt" or not name:
            raise HTTPException(422, "请填写宠物名字")
        stamp = _now()
        with connect() as db:
            db.execute("INSERT OR IGNORE INTO emoi_home_pet VALUES(1,?,?,?,0,1)", (name, stamp, stamp))
            pet_info = _pet_view(_pet_row(db))
        await publish("pet")
        return {"pet": pet_info}

    @app.post("/emoi/workspace/play/pet/care")
    async def pet_care(request: Request, body: PetAction):
        relay["check_auth"](request)
        if body.action not in ("feed", "clean", "pet", "rename") or (body.action == "rename" and not body.name.strip()):
            raise HTTPException(422, "照顾方式无效")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = _pet_row(db)
            if row is None or row["version"] != body.version:
                raise HTTPException(409, "宠物信息已更新，请刷新")
            stamp = _now()
            db.execute("UPDATE emoi_home_pet SET name=?,fed_at=?,cleaned_at=?,affection=?,version=version+1 WHERE id=1", (
                body.name.strip() if body.action == "rename" else row["name"],
                stamp if body.action == "feed" else row["fed_at"],
                stamp if body.action == "clean" else row["cleaned_at"],
                min(100, row["affection"] + 1) if body.action == "pet" else row["affection"],
            ))
            if body.action in ("feed", "clean"):
                db.execute("INSERT INTO emoi_pet_events(action,pet_name,created_at) VALUES(?,?,?)", (body.action, row["name"], stamp))
            pet_info = _pet_view(_pet_row(db))
        await publish("pet")
        return {"pet": pet_info}

    @app.get("/emoi/workspace/play/pet/chat")
    def pet_history(request: Request, contact_id: str):
        relay["check_auth"](request)
        with connect() as db:
            active_contact(db, contact_id)
            rows = db.execute("""
                SELECT seq,text,reply,status,created_at,started_at FROM emoi_pet_chat
                WHERE contact_id=? ORDER BY seq DESC LIMIT 40
            """, (contact_id,)).fetchall()
        history = []
        stamp = int(time.time())
        for row in reversed(rows):
            turn = dict(row)
            if turn.pop("started_at") < stamp - 120 and turn["status"] == "pending":
                turn["status"] = "failed"
            history.append(turn)
        return {"turns": history}

    @app.post("/emoi/workspace/play/pet/chat")
    async def pet_chat(request: Request, body: PetMessage):
        relay["check_auth"](request)
        text, nonce, stamp = body.text.strip(), body.request_id.hex, int(time.time())
        if not text:
            raise HTTPException(422, "请写下想对小宠说的话")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            animal = _pet_row(db)
            if animal is None:
                raise HTTPException(409, "请先领养小宠")
            contact = active_contact(db, body.contact_id)
            if not contact["model_route"]:
                raise HTTPException(422, "请为小宠选择一个已绑定模型的联系人")
            db.execute("UPDATE emoi_pet_chat SET status='failed' WHERE status='pending' AND started_at<?", (stamp - 120,))
            prior = db.execute("SELECT contact_id,text,status,reply FROM emoi_pet_chat WHERE request_id=?", (nonce,)).fetchone()
            if prior:
                if prior["contact_id"] != body.contact_id or prior["text"] != text:
                    raise HTTPException(409, "这条消息编号已使用")
                return {"status": prior["status"], "reply": prior["reply"]}
            if db.execute("SELECT 1 FROM emoi_pet_chat WHERE status='pending' AND contact_id=?", (body.contact_id,)).fetchone():
                raise HTTPException(409, "小宠正在回复上一条消息")
            history = db.execute("""
                SELECT text,reply FROM emoi_pet_chat WHERE contact_id=? AND status='done' ORDER BY seq DESC LIMIT 10
            """, (body.contact_id,)).fetchall()
            db.execute("INSERT INTO emoi_pet_chat(request_id,contact_id,text,status,started_at,created_at) VALUES(?,?,?,'pending',?,?)",
                       (nonce, body.contact_id, text, stamp, _now()))
        messages = [{"role": "system", "content": (
            "现在以虚拟小宠的口吻回应。小宠的状态为：" + json.dumps(_pet_view(animal), ensure_ascii=False)
            + "。简短回应当前对话，不代替用户，不声称执行了喂食、清洁或读取现实信息。最多 500 字。"
        )}]
        for row in reversed(history):
            messages.extend([{"role": "user", "content": row["text"]}, {"role": "assistant", "content": row["reply"]}])
        messages.append({"role": "user", "content": text})

        def settle(status, reply=None):
            with connect() as db:
                return db.execute("""
                    UPDATE emoi_pet_chat SET status=?,reply=? WHERE request_id=? AND status='pending'
                """, (status, reply, nonce)).rowcount

        try:
            reply = (await ask(contact, messages)).strip()[:500]
        except asyncio.CancelledError:
            settle("failed")
            raise
        except HTTPException:
            settle("failed")
            return {"status": "failed", "reply": None}
        if not reply or not settle("done", reply):
            settle("failed")
            return {"status": "failed", "reply": None}
        return {"status": "done", "reply": reply}
