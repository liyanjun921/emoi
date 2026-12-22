"""OneBot 11 reverse HTTP and outbound HTTP for an isolated QQ app."""
import asyncio
from contextlib import closing
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import time
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request

try:
    from . import emoi_capabilities as capabilities
    from .emoi_contacts import clean_text, connect, valid_id
    from .emoi_ob_digest import private_space_exclusions
except ImportError:
    import emoi_capabilities as capabilities
    from emoi_contacts import clean_text, connect, valid_id
    from emoi_ob_digest import private_space_exclusions


class DeliveryError(Exception):
    def __init__(self, message, *, safe_retry=False):
        super().__init__(message)
        self.safe_retry = safe_retry


def number(value):
    if type(value) in (int, str) and re.fullmatch(r"[1-9][0-9]{0,19}", str(value)):
        return str(value)
    return None


def message_number(value):
    if type(value) in (int, str) and re.fullmatch(r"-?[1-9][0-9]{0,19}", str(value)):
        return str(value)
    return None


def bridges():
    """Read operator-trusted destinations and credentials. Owner APIs never return them."""
    name = os.environ.get("EMOI_ONEBOT_BRIDGES_FILE")
    if not name:
        return {}
    try:
        with Path(name).open("rb") as file:
            payload = json.loads(file.read(65537))
        if not isinstance(payload, dict) or len(payload) > 20:
            raise ValueError
        result, identities, secrets = {}, set(), set()
        for ident, config in payload.items():
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", ident) or not isinstance(config, dict):
                raise ValueError
            url, token, secret = (config.get(key) for key in ("url", "access_token", "event_secret"))
            if not all(isinstance(item, str) and 0 < len(item) <= 1500 for item in (url, token, secret)):
                raise ValueError
            if not token.isascii() or any(ord(char) <= 32 or ord(char) >= 127 for char in token):
                raise ValueError
            endpoint = httpx.URL(url)
            if endpoint.scheme not in ("http", "https") or not endpoint.host or endpoint.userinfo or endpoint.query or endpoint.fragment:
                raise ValueError
            if endpoint.scheme == "http" and endpoint.host not in ("127.0.0.1", "::1", "localhost"):
                # Operator-specified private container networks can opt in to a trusted cleartext bridge.
                if config.get("trust_private_http") is not True:
                    raise ValueError
            identity = number(config.get("self_id"))
            if not identity or identity in identities or secret in secrets or len(secret) < 16:
                raise ValueError
            identities.add(identity)
            secrets.add(secret)
            result[ident] = {"url": str(endpoint).rstrip("/"), "token": token, "secret": secret, "self_id": identity}
        return result
    except (OSError, ValueError, TypeError, httpx.InvalidURL):
        raise HTTPException(503, "QQ 桥接配置无效，请检查服务器配置文件") from None


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_qq_accounts (
            bridge TEXT PRIMARY KEY, contact_id TEXT NOT NULL UNIQUE REFERENCES emoi_v2_contacts(id),
            self_id TEXT NOT NULL, enabled INTEGER NOT NULL, revision INTEGER NOT NULL,
            last_event REAL, last_seen REAL, status TEXT NOT NULL DEFAULT 'unchecked'
        );
        CREATE TABLE IF NOT EXISTS emoi_qq_groups (
            bridge TEXT NOT NULL REFERENCES emoi_qq_accounts(bridge) ON DELETE CASCADE,
            group_id TEXT NOT NULL, mode TEXT NOT NULL, persona TEXT NOT NULL,
            revision INTEGER NOT NULL, PRIMARY KEY(bridge,group_id)
        );
        CREATE TABLE IF NOT EXISTS emoi_qq_messages (
            sequence INTEGER PRIMARY KEY, bridge TEXT NOT NULL, group_id TEXT NOT NULL,
            remote_id TEXT NOT NULL, direction TEXT NOT NULL, sender TEXT NOT NULL, text TEXT NOT NULL,
            at_me INTEGER NOT NULL DEFAULT 0, stamp REAL NOT NULL,
            UNIQUE(bridge,group_id,direction,remote_id),
            FOREIGN KEY(bridge,group_id) REFERENCES emoi_qq_groups(bridge,group_id)
        );
        CREATE TABLE IF NOT EXISTS emoi_qq_jobs (
            id TEXT PRIMARY KEY, bridge TEXT NOT NULL, group_id TEXT NOT NULL, trigger_sequence INTEGER,
            text TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            manual INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, due REAL NOT NULL,
            error TEXT NOT NULL DEFAULT '', receipt TEXT, lease TEXT,
            FOREIGN KEY(bridge,group_id) REFERENCES emoi_qq_groups(bridge,group_id)
        );
        CREATE TABLE IF NOT EXISTS emoi_qq_memory_receipts (
            id TEXT PRIMARY KEY, bridge TEXT NOT NULL, group_id TEXT NOT NULL,
            sources TEXT NOT NULL, summary TEXT NOT NULL, status TEXT NOT NULL, bucket TEXT,
            stamp REAL NOT NULL, FOREIGN KEY(bridge,group_id) REFERENCES emoi_qq_groups(bridge,group_id)
        );
        CREATE INDEX IF NOT EXISTS emoi_qq_job_due ON emoi_qq_jobs(status,due);
        CREATE INDEX IF NOT EXISTS emoi_qq_message_recent ON emoi_qq_messages(bridge,group_id,sequence DESC);
        CREATE INDEX IF NOT EXISTS emoi_qq_job_scope ON emoi_qq_jobs(bridge,group_id,created_at DESC);
    """)


def plain_segments(message, identity):
    if not isinstance(message, list) or len(message) > 100:
        return "", False
    texts, at_me = [], False
    for segment in message:
        if not isinstance(segment, dict) or not isinstance(segment.get("data"), dict):
            continue
        data = segment["data"]
        if segment.get("type") == "text" and isinstance(data.get("text"), str):
            texts.append(data["text"])
        elif segment.get("type") == "at":
            at_me |= number(data.get("qq")) == identity
    return "".join(texts).strip()[:2000], at_me


async def action(config, name, payload):
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False, trust_env=False) as client:
            async with client.stream("POST", config["url"] + "/" + name,
                                     headers={"Authorization":"Bearer " + config["token"],
                                              "Accept-Encoding":"identity"}, json=payload) as response:
                if response.status_code in (401,403):
                    raise DeliveryError("桥接权限被拒绝")
                if response.status_code != 200:
                    raise DeliveryError("桥接未确认请求")
                raw = bytearray()
                async for chunk in response.aiter_raw():
                    if len(raw) + len(chunk) > 128 * 1024:
                        raise DeliveryError("桥接响应过大")
                    raw.extend(chunk)
                result = json.loads(raw)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        raise DeliveryError("QQ 桥接暂时无法连接", safe_retry=True) from None
    except (httpx.HTTPError, ValueError):
        raise DeliveryError("未能确认 QQ 桥接结果") from None
    if not isinstance(result, dict) or result.get("status") != "ok" or result.get("retcode") != 0:
        raise DeliveryError("OneBot 未确认操作成功")
    return result.get("data")


def register(app, relay):
    path = relay["DB_PATH"]
    auth = relay["check_auth"]
    root = "/emoi/v2/qq"

    def connection():
        return closing(connect(path))

    def account(db, bridge):
        row = db.execute("""SELECT a.*,c.name,c.model_route,c.archived
            FROM emoi_qq_accounts a JOIN emoi_v2_contacts c ON c.id=a.contact_id WHERE a.bridge=?""",
            (bridge,)).fetchone()
        if not row:
            raise HTTPException(404, "QQ 账号尚未绑定")
        return row

    def group(db, bridge, group_id):
        row = db.execute("SELECT * FROM emoi_qq_groups WHERE bridge=? AND group_id=?", (bridge, group_id)).fetchone()
        if not row:
            raise HTTPException(404, "QQ 群聊未获授权")
        return row

    def permitted(db, acct, policy, config, operation, source=None):
        return bool(config and acct["enabled"] and not acct["archived"] and acct["self_id"] == config["self_id"]
                    and policy["mode"] != "off" and capabilities.permission(
                        db, acct["contact_id"], "qq", operation, fallback=False, source=source))

    @app.get(root)
    def list_accounts(request: Request):
        auth(request)
        config = bridges()
        with connection() as db:
            accounts = {r["bridge"]: dict(r) for r in db.execute("""SELECT bridge,contact_id,self_id,enabled,
                revision,last_seen,last_event,status FROM emoi_qq_accounts""")}
            groups = [dict(r) for r in db.execute("SELECT * FROM emoi_qq_groups ORDER BY bridge,group_id")]
        options = [{"bridge": key, "self_id": item["self_id"]} for key, item in config.items()]
        return {"bridges": options, "accounts": list(accounts.values()), "groups": groups}

    @app.put(root + "/accounts/{bridge}")
    async def bind(bridge: str, request: Request):
        auth(request)
        config = bridges().get(bridge)
        if not config:
            raise HTTPException(404, "服务器没有配置此桥接")
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("enabled")) is not bool or type(body.get("revision")) is not int:
            raise HTTPException(422, "账号配置无效")
        ident = valid_id(body.get("contact_id"))
        with connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM emoi_qq_accounts WHERE bridge=?", (bridge,)).fetchone()
            if not db.execute("SELECT 1 FROM emoi_v2_contacts WHERE id=? AND archived=0", (ident,)).fetchone():
                raise HTTPException(404, "联系人不存在")
            if body["revision"] != (existing["revision"] if existing else 0):
                raise HTTPException(409, "账号配置已更新")
            if existing and (existing["contact_id"], existing["self_id"]) != (ident, config["self_id"]):
                raise HTTPException(409, "账号与聊天历史绑定，请添加新的桥接名称")
            other = db.execute("SELECT 1 FROM emoi_qq_accounts WHERE contact_id=? AND bridge<>?", (ident, bridge))
            if other.fetchone():
                raise HTTPException(409, "此联系人已绑定另一 QQ 账号")
            db.execute("""INSERT INTO emoi_qq_accounts(bridge,contact_id,self_id,enabled,revision)
                VALUES(?,?,?,?,?) ON CONFLICT(bridge) DO UPDATE SET enabled=excluded.enabled,revision=excluded.revision""",
                (bridge,ident,config["self_id"],body["enabled"],body["revision"]+1))
        return {"revision": body["revision"]+1}

    @app.put(root + "/accounts/{bridge}/groups/{group_id}")
    async def write_group(bridge: str, group_id: str, request: Request):
        auth(request)
        body = await request.json()
        if (not number(group_id) or not isinstance(body, dict) or body.get("mode") not in ("off","mention","natural")
                or type(body.get("revision")) is not int):
            raise HTTPException(422, "群聊配置无效")
        persona = clean_text(body.get("persona", ""), 1500)
        with connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            account(db, bridge)
            row = db.execute("SELECT revision FROM emoi_qq_groups WHERE bridge=? AND group_id=?",(bridge,group_id)).fetchone()
            if body["revision"] != (row[0] if row else 0):
                raise HTTPException(409, "群聊配置已更新")
            db.execute("""INSERT INTO emoi_qq_groups VALUES(?,?,?,?,?) ON CONFLICT(bridge,group_id)
                DO UPDATE SET mode=excluded.mode,persona=excluded.persona,revision=excluded.revision""",
                (bridge,group_id,body["mode"],persona,body["revision"]+1))
        return {"revision": body["revision"]+1}

    @app.post(root + "/accounts/{bridge}/probe")
    async def probe(bridge: str, request: Request):
        auth(request)
        config = bridges().get(bridge)
        with connection() as db:
            row = account(db, bridge)
        status = "unavailable"
        if config and row["self_id"] == config["self_id"]:
            try:
                me = await action(config, "get_login_info", {})
                connection_status = await action(config, "get_status", {})
                status = "online" if (isinstance(me, dict) and number(me.get("user_id")) == row["self_id"]
                         and isinstance(connection_status, dict) and connection_status.get("online") is True) else "offline"
            except DeliveryError:
                pass
        with connection() as db, db:
            db.execute("UPDATE emoi_qq_accounts SET status=?,last_seen=? WHERE bridge=?", (status,time.time(),bridge))
        return {"status": status}

    @app.post(root + "/events/{bridge}")
    async def receive(bridge: str, request: Request):
        configured = bridges()
        config = configured.get(bridge)
        if not config:
            raise HTTPException(404, "桥接不存在")
        payload = bytearray()
        async for chunk in request.stream():
            if len(payload) + len(chunk) > 65536:
                raise HTTPException(413, "QQ 事件过大")
            payload.extend(chunk)
        expected = "sha1=" + hmac.new(config["secret"].encode(), payload, hashlib.sha1).hexdigest()
        signature = request.headers.get("x-signature", "")
        if not hmac.compare_digest(expected.encode(), signature.encode()):
            raise HTTPException(401, "QQ 事件签名无效")
        try:
            body = json.loads(payload)
        except (ValueError, UnicodeError):
            raise HTTPException(422, "QQ 事件格式无效") from None
        if not isinstance(body, dict) or number(body.get("self_id")) != config["self_id"]:
            raise HTTPException(422, "QQ 账号身份不匹配")
        with connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            acct = account(db, bridge)
            if not acct["enabled"] or acct["archived"] or acct["self_id"] != config["self_id"]:
                return {"accepted": False}
            stamp = time.time()
            db.execute("UPDATE emoi_qq_accounts SET last_event=? WHERE bridge=?", (stamp,bridge))
            if body.get("post_type") != "message" or body.get("message_type") != "group":
                return {"accepted": False}
            remote = message_number(body.get("message_id"))
            gid, sender = (number(body.get(k)) for k in ("group_id","user_id"))
            if not remote or not gid or not sender or sender in {v["self_id"] for v in configured.values()}:
                return {"accepted": False}
            policy = db.execute("SELECT * FROM emoi_qq_groups WHERE bridge=? AND group_id=?",(bridge,gid)).fetchone()
            text, mentioned = plain_segments(body.get("message"), config["self_id"])
            if not policy or policy["mode"] == "off" or not text:
                return {"accepted": False}
            inserted = db.execute("""INSERT OR IGNORE INTO emoi_qq_messages
                 (bridge,group_id,remote_id,direction,sender,text,at_me,stamp) VALUES(?,?,?,'in',?,?,?,?)
                 RETURNING sequence""", (bridge,gid,remote,sender,text,mentioned,stamp)).fetchone()
            if not inserted:
                return {"accepted": True, "duplicate": True}
            if not mentioned and policy["mode"] != "natural":
                return {"accepted": True}
            if not all(permitted(db, acct, policy, config, operation, "qq_event") for operation in ("execute","send")):
                return {"accepted": True}
            recent = db.execute("""SELECT created_at FROM emoi_qq_jobs WHERE bridge=? AND group_id=? AND manual=0
                AND created_at>? ORDER BY created_at DESC LIMIT 20""", (bridge, gid, stamp-3600)).fetchall()
            # Persistent budget prevents burst sends even after a service restart.
            if len(recent) < (20 if mentioned else 6) and (not recent or stamp-recent[0][0] >= (3 if mentioned else 120)):
                db.execute("""INSERT INTO emoi_qq_jobs
                    (id,bridge,group_id,trigger_sequence,status,created_at,due) VALUES(?,?,?,?,'queued',?,?)""",
                    (str(uuid4()),bridge,gid,inserted[0],stamp,stamp))
        return {"accepted": True}

    @app.get(root + "/accounts/{bridge}/groups/{group_id}/history")
    def history(bridge: str, group_id: str, request: Request, before: int | None = None):
        auth(request)
        with connection() as db:
            group(db, bridge, group_id)
            messages = db.execute("""SELECT sequence,direction,sender,text,at_me,stamp FROM emoi_qq_messages
                WHERE bridge=? AND group_id=? AND (? IS NULL OR sequence<?) ORDER BY sequence DESC LIMIT 60""",
                (bridge,group_id,before,before)).fetchall()
            jobs = db.execute("""SELECT id,status,attempts,error,receipt,created_at FROM emoi_qq_jobs
                WHERE bridge=? AND group_id=? ORDER BY created_at DESC LIMIT 25""", (bridge,group_id)).fetchall()
            memories = db.execute("""SELECT id,status,bucket,stamp FROM emoi_qq_memory_receipts
                WHERE bridge=? AND group_id=? ORDER BY stamp DESC LIMIT 25""", (bridge,group_id)).fetchall()
        return {"messages":[dict(r) for r in reversed(messages)], "jobs":[dict(r) for r in jobs],
                "memories":[dict(r) for r in memories]}

    @app.post(root + "/accounts/{bridge}/groups/{group_id}/send")
    async def submit(bridge: str, group_id: str, request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "发送参数无效")
        ident, text = valid_id(body.get("id")), clean_text(body.get("text"), 2000, True)
        config = bridges().get(bridge)
        with connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT * FROM emoi_qq_jobs WHERE id=?", (ident,)).fetchone()
            if previous:
                if (previous["bridge"],previous["group_id"],previous["text"],previous["manual"]) != (bridge,group_id,text,1):
                    raise HTTPException(409, "请求编号已使用")
                return {"id": ident, "status": previous["status"]}
            policy, acct = group(db, bridge, group_id), account(db, bridge)
            allowed = permitted(db, acct, policy, config, "send", "qq_manual")
            if allowed:
                stamp = time.time()
                db.execute("""INSERT INTO emoi_qq_jobs(id,bridge,group_id,text,status,manual,created_at,due)
                    VALUES(?,?,?,?,'queued',1,?,?)""", (ident,bridge,group_id,text,stamp,stamp))
        if not allowed:
            raise HTTPException(403, "当前联系人或群聊未获发送授权")
        return {"id": ident, "status": "queued"}

    @app.post(root + "/accounts/{bridge}/groups/{group_id}/memories")
    async def archive_memory(bridge: str, group_id: str, request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict) or body.get("confirmed") is not True:
            raise HTTPException(422, "请确认仅把所选 QQ 原话保存到绑定联系人的 OB 空间")
        ident = valid_id(body.get("id"))
        summary = clean_text(body.get("summary"), 1500, True)
        sequences = body.get("sources")
        if (not isinstance(sequences,list) or not 1 <= len(sequences) <= 8
                or any(type(seq) is not int or not 1 <= seq <= 2**63-1 for seq in sequences)
                or len(set(sequences)) != len(sequences)):
            raise HTTPException(422, "请选择 1 至 8 条同群原话")
        if not relay.get("loop_base_url") or not relay.get("RELAY_SECRET"):
            raise HTTPException(503, "OB 转发服务不可用")
        source_ids = json.dumps(sorted(sequences))
        with connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            group(db, bridge, group_id)
            person = account(db, bridge)
            prior = db.execute("SELECT * FROM emoi_qq_memory_receipts WHERE id=?", (ident,)).fetchone()
            if prior:
                if (prior["bridge"],prior["group_id"],prior["sources"],prior["summary"]) != (bridge,group_id,source_ids,summary):
                    raise HTTPException(409, "归档请求编号已使用")
                return {"id":ident,"status":prior["status"],"bucket":prior["bucket"]}
            sources = db.execute("""SELECT sequence,sender,text,stamp FROM emoi_qq_messages
                WHERE bridge=? AND group_id=? AND sequence IN (SELECT value FROM json_each(?))
                ORDER BY sequence""", (bridge,group_id,source_ids)).fetchall()
            if len(sources) != len(sequences):
                raise HTTPException(422, "所选消息不属于这个 QQ 群")
            target = db.execute("SELECT json_extract(profile,'$.ob_server') FROM emoi_v2_contacts WHERE id=?",
                                (person["contact_id"],)).fetchone()
            server = target[0] if target else ""
            excluded = private_space_exclusions(db, person["contact_id"])
            if not server or server in excluded:
                raise HTTPException(422, "联系人没有独立绑定的 OB 空间")
            allowed = capabilities.permission(db,person["contact_id"],"ob","write",source="qq_memory")
            if allowed:
                db.execute("""INSERT INTO emoi_qq_memory_receipts(id,bridge,group_id,sources,summary,status,stamp)
                    VALUES(?,?,?,?,?,'writing',?)""", (ident,bridge,group_id,source_ids,summary,time.time()))
        if not allowed:
            raise HTTPException(403, "这位联系人未获准写入 OB")
        status, bucket = "uncertain", None
        try:
            evidence = "\n\n".join(f"[QQ 原话 {row['sequence']} · {row['sender']} · {row['stamp']}]\n{row['text']}"
                                  for row in sources)
            async with httpx.AsyncClient(timeout=35,trust_env=False) as client:
                result = await client.post(relay["loop_base_url"]()+"/loop/group-ob-digest",
                    headers={"Authorization":"Bearer "+relay["RELAY_SECRET"]},json={
                        "server":server,"excluded":excluded,"text":summary,"evidence":evidence,
                        "kind":"qq_memory","contact_id":person["contact_id"],"ob_guard":True,
                    })
                result.raise_for_status()
                receipt = result.json()
            if isinstance(receipt, dict) and receipt.get("status") == "saved" and receipt.get("bucket"):
                status, bucket = "saved", str(receipt["bucket"])[:160]
            elif isinstance(receipt, dict) and receipt.get("status") in ("blocked","offline","unsupported"):
                status = receipt["status"]
        except (httpx.HTTPError, ValueError):
            pass
        finally:
            with connection() as db, db:
                db.execute("UPDATE emoi_qq_memory_receipts SET status=?,bucket=? WHERE id=?", (status,bucket,ident))
        return {"id":ident,"status":status,"bucket":bucket}

    def claim():
        stamp = time.time()
        with connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""UPDATE emoi_qq_jobs SET status='uncertain',error='上次发送结果未知'
                WHERE status='sending' AND due<=?""", (stamp,))
            row = db.execute("""SELECT * FROM emoi_qq_jobs WHERE status IN ('queued','preparing') AND due<=?
                ORDER BY due,created_at LIMIT 1""", (stamp,)).fetchone()
            if not row:
                return None
            return db.execute("""UPDATE emoi_qq_jobs SET status='preparing',attempts=attempts+1,due=?,lease=?
                WHERE id=? RETURNING *""",(stamp+120,uuid4().hex,row["id"])).fetchone()

    def finish(job, status, error="", receipt=None):
        with connection() as db, db:
            return db.execute("""UPDATE emoi_qq_jobs SET status=?,error=?,receipt=?,due=?
                WHERE id=? AND lease=?""", (status,error,receipt,time.time(),job["id"],job["lease"])).rowcount

    async def generate(job, acct, policy):
        with connection() as db:
            history = db.execute("""SELECT direction,sender,text FROM emoi_qq_messages
                WHERE bridge=? AND group_id=? AND sequence<=?
                ORDER BY sequence DESC LIMIT 20""", (job["bridge"],job["group_id"],job["trigger_sequence"])).fetchall()
        messages = [{"role":"system","content":"你在 QQ 群里回复。只使用所给群聊背景，不编造私人资料。"
                     "只输出一条简短回答，若无需接话则只输出 [SKIP]。以下为这个群专用的角色说明：\n"+policy["persona"]}]
        messages.extend({"role":"assistant" if row["direction"] == "out" else "user",
                         "content":row["text"] if row["direction"] == "out" else f"成员 {row['sender']}：{row['text']}"}
                        for row in reversed(history))
        async with httpx.AsyncClient(timeout=95, trust_env=False) as client:
            response = await client.post(relay["loop_base_url"]()+"/loop/living-generate",
                headers={"Authorization":"Bearer "+relay["RELAY_SECRET"]},
                json={"route":acct["model_route"],"messages":messages})
            response.raise_for_status()
            return clean_text(response.json().get("text"), 1000, True)

    def retry(job, error):
        if job["attempts"] >= 3:
            finish(job, "failed", error)
        else:
            with connection() as db, db:
                db.execute("""UPDATE emoi_qq_jobs SET status='queued',error=?,due=? WHERE id=? AND lease=?""",
                    (error,time.time()+10*job["attempts"],job["id"],job["lease"]))

    async def process(job):
        config = bridges().get(job["bridge"])
        with connection() as db, db:
            acct, policy = account(db,job["bridge"]), group(db,job["bridge"],job["group_id"])
            good = permitted(db,acct,policy,config,"send","qq_prepare")
            if not job["manual"]:
                trigger = db.execute("SELECT at_me FROM emoi_qq_messages WHERE sequence=?", (job["trigger_sequence"],)).fetchone()
                good = (good and trigger and (trigger["at_me"] or policy["mode"] == "natural")
                        and permitted(db,acct,policy,config,"execute","qq_prepare"))
        if not good:
            finish(job,"blocked","发送或自主执行权限已撤回")
            return
        try:
            text = job["text"] if job["manual"] else await generate(job,acct,policy)
        except (HTTPException, httpx.HTTPError, ValueError, KeyError, TimeoutError):
            retry(job,"QQ群模型暂未返回可用回复")
            return
        if not job["manual"] and text == "[SKIP]":
            finish(job,"skipped")
            return
        config = bridges().get(job["bridge"])
        with connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            current, rules = account(db,job["bridge"]), group(db,job["bridge"],job["group_id"])
            good = (current["revision"] == acct["revision"] and rules["revision"] == policy["revision"]
                    and permitted(db,current,rules,config,"send","qq_dispatch"))
            if not job["manual"]:
                good = good and permitted(db,current,rules,config,"execute","qq_dispatch")
            changed = good and db.execute("""UPDATE emoi_qq_jobs SET status='sending',due=?
                WHERE id=? AND lease=? AND status='preparing'""", (time.time()+45,job["id"],job["lease"])).rowcount
        if not changed:
            if not good:
                finish(job,"blocked","发送前配置或权限已变化")
            return
        try:
            data = await action(config, "send_group_msg", {"group_id":int(job["group_id"]),
                "message":[{"type":"text","data":{"text":text}}]})
            receipt = message_number(data.get("message_id")) if isinstance(data, dict) else None
            if not receipt:
                raise DeliveryError("桥接没有返回消息编号")
        except DeliveryError as error:
            if error.safe_retry:
                retry(job,str(error))
            else:
                finish(job,"uncertain",str(error))
            return
        with connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""INSERT OR IGNORE INTO emoi_qq_messages(bridge,group_id,remote_id,direction,sender,text,stamp)
                VALUES(?,?,?,'out',?,?,?)""", (job["bridge"],job["group_id"],receipt,config["self_id"],text,time.time()))
            db.execute("UPDATE emoi_qq_jobs SET status='sent',receipt=?,error='' WHERE id=? AND lease=?",
                       (receipt,job["id"],job["lease"]))

    async def watch():
        while True:
            try:
                if os.environ.get("EMOI_ONEBOT_BRIDGES_FILE"):
                    job = claim()
                    if job:
                        await process(job)
            except (HTTPException, sqlite3.Error):
                logging.getLogger(__name__).warning("QQ 群聊队列暂不可用")
            await asyncio.sleep(2)

    def setup():
        with connection() as db, db:
            init(db)
            db.execute("""UPDATE emoi_qq_memory_receipts SET status='uncertain'
                          WHERE status='writing' AND stamp<?""", (time.time()-60,))

    return {"init":setup,"watch":watch,"run_once":process,"claim":claim}
