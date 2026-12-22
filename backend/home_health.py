"""Private daily health records and a restricted Mi Band daily-rollup adapter."""
import hmac
import json
import math
import os
import time
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, Request

try:
    from .emoi_capabilities import permission
except ImportError:
    from emoi_capabilities import permission

# Bounds guard storage and unit mistakes. They do not classify a measurement.
METRICS = {
    "weight": ("体重", "kg", 0.1, 1000),
    "cycle": ("经期记录", "", 0, 1),
    "steps": ("步数", "步", 0, 250000),
    "heart_rate": ("心率", "次/分", 1, 400),
    "activity": ("活动", "分钟", 0, 1440),
    "sleep": ("睡眠", "分钟", 0, 1440),
}
BAND_METRICS = {"steps", "heart_rate", "activity", "sleep"}


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_health_daily (
            day TEXT NOT NULL, metric TEXT NOT NULL, source TEXT NOT NULL, value REAL NOT NULL,
            observed_at REAL NOT NULL, updated_at REAL NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY(day,metric,source)
        );
    """)


def day_key(value):
    try:
        result = date.fromisoformat(value)
        if result.isoformat() != value or not 1900 <= result.year <= 2200:
            raise ValueError
        return value
    except (TypeError, ValueError):
        raise HTTPException(422, "请选择有效日期") from None


def metric_value(metric, value):
    if not isinstance(metric, str) or metric not in METRICS or type(value) not in (int, float):
        raise HTTPException(422, "请选择健康指标和数值")
    _, _, low, high = METRICS[metric]
    if not low <= value <= high or metric != "weight" and int(value) != value:
        raise HTTPException(422, "请检查输入单位和数值")
    return value


def sync_key():
    value = os.environ.get("EMOI_HEALTH_SYNC_TOKEN", "")
    return value if len(value) >= 32 and value.isascii() else ""


def register(app, relay, connect, active_contact, ask):
    root = "/emoi/workspace/health"
    auth = relay["check_auth"]

    @app.get(root)
    def records(request: Request, start: date | None = None, end: date | None = None):
        auth(request)
        today = datetime.now(timezone.utc).date()
        end = end or today
        start = start or end - timedelta(days=29)
        if not 0 <= (end - start).days <= 365:
            raise HTTPException(422, "日期范围最多 366 天")
        with connect() as db:
            rows = db.execute("""SELECT * FROM emoi_health_daily WHERE day BETWEEN ? AND ?
                ORDER BY day DESC,metric,source""", (start.isoformat(), end.isoformat())).fetchall()
            last_sync = db.execute("SELECT max(updated_at) FROM emoi_health_daily WHERE source='mi_band_7'").fetchone()[0]
        return {"items":[dict(row) for row in rows], "metrics":METRICS,
                "device":{"adapter_configured":bool(sync_key()),"last_sync":last_sync}}

    @app.put(root + "/manual/{day}/{metric}")
    async def manual(day: str, metric: str, request: Request):
        auth(request)
        day_key(day)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("revision")) is not int:
            raise HTTPException(422, "请提供记录版本")
        value = metric_value(metric, body.get("value"))
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT revision FROM emoi_health_daily WHERE day=? AND metric=? AND source='manual'",
                               (day, metric)).fetchone()
            if (prior[0] if prior else 0) != body["revision"]:
                raise HTTPException(409, "记录已经变化，请刷新")
            stamp = time.time()
            db.execute("""
                INSERT INTO emoi_health_daily VALUES(?,?,'manual',?,?,?,1)
                ON CONFLICT(day,metric,source) DO UPDATE SET value=excluded.value,observed_at=excluded.observed_at,
                    updated_at=excluded.updated_at,revision=revision+1
            """, (day, metric, value, stamp, stamp))
            row = db.execute("SELECT * FROM emoi_health_daily WHERE day=? AND metric=? AND source='manual'",
                             (day, metric)).fetchone()
        return {"item":dict(row)}

    @app.delete(root + "/manual/{day}/{metric}")
    def remove(day: str, metric: str, revision: int, request: Request):
        auth(request)
        day_key(day)
        with connect() as db:
            deleted = db.execute("DELETE FROM emoi_health_daily WHERE day=? AND metric=? AND source='manual' AND revision=?",
                                 (day, metric, revision)).rowcount
            if not deleted:
                raise HTTPException(409, "记录已经变化，请刷新")
        return {"deleted":True}

    @app.post("/emoi/health/mi-band/daily-batch")
    async def band_sync(request: Request):
        key = sync_key()
        if not key:
            raise HTTPException(503, "设备接收端未配置")
        header = request.headers.get("authorization", "").encode("utf-8")
        if not hmac.compare_digest(header, ("Bearer "+key).encode()):
            raise HTTPException(401, "设备授权无效")
        raw = bytearray()
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 64000:
                raise HTTPException(413, "设备数据包过大")
        try:
            body = json.loads(raw)
        except (UnicodeError, ValueError):
            raise HTTPException(422, "设备数据格式无效") from None
        rows = body.get("records") if isinstance(body, dict) and body.get("device") == "mi_band_7" else None
        if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
            raise HTTPException(422, "请选择受支持的设备和 1–100 条日汇总")
        stamp = time.time()
        batch = []
        for row in rows:
            metric = row.get("metric") if isinstance(row, dict) else None
            if not isinstance(metric, str) or metric not in BAND_METRICS:
                raise HTTPException(422, "设备未声明此指标")
            measured = row.get("observed_at")
            if type(measured) not in (int,float) or not 0 < measured <= stamp + 300 or not math.isfinite(measured):
                raise HTTPException(422, "设备时间戳无效")
            batch.append((day_key(row.get("day")),metric,metric_value(metric,row.get("value")),measured,stamp))
        with connect() as db:
            cursor = db.executemany("""
                INSERT INTO emoi_health_daily VALUES(?,?,'mi_band_7',?,?,?,1)
                ON CONFLICT(day,metric,source) DO UPDATE SET value=excluded.value,observed_at=excluded.observed_at,
                    updated_at=excluded.updated_at,revision=revision+1 WHERE excluded.observed_at>observed_at
            """, batch)
        return {"accepted":cursor.rowcount}

    @app.post(root + "/summary")
    async def summary(request: Request):
        auth(request)
        body = await request.json()
        metrics = body.get("metrics") if isinstance(body, dict) else None
        if (not isinstance(metrics, list) or not 1 <= len(metrics) <= len(METRICS)
                or any(not isinstance(metric,str) or metric not in METRICS for metric in metrics)):
            raise HTTPException(422, "请选择要汇总的指标")
        day = day_key(body.get("day"))
        scope = ["summary", *dict.fromkeys(metrics)]

        def can_read(db, contact):
            return all(permission(db, contact, "health", operation, fallback=False, source="health_summary")
                       for operation in scope)

        with connect() as db:
            person = active_contact(db, body.get("contact_id"))
            allowed = can_read(db, person["id"])
            selected = [dict(row) for row in db.execute("""
                SELECT metric, source, value FROM emoi_health_daily WHERE day=?
                ORDER BY metric,source
            """, (day,)) if row["metric"] in metrics] if allowed else []
        if not allowed:
            raise HTTPException(403, "该联系人需要这份摘要和相应指标的授权")
        if not selected:
            raise HTTPException(422, "这一天没有所选数据")
        for row in selected:
            row["label"], row["unit"], *_ = METRICS[row["metric"]]
        messages = [{"role":"system","content":"只整理用户选中的当天健康数值，标明手动或设备来源。"
                     "只描述记录。不诊断，不推断原因，不给出医疗建议。"},
                    {"role":"user","content":json.dumps({"date":day,"records":selected},ensure_ascii=False)}]
        answer = await ask(person, messages, private_context=False)
        with connect() as db:
            allowed = can_read(db, person["id"])
        if not allowed:
            raise HTTPException(403, "摘要生成期间授权已撤销")
        return {"text":answer[:2500],"day":day}
