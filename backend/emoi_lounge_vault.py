"""Server-side authenticated encryption and v94 lounge credential migration."""
import base64
import hmac
import json
import os

from cryptography.fernet import Fernet, InvalidToken


def key():
    dedicated = os.environ.get("EMOI_LOUNGE_KEY")
    if dedicated:
        return Fernet(dedicated.encode("ascii"))
    shared = os.environ.get("RELAY_SECRET")
    if not shared:
        raise RuntimeError("RELAY_SECRET or EMOI_LOUNGE_KEY is required for lounge credentials")
    return Fernet(base64.urlsafe_b64encode(hmac.digest(
        shared.encode(), b"emoi/lounge/credential/v1", "sha256")))


def seal(ident, url, token):
    return key().encrypt(json.dumps([ident, url, token]).encode()).decode("ascii")


def credential(friend):
    try:
        ident, url, token = json.loads(key().decrypt(friend["credential_cipher"].encode("ascii")))
        if (ident, url) != (friend["id"], friend["url"]) or not isinstance(token, str):
            raise ValueError
        return token
    except (InvalidToken, ValueError, TypeError, RuntimeError, AttributeError):
        raise ValueError("Lounge credential needs replacement") from None


def encrypt_legacy(db):
    # This also runs against a private copy during deployment backup.
    db.execute("PRAGMA secure_delete=ON")
    db.execute("BEGIN IMMEDIATE")
    columns = {row[1] for row in db.execute("PRAGMA table_info(emoi_lounge_friends)")}
    if "credential_cipher" not in columns:
        db.execute("ALTER TABLE emoi_lounge_friends ADD COLUMN credential_cipher TEXT NOT NULL DEFAULT ''")
    rows = db.execute("""SELECT id,url,authorization,credential_cipher FROM emoi_lounge_friends
                         WHERE authorization<>''""").fetchall()
    for ident, url, token, ciphertext in rows:
        db.execute("""UPDATE emoi_lounge_friends SET authorization='',credential_cipher=? WHERE id=?""",
                   (ciphertext or seal(ident, url, token), ident))
        db.execute("""UPDATE emoi_lounge_posts SET result=NULL WHERE friend_id=? AND
                         (instr(result,?)>0 OR instr(result,?)>0)""",
                   (ident, token, json.dumps(token)[1:-1]))
