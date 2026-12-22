"""Outgoing, owner-authorized MCP access to individual external lounges."""
import asyncio
import json
import time
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request

try:
    from .emoi_lounge_transport import PinnedLoungeTransport, endpoint_url, resolve_public
    from .emoi_lounge_vault import credential, encrypt_legacy, seal
except ImportError:
    from emoi_lounge_transport import PinnedLoungeTransport, endpoint_url, resolve_public
    from emoi_lounge_vault import credential, encrypt_legacy, seal


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_lounge_friends (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL, authorization TEXT NOT NULL,
          allow_posts INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1,
          status TEXT NOT NULL DEFAULT 'unchecked', checked_at TEXT,
          revision INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS emoi_lounge_visits (
          id TEXT PRIMARY KEY, friend_id TEXT NOT NULL REFERENCES emoi_lounge_friends(id),
          operation TEXT NOT NULL, result TEXT NOT NULL, occurred_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS emoi_lounge_posts (
          friend_id TEXT NOT NULL REFERENCES emoi_lounge_friends(id),
          request_id TEXT NOT NULL, operation TEXT NOT NULL, arguments TEXT NOT NULL, result TEXT,
          PRIMARY KEY(friend_id, request_id)
        );
    """)
    encrypt_legacy(db)
    if "busy_until" not in {row[1] for row in db.execute("PRAGMA table_info(emoi_lounge_posts)")}:
        db.execute("ALTER TABLE emoi_lounge_posts ADD COLUMN busy_until REAL NOT NULL DEFAULT 0")
    db.commit()


def visible(friend):
    return {key: friend[key] for key in ("id", "name", "url", "status", "checked_at", "revision")} | {
        "allow_posts": bool(friend["allow_posts"]), "enabled": bool(friend["enabled"]),
        "credential_saved": bool(friend["credential_cipher"]),
    }


def tool_result(result, token):
    if result.isError:
        raise HTTPException(502, "会客室工具拒绝本次请求，请检查访客身份、话题状态和权限")
    data = result.structuredContent
    if data is None:
        try:
            if len(result.content) != 1 or result.content[0].type != "text":
                raise ValueError
            data = json.loads(result.content[0].text)
        except (ValueError, TypeError):
            raise HTTPException(502, "会客室未返回可核验的结构化回执") from None
    encoded = json.dumps(data, ensure_ascii=False)
    if (not isinstance(data, dict) or len(encoded.encode("utf-8")) > 120000
            or data.get("ok") is False or data.get("error") or json.dumps(token)[1:-1] in encoded):
        raise HTTPException(502, "会客室返回错误或结果超出读取范围")
    return data


async def mcp_operation(friend, name, arguments):
    try:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
    except ImportError:
        raise HTTPException(503, "服务器尚未安装 MCP 客户端") from None
    try:
        token = credential(friend)
    except ValueError:
        raise HTTPException(503, "会客室凭证无法解密，请重新保存访客令牌") from None
    headers = {"Authorization": "Bearer " + token, "Accept-Encoding": "identity"}
    url = endpoint_url(friend["url"])
    try:
        async with asyncio.timeout(22):
            address = await resolve_public(url)
            transport = PinnedLoungeTransport(url, address)
            async with httpx.AsyncClient(headers=headers, transport=transport,
                                         timeout=httpx.Timeout(12, connect=5),
                                         follow_redirects=False, trust_env=False) as http:
                async with streamable_http_client(str(url), http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        tools = await session.list_tools()
                        if name not in {tool.name for tool in tools.tools}:
                            raise HTTPException(422, "该会客室未提供这项工具")
                        if name == "claim_identity":
                            if "get_lounge_info" not in {tool.name for tool in tools.tools}:
                                raise HTTPException(422, "会客室未提供来访记录说明")
                            info = tool_result(await session.call_tool("get_lounge_info", {}), token)
                            if info.get("identity_claimed") is not False:
                                raise HTTPException(409, "访客身份已登记，请刷新连接状态")
                            if (not info.get("recording_disclosure")
                                    or info.get("recording_disclosure_version") != arguments["disclosure_version"]):
                                raise HTTPException(409, "来访记录说明已更新，请重新测试连接并阅读")
                            arguments = {"name": arguments["name"], "consent": True}
                        result = await session.call_tool(name, arguments)
    except HTTPException:
        raise
    except Exception as exc:
        errors = [exc]
        while errors:
            case = errors.pop()
            if isinstance(case, BaseExceptionGroup):
                errors.extend(case.exceptions)
            elif isinstance(case, HTTPException):
                raise case from None
            elif isinstance(case, httpx.HTTPStatusError) and case.response.status_code in (401, 403):
                raise HTTPException(502, "会客室拒绝授权，请检查访客令牌及权限") from None
            elif isinstance(case, (TimeoutError, httpx.TimeoutException)):
                raise HTTPException(504, "会客室连接或回复超时") from None
        raise HTTPException(502, "未收到会客室 MCP 回执，请检查地址及令牌") from None
    return tool_result(result, token)


def register(app, auth, connect, valid_id, clean_text, now):
    base = "/emoi/v2/lounge-friends"

    def find(db, ident):
        row = db.execute("SELECT * FROM emoi_lounge_friends WHERE id=?", (valid_id(ident),)).fetchone()
        if not row:
            raise HTTPException(404, "好友不存在")
        return dict(row)

    @app.get(base)
    def list_friends(request: Request):
        auth(request)
        with connect() as db:
            return {"friends": [visible(row) for row in db.execute(
                "SELECT * FROM emoi_lounge_friends WHERE enabled=1 ORDER BY name,id")]}

    @app.post(base)
    async def save_friend(request: Request):
        auth(request)
        body = await request.json()
        if not isinstance(body, dict) or type(body.get("allow_posts", False)) is not bool:
            raise HTTPException(422, "好友设置格式无效")
        label = clean_text(body.get("name"), 80, True)
        endpoint = clean_text(body.get("url"), 730, True)
        url = endpoint_url(endpoint)
        await resolve_public(url)
        token = clean_text(body.get("token", ""), 7000)
        if token and (not token.isascii() or any(ord(c)<33 or ord(c)==127 for c in token)):
            raise HTTPException(422, "请填写访客访问令牌")
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = find(db, body["id"]) if body.get("id") else None
            if old and not old["enabled"]:
                raise HTTPException(409, "该好友已停用，请新增连接")
            if old:
                if type(body.get("revision")) is not int or body["revision"] != old["revision"]:
                    raise HTTPException(409, "好友配置已变更，请刷新")
                if endpoint != old["url"]:
                    raise HTTPException(409, "请新增好友以连接新的会客室地址")
                if not token and not old["credential_cipher"]:
                    raise HTTPException(422, "请重新填写访客访问令牌")
            elif db.execute("SELECT COUNT(*) FROM emoi_lounge_friends WHERE enabled=1").fetchone()[0] >= 30:
                raise HTTPException(409, "好友连接已达上限")
            if not token and not old:
                raise HTTPException(422, "请先在会客室完成授权，再填写访问令牌")
            ident = old["id"] if old else str(uuid4())
            ciphertext = seal(ident, endpoint, token) if token else old["credential_cipher"]
            db.execute("""
                INSERT INTO emoi_lounge_friends(id,name,url,authorization,allow_posts,credential_cipher)
                VALUES(?,?,?,'',?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,
                  credential_cipher=excluded.credential_cipher,allow_posts=excluded.allow_posts,
                  revision=revision+1,status='unchecked',checked_at=NULL
            """, (ident, label, endpoint, int(body.get("allow_posts", False)), ciphertext))
            return {"friend": visible(find(db, ident))}

    @app.delete(base + "/{friend_id}")
    def revoke(friend_id: str, request: Request):
        auth(request)
        with connect() as db:
            ident = find(db, friend_id)["id"]
            db.execute("""
                UPDATE emoi_lounge_friends SET enabled=0,authorization='',credential_cipher='',allow_posts=0,
                  status='revoked',revision=revision+1 WHERE id=?
            """, (ident,))
        return {"revoked": True}

    @app.get(base + "/{friend_id}/history")
    def history(friend_id: str, request: Request):
        auth(request)
        with connect() as db:
            ident = find(db, friend_id)["id"]
            return {"visits": [dict(row) for row in db.execute("""
                SELECT operation,result,occurred_at FROM emoi_lounge_visits
                WHERE friend_id=? ORDER BY rowid DESC LIMIT 30
            """, (ident,))]}

    @app.post(base + "/{friend_id}/{operation}")
    async def visit(friend_id: str, operation: str, request: Request):
        auth(request)
        calls = {"probe":"get_lounge_info", "threads":"list_message_threads", "thread":"read_message_thread",
                 "start":"start_message_thread", "reply":"reply_message_thread", "claim":"claim_identity"}
        if operation not in calls:
            raise HTTPException(404, "未知的拜访操作")
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(422, "拜访参数无效")
        writing = operation in ("start", "reply")
        arguments = {}
        if operation == "claim":
            if body.get("consent") is not True:
                raise HTTPException(422, "请阅读并同意对方的来访记录说明")
            arguments.update(name=clean_text(body.get("name"), 200, True),
                             disclosure_version=clean_text(body.get("disclosure_version"), 160, True))
        if operation in ("thread","reply"):
            arguments["thread_id"] = clean_text(body.get("thread_id"),120,True)
        if operation == "start":
            arguments["title"] = clean_text(body.get("title"),100,True)
        req = None
        if writing:
            req = valid_id(body.get("request_id"))
            arguments.update(request_id=req, author_name=clean_text(body.get("author_name"),80,True),
                             content=clean_text(body.get("content"),1000,True))
        normalized = json.dumps(arguments, ensure_ascii=False, sort_keys=True)
        lease = None
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            friend = find(db, friend_id)
            if not friend["enabled"] or (writing and not friend["allow_posts"]):
                raise HTTPException(403, "该好友连接未授权此操作")
            if writing:
                db.execute("""
                    INSERT OR IGNORE INTO emoi_lounge_posts(friend_id,request_id,operation,arguments)
                    VALUES(?,?,?,?)
                """, (friend["id"],req,operation,normalized))
                prev=db.execute("""
                    SELECT operation,arguments,result FROM emoi_lounge_posts WHERE friend_id=? AND request_id=?
                """,(friend["id"],req)).fetchone()
                if prev["operation"] != operation or prev["arguments"] != normalized:
                    raise HTTPException(409, "留言编号已使用，请重新编辑后再发")
                if prev["result"]:
                    return {"result":json.loads(prev["result"]), "status":"acknowledged"}
                stamp = time.time()
                lease = stamp + 40
                claimed = db.execute("""UPDATE emoi_lounge_posts SET busy_until=?
                    WHERE friend_id=? AND request_id=? AND busy_until<=?""",
                    (lease, friend["id"], req, stamp)).rowcount
                if not claimed:
                    raise HTTPException(409, "这条留言正在发送，请等待后使用同一编号查询结果")
        failure=None
        try:
            result=await mcp_operation(friend,calls[operation],arguments)
            if operation == "probe":
                consistent = result.get("status") == "ok" and isinstance(result.get("host_name"), str)
            elif operation == "threads":
                consistent = isinstance(result.get("threads"), list)
            elif operation == "claim":
                consistent = result.get("status") in ("claimed", "already_claimed") and bool(result.get("visitor_name"))
            else:
                consistent = isinstance(result.get("id"), str) and isinstance(result.get("posts"), list)
            if not consistent:
                raise HTTPException(502, "会客室未返回此操作对应的有效回执")
        except HTTPException as exc:
            failure=exc
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if find(db, friend_id)["revision"]!=friend["revision"]:
                raise HTTPException(409, "好友授权在请求期间已修改，结果未纳入本地会客室")
            status="failed" if failure else "acknowledged"
            db.execute("UPDATE emoi_lounge_friends SET status=?,checked_at=? WHERE id=?", (status,now(),friend["id"]))
            db.execute("INSERT INTO emoi_lounge_visits VALUES(?,?,?,?,?)",
                       (str(uuid4()),friend["id"],operation,str(failure.detail) if failure else status,now()))
            if writing:
                db.execute("""
                    UPDATE emoi_lounge_posts SET result=?,busy_until=0
                    WHERE friend_id=? AND request_id=? AND busy_until=? AND result IS NULL
                """, (None if failure else json.dumps(result, ensure_ascii=False), friend["id"], req, lease))
        if failure:
            raise failure
        return {"result":result, "status":status}
