"""Managed photo library and family-album entries for Émoi."""
import json
from datetime import datetime

from fastapi import HTTPException


def init(db):
    db.execute("CREATE TABLE IF NOT EXISTS emoi_photo_albums(id TEXT PRIMARY KEY, name TEXT NOT NULL)")
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_album_photos(
          id TEXT PRIMARY KEY, album_id TEXT NOT NULL REFERENCES emoi_photo_albums(id),
          attachment TEXT NOT NULL, contact_id TEXT, created_at TEXT NOT NULL,
          favorite INTEGER NOT NULL DEFAULT 0, family_added_at TEXT
        )
    """)
    columns = {column[1] for column in db.execute("PRAGMA table_info(emoi_album_photos)")}
    if "favorite" not in columns:
        db.execute("ALTER TABLE emoi_album_photos ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0")
    if "family_added_at" not in columns:
        db.execute("ALTER TABLE emoi_album_photos ADD COLUMN family_added_at TEXT")
    db.execute("""
        CREATE INDEX IF NOT EXISTS idx_emoi_album_family_date
        ON emoi_album_photos(family_added_at) WHERE family_added_at IS NOT NULL
    """)


def selected_photos(db, ids, valid_id, limit):
    if not isinstance(ids, list) or not 1 <= len(ids) <= limit:
        raise HTTPException(422, f"每次请选择 1–{limit} 张照片")
    ids = [valid_id(ident) for ident in ids]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "请勿重复选择同一张照片")
    slots = ",".join("?" for _ in ids)
    rows = {row["id"]: row for row in db.execute(f"SELECT * FROM emoi_album_photos WHERE id IN ({slots})", ids)}
    if len(rows) != len(ids):
        raise HTTPException(404, "部分照片已不存在，请刷新相册")
    return [rows[ident] for ident in ids]


def media_input(rows):
    images = [{"kind": "image", "id": json.loads(row["attachment"])["url"].rsplit("/", 1)[-1]} for row in rows]
    return images[0] if len(images) == 1 else {"kind": "collection", "items": images}


def organize(db, rows, changes, stamp):
    album = changes.get("album_id")
    if album:
        if not db.execute("SELECT 1 FROM emoi_photo_albums WHERE id=?", (album,)).fetchone():
            raise HTTPException(404, "目标相簿不存在")
        for row in rows:
            if row["album_id"] == album:
                continue
            url = json.loads(row["attachment"])["url"]
            if db.execute("""
                SELECT 1 FROM emoi_album_photos WHERE album_id=? AND json_extract(attachment,'$.url')=?
            """, (album, url)).fetchone():
                raise HTTPException(409, "目标相簿已有相同照片，本次没有移动任何照片")
            db.execute("UPDATE emoi_album_photos SET album_id=? WHERE id=?", (album, row["id"]))
    for row in rows:
        family_date = row["family_added_at"]
        if "family" in changes:
            family_date = (family_date or stamp) if changes["family"] else None
        db.execute("""
            UPDATE emoi_album_photos SET favorite=?,contact_id=?,family_added_at=? WHERE id=?
        """, (changes.get("favorite", row["favorite"]), changes.get("contact_id", row["contact_id"]),
              family_date, row["id"]))


def family_events(db, floor, ceiling):
    rows = db.execute("""
        SELECT family_added_at, count(*) FROM emoi_album_photos
        WHERE family_added_at>=? AND family_added_at<?
        GROUP BY family_added_at
    """, (floor, ceiling))
    return [{"kind": "family_album", "timestamp": datetime.fromisoformat(stamp).timestamp(),
             "source_id": stamp, "title": f"收进家庭相册 · {count} 张照片",
             "detail": "", "attachments": []} for stamp, count in rows]
