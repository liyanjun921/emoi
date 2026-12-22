"""Reading locations shared by book notes and conversation excerpts."""
import json
import re
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import HTTPException


NOTE_SET_LIMIT = 16
NOTE_SET_SIZE = 8
IDENT = re.compile(r"[A-Za-z0-9_-]{1,96}")
CHAPTER_HEADING = re.compile(r"^(?:第.{1,18}[章节卷篇部]|#{1,6}\s|Chapter\s+\S+)", re.I)


def valid_id(value):
    return isinstance(value, str) and bool(IDENT.fullmatch(value))


def normalize_note_sets(data):
    sets = data.get("note_sets", [])
    if not isinstance(sets, list) or len(sets) > NOTE_SET_LIMIT:
        raise HTTPException(422, "每本书最多保存 16 组摘记")
    output = {}
    for item in sets:
        if not isinstance(item, dict):
            raise HTTPException(422, "摘记格式不正确")
        ident, title, ids = (item.get(field) for field in ("id", "title", "note_ids"))
        if (not valid_id(ident) or ident in output or not isinstance(title, str)
                or not 0 < len(title.strip()) <= 80 or not isinstance(ids, list)
                or not 1 <= len(ids) <= NOTE_SET_SIZE or not all(valid_id(note) for note in ids)
                or len(set(ids)) != len(ids)):
            raise HTTPException(422, "请填写摘记标题，并选择 1 至 8 条不同批注")
        output[ident] = {"id": ident, "title": title.strip(), "note_ids": ids}
    if output:
        data["note_sets"] = list(output.values())
    else:
        data.pop("note_sets", None)


def _notes(db, book_id, scope, ids):
    if not ids:
        return []
    slots = ",".join("?" for _ in ids)
    return db.execute(f"""
        SELECT id,author,content,data FROM emoi_workspace
        WHERE kind='annotation' AND scope=? AND deleted=0 AND json_extract(data,'$.book_id')=?
          AND id IN ({slots})
    """, (scope, book_id, *ids)).fetchall()


def check_note_sets(db, book, old):
    prior = {item["id"]: set(item["note_ids"]) for item in json.loads(old["data"]).get("note_sets", [])} if old else {}
    added = {note for item in book["data"].get("note_sets", [])
             for note in set(item["note_ids"]) - prior.get(item["id"], set())}
    if added and (not old or len(_notes(db, old["id"], old["scope"], added)) != len(added)):
        raise HTTPException(422, "只能选入这本书现有的批注")


def shared_note_set(db, book_id, set_id):
    if not valid_id(book_id) or not valid_id(set_id):
        raise HTTPException(422, "请选择已保存的摘记合集")
    book = db.execute("""
        SELECT title,data FROM emoi_workspace WHERE id=? AND kind='book' AND scope='shared' AND deleted=0
    """, (book_id,)).fetchone()
    if not book:
        raise HTTPException(404, "原书已移出共享书架")
    selected = next((item for item in json.loads(book["data"]).get("note_sets", []) if item["id"] == set_id), None)
    if not selected:
        raise HTTPException(404, "找不到这组摘记")
    rows = _notes(db, book_id, "shared", selected["note_ids"])
    if len(rows) != len(selected["note_ids"]):
        raise HTTPException(409, "有批注已移除，请更新摘记合集后再试")
    excerpts = []
    for row in rows:
        data = json.loads(row["data"])
        author = {"user": "我", "gpt": "GPT", "claude": "Claude"}.get(row["author"])
        if author is None:
            author = data.get("author_name")
            author = author[:60] if isinstance(author, str) and author.strip() else "共读者"
        para = data.get("para")
        location = {"para": para if type(para) is int and para >= 0 else 0}
        if type(data.get("start")) is int and data["start"] >= 0:
            location["start"] = data["start"]
        excerpts.append({"id": row["id"], "author": author, **location,
                         "quote": data["quote"][:300], "comment": row["content"][:500]})
    order = {ident: index for index, ident in enumerate(selected["note_ids"])}
    excerpts.sort(key=lambda item: (item["para"], order[item["id"]]))
    return {"kind": "reading_notes", "book_id": book_id, "set_id": set_id,
            "book": book["title"], "title": selected["title"], "notes": excerpts}


