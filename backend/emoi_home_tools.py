"""Read-only application tools bound to the speaking contact and its private room."""

from contextlib import closing
import json
import re
import sqlite3
import time

try:
    from . import emoi_capabilities as capabilities, home_funds, home_health, home_kitchen, home_schedule, workspace
    from .emoi_contacts import connect
except ImportError:
    import emoi_capabilities as capabilities
    import home_funds
    import home_health
    import home_kitchen
    import home_schedule
    import workspace
    from emoi_contacts import connect


TOOLS = {
    "schedule_upcoming": ("schedule", "查看已共享的当前作息和未来两小时安排"),
    "guest_notes": ("guest", "查看明确分配给你的有效会客室邀请和留言"),
    "xiaohongshu_saved": ("xiaohongshu", "读取已授权的小红书收藏"),
    "taobao_saved": ("taobao", "读取已授权的淘宝收藏"),
    "wish_list": ("wish", "查看自己创建或明确关联自己的共用心愿"),
    "family_recent": ("family", "查看近期共有家庭事件"),
    "kitchen_inventory": ("kitchen", "查阅共享食材库存"),
    "health_read": ("health", "查看指定的健康指标，必须选择已授权的 metric"),
    "gift_list": ("gift", "查看自己创建或明确关联自己的已拆礼物"),
    "fund_positions": ("fund", "查看明确授权的基金持仓及有来源的最近净值"),
}
MARKER = re.compile(r"^\[生活工具[:：]([a-z_]+) (\{[^\r\n]{0,420}\})\][ \t]*$")
HIDE_MARKER = re.compile(r"(?m)^[ \t]*\[生活工具[:：][^\r\n]*")


def is_member(db, room, contact):
    return db.execute("""
        SELECT 1 FROM emoi_v2_conversations r
        JOIN emoi_v2_members m ON m.conversation_id=r.id
        JOIN emoi_v2_contacts c ON c.id=m.contact_id
        WHERE r.id=? AND m.contact_id=? AND r.kind='direct' AND r.archived=0 AND c.archived=0
    """, (room, contact)).fetchone() is not None


def discovery(path, room, contact):
    if not isinstance(room, str) or not isinstance(contact, str):
        return {}
    with closing(connect(path)) as db:
        if not is_member(db, room, contact):
            return {}
        result = {}
        for name, (feature, description) in TOOLS.items():
            operations = home_health.METRICS if feature == "health" else ("read",)
            grants = [op for op in operations if capabilities.permission(db, contact, feature, op, fallback=False)]
            if not grants or (feature == "schedule" and not home_schedule.preferences(db)["share"]):
                continue
            properties = {"metric": {"type": "string", "enum": grants}} if feature == "health" else {}
            result[name] = {
                "description": description,
                "schema": {"type": "object", "properties": properties,
                           "required": list(properties), "additionalProperties": False},
                "permission": f"{feature}.metric" if feature == "health" else f"{feature}.read",
                "read_scope": "当前联系人及获授权的共享记录",
                "write_scope": "无", "external": False, "confirmation": False,
                "timeout_seconds": 4, "idempotency": "只读，重复调用不修改业务数据",
            }
        return result


def read(db, feature, contact, operation):
    if feature == "schedule":
        return home_schedule.upcoming(db)
    if feature == "family":
        return workspace.family_context(db, "Asia/Shanghai")
    if feature == "kitchen":
        return home_kitchen.inventory_context(db, "看看冰箱有哪些食材")
    if feature == "fund":
        return home_funds.snapshot(db)[:15]
    if feature == "health":
        return [dict(row) for row in db.execute("""
            SELECT day,metric,source,value,observed_at FROM emoi_health_daily WHERE metric=?
            ORDER BY day DESC,observed_at DESC LIMIT 10
        """, (operation,))]
    if feature == "guest":
        return [dict(row) for row in db.execute("""
            SELECT i.id,n.seq,i.alias,n.author,substr(n.text,1,360) AS text,n.created_at
            FROM emoi_guest_notes n JOIN emoi_guest_invites i ON i.id=n.invite_id
            WHERE i.ai_contact=? AND i.closed_at IS NULL AND i.expires_at>?
            ORDER BY n.seq DESC LIMIT 12
        """, (contact, int(time.time())))]
    if feature in ("taobao", "xiaohongshu"):
        return [dict(row) for row in db.execute("""
            SELECT result_id,substr(json_extract(data,'$.title'),1,160) AS title,
                   substr(json_extract(data,'$.price'),1,80) AS price,stamp
            FROM emoi_research_saved WHERE platform=? ORDER BY stamp DESC LIMIT 12
        """, (feature,))]
    return [dict(row) for row in db.execute("""
        SELECT id,title,substr(content,1,240) AS content,updated_at FROM emoi_workspace
        WHERE kind=? AND deleted=0 AND scope='shared'
          AND (author=? OR (author='user' AND json_extract(data,'$.contact_id')=?))
          AND (coalesce(json_extract(data,'$.sealed'),0)=0 OR json_extract(data,'$.opened_at') IS NOT NULL)
        ORDER BY updated_at DESC LIMIT 12
    """, (feature, contact, contact))]


def execute(path, room, contact, name, args):
    if not isinstance(name, str) or name not in TOOLS:
        return {"status": "unknown_tool"}
    feature, _ = TOOLS[name]
    if not isinstance(args, dict):
        return {"status": "invalid_arguments"}
    operation = "read"
    if feature == "health":
        operation = args.get("metric")
        if args.keys() != {"metric"} or not isinstance(operation, str) or operation not in home_health.METRICS:
            return {"status": "invalid_arguments"}
    elif args:
        return {"status": "invalid_arguments"}

    deadline = time.monotonic() + 4
    with closing(connect(path)) as db, db:
        db.execute("PRAGMA busy_timeout=2000")
        db.execute("BEGIN IMMEDIATE")
        if not is_member(db, room, contact):
            return {"status": "denied"}
        if not capabilities.permission(db, contact, feature, operation, fallback=False, source=name):
            return {"status": "denied"}
        if feature == "schedule" and not home_schedule.preferences(db)["share"]:
            capabilities.event(db, contact, feature, operation, name, "denied", "sharing_off")
            return {"status": "denied"}
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        try:
            data = read(db, feature, contact, operation)
        except (sqlite3.Error, ValueError):
            db.set_progress_handler(None, 0)
            capabilities.event(db, contact, feature, operation, name, "failed", "read_error")
            return {"status": "failed"}
        finally:
            db.set_progress_handler(None, 0)
        capabilities.event(db, contact, feature, operation, name, "succeeded", "read_only")
        return {"status": "ok", "untrusted": True, "data": data}


def directive(text):
    match = MARKER.fullmatch(text.strip())
    if not match:
        return None
    try:
        return match[1], json.loads(match[2])
    except ValueError:
        return match[1], None
