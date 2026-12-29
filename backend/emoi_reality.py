"""Owner-visible browser and Android device status shared by both Émoi modes."""
import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator


if __package__:
    from .vendor.aionshome.device_context import DeviceContextStore
    from . import emoi_capabilities as capabilities
else:
    from vendor.aionshome.device_context import DeviceContextStore
    import emoi_capabilities as capabilities


ROOT = "/emoi/reality/devices"
ONLINE_SECONDS = 150
ACTIVITY_MINUTES = 8 * 60
REPORTER_SECONDS = 30 * 86400


class DeviceReading(BaseModel):
    model_config = ConfigDict(extra="forbid")
    battery: int | None = Field(default=None, strict=True, ge=0, le=100)
    charging: bool | None = Field(default=None, strict=True)


class EnvironmentReading(DeviceReading):
    posture: Literal["portrait","portrait_upside_down","landscape_left","landscape_right","landscape","face_up","face_down","tilted"] | None = None
    motion: Literal["still","slight","moving","strong"] | None = None
    light: Literal["pitch_dark","dark","dim","indoor_soft","indoor_bright","outdoor","normal","bright"] | None = None


class ReporterReading(EnvironmentReading):
    screen_on: bool | None = Field(default=None, strict=True)
    foreground_app: str | None = Field(default=None, max_length=180, pattern=r'^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$')
    pc_state: Literal["active", "idle"] | None = None

    @model_validator(mode="after")
    def validate_source(self):
        if self.pc_state is not None and any(x is not None for x in (self.screen_on, self.foreground_app, self.posture, self.motion, self.light)):
            raise ValueError("PC 和 Android 采样必须分别上报")
        return self


class DeviceEnrollment(DeviceReading):
    id: UUID
    label: str = Field(min_length=1, max_length=40)


class ActivityPreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)


class ApproximateLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=-90, le=90, strict=True, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, strict=True, allow_inf_nan=False)


class LocationStart(ApproximateLocation):
    minutes: Literal[15, 30, 60]


class LocationUpdate(ApproximateLocation):
    session_id: UUID


