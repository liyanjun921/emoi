"""Owner-reviewed day, week and month summaries of one private conversation."""
import json
import re
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from fastapi import HTTPException, Request

if __package__:
    from . import emoi_capabilities, emoi_ob_schedule
    from .emoi_group_memory import REVIEW_ROWS, review_answer, review_messages
    from .emoi_ob_digest import private_space_exclusions
else:
    import emoi_capabilities
    import emoi_ob_schedule
    from emoi_group_memory import REVIEW_ROWS, review_answer, review_messages
    from emoi_ob_digest import private_space_exclusions


PERIODS = {"day": "日", "week": "周", "month": "月"}
HISTORY_ROWS = 20


def init(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_ob_period_reviews (
            id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES emoi_v2_conversations(id),
            period TEXT NOT NULL, starts TEXT NOT NULL, ends TEXT NOT NULL, zone TEXT NOT NULL,
            before_id TEXT NOT NULL, source_hash TEXT NOT NULL, next_before TEXT, source_count INTEGER NOT NULL,
            items TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            status TEXT NOT NULL DEFAULT 'draft', bucket TEXT, target TEXT,
            UNIQUE(conversation_id,period,starts,zone,before_id,source_hash)
        )
    """)
    if "source_snapshot" not in {row[1] for row in db.execute("PRAGMA table_info(emoi_ob_period_reviews)")}:
        db.execute("ALTER TABLE emoi_ob_period_reviews ADD COLUMN source_snapshot TEXT")
    db.execute("UPDATE emoi_ob_period_reviews SET status='uncertain' WHERE status='writing'")
    emoi_ob_schedule.init(db)


def bounds(body):
    period, raw, zone = (body.get(key) for key in ("period", "date", "zone"))
    if (not isinstance(period, str) or period not in PERIODS or not isinstance(raw, str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw) or not isinstance(zone, str) or len(zone) > 80):
        raise HTTPException(422, "请选择日、周或月和有效日期、时区")
    try:
        tz = ZoneInfo(zone)
        start = date.fromisoformat(raw)
        if period == "week":
            start -= timedelta(days=start.weekday())
        if period == "month":
            start = start.replace(day=1)
            end = (start + timedelta(days=32)).replace(day=1)
        else:
            end = start + timedelta(days=7 if period == "week" else 1)
        return period, start, end, tz
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        raise HTTPException(422, "日期或时区无效") from None


def source_snapshot(sources):
    return {source["id"]: sha256(source["text"].encode("utf-8")).hexdigest() for source in sources}


def sources_current(db, cid, snapshot):
    if not snapshot:
        return False
    args = ",".join("?" for _ in snapshot)
    rows = db.execute(f"""
        SELECT m.id,coalesce(e.text,m.text) AS text
        FROM emoi_v2_messages m LEFT JOIN emoi_message_edits e ON e.message_id=m.id
        WHERE m.conversation_id=? AND m.id IN ({args}) AND m.deleted_at IS NULL AND m.scene_round IS NULL
    """, (cid, *snapshot))
    return source_snapshot(rows) == snapshot


def view(row):
    result = dict(row)
    result["items"] = json.loads(result["items"])
    result.pop("target")
    result.pop("source_hash")
    result.pop("source_snapshot")
    return result


def register(app, relay, connect, conversation, valid_id):
    root = "/emoi/v2/conversations/{conversation_id}/ob-periods"

    def direct(db, cid):
        room = conversation(db, cid)
        people = db.execute("""
            SELECT p.id,p.model_route,json_extract(p.profile,'$.ob_server') AS server
            FROM emoi_v2_members m JOIN emoi_v2_contacts p ON p.id=m.contact_id
            WHERE m.conversation_id=? AND p.archived=0
        """, (room["id"],)).fetchall()
        if room["kind"] != "direct" or len(people) != 1:
            raise HTTPException(404, "请从联系人的私聊进入时段回顾")
        return people[0]

    def row_for(db, cid, ident):
        row = db.execute("""
            SELECT * FROM emoi_ob_period_reviews WHERE conversation_id=? AND id=?
        """, (cid, valid_id(ident))).fetchone()
        if not row:
            raise HTTPException(404, "找不到这份回顾")
        return row

    async def loop(path, data, timeout):
        secret = relay.get("RELAY_SECRET")
        if not secret or not relay.get("loop_base_url"):
            raise HTTPException(503, "Émoi 的模型和 OB 中转服务尚未连接")
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            response = await client.post(relay["loop_base_url"]() + path, json=data,
                                         headers={"Authorization": "Bearer " + secret})
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError("invalid response")
            return result

    @app.get(root)
    def history(conversation_id: str, request: Request, before: str = ""):
        relay["check_auth"](request)
        cid = valid_id(conversation_id)
        with connect() as db:
            direct(db, cid)
            cutoff = None
            if before:
                row = db.execute("""
                    SELECT rowid FROM emoi_ob_period_reviews WHERE conversation_id=? AND id=?
                """, (cid, valid_id(before))).fetchone()
                if not row:
                    raise HTTPException(422, "分页位置不属于这段私聊")
                cutoff = row[0]
            rows = db.execute("""
                SELECT * FROM emoi_ob_period_reviews WHERE conversation_id=?
                  AND (? IS NULL OR rowid<?)
                ORDER BY rowid DESC LIMIT ?
            """, (cid, cutoff, cutoff, HISTORY_ROWS + 1)).fetchall()
        next_before = rows[HISTORY_ROWS - 1]["id"] if len(rows) > HISTORY_ROWS else None
        return {"reviews": [view(row) for row in rows[:HISTORY_ROWS]], "next_before": next_before}

    @app.post(root)
    async def preview(conversation_id: str, request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "无效的回顾范围")
        return await generate(valid_id(conversation_id), body)

    async def generate(cid, body, claim=None):
        period, start, end, tz = bounds(body)
        before = body.get("before", "")
        before = valid_id(before) if before != "" else ""
        begin_at, end_at = (datetime.combine(day, time.min, tzinfo=tz).isoformat() for day in (start, end))
        lookup = """SELECT * FROM emoi_ob_period_reviews
                    WHERE conversation_id=? AND period=? AND starts=? AND zone=? AND before_id=? AND source_hash=?"""
        with connect() as db:
            if claim and not emoi_ob_schedule.claim_active(db, cid, claim):
                return None
            person = direct(db, cid)
            if not person["model_route"]:
                raise HTTPException(422, "请为该联系人绑定模型")
            cutoff = None
            if before:
                cutoff = db.execute("""
                    SELECT julianday(created_at) AS time, rowid AS seq FROM emoi_v2_messages
                    WHERE conversation_id=? AND id=? AND julianday(created_at)>=julianday(?)
                        AND julianday(created_at)<julianday(?)
                """, (cid, before, begin_at, end_at)).fetchone()
                if not cutoff:
                    raise HTTPException(422, "分页位置不属于该联系人的选定时段")
            sources = [dict(row) for row in db.execute("""
                SELECT m.id,coalesce(e.text,m.text) AS text,m.created_at,m.conversation_id, '私聊' AS scope,
                       CASE WHEN m.author='human' THEN '你' ELSE p.name END AS speaker
                FROM emoi_v2_messages m LEFT JOIN emoi_v2_contacts p ON p.id=m.contact_id
                LEFT JOIN emoi_message_edits e ON e.message_id=m.id
                WHERE m.conversation_id=? AND (m.author='human' OR m.contact_id=?)
                  AND m.deleted_at IS NULL AND m.scene_round IS NULL
                  AND m.delivery NOT IN ('queued','replying') AND length(trim(coalesce(e.text,m.text))) BETWEEN 1 AND 4000
                  AND julianday(m.created_at)>=julianday(?) AND julianday(m.created_at)<julianday(?)
                  AND (? IS NULL OR (julianday(m.created_at),m.rowid)<(?,?))
                ORDER BY julianday(m.created_at) DESC,m.rowid DESC LIMIT ?
            """, (cid, person["id"], begin_at, end_at, cutoff and cutoff["time"], cutoff and cutoff["time"],
                  cutoff and cutoff["seq"], REVIEW_ROWS + 1)).fetchall()]
        if not sources:
            if claim:
                return None
            raise HTTPException(422, "这个时段没有可整理的文字消息")
        size = 0
        count = 0
        for source in sources[:REVIEW_ROWS]:
            size += len(source["text"])
            if size > 60000:
                break
            count += 1
        next_before = sources[count - 1]["id"] if len(sources) > count else None
        sources = list(reversed(sources[:count]))
        snapshot = source_snapshot(sources)
        selection = json.dumps(["visible-sources-v2", person["model_route"], sources], ensure_ascii=False, sort_keys=True)
        key = (cid, period, start.isoformat(), tz.key, before, sha256(selection.encode("utf-8")).hexdigest())
        with connect() as db:
            existing = db.execute(lookup, key).fetchone()
            if existing:
                result = view(existing)
                if result["next_before"] != next_before:
                    db.execute("UPDATE emoi_ob_period_reviews SET next_before=? WHERE id=?",
                               (next_before, result["id"]))
                    result["next_before"] = next_before
                return result
        try:
            result = await loop("/loop/living-generate", {
                "route": person["model_route"],
                "messages": review_messages(sources, "本批次中值得保留的具体事件、约定和待跟进事项", allow_empty=True),
            }, 95)
            items = review_answer(result.get("text"), sources, allow_empty=True)
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "该联系人的模型暂时无法生成回顾") from None
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if claim and not emoi_ob_schedule.claim_active(db, cid, claim):
                return None
            current = direct(db, cid)
            if current["id"] != person["id"] or current["model_route"] != person["model_route"]:
                raise HTTPException(409, "联系人或模型已变更，请重新生成")
            if not sources_current(db, cid, snapshot):
                raise HTTPException(409, "回顾原话已修改或删除，请重新生成")
            db.execute("""
                INSERT OR IGNORE INTO emoi_ob_period_reviews
                  (conversation_id,period,starts,zone,before_id,source_hash,id,ends,next_before,source_count,items,source_snapshot)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
            """, (*key, str(uuid4()), end.isoformat(), next_before, len(sources), json.dumps(items, ensure_ascii=False),
                  json.dumps(snapshot)))
            return view(db.execute(lookup, key).fetchone())

    @app.post(root + "/{review_id}/save")
    async def save(conversation_id: str, review_id: str, request: Request):
        relay["check_auth"](request)
        cid = valid_id(conversation_id)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            person = direct(db, cid)
            row = row_for(db, cid, review_id)
            if row["status"] in ("saved", "uncertain", "writing"):
                return view(row)
            if not emoi_capabilities.permission(db, person["id"], "ob", "write", source="private_period"):
                db.commit()
                raise HTTPException(403, "此联系人没有 OB 写入权限")
            if not sources_current(db, cid, json.loads(row["source_snapshot"] or "{}")):
                raise HTTPException(409, "回顾原话已变化或无法复核，请重新生成回顾再归档")
            items = json.loads(row["items"])
            if not items:
                raise HTTPException(422, "这批没有可保存的回顾条目")
            server = person["server"]
            excluded = private_space_exclusions(db, person["id"])
            if not server or server in excluded:
                raise HTTPException(422, "请先绑定未与其他联系人或群聊共用的 OB 空间")
            db.execute("UPDATE emoi_ob_period_reviews SET status='writing',target=? WHERE id=?", (server, row["id"]))
        unique = {source["id"]: source for item in items for source in item["sources"]}
        evidence = "\n\n".join(f"[{s['created_at']} · {s['speaker']} · {s['id']}]\n{s['text']}" for s in unique.values())
        state, bucket = "uncertain", None
        try:
            receipt = await loop("/loop/group-ob-digest", {
                "server": server, "excluded": excluded, "kind": "private_period",
                "ob_guard": True, "contact_id": person["id"],
                "text": f"{PERIODS[row['period']]}回顾 {row['starts']}（{row['zone']}）\n" + "\n".join(item["text"] for item in items),
                "evidence": evidence,
            }, 35)
            if receipt.get("status") == "saved" and isinstance(receipt.get("bucket"), str) and receipt["bucket"]:
                state, bucket = "saved", receipt["bucket"][:160]
            elif receipt.get("status") in ("offline", "blocked", "unsupported"):
                state = receipt["status"]
        except HTTPException:
            state = "offline"
        except (httpx.HTTPError, ValueError):
            pass
        finally:
            with connect() as db:
                db.execute("UPDATE emoi_ob_period_reviews SET status=?,bucket=? WHERE id=? AND status='writing'",
                           (state, bucket, row["id"]))
        with connect() as db:
            return view(row_for(db, cid, review_id))

    return emoi_ob_schedule.register(app, root, relay, connect, direct, valid_id, generate)
