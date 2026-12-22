"""Durable, owner-triggered image jobs that reuse contact media connections."""
import asyncio
import json
import logging
import re
from datetime import datetime, timezone
import sqlite3
import time
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

try:
    from . import emoi_gemini_image, emoi_worldbooks
    from .emoi_contacts import clean_text, connect, valid_id
except ImportError:
    import emoi_gemini_image
    import emoi_worldbooks
    from emoi_contacts import clean_text, connect, valid_id

SIZES = ("", "1024x1024", "1536x1024", "1024x1536", "1792x1024", "1024x1792")
QUALITIES = ("", "auto", "low", "medium", "high", "standard", "hd")
MAX_REFERENCES = 4
# Longer than the provider timeout to avoid retrying a request that is still in flight.
LEASE_SECONDS = 150
MAX_RUNNING = 2
MAX_WAITING = 30


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_image_jobs (
            id TEXT PRIMARY KEY, contact_id TEXT REFERENCES emoi_v2_contacts(id),
            request TEXT NOT NULL, parameters TEXT NOT NULL, status TEXT NOT NULL,
            created_at REAL NOT NULL, updated_at REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 1,
            attachment TEXT, error TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS emoi_image_jobs_recent ON emoi_image_jobs(created_at DESC);
        CREATE INDEX IF NOT EXISTS emoi_image_jobs_role ON emoi_image_jobs(contact_id,created_at DESC);
    """)
    db.execute("BEGIN IMMEDIATE")
    columns = {row[1] for row in db.execute("PRAGMA table_info(emoi_image_jobs)")}
    for name, definition in (("lease_id", "TEXT"), ("lease_until", "REAL"),
                             ("dispatch_started", "INTEGER NOT NULL DEFAULT 1")):
        if name not in columns:
            db.execute(f"ALTER TABLE emoi_image_jobs ADD COLUMN {name} {definition}")
    db.execute("""
        CREATE INDEX IF NOT EXISTS emoi_image_job_queue ON emoi_image_jobs(status,created_at,id)
    """)


def claim(path):
    """Obtain one finite lease across all workers sharing this SQLite database."""
    with connect(path) as db:
        stamp = time.time()
        if not db.execute("""SELECT 1 FROM emoi_image_jobs WHERE status='queued'
            OR (status='running' AND lease_until IS NULL) OR lease_until<=? LIMIT 1""", (stamp,)).fetchone():
            return None
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            UPDATE emoi_image_jobs SET status=CASE WHEN dispatch_started=1 THEN 'interrupted' ELSE 'queued' END,
                updated_at=?,lease_id=NULL,lease_until=NULL,
                error=CASE WHEN dispatch_started=1 THEN '服务中断，供应商结果未知。确认后可以重试' ELSE '' END
            WHERE status='running' AND (lease_until IS NULL OR lease_until<=?)
        """, (stamp, stamp))
        db.execute("""UPDATE emoi_image_jobs SET lease_id=NULL,lease_until=NULL
                      WHERE status='cancelled' AND lease_until<=?""", (stamp,))
        active = db.execute("SELECT count(*) FROM emoi_image_jobs WHERE lease_until>?", (stamp,)).fetchone()[0]
        if active >= MAX_RUNNING:
            return None
        next_job = db.execute("""
            SELECT id FROM emoi_image_jobs WHERE status='queued' ORDER BY updated_at,created_at,id LIMIT 1
        """).fetchone()
        if not next_job:
            return None
        return db.execute("""
            UPDATE emoi_image_jobs SET status='running',updated_at=?,lease_id=?,lease_until=?,dispatch_started=0
            WHERE id=? RETURNING *
        """, (stamp, uuid4().hex, stamp + LEASE_SECONDS, next_job["id"])).fetchone()


def view(row):
    parameters = json.loads(row["parameters"])
    parameters.pop("route_base", None)
    return {"id": row["id"], "contact_id": row["contact_id"],
            "parameters": parameters, "status": row["status"],
            "created_at": row["created_at"], "updated_at": row["updated_at"], "attempts": row["attempts"],
            "attachment": json.loads(row["attachment"]) if row["attachment"] else None, "error": row["error"]}


