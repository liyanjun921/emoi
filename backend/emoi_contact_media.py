"""Owner-managed voice and image connections for Émoi contacts."""
import base64
import binascii
import hashlib
import json
import re
from contextlib import ExitStack
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request

try:
    from .emoi_contacts import clean_text, connect
    from . import emoi_gemini_image, emoi_image_studio
    from .speech import elevenlabs_mp3, validate_base
except ImportError:
    from emoi_contacts import clean_text, connect
    import emoi_gemini_image
    import emoi_image_studio
    from speech import elevenlabs_mp3, validate_base


def register(app, relay):
    path = relay["DB_PATH"]

    def init():
        with connect(path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS emoi_contact_media (id TEXT PRIMARY KEY, config TEXT NOT NULL)")
            emoi_image_studio.init(db)

    def get(db, ident):
        row = db.execute("SELECT config FROM emoi_contact_media WHERE id=?", (ident,)).fetchone()
        if not row:
            raise HTTPException(404, "这条媒体连接已不存在")
        return json.loads(row["config"])

    def public(db):
        output = []
        for row in db.execute("SELECT * FROM emoi_contact_media ORDER BY rowid"):
            config = json.loads(row["config"])
            output.append({"id": row["id"], "key_set": bool(config.pop("key")), **config})
        return {"connections": output}

    @app.get("/emoi/v2/media-connections")
    async def list_connections(request: Request):
        relay["check_auth"](request)
        with connect(path) as db:
            return public(db)

    @app.post("/emoi/v2/media-connections")
    async def save_connection(request: Request):
        relay["check_auth"](request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "媒体连接格式无效")
        provider = body.get("provider")
        if provider not in ("images", "minimax", "elevenlabs"):
            raise HTTPException(422, "不支持此媒体接口")
        ident = body.get("id")
        name = clean_text(body.get("name"), 80, True)
        model = clean_text(body.get("model"), 256, True)
        base = validate_base(clean_text(body.get("base_url"), 750, True))
        if any(c.isspace() or c == chr(92) for c in base):
            raise HTTPException(422, "API 地址格式无效")
        key = clean_text(body.get("key", ""), 4096)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            old = get(db, ident) if ident else {}
            protocol = body.get("image_protocol", old.get("image_protocol", "openai")) if provider == "images" else ""
            if provider == "images" and protocol not in ("openai", "gemini"):
                raise HTTPException(422, "请选择有效的生图协议")
            if protocol == "gemini" and base != emoi_gemini_image.BASE:
                raise HTTPException(422, "Gemini 原生线路使用 Google 官方 v1beta 地址")
            if not key and base == old.get("base_url") and provider == old.get("provider") and (
                provider != "images" or protocol == old.get("image_protocol", "openai")
            ):
                key = old["key"]
            if not key or not key.isascii() or any(ord(c) < 33 or ord(c) == 127 for c in key):
                raise HTTPException(422, "请提供有效 API Key")
            config = {"provider": provider, "name": name, "model": model, "base_url": base, "key": key}
            if provider == "images":
                supports_negative = body.get("negative_prompt", old.get("negative_prompt", False))
                if type(supports_negative) is not bool:
                    raise HTTPException(422, "负向提示词设置无效")
                config["negative_prompt"] = supports_negative and protocol == "openai"
                config["image_protocol"] = protocol
            else:
                config["voice_id"] = clean_text(body.get("voice_id"), 256, True)
                if provider == "minimax":
                    config["group_id"] = clean_text(body.get("group_id", ""), 256)
            db.execute("INSERT INTO emoi_contact_media VALUES (?,?) ON CONFLICT(id) DO UPDATE SET config=excluded.config",
                       (ident or uuid4().hex, json.dumps(config, ensure_ascii=False)))
            return public(db)

    @app.delete("/emoi/v2/media-connections/{ident}")
    async def remove_connection(ident: str, request: Request):
        relay["check_auth"](request)
        with connect(path) as db:
            db.execute("DELETE FROM emoi_contact_media WHERE id=?", (ident,))
            return public(db)

    def voice(ident, text):
        with connect(path) as db:
            config = get(db, ident)
        if config["provider"] == "minimax":
            return relay["minimax_tts_mp3"](text, config)
        if config["provider"] == "elevenlabs":
            return elevenlabs_mp3(text, config)
        raise HTTPException(422, "此连接不支持语音合成")

    def voice_version(ident):
        with connect(path) as db:
            config = get(db, ident)
        if config["provider"] not in ("minimax", "elevenlabs"):
            raise HTTPException(422, "此连接不支持语音合成")
        signature = [config.get(key) for key in ("provider", "base_url", "model", "voice_id", "group_id")]
        return hashlib.sha256(json.dumps(signature).encode()).hexdigest()

    def image_reference(stored):
        extension = re.fullmatch(r"att-[A-Za-z0-9_-]{14}\.(png|jpg|jpeg|webp)", stored)
        if extension is None:
            raise HTTPException(422, "参考图须为已上传的 PNG、JPG 或 WebP")
        source = relay["UPLOAD_DIR"] / stored
        if not source.is_file():
            raise HTTPException(404, "参考图文件不存在")
        mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}[extension[1]]
        return {"name": stored, "mime": mime}

    async def image(ident, prompt, reference=None, *, options=None, expected_route=None):
        with connect(path) as db:
            config = get(db, ident)
        if config["provider"] != "images":
            raise HTTPException(422, "此连接不支持生图")
        base = config["base_url"]
        protocol = config.get("image_protocol", "openai")
        if expected_route and expected_route != (config["model"], base, protocol):
            raise HTTPException(409, "这条生图线路的地址或模型已修改，请新建任务")
        headers = {"Authorization": "Bearer " + config["key"]}
        fields = {"model": config["model"], "prompt": prompt, "n": 1, **(options or {})}
        references = reference if isinstance(reference, list) else [reference] if reference else []
        if fields.get("negative_prompt") and config.get("negative_prompt") is not True:
            raise HTTPException(422, "该线路已关闭负向提示词支持")
        def stored_name(item):
            return item["name"] if "name" in item else item["url"].rsplit("/", 1)[-1]

        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
            if protocol == "gemini":
                encoded = await emoi_gemini_image.request(client, config, fields,
                    [image_reference(stored_name(item)) for item in references], relay["UPLOAD_DIR"])
            elif references:
                with ExitStack() as stack:
                    parts = []
                    for item in references:
                        stored = stored_name(item)
                        reference_info = image_reference(stored)
                        file = stack.enter_context((relay["UPLOAD_DIR"] / stored).open("rb"))
                        parts.append(("image[]" if len(references) > 1 else "image",
                                      (stored, file, reference_info["mime"])))
                    response = await client.post(base + "/images/edits", headers=headers, data=fields, files=parts)
            else:
                response = await client.post(base + "/images/generations", headers=headers, json=fields)
            if protocol != "gemini":
                response.raise_for_status()
                body = response.json()
                rows = body.get("data") if isinstance(body, dict) else None
                encoded = rows[0].get("b64_json", "") if isinstance(rows, list) and rows and isinstance(rows[0], dict) else ""
            try:
                if not isinstance(encoded, str) or not 0 < len(encoded) <= 16 * 1024 * 1024:
                    raise ValueError
                data = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                raise HTTPException(502, "生图接口未返回有效的 Base64 图像") from None
            if data.startswith(b"\x89PNG\r\n\x1a\n"):
                mime, name = "image/png", "reply.png"
            elif data.startswith(b"\xff\xd8\xff"):
                mime, name = "image/jpeg", "reply.jpg"
            elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                mime, name = "image/webp", "reply.webp"
            else:
                raise HTTPException(502, "生图接口未返回可用图片")
            return relay["save_upload_bytes"](data, name, mime)

    image_watch = emoi_image_studio.register(app, relay, get, image_reference, image)

    return {"init": init, "watch": image_watch, "voice": voice, "voice_version": voice_version, "image": image}
