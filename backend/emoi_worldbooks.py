"""Named worldbooks and their per-contact deployment."""
from hashlib import sha256
import json
import re
from uuid import uuid4

from fastapi import HTTPException, Request

try:
    from .emoi_capabilities import permission
except ImportError:
    from emoi_capabilities import permission

MAX_BOOKS = 100
TRACE_LIMIT = 20
MAX_ENTRIES = 80
CONTEXT_LIMIT = 12000


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_worldbooks (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, enabled INTEGER NOT NULL,
          is_global INTEGER NOT NULL, entries TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS emoi_worldbook_contacts (
          contact_id TEXT NOT NULL REFERENCES emoi_v2_contacts(id) ON DELETE CASCADE,
          book_id TEXT NOT NULL REFERENCES emoi_worldbooks(id) ON DELETE CASCADE,
          PRIMARY KEY(contact_id, book_id)
        );
        CREATE TABLE IF NOT EXISTS emoi_worldbook_state (
          book_id TEXT PRIMARY KEY REFERENCES emoi_worldbooks(id) ON DELETE CASCADE,
          revision INTEGER NOT NULL DEFAULT 0, archived_at TEXT
        );
        CREATE VIEW IF NOT EXISTS emoi_worldbook_current AS
          SELECT w.rowid AS position,w.*,coalesce(s.revision,0) AS revision,s.archived_at
          FROM emoi_worldbooks w LEFT JOIN emoi_worldbook_state s ON w.id=s.book_id;
        CREATE TABLE IF NOT EXISTS emoi_worldbook_versions (
          book_id TEXT NOT NULL REFERENCES emoi_worldbooks(id) ON DELETE CASCADE,
          revision INTEGER NOT NULL, snapshot TEXT NOT NULL, event TEXT NOT NULL,
          saved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY(book_id, revision)
        );
        CREATE TABLE IF NOT EXISTS emoi_worldbook_receipts (
          sequence INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES emoi_v2_conversations(id) ON DELETE CASCADE,
          contact_id TEXT NOT NULL REFERENCES emoi_v2_contacts(id) ON DELETE CASCADE,
          turn_id TEXT NOT NULL, section TEXT NOT NULL,
          received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS emoi_worldbook_receipt_scope
          ON emoi_worldbook_receipts(conversation_id, contact_id, sequence DESC);
    """)
    columns = {row[1] for row in db.execute("PRAGMA table_info(emoi_worldbook_receipts)")}
    if "purpose" not in columns:
        db.execute("ALTER TABLE emoi_worldbook_receipts ADD COLUMN purpose TEXT NOT NULL DEFAULT 'reply'")
    if "decision" not in columns:
        db.execute("ALTER TABLE emoi_worldbook_receipts ADD COLUMN decision TEXT")
    for row in db.execute("""
        SELECT w.*,v.snapshot FROM emoi_worldbook_current w
        LEFT JOIN emoi_worldbook_versions v ON v.book_id=w.id AND v.revision=w.revision
    """).fetchall():
        if not row["snapshot"]:
            snapshot(db, row, "baseline")
        elif json.loads(row["snapshot"]) != book_view(row):
            # A legacy (v93) process may have edited the book during rollback.
            advance(db, row["id"], row["archived_at"], "baseline")


def book_view(row):
    return {"id": row["id"], "name": row["name"], "enabled": bool(row["enabled"]),
            "is_global": bool(row["is_global"]), "entries": json.loads(row["entries"]),
            "revision": row["revision"], "archived": row["archived_at"] is not None}


def snapshot(db, row, event):
    db.execute("INSERT INTO emoi_worldbook_versions(book_id,revision,snapshot,event) VALUES(?,?,?,?)",
               (row["id"], row["revision"], json.dumps(book_view(row), ensure_ascii=False), event))


def advance(db, book_id, archived_at, event):
    db.execute("""
        INSERT INTO emoi_worldbook_state(book_id,revision,archived_at) VALUES(?,1,?)
        ON CONFLICT(book_id) DO UPDATE SET revision=revision+1,archived_at=excluded.archived_at
    """, (book_id, archived_at))
    row = db.execute("SELECT * FROM emoi_worldbook_current WHERE id=?", (book_id,)).fetchone()
    snapshot(db, row, event)
    return row


def record_receipt(db, conversation_id, contact_id, turn_id, section, *, purpose="reply", decision=None):
    if not isinstance(section, str) or len(section) > CONTEXT_LIMIT * 2 + 100:
        return
    db.execute("""
        INSERT INTO emoi_worldbook_receipts(conversation_id,contact_id,turn_id,section,purpose,decision)
        VALUES(?,?,?,?,?,?)
    """, (conversation_id, contact_id, turn_id, section, purpose,
          json.dumps(decision, ensure_ascii=False) if decision is not None else None))
    db.execute("""
        DELETE FROM emoi_worldbook_receipts WHERE conversation_id=? AND contact_id=? AND sequence NOT IN (
            SELECT sequence FROM emoi_worldbook_receipts WHERE conversation_id=? AND contact_id=?
            ORDER BY sequence DESC LIMIT ?
        )
    """, (conversation_id, contact_id, conversation_id, contact_id, TRACE_LIMIT))


def record_direct_receipt(db, contact_id, turn_id, section, *, purpose, decision):
    room = db.execute("""
        SELECT v.id FROM emoi_v2_conversations v JOIN emoi_v2_members m ON m.conversation_id=v.id
        WHERE m.contact_id=? AND v.kind='direct' AND v.archived=0 LIMIT 1
    """, (contact_id,)).fetchone()
    if room:
        record_receipt(db, room["id"], contact_id, turn_id, section, purpose=purpose, decision=decision)


def bindings(db, contact_id):
    return [row[0] for row in db.execute("""
        SELECT b.book_id FROM emoi_worldbook_contacts b JOIN emoi_worldbook_current w ON w.id=b.book_id
        WHERE b.contact_id=? AND w.archived_at IS NULL ORDER BY b.rowid
    """, (contact_id,))]


def bind(db, contact_id, ids, valid_id):
    if not isinstance(ids, list) or len(ids) > MAX_BOOKS:
        raise HTTPException(422, "世界书绑定格式无效")
    updated = list(dict.fromkeys(valid_id(ident) for ident in ids))
    for ident in updated:
        if not db.execute("SELECT 1 FROM emoi_worldbook_current WHERE id=? AND archived_at IS NULL", (ident,)).fetchone():
            raise HTTPException(422, "所选世界书已删除，请重新选择")
    db.execute("DELETE FROM emoi_worldbook_contacts WHERE contact_id=?", (contact_id,))
    db.executemany("INSERT INTO emoi_worldbook_contacts VALUES(?,?)", [(contact_id, ident) for ident in updated])


def candidates(db, contact_id):
    return db.execute("""
        SELECT w.id,w.name,w.entries,w.revision,w.enabled
        FROM emoi_worldbook_current w LEFT JOIN emoi_worldbook_contacts b
          ON b.book_id=w.id AND b.contact_id=?
        WHERE w.archived_at IS NULL AND (w.is_global=1 OR b.book_id IS NOT NULL)
        ORDER BY b.book_id IS NULL, w.position
    """, (contact_id,))


def named_entries(db, recent, contact_id):
    for book_id, name, entries, revision, enabled in candidates(db, contact_id):
        for index, entry in enumerate(json.loads(entries), 1):
            eligible = entry["always"] or any(key.casefold() in recent for key in entry["keys"])
            reason = ("disabled" if not enabled or not entry["enabled"] else
                      "matched" if eligible else "keyword_miss")
            label = name + (" / " + entry["title"] if entry["title"] else "")
            yield entry.get("priority", 0), f"【{label}】\n{entry['text']}", {
                "book_id": book_id, "book": name, "entry": index, "title": entry["title"],
                "revision": revision, "reason": reason,
            }


def select(entries, budget):
    blocks, used = [], 0
    for block, metadata in entries:
        if metadata["reason"] != "matched":
            continue
        cost = len(block) + (2 if blocks else 0)
        if used + cost <= budget:
            blocks.append(block)
            used += cost
            metadata["reason"] = "injected"
        else:
            metadata["reason"] = "budget"
    return "\n\n".join(blocks)


def context(db, recent, contact_id=""):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='emoi_worldbooks'").fetchone():
        return ""
    ordered = sorted(named_entries(db, recent.casefold(), contact_id), key=lambda item: -item[0])
    return select(((block, item) for _, block, item in ordered), CONTEXT_LIMIT - 2)


def inline_entries(inline, recent):
    for index, block in enumerate(re.split(r"\n\s*\n", inline[:24000]), 1):
        keys, separator, content = block.strip().partition("\n")
        if not separator or not content.strip():
            continue
        keys = [key.strip().casefold() for key in re.split("[,，]", keys) if key.strip()]
        yield content.strip(), {
            "book": "联系人内嵌世界书", "entry": index,
            "revision": sha256(block.encode()).hexdigest()[:16],
            "reason": "matched" if "*" in keys or any(key in recent for key in keys) else "keyword_miss",
        }


def resolve(db, person, recent, source, *, max_length=CONTEXT_LIMIT * 2 + 100):
    """Return the exact outbound section and decision metadata without excluded text."""
    if not permission(db, person["id"], "worldbook", "read", source=source):
        return "", {"allowed": False, "entries": []}
    recent = recent.casefold()
    profile = json.loads(person["profile"])
    ordered = sorted(named_entries(db, recent, person["id"]), key=lambda item: -item[0])
    inline = list(inline_entries(profile.get("worldbook") or "", recent))
    name_header, inline_header = "\n\n已启用世界书：\n", "\n\n世界书：\n"
    selected = select(((block, item) for _, block, item in ordered),
                      min(CONTEXT_LIMIT - 2, max_length - len(name_header)))
    section = name_header + selected if selected else ""
    selected = select(inline, min(CONTEXT_LIMIT, max_length - len(section) - len(inline_header)))
    if selected:
        section += inline_header + selected
    entries = [item for _, _, item in ordered] + [item for _, item in inline]
    injected = [item for item in entries if item["reason"] == "injected"]
    excluded = [item for item in entries if item["reason"] != "injected"]
    return section, {"allowed": True, "entries": injected + excluded[:500],
                     "excluded_omitted": max(0, len(excluded) - 500)}


def inject_messages(db, person, messages, source):
    recent = "\n".join(row["content"][:1500] for row in messages[-8:] if row["role"] == "user")
    has_system = bool(messages) and messages[0]["role"] == "system"
    budget = 22000 - len(messages[0]["content"]) if has_system else 22000 if len(messages) < 28 else 0
    section, decision = resolve(db, person, recent, source, max_length=budget)
    if not section:
        return messages, "", decision
    if has_system:
        return [{**messages[0], "content": messages[0]["content"] + section}, *messages[1:]], section, decision
    section = section.lstrip()
    return [{"role": "system", "content": section}, *messages], section, decision


def render_section(named, inline="", recent=""):
    """Render exactly the worldbook text inserted into the model request."""
    blocks = []
    recent = recent.casefold()
    for block in re.split(r"\n\s*\n", inline[:24000]):
        keys, separator, content = block.strip().partition("\n")
        if not separator:
            continue
        keys = [key.strip().casefold() for key in re.split("[,，]", keys) if key.strip()]
        if "*" in keys or any(key in recent for key in keys):
            blocks.append(content.strip())
    section = "\n\n已启用世界书：\n" + named[:CONTEXT_LIMIT].strip() if named.strip() else ""
    if blocks:
        section += "\n\n世界书：\n" + "\n\n".join(blocks)[:CONTEXT_LIMIT]
    return section


def register(app, relay, connect, valid_id, clean_text):
    path = relay["DB_PATH"]
    auth = relay["check_auth"]

    def find(db, book_id):
        row = db.execute("SELECT * FROM emoi_worldbook_current WHERE id=?", (valid_id(book_id),)).fetchone()
        if row is None:
            raise HTTPException(404, "世界书不存在")
        return row

    def check_revision(body, row, *, required=False):
        if "revision" not in body and not required:
            return
        if type(body.get("revision")) is not int:
            raise HTTPException(422, "请选择当前版本")
        if body["revision"] != row["revision"]:
            raise HTTPException(409, "世界书已在另一端修改，请刷新")

    @app.get("/emoi/v2/worldbooks")
    async def list_worldbooks(request: Request, archived: bool = False):
        auth(request)
        with connect(path) as db:
            rows = db.execute("SELECT * FROM emoi_worldbook_current WHERE (archived_at IS NOT NULL)=? ORDER BY position", (archived,))
            return {"books": [book_view(row) for row in rows]}

    @app.get("/emoi/v2/worldbooks/receipts")
    def receipts(request: Request, contact_id: str, conversation_id: str = ""):
        auth(request)
        contact = valid_id(contact_id)
        room = valid_id(conversation_id) if conversation_id else ""
        with connect(path) as db:
            rows = db.execute("""
                SELECT r.sequence, r.conversation_id, c.title, r.turn_id, r.section, r.purpose, r.received_at, r.decision
                FROM emoi_worldbook_receipts r JOIN emoi_v2_conversations c ON c.id=r.conversation_id
                WHERE r.contact_id=? AND (?='' OR r.conversation_id=?)
                ORDER BY r.sequence DESC LIMIT ?
            """, (contact, room, room, TRACE_LIMIT))
            return {"receipts": [{**dict(row), "decision": json.loads(row["decision"]) if row["decision"] else None}
                                 for row in rows]}

    @app.post("/emoi/v2/worldbooks/preview")
    async def preview(request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "预览参数无效")
        ident = valid_id(body.get("contact_id"))
        text = clean_text(body.get("text", ""), 24000)
        with connect(path) as db:
            person = db.execute("SELECT id,profile FROM emoi_v2_contacts WHERE id=? AND archived=0", (ident,)).fetchone()
            if not person:
                raise HTTPException(404, "联系人不存在")
            section, decision = resolve(db, person, text, "worldbook_preview")
        return {"section": section, "decision": decision}

    @app.get("/emoi/v2/worldbooks/{book_id}/versions")
    def versions(book_id: str, request: Request):
        auth(request)
        with connect(path) as db:
            row = find(db, book_id)
            revisions = db.execute("""
                SELECT revision,event,saved_at,snapshot FROM emoi_worldbook_versions
                WHERE book_id=? ORDER BY revision DESC
            """, (row["id"],))
            return {"versions": [{**dict(item), "snapshot": json.loads(item["snapshot"])} for item in revisions]}

    def validated(body):
        if not isinstance(body, dict) or any(type(body.get(field)) is not bool for field in ("enabled", "is_global")):
            raise HTTPException(422, "世界书设置格式无效")
        name = clean_text(body.get("name"), 80, True)
        raw = body.get("entries")
        if not isinstance(raw, list) or len(raw) > MAX_ENTRIES:
            raise HTTPException(422, "每本世界书最多 80 个条目")
        entries = []
        for entry in raw:
            if not isinstance(entry, dict) or any(type(entry.get(field)) is not bool for field in ("always", "enabled")):
                raise HTTPException(422, "世界书条目格式无效")
            raw_keys = entry.get("keys")
            if not isinstance(raw_keys, str) or len(raw_keys) > 2400:
                raise HTTPException(422, "触发词格式无效")
            keys = list(dict.fromkeys(key.strip() for key in re.split(r"[,，\n]+", raw_keys) if key.strip()))
            if any(len(key) > 100 for key in keys) or (entry["enabled"] and not entry["always"] and not keys):
                raise HTTPException(422, "关键词条目需填写触发词，每个词最多 100 字")
            priority = entry.get("priority", 0)
            if type(priority) is not int or not -100 <= priority <= 100:
                raise HTTPException(422, "注入优先级须为 -100 到 100 的整数")
            entries.append({
                "title": clean_text(entry.get("title", ""), 80),
                "text": clean_text(entry.get("text"), 6000, True), "keys": keys,
                "always": entry["always"], "enabled": entry["enabled"], "priority": priority,
            })
        encoded = json.dumps(entries, ensure_ascii=False)
        if len(encoded) > 120000:
            raise HTTPException(422, "这本世界书过长，可拆成多本")
        return name, body["enabled"], body["is_global"], encoded

    @app.post("/emoi/v2/worldbooks")
    async def create_worldbook(request: Request):
        auth(request)
        fields = validated(await request.json())
        ident = str(uuid4())
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM emoi_worldbook_current WHERE archived_at IS NULL").fetchone()[0] >= MAX_BOOKS:
                raise HTTPException(409, "世界书已达 100 本")
            db.execute("INSERT INTO emoi_worldbooks(id,name,enabled,is_global,entries) VALUES(?,?,?,?,?)", (ident, *fields))
            row = find(db, ident)
            snapshot(db, row, "created")
            return {"book": book_view(row)}

    @app.put("/emoi/v2/worldbooks/{book_id}")
    async def update_worldbook(book_id: str, request: Request):
        auth(request)
        body = await request.json()
        fields = validated(body)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = find(db, book_id)
            if row["archived_at"] is not None:
                raise HTTPException(409, "请先恢复已归档的世界书")
            check_revision(body, row)
            if fields != (row["name"], row["enabled"], row["is_global"], row["entries"]):
                db.execute("""
                    UPDATE emoi_worldbooks SET name=?,enabled=?,is_global=?,entries=? WHERE id=?
                """, (*fields, row["id"]))
                row = advance(db, row["id"], None, "edited")
            return {"book": book_view(row)}

    @app.delete("/emoi/v2/worldbooks/{book_id}")
    async def delete_worldbook(book_id: str, request: Request, revision: int | None = None):
        auth(request)
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = find(db, book_id)
            if revision is not None:
                check_revision({"revision": revision}, row)
            if row["archived_at"] is None:
                stamp = db.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0]
                advance(db, row["id"], stamp, "archived")
        return {"ok": True}

    @app.post("/emoi/v2/worldbooks/{book_id}/restore")
    async def restore_worldbook(book_id: str, request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("from_revision")) is not int:
            raise HTTPException(422, "请选择一个历史版本")
        with connect(path) as db:
            db.execute("BEGIN IMMEDIATE")
            row = find(db, book_id)
            check_revision(body, row, required=True)
            previous = db.execute("SELECT snapshot FROM emoi_worldbook_versions WHERE book_id=? AND revision=?",
                                  (row["id"], body["from_revision"])).fetchone()
            if previous is None:
                raise HTTPException(404, "没有这个历史版本")
            if row["archived_at"] is not None and db.execute(
                    "SELECT COUNT(*) FROM emoi_worldbook_current WHERE archived_at IS NULL").fetchone()[0] >= MAX_BOOKS:
                raise HTTPException(409, "世界书已达 100 本")
            saved = json.loads(previous[0])
            db.execute("""
                UPDATE emoi_worldbooks SET name=?,enabled=?,is_global=?,entries=? WHERE id=?
            """, (saved["name"], saved["enabled"], saved["is_global"], json.dumps(saved["entries"], ensure_ascii=False), row["id"]))
            current = advance(db, row["id"], None, "restored")
            return {"book": book_view(current)}