def init(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_reality_devices (
            id TEXT PRIMARY KEY, label TEXT NOT NULL, battery INTEGER, charging INTEGER, last_seen INTEGER NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_reality_locations (
            device_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, expires_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL
        )
    """)

    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_reality_environment (
            device_id TEXT PRIMARY KEY, updated_at INTEGER NOT NULL, posture TEXT, motion TEXT, light TEXT
        );
        CREATE TABLE IF NOT EXISTS emoi_reality_activity_settings (device_id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS emoi_reality_activity (
            device_id TEXT NOT NULL, minute INTEGER NOT NULL, PRIMARY KEY(device_id, minute)
        );
        CREATE INDEX IF NOT EXISTS emoi_reality_activity_minute ON emoi_reality_activity(minute);
        CREATE TABLE IF NOT EXISTS emoi_reality_app_settings (device_id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS emoi_reality_app_activity (
            device_id TEXT NOT NULL, minute INTEGER NOT NULL, screen_on INTEGER NOT NULL, app TEXT,
            PRIMARY KEY(device_id, minute)
        );
        CREATE INDEX IF NOT EXISTS emoi_reality_app_minute ON emoi_reality_app_activity(minute);
        CREATE TABLE IF NOT EXISTS emoi_reality_pc_activity (
            device_id TEXT NOT NULL, minute INTEGER NOT NULL, state TEXT NOT NULL,
            PRIMARY KEY(device_id, minute)
        );
        CREATE INDEX IF NOT EXISTS emoi_reality_pc_minute ON emoi_reality_pc_activity(minute);
        CREATE TABLE IF NOT EXISTS emoi_reality_reporters (
            device_id TEXT PRIMARY KEY, digest TEXT NOT NULL, expires_at INTEGER NOT NULL
        );
    """)


def location_view(row):
    if row is None or row["expires_at"] is None:
        return None
    return {field: row[field] for field in ("session_id", "expires_at", "updated_at", "latitude", "longitude")}


def forget_expired(db, now):
    db.execute("DELETE FROM emoi_reality_locations WHERE expires_at<=?", (now,))


def prune_activity(db, current):
    db.execute("DELETE FROM emoi_reality_environment WHERE updated_at<=?", (current*60 - ONLINE_SECONDS,))
    cutoff = (current - ACTIVITY_MINUTES,)
    db.execute("DELETE FROM emoi_reality_activity WHERE minute<=?", cutoff)
    db.execute("DELETE FROM emoi_reality_app_activity WHERE minute<=?", cutoff)
    db.execute("DELETE FROM emoi_reality_pc_activity WHERE minute<=?", cutoff)


def record_device(db, device_id, body, now, *, pc=False):
    if pc:
        changed = db.execute("UPDATE emoi_reality_devices SET last_seen=? WHERE id=?", (now, device_id))
    else:
        changed = db.execute("UPDATE emoi_reality_devices SET battery=?,charging=?,last_seen=? WHERE id=?",
                             (body.battery, body.charging, now, device_id))
    if not changed.rowcount:
        raise HTTPException(404, "此设备已移除")
    minute = now // 60
    prune_activity(db, minute)
    if not pc and isinstance(body, EnvironmentReading):
        db.execute("DELETE FROM emoi_reality_environment WHERE device_id=?", (device_id,))
        if body.posture or body.motion or body.light:
            db.execute("""INSERT INTO emoi_reality_environment
                SELECT device_id,?,?,?,? FROM emoi_reality_activity_settings WHERE device_id=?""",
                (now, body.posture, body.motion, body.light, device_id))
    if pc:
        db.execute("""
            INSERT INTO emoi_reality_pc_activity(device_id, minute, state)
            SELECT device_id, ?, ? FROM emoi_reality_activity_settings WHERE device_id=?
            ON CONFLICT(device_id, minute) DO UPDATE SET state=excluded.state
        """, (minute, body.pc_state, device_id))
    else:
        db.execute("""
            INSERT OR IGNORE INTO emoi_reality_activity(device_id, minute)
            SELECT device_id, ? FROM emoi_reality_activity_settings WHERE device_id=?
        """, (minute, device_id))


def register(app, relay, connect):
    def stamp():
        return int(datetime.now(timezone.utc).timestamp())

    @app.get(ROOT)
    def list_devices(request: Request):
        relay["check_auth"](request)
        now = stamp()
        with connect() as db:
            forget_expired(db, now)
            prune_activity(db, now // 60)
            rows = db.execute("""
                SELECT d.*, l.session_id,l.expires_at,l.updated_at,l.latitude,l.longitude,
                       a.device_id IS NOT NULL AS activity_enabled, n.device_id IS NOT NULL AS app_activity_enabled,
                       r.expires_at AS reporter_expires
                FROM emoi_reality_devices d LEFT JOIN emoi_reality_locations l ON l.device_id=d.id
                LEFT JOIN emoi_reality_activity_settings a ON a.device_id=d.id
                LEFT JOIN emoi_reality_app_settings n ON n.device_id=d.id
                LEFT JOIN emoi_reality_reporters r ON r.device_id=d.id AND r.expires_at>?
                ORDER BY d.last_seen DESC,d.label,d.id
            """, (now,)).fetchall()
        return {"devices": [{"id": row["id"], "label": row["label"], "battery": row["battery"],
                             "charging": None if row["charging"] is None else bool(row["charging"]),
                             "last_seen": row["last_seen"], "recent": now - row["last_seen"] < ONLINE_SECONDS,
                             "location": location_view(row), "activity_enabled": bool(row["activity_enabled"]),
                             "app_activity_enabled": bool(row["app_activity_enabled"]), "reporter_expires": row["reporter_expires"]} for row in rows]}

    @app.post(ROOT)
    def enroll(request: Request, body: DeviceEnrollment):
        relay["check_auth"](request)
        label = body.label.strip()
        if not label:
            raise HTTPException(422, "请填写设备名称")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT label FROM emoi_reality_devices WHERE id=?", (str(body.id),)).fetchone()
            if existing:
                if existing["label"] != label:
                    raise HTTPException(409, "此设备已使用其他名称登记")
            else:
                if db.execute("SELECT count(*) FROM emoi_reality_devices").fetchone()[0] >= 32:
                    raise HTTPException(409, "设备列表已满，请先移除一台设备")
                db.execute("INSERT INTO emoi_reality_devices VALUES(?,?,?,?,?)",
                           (str(body.id), label, body.battery, body.charging, stamp()))
        return {"id": str(body.id)}

    @app.patch(ROOT + "/{device_id}")
    def heartbeat(device_id: UUID, request: Request, body: EnvironmentReading):
        relay["check_auth"](request)
        with connect() as db:
            record_device(db, str(device_id), body, stamp())
        return {"ok": True}

    @app.delete(ROOT + "/{device_id}")
    def remove(device_id: UUID, request: Request):
        relay["check_auth"](request)
        with connect() as db:
            db.execute("DELETE FROM emoi_reality_devices WHERE id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_locations WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_activity_settings WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_environment WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_activity WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_pc_activity WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_reporters WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_app_settings WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_app_activity WHERE device_id=?", (str(device_id),))
        return {"ok": True}

    @app.get(ROOT + "/{device_id}/activity")
    def activity(device_id: UUID, request: Request):
        relay["check_auth"](request)
        ident, minute = str(device_id), stamp() // 60
        with connect() as db:
            prune_activity(db, minute)
            if not db.execute("SELECT 1 FROM emoi_reality_devices WHERE id=?", (ident,)).fetchone():
                raise HTTPException(404, "此设备已移除")
            samples = db.execute("""
                SELECT (minute/10)*600 AS at,count(*) AS samples FROM emoi_reality_activity
                WHERE device_id=? GROUP BY minute/10 ORDER BY at DESC
            """, (ident,)).fetchall()
            pc = db.execute("""
                SELECT (minute/10)*600 AS at,state,count(*) AS samples FROM emoi_reality_pc_activity
                WHERE device_id=? GROUP BY minute/10,state ORDER BY at DESC,state
            """, (ident,)).fetchall()
        result = {"buckets": [dict(row) for row in samples]}
        if pc:
            result["pc_buckets"] = [dict(row) for row in pc]
        return result

    @app.put(ROOT + "/{device_id}/activity")
    def set_activity(device_id: UUID, request: Request, body: ActivityPreference):
        relay["check_auth"](request)
        ident = str(device_id)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM emoi_reality_devices WHERE id=?", (ident,)).fetchone():
                raise HTTPException(404, "此设备已移除")
            if body.enabled:
                db.execute("INSERT OR IGNORE INTO emoi_reality_activity_settings VALUES(?)", (ident,))
            else:
                db.execute("DELETE FROM emoi_reality_activity_settings WHERE device_id=?", (ident,))
                db.execute("DELETE FROM emoi_reality_environment WHERE device_id=?", (ident,))
        return {"enabled": body.enabled}

    @app.delete(ROOT + "/{device_id}/activity")
    def clear_activity(device_id: UUID, request: Request):
        relay["check_auth"](request)
        with connect() as db:
            db.execute("DELETE FROM emoi_reality_environment WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_activity WHERE device_id=?", (str(device_id),))
            db.execute("DELETE FROM emoi_reality_pc_activity WHERE device_id=?", (str(device_id),))
        return {"ok": True}

    @app.get(ROOT + "/{device_id}/app-activity")
    def app_activity(device_id: UUID, request: Request):
        relay["check_auth"](request)
        ident = str(device_id)
        with connect() as db:
            prune_activity(db, stamp() // 60)
            if not db.execute("SELECT 1 FROM emoi_reality_devices WHERE id=?", (ident,)).fetchone():
                raise HTTPException(404, "此设备已移除")
            samples = db.execute("""
                SELECT (minute / 10) * 600 AS at, screen_on, app, count(*) AS samples
                FROM emoi_reality_app_activity WHERE device_id=?
                GROUP BY minute / 10, screen_on, app ORDER BY at DESC, samples DESC, app
            """, (ident,)).fetchall()
        return {"buckets": [dict(row) for row in samples]}

    @app.put(ROOT + "/{device_id}/app-activity")
    def set_app_activity(device_id: UUID, request: Request, body: ActivityPreference):
        relay["check_auth"](request)
        ident = str(device_id)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM emoi_reality_devices WHERE id=?", (ident,)).fetchone():
                raise HTTPException(404, "此设备已移除")
            if body.enabled:
                db.execute("INSERT OR IGNORE INTO emoi_reality_app_settings VALUES(?)", (ident,))
            else:
                db.execute("DELETE FROM emoi_reality_app_settings WHERE device_id=?", (ident,))
                db.execute("DELETE FROM emoi_reality_app_activity WHERE device_id=?", (ident,))
        return {"enabled": body.enabled}

    @app.post(ROOT + "/{device_id}/reporter")
    def issue_reporter(device_id: UUID, request: Request):
        relay["check_auth"](request)
        ident = str(device_id)
        token = secrets.token_urlsafe(32)
        expires = stamp() + REPORTER_SECONDS
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM emoi_reality_devices WHERE id=?", (ident,)).fetchone():
                raise HTTPException(404, "此设备已移除")
            db.execute("INSERT OR REPLACE INTO emoi_reality_reporters VALUES(?,?,?)",
                       (ident, hashlib.sha256(token.encode()).hexdigest(), expires))
        return {"token": token, "expires_at": expires, "path": f"/emoi/reality/report/{device_id}"}

    @app.delete(ROOT + "/{device_id}/reporter")
    def revoke_reporter(device_id: UUID, request: Request):
        relay["check_auth"](request)
        with connect() as db:
            db.execute("DELETE FROM emoi_reality_reporters WHERE device_id=?", (str(device_id),))
        return {"ok": True}

    @app.post("/emoi/reality/report/{device_id}")
    def external_report(device_id: UUID, request: Request, body: ReporterReading):
        ident = str(device_id)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if not request.headers.get("authorization", "").startswith("Bearer ") or len(token) != 43:
            raise HTTPException(401, "设备凭据无效或已撤销")
        digest, now = hashlib.sha256(token.encode()).hexdigest(), stamp()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT digest FROM emoi_reality_reporters WHERE device_id=? AND expires_at>?", (ident, now)).fetchone()
            if not row or not hmac.compare_digest(row["digest"], digest):
                raise HTTPException(401, "设备凭据无效或已撤销")
            record_device(db, ident, body, now, pc=body.pc_state is not None)
            if body.screen_on is not None:
                db.execute("""
                    INSERT INTO emoi_reality_app_activity(device_id, minute, screen_on, app)
                    SELECT device_id, ?, ?, ? FROM emoi_reality_app_settings WHERE device_id=?
                    ON CONFLICT(device_id, minute) DO UPDATE SET screen_on=excluded.screen_on, app=excluded.app
                """, (now // 60, body.screen_on, body.foreground_app if body.screen_on else None, ident))
        return {"ok": True}

    @app.post(ROOT + "/{device_id}/location")
    def start_location(device_id: UUID, request: Request, body: LocationStart):
        relay["check_auth"](request)
        now, session = stamp(), str(uuid4())
        with connect() as db:
            forget_expired(db, now)
            if not db.execute("SELECT 1 FROM emoi_reality_devices WHERE id=?", (str(device_id),)).fetchone():
                raise HTTPException(404, "此设备已移除")
            if db.execute("SELECT 1 FROM emoi_reality_locations WHERE device_id=?", (str(device_id),)).fetchone():
                raise HTTPException(409, "已有位置共享，请先停止后再开启")
            db.execute("INSERT INTO emoi_reality_locations VALUES(?,?,?,?,?,?)", (
                str(device_id), session, now + body.minutes * 60, now, round(body.latitude, 2), round(body.longitude, 2),
            ))
            return {"location": location_view(db.execute("SELECT * FROM emoi_reality_locations WHERE device_id=?", (str(device_id),)).fetchone())}

    @app.get(ROOT + "/{device_id}/location")
    def get_location(device_id: UUID, request: Request):
        relay["check_auth"](request)
        with connect() as db:
            forget_expired(db, stamp())
            row = db.execute("SELECT * FROM emoi_reality_locations WHERE device_id=?", (str(device_id),)).fetchone()
        return {"location": location_view(row)}

    @app.patch(ROOT + "/{device_id}/location")
    def update_location(device_id: UUID, request: Request, body: LocationUpdate):
        relay["check_auth"](request)
        now = stamp()
        with connect() as db:
            forget_expired(db, now)
            changed = db.execute("""
                UPDATE emoi_reality_locations SET updated_at=?,latitude=?,longitude=?
                WHERE device_id=? AND session_id=?
            """, (now, round(body.latitude, 2), round(body.longitude, 2), str(device_id), str(body.session_id)))
        if not changed.rowcount:
            raise HTTPException(409, "位置共享已停止或到期")
        return {"ok": True}

    @app.delete(ROOT + "/{device_id}/location/{session_id}")
    def stop_location(device_id: UUID, session_id: UUID, request: Request):
        relay["check_auth"](request)
        with connect() as db:
            db.execute("DELETE FROM emoi_reality_locations WHERE device_id=? AND session_id=?",
                       (str(device_id), str(session_id)))
        return {"ok": True}


def shared_context(db, contact, *, preview=False, now=None):
    """Only direct owner-initiated turns call this. Do not persist this snapshot."""
    now = int(datetime.now(timezone.utc).timestamp()) if now is None else now
    configured = db.execute("""SELECT operation FROM emoi_contact_capabilities
        WHERE contact_id=? AND feature='reality' AND effect='allow'""", (contact,))
    allowed = {op for (op,) in configured if op in capabilities.OPERATIONS["reality"][1]
               and capabilities.permission(db, contact, "reality", op, fallback=False,
                                           source=None if preview else "message_context")}
    if not allowed:
        return []
    # Minute buckets are deliberately treated as stale at the start of their minute.
    floor = now - ONLINE_SECONDS
    result = []
    for row in db.execute("""
        SELECT d.id,d.battery,d.charging,d.last_seen,a.device_id AS activity,
               n.device_id AS apps FROM emoi_reality_devices d
        LEFT JOIN emoi_reality_activity_settings a ON d.id=a.device_id
        LEFT JOIN emoi_reality_app_settings n ON d.id=n.device_id
        WHERE d.last_seen>? AND d.last_seen<=? ORDER BY d.last_seen DESC
    """, (floor, now)):
        ident = row["id"]
        facts, phone = [], {}
        if "presence" in allowed:
            facts.append(f"最近上报于 {now-row['last_seen']} 秒前")
            if row["battery"] is not None:
                facts.append(f"电量 {row['battery']}%" + ("，充电中" if row["charging"] else ""))
        if "activity" in allowed and row["activity"]:
            pc = db.execute("""SELECT state FROM emoi_reality_pc_activity
                WHERE device_id=? AND minute*60>? ORDER BY minute DESC LIMIT 1""", (ident, floor)).fetchone()
            if pc:
                facts.append("电脑活跃" if pc[0] == "active" else "电脑空闲")
        if "activity" in allowed and row["apps"]:
            app = db.execute("""SELECT screen_on,app FROM emoi_reality_app_activity
                WHERE device_id=? AND minute*60>? ORDER BY minute DESC LIMIT 1""", (ident, floor)).fetchone()
            if app:
                phone["screen"] = {"value":"on" if app["screen_on"] else "off"}
                if app["screen_on"] and app["app"]:
                    phone["foreground_app"] = {"value":app["app"]}
        if "environment" in allowed and row["activity"]:
            env = db.execute("""SELECT posture,motion,light FROM emoi_reality_environment
                WHERE device_id=? AND updated_at>?""", (ident, floor)).fetchone()
            if env:
                phone.update({key:{"value":env[key]} for key in env.keys() if env[key]})
        if phone:
            store = DeviceContextStore(fresh_seconds=ONLINE_SECONDS)
            store.update_phone(phone, now)
            facts.append(store._phone_observation_line(store.snapshot({}, now)["phone"]))
        if "location" in allowed:
            loc = db.execute("""SELECT latitude,longitude FROM emoi_reality_locations
                WHERE device_id=? AND expires_at>? AND updated_at>?""", (ident, now, floor)).fetchone()
            if loc:
                facts.append(f"约在纬度 {loc[0]:.2f}、经度 {loc[1]:.2f}")
        if facts:
            result.append(" · ".join(facts))
        if len(result) >= 4:
            break
    return result
