"""Room-scoped Message scenes. Keep SQLite as the only session store."""
if __package__:
    from .vendor.aionshome import intimacy_skill as native
else:
    from vendor.aionshome import intimacy_skill as native
import json
import random
from uuid import uuid4

from fastapi import HTTPException

CARDS = (
    ("偏爱线索", "雨夜的书房", "各自留下一条只有彼此懂的线索，由用户决定是否揭晓。"),
    ("故事接龙", "深夜的小客厅", "每个人续写一段成年角色的关系故事，由用户决定故事方向。"),
    ("周年留声", "旧唱片店", "轮流挑选一首能代表此刻的歌，说出各自的理由。"),
    ("秘密约会", "屋顶露台", "两位角色各提出一个夜间约会，各自回应对方的点子。"),
    ("交换心愿", "周末的花房", "每个人说一个希望被记住的小心愿，允许跳过。"),
    ("午夜来信", "亮着台灯的客厅", "各自写一句想留给另外两人的话，任由用户接话。"),
    ("灯下的画", "临时开的画室", "三人各选一个细节完成纪念插画，由用户决定谁先落笔。"),
    ("时光重访", "关店前的咖啡馆", "由用户提供一段记忆或一个虚构开头，两位角色各自接续。"),
)


# Per-theme weights and compatible supporting details keep each turn coherent.
WEIGHTS = (4, 4, 2, 3, 3, 3, 2, 2)
DETAILS = (
    ("书签夹了一句留言", "窗边有一盏小灯", "从一段没说完的回忆开始"),
    ("从一封没寄出的信开场", "在故事里留一个岔路", "共用同一个虚构地点，各写自己的视角"),
    ("挑完歌后各说一个画面", "用一段不带歌名的描述当谜面", "先留一首歌给旁边的人"),
    ("约定一个适合三人的小活动", "先各说一个最想去的地点", "让用户决定要不要加入一场偶遇"),
    ("用便签互相传递心愿", "留下一条可以以后再答的心愿", "让听的人问一个温和的追问"),
    ("每封信都只写两句话", "先留出一封空信给用户", "写一个只有对方认得的称呼"),
    ("用同一幅画里的不同角落表达各自的心情", "轮流添上一个颜色", "先定下这幅画的赠送对象"),
    ("从一张旧收据讲起", "用三个人的视角重看同一个瞬间", "让用户决定是否补齐最后一段"),
)