def register(app, relay, media_config, reference, generate):
    path = relay["DB_PATH"]
    auth = relay["check_auth"]
    route = "/emoi/v2/image-studio/jobs"

    def find(db, ident):
        row = db.execute("SELECT * FROM emoi_image_jobs WHERE id=?", (valid_id(ident),)).fetchone()
        if not row:
            raise HTTPException(404, "没有该生图任务")
        return row

    def prepare(db, body):
        contact_id = valid_id(body["contact_id"]) if body.get("contact_id") else None
        person = None
        if contact_id:
            person = db.execute("SELECT profile FROM emoi_v2_contacts WHERE id=? AND archived=0", (contact_id,)).fetchone()
            if not person:
                raise HTTPException(404, "联系人不存在")
        profile = json.loads(person[0]) if person else {}
        connection = body.get("connection") or profile.get("image_connection")
        if not isinstance(connection, str) or not re.fullmatch(r"[a-f0-9]{32}", connection):
            raise HTTPException(422, "请选择有效的生图线路")
        config = media_config(db, connection)
        if config["provider"] != "images":
            raise HTTPException(422, "请选择生图线路")
        include_anchor = body.get("use_anchor", False)
        if type(include_anchor) is not bool:
            raise HTTPException(422, "参考图选项不正确")
        extras = body.get("references", [])
        if not isinstance(extras, list) or len(extras) > MAX_REFERENCES or any(not isinstance(item, str) for item in extras):
            raise HTTPException(422, "最多提交 4 张参考图")
        if include_anchor:
            anchor = profile.get("face_reference")
            if not anchor:
                raise HTTPException(422, "该联系人没有设置生图参考图")
            extras = [anchor["url"].rsplit("/", 1)[-1], *extras]
        extras = list(dict.fromkeys(extras))
        if len(extras) > MAX_REFERENCES:
            raise HTTPException(422, "含联系人参考图在内最多 4 张")
        size, quality = body.get("size", ""), body.get("quality", "")
        if not isinstance(size, str) or not isinstance(quality, str):
            raise HTTPException(422, "尺寸或画质选项不正确")
        protocol = config.get("image_protocol", "openai")
        if protocol == "gemini":
            emoi_gemini_image.validate_options({"size":size, "quality":quality})
        elif size not in SIZES or quality not in QUALITIES:
            raise HTTPException(422, "尺寸或画质选项不正确")
        negative = clean_text(body.get("negative", ""), 1500)
        if negative and config.get("negative_prompt") is not True:
            raise HTTPException(422, "该线路未配置原生负向提示词支持")
        return {
            "connection": connection, "model": config["model"], "route_base": config["base_url"], "image_protocol": protocol,
            "prompt": clean_text(body.get("prompt"), 6000, True), "negative": negative,
            "size": size, "quality": quality, "references": [reference(item) for item in extras],
            "use_anchor": include_anchor,
        }

    async def run(job):
        error, upload, status = "", None, "failed"
        params = json.loads(job["parameters"])
        dispatch = False
        section, decision = "", None
        try:
            with connect(path) as db:
                dispatch = db.execute("""UPDATE emoi_image_jobs SET dispatch_started=1
                    WHERE id=? AND lease_id=? AND status='running' AND lease_until>?""",
                    (job["id"], job["lease_id"], time.time())).rowcount
            if not dispatch:
                return
            if job["contact_id"]:
                with connect(path) as db:
                    person = db.execute("SELECT id,profile FROM emoi_v2_contacts WHERE id=? AND archived=0",
                                        (job["contact_id"],)).fetchone()
                    if not person:
                        raise HTTPException(409, "联系人已停用")
                    section, decision = emoi_worldbooks.resolve(
                        db, person, params["prompt"], "image_studio", max_length=6000 - len(params["prompt"]),
                    )
            options = {name: value for name, value in (("size", params["size"]),
                        ("quality", params["quality"]), ("negative_prompt", params["negative"])) if value}
            upload = await asyncio.wait_for(generate(params["connection"], params["prompt"] + section,
                                    params["references"], options=options,
                                    expected_route=(params["model"], params["route_base"], params.get("image_protocol", "openai"))), timeout=100)
            status = "done"
            if decision is not None:
                try:
                    with connect(path) as db:
                        emoi_worldbooks.record_direct_receipt(
                            db, job["contact_id"], job["id"], section, purpose="image_studio", decision=decision,
                        )
                except sqlite3.Error:
                    logging.getLogger(__name__).warning("Émoi image worldbook receipt not recorded")
        except HTTPException as exc:
            error = str(exc.detail)[:180]
        except httpx.HTTPStatusError as exc:
            error = f"生图服务返回 HTTP {exc.response.status_code}"
        except (httpx.RequestError, OSError, TimeoutError, ValueError):
            error = "未收到可用生图结果，请检查线路或稍后重试"
        except asyncio.CancelledError:
            status = "interrupted"
            error = "服务中断，供应商结果未知。确认后可以重试"
            raise
        finally:
            with connect(path) as db:
                if dispatch:
                    db.execute("""
                        UPDATE emoi_image_jobs SET status=?,attachment=?,error=?,updated_at=?,lease_id=NULL,lease_until=NULL
                        WHERE id=? AND lease_id=? AND status='running'
                    """, (status, json.dumps(upload) if upload else None,
                          error or ("" if upload else "任务执行异常"), time.time(), job["id"], job["lease_id"]))
                db.execute("""UPDATE emoi_image_jobs SET lease_id=NULL,lease_until=NULL
                              WHERE id=? AND lease_id=? AND status='cancelled'""", (job["id"], job["lease_id"]))

    async def watch():
        running = {}
        try:
            while True:
                for ident, task in list(running.items()):
                    if task.done():
                        running.pop(ident)
                        if not task.cancelled() and task.exception():
                            logging.getLogger(__name__).warning("Émoi image job execution interrupted")
                try:
                    with connect(path) as db:
                        cancelled = {row[0] for row in db.execute("""
                            SELECT id FROM emoi_image_jobs WHERE status='cancelled' AND lease_id IS NOT NULL
                        """)}
                    for ident in cancelled.intersection(running):
                        running[ident].cancel()
                    while len(running) < MAX_RUNNING:
                        job = claim(path)
                        if job is None:
                            break
                        running[job["id"]] = asyncio.create_task(run(job))
                except sqlite3.Error:
                    logging.getLogger(__name__).warning("Émoi image queue will retry polling")
                await asyncio.sleep(0.5)
        finally:
            for task in running.values():
                task.cancel()
            await asyncio.gather(*running.values(), return_exceptions=True)

    def check_queue(db):
        if db.execute("SELECT count(*) FROM emoi_image_jobs WHERE status='queued'").fetchone()[0] >= MAX_WAITING:
            raise HTTPException(429, "生图队列已满，请稍候")

    @app.get(route)
    def list_jobs(request: Request, contact_id: str = ""):
        auth(request)
        contact = valid_id(contact_id) if contact_id else ""
        with connect(path) as db:
            rows = db.execute("""
                SELECT * FROM emoi_image_jobs WHERE (?='' OR contact_id=?) ORDER BY created_at DESC LIMIT 100
            """, (contact, contact))
            return {"jobs": [view(row) for row in rows]}

    @app.post(route)
    async def submit(request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "任务格式无效")
        ident = valid_id(body.get("id")) if body.get("id") else str(uuid4())
        payload = json.dumps({key: body.get(key) for key in
                              ("contact_id", "connection", "use_anchor", "prompt", "negative", "size", "quality", "references")},
                             ensure_ascii=False, sort_keys=True)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM emoi_image_jobs WHERE id=?", (ident,)).fetchone()
            if existing:
                if existing["request"] != payload:
                    raise HTTPException(409, "这个任务编号已使用")
                return {"job": view(existing)}
            check_queue(db)
            params = prepare(db, body)
            params["connection_name"] = media_config(db, params["connection"])["name"]
            stamp = time.time()
            contact = valid_id(body["contact_id"]) if body.get("contact_id") else None
            db.execute("""
                INSERT INTO emoi_image_jobs(id,contact_id,request,parameters,status,created_at,updated_at)
                VALUES(?,?,?,?,'queued',?,?)
            """, (ident, contact, payload, json.dumps(params, ensure_ascii=False), stamp, stamp))
            job = find(db, ident)
        return JSONResponse({"job": view(job)}, status_code=202)

    @app.post(route + "/{job_id}/retry")
    async def retry(job_id: str, request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("attempts")) is not int:
            raise HTTPException(422, "请刷新任务后重试")
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = find(db, job_id)
            if row["attempts"] == body["attempts"] + 1:
                return {"job": view(row)}
            if row["status"] not in ("failed", "interrupted") or row["attempts"] != body["attempts"]:
                raise HTTPException(409, "任务状态已更改，请刷新")
            check_queue(db)
            db.execute("""
                UPDATE emoi_image_jobs SET status='queued',attempts=attempts+1,error='',updated_at=? WHERE id=?
            """, (time.time(), row["id"]))
            job = find(db, job_id)
        return JSONResponse({"job": view(job)}, status_code=202)


    @app.post(route + "/{job_id}/cancel")
    async def cancel(job_id: str, request: Request):
        auth(request)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            job = find(db, job_id)
            if job["status"] == "cancelled":
                return {"job": view(job)}
            if job["status"] not in ("queued", "running"):
                raise HTTPException(409, "只能取消排队或生成中的任务")
            db.execute("UPDATE emoi_image_jobs SET status='cancelled',updated_at=? WHERE id=?",
                       (time.time(), job["id"]))
            return {"job": view(find(db, job_id))}


    @app.post(route + "/{job_id}/album")
    async def save_to_album(job_id: str, request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "请选择一个相册")
        album_id = valid_id(body.get("album_id"))
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            job = find(db, job_id)
            if job["status"] != "done" or not job["attachment"]:
                raise HTTPException(409, "任务尚未生成作品")
            if not db.execute("SELECT 1 FROM emoi_photo_albums WHERE id=?", (album_id,)).fetchone():
                raise HTTPException(404, "相册不存在")
            existing = db.execute("""
                SELECT id FROM emoi_album_photos WHERE album_id=?
                AND json_extract(attachment,'$.url')=json_extract(?,'$.url')
            """, (album_id, job["attachment"])).fetchone()
            if existing:
                return {"id": existing["id"]}
            ident = str(uuid4())
            db.execute("""
                INSERT INTO emoi_album_photos(id,album_id,attachment,contact_id,created_at) VALUES(?,?,?,?,?)
            """, (ident, album_id, job["attachment"], job["contact_id"], datetime.now(timezone.utc).isoformat()))
            return {"id": ident}

    return watch
