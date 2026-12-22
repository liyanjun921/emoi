"""Opt-in incremental cross-scene summaries for a contact's private OB space."""
import time
from datetime import datetime
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request

if __package__:
    from .emoi_capabilities import permission
    from .emoi_group_memory import review_answer, review_messages
else:
    from emoi_capabilities import permission
    from emoi_group_memory import review_answer, review_messages


BATCH_SIZE = 16
IDLE_SECONDS = 600
RETRY_SECONDS = 600
ACTIVE = ("waiting", "saved", "nothing_new", "model_error", "offline", "writing", "generating")


def init(db):
    columns = {row[1] for row in db.execute("PRAGMA table_info(emoi_ob_digest)")}
    if columns and "include_private" not in columns:
        db.execute("SAVEPOINT emoi_digest_migration")
        try:
            db.execute("ALTER TABLE emoi_ob_digest RENAME TO emoi_ob_digest_legacy")
            create_table(db)
            db.execute("""
                INSERT INTO emoi_ob_digest (group_id, contact_id, generation, cursor, status, next_at,
                                            updated_at, bucket, source_count, include_private)
                SELECT group_id, contact_id, generation, cursor, status, next_at,
                       updated_at, bucket, source_count, 1
                FROM emoi_ob_digest_legacy
            """)
            db.execute("DROP TABLE emoi_ob_digest_legacy")
        except Exception:
            db.execute("ROLLBACK TO emoi_digest_migration")
            raise
        finally:
            db.execute("RELEASE emoi_digest_migration")
    else:
        create_table(db)
    db.execute("CREATE INDEX IF NOT EXISTS emoi_ob_digest_due ON emoi_ob_digest(next_at, group_id, contact_id)")
    db.execute("UPDATE emoi_ob_digest SET status='uncertain' WHERE status='writing'")
    db.execute("UPDATE emoi_ob_digest SET status='waiting' WHERE status='generating'")


