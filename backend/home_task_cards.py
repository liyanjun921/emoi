"""Explicitly shared checklist cards with live completion status."""
import json
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException


def shared_tasks(db, cards):
    ids = {card["todo_id"] for card in cards if card.get("kind") == "todo"}
    if not ids:
        return {}
    slots = ",".join("?" for _ in ids)
    return {row["id"]: row for row in db.execute(f"""
        SELECT id,title,data,version,created_at FROM emoi_workspace
        WHERE id IN ({slots}) AND scope='shared' AND kind='todo' AND deleted=0
    """, tuple(ids))}


def occurrence(row, data):
    cycle = data.get("cycle")
    if cycle in ("daily", "once"):
        zone = ZoneInfo(data.get("timezone") or "Asia/Shanghai")
        today = datetime.now(zone).date().isoformat()
        start = data.get("cycle_day") or datetime.fromisoformat(row["created_at"]).astimezone(zone).date().isoformat()
        return f"{cycle}:{start}" if start >= today else None
    if cycle == "timed":
        return f'timed:{data.get("trigger_at")}'
    return "legacy"


def status(row, data):
    try:
        return occurrence(row, data)
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        return None


def attachment(db, ident):
    if not isinstance(ident, str) or not 1 <= len(ident) <= 64:
        raise HTTPException(422, "请选择清单事项")
    card = {"kind": "todo", "todo_id": ident}
    row = shared_tasks(db, [card]).get(ident)
    if not row:
        raise HTTPException(404, "只能发送共享范围的待办事项")
    data = json.loads(row["data"])
    cycle = status(row, data)
    if cycle is None:
        raise HTTPException(409, "这次待办已过期，请刷新清单")
    due = data.get("due", "")
    time = data.get("time", "")
    trigger = data.get("trigger_at") if data.get("cycle") == "timed" else None
    card.update(title=row["title"], occurrence=cycle, done=data.get("done") is True)
    if isinstance(due, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
        card["due"] = due
    if isinstance(time, str) and re.fullmatch(r"\d{2}:\d{2}", time):
        card["time"] = time
    if type(trigger) is int and 0 < trigger < 32503680000000:
        card["trigger_at"] = trigger
    return card


def live(card, tasks):
    row = tasks.get(card["todo_id"])
    if row:
        data = json.loads(row["data"])
        if status(row, data) == card["occurrence"]:
            return {**card, "done": data.get("done") is True, "version": row["version"], "editable": True}
    return {**card, "editable": False}


def complete(db, card, version, done):
    row = shared_tasks(db, [card]).get(card["todo_id"])
    state = live(card, {card["todo_id"]: row})
    if not state["editable"]:
        raise HTTPException(409, "这张卡片已过期，或任务已移出共享清单")
    if state["done"] == done:
        return False
    if state["version"] != version:
        raise HTTPException(409, "清单已更新，请刷新卡片再操作")
    data = json.loads(row["data"])
    data["done"] = done
    db.execute("UPDATE emoi_workspace SET data=?,updated_at=?,version=version+1 WHERE id=?",
               (json.dumps(data, ensure_ascii=False), datetime.now(timezone.utc).isoformat(), row["id"]))
    return True
