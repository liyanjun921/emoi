"""Server-side schedules for private OB review drafts."""
import asyncio
import logging
import re
import sqlite3
import time
from datetime import datetime, time as clock_time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, Request

SCAN_SECONDS = 15
LEASE_SECONDS = 180
RETRY_SECONDS = (5 * 60, 30 * 60)


def init(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_ob_schedules (
            conversation_id TEXT PRIMARY KEY REFERENCES emoi_v2_conversations(id),
            period TEXT NOT NULL, zone TEXT NOT NULL, clock TEXT NOT NULL,
            next_at REAL NOT NULL, lease_until REAL NOT NULL DEFAULT 0, claim TEXT,
            run_date TEXT, cursor TEXT NOT NULL DEFAULT '', batches INTEGER NOT NULL DEFAULT 0,
            failures INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'waiting',
            last_date TEXT, last_batches INTEGER, last_status TEXT
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS emoi_ob_schedules_due ON emoi_ob_schedules(next_at)")


def schedule_slots(period, zone, clock, stamp):
    """Return the latest local boundary date and the next scheduled timestamp."""
    tz = ZoneInfo(zone)
    when = clock_time.fromisoformat(clock)
    today = datetime.fromtimestamp(stamp, tz).date()
    if period == "day":
        current = today
        previous, following = current - timedelta(days=1), current + timedelta(days=1)
    elif period == "week":
        current = today - timedelta(days=today.weekday())
        previous, following = current - timedelta(days=7), current + timedelta(days=7)
    else:
        current = today.replace(day=1)
        previous = (current - timedelta(days=1)).replace(day=1)
        following = (current + timedelta(days=32)).replace(day=1)
    boundary = datetime.combine(current, when, tzinfo=tz).timestamp()
    if stamp < boundary:
        return previous, boundary
    return current, datetime.combine(following, when, tzinfo=tz).timestamp()


def claim_active(db, cid, claim):
    return db.execute("SELECT 1 FROM emoi_ob_schedules WHERE conversation_id=? AND claim=?",
                      (cid, claim)).fetchone() is not None


def view(db, cid):
    row = db.execute("""
        SELECT period,zone,clock,next_at,status,last_date,last_batches,last_status
        FROM emoi_ob_schedules WHERE conversation_id=?
    """, (cid,)).fetchone()
    return dict(row) if row else {"period": "off", "clock": "08:00", "status": "off"}


def register(app, root, relay, connect, direct, valid_id, generate):
    path = root + "/schedule"

    @app.get(path)
    def schedule(conversation_id: str, request: Request):
        relay["check_auth"](request)
        cid = valid_id(conversation_id)
        with connect() as db:
            direct(db, cid)
            return view(db, cid)

    @app.put(path)
    async def configure(conversation_id: str, request: Request):
        relay["check_auth"](request)
        cid = valid_id(conversation_id)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "无效的定时设置")
        period, zone, clock = (body.get(key) for key in ("period", "zone", "clock"))
        if period not in ("off", "day", "week", "month"):
            raise HTTPException(422, "请选择关闭、每天、每周或每月")
        if period != "off":
            if not isinstance(clock, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", clock):
                raise HTTPException(422, "请填写有效的生成时间")
            if not isinstance(zone, str) or len(zone) > 80:
                raise HTTPException(422, "请填写有效的时区")
            try:
                _, next_at = schedule_slots(period, zone, clock, time.time())
            except (ZoneInfoNotFoundError, ValueError):
                raise HTTPException(422, "请填写有效的时区") from None

        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            person = direct(db, cid)
            if period == "off":
                db.execute("DELETE FROM emoi_ob_schedules WHERE conversation_id=?", (cid,))
            else:
                if not person["model_route"]:
                    raise HTTPException(422, "请为该联系人绑定模型")
                db.execute("""
                    INSERT INTO emoi_ob_schedules(conversation_id,period,zone,clock,next_at) VALUES(?,?,?,?,?)
                    ON CONFLICT(conversation_id) DO UPDATE SET period=excluded.period,zone=excluded.zone,
                        clock=excluded.clock,next_at=excluded.next_at,status='waiting',
                        run_date=NULL,cursor='',batches=0,failures=0,claim=NULL,lease_until=0,
                        last_date=NULL,last_batches=NULL,last_status=NULL
                    WHERE emoi_ob_schedules.period<>excluded.period OR emoi_ob_schedules.zone<>excluded.zone
                        OR emoi_ob_schedules.clock<>excluded.clock
                """, (cid, period, zone, clock, next_at))
            return view(db, cid)

    async def tick():
        stamp = time.time()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("""
                SELECT s.* FROM emoi_ob_schedules s
                JOIN emoi_v2_conversations c ON c.id=s.conversation_id AND c.archived=0
                WHERE s.next_at<=? AND s.lease_until<=? ORDER BY s.next_at,s.rowid LIMIT 1
            """, (stamp, stamp)).fetchone()
            if not job:
                return
            cid = job["conversation_id"]
            slot, _ = schedule_slots(job["period"], job["zone"], job["clock"], stamp)
            run_date = job["run_date"] or (slot - timedelta(days=1)).isoformat()
            claim = uuid4().hex
            db.execute("""
                UPDATE emoi_ob_schedules SET claim=?,lease_until=?,run_date=?,status='generating'
                WHERE conversation_id=?
            """, (claim, stamp + LEASE_SECONDS, run_date, cid))

        failed = False
        try:
            review = await generate(cid, {"period": job["period"], "zone": job["zone"],
                                          "date": run_date, "before": job["cursor"]}, claim)
        except HTTPException:
            review, failed = None, True

        stamp = time.time()
        cursor = review["next_before"] if review else None
        batches = job["batches"] + int(review is not None)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not claim_active(db, cid, claim):
                return
            if cursor:
                db.execute("""
                    UPDATE emoi_ob_schedules SET next_at=?,status='generating',cursor=?,batches=?,
                        failures=0,claim=NULL,lease_until=0 WHERE conversation_id=?
                """, (stamp, cursor, batches, cid))
            elif failed and job["failures"] < len(RETRY_SECONDS):
                db.execute("""
                    UPDATE emoi_ob_schedules SET next_at=?,status='retry',failures=failures+1,
                        claim=NULL,lease_until=0 WHERE conversation_id=?
                """, (stamp + RETRY_SECONDS[job["failures"]], cid))
            else:
                _, next_at = schedule_slots(job["period"], job["zone"], job["clock"], stamp)
                outcome = "failed" if failed else "ready" if batches else "empty"
                db.execute("""
                    UPDATE emoi_ob_schedules SET next_at=?,status='waiting',run_date=NULL,cursor='',
                        batches=0,failures=0,claim=NULL,lease_until=0,
                        last_date=?,last_batches=?,last_status=? WHERE conversation_id=?
                """, (next_at, run_date, batches, outcome, cid))

    async def watch():
        while True:
            try:
                await tick()
            except (sqlite3.Error, ValueError, OSError):
                logging.getLogger(__name__).warning("Émoi private review schedule could not advance")
            await asyncio.sleep(SCAN_SECONDS)

    return {"tick": tick, "watch": watch}
