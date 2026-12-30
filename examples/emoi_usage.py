"""Opt-in plan failover. Receipts never contain provider secrets, prompts or raw reasoning."""
from contextvars import ContextVar
from contextlib import closing
from datetime import datetime, timezone, timedelta
import json
import sqlite3
import time
from pathlib import Path
from fastapi import HTTPException

current=ContextVar('emoi_receipt',default=None)


def start(kind):
    return current.set(dict(purpose=kind,calls=[],tools=[]))


def tool(name,state,started):
    trace=current.get()
    if trace is not None and len(trace['tools'])<36:
        trace['tools'].append(dict(name=name[:80],state=state,ms=round((time.monotonic()-started)*1000)))


def normalize(data):
    data=data if isinstance(data,dict) else {}
    result={}
    def add(k,v):
        if type(v) is int and 0<=v<10**12:
            result[k]=v
    for key,field,alias,extra in [('input','input_tokens','prompt_tokens','cached'),('output','output_tokens','completion_tokens','reasoning')]:
        add(key,data.get(field,data.get(alias)))
        details=data.get(field+'_details') or data.get(alias+'_details')
        if isinstance(details,dict):
            add(extra,details.get(extra+'_tokens'))
    add('total',data.get('total_tokens'))
    if 'total' not in result and 'input' in result and 'output' in result:
        result['total']=result['input']+result['output']
    return result


def limits(response):
    result={}
    for kind in ('requests','tokens'):
        for key in ('remaining','limit'):
            value=getattr(response,'headers',{}).get('x-ratelimit-'+key+'-'+kind,'')
            if isinstance(value,str) and value.isascii() and value.isdigit() and len(value)<=12:
                result[key+'_'+kind]=int(value)
    return result


def database(config):
    path=Path(config).parent/'emoi-private'
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    db=sqlite3.connect(path/'usage.sqlite3',timeout=2)
    db.row_factory=sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS calls(ts INTEGER,source TEXT,purpose TEXT,state TEXT,total INTEGER,limits TEXT,retry INTEGER)')
    db.execute('CREATE INDEX IF NOT EXISTS usage_recent ON calls(ts)')
    db.execute('CREATE INDEX IF NOT EXISTS usage_source ON calls(source,ts)')
    return db


def record(config,source,label,model,result,started,state='ok',retry=0):
    row=dict(source=label[:90],model=str(model or '')[:256],state=state,
             ms=round((time.monotonic()-started)*1000),usage=normalize(result.get('usage')),limits=result.get('limits') or {})
    trace=current.get()
    if trace is not None:
        trace['calls'].append(row)
        if result.get('public_summary'):
            trace['summary']=result['public_summary'][:1200]
    if state=='cooldown':
        return
    now=int(time.time())
    try:
        with closing(database(config)) as db,db:
            db.execute('DELETE FROM calls WHERE ts<?',(now-31*86400,))
            db.execute('INSERT INTO calls VALUES (?,?,?,?,?,?,?)',
                (now,source,trace['purpose'] if trace else 'background',state,row['usage'].get('total'),json.dumps(row['limits']),now+retry if retry else 0))
    except (sqlite3.Error,OSError):
        row['not_counted']=True


def stats(config,sources):
    now=int(time.time())
    today=int(datetime.now(timezone(timedelta(hours=8))).replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
    result={}
    with closing(database(config)) as db:
        for source in sources:
            counts=db.execute("""SELECT count(*) AS attempts,count(total) AS measured,sum(total) AS tokens,
                count(*) FILTER (WHERE state='ok') AS completed FROM calls WHERE source=? AND ts>=?""",(source,today)).fetchone()
            last=db.execute('SELECT ts,limits,retry,state FROM calls WHERE source=? ORDER BY ts DESC,rowid DESC LIMIT 1',(source,)).fetchone()
            result[source]={**dict(counts),'limits':json.loads(last['limits']) if last else {},
                'updated':last['ts'] if last else None,'retry':last['retry'] if last and last['retry']>now else 0}
    return result


def settings(body,cfg,store):
    if not isinstance(body,dict) or type(body.get('enabled')) is not bool:
        raise HTTPException(422,'请选择是否启用额度切换')
    policy=dict(enabled=body['enabled'],summary=body.get('summary') is True)
    if not body['enabled']:
        return policy
    accounts=body.get('accounts')
    if not isinstance(accounts,list) or not 1<=len(accounts)<=2 or not all(isinstance(k,str) for k in accounts):
        raise HTTPException(422,'请选择一到两个订阅账号')
    with store.locked():
        rows=store.read()['accounts']
    online={a['id'] for a in store.status()['accounts'] if a['sharing']}
    if any(k not in online or k not in rows for k in accounts):
        raise HTTPException(422,'请为所选账号完成订阅共享授权')
    if len({(rows[k]['issuer'],rows[k]['subject']) for k in accounts})!=len(accounts):
        raise HTTPException(422,'两个位置需要选择不同账号')
    api=body.get('api') or ''
    entry=cfg.get('model_connections',{}).get(api) if isinstance(api,str) else None
    if api and (not entry or entry['protocol']!='openai' or body.get('allow_api') is not True):
        raise HTTPException(422,'请确认允许向所选 API 发送上下文并使用其计费额度')
    if len(accounts)==1 and not api:
        raise HTTPException(422,'请至少选择一个备用连接')
    return dict(**policy,accounts=accounts,api=api,endpoint=entry['url'] if entry else '',model=entry['model'] if entry else '')


def routes(cfg,model):
    policy=cfg.get('quota_switch') or {}
    if not policy.get('enabled'):
        return [('', 'GPT 订阅', {'model':model})]
    result=[(account,'GPT 订阅 '+str(i+1),dict(model=model,account_id=account)) for i,account in enumerate(policy['accounts'])]
    api=policy.get('api')
    entry=cfg.get('model_connections',{}).get(api)
    if api and entry and (entry.get('protocol'),entry.get('url'),entry.get('model'))==('openai',policy['endpoint'],policy['model']):
        result.append((api,entry['name'],entry))
    return result
