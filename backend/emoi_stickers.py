"""Read image entries from an authenticated, owner-supplied sticker ZIP."""
import asyncio
import base64
import io
import json
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException, Request


MAX_ARCHIVE = 16 * 1024 * 1024
MAX_TOTAL = 24 * 1024 * 1024
MAX_IMAGE = 3 * 1024 * 1024
MAX_MANIFEST = 512 * 1024
FORMATS = {
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".gif": ("image/gif", (b"GIF87a", b"GIF89a")),
    ".webp": ("image/webp", (b"RIFF",)),
}


def sticker_manifest(archive):
    manifests = [entry for entry in archive.infolist()
                 if entry.filename == "manifest.json"]
    if not manifests:
        return {}
    if len(manifests) != 1 or manifests[0].file_size > MAX_MANIFEST:
        raise HTTPException(422, "ZIP 中的 manifest.json 无效或过大")
    try:
        data = json.loads(archive.read(manifests[0]).decode("utf-8-sig"))
        rows = data.get("stickers") if isinstance(data, dict) else None
        if not isinstance(rows, list) or len(rows) > 500:
            raise ValueError
        assets = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("file"), str):
                raise ValueError
            path = PurePosixPath(row["file"].replace("\\", "/"))
            title = row.get("title")
            category = row.get("category")
            tags = row.get("tags", [])
            if (path.is_absolute() or ".." in path.parts or path in assets
                    or not isinstance(title, str) or not title.strip()
                    or not isinstance(category, str) or not category.strip()
                    or not isinstance(tags, list)
                    or not all(isinstance(tag, str) for tag in tags)):
                raise ValueError
            cleaned = dict.fromkeys(tag.strip()[:48] for tag in tags if tag.strip())
            assets[path] = {"name": title.strip()[:120], "pack": category.strip()[:80],
                            "tags": list(cleaned)[:20]}
        return assets
    except (UnicodeError, ValueError):
        raise HTTPException(422, "manifest.json 中的文件、标题、分类或标签无效") from None


def read_sticker_archive(data, *, encode=True):
    stickers = []
    total = 0
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            manifest = sticker_manifest(archive)
            matched = set()
            for member in archive.infolist():
                path = PurePosixPath(member.filename.replace("\\", "/"))
                if member.is_dir() or any(part.startswith((".", "__MACOSX")) for part in path.parts):
                    continue
                spec = FORMATS.get(path.suffix.lower())
                if not spec:
                    continue
                if len(stickers) >= 500 or member.file_size > MAX_IMAGE:
                    raise HTTPException(422, "ZIP 最多 500 张图，每张最多 3 MB")
                total += member.file_size
                if total > MAX_TOTAL:
                    raise HTTPException(422, "ZIP 解压后的图片合计不能超过 24 MB")
                mime, signatures = spec
                image = archive.read(member)
                if not image.startswith(signatures) or mime == "image/webp" and image[8:12] != b"WEBP":
                    continue
                metadata = manifest.get(path)
                if metadata is not None:
                    if path in matched:
                        raise HTTPException(422, "ZIP 中有重复的表情包文件路径")
                    matched.add(path)
                else:
                    metadata = {"name": path.name[:120], "pack": path.parent.name[:80] or "贴贴表情包",
                                "tags": []}
                if encode:
                    sticker = {"name": metadata["name"], "pack": metadata["pack"], "mime": mime,
                               "data": base64.b64encode(image).decode("ascii")}
                    if path in matched:
                        sticker["tags"] = metadata["tags"]
                else:
                    sticker = {**metadata, "file": str(path), "mime": mime, "tagged": path in matched, "data": image}
                stickers.append(sticker)
            if manifest.keys() - matched:
                raise HTTPException(422, "manifest.json 里的文件路径未能全部匹配到有效图片")
    except (BadZipFile, RuntimeError, NotImplementedError, OSError, ValueError):
        raise HTTPException(422, "无法读取这个 ZIP 文件") from None
    if not stickers:
        raise HTTPException(422, "ZIP 中没有可导入的 PNG、JPG、GIF 或 WebP")
    return stickers


async def read_zip_request(request):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_ARCHIVE:
            raise HTTPException(413, "表情 ZIP 最大 16 MB")
        data.extend(chunk)
    return data


def register(app, check_auth):
    @app.post("/emoi/v2/stickers/unpack")
    async def unpack_stickers(request: Request):
        check_auth(request)
        data = await read_zip_request(request)
        return {"stickers": await asyncio.to_thread(read_sticker_archive, data)}
