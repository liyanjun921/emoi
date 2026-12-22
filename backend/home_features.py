"""AionsHome living features on Émoi's canonical workspace records."""
import json
import re
from datetime import date, datetime
from urllib.parse import urlsplit

from fastapi import HTTPException

try:
    from .home_catalog import validate_track
    from .vendor.aionshome.home_models import normalize_status, normalize_stroke_payload
except ImportError:  # relay launched from backend/ on legacy installs
    from home_catalog import validate_track
    from vendor.aionshome.home_models import normalize_status, normalize_stroke_payload

KINDS = {"wish", "gift", "track", "scene", "doodle"}
BRUSHES = {"marker", "eraser"}


def linked_wish(db, ident, contact):
    wish = db.execute("SELECT * FROM emoi_workspace WHERE id=? AND kind='wish' AND scope='shared' AND deleted=0",
                      (ident,)).fetchone()
    if not wish:
        raise HTTPException(404, "原心愿已移除")
    bound = json.loads(wish["data"]).get("contact_id")
    if bound and bound != contact:
        raise HTTPException(422, "礼物和心愿需要关联同一位联系人")
    return wish


def wish_events(db, since):
    rows = db.execute("""
        SELECT id,title,json_extract(data,'$.fulfilled_at') AS completed,
               json_extract(data,'$.contact_id') AS contact_id
        FROM emoi_workspace WHERE kind='wish' AND scope='shared' AND deleted=0
          AND json_extract(data,'$.status')='fulfilled' AND json_extract(data,'$.fulfilled_at')>=?
    """, (since,))
    return [{"kind": "wish_fulfilled", "source_id": row["id"], "title": "实现了心愿 · " + row["title"],
             "detail": "", "attachments": [], "contact_id": row["contact_id"],
             "timestamp": datetime.fromisoformat(row["completed"]).timestamp()}
            for row in rows]


def wish_rows(db, cards):
    ids = {card["wish_id"] for card in cards if card.get("kind") == "wish"}
    if not ids:
        return {}
    slots = ",".join("?" for _ in ids)
    return {row["id"]: row for row in db.execute(f"""
        SELECT id,title,content,data,version FROM emoi_workspace
        WHERE kind='wish' AND scope='shared' AND deleted=0 AND id IN ({slots})
    """, tuple(ids))}


def wish_card(db, ident, revision, conversation):
    if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", ident) or type(revision) is not int:
        raise HTTPException(422, "请选择要发送的心愿")
    card = {"kind": "wish", "wish_id": ident}
    row = wish_rows(db, [card]).get(ident)
    if not row:
        raise HTTPException(404, "这份共享心愿已移除")
    if row["version"] != revision:
        raise HTTPException(409, "心愿已更新，请重新选择")
    data = json.loads(row["data"])
    bound = data.get("contact_id") or ""
    if bound and (conversation["kind"] != "direct" or not db.execute("""
            SELECT 1 FROM emoi_v2_members WHERE conversation_id=? AND contact_id=?
        """, (conversation["id"], bound)).fetchone()):
        raise HTTPException(403, "这个心愿只可以发给关联的联系人")
    return {**card, "title": row["title"], "detail": row["content"][:1800],
            "contact_id": bound, "status": data["status"]}


def live_wish(card, wishes):
    row = wishes.get(card["wish_id"])
    data = json.loads(row["data"]) if row else None
    if data and (data.get("contact_id") or "") == card["contact_id"]:
        return {**card, "status": data["status"], "version": row["version"], "editable": True}
    return {**card, "editable": False}


def transition_wish(db, card, version, target, stamp):
    wishes = wish_rows(db, [card])
    view = live_wish(card, wishes)
    if not view["editable"]:
        raise HTTPException(409, "这张卡片已无法修改原心愿")
    if view["status"] == target:
        return False
    if view["version"] != version or (view["status"] != "active" and target != "active"):
        raise HTTPException(409, "心愿状态已变化，请刷新后再操作")
    data = json.loads(wishes[card["wish_id"]]["data"])
    data["status"] = target
    if target == "fulfilled":
        data["fulfilled_at"] = stamp
    else:
        data.pop("fulfilled_at", None)
    db.execute("UPDATE emoi_workspace SET data=?,updated_at=?,version=version+1 WHERE id=?",
               (json.dumps(data, ensure_ascii=False), stamp, card["wish_id"]))
    return True


def _media_url(value):
    if not isinstance(value, str) or len(value) > 1200:
        raise ValueError("媒体地址须为 HTTPS")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("媒体地址须为 HTTPS，且不能含账号密码")
    return value


def optional_date(data, key):
    value = data.get(key)
    if value in ("", None):
        return {}
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("请使用有效的日期")
    return {key: date.fromisoformat(value).isoformat()}


