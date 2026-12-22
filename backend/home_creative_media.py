"""Persistent reading narration and theater illustrations."""
import asyncio
import hashlib
import json
import logging
import re

import httpx
from fastapi import HTTPException, Request


AUDIO_SIZE = 800
PICTURE = re.compile(r"att-[A-Za-z0-9_-]{14}\.(?:png|jpg|jpeg|webp)")
VOICE = re.compile(r"att-[A-Za-z0-9_-]{14}\.mp3")
HEADING = re.compile(r"^(?:第.{1,18}[章节卷篇部]|#{1,6}\s|Chapter\s+\S+)", re.I)
logger = logging.getLogger(__name__)


def init(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_reading_audio (
            series TEXT NOT NULL, segment INTEGER NOT NULL, file TEXT NOT NULL, PRIMARY KEY(series,segment)
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_theater_art (
            scene_id TEXT NOT NULL, frame INTEGER NOT NULL, file TEXT NOT NULL, caption TEXT NOT NULL,
            PRIMARY KEY(scene_id,frame)
        )
    """)


def split_audio(text):
    parts = []
    while len(text) > AUDIO_SIZE:
        stop = max((text.rfind(char, 400, AUDIO_SIZE) for char in "\n。！？.!?"), default=-1)
        end = stop + 1 if stop >= 400 else AUDIO_SIZE
        parts.append(text[:end].strip())
        text = text[end:].lstrip()
    if text:
        parts.append(text)
    return parts


def read_text(db, book_id, start, annotation_id):
    book = db.execute("SELECT * FROM emoi_workspace WHERE kind='book' AND id=? AND deleted=0", (book_id,)).fetchone()
    if not book:
        raise HTTPException(404, "找不到这本书")
    if annotation_id:
        row = db.execute("""
            SELECT content,data FROM emoi_workspace WHERE id=? AND kind='annotation' AND scope=? AND deleted=0
              AND json_extract(data,'$.book_id')=?
        """, (annotation_id, book["scope"], book_id)).fetchone()
        if not row:
            raise HTTPException(404, "这条批注不在当前书籍中")
        return "\n".join(part for part in (json.loads(row["data"])["quote"], row["content"]) if part).strip()
    if type(start) is not int:
        raise HTTPException(422, "请选择有效章节")
    data = json.loads(book["data"])
    paragraphs = re.split(r"\n\s*\n", book["content"])
    if data.get("epub"):
        heads = [row["index"] for row in data["epub"]["chapters"]]
    else:
        heads = [i for i, text in enumerate(paragraphs)
                 if len(text.encode("utf-16-le")) < 140 and HEADING.match(text.strip())]
    bounds = sorted({0, *heads, len(paragraphs)})
    if start not in bounds[:-1]:
        raise HTTPException(422, "章节已变动，请重新打开书页")
    return "\n\n".join(paragraphs[start:bounds[bounds.index(start) + 1]]).strip()


def theater_art(db, scene_id):
    return [dict(row) for row in db.execute("""
        SELECT frame,file,caption FROM emoi_theater_art WHERE scene_id=? ORDER BY frame
    """, (scene_id,))]


def theater_frame(db, scene_id, frame):
    row = db.execute("""
        SELECT * FROM emoi_workspace WHERE id=? AND kind='date_scene' AND scope='shared' AND deleted=0
          AND json_type(data,'$.theater')='object'
    """, (scene_id,)).fetchone()
    if not row:
        raise HTTPException(404, "找不到这场小剧场")
    story, data = json.loads(row["content"]), json.loads(row["data"])
    if type(frame) is not int or not -1 <= frame < len(story["turns"]):
        raise HTTPException(422, "请选择已保存的场景或对白")
    text = story["outline"] if frame == -1 else story["turns"][frame]["content"]
    return row["title"], data, text


def register(app, relay, connect, active_contact):
    try:
        from . import home_story
    except ImportError:
        import home_story

    auth = relay["check_auth"]
    busy = set()

    def acquire(key):
        if key in busy or len(busy) >= 4:
            raise HTTPException(409, "正在生成媒体，请稍后刷新")
        busy.add(key)

    def asset_url(file):
        return "/uploads/" + file if file else ""

    def existing(file):
        directory = relay.get("UPLOAD_DIR")
        return file and (not directory or (directory / file).is_file())

    def clear_uncommitted(file):
        directory = relay.get("UPLOAD_DIR")
        if file and directory:
            try:
                (directory / file).unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove unsaved creative media", exc_info=True)

    def reading(db, book_id, contact_id, start, annotation_id):
        person = active_contact(db, contact_id)
        profile = json.loads(person["profile"])
        connection = profile.get("voice_connection")
        media = relay.get("contact_media_runtime") or {}
        if not connection or not media.get("voice"):
            raise HTTPException(422, "请先在联系人档案绑定语音连接")
        text = read_text(db, book_id, start, annotation_id)
        if not text:
            raise HTTPException(422, "这里没有可朗读的文字")
        version = media["voice_version"](connection) if "voice_version" in media else connection
        packed = json.dumps([book_id, contact_id, start, annotation_id, version, text], ensure_ascii=False)
        series = hashlib.sha256(packed.encode()).hexdigest()
        return connection, series, split_audio(text)

    def manifest(db, series, parts):
        files = dict(db.execute("SELECT segment,file FROM emoi_reading_audio WHERE series=?", (series,)))
        return {"revision": series, "segments": [{"index": i, "preview": text[:32], "url": asset_url(file) if existing(file) else ""}
                                                 for i, text in enumerate(parts) for file in [files.get(i)]]}

    @app.get("/emoi/workspace/read-aloud/{book_id}")
    def reading_manifest(book_id: str, request: Request, contact_id: str, start: int = 0, annotation_id: str = ""):
        auth(request)
        with connect() as db:
            _, series, parts = reading(db, book_id, contact_id, start, annotation_id)
            return manifest(db, series, parts)

    @app.post("/emoi/workspace/read-aloud/{book_id}")
    async def narrate(book_id: str, request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("segment")) is not int or not isinstance(body.get("annotation_id", ""), str):
            raise HTTPException(422, "请选择朗读片段")
        contact, start, note, index = body.get("contact_id"), body.get("start", 0), body.get("annotation_id", ""), body["segment"]
        with connect() as db:
            connection, series, parts = reading(db, book_id, contact, start, note)
            if series != body.get("revision"):
                raise HTTPException(409, "正文或音色已变动，请重新打开朗读")
            if not 0 <= index < len(parts):
                raise HTTPException(422, "朗读片段不存在")
            current = manifest(db, series, parts)
            if current["segments"][index]["url"]:
                return current
        key = ("audio", series, index)
        acquire(key)
        uploaded = None
        try:
            audio = await asyncio.to_thread(relay["contact_media_runtime"]["voice"], connection, parts[index])
            if not isinstance(audio, bytes) or not audio:
                raise HTTPException(502, "语音连接未返回音频")
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                _, fresh, _ = reading(db, book_id, contact, start, note)
                if fresh != series:
                    raise HTTPException(409, "生成期间正文或音色已变化，请刷新")
                current = manifest(db, series, parts)
                if current["segments"][index]["url"]:
                    return current
                saved = relay["save_upload_bytes"](audio, "reading.mp3", "audio/mpeg")
                file = saved["url"].rsplit("/", 1)[-1]
                if not VOICE.fullmatch(file):
                    raise HTTPException(502, "音频存储失败")
                uploaded = file
                db.execute("""
                    INSERT INTO emoi_reading_audio VALUES(?,?,?)
                    ON CONFLICT(series,segment) DO UPDATE SET file=excluded.file
                """, (series, index, file))
                result = manifest(db, series, parts)
            uploaded = None
            return result
        except (httpx.HTTPError, OSError, ValueError):
            raise HTTPException(502, "朗读生成失败，请检查联系人语音连接") from None
        finally:
            try:
                clear_uncommitted(uploaded)
            finally:
                busy.discard(key)

    @app.get("/emoi/workspace/theater/{scene_id}/art")
    def list_art(scene_id: str, request: Request):
        auth(request)
        with connect() as db:
            theater_frame(db, scene_id, -1)
            return {"items": theater_art(db, scene_id)}

    def art_notes(body):
        if not isinstance(body, dict) or not isinstance(body.get("prompt", ""), str) or len(body.get("prompt", "")) > 600:
            raise HTTPException(422, "插画说明最多 600 字")
        return body.get("prompt", "").strip()

    async def save_art(scene_id, frame, person, prompt, caption, use_reference, still_current):
        profile = json.loads(person["profile"])
        media = relay.get("contact_media_runtime") or {}
        if not profile.get("image_connection") or not media.get("image"):
            raise HTTPException(422, "请先为联系人绑定图片生成连接")
        reference = profile.get("face_reference") if use_reference is True else None
        key = ("art", scene_id, frame)
        acquire(key)
        uploaded = None
        try:
            saved = await media["image"](profile["image_connection"], prompt, reference)
            file = saved.get("url", "").rsplit("/", 1)[-1]
            if not PICTURE.fullmatch(file):
                raise HTTPException(502, "插画存储失败")
            uploaded = file
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if not still_current(db):
                    raise HTTPException(409, "生成期间场景已变化，请刷新")
                items = theater_art(db, scene_id)
                if any(row["frame"] == frame and existing(row["file"]) for row in items):
                    return {"items": items}
                if len(items) >= 12 and all(row["frame"] != frame for row in items):
                    raise HTTPException(409, "这场小剧场已保存 12 张插画，请刷新")
                db.execute("""
                    INSERT INTO emoi_theater_art VALUES(?,?,?,?)
                    ON CONFLICT(scene_id,frame) DO UPDATE SET file=excluded.file,caption=excluded.caption
                """, (scene_id, frame, file, caption))
                result = {"items": theater_art(db, scene_id)}
            uploaded = None
            return result
        except (httpx.HTTPError, OSError, ValueError):
            raise HTTPException(502, "插画生成失败，请检查图片连接") from None
        finally:
            try:
                clear_uncommitted(uploaded)
            finally:
                busy.discard(key)

    @app.post("/emoi/workspace/theater/{scene_id}/art")
    async def create_art(scene_id: str, request: Request):
        auth(request)
        body = await request.json()
        notes = art_notes(body)
        frame = body.get("frame")
        with connect() as db:
            title, data, excerpt = theater_frame(db, scene_id, frame)
            items = theater_art(db, scene_id)
            if any(row["frame"] == frame and existing(row["file"]) for row in items):
                return {"items": items}
            if len(items) >= 12 and all(row["frame"] != frame for row in items):
                raise HTTPException(422, "每场小剧场最多保留 12 张插画")
            person = active_contact(db, data["contact_id"])
        prompt = (f"为原创小剧场《{title}》提供一张场景插画。不要在图中绘制对白或文字。\n"
                  f"角色设定：{data['theater']['persona'][:900]}\n场景片段：{excerpt[:1200]}\n画面要求：{notes}")
        caption = notes[:180] or ("开场插画" if frame == -1 else f"对白 {frame + 1} 插画")
        return await save_art(scene_id, frame, person, prompt, caption, body.get("use_reference"),
                              lambda db: theater_frame(db, scene_id, frame)[2] == excerpt)

    def story_chapter(db, story_id, chapter_id):
        story = home_story.story_row(db, story_id)
        row = db.execute("""
            SELECT * FROM emoi_workspace WHERE id=? AND kind='story_chapter' AND scope=? AND deleted=0
              AND json_extract(data,'$.story_id')=?
        """, (chapter_id, story["scope"], story_id)).fetchone()
        if not row:
            raise HTTPException(404, "章节不属于本作品或已移除")
        return row

    @app.get("/emoi/workspace/stories/{story_id}/chapters/{chapter_id}/art")
    def list_story_art(story_id: str, chapter_id: str, request: Request):
        auth(request)
        with connect() as db:
            key = home_story.illustration_key(story_chapter(db, story_id, chapter_id))
            return {"items": [row for row in theater_art(db, key) if existing(row["file"])]}

    @app.post("/emoi/workspace/stories/{story_id}/chapters/{chapter_id}/art")
    async def create_story_art(story_id: str, chapter_id: str, request: Request):
        auth(request)
        body = await request.json()
        notes = art_notes(body)
        with connect() as db:
            chapter = story_chapter(db, story_id, chapter_id)
            if type(body.get("version")) is not int or chapter["version"] != body["version"]:
                raise HTTPException(409, "章节已更新，请刷新后再生成")
            key = home_story.illustration_key(chapter)
            items = theater_art(db, key)
            if any(existing(row["file"]) for row in items):
                return {"items": items}
            person = active_contact(db, body.get("contact_id"))
        prompt = (f"为原创章节《{chapter['title']}》提供一张场景插画。不要在图中绘制对白或文字。\n"
                  f"章节片段：{chapter['content'][:2200]}\n画面要求：{notes}")
        return await save_art(key, -1, person, prompt, notes[:180] or "章节插画", body.get("use_reference"),
                              lambda db: home_story.illustration_key(story_chapter(db, story_id, chapter_id)) == key)
