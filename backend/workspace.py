"""Émoi living pages: owner CRUD and room-scoped assistant tools.

Independent implementation informed by fang-claude's documented feature model.
Uses Tidal Echo's existing authenticated relay and SQLite database.
"""
import asyncio
import hashlib
import io
import json
import re
import sqlite3
import subprocess
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from fastapi import HTTPException, Request, Response

try:
    from . import emoi_capabilities, emoi_home_events, emoi_worldbooks, home_funds, home_health, home_research
    from . import emoi_aions_sync, emoi_aions_live, emoi_aionshome, emoi_epub, emoi_reality, home_catalog, home_creative_media, home_features, home_guest, home_kitchen, home_play, home_scenarios, home_story, home_trips, home_wallet
    from . import home_album, home_composition, home_family, home_media_library, home_reading, home_schedule, home_trip_memories
except ImportError:
    import emoi_capabilities
    import emoi_home_events
    import emoi_worldbooks
    import emoi_aionshome
    import emoi_aions_sync
    import emoi_aions_live
    import emoi_epub
    import emoi_reality
    import home_album
    import home_catalog
    import home_composition
    import home_creative_media
    import home_family
    import home_features
    import home_funds
    import home_guest
    import home_health
    import home_research
    import home_kitchen
    import home_media_library
    import home_play
    import home_reading
    import home_scenarios
    import home_schedule
    import home_trip_memories
    import home_story
    import home_trips
    import home_wallet

KINDS = {"journal", "todo", "event", "whisper", "book", "annotation", "report", "health", "memo", "mood",
         "trip", "story_chapter"} | home_features.KINDS | home_scenarios.KINDS | home_media_library.KINDS
SCOPES = {"shared", "gpt", "claude", "group", "private"}


def now():
    return datetime.now(timezone.utc).isoformat()


def init(path):
    with sqlite3.connect(path) as c:
        c.executescript("""
        -- AionsHome family_events.py storage, scoped to owner check-ins.
        CREATE TABLE IF NOT EXISTS family_user_events (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, source_id TEXT NOT NULL UNIQUE,
            metadata TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_family_user_events_created ON family_user_events(created_at DESC);
        CREATE TABLE IF NOT EXISTS emoi_workspace (
          id TEXT PRIMARY KEY, kind TEXT NOT NULL, scope TEXT NOT NULL,
          title TEXT NOT NULL, content TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}',
          author TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          version INTEGER NOT NULL DEFAULT 1, deleted INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS emoi_workspace_scope ON emoi_workspace(kind,scope,deleted);
        """)
        emoi_aions_sync.init(c)
        emoi_reality.init(c)
        home_guest.init(c)
        home_funds.init(c)
        home_health.init(c)
        home_research.init(c)
        home_album.init(c)
        home_reading.init_reviews(c)
        home_play.init(c)
        home_wallet.init(c)
        home_kitchen.init(c)
        home_creative_media.init(c)
        home_schedule.init(c)
        emoi_home_events.init(c)
        home_trip_memories.init(c)


def validate(body):
    if not isinstance(body, dict):
        raise HTTPException(422, "内容格式不正确")
    kind, scope = body.get("kind"), body.get("scope", "shared")
    title, content, data = body.get("title", ""), body.get("content", ""), body.get("data", {})
    if not isinstance(kind, str) or kind not in KINDS or not isinstance(scope, str) or scope not in SCOPES:
        raise HTTPException(422, "页面类型或可见范围不正确")
    if not isinstance(title, str) or not title.strip() or len(title) > 160:
        raise HTTPException(422, "请填写 160 字符以内的标题")
    if not isinstance(content, str) or len(content) > (1000000 if kind == "book" else 24000):
        raise HTTPException(422, "内容超过本页保存上限")
    if kind == "book" and isinstance(data, dict) and "epub" in data:
        data_limit = 128_000
    elif kind == "book" and isinstance(data, dict) and "note_sets" in data:
        data_limit = 18_000
    elif kind == "cinema_entry":
        data_limit = 40_000
    elif kind == "journal" and isinstance(data, dict) and "family_recap" in data:
        data_limit = 16_000
    else:
        data_limit = 8000
    if not isinstance(data, dict) or len(json.dumps(data, ensure_ascii=False)) > data_limit:
        raise HTTPException(422, "附加资料格式不正确")
    for key in ("date", "due"):
        if data.get(key):
            try:
                date.fromisoformat(data[key])
            except (ValueError, TypeError):
                raise HTTPException(422, "日期格式应为 YYYY-MM-DD")
    if data.get("time") and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(data["time"])):
        raise HTTPException(422, "时间格式应为 HH:MM")
    if "done" in data and not isinstance(data["done"], bool):
        raise HTTPException(422, "完成状态不正确")
    if (scope == "private") != (kind in {"memo", "mood"}):
        raise HTTPException(422, "心情记录与快捷备忘使用私密范围")
    if kind == "trip":
        content, data = home_trips.normalize(scope, content, data)
    if kind == "story_chapter":
        data = home_story.normalize(data, content)
    if kind == "journal" and data.get("emoi_story"):
        home_story.outline(data)
    if kind in home_media_library.KINDS:
        data = home_media_library.normalize(kind, scope, content, data)
    if kind == "mood":
        labels = {"good": "开心", "calm": "平静", "tired": "疲惫", "blue": "低落", "anxious": "紧张", "mixed": "说不清"}
        mood = data.get("mood")
        if not isinstance(mood, str) or mood not in labels or not data.get("date") or len(content) > 1000:
            raise HTTPException(422, "请选择心情和日期，备注最多 1000 字")
        title, data = labels[mood], {"mood": mood, "date": data["date"]}
    if kind == "memo":
        if not content.strip() or len(content) > 6000:
            raise HTTPException(422, "请填写 6000 字符以内的备忘")
        data = {"done": data.get("done", False)}
    if kind == "todo" and data.get("owner", "user") not in {"user", "gpt", "claude"}:
        raise HTTPException(422, "待办归属不正确")
    if kind == "todo" and "cycle" in data:
        cycle = data["cycle"]
        if cycle not in {"daily", "once", "timed"}:
            raise HTTPException(422, "清单类型不正确")
        try:
            ZoneInfo(data.get("timezone", "Asia/Shanghai"))
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            raise HTTPException(422, "清单时区不正确") from None
        if "cycle_day" in data:
            try:
                date.fromisoformat(data["cycle_day"])
            except (ValueError, TypeError):
                raise HTTPException(422, "清单日期不正确")
        if cycle == "timed":
            if data.get("trigger_at") is None and "in_minutes" in data:
                minutes = data["in_minutes"]
                if type(minutes) is not int or not 1 <= minutes <= 366 * 1440:
                    raise HTTPException(422, "提醒分钟数不正确")
                data["trigger_at"] = int(datetime.now(timezone.utc).timestamp() * 1000) + minutes * 60_000
            elif data.get("trigger_at") is None and "at" in data:
                match = re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", str(data["at"]))
                if not match:
                    raise HTTPException(422, "提醒时间应为 HH:MM")
                local = datetime.now(ZoneInfo(data.get("timezone", "Asia/Shanghai")))
                hour, minute = (int(x) for x in match.group().split(":"))
                target = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if target <= local:
                    target = (local + timedelta(days=1)).replace(hour=hour, minute=minute, second=0, microsecond=0)
                data["trigger_at"] = int(target.timestamp() * 1000)
            data.pop("in_minutes", None)
            data.pop("at", None)
            room = data.get("alarm_room")
            if type(data.get("trigger_at")) is not int or not 0 < data["trigger_at"] < 32503680000000 or room not in {"gpt", "claude", "group"} or scope not in {"shared", room}:
                raise HTTPException(422, "提醒时间或房间不正确")
        elif "trigger_at" in data and data["trigger_at"] is not None:
            raise HTTPException(422, "只有定时清单可以设置闹钟")
    if kind == "annotation" and (not isinstance(data.get("book_id"), str) or not isinstance(data.get("quote"), str)):
        raise HTTPException(422, "批注缺少书籍和引文")
    if kind == "annotation" and (not data["quote"].strip() or len(data["quote"]) > 2000 or "para" in data and (type(data["para"]) is not int or data["para"] < 0)):
        raise HTTPException(422, "批注引文或段落不正确")
    if kind == "book" and ("progress" in data and (type(data["progress"]) is not int or data["progress"] < 0) or data.get("status", "reading") not in ("planned", "reading", "finished")):
        raise HTTPException(422, "阅读进度或状态不正确")
    if kind == "book":
        home_reading.validate_book_marks(data)
        home_reading.normalize_note_sets(data)
        if "epub" in data:
            emoi_epub.validate_layout(data["epub"], len(re.split(r"\n\s*\n", content)))
        track = data.get("reading_track", "")
        if not isinstance(track, str) or len(track) > 80:
            raise HTTPException(422, "伴读曲目编号无效")
        home_reading.validate_reading_options(scope, data)
    if kind == "annotation":
        home_reading.span(data)
        if "reading_favorite" in data and type(data["reading_favorite"]) is not bool:
            raise HTTPException(422, "批注收藏状态不正确")
        replies = data.get("replies", [])
        if not isinstance(replies, list) or len(replies) > 24 or any(not isinstance(r, dict) or r.get("author") not in {"user", "gpt", "claude"} or not isinstance(r.get("text"), str) or not 0 < len(r["text"].strip()) <= 280 or not isinstance(r.get("at"), str) or len(r["at"]) > 40 for r in replies):
            raise HTTPException(422, "共读回复格式不正确")
    if kind in home_features.KINDS or kind in home_scenarios.KINDS:
        try:
            adapter = home_features if kind in home_features.KINDS else home_scenarios
            content, data = adapter.normalize(kind, content, data)
        except (ValueError, OverflowError, TypeError) as error:
            raise HTTPException(422, str(error)) from None
    return {"kind": kind, "scope": scope, "title": title.strip(), "content": content, "data": data}


