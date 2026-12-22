"""Local-date family timeline and shareable snapshots of selected activity."""
import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException


def period(start, end, zone_name):
    try:
        if not isinstance(zone_name, str) or not zone_name or len(zone_name) > 100:
            raise ValueError
        zone = ZoneInfo(zone_name)
        if not start and not end:
            last = datetime.now(zone).date()
            first = last - timedelta(days=29)
        else:
            if not all(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", value)
                       for value in (start, end)):
                raise ValueError
            first, last = date.fromisoformat(start), date.fromisoformat(end)
        if not 0 <= (last - first).days < 366:
            raise ValueError
        since = datetime.combine(first, time.min, zone).astimezone(timezone.utc)
        until = datetime.combine(last + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        raise HTTPException(422, "请选择正确的日期和时区，日期范围最多 366 天") from None
    return first, last, since, until, zone


def item_key(item):
    identity = [item["kind"], item["source_id"], item["timestamp"]]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]


def snapshot(item, zone):
    return {"kind": item["kind"], "source_id": item["source_id"],
            "date": datetime.fromtimestamp(item["timestamp"], zone).date().isoformat(),
            "title": item["title"][:180], "detail": item.get("detail", "")[:240]}


def lines(items):
    return [f'{item["date"]} · {item["title"]}' + ("\n" + item["detail"] if item["detail"] else "")
            for item in items]


def shared_recap(db, ident):
    if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", ident):
        raise HTTPException(422, "请选择已保存的家庭回顾")
    row = db.execute("""
        SELECT * FROM emoi_workspace WHERE id=? AND kind='journal' AND scope='shared' AND deleted=0
          AND json_type(data,'$.family_recap')='object'
    """, (ident,)).fetchone()
    if not row:
        raise HTTPException(404, "找不到这份共享家庭回顾")
    return row


def recap_card(db, ident):
    row = shared_recap(db, ident)
    recap = json.loads(row["data"])["family_recap"]
    return {"kind": "family_recap", "recap_id": ident, "title": row["title"],
            "start": recap["start"], "end": recap["end"],
            "items": [{key: item[key] for key in ("date", "title", "detail")} for item in recap["items"]]}