def create_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_ob_digest (
            group_id TEXT NOT NULL, contact_id TEXT NOT NULL, generation TEXT NOT NULL,
            cursor INTEGER NOT NULL, status TEXT NOT NULL, next_at REAL NOT NULL,
            updated_at INTEGER, bucket TEXT, source_count INTEGER NOT NULL DEFAULT 0,
            include_private INTEGER NOT NULL CHECK (include_private IN (0,1)),
            PRIMARY KEY(group_id, contact_id)
        )
    """)

def destination(db, group_id, contact_id):
    person = db.execute("""
        SELECT p.model_route, json_extract(p.profile,'$.ob_server') AS server
        FROM emoi_v2_contacts p
        JOIN emoi_v2_members m ON p.id=m.contact_id
        JOIN emoi_v2_conversations g ON g.id=m.conversation_id
        WHERE p.id=? AND g.id=? AND p.archived=0 AND g.archived=0 AND g.kind='group'
    """, (contact_id, group_id)).fetchone()
    if not person or not person["model_route"] or not person["server"]:
        return None
    excluded = private_space_exclusions(db, contact_id)
    if person["server"] in excluded:
        return None
    return person["server"], person["model_route"], excluded


def private_space_exclusions(db, contact_id):
    other = db.execute("""
        SELECT json_extract(profile,'$.ob_server') AS server FROM emoi_v2_contacts WHERE id<>?
        UNION SELECT json_extract(profile,'$.ob_server') FROM emoi_v2_conversations WHERE kind='group'
    """, (contact_id,)).fetchall()
    return sorted({row[0] for row in other if row[0]})


def pending_sources(db, job, limit=BATCH_SIZE):
    return [dict(row) for row in db.execute("""
        SELECT m.rowid AS position, m.id, coalesce(e.text,m.text) AS text, m.created_at, m.delivery,
            coalesce(m.ob_speaker,p.name,'用户') AS speaker,
            CASE WHEN v.kind='group' THEN '群聊' ELSE '私聊' END AS scope
        FROM emoi_v2_messages m JOIN emoi_v2_conversations v ON v.id=m.conversation_id
        LEFT JOIN emoi_v2_contacts p ON p.id=m.contact_id
        LEFT JOIN emoi_message_edits e ON e.message_id=m.id
        WHERE m.rowid>? AND v.archived=0 AND m.delivery<>'historical' AND m.scene_round IS NULL AND m.deleted_at IS NULL
        AND (m.author='human' OR m.contact_id=?) AND length(trim(coalesce(e.text,m.text))) BETWEEN 1 AND 4000
        AND (v.id=? OR (? AND v.kind='direct' AND EXISTS (
            SELECT 1 FROM emoi_v2_members dm WHERE dm.conversation_id=v.id AND dm.contact_id=?
        )))
        ORDER BY m.rowid LIMIT ?
    """, (job["cursor"], job["contact_id"], job["group_id"], job["include_private"], job["contact_id"], limit)).fetchall()]


def view(row):
    if row is None:
        return {"status": "off", "contact_id": "", "updated_at": None, "bucket": None,
                "source_count": 0, "include_private": True}
    result = {key: row[key] for key in ("status", "contact_id", "updated_at", "bucket", "source_count")}
    return {**result, "include_private": bool(row["include_private"])}


def register(app, relay, connect, conversation):
    root = "/emoi/v2/conversations/{group_id}/ob-digest"

    def group_rows(db, group_id):
        return db.execute("""
            SELECT * FROM emoi_ob_digest WHERE group_id=?
            ORDER BY status='off', coalesce(updated_at,0) DESC, contact_id
        """, (group_id,)).fetchall()

    def get_job(db, group_id, contact_id):
        return db.execute("SELECT * FROM emoi_ob_digest WHERE group_id=? AND contact_id=?",
                          (group_id, contact_id)).fetchone()

    @app.get(root)
    def status(group_id: str, request: Request):
        relay["check_auth"](request)
        with connect() as db:
            room = conversation(db, group_id)
            if room["kind"] != "group":
                raise HTTPException(404, "请在群聊详情管理跨场景总结")
            jobs = group_rows(db, room["id"])
            return {**view(jobs[0] if jobs else None), "jobs": [view(row) for row in jobs]}

    @app.put(root)
    async def configure(group_id: str, request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("enabled")) is not bool:
            raise HTTPException(422, "请选择是否启用自动总结")
        contact_id = body.get("contact_id")
        include_private = body.get("include_private", True)
        if type(include_private) is not bool or (
            contact_id is not None and (not isinstance(contact_id, str) or not contact_id)
        ):
            raise HTTPException(422, "请选择群成员和总结范围")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            room = conversation(db, group_id)
            if room["kind"] != "group":
                raise HTTPException(404, "请在群聊详情管理跨场景总结")
            group_id = room["id"]
            if not body["enabled"] and contact_id is None:
                active = [row for row in group_rows(db, group_id) if row["status"] != "off"]
                if not active:
                    return view(None)
                if len(active) != 1:
                    raise HTTPException(409, "请先选择要关闭自动总结的成员")
                contact_id = active[0]["contact_id"]
            old = get_job(db, group_id, contact_id)
            if old and old["status"] == "writing":
                raise HTTPException(409, "OB 正在写入本批总结，请等回执返回")
            if not body["enabled"]:
                db.execute("""
                    UPDATE emoi_ob_digest SET status='off',generation=? WHERE group_id=? AND contact_id=?
                """, (uuid4().hex, group_id, contact_id))
            else:
                if not contact_id or not destination(db, group_id, contact_id):
                    raise HTTPException(422, "请选一位已绑定模型及独立私聊 OB 的本群成员")
                if not permission(db, contact_id, "ob", "write", source="digest_configuration"):
                    db.commit()
                    raise HTTPException(403, "此联系人没有 OB 写入权限")
                if old and old["status"] == "uncertain":
                    raise HTTPException(409, "请先在 OB 核对上一批回执，再关闭并重新开启")
                if old and old["status"] != "off" and bool(old["include_private"]) != include_private:
                    raise HTTPException(409, "请先关闭此成员的自动总结，再调整范围")
                if old and old["status"] in ACTIVE:
                    return view(old)
                if include_private and db.execute("""
                    SELECT 1 FROM emoi_ob_digest d JOIN emoi_v2_conversations g ON g.id=d.group_id
                    WHERE d.group_id<>? AND d.contact_id=? AND d.include_private=1 AND d.status<>'off'
                    AND (g.archived=0 OR d.status IN ('writing','uncertain'))
                """, (group_id, contact_id)).fetchone():
                    raise HTTPException(409, "此成员的私聊已纳入另一个群的总结，本群可选择只整理群聊")
                if old and old["status"] != "off":
                    db.execute("""
                        UPDATE emoi_ob_digest SET status='waiting',next_at=?,generation=?
                        WHERE group_id=? AND contact_id=?
                    """, (time.time(), uuid4().hex, group_id, contact_id))
                else:
                    cursor = db.execute("SELECT coalesce(max(rowid),0) FROM emoi_v2_messages").fetchone()[0]
                    db.execute("""
                        INSERT OR REPLACE INTO emoi_ob_digest
                            (group_id,contact_id,generation,cursor,status,next_at,include_private)
                        VALUES(?,?,?,?,'waiting',?,?)
                    """, (group_id, contact_id, uuid4().hex, cursor, time.time(), include_private))
            return view(get_job(db, group_id, contact_id))

    def record(job, status, *, cursor=None, bucket=None, count=0):
        with connect() as db:
            db.execute("""
                UPDATE emoi_ob_digest SET status=?,cursor=coalesce(?,cursor),next_at=?,updated_at=?,
                   bucket=coalesce(?,bucket),source_count=CASE WHEN ? IS NULL THEN source_count ELSE ? END
                WHERE group_id=? AND contact_id=? AND generation=?
            """, (status, cursor, time.time() + RETRY_SECONDS, int(time.time()), bucket, cursor, count,
                   job['group_id'], job['contact_id'], job['generation']))

    async def tick():
        key = relay.get('RELAY_SECRET')
        if not key:
            return
        stamp = time.time()
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute("""
                SELECT * FROM emoi_ob_digest WHERE status IN ('waiting','saved','nothing_new','model_error','offline') AND next_at<=?
                ORDER BY next_at,group_id,contact_id LIMIT 1
            """, (stamp,)).fetchone()
            if not job:
                return
            target = destination(db, job['group_id'], job['contact_id'])
            if target is None or not permission(db, job["contact_id"], "ob", "write", source="digest_generation"):
                db.execute("UPDATE emoi_ob_digest SET status='blocked' WHERE group_id=? AND contact_id=?", (job['group_id'], job['contact_id']))
                return
            sources = pending_sources(db, job)
            for index, source in enumerate(sources):
                if source['delivery'] in ('queued', 'replying'):
                    sources = sources[:index]
                    break
            if len(sources) < 4 or len(sources) < BATCH_SIZE and stamp - max(unix_time(row['created_at']) for row in sources) < IDLE_SECONDS:
                db.execute("UPDATE emoi_ob_digest SET next_at=? WHERE group_id=? AND contact_id=?", (stamp + 90, job['group_id'], job['contact_id']))
                return
            db.execute("UPDATE emoi_ob_digest SET status='generating' WHERE group_id=? AND contact_id=?", (job['group_id'], job['contact_id']))
        server, model, excluded = target
        headers = {'Authorization': 'Bearer ' + key}
        base = relay['loop_base_url']()
        try:
            async with httpx.AsyncClient(timeout=95, trust_env=False) as client:
                response = await client.post(base + '/loop/living-generate', json={
                    'route': model, 'messages': review_messages(sources, '近期具体事件、约定或需要延续的事项', allow_empty=True),
                }, headers=headers)
                response.raise_for_status()
                summary = review_answer(response.json().get('text', ''), sources, allow_empty=True)
        except (httpx.HTTPError, ValueError, AttributeError, HTTPException):
            record(job, 'model_error')
            return
        if not summary:
            record(job, 'nothing_new', cursor=sources[-1]['position'])
            return
        cited = {row['id'] for item in summary for row in item['sources']}
        evidence = '\n\n'.join(f"[{row['scope']} · {row['created_at']} · {row['speaker']} · {row['id']}]\n{row['text']}"
                               for row in sources if row['id'] in cited)
        text = '\n'.join(item['text'] for item in summary)
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if (destination(db, job['group_id'], job['contact_id']) != target
                    or not permission(db, job["contact_id"], "ob", "write", source="digest_delivery")):
                db.execute("UPDATE emoi_ob_digest SET status='blocked' WHERE group_id=? AND contact_id=? AND generation=?",
                           (job['group_id'], job['contact_id'], job['generation']))
                return
            if pending_sources(db, job, limit=len(sources)) != sources:
                db.execute("""
                    UPDATE emoi_ob_digest SET status='waiting',next_at=?
                    WHERE group_id=? AND contact_id=? AND generation=? AND status='generating'
                """, (time.time(), job["group_id"], job["contact_id"], job["generation"]))
                return
            if not db.execute("""
                UPDATE emoi_ob_digest SET status='writing' WHERE group_id=? AND contact_id=? AND generation=? AND status='generating'
            """, (job['group_id'], job['contact_id'], job['generation'])).rowcount:
                return
        try:
            async with httpx.AsyncClient(timeout=35, trust_env=False) as client:
                response = await client.post(base + '/loop/group-ob-digest', json={
                    'server': server, 'excluded': excluded, 'text': text, 'evidence': evidence,
                    'ob_guard': True, 'contact_id': job['contact_id'],
                }, headers=headers)
                response.raise_for_status()
                receipt = response.json()
            if not isinstance(receipt, dict):
                raise ValueError('Malformed OB receipt')
            state = receipt.get('status')
            bucket = receipt.get('bucket')
            if state == 'saved' and isinstance(bucket, str) and bucket:
                record(job, 'saved', cursor=sources[-1]['position'], bucket=bucket[:160], count=len(cited))
            elif state in ('offline', 'blocked', 'unsupported'):
                record(job, state)
            else:
                record(job, 'uncertain')
        except (httpx.HTTPError, ValueError):
            record(job, 'uncertain')

    return tick


def unix_time(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError, OverflowError):
        return 0