TURN_STYLES = (
    "依次接话，每个人先听完上一位。",
    "角色分别提出短回应，用户可以在任一处接话。",
    "让其中一人开场，另一人补上不同视角。",
)


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_group_scene_state (
            conversation_id TEXT PRIMARY KEY REFERENCES emoi_v2_conversations(id) ON DELETE CASCADE,
            enabled INTEGER NOT NULL DEFAULT 0, round_id TEXT, card INTEGER,
            recent_cards TEXT NOT NULL DEFAULT '[]', revision INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS emoi_group_scene_rounds (
            round_id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES emoi_v2_conversations(id) ON DELETE CASCADE,
            card TEXT NOT NULL, started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, ended_at TEXT
        );
        CREATE INDEX IF NOT EXISTS emoi_group_scene_rounds_room ON emoi_group_scene_rounds(conversation_id,started_at DESC);
        CREATE INDEX IF NOT EXISTS emoi_v2_message_scene
          ON emoi_v2_messages(conversation_id, scene_round, created_at);
    """)
    fields = {row[1] for row in db.execute("PRAGMA table_info(emoi_group_scene_state)")}
    if "pending_card" not in fields:
        db.execute("ALTER TABLE emoi_group_scene_state ADD COLUMN pending_card TEXT")
    if "card_detail" not in fields:
        db.execute("ALTER TABLE emoi_group_scene_state ADD COLUMN card_detail TEXT")
    active = db.execute("""SELECT conversation_id,round_id,card,card_detail FROM emoi_group_scene_state
        WHERE round_id IS NOT NULL AND card IS NOT NULL""").fetchall()
    db.executemany("""INSERT OR IGNORE INTO emoi_group_scene_rounds(round_id,conversation_id,card)
        VALUES(?,?,?)""", ((round_id, cid, detail or json.dumps(base_card(card), ensure_ascii=False))
                          for cid, round_id, card, detail in active))


def base_card(index):
    return dict(zip(("activity", "setting", "direction"), CARDS[index]))


def state(db, cid):
    row = db.execute("SELECT * FROM emoi_group_scene_state WHERE conversation_id=?", (cid,)).fetchone()
    if not row:
        return {"enabled": False, "round_id": None, "revision": 0, "card": None, "detail": None, "pending": False}
    return {"enabled": bool(row["enabled"]), "round_id": row["round_id"], "revision": row["revision"],
            "card": row["card"], "detail": json.loads(row["card_detail"]) if row["card_detail"] else None,
            "pending": bool(row["pending_card"])}


def public(value, *, preview=False):
    card = value["card"]
    result = {key: value[key] for key in ("enabled", "round_id", "revision", "pending")}
    result["state"] = "active" if value["round_id"] else "armed" if value["enabled"] else "off"
    if preview and card is not None:
        result["card"] = value["detail"] or base_card(card)
    return result


def native_draw(db, cid, mode):
    rows = db.execute("""SELECT card FROM emoi_group_scene_rounds
        WHERE conversation_id=? ORDER BY rowid DESC LIMIT 5""", (cid,))
    recent = [json.loads(row[0]).get("native") for row in rows]
    card = native._generate_card(mode, [c for c in reversed(recent) if c])
    return {"index": -1, "detail": {
        "native": card, "activity": card["category"], "setting": card["location"],
        "direction": "、".join(card["subtypes"]), "detail": "、".join(card["psychology"]),
        "turn_style": card["group_dynamic"] or "",
    }}


def choose(row):
    recent = json.loads(row["recent_cards"])
    weights = [0 if i in recent else weight for i, weight in enumerate(WEIGHTS)]
    card = random.choices(range(len(CARDS)), weights=weights, k=1)[0]
    return {"index": card, "detail": {**base_card(card), "detail": random.choice(DETAILS[card]),
                                    "turn_style": random.choice(TURN_STYLES)}}


def end_round(db, cid):
    db.execute("""UPDATE emoi_group_scene_rounds SET ended_at=CURRENT_TIMESTAMP
                  WHERE conversation_id=? AND ended_at IS NULL""", (cid,))


def activate(db, cid, row, chosen):
    index = chosen["index"]
    recent = json.loads(row["recent_cards"])
    detail = json.dumps(chosen["detail"], ensure_ascii=False)
    round_id = str(uuid4())
    end_round(db, cid)
    db.execute("""INSERT INTO emoi_group_scene_rounds (round_id,conversation_id,card)
                  VALUES(?,?,?)""", (round_id, cid, detail))
    db.execute("""UPDATE emoi_group_scene_state SET round_id=?,card=?,recent_cards=?,card_detail=?,
                  pending_card=NULL,revision=revision+1 WHERE conversation_id=?""",
               (round_id, index, json.dumps(recent if index == -1 else [*recent,index][-5:]), detail, cid))


def change(db, cid, action, *, defer=False, native_mode=None):
    db.execute("INSERT OR IGNORE INTO emoi_group_scene_state(conversation_id) VALUES(?)", (cid,))
    row = db.execute("SELECT * FROM emoi_group_scene_state WHERE conversation_id=?", (cid,)).fetchone()
    if action == "draw":
        if not row["enabled"]:
            raise HTTPException(409, "请先开启亲密玩法")
        if row["pending_card"] and not defer:
            activate(db, cid, row, json.loads(row["pending_card"]))
        elif not row["pending_card"]:
            chosen = native_draw(db, cid, native_mode) if native_mode else choose(row)
            if defer:
                db.execute("""UPDATE emoi_group_scene_state SET pending_card=?,revision=revision+1
                              WHERE conversation_id=?""", (json.dumps(chosen, ensure_ascii=False), cid))
            else:
                activate(db, cid, row, chosen)
    elif action == "exit":
        if row["enabled"]:
            end_round(db, cid)
            db.execute("""UPDATE emoi_group_scene_state SET enabled=0,round_id=NULL,card=NULL,card_detail=NULL,
                          pending_card=NULL,revision=revision+1 WHERE conversation_id=?""", (cid,))
    elif not row["enabled"]:
        db.execute("""UPDATE emoi_group_scene_state SET enabled=1,revision=revision+1
                      WHERE conversation_id=?""", (cid,))
    return state(db, cid)


def settle(db, cid):
    row = db.execute("""SELECT * FROM emoi_group_scene_state WHERE conversation_id=?
                     AND enabled=1 AND pending_card IS NOT NULL""", (cid,)).fetchone()
    if row:
        activate(db, cid, row, json.loads(row["pending_card"]))


def history(db, cid):
    rows = db.execute("""SELECT round_id,card,started_at,ended_at FROM emoi_group_scene_rounds
                         WHERE conversation_id=? ORDER BY started_at DESC,rowid DESC LIMIT 40""",(cid,))
    return [{**dict(row), "card":json.loads(row["card"])} for row in rows]


def prompt(value, participants, *, seen=False):
    if not value["round_id"]:
        return ""
    card = value["detail"] or base_card(value["card"])
    if "native" in card:
        original = card["native"]
        render = native._anchor_prompt if seen else native._full_card_prompt
        return render(original, original["mode"], actor_names=tuple(participants))
    extras = " ".join(card.get(field, "") for field in ("detail", "turn_style")).strip()
    return (f"亲密玩法 · {card['activity']}\n场景：{card['setting']}\n互动：{card['direction']} {extras}\n"
            f"成员：{'、'.join(participants)}和用户。角色保持自己的设定，按对话自然接话。"
            "这是房间内自愿参与的虚构互动，用户可以拒绝、跳过或结束。卡片细节仅在用户主动询问时提及。")
