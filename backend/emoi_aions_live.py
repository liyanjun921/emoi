"""Owner-only, read-through views of the pinned AionsHome service."""
import base64
import json
import mimetypes
import sqlite3
from contextlib import closing
from uuid import uuid5, NAMESPACE_URL
import time
import math
import re
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException, Request, Response

try:
    from . import emoi_aionshome as native, emoi_group_memory as groups
except ImportError:
    import emoi_aionshome as native, emoi_group_memory as groups


# API, list key, preview text fields, secondary fields. Never forward full
# upstream records (which can include private prompts and attachment paths).
SOURCES = {
    "family": ("timeline?hours=720&limit=100", "items", "title", "detail"),
    "moments": ("moments?page_size=20", "items", "content", "author"),
    "journal": ("diaries?page_size=20", "items", "title content", "author"),
    "memo": ("private-memos?limit=20", "", "content", ""),
    "heart": ("heart-whispers", "items", "content", "author"),
    "reading": ("books", "books", "title", "author"),
    "wish": ("wishes", "items", "content", "author status"),
    "gift": ("gift/list", "gifts", "message", "sender"),
    "ingredient": ("kitchen", "items", "name", "quantity unit"),
    "routine": ("routines/timeline?date={day}", "items", "content", "start end origin_name"),
    "track": ("music-station/tracks", "tracks", "title", "artist"),
    "composition": ("compositions", "compositions", "title", "author"),
    "albums": ("album/photos?limit=20", "photos", "filename", "actor_name taken_on"),
}
ROOM = re.compile(r"[a-zA-Z0-9_-]{1,128}")
LIMIT = 8 * 1024 * 1024


def rows_of(data, key=""):
    rows = data.get(key) if key and isinstance(data, dict) else data
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise HTTPException(502, "原版数据格式有变化，请在原版查看")
    return rows


def display(row, keys):
    return " · ".join(str(row[k]).strip()[:160] for k in keys.split()
                      if type(row.get(k)) in (str, float, int) and str(row[k]).strip())[:220]


def project(source, data):
    _, key, main, secondary = SOURCES[source]
    items = []
    for row in rows_of(data, key):
        if source == "family" and row.get("kind") not in {"moment", "diary", "gift"}:
            continue
        stamp = next((row[k] for k in ("timestamp", "created_at", "updated_at", "import_time")
                      if type(row.get(k)) in (float, int) and 0 < row[k] < 1e12), None)
        text = display(row, main) or {"moments": "媒体动态", "gift": "礼物", "albums": "照片"}.get(source)
        if text:
            items.append({"text": text, "detail": display(row, secondary), "time": stamp})
        if len(items) == 20:
            break
    return {"items": items}


async def fetch(client, endpoint, remaining=LIMIT):
    body = bytearray()
    try:
        async with client.stream("GET", "/api/" + endpoint) as result:
            result.raise_for_status()
            async for part in result.aiter_bytes():
                if len(body) + len(part) > remaining:
                    raise HTTPException(413, "原版记录过大，请在原版查看或分批导入文件")
                body.extend(part)
        return json.loads(body), len(body)
    except (ValueError, RecursionError, httpx.HTTPError):
        raise HTTPException(502, "暂时读不到原版记录，请重试或直接打开原版") from None


async def rooms(client):
    data, _ = await fetch(client, "chatroom/rooms")
    return [{"id": r["id"], "title": display(r, "title") or "未命名群聊", "type": "group",
             "count": r.get("message_count") if type(r.get("message_count")) is int else None}
            for r in rows_of(data) if r.get("type") == "group" and isinstance(r.get("id"), str)
            and ROOM.fullmatch(r["id"]) and r["id"] != "cr_peer_dm"]


MEDIA_PATH = re.compile(r"/(?:cr-)?uploads/(?:[a-zA-Z0-9_-]+/){0,4}[a-zA-Z0-9_-]+\.[a-zA-Z0-9]{2,5}")


