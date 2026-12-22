"""Export selected AionsHome records as Émoi text snapshots."""

import json
import sqlite3
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from emoi_aionshome import SNAPSHOT_ENTRIES, SNAPSHOT_FORMAT, SNAPSHOT_LIMIT, SNAPSHOT_KINDS


def day(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()


def snapshot(path, kinds):
    rows, skipped = [], 0
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if "book" in kinds:
            for book in db.execute("SELECT book_id,title FROM books ORDER BY import_time DESC LIMIT 301"):
                sections = []
                length = 0
                for chapter in db.execute("""
                    SELECT title, substr(text_content,1,1000001) AS text FROM book_chapters
                    WHERE book_id=? ORDER BY chapter_index LIMIT 501
                """, (book["book_id"],)):
                    text = (chapter["text"] or "").strip()
                    if not text:
                        continue
                    title = " ".join((chapter["title"] or "").split())[:45]
                    part = f"第{len(sections) + 1}章 {title}\n\n{text}"
                    length += len(part) + 2
                    if length > 1_000_000 or len(sections) >= 500:
                        sections = []
                        break
                    sections.append(part)
                if not sections:
                    skipped += 1
                    continue
                rows.append({"kind": "book", "id": book["book_id"], "title": book["title"], "content": "\n\n".join(sections)})
                if sum(len(row["content"]) for row in rows) > SNAPSHOT_LIMIT:
                    skipped += 1
                    rows.pop()
                    break
        if "journal" in kinds:
            for item in db.execute("""
                SELECT id,title,author,substr(content,1,24001) AS content,created_at
                FROM diary_entries ORDER BY created_at DESC LIMIT 301
            """):
                if len(item["content"]) > 24000:
                    skipped += 1
                    continue
                date = day(item["created_at"])
                title = item["title"] or date + " · " + item["author"]
                rows.append({"kind": "journal", "id": item["id"], "title": title,
                             "content": item["content"], "date": date})
        if "memo" in kinds:
            for item in db.execute("""
                SELECT id,substr(content,1,6001) AS content,status FROM private_memos ORDER BY updated_at DESC LIMIT 301
            """):
                if len(item["content"]) > 6000 or not item["content"].strip():
                    skipped += 1
                    continue
                title = item["content"].strip().splitlines()[0][:50]
                rows.append({"kind": "memo", "id": item["id"], "title": title, "content": item["content"],
                             "done": item["status"] in ("done", "completed")})
    # Round-robin the categories so a large shelf doesn't crowd out all journals or memos.
    queues = [[row for row in rows if row["kind"] == kind] for kind in SNAPSHOT_KINDS]
    result = []
    remaining = SNAPSHOT_LIMIT - 4096
    while any(queues):
        for queue in queues:
            if not queue:
                continue
            row = queue.pop(0)
            row["title"] = (row["title"] or SNAPSHOT_KINDS[row["kind"]]).strip()[:160] or SNAPSHOT_KINDS[row["kind"]]
            encoded = json.dumps(row, ensure_ascii=False).encode()
            if len(result) == SNAPSHOT_ENTRIES or len(encoded) + 1 > remaining:
                skipped += 1
                continue
            remaining -= len(encoded) + 1
            result.append(encoded)
    head = json.dumps({"format": SNAPSHOT_FORMAT, "skipped": skipped}, ensure_ascii=False).encode()[:-1]
    return head + b', "records": [' + b','.join(result) + b']}'