def normalize(kind, content, data):
    if kind in {"wish", "gift", "scene"}:
        contact_id = data.get("contact_id", "")
        if not isinstance(contact_id, str) or len(contact_id) > 64:
            raise ValueError("联系人编号格式不正确")
        linked = {"contact_id": contact_id} if contact_id else {}
        if kind == "wish":
            state = data.get("status", "active")
            if not isinstance(state, str):
                raise ValueError("心愿状态格式不正确")
            result = {**linked, "status": normalize_status(state), **optional_date(data, "target_date")}
            stage = data.get("stage", "")
            if stage not in ("", "wanted", "accepted", "paused"):
                raise ValueError("请选择有效的心愿进展")
            if stage:
                result["stage"] = stage
            if "progress" in data:
                progress = data["progress"]
                if type(progress) is not int or not 0 <= progress <= 100:
                    raise ValueError("心愿进度须为 0 至 100 的整数")
                result["progress"] = progress
            return content, result
        if kind == "gift":
            url = data.get("image_url", "")
            result = {**linked, "image_url": _media_url(url) if url else "", **optional_date(data, "gift_date")}
            for key in ("category", "origin", "occasion"):
                value = data.get(key, "")
                if not isinstance(value, str) or len(value) > 120:
                    raise ValueError("礼物分类、来源与纪念日限 120 字")
                if value.strip():
                    result[key] = value.strip()
            wish = data.get("wish_id", "")
            if not isinstance(wish, str) or (wish and not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", wish)):
                raise ValueError("心愿编号无效")
            if wish:
                result["wish_id"] = wish
            if data.get("favorite") is True:
                result["favorite"] = True
            if data.get("sealed") is True:
                result["sealed"] = True
                opened = data.get("opened_at")
                upload = data.get("upload")
                if isinstance(opened, str) and len(opened) <= 40:
                    result["opened_at"] = opened
                if isinstance(upload, str) and re.fullmatch(r"att-[A-Za-z0-9_-]{14}\.(?:png|jpg|jpeg|webp|gif)", upload):
                    result["upload"] = upload
            return content, result
        return content, linked
    if kind == "track":
        settings = {}
        artist = data.get("artist", "")
        if isinstance(artist, str) and artist.strip():
            settings["artist"] = " ".join(artist.split())[:180]
        lyrics = data.get("lyrics", "")
        if not isinstance(lyrics, str) or len(lyrics) > 5000:
            raise ValueError("同步歌词须为 5000 字符以内的文本")
        if lyrics.strip():
            if not re.search(r"(?m)^\[\d{1,3}:[0-5]\d(?:[.:]\d{1,3})?\]", lyrics.lstrip("\ufeff")):
                raise ValueError("请填写带时间标签的 LRC 歌词")
            settings["lyrics"] = lyrics.lstrip("\ufeff")
        if "clip_start" in data or "clip_end" in data:
            start, end = data.get("clip_start"), data.get("clip_end")
            if type(start) not in (int, float) or type(end) not in (int, float) or not 0 <= start < end <= 21600 or end - start < 1:
                raise ValueError("片段至少 1 秒，请检查开始和结束时间")
            settings.update(clip_start=start, clip_end=end)
        if data.get("provider"):
            return content, {**validate_track(data), **settings}
        upload = data.get("upload", "")
        if upload:
            if not isinstance(upload, str) or not re.fullmatch(r"att-[A-Za-z0-9_-]{14}\.(?:mp3|m4a|aac|wav|flac|ogg)", upload):
                raise ValueError("本机音频的文件编号无效")
            return content, {"upload": upload, **settings}
        return content, {"audio_url": _media_url(data.get("audio_url")), **settings}
    if kind == "doodle":
        strokes = json.loads(content)
        if not isinstance(strokes, list) or not 1 <= len(strokes) <= 70:
            raise ValueError("涂鸦须包含 1–70 笔")
        normalized = []
        for stroke in strokes:
            if not isinstance(stroke, dict) or stroke.get("brush") not in BRUSHES:
                raise ValueError("使用画笔或橡皮绘制涂鸦")
            points = stroke.get("points")
            if not isinstance(points, list) or not 2 <= len(points) <= 110:
                raise ValueError("每笔最多保存 110 个坐标点")
            if any(not isinstance(point, list) or len(point) != 2 or
                   any(type(value) not in (int, float) or not (-100_000 <= value <= 100_000) for value in point)
                   for point in points):
                raise ValueError("涂鸦坐标格式不正确")
            normalized.append(normalize_stroke_payload({
                "points": points, "width": stroke.get("width"), "color": stroke.get("color"),
                "brush": stroke.get("brush"), "seed": 1,
            }))
        result = json.dumps(normalized, separators=(",", ":"))
        if len(result) > 24_000:
            raise ValueError("涂鸦超过保存上限，请先撤回几笔")
        return result, {}
    return content, data
