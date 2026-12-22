"""Shared routines and persisted one-shot and weekly chat reminders."""
import asyncio
import json
import logging
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request

ZONE = ZoneInfo("Asia/Shanghai")
LEADS = (0, 5, 10, 15, 30, 60, 120)
log = logging.getLogger(__name__)


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_schedule_settings (
            id INTEGER PRIMARY KEY CHECK(id=1), share INTEGER NOT NULL, revision INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS emoi_schedule_reminders (
            id TEXT PRIMARY KEY, routine_id TEXT NOT NULL, day TEXT NOT NULL,
            target TEXT NOT NULL, conversation_id TEXT NOT NULL, lead INTEGER NOT NULL,
            starts_at INTEGER NOT NULL, due_at INTEGER NOT NULL, state TEXT NOT NULL,
            revision INTEGER NOT NULL, message_id TEXT, UNIQUE(routine_id,day)
        );
        CREATE INDEX IF NOT EXISTS emoi_schedule_due ON emoi_schedule_reminders(state,due_at);
        CREATE TABLE IF NOT EXISTS emoi_schedule_weekly_reminders (
            routine_id TEXT PRIMARY KEY, target TEXT NOT NULL, conversation_id TEXT NOT NULL,
            lead INTEGER NOT NULL, enabled INTEGER NOT NULL, active_from INTEGER NOT NULL,
            revision INTEGER NOT NULL
        );
    """)


def preferences(db):
    row = db.execute("SELECT share,revision FROM emoi_schedule_settings WHERE id=1").fetchone()
    return {"share": bool(row["share"]), "revision": row["revision"]} if row else {"share": False, "revision": 0}


def rows_for(db, weekday, day=""):
    return db.execute("""
        SELECT * FROM emoi_workspace WHERE kind='routine' AND scope='shared' AND deleted=0
          AND (json_extract(data,'$.weekday')=? OR (?<>'' AND json_extract(data,'$.date')=?))
        ORDER BY updated_at DESC,rowid DESC
    """, (weekday, day, day)).fetchall()


def effective(db, root_id, day):
    rows = db.execute("""
        SELECT id,title,data FROM emoi_workspace
        WHERE kind='routine' AND scope='shared' AND deleted=0 AND
          (id=? OR (json_extract(data,'$.rule_id')=? AND json_extract(data,'$.date')=?))
        ORDER BY updated_at DESC,rowid DESC
    """, (root_id, root_id, day.isoformat())).fetchall()
    root = next((row for row in rows if row["id"] == root_id), None)
    if not root:
        return None
    data = json.loads(root["data"])
    if data["rule_id"] or (data["date"] != day.isoformat() and data["weekday"] != day.weekday()):
        return None
    row = next((row for row in rows if row["id"] != root_id), root)
    data = json.loads(row["data"])
    return None if data["skipped"] else {"id": row["id"], "title": row["title"], **data}


def starts_at(day, item):
    return datetime.fromisoformat(f"{day.isoformat()}T{item['start']}").replace(tzinfo=ZONE)


def upcoming(db, stamp=None):
    if not preferences(db)["share"]:
        return None
    current = (stamp or datetime.now(timezone.utc)).astimezone(ZONE)
    horizon = current + timedelta(hours=2)
    active, next_items = [], []
    for day in sorted({current.date(), horizon.date()}):
        scoped = rows_for(db, day.weekday(), day.isoformat())
        schedules = {row["id"]: (row["title"], json.loads(row["data"])) for row in scoped}
        changes = {data["rule_id"]: (title, data) for title, data in reversed(list(schedules.values())) if data["rule_id"]}
        for ident, (title, data) in schedules.items():
            if data["rule_id"]:
                continue
            title, data = changes.get(ident, (title, data))
            if data["skipped"]:
                continue
            begin = starts_at(day, data)
            finish = datetime.fromisoformat(f"{day.isoformat()}T{data['end']}").replace(tzinfo=ZONE)
            entry = {"title": title, "date": day.isoformat(), "start": data["start"], "end": data["end"]}
            if begin <= current < finish:
                active.append(entry)
            elif current < begin <= horizon:
                next_items.append(entry)
    if not (active or next_items):
        return None
    next_items.sort(key=lambda item: (item["date"], item["start"], item["title"]))
    return {"timezone": ZONE.key, "active": active[:3], "upcoming": next_items[:3]}


def destination(db, target):
    if not isinstance(target, str) or not 1 <= len(target) <= 80:
        return None
    kind, _, ident = target.partition(":")
    if kind == "contact":
        return db.execute("""
            SELECT v.id,c.name AS title FROM emoi_v2_conversations v
            JOIN emoi_v2_members m ON m.conversation_id=v.id
            JOIN emoi_v2_contacts c ON c.id=m.contact_id
            WHERE c.id=? AND c.archived=0 AND v.archived=0 AND v.kind='direct'
        """, (ident,)).fetchone()
    if kind == "group":
        return db.execute("SELECT id,title FROM emoi_v2_conversations WHERE id=? AND kind='group' AND archived=0",
                          (ident,)).fetchone()
    return None


def collect_weekly_reminders(db, clock):
    local_day = datetime.fromtimestamp(clock, ZONE).date()
    # Tomorrow can already be due tonight when the reminder leads by up to two hours.
    for day in (local_day - timedelta(days=1), local_day, local_day + timedelta(days=1)):
        rules = db.execute("""
            SELECT w.* FROM emoi_schedule_weekly_reminders w
            JOIN emoi_workspace r ON r.id=w.routine_id
            WHERE w.enabled=1 AND r.kind='routine' AND r.scope='shared' AND r.deleted=0
            AND json_extract(r.data,'$.weekday')=?
            AND NOT EXISTS (SELECT 1 FROM emoi_schedule_reminders d
                            WHERE d.routine_id=w.routine_id AND d.day=?)
        """, (day.weekday(), day.isoformat())).fetchall()
        for rule in rules:
            item = effective(db, rule["routine_id"], day)
            if not item:
                continue
            start = int(starts_at(day, item).timestamp())
            due = start - rule["lead"] * 60
            if max(rule["active_from"], clock - 900) <= due <= clock:
                db.execute("""
                    INSERT OR IGNORE INTO emoi_schedule_reminders
                    (id,routine_id,day,target,conversation_id,lead,starts_at,due_at,state,revision)
                    VALUES(?,?,?,?,?,?,?,?,'pending',1)
                """, (uuid4().hex, rule["routine_id"], day.isoformat(), rule["target"],
                      rule["conversation_id"], rule["lead"], start, due))


def refresh_reminder(db, row, clock):
    day = date.fromisoformat(row["day"])
    item = effective(db, row["routine_id"], day)
    if not item:
        db.execute("UPDATE emoi_schedule_reminders SET state='cancelled',revision=revision+1 WHERE id=?", (row["id"],))
        return None
    start = int(starts_at(day, item).timestamp())
    due = start - row["lead"] * 60
    if start != row["starts_at"]:
        db.execute("""UPDATE emoi_schedule_reminders SET starts_at=?,due_at=?,revision=revision+1,state=?
                      WHERE id=?""", (start, due, "pending" if due > clock else "cancelled", row["id"]))
        return None
    return item


def sync(db, root_id):
    rows = db.execute("SELECT * FROM emoi_schedule_reminders WHERE routine_id=? AND state='pending'", (root_id,)).fetchall()
    clock = int(datetime.now(timezone.utc).timestamp())
    for row in rows:
        refresh_reminder(db, row, clock)


def register(app, relay, connect, now, publish):
    auth = relay["check_auth"]

    @app.get("/emoi/workspace/schedule/settings")
    def get_settings(request: Request):
        auth(request)
        with connect() as db:
            return preferences(db)

    @app.put("/emoi/workspace/schedule/settings")
    async def set_settings(request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("share")) is not bool or type(body.get("revision")) is not int:
            raise HTTPException(422, "请选择是否共享作息")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = preferences(db)
            if prior["share"] == body["share"]:
                return prior
            if prior["revision"] != body["revision"]:
                raise HTTPException(409, "设置已更新，请重新打开")
            revision = prior["revision"] + 1
            db.execute("""INSERT INTO emoi_schedule_settings VALUES(1,?,?)
                          ON CONFLICT(id) DO UPDATE SET share=excluded.share,revision=excluded.revision""",
                       (body["share"], revision))
        await publish("routine")
        return {"share": body["share"], "revision": revision}

    @app.post("/emoi/workspace/schedule/copy-weekly")
    async def copy_weekly(request: Request):
        auth(request)
        body = await request.json()
        source, destinations = (body.get("from"), body.get("to")) if isinstance(body, dict) else (None, None)
        if (type(source) is not int or not 0 <= source <= 6 or not isinstance(destinations, list)
                or not 1 <= len(destinations) <= 6 or any(type(day) is not int or not 0 <= day <= 6 or day == source
                                                        for day in destinations)):
            raise HTTPException(422, "请选择要复制到的其他星期")
        stamp, count = now(), 0
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            originals = rows_for(db, source)
            for weekday in dict.fromkeys(destinations):
                known = {(row["title"], row["content"], data["start"], data["end"])
                         for row in rows_for(db, weekday)
                         for data in [json.loads(row["data"])]}
                for row in originals:
                    data = json.loads(row["data"])
                    key = (row["title"], row["content"], data["start"], data["end"])
                    if key in known:
                        continue
                    known.add(key)
                    data["weekday"] = weekday
                    db.execute("INSERT INTO emoi_workspace VALUES(?,?,?,?,?,?,?,?,?,?,0)",
                               (uuid4().hex, "routine", "shared", row["title"], row["content"],
                                json.dumps(data, ensure_ascii=False), "user", stamp, stamp, 1))
                    count += 1
        if count:
            await publish("routine")
        return {"created": count}

    @app.get("/emoi/workspace/schedule/reminders")
    def reminders(request: Request, day: date):
        auth(request)
        with connect() as db:
            rows = db.execute("SELECT * FROM emoi_schedule_reminders WHERE day=? ORDER BY due_at", (day.isoformat(),))
            return {"items": [dict(row) for row in rows], "timezone": ZONE.key}

    @app.put("/emoi/workspace/schedule/reminders/{root_id}/{day}")
    async def set_reminder(root_id: str, day: date, request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("revision")) is not int or not 1 <= len(root_id) <= 64:
            raise HTTPException(422, "提醒版本不正确")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM emoi_schedule_reminders WHERE routine_id=? AND day=?",
                             (root_id, day.isoformat())).fetchone()
            if row and row["state"] == "delivered":
                raise HTTPException(409, "这一场的提醒已发出")
            if body["revision"] != (row["revision"] if row else 0):
                raise HTTPException(409, "提醒已更新，请刷新后再修改")
            if body.get("enabled") is False:
                if row and row["state"] == "pending":
                    db.execute("UPDATE emoi_schedule_reminders SET state='cancelled',revision=revision+1 WHERE id=?",
                               (row["id"],))
                    result = db.execute("SELECT * FROM emoi_schedule_reminders WHERE id=?", (row["id"],)).fetchone()
                else:
                    return {"item": dict(row) if row else None}
            else:
                lead, target = body.get("lead"), body.get("target")
                if body.get("enabled") is not True or type(lead) is not int or lead not in LEADS:
                    raise HTTPException(422, "请选择提前多久提醒")
                dest, item = destination(db, target), effective(db, root_id, day)
                if not dest or not item or not 1970 <= day.year < 3000:
                    raise HTTPException(422, "当天安排或提醒会话已不可用")
                start = int(starts_at(day, item).timestamp())
                due = start - lead * 60
                if due <= int(datetime.now(timezone.utc).timestamp()):
                    raise HTTPException(422, "提醒时间已过，请调整提前量或选择未来日期")
                if row and (row["state"], row["target"], row["due_at"]) == ("pending", target, due):
                    return {"item": dict(row)}
                ident = row["id"] if row else uuid4().hex
                db.execute("""
                    INSERT INTO emoi_schedule_reminders VALUES(?,?,?,?,?,?,?,?,'pending',1,NULL)
                    ON CONFLICT(routine_id,day) DO UPDATE SET target=excluded.target,
                        conversation_id=excluded.conversation_id,lead=excluded.lead,
                        starts_at=excluded.starts_at,due_at=excluded.due_at,state='pending',revision=revision+1
                """, (ident, root_id, day.isoformat(), target, dest["id"], lead, start, due))
                result = db.execute("SELECT * FROM emoi_schedule_reminders WHERE id=?", (ident,)).fetchone()
        await publish("routine")
        return {"item": dict(result)}

    weekly_path = "/emoi/workspace/schedule/weekly-reminders"

    @app.get(weekly_path)
    def weekly_reminders(request: Request):
        auth(request)
        with connect() as db:
            rows = db.execute("""
                SELECT w.routine_id,w.target,w.lead,w.enabled,w.revision
                FROM emoi_schedule_weekly_reminders w JOIN emoi_workspace r ON r.id=w.routine_id
                WHERE r.kind='routine' AND r.scope='shared' AND r.deleted=0
                AND json_extract(r.data,'$.weekday') IS NOT NULL
                ORDER BY w.routine_id
            """)
            return {"items": [{**dict(row), "enabled": bool(row["enabled"])} for row in rows]}

    @app.put(weekly_path + "/{root_id}")
    async def set_weekly_reminder(root_id: str, request: Request):
        auth(request)
        body = await request.json()
        if (not isinstance(body, dict) or type(body.get("enabled")) is not bool
                or type(body.get("revision")) is not int or not 1 <= len(root_id) <= 64):
            raise HTTPException(422, "请选择每周提醒及当前版本")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM emoi_schedule_weekly_reminders WHERE routine_id=?", (root_id,)).fetchone()
            if body["revision"] != (old["revision"] if old else 0):
                raise HTTPException(409, "每周提醒已更新，请刷新后再修改")
            enabled = body["enabled"]
            if enabled:
                target, lead = body.get("target"), body.get("lead")
                root = db.execute("""
                    SELECT data FROM emoi_workspace WHERE id=? AND kind='routine' AND scope='shared' AND deleted=0
                """, (root_id,)).fetchone()
                data = json.loads(root["data"]) if root else {}
                dest = destination(db, target)
                if data.get("weekday") is None or data.get("rule_id") or not dest or type(lead) is not int or lead not in LEADS:
                    raise HTTPException(422, "请选择有效的每周例行、提醒会话和提前时间")
                dest_id = dest["id"]
            elif old:
                target, lead, dest_id = old["target"], old["lead"], old["conversation_id"]
            else:
                return {"item": None}
            if old and (int(enabled), target, lead, dest_id) == (old["enabled"], old["target"], old["lead"], old["conversation_id"]):
                return {"item": {"routine_id": root_id, "target": target, "lead": lead,
                                 "enabled": enabled, "revision": old["revision"]}}
            revision = body["revision"] + 1
            db.execute("""
                INSERT INTO emoi_schedule_weekly_reminders VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(routine_id) DO UPDATE SET target=excluded.target,conversation_id=excluded.conversation_id,
                    lead=excluded.lead,enabled=excluded.enabled,active_from=excluded.active_from,revision=excluded.revision
            """, (root_id, target, dest_id, lead, enabled,
                  int(datetime.now(timezone.utc).timestamp()) + 1, revision))
        await publish("routine")
        return {"item": {"routine_id": root_id, "target": target, "lead": lead, "enabled": enabled, "revision": revision}}

    async def tick(clock=None):
        clock = int(datetime.now(timezone.utc).timestamp()) if clock is None else clock
        delivered = []
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            collect_weekly_reminders(db, clock)
            rows = db.execute("""SELECT * FROM emoi_schedule_reminders WHERE state='pending' AND due_at<=?
                               ORDER BY due_at LIMIT 20""", (clock,)).fetchall()
            for row in rows:
                item = refresh_reminder(db, row, clock)
                if not item:
                    continue
                dest = destination(db, row["target"])
                if not dest or dest["id"] != row["conversation_id"] or clock - row["due_at"] > 900:
                    state = "cancelled" if not dest or dest["id"] != row["conversation_id"] else "expired"
                    db.execute("UPDATE emoi_schedule_reminders SET state=?,revision=revision+1 WHERE id=?",
                               (state, row["id"]))
                    continue
                text = f"{item['title']} · {row['day']} {item['start']}–{item['end']}"
                card = {"kind": "routine_reminder", "title": item["title"], "day": row["day"],
                        "start": item["start"], "end": item["end"], "routine_id": row["routine_id"]}
                ident = str(uuid4())
                db.execute("""INSERT INTO emoi_v2_messages(id,conversation_id,author,text,nonce,delivery,created_at,attachment)
                              VALUES(?,?,'contact',?,?,'generated',?,?)""",
                           (ident, dest["id"], "日程提醒 · " + text, "schedule:" + row["id"], now(),
                            json.dumps(card, ensure_ascii=False)))
                db.execute("UPDATE emoi_schedule_reminders SET state='delivered',message_id=?,revision=revision+1 WHERE id=?",
                           (ident, row["id"]))
                delivered.append({"title": "Émoi · 日程提醒", "body": text, "url": "/", "id": ident})
        if rows:
            await publish("routine")
        if relay.get("push_to_all"):
            for payload in delivered:
                try:
                    await relay["push_to_all"](payload)
                except Exception:
                    log.warning("日程已经送达聊天，推送发送失败", exc_info=True)
        return len(delivered)

    async def watch():
        while True:
            try:
                await tick()
            except Exception:
                log.exception("日程提醒检查失败")
            await asyncio.sleep(15)

    return {"watch": watch, "tick": tick}
