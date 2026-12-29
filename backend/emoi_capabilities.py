"""Contact-scoped permission overrides, with auditable execution decisions."""
from contextlib import closing
import time

from fastapi import HTTPException, Request


# The exposed catalogue contains only operations with an execution guard.
OPERATIONS = {
    "contact": ("主动联系", {"execute": "自主执行"}),
    "moments": ("朋友圈", {"read": "读取与评论上下文", "write": "发布与评论"}),
    "ob": ("联系人 OB", {"read": "检索", "write": "写入和私聊归档"}),
    "image": ("角色生图", {"write": "生成图片"}),
    "camera": ("摄像头", {"read": "发送快照给模型"}),
    "voice": ("语音通话", {"send": "发出来电"}),
    "video": ("视频通话", {"send": "发出来电"}),
    "worldbook": ("世界书", {"read": "将世界书用于模型请求"}),
    "fund": ("奥罗丝财团", {"read": "读取持仓并生成记录摘要"}),
    "taobao": ("逛淘宝", {"read": "拟商品搜索词"}),
    "xiaohongshu": ("小红书", {"read": "拟笔记搜索词"}),
    "health": ("健康", {"weight": "体重", "cycle": "经期", "steps": "步数", "heart_rate": "心率",
                      "activity": "活动", "sleep": "睡眠", "summary": "生成健康记录摘要"}),
    "guest": ("会客室", {"read": "使用邀请留言拟稿", "send": "向访客回复"}),
    "reality": ("现实感知", {"presence":"在线与电量", "activity":"屏幕、前台应用和电脑活跃状态",
                           "environment":"设备姿态、运动与光线", "location":"限时共享中的大致位置"}),
    "schedule": ("共享作息", {"read": "读取当前与即将开始的安排"}),
    "family": ("家庭动态", {"read": "读取共享家庭回顾"}),
    "kitchen": ("小厨房", {"read": "读取库存和饮食偏好"}),
    "wish": ("许愿池", {"read": "查看自己的关联心愿", "create": "在私聊中登记心愿"}),
    "gift": ("爱的印记", {"read": "查看自己的关联礼物", "create": "在私聊中登记礼物"}),
    "qq": ("QQ 群聊", {"send": "发送群消息", "execute": "自主回复"}),
}

