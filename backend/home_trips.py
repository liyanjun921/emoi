"""Owner-managed itineraries and immutable chat cards."""
import json
import re
from datetime import date, datetime

from fastapi import HTTPException


def text(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise HTTPException(422, f"行程项目需填写 {limit} 字以内的文字")
    return value.strip()


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise HTTPException(422, "请选择有效的行程日期")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, "请选择有效的行程日期") from None


def normalize(scope, content, data):
    start, end = day(data.get("start")), day(data.get("end"))
    status, stops = data.get("status", "planned"), data.get("stops", [])
    if scope != "shared" or not 0 <= (end - start).days <= 366:
        raise HTTPException(422, "行程结束不得早于开始，单次行程最多记录一年")
    if status not in ("planned", "complete") or not isinstance(stops, list) or len(stops) > 16:
        raise HTTPException(422, "请选择有效状态，最多安排 16 个行程项目")
    entries = []
    for stop in stops:
        if not isinstance(stop, dict):
            raise HTTPException(422, "行程项目格式无效")
        when = day(stop.get("day"))
        clock = stop.get("time", "")
        if not start <= when <= end or not isinstance(clock, str) or (clock and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", clock)):
            raise HTTPException(422, "行程项目必须在旅行日期内，时间用 HH:MM")
        done = stop.get("done", False)
        if type(done) is not bool:
            raise HTTPException(422, "行程项目的完成状态不正确")
        entries.append({"day": when.isoformat(), "time": clock, "title": text(stop.get("title"), 100, True),
                        "place": text(stop.get("place", ""), 80), "note": text(stop.get("note", ""), 120),
                        **({"done": True} if done else {})})
    entries.sort(key=lambda stop: (stop["day"], stop["time"] or "24:00"))
    return text(content, 1000), {"destination": text(data.get("destination"), 100, True),
                                 "start": start.isoformat(), "end": end.isoformat(),
                                 "status": status, "stops": entries}


def stamp_completion(data, old, stamp):
    if data["status"] == "complete":
        previous = json.loads(old["data"]) if old and old["kind"] == "trip" else {}
        data["finished_at"] = previous.get("finished_at") or stamp


def attachment(db, ident):
    if not isinstance(ident, str) or not 1 <= len(ident) <= 64:
        raise HTTPException(422, "请选择已保存的行程")
    row = db.execute("""
        SELECT id,title,content,data FROM emoi_workspace WHERE kind='trip' AND scope='shared' AND deleted=0 AND id=?
    """, (ident,)).fetchone()
    if not row:
        raise HTTPException(404, "这份行程已移除")
    data = json.loads(row["data"])
    return {"kind": "trip", "trip_id": row["id"], "title": row["title"], "note": row["content"],
            "status": data.get("status", "planned"),
            **{key: data[key] for key in ("destination", "start", "end", "stops")}}


def events(db, since):
    entries = []
    for row in db.execute("""
        SELECT id,title,data FROM emoi_workspace WHERE kind='trip' AND scope='shared' AND deleted=0
          AND json_extract(data,'$.status')='complete' AND json_extract(data,'$.finished_at')>=?
    """, (since,)):
        data = json.loads(row["data"])
        entries.append({"kind": "trip_complete", "source_id": row["id"],
                        "timestamp": datetime.fromisoformat(data["finished_at"]).timestamp(),
                        "title": "完成旅行 · " + row["title"],
                        "detail": f"{data['destination']} · {data['start']} 至 {data['end']}",
                        "attachments": []})
    return entries
