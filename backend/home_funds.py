"""Owner-entered fund holdings, sourced NAV history, and opt-in analysis."""
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
import re
from time import time
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request

try:
    from .emoi_capabilities import permission
    from .home_health import day_key
except ImportError:
    from emoi_capabilities import permission
    from home_health import day_key


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_fund_positions (
            code TEXT PRIMARY KEY, name TEXT NOT NULL, shares TEXT NOT NULL, cost TEXT NOT NULL,
            dividends TEXT NOT NULL, revision INTEGER NOT NULL, updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS emoi_fund_nav (
            code TEXT NOT NULL REFERENCES emoi_fund_positions(code), day TEXT NOT NULL,
            value TEXT NOT NULL, source TEXT NOT NULL, updated_at REAL NOT NULL,
            PRIMARY KEY(code,day)
        );
        CREATE TABLE IF NOT EXISTS emoi_fund_reports (
            id TEXT PRIMARY KEY, contact_id TEXT NOT NULL, data TEXT NOT NULL, text TEXT NOT NULL, created_at REAL NOT NULL
        );
    """)


def amount(value, positive=False):
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,12}(?:\.\d{1,8})?", value):
        raise HTTPException(422, "请输入有效的十进制数值")
    number = Decimal(value)
    if positive and not number:
        raise HTTPException(422, "净值必须大于零")
    return str(number)


def display(number):
    return str(number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def checked_code(code):
    if not re.fullmatch(r"[0-9]{6}",code):
        raise HTTPException(422, "请输入 6 位基金代码")
    return code


def snapshot(db):
    rows = db.execute("""
        SELECT p.*,q.day AS nav_day,q.value AS nav,q.source AS nav_source,q.updated_at AS nav_updated_at
        FROM emoi_fund_positions p LEFT JOIN emoi_fund_nav q
        ON q.code=p.code AND q.day=(SELECT max(n.day) FROM emoi_fund_nav n WHERE n.code=p.code)
        ORDER BY p.code
    """)
    holdings = []
    for row in rows:
        item = dict(row)
        item.update(market_value=None,profit=None,percent=None)
        if row["nav"] is not None:
            with localcontext() as arithmetic:
                arithmetic.prec = 64
                market = Decimal(row["shares"]) * Decimal(row["nav"])
                cost = Decimal(row["cost"])
                profit = market + Decimal(row["dividends"]) - cost
                item.update(market_value=display(market),profit=display(profit),
                            percent=display(100 * profit / cost) if cost else None)
        holdings.append(item)
    return holdings


def register(app, relay, connect, active_contact, ask):
    root="/emoi/workspace/funds"
    auth=relay["check_auth"]

    @app.get(root)
    def positions(request: Request):
        auth(request)
        with connect() as db:
            reports = db.execute("""SELECT id,contact_id,text,created_at FROM emoi_fund_reports
                   ORDER BY created_at DESC LIMIT 20""").fetchall()
            return {"positions":snapshot(db),"reports":[dict(row) for row in reports],
                    "source_status":"owner_input","currency":"CNY"}

    @app.put(root+"/positions/{code}")
    async def position(code: str, request: Request):
        auth(request)
        checked_code(code)
        body=await request.json()
        if (not isinstance(body,dict) or not isinstance(body.get("name"),str)
                or not 1<=len(body["name"].strip())<=80 or type(body.get("revision")) is not int):
            raise HTTPException(422,"请填写基金名称和记录版本")
        values=[amount(body.get(field,"0") if field=="dividends" else body.get(field))
                for field in ("shares","cost","dividends")]
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT revision FROM emoi_fund_positions WHERE code=?", (code,)).fetchone()
            if body["revision"]!=(old[0] if old else 0):
                raise HTTPException(409,"持仓记录已变化，请刷新")
            db.execute("""INSERT INTO emoi_fund_positions VALUES(?,?,?,?,?,1,?)
                ON CONFLICT(code) DO UPDATE SET name=excluded.name,shares=excluded.shares,
                   cost=excluded.cost,dividends=excluded.dividends,revision=revision+1,updated_at=excluded.updated_at
            """,(code,body["name"].strip(),*values,time()))
            return {"positions":snapshot(db)}

    @app.get(root+"/nav/{code}")
    def history(code: str, request: Request):
        auth(request)
        checked_code(code)
        with connect() as db:
            rows=db.execute("SELECT day,value,source,updated_at FROM emoi_fund_nav WHERE code=? ORDER BY day DESC LIMIT 365",(code,))
            return {"items":[dict(row) for row in rows]}

    @app.put(root+"/nav/{code}/{day}")
    async def quote(code: str, day: str, request: Request):
        auth(request)
        checked_code(code)
        day_key(day)
        if day>datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat():
            raise HTTPException(422,"净值日期不能是未来")
        body=await request.json()
        source=body.get("source") if isinstance(body,dict) else None
        if not isinstance(source,str) or not 1<=len(source.strip())<=160:
            raise HTTPException(422,"请注明可核对的净值来源")
        value=amount(body.get("value"),positive=True)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM emoi_fund_positions WHERE code=?",(code,)).fetchone():
                raise HTTPException(404,"请先录入基金持仓")
            db.execute("""INSERT INTO emoi_fund_nav VALUES(?,?,?,?,?)
                ON CONFLICT(code,day) DO UPDATE SET value=excluded.value,source=excluded.source,updated_at=excluded.updated_at
            """,(code,day,value,source.strip(),time()))
        return {"saved":True}

    @app.post(root+"/reports")
    async def report(request: Request):
        auth(request)
        body=await request.json()
        if not isinstance(body,dict):
            raise HTTPException(422,"请选择分析联系人")
        with connect() as db:
            person=active_contact(db,body.get("contact_id"))
            allowed=permission(db,person["id"],"fund","read",fallback=False,source="fund_report")
            holdings=snapshot(db) if allowed else []
        if not allowed:
            raise HTTPException(403,"该联系人没有基金数据授权")
        if not holdings:
            raise HTTPException(422,"请先录入持仓")
        if len(holdings)>60:
            raise HTTPException(422,"一次最多分析 60 条持仓")
        data=json.dumps(holdings,ensure_ascii=False)
        messages=[{"role":"system","content":"总结手动录入的持仓。说明净值来源和日期，缺失时标明不可估值。"
                   "只基于所附数据描述占比与缺失情况，不给出投资建议、预测或操作指令。"},
                  {"role":"user","content":data}]
        answer=await ask(person,messages,private_context=False)
        ident=uuid4().hex
        with connect() as db:
            allowed=permission(db,person["id"],"fund","read",fallback=False,source="fund_report_save")
            if allowed:
                db.execute("INSERT INTO emoi_fund_reports VALUES(?,?,?,?,?)",(ident,person["id"],data,answer[:5000],time()))
        if not allowed:
            raise HTTPException(403,"生成期间基金数据授权已撤销")
        return {"id":ident,"text":answer[:5000]}