def note_set_paragraphs(attachment):
    texts = []
    for note in attachment["notes"]:
        parts = [f'{note["author"]} · 第 {note["para"] + 1} 段', f'“{note["quote"]}”']
        if note["comment"]:
            parts.append(note["comment"])
        texts.append("\n".join(parts))
    return texts


def validate_book_marks(data):
    collection = data.get("collection", "")
    if not isinstance(collection, str) or len(collection) > 40 or any(ord(char) < 32 for char in collection):
        raise HTTPException(422, "分书架名称最多 40 字，不能换行")
    if "collection" in data:
        data["collection"] = collection.strip()
    marks = data.get("bookmarks", [])
    if (not isinstance(marks, list) or len(marks) > 100
            or any(type(index) is not int or not 0 <= index <= 500_000 for index in marks)
            or len(set(marks)) != len(marks)):
        raise HTTPException(422, "书签位置无效，或已超过 100 枚")


def validate_reading_options(scope, data):
    playlist = data.get("reading_playlist", "")
    if not isinstance(playlist, str) or (playlist and not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", playlist)):
        raise HTTPException(422, "请选择有效的伴读歌单")
    if playlist and data.get("reading_track"):
        raise HTTPException(422, "请选择一首伴读曲目或一个歌单")
    finished = data.get("reading_finished_on", "")
    if finished == "":
        data.pop("reading_finished_on", None)
        return
    try:
        finished_day = date.fromisoformat(finished)
    except (ValueError, TypeError):
        raise HTTPException(422, "读完日期格式应为 YYYY-MM-DD") from None
    if scope != "shared" or data.get("status") != "finished":
        data.pop("reading_finished_on", None)
    else:
        data["reading_finished_on"] = finished_day.isoformat()


def finished_events(db, since, zone):
    local = ZoneInfo(zone)
    start = datetime.fromisoformat(since).astimezone(local).date()
    end = datetime.now(local).date()
    rows = db.execute("""
        SELECT id,title,json_extract(data,'$.reading_finished_on') AS day
        FROM emoi_workspace WHERE kind='book' AND scope='shared' AND deleted=0
          AND json_extract(data,'$.status')='finished'
          AND json_extract(data,'$.reading_finished_on') BETWEEN ? AND ?
    """, (start.isoformat(), end.isoformat()))
    return [{"kind": "book_finished", "source_id": row["id"], "title": "读完书 · " + row["title"],
             "timestamp": datetime.combine(date.fromisoformat(row["day"]), time(12), tzinfo=local).timestamp(),
             "detail": "", "attachments": []} for row in rows]


def span(data):
    """Return an optional anchor using Unicode code point offsets."""
    if not any(key in data for key in ("start", "end", "end_para")):
        return {}
    first, start, end = (data.get(key) for key in ("para", "start", "end"))
    last = data.get("end_para", first)
    if (any(type(value) is not int for value in (first, last, start, end))
            or first < 0 or not first <= last < first + 24 or start < 0 or end <= 0
            or (first == last and end <= start)):
        raise HTTPException(422, "引文位置不正确")
    anchor = {"start": start, "end": end}
    if last != first:
        anchor["end_para"] = last
    return anchor


def excerpt_at(paragraphs, first, anchor):
    last = anchor.get("end_para", first)
    start, end = anchor["start"], anchor["end"]
    if not (0 <= first <= last < len(paragraphs)) or start >= len(paragraphs[first]) or end > len(paragraphs[last]):
        return None
    if first == last:
        return paragraphs[first][start:end]
    pieces = [paragraphs[first][start:], *paragraphs[first + 1:last], paragraphs[last][:end]]
    return "\n\n".join(pieces)


def paragraphs(content):
    return re.split(r"\n\s*\n", content)


def init_reviews(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS emoi_reading_reviews(
            id TEXT PRIMARY KEY, book_id TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            content TEXT NOT NULL, author TEXT NOT NULL, author_name TEXT NOT NULL,
            source_message TEXT UNIQUE, family_at TEXT, journal_id TEXT, version INTEGER NOT NULL DEFAULT 1
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS idx_emoi_reading_reviews_book ON emoi_reading_reviews(book_id,updated_at)")


def chapter_opening(book, start):
    parts = paragraphs(book["content"])
    data = json.loads(book["data"])
    if data.get("epub"):
        titles = {row["index"]: row["title"] for row in data["epub"]["chapters"]}
    else:
        titles = {
            index: re.sub(r"^#{1,6}\s+", "", part.strip())
            for index, part in enumerate(parts)
            if len(part.encode("utf-16-le")) < 140 and CHAPTER_HEADING.match(part.strip())
        }
    titles.setdefault(0, "正文")
    if start not in titles or not 0 <= start < len(parts):
        raise HTTPException(409, "章节已更新，请重新从目录选择")
    end = min((index for index in titles if index > start), default=len(parts))
    candidates = range(start + 1, end) if start + 1 < end else range(start, end)
    para = next((index for index in candidates if parts[index].strip()), start)
    excerpt = parts[para][:1200]
    if not excerpt.strip():
        raise HTTPException(422, "这一章没有可分享的正文")
    passage = "\n\n".join(parts[para:end])
    return {"chapter": titles[start], "chapter_start": start, "para": para,
            "excerpt": excerpt, "start": 0, "end": len(excerpt)}, passage[:3600], len(passage) > 3600


def review_book(db, book_id):
    if not valid_id(book_id):
        raise HTTPException(422, "请选择有效书籍")
    book = db.execute("""
        SELECT id,scope,title FROM emoi_workspace WHERE id=? AND kind='book' AND deleted=0
    """, (book_id,)).fetchone()
    if not book:
        raise HTTPException(404, "这本书已移出书架")
    return book


def validated_review(content):
    if not isinstance(content, str) or not 0 < len(content.strip()) <= 6000:
        raise HTTPException(422, "请填写 1 至 6000 字的读后感")
    return content.strip()


def insert_review(db, ident, book_id, stamp, text, author="user", name="我", source=None):
    text = validated_review(text)
    changed = db.execute("""
        INSERT OR IGNORE INTO emoi_reading_reviews
          (id,book_id,created_at,updated_at,content,author,author_name,source_message)
        VALUES(?,?,?,?,?,?,?,?)
    """, (ident, book_id, stamp, stamp, text, author, name, source)).rowcount
    row = db.execute("SELECT * FROM emoi_reading_reviews WHERE id=? AND book_id=?", (ident, book_id)).fetchone()
    if not row:
        raise HTTPException(409, "读后感编号已被使用")
    if not changed and author == "user" and (row["author"] != author or row["content"] != text):
        raise HTTPException(409, "读后感编号已被使用")
    return dict(row)


def review_events(db, floor, ceiling):
    rows = db.execute("""
        SELECT r.id,r.book_id,r.family_at,b.title FROM emoi_reading_reviews r
        JOIN emoi_workspace b ON b.id=r.book_id AND b.kind='book' AND b.scope='shared' AND b.deleted=0
        WHERE r.family_at>=? AND r.family_at<?
    """, (floor, ceiling))
    return [{"kind": "reading_review", "source_id": row["book_id"] + ":" + row["id"],
             "timestamp": datetime.fromisoformat(row["family_at"]).timestamp(),
             "title": "留下读后感 · 《" + row["title"] + "》", "detail": "", "attachments": []} for row in rows]


def review_card(db, book_id, review_id):
    book = review_book(db, book_id)
    if book["scope"] != "shared":
        raise HTTPException(403, "聊天分享仅支持共享书籍的读后感")
    if not valid_id(review_id):
        raise HTTPException(422, "读后感编号无效")
    row = db.execute("""
        SELECT content,author_name FROM emoi_reading_reviews WHERE id=? AND book_id=?
    """, (review_id, book_id)).fetchone()
    if not row:
        raise HTTPException(404, "读后感已不可用")
    return {"kind": "reading_review", "book_id": book_id, "review_id": review_id,
            "title": book["title"], "author_name": row["author_name"], "content": row["content"]}
