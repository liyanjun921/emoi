"""Shared playlists, song cards and owner-managed cinema records."""
import json
import re
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import HTTPException


KINDS = {"playlist", "cinema_entry"}
IDENT = re.compile(r"[A-Za-z0-9_-]{1,96}")
CINEMA_MARK_LIMIT = 60
CINEMA_MAX_POSITION = 86_400_000


def cinema_time(position):
    minutes, seconds = divmod(position // 1000, 60)
    return f"{minutes:02d}:{seconds:02d}"


def normalize_cinema_marks(marks, media):
    if not isinstance(marks, list) or len(marks) > CINEMA_MARK_LIMIT or (marks and not media):
        raise HTTPException(422, "请先关联片库影片，每部影片最多保存 60 条片段")
    cleaned = {}
    for item in marks:
        if not isinstance(item, dict):
            raise HTTPException(422, "片段格式不正确")
        ident, at, key = (item.get(field) for field in ("id", "at_ms", "source_key"))
        title, note = item.get("title"), item.get("note", "")
        if (not isinstance(ident, str) or not IDENT.fullmatch(ident) or ident in cleaned
                or type(at) is not int or not 0 <= at <= CINEMA_MAX_POSITION
                or not isinstance(key, str) or not 0 < len(key) <= 100
                or not isinstance(title, str) or not 0 < len(title.strip()) <= 80
                or not isinstance(note, str) or len(note) > 240):
            raise HTTPException(422, "请填写有效的时间点、80 字以内的标题和 240 字以内的笔记")
        cleaned[ident] = {"id": ident, "at_ms": at, "source_key": key, "title": title.strip(), "note": note.strip()}
    return sorted(cleaned.values(), key=lambda item: (item["at_ms"], item["id"]))


def normalize(kind, scope, content, data):
    if scope != "shared":
        raise HTTPException(422, "请保存到共享媒体资料库")
    if kind == "playlist":
        tracks = data.get("track_ids", [])
        if (not isinstance(tracks, list) or len(tracks) > 60
                or any(not isinstance(ident, str) or not IDENT.fullmatch(ident) for ident in tracks)
                or len(set(tracks)) != len(tracks)):
            raise HTTPException(422, "歌单最多收录 60 首不同曲目")
        return {"track_ids": tracks}
    media = data.get("media_id", "")
    state = data.get("status", "planned")
    rating = data.get("rating", 0)
    progress = data.get("progress_ms", 0)
    progress_key = data.get("progress_key", "")
    if (not isinstance(media, str) or (media and not IDENT.fullmatch(media))
            or state not in ("planned", "watching", "finished")
            or type(rating) is not int or not 0 <= rating <= 5
            or type(progress) is not int or not 0 <= progress <= CINEMA_MAX_POSITION or len(content) > 3000):
        raise HTTPException(422, "观影记录格式不正确，短评最多 3000 字")
    if not isinstance(progress_key, str) or len(progress_key) > 100 or (progress and (not media or not progress_key)):
        raise HTTPException(422, "请先关联片库影片再保存播放进度")
    marks = normalize_cinema_marks(data.get("marks", []), media)
    return {"media_id": media, "status": state, "rating": rating, "progress_ms": progress,
            **({"progress_key": progress_key} if media and progress_key else {}),
            **({"marks": marks} if marks else {}),
            **({"date": data["date"]} if data.get("date") else {})}


def check_save(db, body, old):
    if body["kind"] == "playlist":
        before = set(json.loads(old["data"]).get("track_ids", [])) if old and old["kind"] == "playlist" else set()
        added = set(body["data"]["track_ids"]) - before
        if added:
            slots = ",".join("?" for _ in added)
            matched = db.execute(f"""
                SELECT count(*) FROM emoi_workspace WHERE kind='track' AND scope='shared' AND deleted=0
                  AND id IN ({slots})
            """, tuple(added)).fetchone()[0]
            if matched != len(added):
                raise HTTPException(422, "歌单只能添加共享曲库中仍可用的曲目")
    elif body["kind"] == "cinema_entry":
        media_id = body["data"]["media_id"]
        previous = json.loads(old["data"]) if old and old["kind"] == "cinema_entry" else {}
        if previous.get("marks") and previous.get("media_id") != media_id:
            raise HTTPException(409, "这条记录有片段笔记，请为另一部影片另建记录")
        if not media_id:
            return
        duplicate = db.execute("""
            SELECT 1 FROM emoi_workspace WHERE kind='cinema_entry' AND deleted=0
              AND json_extract(data,'$.media_id')=? AND id<>?
        """, (media_id, old["id"] if old else "")).fetchone()
        if duplicate:
            raise HTTPException(409, "这部影片已有观影记录，请打开原记录")


def track(db, ident):
    if not isinstance(ident, str) or not IDENT.fullmatch(ident):
        raise HTTPException(422, "请选择已收藏的曲目")
    row = db.execute("""
        SELECT * FROM emoi_workspace WHERE id=? AND kind='track' AND scope='shared' AND deleted=0
    """, (ident,)).fetchone()
    if not row:
        raise HTTPException(404, "这首歌已移出共享曲库")
    return row


def song_card(db, ident):
    row = track(db, ident)
    data = json.loads(row["data"])
    return {"kind": "track", "track_id": row["id"], "title": row["title"], "artist": data.get("artist", "")}


def cinema_mark_card(db, entry_id, mark_id):
    if not all(isinstance(value, str) and IDENT.fullmatch(value) for value in (entry_id, mark_id)):
        raise HTTPException(422, "请选择已保存的观影片段")
    row = db.execute("""
        SELECT title,data FROM emoi_workspace WHERE id=? AND kind='cinema_entry' AND scope='shared' AND deleted=0
    """, (entry_id,)).fetchone()
    if row:
        data = json.loads(row["data"])
        for mark in data.get("marks", []):
            if mark["id"] == mark_id:
                return {"kind": "cinema_mark", "entry_id": entry_id, "mark_id": mark_id, "media_id": data["media_id"],
                        "film": row["title"], **{key: mark[key] for key in ("title", "at_ms", "source_key", "note")}}
    raise HTTPException(404, "这个观影片段已不存在")


def cinema_events(db, since, zone):
    local = ZoneInfo(zone)
    start = datetime.fromisoformat(since).astimezone(local)
    today = datetime.now(local).date()
    rows = db.execute("""
        SELECT id,title,data FROM emoi_workspace WHERE kind='cinema_entry' AND scope='shared'
          AND deleted=0 AND json_extract(data,'$.status')='finished' AND json_extract(data,'$.date') BETWEEN ? AND ?
    """, (start.date().isoformat(), today.isoformat()))
    events = []
    for row in rows:
        watched = date.fromisoformat(json.loads(row["data"])["date"])
        instant = datetime.combine(watched, time(12), tzinfo=local)
        events.append({"kind": "cinema_watched", "source_id": row["id"], "title": "看完电影 · " + row["title"],
                       "timestamp": instant.timestamp(), "detail": "", "attachments": []})
    return events
