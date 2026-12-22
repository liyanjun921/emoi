"""Read-only platform discovery and owned notes on provider-backed search results."""
import json
import re
import time
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request

try:
    from .emoi_capabilities import permission
except ImportError:
    from emoi_capabilities import permission

PLATFORMS = {
    "taobao": ("EMOI_TAOBAO_MCP_SERVER", "search_products"),
    "xiaohongshu": ("EMOI_XHS_MCP_SERVER", "search_feeds"),
}


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_research_search (
            id TEXT PRIMARY KEY, platform TEXT NOT NULL, keyword TEXT NOT NULL,
            status TEXT NOT NULL, results TEXT NOT NULL DEFAULT '[]', stamp REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS emoi_research_search_platform ON emoi_research_search(platform,stamp);
        CREATE TABLE IF NOT EXISTS emoi_research_saved (
            platform TEXT NOT NULL, result_id TEXT NOT NULL, data TEXT NOT NULL,
            reason TEXT NOT NULL, purpose TEXT NOT NULL, stamp REAL NOT NULL,
            PRIMARY KEY(platform,result_id)
        );
    """)


def clean(value, limit):
    return " ".join(str(value).split())[:limit] if isinstance(value, (str, int, float)) else ""


def safe_link(raw, domains, *, query=False):
    try:
        url = urlsplit(raw)
        if (url.scheme != "https" or url.username or url.password or url.port not in (None, 443)
                or not any(url.hostname == domain or (url.hostname or "").endswith("." + domain) for domain in domains)):
            return ""
        if query:
            from urllib.parse import parse_qs, urlencode
            values = parse_qs(url.query)
            query = urlencode({"id": values["id"][0]}) if values.get("id") else ""
        return urlunsplit((url.scheme,url.netloc,url.path,query or "",""))
    except ValueError:
        return ""


def normalize(platform, value):
    if isinstance(value, dict) and isinstance(value.get("result"), dict):
        value = value["result"]
    rows = value.get("products" if platform == "taobao" else "feeds") if isinstance(value, dict) else None
    if not isinstance(rows, list):
        raise ValueError("provider records missing")
    output = {}
    for row in rows[:60]:
        if not isinstance(row, dict):
            continue
        if platform == "taobao":
            ident = clean(row.get("itemId") or row.get("item_id") or row.get("auctionId") or row.get("id"), 64)
            data = {"title":clean(row.get("title"),180), "price":clean(row.get("price") or row.get("priceText"),48),
                    "seller":clean(row.get("shopName") or row.get("seller"),100),
                    "detail":clean(row.get("specification") or row.get("description"),360),
                    "url":safe_link(clean(row.get("productUrl"),1300),("taobao.com","tmall.com"),query=True),
                    "image":safe_link(clean(row.get("image"),1300),("alicdn.com","taobaocdn.com"))}
            if not ident and data["url"]:
                ident = clean(urlsplit(data["url"]).query.removeprefix("id="),64)
        else:
            card = row.get("noteCard")
            if not isinstance(card, dict):
                continue
            ident = clean(row.get("id"),64)
            author = card.get("user")
            data = {"title":clean(card.get("displayTitle"),180),
                    "seller":clean(author.get("nickname"),100) if isinstance(author,dict) else "",
                    "price":"", "detail":clean(card.get("desc"),360), "image":"",
                    "url":"https://www.xiaohongshu.com/explore/"+ident}
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}",ident) and data["title"]:
            output[ident] = {"id":ident,**data}
    return list(output.values())[:30]


def register(app, relay, connect, active_contact, ask):
    path = "/emoi/workspace/research/{platform}"
    auth = relay["check_auth"]

    def check(platform):
        if platform not in PLATFORMS:
            raise HTTPException(404, "未知的平台")

    async def provider(platform, keyword):
        endpoint = relay.get("loop_base_url")
        token = relay.get("SECRET") or relay.get("RELAY_SECRET")
        if not endpoint or not token:
            raise HTTPException(503, "模型中转尚未配置")
        try:
            async with httpx.AsyncClient(timeout=40,trust_env=False) as client:
                response = await client.post(endpoint()+"/loop/research-search",
                    headers={"Authorization":"Bearer "+token},json={"platform":platform,"keyword":keyword})
            if response.status_code == 503:
                raise HTTPException(503, "该平台尚未连接受支持的 MCP 搜索工具")
            response.raise_for_status()
            result = response.json()
            if not isinstance(result,dict) or not isinstance(result.get("items"),list):
                raise ValueError
            return result["items"]
        except (ValueError,httpx.HTTPError):
            raise HTTPException(502, "未取得平台搜索回执。若遇到登录或验证，请在服务端完成。") from None

    @app.get(path)
    def state(platform: str, request: Request):
        auth(request)
        check(platform)
        with connect() as db:
            saved = db.execute("SELECT * FROM emoi_research_saved WHERE platform=? ORDER BY stamp DESC", (platform,)).fetchall()
            history = db.execute("""SELECT id,keyword,status,stamp FROM emoi_research_search
                WHERE platform=? ORDER BY stamp DESC LIMIT 30""",(platform,)).fetchall()
        return {"saved":[{**dict(row),"data":json.loads(row["data"])} for row in saved],
                "history":[dict(row) for row in history]}

    @app.get(path + "/search/{search_id}")
    def previous(platform: str, search_id: str, request: Request):
        auth(request)
        check(platform)
        with connect() as db:
            row = db.execute("SELECT * FROM emoi_research_search WHERE id=? AND platform=?", (search_id, platform)).fetchone()
            if not row or row["status"] != "done":
                raise HTTPException(404, "该次搜索没有可读取结果")
        return {"id":search_id,"items":json.loads(row["results"])}

    @app.post(path + "/search")
    async def search(platform: str, request: Request):
        auth(request)
        check(platform)
        body = await request.json()
        keyword = clean(body.get("keyword"), 121) if isinstance(body,dict) else ""
        if not 1 <= len(keyword) <= 120:
            raise HTTPException(422, "搜索词应为 1–120 字")
        ident, stamp = uuid4().hex, time.time()
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute("SELECT count(*) FROM emoi_research_search WHERE platform=? AND stamp>?",
                               (platform,stamp-60)).fetchone()[0]
            if count >= 6:
                raise HTTPException(429, "搜索较频繁，请稍后再试")
            db.execute("INSERT INTO emoi_research_search(id,platform,keyword,status,stamp) VALUES(?,?,?,'pending',?)",
                       (ident,platform,keyword,stamp))
            db.execute("""DELETE FROM emoi_research_search WHERE platform=? AND id IN (
                SELECT id FROM emoi_research_search WHERE platform=? AND status<>'pending' ORDER BY stamp DESC LIMIT -1 OFFSET 100
            )""",(platform,platform))
        try:
            items = await provider(platform, keyword)
        except HTTPException as error:
            with connect() as db:
                db.execute("UPDATE emoi_research_search SET status=? WHERE id=?",
                           ("blocked" if error.status_code==503 else "failed",ident))
            raise
        with connect() as db:
            db.execute("UPDATE emoi_research_search SET status='done',results=? WHERE id=?",
                       (json.dumps(items,ensure_ascii=False),ident))
        return {"id":ident,"items":items}

    @app.put(path + "/saved/{result_id}")
    async def save(platform: str, result_id: str, request: Request):
        auth(request)
        check(platform)
        body=await request.json()
        if not isinstance(body,dict) or not isinstance(body.get("search_id"),str):
            raise HTTPException(422,"请选择真实搜索结果")
        reason,purpose=clean(body.get("reason"),320),clean(body.get("purpose"),320)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            search_row=db.execute("SELECT results FROM emoi_research_search WHERE id=? AND platform=? AND status='done'",
                                  (body["search_id"],platform)).fetchone()
            item=next((row for row in json.loads(search_row["results"]) if row["id"]==result_id),None) if search_row else None
            if not item:
                raise HTTPException(404,"对应的真实搜索结果不存在")
            db.execute("""INSERT INTO emoi_research_saved VALUES(?,?,?,?,?,?)
                ON CONFLICT(platform,result_id) DO UPDATE SET data=excluded.data,reason=excluded.reason,purpose=excluded.purpose
            """,(platform,result_id,json.dumps(item,ensure_ascii=False),reason,purpose,time.time()))
        return {"saved":True}

    @app.delete(path + "/saved/{result_id}")
    def remove(platform: str, result_id: str, request: Request):
        auth(request)
        check(platform)
        with connect() as db:
            db.execute("DELETE FROM emoi_research_saved WHERE platform=? AND result_id=?", (platform,result_id))
        return {"deleted":True}

    @app.post(path + "/keyword-draft")
    async def keyword_draft(platform: str, request: Request):
        auth(request)
        check(platform)
        body=await request.json()
        notes=clean(body.get("prompt"),600) if isinstance(body,dict) else ""
        if not notes:
            raise HTTPException(422,"请说明准备寻找什么")
        with connect() as db:
            person=active_contact(db,body.get("contact_id"))
            allowed=permission(db,person["id"],platform,"read",fallback=False,source="research_keyword")
        if not allowed:
            raise HTTPException(403,"该联系人尚未获得平台研究权限")
        messages=[{"role":"system","content":"拟一条搜索关键词草稿。不执行任何外部操作。不要包含联系方式或私人身份。"},
                  {"role":"user","content":notes}]
        return {"keyword":clean(await ask(person,messages,private_context=False),120)}
