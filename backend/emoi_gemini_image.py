"""Gemini Interactions image requests for an explicitly configured official connection."""
import base64
import json

from fastapi import HTTPException

BASE = "https://generativelanguage.googleapis.com/v1beta"
ASPECTS = {"1024x1024":"1:1", "1536x1024":"3:2", "1024x1536":"2:3"}
RESOLUTIONS = {"standard":"1K", "hd":"2K", "4k":"4K"}


def validate_options(options):
    if (options.get("size") and options["size"] not in ASPECTS
            or options.get("quality") and options["quality"] not in RESOLUTIONS):
        raise HTTPException(422, "Gemini 线路请选择兼容的比例和分辨率")
    if options.get("negative_prompt"):
        raise HTTPException(422, "Gemini 线路不支持独立负向提示词")


async def request(client, config, fields, references, directory):
    validate_options(fields)
    response_format = {"type": "image"}
    if fields.get("size"):
        response_format["aspect_ratio"] = ASPECTS[fields["size"]]
    if fields.get("quality"):
        response_format["image_size"] = RESOLUTIONS[fields["quality"]]
    blocks = [{"type":"text", "text":fields["prompt"]}]
    total = 0
    for local in references:
        with (directory / local["name"]).open("rb") as picture:
            data = picture.read(12 * 1024 * 1024 - total + 1)
        total += len(data)
        if not data or total > 12 * 1024 * 1024:
            raise HTTPException(422, "Gemini 参考图合计须在 12 MiB 以内")
        blocks.append({"type":"image", "mime_type":local["mime"], "data":base64.b64encode(data).decode("ascii")})
    payload = {"model":config["model"], "input":blocks, "response_format":response_format, "store":False}
    headers = {"x-goog-api-key":config["key"], "Api-Revision":"2026-05-20"}
    async with client.stream("POST", BASE+"/interactions", headers=headers, json=payload) as response:
        response.raise_for_status()
        raw = bytearray()
        async for chunk in response.aiter_bytes():
            raw.extend(chunk)
            if len(raw) > 22 * 1024 * 1024:
                raise HTTPException(502, "Gemini 返回图像超出读取限制")
    body = json.loads(raw)
    steps = body.get("steps") if isinstance(body, dict) else None
    if not isinstance(steps, list):
        return ""
    for step in reversed(steps):
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        content = step.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("type") == "image" and part.get("data"):
                return part["data"]
    return ""
