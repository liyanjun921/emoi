"""Owner-curated trip keepsakes, album references, and conversation snapshots."""
import json
from datetime import datetime, time
from re import fullmatch

from fastapi import HTTPException, Request

if __package__:
    from .home_trips import day, text
else:
    from home_trips import day, text


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_trip_memories (
            id TEXT PRIMARY KEY, trip_id TEXT NOT NULL, title TEXT NOT NULL,
            day TEXT NOT NULL, note TEXT NOT NULL, photos TEXT NOT NULL, contact_id TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL,
            deleted INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS emoi_trip_memories_trip ON emoi_trip_memories(trip_id,deleted,day);
        CREATE INDEX IF NOT EXISTS emoi_trip_memories_day ON emoi_trip_memories(contact_id,deleted,day);
        CREATE TABLE IF NOT EXISTS emoi_trip_memory_mentions (
            memory_id TEXT NOT NULL, conversation_id TEXT NOT NULL, latest TEXT NOT NULL, message_id TEXT NOT NULL,
            PRIMARY KEY(memory_id,conversation_id)
        );
    """)


def valid_id(value):
    return isinstance(value, str) and fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is not None


def trip(db, ident):
    row = db.execute("""SELECT id,title FROM emoi_workspace WHERE id=? AND kind='trip'
                       AND scope='shared' AND deleted=0""", (ident,)).fetchone()
    if not row:
        raise HTTPException(404, "这份行程已移除")
    return row


def find(db, ident):
    if not valid_id(ident):
        raise HTTPException(422, "请选择旅行回忆")
    row = db.execute("""SELECT m.*,t.title AS trip_title FROM emoi_trip_memories m
                       JOIN emoi_workspace t ON t.id=m.trip_id
                       WHERE m.id=? AND m.deleted=0 AND t.kind='trip' AND t.scope='shared' AND t.deleted=0""",
                     (ident,)).fetchone()
    if not row:
        raise HTTPException(404, "这条旅行回忆已不可用")
    return row


def resolve_photos(db, ids):
    if not ids:
        return []
    slots = ",".join("?" for _ in ids)
    rows = db.execute(f"SELECT id,attachment FROM emoi_album_photos WHERE id IN ({slots})", ids)
    by_id = {}
    for row in rows:
        media = json.loads(row["attachment"])
        if media.get("kind") == "image":
            by_id[row["id"]] = {"id": row["id"], "attachment": media}
    return [by_id[ident] for ident in ids if ident in by_id]


def view(db, row):
    data = dict(row)
    data.pop("deleted", None)
    data["photos"] = resolve_photos(db, json.loads(row["photos"]))
    return data


def view_list(db, rows):
    items = [view(db, row) for row in rows]
    if not items:
        return items
    slots = ",".join("?" for _ in items)
    mentions = {item["id"]: [] for item in items}
    rows = db.execute(f"""
        SELECT x.memory_id,x.conversation_id,x.latest,x.message_id,v.title,v.kind,v.archived,m.contact_id
        FROM emoi_trip_memory_mentions x JOIN emoi_v2_conversations v ON v.id=x.conversation_id
        LEFT JOIN emoi_v2_members m ON m.conversation_id=v.id AND v.kind='direct'
        WHERE x.memory_id IN ({slots}) ORDER BY x.latest DESC,x.conversation_id
    """, list(mentions))
    for row in rows:
        mentions[row["memory_id"]].append({
            key: row[key] for key in ("conversation_id", "message_id", "contact_id", "latest", "title", "kind", "archived")})
    for item in items:
        item["mentions"] = mentions[item["id"]]
    return items


def note_fields(db, body):
    if not isinstance(body, dict) or type(body.get("version")) is not int or body["version"] < 0:
        raise HTTPException(422, "旅行回忆版本不正确")
    title, note = text(body.get("title"), 140, True), text(body.get("note", ""), 1600)
    date = day(body.get("day"))
    photos, person = body.get("photo_ids", []), body.get("contact_id") or None
    if (not 1970 <= date.year <= 2199 or not isinstance(photos, list) or len(photos) > 4
            or not all(valid_id(ident) for ident in photos) or len(set(photos)) != len(photos)):
        raise HTTPException(422, "请选择有效日期和最多四张相册照片")
    if not (note or photos):
        raise HTTPException(422, "请写下感想、线索，或选一张照片")
    if person and (not valid_id(person) or not db.execute(
            "SELECT 1 FROM emoi_v2_contacts WHERE id=? AND archived=0", (person,)).fetchone()):
        raise HTTPException(422, "请选择有效联系人")
    if len(resolve_photos(db, photos)) != len(photos):
        raise HTTPException(422, "部分照片不可用，请重新选择")
    return title, date.isoformat(), note, json.dumps(photos), person


def card(db, ident, version, conversation):
    if type(version) is not int:
        raise HTTPException(422, "请重新选择回忆")
    row = find(db, ident)
    if row["contact_id"] and (conversation["kind"] != "direct" or not db.execute("""
            SELECT 1 FROM emoi_v2_members WHERE conversation_id=? AND contact_id=?
        """, (conversation["id"], row["contact_id"])).fetchone()):
        raise HTTPException(403, "这条回忆只可以发给指定的联系人")
    if row["version"] != version:
        raise HTTPException(409, "回忆已更新，请重新打开后分享")
    data = view(db, row)
    return {"kind": "trip_memory", "memory_id": ident,
            **{key: data[key] for key in ("trip_id", "trip_title", "title", "day", "note")},
            "items": [photo["attachment"] for photo in data["photos"]]}


def mention(db, memory_id, conversation_id, message_id, stamp):
    db.execute("""INSERT INTO emoi_trip_memory_mentions VALUES(?,?,?,?)
                  ON CONFLICT(memory_id,conversation_id) DO UPDATE SET
                    latest=excluded.latest,message_id=excluded.message_id""",
               (memory_id, conversation_id, stamp, message_id))


def events(db, from_day, through_day, zone):
    rows = db.execute("""
        SELECT m.*,t.title AS trip_title FROM emoi_trip_memories m JOIN emoi_workspace t ON t.id=m.trip_id
        WHERE m.contact_id IS NULL AND m.deleted=0 AND m.day BETWEEN ? AND ?
          AND t.kind='trip' AND t.scope='shared' AND t.deleted=0
    """, (from_day.isoformat(), through_day.isoformat()))
    return [{"kind": "trip_memory", "timestamp": datetime.combine(day(row["day"]), time(12), zone).timestamp(),
             "source_id": row["trip_id"] + ":" + row["id"], "title": row["title"],
             "detail": (row["trip_title"] + (" · " + row["note"] if row["note"] else ""))[:600],
             "attachments": []} for row in rows]


def register(app, auth, connect, now, publish):
    @app.get("/emoi/workspace/trips/{trip_id}/memories")
    def list_trip(trip_id: str, request: Request):
        auth(request)
        with connect() as db:
            parent = trip(db, trip_id)
            rows = db.execute("""SELECT * FROM emoi_trip_memories WHERE trip_id=? AND deleted=0
                               ORDER BY day DESC,created_at DESC LIMIT 24""", (trip_id,))
            items = view_list(db, rows)
        for item in items:
            item["trip_title"] = parent["title"]
        return {"items": items}

    @app.get("/emoi/workspace/trip-memories")
    def list_contact(request: Request, contact_id: str):
        auth(request)
        if not valid_id(contact_id):
            raise HTTPException(422, "请选择联系人")
        with connect() as db:
            rows = db.execute("""SELECT m.*,t.title AS trip_title FROM emoi_trip_memories m
                JOIN emoi_workspace t ON t.id=m.trip_id WHERE m.contact_id=? AND m.deleted=0
                AND t.kind='trip' AND t.scope='shared' AND t.deleted=0
                ORDER BY m.day DESC,m.created_at DESC LIMIT 24""", (contact_id,))
            return {"items": view_list(db, rows)}

    @app.get("/emoi/workspace/trip-memories/{ident}")
    def one(ident: str, request: Request):
        auth(request)
        with connect() as db:
            return {"item": view_list(db, [find(db, ident)])[0]}

    @app.put("/emoi/workspace/trips/{trip_id}/memories/{ident}")
    async def save(trip_id: str, ident: str, request: Request):
        auth(request)
        if not valid_id(ident):
            raise HTTPException(422, "回忆编号不正确")
        body = await request.json()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            trip(db, trip_id)
            fields = note_fields(db, body)
            current = db.execute("SELECT * FROM emoi_trip_memories WHERE id=?", (ident,)).fetchone()
            if current:
                if current["trip_id"] != trip_id or current["deleted"]:
                    raise HTTPException(404, "这条旅行回忆已不可用")
                if fields == tuple(current[k] for k in ("title", "day", "note", "photos", "contact_id")):
                    return {"item": view_list(db, [find(db, ident)])[0]}
                if current["version"] != body["version"]:
                    raise HTTPException(409, "回忆已更新，请刷新后修改")
                db.execute("""UPDATE emoi_trip_memories SET title=?,day=?,note=?,photos=?,contact_id=?,
                              updated_at=?,version=version+1 WHERE id=?""", (*fields, now(), ident))
            else:
                if body["version"] != 0:
                    raise HTTPException(404, "这条旅行回忆已不可用")
                if db.execute("SELECT count(*) FROM emoi_trip_memories WHERE trip_id=? AND deleted=0",
                              (trip_id,)).fetchone()[0] >= 24:
                    raise HTTPException(422, "一趟旅行最多保存 24 条回忆")
                stamp = now()
                db.execute("INSERT INTO emoi_trip_memories VALUES(?,?,?,?,?,?,?,?,?,1,0)",
                           (ident, trip_id, *fields, stamp, stamp))
            result = view_list(db, [find(db, ident)])[0]
        await publish("trip_memory")
        return {"item": result}

    @app.delete("/emoi/workspace/trips/{trip_id}/memories/{ident}")
    async def remove(trip_id: str, ident: str, version: int, request: Request):
        auth(request)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            trip(db, trip_id)
            changed = db.execute("""UPDATE emoi_trip_memories SET deleted=1,version=version+1,updated_at=?
                WHERE id=? AND trip_id=? AND version=? AND deleted=0""", (now(), ident, trip_id, version)).rowcount
            if not changed:
                raise HTTPException(409, "回忆已更新，请刷新后再删除")
        await publish("trip_memory")
        return {"ok": True}
