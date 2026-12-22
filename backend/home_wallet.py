"""Émoi's private ledger for fictional points."""
from datetime import datetime, timezone

from fastapi import HTTPException, Request

OWNER = "owner"
STARTING_POINTS = 1000
MAX_TRANSFER = 500


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_wallet_accounts (
            id TEXT PRIMARY KEY, balance INTEGER NOT NULL CHECK(balance>=0)
        );
        CREATE TABLE IF NOT EXISTS emoi_wallet_entries (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, reference TEXT NOT NULL,
            account_id TEXT NOT NULL REFERENCES emoi_wallet_accounts(id),
            delta INTEGER NOT NULL CHECK(delta!=0), kind TEXT NOT NULL,
            counterparty_id TEXT, counterparty_name TEXT, note TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(reference,account_id,kind)
        );
        CREATE INDEX IF NOT EXISTS emoi_wallet_history ON emoi_wallet_entries(account_id,seq DESC);
    """)


def _record(db, account, delta, kind, reference, note="", counterparty=(None, None)):
    db.execute("""
        INSERT INTO emoi_wallet_entries
        (reference,account_id,delta,kind,counterparty_id,counterparty_name,note,created_at)
        VALUES(?,?,?,?,?,?,?,?)
    """, (reference, account, delta, kind, *counterparty, note, datetime.now(timezone.utc).isoformat()))


def ensure_account(db, account):
    if db.execute("INSERT OR IGNORE INTO emoi_wallet_accounts VALUES(?,?)",
                  (account, STARTING_POINTS)).rowcount:
        _record(db, account, STARTING_POINTS, "opening", "opening")


def change(db, account, delta, kind, reference, note="", counterparty=(None, None)):
    if not delta:
        return
    ensure_account(db, account)
    if not db.execute("""
        UPDATE emoi_wallet_accounts SET balance=balance+? WHERE id=? AND balance+?>=0
    """, (delta, account, delta)).rowcount:
        raise HTTPException(409, "虚拟点数不足，请调低金额")
    _record(db, account, delta, kind, reference, note, counterparty)


def transfer_fields(value):
    points = value.get("points")
    if type(points) is not int or not 1 <= points <= MAX_TRANSFER:
        raise HTTPException(422, "每笔转账须为 1–500 整数点")
    target = value.get("contact_id")
    if not isinstance(target, str) or not 1 <= len(target) <= 64:
        raise HTTPException(422, "请选择收款联系人")
    return {"kind": "transfer", "points": points, "contact_id": target}


def transfer(db, conversation_id, request, message_id, note):
    person = db.execute("""
        SELECT p.id,p.name FROM emoi_v2_members m JOIN emoi_v2_contacts p ON p.id=m.contact_id
        WHERE m.conversation_id=? AND p.id=? AND p.archived=0
    """, (conversation_id, request["contact_id"])).fetchone()
    if person is None:
        raise HTTPException(422, "只能转给当前会话里的联系人")
    points = request["points"]
    change(db, OWNER, -points, "transfer", message_id, note, (person["id"], person["name"]))
    change(db, person["id"], points, "transfer", message_id, note, (OWNER, "我"))
    return {**request, "contact_name": person["name"]}


def register(app, relay, connect):
    @app.get("/emoi/workspace/wallet")
    def wallet(request: Request, account: str = OWNER, before: int = 0):
        relay["check_auth"](request)
        if before < 0 or before >= 2**63 or len(account) > 64:
            raise HTTPException(422, "账本页码无效")
        with connect() as db:
            db.execute("BEGIN")
            contacts = db.execute("""
                SELECT p.id,p.name,coalesce(a.balance,?) AS balance FROM emoi_v2_contacts p
                LEFT JOIN emoi_wallet_accounts a ON a.id=p.id
                WHERE p.archived=0 OR a.id IS NOT NULL ORDER BY p.archived,p.created_at,p.id
            """, (STARTING_POINTS,)).fetchall()
            accounts = [{"id": OWNER, "name": "我", "balance": STARTING_POINTS}, *map(dict, contacts)]
            selected = next((item for item in accounts if item["id"] == account), None)
            if selected is None:
                raise HTTPException(404, "没有找到这个账本")
            owner = db.execute("SELECT balance FROM emoi_wallet_accounts WHERE id=?", (OWNER,)).fetchone()
            if owner:
                accounts[0]["balance"] = owner["balance"]
            rows = db.execute("""
                SELECT seq,reference,delta,kind,counterparty_name,note,created_at
                FROM emoi_wallet_entries WHERE account_id=? AND seq<?
                ORDER BY seq DESC LIMIT 51
            """, (account, before or 2**63 - 1)).fetchall()
        return {"accounts": accounts, "entries": list(map(dict, rows[:50])),
                "next_before": rows[49]["seq"] if len(rows) > 50 else None}
