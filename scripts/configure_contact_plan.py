"""Owner CLI inside the running app. Select one uniquely identified direct contact.
Run check before apply. No secrets or private data are printed. Existing named API
is retained as the final fallback, with timer-based wake disabled.
"""
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import sys
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'))
from emoi_auth import PlanError
from emoi_plan import chat

def require(condition, message):
    if not condition:
        raise SystemExit(message)


def call(path,body=None,method=None):
    request=Request("http://127.0.0.1:8080/relay"+path,
                    data=json.dumps(body).encode() if body is not None else None,
                    method=method,headers={"Authorization":"Bearer "+os.environ["RELAY_SECRET"],"Content-Type":"application/json"})
    try:
        with urlopen(request,timeout=30) as reply:
            return json.load(reply)
    except HTTPError as e:
        raise SystemExit("Local configuration failed HTTP "+str(e.code)) from None


def main(mode,name,space):
    require(mode in ("check","apply","verify"),"Expected check / apply / verify")
    db=sqlite3.connect("file:"+os.environ["RELAY_DB"]+"?mode=ro",uri=True)
    def rows():
        return db.execute("SELECT id,name,model_route,profile FROM emoi_v2_contacts WHERE archived=0 ORDER BY id").fetchall()
    before=rows()
    matches=[r for r in before if r[1]==name and json.loads(r[3]).get('ob_server')==space]
    require(len(matches)==1,"Missing or ambiguous binding")
    ident,_,route,raw=matches[0]
    endpoint="/emoi/v2/contacts/"+ident
    profile=json.loads(raw)
    require(profile.get("proactive_enabled") and profile.get("desire_scope") in ("",None,"gpt"),"Check existing opt-in")
    require(not any(json.loads(r[3]).get("desire_scope")=="gpt" for r in before if r[0]!=ident),"Scope already assigned")
    require(not any(r[2] in ('chatgpt-plan','gpt') for r in before if r[0]!=ident),"Another contact may share subscription settings")
    usage=call("/app/loop/usage")
    policy=usage['policy']
    models=call("/app/loop/model-connections")
    authorized=[a["id"] for a in usage["accounts"] if a["sharing"]]
    require(usage["active"] in authorized and models['subscription_model'],"No active shared subscription or model")
    wren=call('/emoi/wren/gpt')['settings']
    require(not wren['enabled'],'Timer already active')
    if mode=='verify':
        info=call(endpoint+'/activity-panel')
        require(route=='chatgpt-plan' and policy['enabled'] and policy['api'] and info['desire'] and not info['enabled'],'Check bindings')
        print("Verified plan first, named fallback, desire enabled, scheduled wake OFF. OB permissions",info['read'],info['write'])
        return
    require(not policy['enabled'] and any(c["id"]==route and c["key_set"] and c["protocol"]=="openai" for c in models["connections"]),"Check existing fallback")
    if mode=='check':
        try:
            listing=call('/app/loop/subscriptions/chatgpt/models')
            require(listing['account_id']==usage['active'] and any(m['id']==models['subscription_model'] for m in listing['models']),'Saved model unavailable')
            print("Active account and selected model verified")
        except SystemExit as error:
            print(str(error))
        return
    # No real message, OB memory or persona is used for this capability check.
    async def verify_model():
        for summary in (True,False):
            try:
                r=await asyncio.wait_for(chat(dict(model=models['subscription_model'],account_id=usage['active'],summary=summary),
                    [{"role":"user","content":"Connection test. Reply only OK."}],None),timeout=45)
                require(r["text"],"Empty provider reply")
                print("Plan probe OK. Usage returned",bool(r.get('usage')),"Summary option",summary)
                return summary
            except PlanError as e:
                if e.status==429:
                    print("Plan currently quota limited")
                    return False
                if not summary or e.status not in (400,422):
                    raise SystemExit("Plan probe failed HTTP "+str(e.status)) from None
    summary=asyncio.run(verify_model())
    require(before==rows(),"Contacts changed during probe")
    require(not call('/app/loop/usage')['policy']['enabled'],"Policy changed")
    call('/app/loop/usage',dict(enabled=True,summary=summary,accounts=[usage['active']],api=route,allow_api=True))
    try:
        call('/emoi/wren/gpt',dict(version=wren['version'],enabled=False,desire=dict(enabled=True,message_pulses=True,coupling=True)),method='PATCH')
        call(endpoint,dict(model_route='chatgpt-plan',profile=dict(desire_scope='gpt')),method='PATCH')
    except BaseException:
        call('/app/loop/usage',dict(enabled=False,summary=bool(policy.get("summary"))))
        raise
    require([r for r in before if r[0]!=ident]==[r for r in rows() if r[0]!=ident],"Other contact changed")
    require(call('/app/loop/usage')['policy']['api']==route,"Unexpected fallback")
    print("Other contact bindings unchanged")
    main('verify',name,space)


if __name__=='__main__':
    main(*sys.argv[1:])
