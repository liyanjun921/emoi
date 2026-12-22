"""Check v95/v96 or v96/v96.1 rollback on an isolated SQLite copy."""
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


INITIALIZE = """import sys
from backend import emoi_contacts, workspace
emoi_contacts.init(sys.argv[1])
workspace.init(sys.argv[1])
"""
V96_TABLES = {
    "emoi_health_daily", "emoi_fund_positions", "emoi_fund_nav", "emoi_fund_reports",
    "emoi_research_search", "emoi_research_saved",
}


def initialize(repo, database):
    subprocess.run([sys.executable, "-c", INITIALIZE, str(database)], cwd=repo, check=True)


def verify(database, media, checksum, upgraded, from_v96):
    with sqlite3.connect(database) as db:
        assert db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT id,kind,title FROM emoi_workspace").fetchall() == [("r", "routine", "例行")]
        assert db.execute("SELECT id,routine_id,due_at,state FROM emoi_schedule_reminders").fetchall() == [
            ("s", "r", 1796917500, "pending"),
        ]
        expected = [("msg", "conv", "2026-12-08", '{"upload":"sample.txt"}')]
        if upgraded:
            expected += [("new", "conv", "2026-12-09", None)]
        assert db.execute("SELECT id,conversation_id,created_at,attachment FROM emoi_v2_messages ORDER BY rowid").fetchall() == expected
        assert db.execute("SELECT id,model_route,memory_namespace FROM emoi_v2_contacts").fetchall() == [
            ("contact", "gpt", "private-contact"),
        ]
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert V96_TABLES <= tables if (upgraded or from_v96) else V96_TABLES.isdisjoint(tables)
        v961_tables = {"emoi_home_events", "emoi_home_notifications"}
        columns = {row[1] for row in db.execute("PRAGMA table_info(emoi_worldbook_receipts)")}
        if from_v96 and upgraded:
            assert v961_tables <= tables and "decision" in columns
        if not upgraded:
            assert v961_tables.isdisjoint(tables) and "decision" not in columns
    assert hashlib.sha256(media.read_bytes()).digest() == checksum


def main():
    previous, current = Path(sys.argv[1]).resolve(strict=True), Path(__file__).resolve().parents[1]
    from_v96 = "--from-v96" in sys.argv[2:]
    with tempfile.TemporaryDirectory(prefix="emoi-v96-compat-") as directory:
        root = Path(directory)
        original, snapshot = root / "baseline.db", root / "upgrade.db"
        media = root / "sample.txt"
        media.write_bytes(b"original attachment")
        checksum = hashlib.sha256(media.read_bytes()).digest()
        initialize(previous, original)
        with sqlite3.connect(original) as db:
            db.execute("INSERT INTO emoi_workspace VALUES ('r','routine','shared','例行','','{}','user','2026-12-09','2026-12-09',1,0)")
            db.execute("""INSERT INTO emoi_schedule_reminders VALUES
                ('s','r','2026-12-10','contact:test','v',15,1796918400,1796917500,'pending',1,NULL)""")
            db.execute("""INSERT INTO emoi_v2_contacts
                (id,name,model_route,memory_namespace,desire_namespace,created_at,updated_at)
                VALUES('contact','甲','gpt','private-contact','desire-contact','2026-12-08','2026-12-08')""")
            db.execute("""INSERT INTO emoi_v2_conversations(id,kind,title,memory_namespace,created_at,updated_at)
                VALUES('conv','direct','甲','private-conv','2026-12-08','2026-12-08')""")
            db.execute("INSERT INTO emoi_v2_members VALUES ('conv','contact')")
            db.execute("""INSERT INTO emoi_v2_messages
                (id,conversation_id,author,text,nonce,created_at,attachment)
                VALUES('msg','conv','human','原文','nonce','2026-12-08',?)""", ('{"upload":"sample.txt"}',))
        verify(original, media, checksum, False, from_v96)
        with sqlite3.connect(original) as db, sqlite3.connect(snapshot) as copy:
            db.backup(copy)
        initialize(current, snapshot)
        initialize(current, snapshot)
        with sqlite3.connect(snapshot) as db:
            db.execute("""INSERT INTO emoi_v2_messages(id,conversation_id,author,text,nonce,created_at)
                VALUES('new','conv','human','新消息','newnonce','2026-12-09')""")
        verify(snapshot, media, checksum, True, from_v96)
        initialize(previous, snapshot)
        verify(snapshot, media, checksum, True, from_v96)
        verify(original, media, checksum, False, from_v96)
    baseline, candidate = ("v96", "v96.1") if from_v96 else ("v95", "v96")
    print(f"PASS {baseline} snapshot → {candidate} twice → {baseline} reopen, preserving IDs, media and new writes")


if __name__ == "__main__":
    main()