MAX_LEASE_SECONDS = 30 * 86400


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_contact_capabilities (
            contact_id TEXT NOT NULL REFERENCES emoi_v2_contacts(id) ON DELETE CASCADE,
            feature TEXT NOT NULL, operation TEXT NOT NULL,
            effect TEXT NOT NULL CHECK(effect IN ('inherit','allow','deny')),
            expires_at REAL, revision INTEGER NOT NULL,
            PRIMARY KEY(contact_id, feature, operation)
        );
        CREATE TABLE IF NOT EXISTS emoi_capability_audit (
            sequence INTEGER PRIMARY KEY,
            contact_id TEXT NOT NULL REFERENCES emoi_v2_contacts(id) ON DELETE CASCADE,
            feature TEXT NOT NULL, operation TEXT NOT NULL, source TEXT NOT NULL,
            decision TEXT NOT NULL, detail TEXT NOT NULL, occurred_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS emoi_capability_audit_contact
          ON emoi_capability_audit(contact_id, sequence DESC);
    """)


def event(db, contact_id, feature, operation, source, decision, detail):
    db.execute("""INSERT INTO emoi_capability_audit
        (contact_id,feature,operation,source,decision,detail,occurred_at)
        VALUES(?,?,?,?,?,?,?)""", (contact_id, feature, operation, source, decision, detail, time.time()))
    db.execute("""DELETE FROM emoi_capability_audit WHERE contact_id=? AND sequence IN (
        SELECT sequence FROM emoi_capability_audit WHERE contact_id=? ORDER BY sequence DESC LIMIT -1 OFFSET 500
    )""", (contact_id, contact_id))


def permission(db, contact_id, feature, operation, *, fallback=True, source=None):
    if operation not in OPERATIONS[feature][1]:
        raise ValueError("Unregistered capability operation")
    active = db.execute("SELECT 1 FROM emoi_v2_contacts WHERE id=? AND archived=0", (contact_id,)).fetchone()
    if not active:
        return False
    row = db.execute("""SELECT effect,expires_at FROM emoi_contact_capabilities
                       WHERE contact_id=? AND feature=? AND operation=?""",
                     (contact_id, feature, operation)).fetchone()
    if not row or row[0] == "inherit":
        allowed, reason = fallback, "inherited"
    elif row[1] is not None and row[1] <= time.time():
        allowed, reason = False, "expired"
    else:
        allowed, reason = row[0] == "allow", "explicit"
    if source:
        event(db, contact_id, feature, operation, source, "allow" if allowed else "deny", reason)
    return allowed


def register(app, relay, connect, valid_id):
    path = relay["DB_PATH"]
    auth = relay["check_auth"]
    base = "/emoi/v2/contacts/{contact_id}/capabilities"

    def verify(db, contact_id):
        if not db.execute("SELECT 1 FROM emoi_v2_contacts WHERE id=? AND archived=0", (contact_id,)).fetchone():
            raise HTTPException(404, "联系人不存在")

    @app.get(base)
    def read(contact_id: str, request: Request):
        auth(request)
        contact_id = valid_id(contact_id)
        with closing(connect(path)) as db:
            verify(db, contact_id)
            configured = {(r["feature"], r["operation"]): r for r in db.execute(
                "SELECT * FROM emoi_contact_capabilities WHERE contact_id=?", (contact_id,))}
            entries = []
            for feature, (label, operations) in OPERATIONS.items():
                for operation, action in operations.items():
                    row = configured.get((feature, operation))
                    expiry = row["expires_at"] if row else None
                    entries.append({"feature":feature,"operation":operation,"label":label,"action":action,
                                    "effect":row["effect"] if row else "inherit","expires_at":expiry,
                                    "expired":expiry is not None and expiry <= time.time(),
                                    "revision":row["revision"] if row else 0})
            return {"entries": entries}

    @app.put(base + "/{feature}/{operation}")
    async def update(contact_id: str, feature: str, operation: str, request: Request):
        auth(request)
        contact_id = valid_id(contact_id)
        if feature not in OPERATIONS or operation not in OPERATIONS[feature][1]:
            raise HTTPException(404, "此能力操作尚未接入")
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "权限设置无效")
        effect, seconds, revision = body.get("effect"), body.get("valid_for"), body.get("revision")
        if (effect not in ("inherit","allow","deny") or type(revision) is not int or revision < 0
                or (seconds is not None and (effect != "allow" or type(seconds) is not int
                    or not 1 <= seconds <= MAX_LEASE_SECONDS))):
            raise HTTPException(422, "权限设置无效")
        expiry = time.time() + seconds if seconds is not None else None
        with closing(connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            verify(db, contact_id)
            row = db.execute("""SELECT effect,revision FROM emoi_contact_capabilities
                WHERE contact_id=? AND feature=? AND operation=?""", (contact_id, feature, operation)).fetchone()
            if revision != (row["revision"] if row else 0):
                raise HTTPException(409, "权限已更新，请刷新后重试")
            db.execute("""INSERT INTO emoi_contact_capabilities VALUES(?,?,?,?,?,?)
                ON CONFLICT(contact_id,feature,operation) DO UPDATE SET
                effect=excluded.effect, expires_at=excluded.expires_at, revision=excluded.revision""",
                (contact_id,feature,operation,effect,expiry,revision+1))
            event(db,contact_id,feature,operation,"owner","change",
                  (row["effect"] if row else "inherit") + "→" + effect + (" (temporary)" if expiry else ""))
        return {"effect":effect,"expires_at":expiry,"revision":revision+1}

    @app.get(base + "/audit")
    def audit(contact_id: str, request: Request, before: int | None = None):
        auth(request)
        contact_id = valid_id(contact_id)
        with closing(connect(path)) as db:
            verify(db, contact_id)
            rows = db.execute("""SELECT sequence,feature,operation,source,decision,detail,occurred_at
                FROM emoi_capability_audit WHERE contact_id=? AND (? IS NULL OR sequence<?)
                ORDER BY sequence DESC LIMIT 50""", (contact_id, before, before))
            return {"events":[dict(row) for row in rows]}
