"""Meal choices and owner-approved stock changes in the shared kitchen."""
import json
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException, Request

if __package__:
    from .vendor.aionshome import living_models as models
else:
    from vendor.aionshome import living_models as models


MEALS = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_meal_slots (
            day TEXT NOT NULL, slot TEXT NOT NULL, revision INTEGER NOT NULL,
            choice TEXT, updated_at TEXT NOT NULL, PRIMARY KEY(day,slot)
        );
        CREATE TABLE IF NOT EXISTS emoi_kitchen_preferences (
            id INTEGER PRIMARY KEY CHECK(id=1), notes TEXT NOT NULL,
            chat_enabled INTEGER NOT NULL, revision INTEGER NOT NULL
        );
    """)


def meal_slot(day, slot):
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day) or slot not in tuple(MEALS):
        raise HTTPException(422, "请选择有效日期与餐次")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, "日期格式不正确") from None
    return day, slot


def slot_view(row, slot):
    return {"slot": slot, "revision": row["revision"] if row else 0,
            "choice": json.loads(row["choice"]) if row and row["choice"] else None}


def menu_card(db, day, slot, revision):
    meal_slot(day, slot)
    if type(revision) is not int:
        raise HTTPException(422, "请重新选择要发送的餐次")
    row = db.execute("SELECT * FROM emoi_meal_slots WHERE day=? AND slot=?", (day, slot)).fetchone()
    meal = slot_view(row, slot)
    choice = meal["choice"]
    if not choice or meal["revision"] != revision:
        raise HTTPException(409, "这餐安排已更新，请重新选择")
    return {"kind": "meal", "day": day, "slot": slot, "label": MEALS[slot], "title": choice["title"],
            "recipe": choice["content"], "contact": choice.get("contact") or "", "cooked": bool(choice.get("cooked_at"))}


def preferences(db):
    row = db.execute("SELECT notes,chat_enabled,revision FROM emoi_kitchen_preferences WHERE id=1").fetchone()
    if row:
        return {"notes": row["notes"], "chat_enabled": bool(row["chat_enabled"]), "revision": row["revision"]}
    return {"notes": "", "chat_enabled": True, "revision": 0}


def recipe(db, ident, revision=None):
    if not isinstance(ident, str) or not 1 <= len(ident) <= 64:
        raise HTTPException(422, "菜谱编号无效")
    row = db.execute("""
        SELECT r.id,r.title,r.content,r.version,p.name AS contact
        FROM emoi_workspace r LEFT JOIN emoi_v2_contacts p ON p.id=json_extract(r.data,'$.contact_id')
        WHERE r.id=? AND r.kind='meal_plan' AND r.scope='shared' AND r.deleted=0
    """, (ident,)).fetchone()
    if not row:
        raise HTTPException(404, "这份菜谱已不可用")
    if revision is not None and row["version"] != revision:
        raise HTTPException(409, "这份菜谱已更新，请重新打开")
    return row


def proposal_card(db, ident, revision, day, slot):
    meal_slot(day, slot)
    if type(revision) is not int or revision < 1:
        raise HTTPException(422, "请重新选择要发送的菜谱")
    row = recipe(db, ident, revision)
    return {"kind": "meal_proposal", "recipe_id": row["id"], "recipe_version": row["version"],
            "day": day, "slot": slot, "label": MEALS[slot], "title": row["title"],
            "recipe": row["content"], "contact": row["contact"] or ""}


def register(app, auth, connect, now, publish):
    @app.get("/emoi/workspace/kitchen/preferences")
    def get_preferences(request: Request):
        auth(request)
        with connect() as db:
            return preferences(db)

    @app.put("/emoi/workspace/kitchen/preferences")
    async def save_preferences(request: Request):
        auth(request)
        body = await request.json()
        if (not isinstance(body, dict) or not isinstance(body.get("notes"), str) or len(body["notes"]) > 1200
                or type(body.get("chat_enabled")) is not bool or type(body.get("revision")) is not int):
            raise HTTPException(422, "请填写 1200 字以内的用餐偏好")
        notes, enabled = body["notes"].strip(), body["chat_enabled"]
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = preferences(db)
            if (notes, enabled) == (current["notes"], current["chat_enabled"]):
                return current
            if body["revision"] != current["revision"]:
                raise HTTPException(409, "用餐偏好已在其他页面更新，请重新载入后保存")
            revision = current["revision"] + 1
            db.execute("""
                INSERT INTO emoi_kitchen_preferences(id,notes,chat_enabled,revision) VALUES(1,?,?,?)
                ON CONFLICT(id) DO UPDATE SET notes=excluded.notes,chat_enabled=excluded.chat_enabled,
                    revision=excluded.revision
            """, (notes, enabled, revision))
        await publish("meal_plan")
        return {"notes": notes, "chat_enabled": enabled, "revision": revision}

    @app.get("/emoi/workspace/kitchen/meals")
    def day_menu(day: str, request: Request):
        auth(request)
        meal_slot(day, "breakfast")
        with connect() as db:
            rows = {row["slot"]: row for row in db.execute("SELECT * FROM emoi_meal_slots WHERE day=?", (day,))}
        return {"day": day, "meals": [slot_view(rows.get(slot), slot) for slot in MEALS]}

    @app.get("/emoi/workspace/kitchen/meals/history")
    def meal_history(through: str, request: Request):
        auth(request)
        meal_slot(through, "breakfast")
        ending = date.fromisoformat(through)
        start = ending - timedelta(days=min(6, ending.toordinal() - 1))
        with connect() as db:
            rows = db.execute("""
                SELECT day,slot,revision,choice FROM emoi_meal_slots
                WHERE day BETWEEN ? AND ? AND choice IS NOT NULL
                ORDER BY day DESC, CASE slot WHEN 'breakfast' THEN 1 WHEN 'lunch' THEN 2 ELSE 3 END
            """, (start.isoformat(), through)).fetchall()
        return {"start": start.isoformat(), "through": through,
                "meals": [{"day": row["day"], **slot_view(row, row["slot"])} for row in rows]}

    @app.put("/emoi/workspace/kitchen/meals/{day}/{slot}")
    async def choose_meal(day: str, slot: str, request: Request):
        auth(request)
        meal_slot(day, slot)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("revision")) is not int or (
                ("recipe_id" in body) == ("copy_from" in body)):
            raise HTTPException(422, "餐次确认需要菜谱和当前版本")
        ident, source = body.get("recipe_id"), body.get("copy_from")
        version = body.get("recipe_version")
        if ident is not None and (not isinstance(ident, str) or not 1 <= len(ident) <= 64):
            raise HTTPException(422, "菜谱编号无效")
        if "recipe_version" in body and (ident is None or type(version) is not int or version < 1):
            raise HTTPException(422, "菜谱版本无效")
        if "copy_from" in body:
            if not isinstance(source, dict) or type(source.get("revision")) is not int:
                raise HTTPException(422, "请选择要复用的历史餐次")
            from_day, from_slot = meal_slot(source.get("day"), source.get("slot"))
            if (from_day, from_slot) == (day, slot):
                raise HTTPException(422, "请选择另一个日期或餐次")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM emoi_meal_slots WHERE day=? AND slot=?", (day, slot)).fetchone()
            current = slot_view(row, slot)
            selected = current["choice"] or {}
            if source is None and selected.get("id") == ident and version is None:
                return current
            if source is None and selected.get("id") == ident and selected.get("recipe_version") == version:
                return current
            if body["revision"] != current["revision"]:
                raise HTTPException(409, "这个餐次刚在另一端修改过，请刷新后重选")
            choice = None
            if source:
                previous = db.execute("SELECT * FROM emoi_meal_slots WHERE day=? AND slot=?",
                                      (from_day, from_slot)).fetchone()
                history = slot_view(previous, from_slot)
                if history["revision"] != source["revision"] or not history["choice"]:
                    raise HTTPException(409, "历史餐次已更新，请刷新后重选")
                choice = history["choice"]
                choice.pop("cooked_at", None)
                choice["chosen_at"] = now()
            elif ident is not None:
                proposal = recipe(db, ident, version)
                if selected.get("id") == ident and all(selected.get(key) == proposal[key]
                        for key in ("title", "content", "contact")):
                    return current
                choice = {key: proposal[key] for key in ("id", "title", "content", "contact")}
                choice.update(chosen_at=now(), recipe_version=proposal["version"])
            revision = current["revision"] + 1
            db.execute("""
                INSERT INTO emoi_meal_slots(day,slot,revision,choice,updated_at) VALUES(?,?,?,?,?)
                ON CONFLICT(day,slot) DO UPDATE SET revision=excluded.revision,
                    choice=excluded.choice,updated_at=excluded.updated_at
            """, (day, slot, revision, json.dumps(choice, ensure_ascii=False) if choice else None, now()))
        await publish("meal_plan")
        return {"slot": slot, "revision": revision, "choice": choice}

    @app.patch("/emoi/workspace/kitchen/meals/{day}/{slot}")
    async def cook_meal(day: str, slot: str, request: Request):
        auth(request)
        meal_slot(day, slot)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("cooked")) is not bool or type(body.get("revision")) is not int:
            raise HTTPException(422, "请提交当前餐次的版本与完成状态")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM emoi_meal_slots WHERE day=? AND slot=?", (day, slot)).fetchone()
            meal = slot_view(row, slot)
            choice = meal["choice"]
            if not choice or meal["revision"] != body["revision"]:
                raise HTTPException(409, "这餐安排已更新，请刷新后再修改")
            if bool(choice.get("cooked_at")) == body["cooked"]:
                return meal
            stamp = now()
            choice.setdefault("chosen_at", row["updated_at"])
            if body["cooked"]:
                choice["cooked_at"] = stamp
            else:
                choice.pop("cooked_at", None)
            meal["revision"] += 1
            db.execute("UPDATE emoi_meal_slots SET choice=?,revision=?,updated_at=? WHERE day=? AND slot=?",
                       (json.dumps(choice, ensure_ascii=False), meal["revision"], stamp, day, slot))
        await publish("meal_plan")
        return meal


def family_events(db, since):
    events = []
    for row in db.execute("""
        SELECT day,slot,choice,updated_at FROM emoi_meal_slots
        WHERE choice IS NOT NULL AND updated_at>=? ORDER BY updated_at DESC
    """, (since,)):
        choice = json.loads(row["choice"])
        for kind, label, stamp in (("meal_chosen", "选好了", choice.get("chosen_at") or row["updated_at"]),
                                   ("meal_cooked", "做完了", choice.get("cooked_at"))):
            if stamp and stamp >= since:
                events.append({"kind": kind, "timestamp": datetime.fromisoformat(stamp).timestamp(),
                               "source_id": row["day"] + ":" + row["slot"], "title": label + MEALS[row["slot"]],
                               "detail": row["day"] + " · " + choice["title"], "attachments": []})
    return events


def stock_context(db, text):
    if not re.search(r"库存|冰箱|厨房|食材|冷冻", text) or not re.search(r"改|记|更新|剩|用完|标|补|扣|加|减|调整", text):
        return {}
    options = {}
    for row in db.execute("""
        SELECT id,title,data,version FROM emoi_workspace
        WHERE kind='ingredient' AND scope='shared' AND deleted=0 ORDER BY updated_at DESC LIMIT 500
    """):
        if row["title"] not in text:
            continue
        stock = json.loads(row["data"])
        tag = str(len(options) + 1)
        options[tag] = {"id": row["id"], "title": row["title"], "version": row["version"],
                        "amount": stock["amount"], "unit": stock["unit"], "storage": stock["storage"]}
        if len(options) == 12:
            break
    return options


def inventory_context(db, text):
    if (not re.search(r"库存|冰箱|食材|冷冻|冷藏", text)
            or not re.search(r"什么|哪些|有没有|还有|多少|几[个根盒份]|看看|查|够|[能可]做", text)):
        return None
    rows = db.execute("""
        SELECT title,data FROM emoi_workspace WHERE kind='ingredient' AND scope='shared' AND deleted=0
        ORDER BY instr(?,title)>0 DESC, updated_at DESC, id LIMIT 41
    """, (text,)).fetchall()
    return {"items": [{"title": row["title"], **{key: value for key, value in json.loads(row["data"]).items()
                                                if key in ("amount", "unit", "storage")}} for row in rows[:40]],
            "truncated": len(rows) > 40}


def proposed_change(options, value):
    if not isinstance(value, dict) or not isinstance(value.get("tag"), str) or not isinstance(value.get("amount"), str):
        return None
    row = options.get(value["tag"])
    raw = value["amount"].strip()
    if not row or not re.fullmatch(r"(?:[0-9]{1,6}(?:\.[0-9]{1,4})?|半)", raw):
        return None
    number = models.amount_value(raw)
    if number is None or number == models.amount_value(row["amount"]):
        return None
    amount = models.amount_text(number)
    return {**row, "new_amount": amount, "kind": "stock_proposal", "state": "pending"}


def decide_stock(db, cid, message_id, action, stamp):
    row = db.execute("""
        SELECT m.attachment FROM emoi_v2_messages m JOIN emoi_v2_conversations c ON c.id=m.conversation_id
        WHERE m.id=? AND m.conversation_id=? AND m.author='contact' AND c.kind='direct' AND c.archived=0
    """, (message_id, cid)).fetchone()
    proposal = json.loads(row["attachment"]) if row and row["attachment"] else None
    if not proposal or proposal.get("kind") != "stock_proposal":
        raise HTTPException(404, "库存建议不存在")
    if proposal["state"] != "pending":
        return False
    if action == "apply":
        changed = db.execute("""
            UPDATE emoi_workspace SET data=json_set(data,'$.amount',?),version=version+1,updated_at=?
            WHERE id=? AND version=? AND kind='ingredient' AND scope='shared' AND deleted=0
        """, (proposal["new_amount"], stamp, proposal["id"], proposal["version"])).rowcount
        if not changed:
            raise HTTPException(409, "库存已在别处更新，请检查厨房或重新提出建议")
    proposal["state"] = "applied" if action == "apply" else "dismissed"
    db.execute("UPDATE emoi_v2_messages SET attachment=? WHERE id=?",
               (json.dumps(proposal, ensure_ascii=False), message_id))
    return action == "apply"