async def media_file(client, attachment, available):
    record = attachment if isinstance(attachment, dict) else {"url": attachment}
    path = record.get("url")
    if not isinstance(path, str) or not MEDIA_PATH.fullmatch(path):
        return None
    mime = mimetypes.guess_type(path)[0]
    if path.endswith(".webm") and record.get("type") in ("audio", "voice"):
        mime = "audio/webm"
    if mime == "audio/x-wav":
        mime = "audio/wav"
    if mime not in groups.MEDIA_FORMATS:
        return None
    data = bytearray()
    try:
        async with client.stream("GET", path, timeout=3) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                if len(data) + len(chunk) > min(groups.MEDIA_BYTES, available * 3 // 4):
                    return None
                data.extend(chunk)
    except httpx.HTTPError:
        return None
    if len(data) < 12 or not groups.known_media(mime, bytes(data)):
        return None
    media = {"mime": mime, "base64": base64.b64encode(data).decode()}
    if isinstance(record.get("transcript"), str):
        media["transcript"] = record["transcript"][:6000]
    return media


async def pack_media(client, pending, available):
    deadline = time.monotonic() + 10
    attempts = 0
    for row, attachments in pending:
        files = []
        if isinstance(attachments, list):
            for attachment in attachments[:groups.MEDIA_COUNT]:
                if attempts >= 32 or time.monotonic() >= deadline or available < 256:
                    break
                attempts += 1
                media = await media_file(client, attachment, available)
                if media:
                    cost = len(json.dumps(media, ensure_ascii=False).encode()) + 128
                    if cost <= available:
                        files.append(media)
                        available -= cost
        if files:
            row["emoi_media"] = files
        if not files or len(files) != len(attachments):
            row["emoi_media_partial"] = True


def conversation_id(ident):
    return str(uuid5(NAMESPACE_URL, "emoi:aionshome:group:" + ident))


def imported(path, conversation):
    with closing(sqlite3.connect(path)) as db:
        row = db.execute("""SELECT profile FROM emoi_v2_conversations
                         WHERE id=? AND kind='group' AND archived=0""", (conversation,)).fetchone()
        if not row or not json.loads(row[0]).get("aions_archive_digest"):
            raise HTTPException(404, "只能同步从原版导入的群聊")
        ids = {r[0][len("aionshome:"):] for r in db.execute("""
            SELECT nonce FROM emoi_v2_messages WHERE conversation_id=?
            AND delivery='historical' AND nonce GLOB 'aionshome:*'""", (conversation,))}
        if not ids:
            raise HTTPException(409, "没有原版消息可作参照，请重新选群核对")
        return ids


async def transcript(client, ident, known=None):
    room = next((r for r in await rooms(client)
                 if (r["id"] if known is None else conversation_id(r["id"])) == ident), None)
    if not room:
        raise HTTPException(404, "未找到可导入的普通群聊")
    ident = room["id"]
    if room["count"] == 0:
        raise HTTPException(422, "这个群还没有消息")
    if room["count"] is None or (known is None and room["count"] > 3000):
        raise HTTPException(413, "请将原话分成每份最多 3000 条的 JSON 导入")
    remaining, before, messages = LIMIT - 8192, "", []
    pending, anchor = [], False
    # For long rooms, only advance past an overlapping run of historical IDs.
    incremental = known is not None and room["count"] > 3000
    for _ in range(6):
        data, size = await fetch(client, f"chatroom/rooms/{ident}/messages?limit=500{before}", remaining)
        remaining -= size
        page = rows_of(data)
        if not page:
            break
        batch = []
        for r in page:
            if r.get("room_id") != ident or type(r.get("created_at")) not in (float, int) or not math.isfinite(r["created_at"]):
                raise HTTPException(502, "群聊来源或时间不一致，已停止导入")
            if r.get("sender") not in ("aion", "connor", "user"):
                continue
            if known is not None and r.get("id") in known:
                anchor = True
                continue
            item = {k: r.get(k) for k in ("id", "room_id", "created_at", "sender", "content")}
            if r.get("attachments"):
                item["attachments"] = [{}]
                pending.append((item, r["attachments"]))
            batch.append(item)
        messages[:0] = batch
        room["count"] -= len(page)
        if incremental and anchor:
            break
        if len(page) < 500 or room["count"] <= 0:
            break
        if incremental and page[0]["created_at"] == page[1]["created_at"]:
            raise HTTPException(409, "原版分页时间重叠，请用分批导入核对")
        before = "&before=" + str(page[0]["created_at"])
    # Upstream pages exclusively by timestamp. Never silently lose rows tied
    # across page boundaries, or import a moving snapshot as a complete room.
    unseen = room.pop("count")
    if known is not None and not anchor:
        raise HTTPException(409, "最近 3000 条未找到同一群的历史消息，请用分批导入核对")
    if not incremental and unseen != 0:
        raise HTTPException(409, "原版消息数有变化，请重试或分批导入文件")
    await pack_media(client, pending, remaining)
    return {"room": room, "messages": messages, "recent_only": incremental}


def register(app, relay, origin):
    def connect(request, response):
        relay["check_auth"](request)
        response.headers["Cache-Control"] = "private, no-store"
        audience = origin()
        if not audience:
            raise HTTPException(503, "尚未连接 AionsHome 原版服务")
        token = native.signed(native.key_from_relay(relay["SECRET"]), "session", audience, 30)
        return httpx.AsyncClient(base_url="http://emoi-aions-native:8080", trust_env=False,
                                 follow_redirects=False, timeout=12,
                                 headers={"Host": audience.removeprefix("https://"), "Origin": audience,
                                          "Cookie": "__Host-EmoiAions=" + token})

    @app.get("/emoi/aionshome/live/{source}")
    async def current(source: str, request: Request, response: Response):
        async with connect(request, response) as client:
            if source not in SOURCES:
                raise HTTPException(404, "没有此原版资料源")
            day = datetime.now(timezone(timedelta(hours=8))).date()
            data, _ = await fetch(client, SOURCES[source][0].format(day=day))
            return project(source, data)

    @app.get("/emoi/aionshome/groups")
    async def group_index(request: Request, response: Response):
        async with connect(request, response) as client:
            return {"rooms": await rooms(client)}

    @app.get("/emoi/aionshome/groups/{ident}")
    async def group_archive(ident: str, request: Request, response: Response):
        async with connect(request, response) as client:
            return await transcript(client, ident)

    @app.get("/emoi/aionshome/updates/{conversation}")
    async def added_messages(conversation: str, request: Request, response: Response):
        async with connect(request, response) as client:
            known = imported(relay["DB_PATH"], conversation)
            return await transcript(client, conversation, known)

    return connect