def view(row):
    d = dict(row)
    d["data"] = json.loads(d["data"])
    return d


def family_timeline(c, since, until, zone):
    floor, ceiling = since.isoformat(), until.isoformat()
    items = home_kitchen.family_events(c, floor)
    for source, raw, stamp in c.execute("""SELECT source_id,metadata,created_at FROM family_user_events
            WHERE kind='daily_note' AND created_at>=? AND created_at<?""", (since.timestamp(), until.timestamp())):
        note = json.loads(raw)
        items.append({"kind":"daily_note", "source_id":source, "timestamp":stamp,
                      "title":note["title"], "detail":note["detail"], "attachments":[]})
    items.extend(home_trips.events(c, floor))
    items.extend(home_trip_memories.events(c, since.astimezone(zone).date(),
                                          until.astimezone(zone).date() - timedelta(days=1), zone))
    items.extend(home_media_library.cinema_events(c, floor, zone.key))
    items.extend(home_reading.finished_events(c, floor, zone.key))
    items.extend(home_reading.review_events(c, floor, ceiling))
    items.extend(home_scenarios.completed_scenes(c, floor))
    items.extend(home_features.wish_events(c, floor))
    items.extend(home_album.family_events(c, floor, ceiling))
    items.extend(home_story.family_events(c, floor, ceiling))
    packs = [view(row) for row in c.execute("""
        SELECT * FROM emoi_workspace WHERE kind='english_pack' AND scope='shared' AND deleted=0
        ORDER BY updated_at DESC,rowid DESC LIMIT 300
    """)]
    items.extend(home_scenarios.family_milestones(packs, zone.key, since, until))
    for event in home_play.family_events(c, floor, ceiling):
        instant = datetime.fromisoformat(event["created_at"])
        action = "喂了食" if event["action"] == "feed" else "收拾了住处"
        items.append({"kind": "pet_care", "timestamp": instant.timestamp(), "source_id": str(event["seq"]),
                      "title": f"给{event['pet_name']}{action}", "detail": "", "attachments": []})
    first, last = since.timestamp(), until.timestamp()
    selected = [item for item in items if first <= item["timestamp"] < last]
    for item in selected:
        item["key"] = home_family.item_key(item)
    return sorted(selected, key=lambda item: (item["timestamp"], item["key"]), reverse=True)


def family_context(db, zone_name, at=None):
    stamp = at or datetime.now(timezone.utc)
    last = stamp.astimezone(ZoneInfo(zone_name)).date()
    _, _, since, until, zone = home_family.period((last - timedelta(days=6)).isoformat(), last.isoformat(), zone_name)
    eligible = (item for item in family_timeline(db, since, until, zone)
                if not item.get("contact_id") and item["timestamp"] <= stamp.timestamp())
    selected = []
    for item in eligible:
        selected.append({**home_family.snapshot(item, zone), "key": item["key"]})
        if len(selected) == 6:
            break
    return list(reversed(selected))


def contact_home_context(db, contact_id):
    rows = db.execute("""
        SELECT kind,title,substr(content,1,200) AS content,json_extract(data,'$.status') AS status,
               CASE WHEN author='user' THEN 'user' ELSE 'contact' END AS source
        FROM emoi_workspace WHERE deleted=0 AND scope='shared' AND kind IN ('wish','gift')
          AND (author=? OR (author='user' AND json_extract(data,'$.contact_id')=?))
        ORDER BY updated_at DESC LIMIT 6
    """, (contact_id, contact_id)).fetchall()
    return [dict(row) for row in rows if emoi_capabilities.permission(
        db, contact_id, row["kind"], "read",
    )]


def store_contact_home(db, contact_id, message_id, item):
    if not isinstance(item, dict) or item.get("kind") not in ("wish", "gift"):
        return
    if not emoi_capabilities.permission(db, contact_id, item["kind"], "create", source="chat_home_item"):
        return
    try:
        record = validate({**item, "scope": "shared", "data": {}})
    except HTTPException:
        return
    ident = f"home-{message_id}"
    if record["kind"] == "gift":
        record["data"].update(sealed=True, favorite=False)
        if isinstance(item.get("upload"), str):
            record["data"]["upload"] = item["upload"]
    stamp = now()
    inserted = db.execute("""
        INSERT OR IGNORE INTO emoi_workspace VALUES(?,?,?,?,?,?,?,?,?,?,0)
    """, (ident, record["kind"], record["scope"], record["title"], record["content"],
          json.dumps(record["data"], ensure_ascii=False), contact_id, stamp, stamp, 1)).rowcount
    if inserted and record["kind"] == "gift":
        db.execute("UPDATE emoi_v2_messages SET gift_id=? WHERE id=?", (ident, message_id))
    return record["kind"] if inserted else None


async def broadcast_change(relay, kind=None):
    if relay.get("broadcast"):
        event = {"type": "workspace"}
        if kind:
            event["kind"] = kind
        await relay["broadcast"](relay["app_subs"], event)


def whisper_context(path, room, agent):
    if agent not in {"gpt", "claude"} or room not in {"emoi-" + agent, "emoi-group"}:
        return ""
    allowed = ("shared", "group" if room == "emoi-group" else agent)
    try:
        with sqlite3.connect(path) as c:
            rows = c.execute("SELECT title,content FROM emoi_workspace WHERE kind='whisper' AND deleted=0 AND scope IN (?,?) ORDER BY updated_at DESC LIMIT 4", allowed).fetchall()
        return "\n".join(title + "：" + content[:350] for title, content in rows)[:1600]
    except sqlite3.OperationalError:
        return ""


