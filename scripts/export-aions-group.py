#!/usr/bin/env python3
"""Read one real group from an AionsHome SQLite database and export Émoi-compatible JSON."""
import argparse
import base64
import json
import mimetypes
import re
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlsplit


MAX_ROWS = 3000
MAX_BYTES = 8 * 1024 * 1024 - 4096
MEDIA_BYTES = 5 * 1024 * 1024
SUPPORTED_MIME = {"image/jpeg", "image/png", "image/gif", "image/webp", "audio/mpeg", "audio/wav",
                  "audio/mp4", "audio/webm", "audio/ogg", "video/mp4", "video/webm"}


def media_root(argument):
    prefix, equal, value = argument.partition("=")
    path = Path(value).expanduser().resolve()
    if not equal or not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)+", prefix) or not path.is_dir():
        raise argparse.ArgumentTypeError("use a URL prefix and an existing directory, such as /uploads/=/path/to/uploads")
    return prefix, path


def local_media(attachment, roots):
    record = attachment if isinstance(attachment, dict) else {"url": attachment}
    source = record.get("url")
    if not isinstance(source, str):
        return None
    parts = urlsplit(source)
    if parts.scheme or parts.netloc:
        return None
    address = unquote(parts.path)
    for prefix, root in roots:
        if not address.startswith(prefix):
            continue
        match = address.removeprefix(prefix)
        if any(piece in ("", ".", "..") for piece in match.split("/")) or chr(92) in match or chr(0) in match:
            return None
        path = (root / match).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return None
        mime = mimetypes.guess_type(path.name)[0] or ""
        declared = record.get("mime_type") or record.get("mime") or ""
        if path.suffix.lower() == ".webm" and (record.get("type") in ("audio", "voice") or declared == "audio/webm"):
            mime = "audio/webm"
        if mime == "audio/x-wav":
            mime = "audio/wav"
        if mime not in SUPPORTED_MIME:
            return None
        with path.open("rb") as stream:
            data = stream.read(MEDIA_BYTES + 1)
        if not 12 <= len(data) <= MEDIA_BYTES:
            return None
        attachment = {"mime": mime, "base64": base64.b64encode(data).decode("ascii")}
        if isinstance(record.get("transcript"), str):
            attachment["transcript"] = record["transcript"][:6000]
        return attachment
    return None


def exported_row(row, roots, budget):
    item = dict(row)
    source = item["attachments"]
    item["attachments"] = [{}] if source not in (None, "", "[]") else []
    if source and roots:
        try:
            attachments = json.loads(source)
        except (ValueError, TypeError, RecursionError):
            attachments = None
        if isinstance(attachments, list):
            files, used = [], 0
            for attachment in attachments:
                try:
                    media = local_media(attachment, roots)
                except (OSError, ValueError):
                    media = None
                cost = len(json.dumps(media, ensure_ascii=False, separators=(",", ":")).encode())
                if media and len(files) < 8 and used + cost + 1 <= budget:
                    files.append(media)
                    used += cost + 1
            if files:
                item["emoi_media"] = files
            if len(files) < len(attachments):
                item["emoi_media_partial"] = True
    return item


def write_batches(rows, room, output, split_dir, roots):
    header = '{"room":' + json.dumps({**dict(room), "type": "group"}, ensure_ascii=False) + ',"messages":['
    overhead = len((header + ']}\n').encode())

    def batches():
        batch, size = [], overhead
        for row in rows:
            content = row["content"] or ""
            if len(content) > 20000:
                raise ValueError("群聊中有单条原话超过 Émoi 导入上限")
            item = exported_row(row, roots, MAX_BYTES - overhead - len(json.dumps({**dict(row), "attachments": []}, ensure_ascii=False).encode()) - 128)
            if not content.strip() and not item.get("emoi_media"):
                continue
            encoded = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
            cost = len(encoded.encode())
            if overhead + cost > MAX_BYTES:
                raise ValueError("群聊中有单条原话超过 Émoi 导入上限")
            if batch and (len(batch) >= MAX_ROWS or size + cost + 1 > MAX_BYTES):
                yield header + ','.join(batch) + ']}\n'
                batch, size = [], overhead
            size += cost + bool(batch)
            batch.append(encoded)
        if batch:
            yield header + ','.join(batch) + ']}\n'

    chunks = batches()
    first = next(chunks, None)
    if first is None:
        raise ValueError("群聊没有可导出的文本记录")
    if output:
        if next(chunks, None) is not None:
            raise ValueError("旧档超过单份导入上限，请用 --split-dir")
        with output.open("x", encoding="utf-8") as file:
            file.write(first)
        return 1
    if split_dir.exists():
        raise FileExistsError(f"目标目录已存在：{split_dir}")
    with tempfile.TemporaryDirectory(dir=split_dir.parent, prefix="emoi-aions-") as tmp:
        stage = Path(tmp) / "batches"
        stage.mkdir()
        count = 1
        (stage / "00001.json").write_text(first, encoding="utf-8")
        for count, data in enumerate(chunks, start=2):
            (stage / f"{count:05d}.json").write_text(data, encoding="utf-8")
        stage.rename(split_dir)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="AionsHome SQLite database")
    parser.add_argument("--room", help="AionsHome group ID. Omit to list group IDs.")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output", type=Path, help="New JSON destination")
    destination.add_argument("--split-dir", type=Path, help="New directory for a large group exported in numbered parts")
    parser.add_argument("--media-root", action="append", type=media_root, default=[],
                        help="Embed files by URL prefix. Repeat as needed for /uploads/ and /cr-uploads/.")
    options = parser.parse_args()
    if bool(options.room) != bool(options.output or options.split_dir):
        parser.error("use --room with --output or --split-dir")
    try:
        with closing(sqlite3.connect(options.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if not options.room:
                for room in db.execute("SELECT id,title FROM chatroom_rooms WHERE type='group' ORDER BY title,id"):
                    print(f"{room['id']}\t{room['title']}")
                return 0
            room = db.execute("SELECT id,title FROM chatroom_rooms WHERE type='group' AND id=?", (options.room,)).fetchone()
            if room is None:
                raise ValueError("只能导出数据库中真实存在的群聊")
            rows = db.execute("""
                SELECT id,room_id,sender,content,attachments,created_at FROM chatroom_messages
                WHERE room_id=? AND sender IN ('user','aion','connor')
                    AND (length(trim(content))>0 OR length(trim(attachments))>2)
                ORDER BY created_at,id
            """, (options.room,))
            count = write_batches(rows, room, options.output, options.split_dir,
                                  sorted(options.media_root, key=lambda item: -len(item[0])))
        print(f"{options.output or options.split_dir} · {count} 份")
    except (sqlite3.Error, ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