def register(app, relay):
    path = relay["DB_PATH"]

    @contextmanager
    def db():
        c = sqlite3.connect(path)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def save(body, actor="user", allowed=None, mid=None, version=None, create_id=None):
        body = validate(body)
        if allowed is not None and body["scope"] not in allowed:
            raise HTTPException(403, "本会话不能访问这个范围")
        ts = now()
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if create_id:
                existing = c.execute("SELECT * FROM emoi_workspace WHERE id=?", (create_id,)).fetchone()
                if existing:
                    if (existing["deleted"] or existing["kind"] != body["kind"] or existing["scope"] != body["scope"]
                            or existing["title"] != body["title"] or existing["content"] != body["content"]):
                        raise HTTPException(409, "手记已变更，请刷新列表")
                    return view(existing)
            old = c.execute("SELECT * FROM emoi_workspace WHERE id=? AND deleted=0", (mid,)).fetchone() if mid else None
            if mid and not old:
                raise HTTPException(404, "条目不存在")
            if old and allowed is not None and old["scope"] not in allowed:
                raise HTTPException(403, "本会话不能访问这个范围")
            home_story.check_save(c, body, old)
            home_media_library.check_save(c, body, old)
            if old and old["kind"] == body["kind"] == "track":
                previous = json.loads(old["data"])
                if previous.get("composition") and previous.get("upload") == body["data"].get("upload"):
                    body["data"]["composition"] = previous["composition"]
            if body["kind"] == "journal":
                body["data"].pop("activity_source", None)
                body["data"].pop("family_recap", None)
                previous = json.loads(old["data"]) if old and old["kind"] == "journal" else {}
                if previous.get("activity_source") and body["data"].get("emoi_story"):
                    body["data"]["activity_source"] = previous["activity_source"]
                if previous.get("family_recap"):
                    body["data"]["family_recap"] = previous["family_recap"]
            if body["kind"] in ("wish", "gift"):
                data = body["data"]
                prior = json.loads(old["data"]) if old and old["kind"] == body["kind"] else {}
                if body["kind"] == "wish" and body["scope"] == "shared" and data["status"] == "fulfilled":
                    data["fulfilled_at"] = prior.get("fulfilled_at") or ts
                if body["kind"] == "gift" and data.get("wish_id"):
                    if body["scope"] != "shared":
                        raise HTTPException(422, "共享礼物才能关联心愿")
                    if data.get("wish_id") != prior.get("wish_id") or data.get("contact_id") != prior.get("contact_id"):
                        home_features.linked_wish(c, data["wish_id"], data.get("contact_id") or (old["author"] if old else actor))
            if body["kind"] == "trip":
                home_trips.stamp_completion(body["data"], old, ts)
            if body["kind"] == "date_scene":
                earlier = json.loads(old["data"]) if old and old["kind"] == "date_scene" else {}
                track = body["data"].get("music_track")
                if track and track != earlier.get("music_track"):
                    home_media_library.track(c, track)
                if body["data"]["stage"] == "finished":
                    completed = earlier.get("completed_at") or (old["updated_at"] if earlier.get("stage") == "finished" else ts)
                    body["data"]["completed_at"] = completed
            if body["kind"] == "routine" and body["data"]["rule_id"]:
                schedule = body["data"]
                weekly = c.execute("""
                    SELECT data FROM emoi_workspace WHERE id=? AND kind='routine' AND scope=?
                      AND deleted=0 AND json_extract(data,'$.weekday') IS NOT NULL
                """, (schedule["rule_id"], body["scope"])).fetchone()
                if not weekly or date.fromisoformat(schedule["date"]).weekday() != json.loads(weekly["data"])["weekday"]:
                    raise HTTPException(422, "这个日期没有对应的每周例行")
                duplicate = c.execute("""
                    SELECT id FROM emoi_workspace WHERE kind='routine' AND scope=? AND deleted=0
                      AND json_extract(data,'$.date')=? AND json_extract(data,'$.rule_id')=?
                      AND id<>coalesce(?, '')
                """, (body["scope"], schedule["date"], schedule["rule_id"], mid)).fetchone()
                if duplicate:
                    raise HTTPException(409, "这个日期已有一条例行调整，请打开已有记录")
            if body["kind"] == "annotation":
                book = c.execute("SELECT scope,content FROM emoi_workspace WHERE id=? AND kind='book' AND deleted=0", (body["data"]["book_id"],)).fetchone()
                if not book or book["scope"] != body["scope"]:
                    raise HTTPException(422, "批注与书籍的范围必须一致")
                data = body["data"]
                anchor = home_reading.span(data)
                if anchor and home_reading.excerpt_at(home_reading.paragraphs(book["content"]), data["para"], anchor) != data["quote"]:
                    raise HTTPException(422, "批注引文与原文位置不一致")
                replies = body["data"].get("replies", [])
                before = json.loads(old["data"]) if old else {}
                if actor != "user":
                    data.pop("reading_favorite", None)
                    if "reading_favorite" in before:
                        data["reading_favorite"] = before["reading_favorite"]
                previous = before.get("replies", [])
                if replies[:len(previous)] != previous or len(replies) > len(previous) + 1 or (replies and len(replies) > len(previous) and replies[-1]["author"] != actor):
                    raise HTTPException(422, "不能改写已有的共读回复")
                if old and actor != "user" and old["author"] != actor:
                    if body["title"] != old["title"] or body["content"] != old["content"] or {k:v for k,v in body["data"].items() if k != "replies"} != {k:v for k,v in before.items() if k != "replies"}:
                        raise HTTPException(403, "只能回复他人的批注")
            if body["kind"] == "book":
                prior = json.loads(old["data"]) if old else {}
                if actor != "user":
                    body["data"].pop("reading_finished_on", None)
                    if (prior.get("reading_finished_on") and body["scope"] == "shared"
                            and body["data"].get("status") == "finished"):
                        body["data"]["reading_finished_on"] = prior["reading_finished_on"]
                playlist = body["data"].get("reading_playlist")
                if playlist and playlist != prior.get("reading_playlist") and not c.execute("""
                    SELECT 1 FROM emoi_workspace WHERE id=? AND kind='playlist' AND scope='shared' AND deleted=0
                """, (playlist,)).fetchone():
                    raise HTTPException(422, "伴读歌单已不可用")
                home_reading.check_note_sets(c, body, old)
            # Check the expected version within the write transaction.
            if old:
                if version != old["version"]:
                    raise HTTPException(409, "条目已经更新，请刷新后再修改")
                if body["kind"] != old["kind"]:
                    raise HTTPException(422, "不能改变条目类型")
                if body["kind"] == "book":
                    previous_layout = json.loads(old["data"]).get("epub")
                    if previous_layout != body["data"].get("epub") or (previous_layout and body["content"] != old["content"]):
                        raise HTTPException(422, "EPUB 正文和版式请通过导入新版本更新")
                if old["kind"] == "book" and body["scope"] != old["scope"]:
                    c.execute("UPDATE emoi_workspace SET scope=?,version=version+1,updated_at=? WHERE kind='annotation' AND json_extract(data,'$.book_id')=? AND deleted=0", (body["scope"], ts, mid))
                    c.execute("UPDATE emoi_reading_reviews SET family_at=NULL,version=version+1 WHERE book_id=? AND family_at IS NOT NULL", (mid,))
                c.execute("UPDATE emoi_workspace SET scope=?,title=?,content=?,data=?,updated_at=?,version=version+1 WHERE id=?", (body["scope"], body["title"], body["content"], json.dumps(body["data"], ensure_ascii=False), ts, mid))
            else:
                mid = create_id or uuid.uuid4().hex
                c.execute("INSERT INTO emoi_workspace VALUES(?,?,?,?,?,?,?,?,?,?,0)", (mid, body["kind"], body["scope"], body["title"], body["content"], json.dumps(body["data"], ensure_ascii=False), actor, ts, ts, 1))
            if body["kind"] == "routine":
                old_root = json.loads(old["data"])["rule_id"] if old else ""
                for root in {old_root or mid, body["data"]["rule_id"] or mid}:
                    home_schedule.sync(c, root)
            return view(c.execute("SELECT * FROM emoi_workspace WHERE id=?", (mid,)).fetchone())

    def active_contact(c, contact_id):
        if not isinstance(contact_id, str) or not contact_id or len(contact_id) > 64:
            raise HTTPException(422, "请选择联系人")
        person = c.execute("""
            SELECT id,name,notes,profile,model_route FROM emoi_v2_contacts WHERE id=? AND archived=0
        """, (contact_id,)).fetchone()
        if not person:
            raise HTTPException(404, "联系人不可用")
        return {**dict(person), "persona": (person["notes"] + "\n" + (json.loads(person["profile"]).get("instructions") or ""))[:6000]}

    def workspace_kind(c, kind, limit=500):
        return [view(row) for row in c.execute("""
            SELECT * FROM emoi_workspace WHERE kind=? AND scope='shared' AND deleted=0
            ORDER BY updated_at DESC,rowid DESC LIMIT ?
        """, (kind, limit))]

    async def ask(person, messages, *, purpose="workspace", private_context=True):
        if not person["model_route"] or not relay.get("loop_base_url"):
            raise HTTPException(503, "请先为联系人绑定可用模型")
        section = ""
        if private_context:
            with db() as c:
                messages, section, decision = emoi_worldbooks.inject_messages(c, person, messages, purpose)
        try:
            body = {"route": person["model_route"], "messages": messages}
            headers = {"Authorization": "Bearer " + relay.get("SECRET", relay.get("RELAY_SECRET", ""))}
            async with httpx.AsyncClient(timeout=95, trust_env=False) as client:
                response = await client.post(relay["loop_base_url"]() + "/loop/living-generate",
                                             json=body, headers=headers)
                response.raise_for_status()
                result = response.json()
            answer = result.get("text") if isinstance(result, dict) else None
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("empty generation")
            if private_context:
                with db() as c:
                    emoi_worldbooks.record_direct_receipt(
                        c, person["id"], uuid.uuid4().hex, section, purpose=purpose, decision=decision,
                    )
            return answer
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "联系人暂时没有生成结果，请检查模型连接或重试") from None

    async def publish(kind):
        await broadcast_change(relay, kind)

    def aions_origin():
        try:
            config = json.loads(Path(path).with_name("aionshome.json").read_text(encoding="utf-8"))
            return emoi_aionshome.origin(config.get("origin"))
        except (OSError, ValueError, AttributeError):
            return ""

    native_connect = emoi_aions_live.register(app, relay, aions_origin)
    emoi_aions_sync.register(app, native_connect, db, validate, save, publish)

    @app.get("/emoi/aionshome")
    def aions_home(request: Request):
        relay["check_auth"](request)
        return {"installed": bool(aions_origin()), "revision": emoi_aionshome.PIN,
                "groups": emoi_aionshome.CAPABILITIES}

    @app.post("/emoi/aionshome/launch")
    async def launch_aions_home(request: Request):
        relay["check_auth"](request)
        audience = aions_origin()
        if not audience:
            raise HTTPException(503, "AionsHome 原版服务尚未安装")
        body = await request.json()
        target = body.get("path") if isinstance(body, dict) else None
        if not isinstance(target, str) or target not in emoi_aionshome.DESTINATIONS:
            raise HTTPException(422, "请选择已登记的 AionsHome 页面")
        key = emoi_aionshome.key_from_relay(relay["SECRET"])
        purpose = "embed-ticket" if body.get("embedded") is True else "ticket"
        return {"url": audience + "/__emoi/session",
                "ticket": emoi_aionshome.signed(key, purpose, audience, 45, target)}

    @app.api_route("/emoi/aionshome/shared/{kind}", methods=["GET", "POST"])
    async def shared_native_records(kind: str, request: Request, offset: int = 0, entry: str = ""):
        if kind not in {"journal", "book"} or offset < 0 or (entry and not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", entry)):
            raise HTTPException(422, "共享资料参数有误")
        audience = aions_origin()
        key = emoi_aionshome.key_from_relay(relay["SECRET"])
        token = emoi_aionshome.verify(key, request.headers.get("x-emoi-proof"), "workspace", audience)
        if not audience or not token:
            raise HTTPException(403, "共享连接未认证")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 100000:
                raise HTTPException(413, "内容过长")
            raw.extend(chunk)
        binding = f"{request.method}/{kind}/{offset}/{entry}/" + hashlib.sha256(raw).hexdigest()
        if token.get("path") != binding:
            raise HTTPException(403, "共享请求不匹配")
        if request.method == "GET":
            with db() as c:
                if entry:
                    row = c.execute("""SELECT id,title,content,updated_at FROM emoi_workspace
                        WHERE kind=? AND id=? AND scope='shared' AND deleted=0""", (kind, entry)).fetchone()
                    if not row:
                        raise HTTPException(404, "这条记录已移除")
                    return dict(row)
                rows = c.execute("""SELECT id,title,updated_at FROM emoi_workspace
                    WHERE kind=? AND scope='shared' AND deleted=0
                    ORDER BY updated_at DESC,id DESC LIMIT 21 OFFSET ?""", (kind, offset)).fetchall()
                return {"items": [dict(r) for r in rows[:20]], "more": len(rows) > 20}
        if kind != "journal" or offset or entry:
            raise HTTPException(405, "此操作仅用于新建共享日记")
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError):
            raise HTTPException(422, "日记格式有误")
        if not isinstance(body, dict) or not isinstance(body.get("content"), str) or not body["content"].strip():
            raise HTTPException(422, "请填写日记正文")
        if not isinstance(body.get("id"), str) or not re.fullmatch(r"[0-9a-f-]{36}", body["id"]):
            raise HTTPException(422, "缺少手记编号")
        create_id = uuid.uuid5(uuid.NAMESPACE_URL, "emoi/shared/journal/" + body["id"]).hex
        record = save({"kind": "journal", "scope": "shared", "title": body.get("title"),
                       "content": body["content"]}, create_id=create_id)
        await publish("journal")
        return {"id": record["id"]}

    @app.post("/emoi/aionshome/import")
    async def import_aions_home(request: Request):
        relay["check_auth"](request)
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > emoi_aionshome.SNAPSHOT_LIMIT:
                raise HTTPException(413, "请选择 8 MB 以内的 AionsHome 资料包")
            raw.extend(part)
        return await import_snapshot(raw)

    @app.post("/emoi/aionshome/collect/{kind}")
    async def collect_native_records(kind: str, request: Request):
        relay["check_auth"](request)
        if kind not in emoi_aionshome.SNAPSHOT_KINDS:
            raise HTTPException(404, "未知资料类别")
        audience = aions_origin()
        if not audience:
            raise HTTPException(503, "服务器尚未配置历史资料源")
        key = emoi_aionshome.key_from_relay(relay["SECRET"])
        session = emoi_aionshome.signed(key, "session", audience, 30)
        headers = {"Host": audience.removeprefix("https://"), "Cookie": "__Host-EmoiAions=" + session}
        raw = bytearray()
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
                async with client.stream("GET", "http://emoi-aions-native:8080/__emoi/export",
                                         headers=headers, params={"kind": kind}) as response:
                    response.raise_for_status()
                    async for part in response.aiter_bytes():
                        if len(raw) + len(part) > emoi_aionshome.SNAPSHOT_LIMIT:
                            raise HTTPException(413, "资料超过单次导入上限")
                        raw.extend(part)
        except httpx.HTTPError:
            raise HTTPException(503, "历史资料服务暂时无法连接") from None
        return await import_snapshot(raw, expected_kind=kind)

    async def import_snapshot(raw, expected_kind=None):
        invalid = HTTPException(422, "不是可识别的 AionsHome 资料包")
        try:
            packet = json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            raise invalid from None
        items = packet.get("records") if isinstance(packet, dict) else None
        if not isinstance(items, list) or len(items) > emoi_aionshome.SNAPSHOT_ENTRIES or packet.get("format") != emoi_aionshome.SNAPSHOT_FORMAT:
            raise invalid
        prepared = []
        for row in items:
            if not isinstance(row, dict):
                raise invalid
            source_id, kind = row.get("id"), row.get("kind")
            if type(source_id) is int and source_id >= 0:
                source_id = str(source_id)
            if expected_kind and kind != expected_kind:
                raise invalid
            if not home_reading.valid_id(source_id) or not isinstance(kind, str) or kind not in emoi_aionshome.SNAPSHOT_KINDS:
                raise invalid
            meta = {}
            if kind == "journal" and row.get("date"):
                meta["date"] = row["date"]
            if kind == "memo":
                meta["done"] = row.get("done") is True
            record = validate({"kind": kind, "scope": "private" if kind == "memo" else "shared",
                              "title": row.get("title"), "content": row.get("content"), "data": meta})
            prepared.append((source_id, record))
        stamp, counts = now(), Counter()
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            for source_id, row in prepared:
                if c.execute("SELECT 1 FROM emoi_aions_pairs WHERE kind=? AND native_id=?",
                             (row["kind"], source_id)).fetchone():
                    continue
                ident = emoi_aions_sync.local_key(row["kind"], source_id)
                change = c.execute("""
                    INSERT OR IGNORE INTO emoi_workspace VALUES(?,?,?,?,?,?,'user',?,?,1,0)
                """, (ident, row["kind"], row["scope"], row["title"], row["content"],
                      json.dumps(row["data"], ensure_ascii=False), stamp, stamp))
                if change.rowcount:
                    counts[row["kind"]] += 1
        for kind in counts:
            await publish(kind)
        return {"imported": dict(counts), "duplicates": len(prepared) - sum(counts.values()), "skipped": packet.get("skipped", 0)}

    emoi_reality.register(app, relay, db)
    emoi_home_events.register(app, relay, db)
    home_guest.register(app, relay, active_contact, ask)
    home_funds.register(app, relay, db, active_contact, ask)
    home_health.register(app, relay, db, active_contact, ask)
    home_research.register(app, relay, db, active_contact, ask)
    home_play.register(app, relay, db, active_contact, ask, publish)
    home_wallet.register(app, relay, db)
    home_kitchen.register(app, relay["check_auth"], db, now, publish)
    home_creative_media.register(app, relay, db, active_contact)
    schedule = home_schedule.register(app, relay, db, now, publish)
    home_trip_memories.register(app, relay["check_auth"], db, now, publish)

    @app.post("/emoi/workspace/gifts/{ident}/{operation}")
    async def update_gift(ident: str, operation: str, request: Request):
        relay["check_auth"](request)
        if operation not in {"open", "favorite", "unfavorite", "fulfill"}:
            raise HTTPException(422, "礼物操作无效")
        wish_change = None
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM emoi_workspace WHERE id=? AND kind='gift' AND deleted=0", (ident,)).fetchone()
            if not row:
                raise HTTPException(404, "礼物不可用")
            item = view(row)
            data = item["data"]
            if operation == "fulfill":
                if item["scope"] != "shared" or not data.get("wish_id"):
                    raise HTTPException(422, "这份礼物没有关联的共享心愿")
                if data.get("sealed") and not data.get("opened_at"):
                    raise HTTPException(409, "请先拆开礼物")
                wish = home_features.linked_wish(c, data["wish_id"], data.get("contact_id") or item["author"])
                wish_change = view(wish)
                if wish_change["data"]["status"] == "released":
                    raise HTTPException(409, "心愿已放下，可在心愿单重新开启")
                if wish_change["data"]["status"] != "fulfilled":
                    stamp = now()
                    wish_change["data"].update(status="fulfilled", fulfilled_at=stamp)
                    c.execute("UPDATE emoi_workspace SET data=?,updated_at=?,version=version+1 WHERE id=?",
                              (json.dumps(wish_change["data"], ensure_ascii=False), stamp, wish["id"]))
                    wish_change = view(c.execute("SELECT * FROM emoi_workspace WHERE id=?", (wish["id"],)).fetchone())
            elif operation == "open":
                if data.get("sealed") and not data.get("opened_at"):
                    data["opened_at"] = now()
            else:
                if data.get("sealed") and not data.get("opened_at"):
                    raise HTTPException(409, "拆开礼物后就能收藏")
                data["favorite"] = operation == "favorite"
            if view(row)["data"] != data:
                c.execute("UPDATE emoi_workspace SET data=?,updated_at=?,version=version+1 WHERE id=?",
                          (json.dumps(data, ensure_ascii=False), now(), ident))
            saved = view(c.execute("SELECT * FROM emoi_workspace WHERE id=?", (ident,)).fetchone())
        if saved["version"] != row["version"]:
            await broadcast_change(relay, "gift")
        if wish_change is not None:
            await broadcast_change(relay, "wish")
            return {"item": saved, "wish": wish_change}
        return {"item": saved}

    @app.get("/emoi/workspace/reading/books/{book_id}/reviews")
    def reading_reviews(book_id: str, request: Request, review_id: str = ""):
        relay["check_auth"](request)
        if review_id and not home_reading.valid_id(review_id):
            raise HTTPException(422, "读后感编号无效")
        with db() as c:
            home_reading.review_book(c, book_id)
            rows = [dict(row) for row in c.execute("""
                SELECT * FROM emoi_reading_reviews WHERE book_id=?
                ORDER BY (id=?) DESC,updated_at DESC,rowid DESC LIMIT 128
            """, (book_id, review_id))]
        return {"reviews": rows}

    @app.post("/emoi/workspace/reading/books/{book_id}/reviews")
    async def create_reading_review(book_id: str, request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict) or not home_reading.valid_id(body.get("id")):
            raise HTTPException(422, "读后感编号无效")
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            home_reading.review_book(c, book_id)
            row = home_reading.insert_review(c, body["id"], book_id, now(), body.get("content"))
        return {"review": row}

    @app.patch("/emoi/workspace/reading/books/{book_id}/reviews/{review_id}")
    async def change_reading_review(book_id: str, review_id: str, request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("version")) is not int or not home_reading.valid_id(review_id):
            raise HTTPException(422, "读后感版本无效")
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            book = home_reading.review_book(c, book_id)
            row = c.execute("SELECT * FROM emoi_reading_reviews WHERE id=? AND book_id=?", (review_id, book_id)).fetchone()
            if not row:
                raise HTTPException(404, "这条读后感已不可用")
            if row["version"] != body["version"]:
                raise HTTPException(409, "读后感已更新，请刷新后再试")
            fields = dict(row)
            if "content" in body:
                if row["author"] != "user":
                    raise HTTPException(403, "可以收藏 AI 的原话，正文由原作者保留")
                fields["content"] = home_reading.validated_review(body["content"])
            if "family" in body:
                if type(body["family"]) is not bool or (body["family"] and book["scope"] != "shared"):
                    raise HTTPException(422, "只有共享书籍的读后感可以加入家庭动态")
                fields["family_at"] = (row["family_at"] or now()) if body["family"] else None
            journal = None
            if body.get("journal") is True:
                journal_id = row["journal_id"]
                journal = c.execute("""
                    SELECT * FROM emoi_workspace WHERE id=? AND kind='journal' AND scope=? AND deleted=0
                """, (journal_id, book["scope"])).fetchone()
                if not journal:
                    ident, stamp = uuid.uuid4().hex, now()
                    title = ("读后感 · " + book["title"])[:160]
                    content = fields["author_name"] + " · 读后感\n\n" + fields["content"]
                    c.execute("INSERT INTO emoi_workspace VALUES(?,?,?,?,?,?,?,?,?,?,0)",
                              (ident, "journal", book["scope"], title, content, "{}", "user", stamp, stamp, 1))
                    fields["journal_id"] = ident
                    journal = c.execute("SELECT * FROM emoi_workspace WHERE id=?", (ident,)).fetchone()
            if fields != dict(row):
                fields.update(updated_at=now(), version=row["version"] + 1)
                c.execute("""
                    UPDATE emoi_reading_reviews
                    SET content=:content,family_at=:family_at,journal_id=:journal_id,updated_at=:updated_at,version=:version
                    WHERE id=:id
                """, fields)
        if fields["family_at"] != row["family_at"]:
            await broadcast_change(relay, "reading_review")
        if journal and fields["journal_id"] != row["journal_id"]:
            await broadcast_change(relay, "journal")
        return {"review": fields, "journal": view(journal) if journal else None}

    @app.post("/emoi/workspace/reading/import")
    async def import_epub(request: Request, scope: str, title: str = ""):
        relay["check_auth"](request)
        if scope not in {"shared", "gpt", "claude", "group"} or len(title) > 160:
            raise HTTPException(422, "请选择书籍范围并填写有效的标题")
        raw = await emoi_epub.read_upload(request)
        try:
            book = await asyncio.to_thread(emoi_epub.extract_epub, raw, True)
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        uploaded = {}
        try:
            for key, (data, mime) in book["assets"].items():
                ext = emoi_epub.IMAGE_TYPES[mime]
                file = relay["save_upload_bytes"](data, "epub." + ext, mime)
                uploaded[key] = file["url"].rsplit("/", 1)[-1]
            placement = [{"file": uploaded[image["path"]], "after": image["after"], "alt": image["alt"]}
                         for image in book["placements"]]
            layout = {"chapters": book["chapters"], "images": placement, "cover": uploaded.get(book["cover"], "")}
            item = save({"kind": "book", "scope": scope, "title": book["title"] or title.strip() or "未命名 EPUB",
                         "content": book["content"], "data": {"progress": 0, "epub": layout}})
        except Exception:
            if relay.get("UPLOAD_DIR"):
                for stored in uploaded.values():
                    (relay["UPLOAD_DIR"] / stored).unlink(missing_ok=True)
            raise
        await broadcast_change(relay, "book")
        return {"item": item}

    @app.get("/emoi/workspace/stories/{story_id}/export")
    async def export_story(story_id: str, request: Request, format: str = "txt", chapter_id: str = "",
                           include_drafts: bool = False):
        relay["check_auth"](request)
        if format not in ("txt", "docx"):
            raise HTTPException(422, "请选择 TXT 或 Word")
        illustrations = {}
        with db() as c:
            row = c.execute("""
                SELECT * FROM emoi_workspace WHERE id=? AND deleted=0
                AND ((kind='journal' AND json_extract(data,'$.emoi_story')=1)
                     OR (kind='date_scene' AND json_type(data,'$.theater')='object'))
            """, (story_id,)).fetchone()
            if not row or (chapter_id and row["kind"] != "journal"):
                raise HTTPException(404, "没有找到要导出的作品")
            title = row["title"]
            if row["kind"] == "journal":
                title, compiled, _, _, _, chapter_art = home_story.edition(
                    c, row, chapter_id, include_drafts=include_drafts)
                paragraphs = compiled.splitlines()
                illustrations = chapter_art
            elif format == "docx":
                illustrations = {entry["frame"] + 1: entry for entry in home_creative_media.theater_art(c, story_id)}
        if row["kind"] == "date_scene":
            content, data = json.loads(row["content"]), json.loads(row["data"])
            role = data["theater"]
            paragraphs = [content["outline"]]
            player = role.get("player_role") or "我"
            paragraphs += [(player if turn["role"] == "user" else role["name"]) + "："
                           + turn["content"] for turn in content["turns"]]
            if content.get("summary"):
                paragraphs.append(content["summary"])
        if format == "txt":
            return Response("\n".join([title, "", *paragraphs]), media_type="text/plain",
                            headers={"Cache-Control": "no-store"})
        def word():
            from docx import Document
            from docx.image.exceptions import InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError
            from docx.shared import Inches
            invalid_xml = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
            file = Document()
            file.add_heading(invalid_xml.sub("", title), 0)
            for index, paragraph in enumerate(paragraphs):
                file.add_paragraph(invalid_xml.sub("", paragraph))
                illustration = illustrations.get(index)
                if not illustration:
                    continue
                upload = illustration["file"]
                if not home_creative_media.PICTURE.fullmatch(upload) or not relay.get("UPLOAD_DIR"):
                    continue
                path = relay["UPLOAD_DIR"] / upload
                caption = invalid_xml.sub("", illustration["caption"])
                try:
                    asset = str(path)
                    if path.suffix == ".webp":
                        result = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-frames:v", "1",
                                                 "-threads", "1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"],
                                                capture_output=True, timeout=15, check=True)
                        asset = io.BytesIO(result.stdout)
                    file.add_picture(asset, width=Inches(5.5))
                    file.add_paragraph(caption)
                except (OSError, ValueError, subprocess.SubprocessError,
                        InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError):
                    file.add_paragraph(caption + "（图片暂不可用）")
            buffer = io.BytesIO()
            file.save(buffer)
            return buffer.getvalue()
        try:
            binary = await asyncio.to_thread(word)
        except ImportError:
            raise HTTPException(503, "当前服务没有安装 Word 导出组件") from None
        return Response(binary, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Cache-Control": "no-store"})

    @app.post("/emoi/workspace/stories/from-activity")
    async def story_from_activity(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        kind, source = (body.get("kind"), body.get("id")) if isinstance(body, dict) else (None, None)
        if not isinstance(kind, str) or kind not in home_story.ACTIVITIES or not isinstance(source, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", source):
            raise HTTPException(422, "请选择要保留的活动记录")
        set_id = body.get("set_id") if kind == "reading_notes" else ""
        if kind == "reading_notes" and not home_reading.valid_id(set_id):
            raise HTTPException(422, "请选择已保存的摘记合集")
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            previous = c.execute("""
                SELECT * FROM emoi_workspace WHERE kind='journal' AND deleted=0 AND json_extract(data,'$.emoi_story')=1
                  AND json_extract(data,'$.activity_source.kind')=? AND json_extract(data,'$.activity_source.id')=?
                  AND coalesce(json_extract(data,'$.activity_source.set_id'),'')=?
                ORDER BY created_at,id LIMIT 1
            """, (kind, source, set_id)).fetchone()
            if previous:
                return {"item": view(previous), "created": False}
            title, paragraphs = home_story.activity_material(c, kind, source, set_id)
            content = "\n\n".join(part for part in paragraphs if part.strip())
            metadata = {"emoi_story": True, "activity_source": {"kind": kind, "id": source}}
            if kind == "trip_memory":
                metadata["activity_source"]["trip_id"] = home_trip_memories.find(c, source)["trip_id"]
            if set_id:
                metadata["activity_source"]["set_id"] = set_id
            draft = validate({"kind": "journal", "scope": "shared", "title": title[:160], "content": content, "data": metadata})
            stamp, ident = now(), uuid.uuid4().hex
            c.execute("INSERT INTO emoi_workspace VALUES(?, 'journal', ?, ?, ?, ?, 'user', ?, ?, 1, 0)",
                      (ident, draft["scope"], draft["title"], draft["content"], json.dumps(metadata), stamp, stamp))
            item = view(c.execute("SELECT * FROM emoi_workspace WHERE id=?", (ident,)).fetchone())
        await broadcast_change(relay, "journal")
        return {"item": item, "created": True}

    @app.post("/emoi/workspace/stories/{story_id}/writing")
    async def suggest_writing(story_id: str, request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("version")) is not int:
            raise HTTPException(422, "请先保存番外")
        mode, instructions = body.get("mode"), body.get("instructions", "")
        if not isinstance(mode, str) or mode not in home_story.WRITING_ACTIONS or not isinstance(instructions, str) or len(instructions) > 1200:
            raise HTTPException(422, "请选择创作方式，要求最多 1200 字")
        number, title, draft = body.get("number"), body.get("title", ""), body.get("draft", "")
        if (mode != "outline" and (type(number) is not int or not 1 <= number <= home_story.MAX_CHAPTERS
                or not isinstance(title, str) or not 1 <= len(title.strip()) <= 160
                or not isinstance(draft, str) or len(draft) > 24000)):
            raise HTTPException(422, "请填写有效的章号、章名与正文")
        if mode in ("continue", "revise") and not draft.strip():
            raise HTTPException(422, "请先填写当前章节正文")
        if mode == "revise" and len(draft) > 21000:
            raise HTTPException(422, "修改超过 21000 字的章节时，请先缩短本章")
        card_id = body.get("card_id", "")
        if card_id and (not isinstance(card_id, str) or len(card_id) > 64):
            raise HTTPException(422, "请选择剧场角色卡")
        with db() as c:
            story = home_story.story_row(c, story_id)
            if story["version"] != body["version"]:
                raise HTTPException(409, "番外已经更新，请刷新后再生成")
            person = active_contact(c, body.get("contact_id"))
            card = None
            if card_id:
                card = c.execute("""
                    SELECT title,content,data FROM emoi_workspace
                    WHERE id=? AND kind='theater_card' AND scope='shared' AND deleted=0
                """, (card_id,)).fetchone()
                if not card:
                    raise HTTPException(404, "角色卡不可用")
            earlier = [row for row in home_story.chapter_rows(c, story_id)
                       if row["scope"] == story["scope"]
                       and (mode == "outline" or json.loads(row["data"])["number"] < number)][-2:]
            current = draft[-10000:] if mode == "continue" else draft if mode == "revise" else ""
            messages = home_story.writing_messages(story, earlier, person, card,
                (mode, number, title, current, instructions.strip()))
        answer = await ask(person, messages, purpose="story")
        return {"text": answer.strip()[:2500 if mode == "outline" else 10000], "author": person["name"]}

    @app.post("/emoi/workspace/stories/{story_id}/publish")
    async def publish_story(story_id: str, request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("version")) is not int:
            raise HTTPException(422, "请选择已保存的番外版本")
        chapter_id = body.get("chapter_id", "")
        if not isinstance(chapter_id, str) or len(chapter_id) > 64:
            raise HTTPException(422, "请选择已保存的章节")
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            story = home_story.story_row(c, story_id)
            if story["version"] != body["version"]:
                raise HTTPException(409, "番外已经更新，请刷新后发布")
            title, compiled, chapters, headings, pictures, _ = home_story.edition(
                c, story, chapter_id, body.get("chapter_versions"), publishing=True)
            if not compiled.strip():
                raise HTTPException(422, "先写下番外正文")
            editions = c.execute("""
                SELECT * FROM emoi_workspace WHERE kind='book' AND deleted=0
                AND json_extract(data,'$.source_story_id')=? AND coalesce(json_extract(data,'$.source_chapter_id'),'')=?
                AND scope=? AND title=? AND content=?
                ORDER BY created_at,id LIMIT 1
            """, (story_id, chapter_id, story["scope"], title, compiled)).fetchall()
            layout = {"chapters": headings, "images": pictures, "cover": ""} if chapters else None
            published = next((row for row in editions if json.loads(row["data"]).get("epub") == layout), None)
            if published:
                return {"item": view(published), "created": False}
            stamp, ident = now(), uuid.uuid4().hex
            metadata = {"source_story_id": story_id, "source_story_version": story["version"],
                        "progress": 0, "status": "reading"}
            if chapter_id:
                metadata["source_chapter_id"] = chapter_id
            if chapters:
                metadata["source_chapter_versions"] = chapters
                metadata["epub"] = layout
            book = validate({"kind": "book", "scope": story["scope"], "title": title,
                             "content": compiled, "data": metadata})
            c.execute("""
                INSERT INTO emoi_workspace VALUES(?, 'book', ?, ?, ?, ?, 'user', ?, ?, 1, 0)
            """, (ident, book["scope"], book["title"], book["content"], json.dumps(metadata), stamp, stamp))
            item = view(c.execute("SELECT * FROM emoi_workspace WHERE id=?", (ident,)).fetchone())
        await broadcast_change(relay, "book")
        return {"item": item, "created": True}

    @app.get("/emoi/workspace/routines")
    async def routines(request: Request, day: date):
        relay["check_auth"](request)
        with db() as c:
            records = workspace_kind(c, "routine", 2000)
        return {"items": home_scenarios.project_routine(records, day)}

    @app.get("/emoi/workspace/family")
    async def family(request: Request, zone: str = "Asia/Shanghai", start: str = "", end: str = ""):
        relay["check_auth"](request)
        first, last, since, until, local = home_family.period(start, end, zone)
        with db() as c:
            items = family_timeline(c, since, until, local)
        return {"items": items, "start": first.isoformat(), "end": last.isoformat(), "zone": local.key}

    @app.post("/emoi/workspace/family/notes")
    async def add_family_note(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "请填写生活动态")
        title, detail = body.get("title"), body.get("detail", "")
        if (not isinstance(title, str) or not 1 <= len(title.strip()) <= 80 or
                not isinstance(detail, str) or len(detail) > 240):
            raise HTTPException(422, "标题限 80 字，详情限 240 字")
        try:
            source = str(uuid.UUID(str(body.get("id"))))
        except ValueError:
            raise HTTPException(422, "动态编号无效") from None
        payload = json.dumps({"title":title.strip(),"detail":detail.strip()}, ensure_ascii=False)
        with db() as c:
            added = c.execute("""INSERT OR IGNORE INTO family_user_events
                (id,kind,source_id,metadata,created_at) VALUES(?,'daily_note',?,?,?)""",
                ("family_" + uuid.uuid4().hex, source, payload, datetime.now(timezone.utc).timestamp())).rowcount
            if not added and not c.execute("""SELECT 1 FROM family_user_events
                    WHERE source_id=? AND kind='daily_note' AND metadata=?""", (source,payload)).fetchone():
                raise HTTPException(409, "动态编号已使用")
        return {"id":source, "created":bool(added)}

    @app.delete("/emoi/workspace/family/notes/{source}")
    async def remove_family_note(source: uuid.UUID, request: Request):
        relay["check_auth"](request)
        with db() as c:
            c.execute("DELETE FROM family_user_events WHERE kind='daily_note' AND source_id=?", (str(source),))
        return {"ok":True}

    @app.post("/emoi/workspace/family/recaps")
    async def save_family_recap(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "家庭回顾格式不正确")
        first, last, since, until, local = home_family.period(body.get("start"), body.get("end"), body.get("zone", "Asia/Shanghai"))
        keys, title, note = body.get("keys"), body.get("title"), body.get("note", "")
        if (not isinstance(keys, list) or not 1 <= len(keys) <= 16
                or not all(isinstance(key, str) and re.fullmatch(r"[a-f0-9]{24}", key) for key in keys)
                or len(set(keys)) != len(keys)
                or not isinstance(title, str) or not 0 < len(title.strip()) <= 160
                or not isinstance(note, str) or len(note) > 1600):
            raise HTTPException(422, "请填写标题，并选择 1 至 16 条不同的动态")
        title, note = title.strip(), note.strip()
        start, end = first.isoformat(), last.isoformat()
        fingerprint = hashlib.sha256(json.dumps([start, end, local.key, sorted(keys), title, note], ensure_ascii=False).encode()).hexdigest()
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            prior = c.execute("""
                SELECT * FROM emoi_workspace WHERE kind='journal' AND deleted=0 AND scope='shared'
                  AND json_extract(data,'$.family_recap.fingerprint')=? LIMIT 1
            """, (fingerprint,)).fetchone()
            if prior:
                return {"item": view(prior), "created": False}
            chosen = set(keys)
            selected = [item for item in reversed(family_timeline(c, since, until, local)) if item["key"] in chosen]
            if len(selected) != len(keys):
                raise HTTPException(409, "有动态已经变化，请刷新后重新选择")
            if any(item.get("contact_id") for item in selected):
                raise HTTPException(403, "联系人专属动态无法写入共享回顾")
            items = [home_family.snapshot(item, local) for item in selected]
            metadata = {"date": end, "family_recap": {"start": start, "end": end, "zone": local.key,
                                                    "fingerprint": fingerprint, "items": items}}
            content = "\n\n".join(([note] if note else []) + home_family.lines(items))
            stamp, ident = now(), uuid.uuid4().hex
            c.execute("""
                INSERT INTO emoi_workspace VALUES(?, 'journal', 'shared', ?, ?, ?, 'user', ?, ?, 1, 0)
            """, (ident, title, content, json.dumps(metadata, ensure_ascii=False), stamp, stamp))
            item = view(c.execute("SELECT * FROM emoi_workspace WHERE id=?", (ident,)).fetchone())
        await broadcast_change(relay, "journal")
        return {"item": item, "created": True}

    @app.patch("/emoi/workspace/trips/{trip_id}/stops/{index}")
    async def change_trip_stop(trip_id: str, index: int, request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("done")) is not bool or type(body.get("version")) is not int:
            raise HTTPException(422, "请提交行程版本和完成状态")
        with db() as c:
            row = c.execute("SELECT * FROM emoi_workspace WHERE id=? AND kind='trip' AND scope='shared' AND deleted=0",
                            (trip_id,)).fetchone()
        if not row:
            raise HTTPException(404, "这份行程已移除")
        item = view(row)
        if body["version"] != item["version"]:
            raise HTTPException(409, "行程已更新，请刷新后再修改")
        stops = item["data"]["stops"]
        if not 0 <= index < len(stops):
            raise HTTPException(404, "找不到这个行程项目")
        if stops[index].get("done", False) == body["done"]:
            return {"item": item}
        stops[index]["done"] = body["done"]
        result = save(item, mid=trip_id, version=body["version"])
        await broadcast_change(relay, "trip")
        return {"item": result}

    @app.post("/emoi/workspace/kitchen/proposals")
    async def kitchen_proposals(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "请选择餐次和联系人")
        day, slot = home_kitchen.meal_slot(body.get("day"), body.get("slot"))
        ids, notes = body.get("contact_ids"), body.get("prompt", "")
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 2 or not all(isinstance(ident, str) for ident in ids)
                or len(set(ids)) != len(ids) or not isinstance(notes, str) or len(notes) > 1200):
            raise HTTPException(422, "请选择一至两位不同联系人，偏好最多 1200 字")
        with db() as c:
            people = [active_contact(c, ident) for ident in ids]
            stock = [item for item in workspace_kind(c, "ingredient", 80) if item["data"]["amount"] != "0"]
            saved_notes = home_kitchen.preferences(c)["notes"]
        if not stock:
            raise HTTPException(422, "请先在厨房添加食材")
        tastes = "\n".join(part for part in (
            f"平时的用餐偏好：{saved_notes}" if saved_notes else "",
            f"这餐的要求（优先）：{notes.strip()}" if notes.strip() else "",
        ) if part)

        async def propose(person):
            try:
                with db() as c:
                    can_read = emoi_capabilities.permission(c, person["id"], "kitchen", "read", source="meal_proposal")
                if not can_read:
                    raise HTTPException(403, "该联系人没有厨房读取权限")
                answer = await ask(person, home_scenarios.meal_messages(person, tastes, stock, slot), purpose="meal")
                title = answer.strip().splitlines()[0].strip(" #*")
                if not 1 <= len(title) <= 100:
                    title = f"{person['name']}的{home_kitchen.MEALS[slot]}提案"
                item = save({"kind": "meal_plan", "title": title,
                             "content": answer[:6000], "data": {"contact_id": person["id"], "day": day, "slot": slot}})
                return {"item": item}
            except HTTPException as error:
                return {"error": error.detail, "contact_id": person["id"], "contact": person["name"]}

        results = await asyncio.gather(*(propose(person) for person in people))
        if any("item" in result for result in results):
            await publish("meal_plan")
        return {"results": results}

    @app.post("/emoi/workspace/ingredients/import")
    async def import_ingredients(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        raw = body.get("text") if isinstance(body, dict) else None
        if not isinstance(raw, str) or len(raw) > 6000:
            raise HTTPException(422, "请填写不超过 6000 字的食材清单")
        try:
            entries = [validate({"kind": "ingredient", "title": item["name"], "content": "", "data": item})
                       for item in home_scenarios.models.parse_bulk_items(raw)]
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        stamp = now()
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = workspace_kind(c, "ingredient", 2000)
            keys = {(item["title"].casefold(), item["data"]["unit"], item["data"]["storage"]): item["id"]
                    for item in reversed(rows)}
            for entry in entries:
                options = entry["data"]
                key = (entry["title"].casefold(), options["unit"], options["storage"])
                packed = json.dumps(options, ensure_ascii=False)
                if key in keys:
                    c.execute("UPDATE emoi_workspace SET data=?,updated_at=?,version=version+1 WHERE id=? AND data<>?",
                              (packed, stamp, keys[key], packed))
                else:
                    keys[key] = uuid.uuid4().hex
                    c.execute("INSERT INTO emoi_workspace VALUES(?,?,?,?,?,?,?,?,?,?,0)",
                              (keys[key], "ingredient", "shared", entry["title"], "", packed, "user", stamp, stamp, 1))
        await broadcast_change(relay, "ingredient")
        return {"count": len(entries)}

    @app.get("/emoi/workspace/music/sources")
    async def music_sources(request: Request):
        relay["check_auth"](request)
        try:
            return {"providers": home_catalog.Catalog().sources()}
        except ValueError:
            return {"providers": ["commons"]}

    @app.get("/emoi/workspace/music/search")
    async def music_search(request: Request, q: str, provider: str = "commons"):
        relay["check_auth"](request)
        if not q.strip() or len(q) > 120:
            raise HTTPException(422, "请输入 120 字以内的歌名或关键词")
        try:
            return {"tracks": await home_catalog.Catalog().search(provider, q.strip())}
        except ValueError:
            raise HTTPException(422, "该曲库尚未连接或暂未返回可用结果") from None
        except (httpx.HTTPError, AttributeError, TypeError):
            raise HTTPException(502, "曲库暂不可用，请稍后重试") from None

    async def catalog_track(provider, item_id):
        try:
            result = await home_catalog.Catalog().resolve(provider, item_id)
        except ValueError:
            raise HTTPException(422, "曲库未连接或曲目编号无效") from None
        except (httpx.HTTPError, AttributeError, TypeError):
            raise HTTPException(502, "曲目资料暂不可用") from None
        if not result:
            raise HTTPException(404, "曲目已经下架或不可用")
        return result

    @app.get("/emoi/workspace/music/{provider}/{item_id}")
    async def music_resolve(request: Request, provider: str, item_id: str):
        relay["check_auth"](request)
        return {"track": await catalog_track(provider, item_id)}

    @app.post("/emoi/workspace/music/{provider}/{item_id}/save")
    async def music_save(request: Request, provider: str, item_id: str):
        relay["check_auth"](request)
        body = {}
        if provider == "netease" and (raw := await request.body()):
            try:
                body = json.loads(raw)
            except ValueError:
                raise HTTPException(422, "无效的网易云曲目资料") from None
        label = body.get("title") if isinstance(body, dict) else None
        if isinstance(label, str) and label.strip() and len(label) <= 160:
            try:
                track = home_catalog.validate_track({"provider": provider, "item_id": item_id, "artist": body.get("artist")})
            except ValueError:
                raise HTTPException(422, "网易云歌曲编号无效") from None
            track["title"] = label.strip()
        else:
            track = await catalog_track(provider, item_id)
        ident = "catalog-" + provider + "-" + item_id
        stamp = now()
        data = json.dumps(home_catalog.validate_track(track), ensure_ascii=False)
        with db() as c:
            c.execute("""
                INSERT INTO emoi_workspace VALUES(?, 'track', 'shared', ?, '', ?, 'user', ?, ?, 1, 0)
                ON CONFLICT(id) DO UPDATE SET deleted=0,updated_at=excluded.updated_at,version=version+1
                WHERE emoi_workspace.deleted=1
            """, (ident, track["title"], data, stamp, stamp))
            item = view(c.execute("SELECT * FROM emoi_workspace WHERE id=?", (ident,)).fetchone())
        await broadcast_change(relay, "track")
        return {"item": item}

    @app.post("/emoi/workspace/tracks/upload")
    async def upload_track(request: Request, name: str, title: str):
        relay["check_auth"](request)
        if not title.strip() or len(title) > 160 or len(name) > 255:
            raise HTTPException(422, "请填写 160 字以内的曲目名称")
        models = home_scenarios.models
        mime = request.headers.get("content-type", "application/octet-stream")
        try:
            ext = models.validate_audio_upload(name, mime, 0)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        raw = bytearray()
        size_limit = min(relay.get("MAX_UPLOAD_BYTES", models.MAX_UPLOAD_BYTES), models.MAX_UPLOAD_BYTES)
        async for chunk in request.stream():
            if len(raw) + len(chunk) > size_limit:
                raise HTTPException(413, f"音频超过 {size_limit // (1024 * 1024)} MB 的存储上限")
            raw.extend(chunk)
        if not raw:
            raise HTTPException(422, "请选择要上传的音频")
        types = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav",
                 ".flac": "audio/flac", ".ogg": "audio/ogg"}
        asset = relay["save_upload_bytes"](raw, "track" + ext, types[ext])
        key = asset["url"].rsplit("/", 1)[-1]
        try:
            item = save({"kind": "track", "title": title, "content": "", "data": {"upload": key}})
        except Exception:
            directory = relay.get("UPLOAD_DIR")
            if directory and re.fullmatch(r"att-[A-Za-z0-9_-]{14}\.[a-z0-9]+", key):
                (directory / key).unlink(missing_ok=True)
            raise
        await broadcast_change(relay, "track")
        return {"item": item}

    @app.get("/emoi/workspace/tracks/{track_id}/record")
    def track_record(track_id: str, request: Request):
        relay["check_auth"](request)
        with db() as c:
            return {"item": view(home_media_library.track(c, track_id))}

    @app.post("/emoi/workspace/music/studio/draft")
    async def draft_composition(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        prompt = body.get("prompt") if isinstance(body, dict) else None
        if not isinstance(prompt, str) or not 0 < len(prompt.strip()) <= 500:
            raise HTTPException(422, "请填写 500 字以内的编曲想法")
        with db() as c:
            person = active_contact(c, body.get("contact_id"))
        return home_composition.draft_result(await ask(person, home_composition.draft_messages(person, prompt.strip()), purpose="composition"))

    @app.post("/emoi/workspace/music/studio/preview")
    async def preview_composition(request: Request):
        relay["check_auth"](request)
        score = home_composition.normalize(await request.json())
        audio = await asyncio.to_thread(home_composition.render, score, preview=True)
        return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/emoi/workspace/music/studio/save")
    async def save_composition(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        title = body.get("title") if isinstance(body, dict) else None
        if not isinstance(title, str) or not 0 < len(title.strip()) <= 160:
            raise HTTPException(422, "请为这段器乐填写曲名")
        title = title.strip()
        score = home_composition.normalize(body.get("score"))
        contact_id = body.get("contact_id") or ""
        with db() as c:
            person = active_contact(c, contact_id) if contact_id else None
            if person:
                contact_id = person["id"]
        digest = hashlib.sha256(json.dumps([title, score, contact_id], ensure_ascii=False).encode()).hexdigest()
        ident = "composition-" + digest
        audio = None
        with db() as c:
            exists = c.execute("SELECT 1 FROM emoi_workspace WHERE id=?", (ident,)).fetchone()
        if not exists:
            audio = await asyncio.to_thread(home_composition.render, score)
        key = ""
        stamp = now()
        try:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                row = c.execute("SELECT * FROM emoi_workspace WHERE id=?", (ident,)).fetchone()
                created = row is None
                if created:
                    asset = relay["save_upload_bytes"](audio, "instrumental.wav", "audio/wav")
                    key = asset["url"].rsplit("/", 1)[-1]
                    data = {"upload": key, "artist": person["name"] if person else "",
                            "composition": {"score": score, "contact_id": contact_id}}
                    c.execute("""
                        INSERT INTO emoi_workspace VALUES(?, 'track', 'shared', ?, '', ?, 'user', ?, ?, 1, 0)
                    """, (ident, title, json.dumps(data, ensure_ascii=False), stamp, stamp))
                elif row["deleted"]:
                    c.execute("UPDATE emoi_workspace SET deleted=0,updated_at=?,version=version+1 WHERE id=?", (stamp, ident))
                item = view(home_media_library.track(c, ident))
        except Exception:
            if key and relay.get("UPLOAD_DIR"):
                (relay["UPLOAD_DIR"] / key).unlink(missing_ok=True)
            raise
        await broadcast_change(relay, "track")
        return {"item": item, "created": created}

    @app.post("/emoi/workspace/living/generate")
    async def generate_living(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "无效的生成请求")
        operation = body.get("operation")
        if operation not in ("english", "meal", "outline", "start", "reply", "finish"):
            raise HTTPException(422, "无效的生成操作")
        limit = 600 if operation == "reply" else 1200
        prompt = body.get("prompt", "")
        if not isinstance(prompt, str) or len(prompt) > limit or operation in ("english", "reply") and not prompt.strip():
            raise HTTPException(422, f"请填写 {limit} 字以内的内容")
        prompt = prompt.strip()
        row, theater = None, None
        with db() as c:
            person = active_contact(c, body.get("contact_id"))
            if operation == "outline" and body.get("variant") == "theater":
                card_id = body.get("card_id")
                if not isinstance(card_id, str) or not card_id or not prompt:
                    raise HTTPException(422, "开演前请选择角色卡并填写剧场设定")
                card = c.execute("""
                    SELECT * FROM emoi_workspace WHERE id=? AND kind='theater_card' AND scope='shared' AND deleted=0
                """, (card_id,)).fetchone()
                if not card:
                    raise HTTPException(404, "角色卡不可用")
                theater = {"id": card["id"], "name": card["title"], "persona": card["content"],
                           "player_role": json.loads(card["data"]).get("player_role", "")}
            if operation in ("start", "reply", "finish"):
                ident = body.get("id")
                if not isinstance(ident, str):
                    raise HTTPException(422, "缺少约会记录")
                saved = c.execute("""
                    SELECT * FROM emoi_workspace WHERE id=? AND kind='date_scene' AND scope='shared' AND deleted=0
                """, (ident,)).fetchone()
                if not saved:
                    raise HTTPException(404, "约会记录不存在")
                row = view(saved)
                if row["data"]["contact_id"] != person["id"]:
                    raise HTTPException(422, "约会与联系人不匹配")
                expected = "outline" if operation == "start" else "active"
                if row["version"] != body.get("version") or row["data"]["stage"] != expected:
                    raise HTTPException(409, "约会记录已变化，请重新打开")
                if operation == "reply" and len(json.loads(row["content"])["turns"]) >= home_scenarios.DATE_MESSAGE_LIMIT:
                    raise HTTPException(409, "这场约会已到对话上限，可以生成小结")
            if operation == "english":
                history = ""
                if body.get("use_history") is True:
                    latest = c.execute("""
                        SELECT m.author,substr(m.text,1,400) AS text FROM emoi_v2_messages m
                        JOIN emoi_v2_conversations v ON v.id=m.conversation_id
                        JOIN emoi_v2_members member ON member.conversation_id=v.id
                        WHERE member.contact_id=? AND v.kind='direct' AND v.archived=0
                          AND (m.author='human' OR (m.author='contact' AND m.contact_id=?))
                        ORDER BY m.rowid DESC LIMIT 12
                    """, (person["id"], person["id"])).fetchall()
                    history = json.dumps([dict(entry) for entry in reversed(latest)], ensure_ascii=False)
                messages = home_scenarios.english_messages(person, prompt, history)
            elif operation == "meal":
                stock = [item for item in workspace_kind(c, "ingredient", 80) if item["data"]["amount"] != "0"]
                if not stock:
                    raise HTTPException(422, "请先在厨房添加食材")
                messages = home_scenarios.meal_messages(person, prompt, stock)
            elif operation != "start":
                messages = home_scenarios.date_messages(person, operation, prompt, row, theater)
        answer = "" if operation == "start" else await ask(person, messages, purpose="scene")
        if operation in ("english", "meal"):
            title = prompt[:100] or "根据现有食材生成的菜谱"
            item = {"kind": "english_pack" if operation == "english" else "meal_plan", "title": title,
                    "content": answer if operation == "english" else answer[:6000], "data": {"contact_id": person["id"]}}
        else:
            try:
                item = home_scenarios.date_result(person["id"], operation, prompt, row, answer, theater)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
        saved = save(item, mid=row["id"] if row else None, version=row["version"] if row else None)
        await broadcast_change(relay, saved["kind"])
        return {"item": saved}

    @app.get("/emoi/workspace")
    async def listing(request: Request, kind: str = "", scope: str = ""):
        relay["check_auth"](request)
        if kind and kind not in KINDS or scope and scope not in SCOPES:
            raise HTTPException(422, "筛选范围不正确")
        where, params = ["deleted=0"], []
        if kind:
            where.append("kind=?"); params.append(kind)
        if scope:
            where.append("scope=?"); params.append(scope)
        with db() as c:
            rows = c.execute("SELECT * FROM emoi_workspace WHERE " + " AND ".join(where) + " ORDER BY updated_at DESC LIMIT 2000", params).fetchall()
        return {"items": [view(r) for r in rows]}

    @app.post("/emoi/workspace")
    async def create(request: Request):
        relay["check_auth"](request)
        item = save(await request.json())
        await broadcast_change(relay, item["kind"])
        return {"item": item}

    @app.patch("/emoi/workspace/{mid}")
    async def update(mid: str, request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "内容格式不正确")
        item = save(body, mid=mid, version=body.get("version"))
        await broadcast_change(relay, item["kind"])
        return {"item": item}

    @app.delete("/emoi/workspace/{mid}")
    async def delete(mid: str, request: Request, version: int):
        relay["check_auth"](request)
        with db() as c:
            old = c.execute("SELECT kind,data FROM emoi_workspace WHERE id=? AND deleted=0", (mid,)).fetchone()
            cur = c.execute("UPDATE emoi_workspace SET deleted=1,version=version+1,updated_at=? WHERE id=? AND version=? AND deleted=0", (now(), mid, version))
            if not cur.rowcount:
                raise HTTPException(409, "条目已经变化，请刷新后再删除")
            if old and old["kind"] == "book":
                c.execute("UPDATE emoi_workspace SET deleted=1,version=version+1,updated_at=? WHERE kind='annotation' AND json_extract(data,'$.book_id')=? AND deleted=0", (now(), mid))
            if old and old["kind"] == "journal":
                c.execute("""
                    UPDATE emoi_workspace SET deleted=1,version=version+1,updated_at=?
                    WHERE kind='story_chapter' AND json_extract(data,'$.story_id')=? AND deleted=0
                """, (now(), mid))
            if old and old["kind"] == "routine":
                home_schedule.sync(c, json.loads(old["data"])["rule_id"] or mid)
        await broadcast_change(relay)
        return {"ok": True}

    @app.post("/emoi/assistant/workspace")
    async def assistant(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "内容格式不正确")
        agent, room, rid = body.get("agent_id"), body.get("room"), body.get("run_id")
        if agent not in {"gpt", "claude"} or room not in {"emoi-" + agent, "emoi-group"}:
            raise HTTPException(403, "模型与会话不匹配")
        with db() as c:
            run = c.execute("SELECT room,state FROM emoi_runs WHERE id=?", (rid,)).fetchone()
        if not run or "emoi-" + run["room"] != room or run["state"] not in {"pending", "running"}:
            raise HTTPException(409, "会话任务已经停止")
        allowed = ["shared", "group" if room == "emoi-group" else agent]
        action = body.get("action", "list")
        if action == "list":
            kind = body.get("kind", "todo")
            if kind not in KINDS:
                raise HTTPException(422, "页面类型不正确")
            if kind in {"trip", "story_chapter"} | home_media_library.KINDS:
                raise HTTPException(403, "请在聊天中分享需要参考的内容")
            with db() as c:
                rows = c.execute("SELECT * FROM emoi_workspace WHERE deleted=0 AND kind=? AND scope IN (?,?) ORDER BY updated_at DESC LIMIT 10", (kind, *allowed)).fetchall()
            items = [view(r) for r in rows]
            for item in items:
                item["content_truncated"] = len(item["content"]) > 4000
                item["content"] = item["content"][:4000]
            return {"items": items}
        if action not in {"create", "update"}:
            raise HTTPException(422, "不支持的操作")
        if body.get("kind") not in {"todo", "journal", "event", "whisper", "annotation", "report", "wish", "gift", "track", "scene"}:
            raise HTTPException(403, "这个类型只能由用户上传或记录")
        if action == "update" and not body.get("id"):
            raise HTTPException(422, "修改条目需要编号")
        item = save(body, actor=agent, allowed=allowed, mid=body.get("id") if action == "update" else None, version=body.get("version"))
        await broadcast_change(relay, item["kind"])
        return {"item": item}

    @app.get("/emoi/rooms/{room}/search")
    async def search(room: str, request: Request, q: str = ""):
        relay["check_auth"](request)
        if room not in {"gpt", "claude", "group"} or not q.strip() or len(q) > 200:
            raise HTTPException(422, "请选择会话并输入 200 字以内的关键词")
        with db() as c:
            rows = c.execute("SELECT * FROM messages WHERE json_extract(meta,'$.api_session')=? AND instr(lower(text),lower(?))>0 ORDER BY id DESC LIMIT 50", ("emoi-" + room, q.strip())).fetchall()
        return {"messages": [relay["app_payload"](m) for m in relay["rows_to_messages"](rows)]}

    return {"init": lambda: init(path), "schedule": schedule}
