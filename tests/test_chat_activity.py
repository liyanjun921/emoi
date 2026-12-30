"""Receipts, opt-in subscription switching and private Message / Wren integration."""
import asyncio
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock,patch
from uuid import uuid4

import httpx
import test_emoi as fixtures
import test_emoi_contacts_v2 as contacts
from backend import emoi_wren as wren
from backend.emoi_contacts import connect

loop=fixtures.loop
meter=loop.meter


class Routing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"config.json"
        self.enterContext(patch.object(loop,"LOOP_CONFIG",self.path))
        self.cfg={"agents":{"gpt":{"connection_mode":"chatgpt_plan","subscription_model":"plan"}},
                  "quota_switch":{"enabled":True,"accounts":["a","b"],"api":"api:1","endpoint":"https://example.invalid/v1","model":"relay"},
                  "model_connections":{"api:1":{"name":"备用","url":"https://example.invalid/v1","model":"relay","protocol":"openai","key":"secret-placeholder"}}}
        self.enterContext(patch.object(loop,"load_config",return_value=self.cfg))
        self.body={"route":"gpt","history":[{"author":"human","text":"你好"}],"receipt_requested":True}
        self.quota=loop.PlanError(429,"quota","usage_limit")

    async def test_switch_cooldown_and_safe_summary(self):
        calls=[]
        async def sub(route,*args,**kwargs):
            calls.append(route["account_id"])
            if route["account_id"]=="a":
                raise self.quota
            return {"text":"收到","usage":{"input_tokens":11,"output_tokens":5,"output_tokens_details":{"reasoning_tokens":3}},
                    "thinking":"hidden-never-persist","public_summary":"已检查资料"}
        with patch.object(loop,"plan_chat",new=sub):
            first=await loop.generate_contact_reply(self.body)
            second=await loop.generate_contact_reply(self.body)
        self.assertEqual(calls,["a","b","b"])
        self.assertEqual(first['receipt']['calls'][-1]['usage'],{"input":11,"output":5,"reasoning":3,"total":16})
        self.assertEqual(second['receipt']['calls'][0]['state'],'cooldown')
        self.assertNotIn("hidden-never-persist",json.dumps(first))
        self.assertEqual(first['receipt']['summary'],"已检查资料")
        self.assertEqual(meter.stats(self.path,['b'])['b']['tokens'],32)
        self.assertIsNone(meter.current.get())

    async def test_both_exhausted_then_configured_api_only(self):
        with patch.object(loop,'plan_chat',side_effect=self.quota) as plan,patch.object(loop,'complete_chat',return_value={
                "text":"ok","usage":{"prompt_tokens":9,"completion_tokens":3,"prompt_tokens_details":{"cached_tokens":6}}}) as api:
            result=await loop.generate_contact_reply(self.body)
            self.assertEqual(plan.await_count,2)
            self.assertEqual(api.await_count,1)
            self.assertEqual(result['receipt']['calls'][-1]['usage']['cached'],6)
            self.assertNotIn('secret-placeholder',json.dumps(result))
            self.cfg['model_connections']['api:1']['url']='https://changed.invalid'
            with self.assertRaises(loop.HTTPException):
                await loop.generate_contact_reply(self.body)
            self.assertEqual(api.await_count,1)

    async def test_no_switch_after_output_or_auth_failure(self):
        async def partial(route,*a,sink=None,**kw):
            await sink("第一句")
            raise self.quota
        with patch.object(loop,"plan_chat",side_effect=partial) as sub,patch.object(loop,"complete_chat") as api:
            with self.assertRaises(loop.HTTPException):
                await loop.generate_contact_reply(self.body,sink=AsyncMock())
            self.assertEqual(sub.await_count,1)
            sub.side_effect=loop.PlanError(403,"unauthorized")
            with self.assertRaises(loop.HTTPException):
                await loop.generate_contact_reply(self.body)
            api.assert_not_called()

    async def test_accounts_and_authorization(self):
        store=loop.PlanStore(self.path.parent/'plan.json')
        store.write({'accounts':{k:dict(subject=k,issuer='example',expires_at=time.time()+4000,
            access_token=k+'-access',scopes=[__import__('emoi_auth').PLAN_SCOPE]) for k in ('a','b')},'active':'a'})
        self.assertEqual(store.access('b')['account_id'],'b')
        self.assertEqual(store.status()['active'],'a')
        with self.assertRaises(loop.HTTPException):
            meter.settings(dict(enabled=True,accounts=['a','a']),self.cfg,store)
        with self.assertRaises(loop.HTTPException):
            meter.settings(dict(enabled=True,accounts=['a'],api='api:1'),self.cfg,store)
        self.assertTrue(meter.settings(dict(enabled=True,accounts=['a','b'],api='api:1',allow_api=True),self.cfg,store)['enabled'])
        self.assertEqual(meter.normalize({}),{})

    async def test_ob_tool_receipts_only(self):
        with patch.object(loop,'_call_ob',return_value='private material'),patch.object(loop,'prepare_contact_ob'),patch.object(loop,'contact_ob_tools',return_value=['breath','breath_search']),patch.object(loop,'plan_chat',return_value={'text':'好'}):
            res=await loop.generate_contact_reply({**self.body,"profile":{"ob_server":"test-space"}})
        self.assertEqual({t['name'] for t in res['receipt']['tools']},{'OB · breath','OB · breath_search'})
        self.assertNotIn('private material',str(res))


class MessageIntegration(unittest.TestCase):
    setUp_base=contacts.ContactIsolationTests.setUp
    tearDown=contacts.ContactIsolationTests.tearDown
    post=contacts.ContactIsolationTests.post

    def setUp(self):
        self.setUp_base()
        with connect(self.path) as db:
            db.executescript("""CREATE TABLE messages(id INTEGER PRIMARY KEY,ts TEXT,direction TEXT,kind TEXT,text TEXT,meta TEXT);
            CREATE TABLE emoi_runs(id TEXT PRIMARY KEY,room TEXT,state TEXT,targets TEXT,message_id INTEGER);""")
        wren.init(self.path)
        self.w=wren.register(self.app,{**self.contact_options,"contacts_runtime":self.runtime,"app_subs":set(),
                    "push_to_all":AsyncMock(),"broadcast":AsyncMock(),"app_payload":lambda m:m})
        created=self.post('/emoi/v2/contacts',{'name':'甲','model_route':'gpt','profile':{'desire_scope':'gpt','proactive_enabled':True}}).json()
        self.ident=created['contact']['id']
        self.contact='/emoi/v2/contacts/'+self.ident
        self.room='/emoi/v2/conversations/'+created['conversation_id']
        with connect(self.path) as db:
            db.execute("""UPDATE emoi_wren_settings SET value=json_set(value,'$.desire.enabled',json('true'),'$.desire.message_pulses',json('true')) WHERE scope='gpt'""")

    def test_message_delivery_desire_moment_and_wake(self):
        seen=[]
        async def reply(client,url,*,json,**kw):
            seen.append(json)
            return httpx.Response(200,json={"text":"好呀","receipt":{"calls":[{"usage":{"total":18}}]}},request=httpx.Request("POST",url))
        with patch('httpx.AsyncClient.post',new=reply):
            self.post(self.room+'/messages',dict(nonce=uuid4().hex,text='帮我做个计划')).raise_for_status()
            self.assertTrue(seen)
            self.assertIn('intent',seen[0]['desire_hint'])
            saved=self.client.get(self.room+'/messages',headers=self.h).json()['messages']
            self.assertEqual(saved[-1]['receipt']['calls'][0]['usage']['total'],18)
            self.post(self.contact+'/message-rules/run',dict(mode='moment',photo='text')).raise_for_status()
            self.assertEqual(self.client.get('/emoi/v2/moments',headers=self.h).json()['posts'][0]['receipt']['calls'][0]['usage']['total'],18)
        self.assertEqual(self.client.get(self.contact+'/activity-panel').status_code,401)
        self.assertTrue(self.client.get(self.contact+'/activity-panel',headers=self.h).json()['desire'])
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM emoi_desire_actions WHERE tool='host:persisted_reply'").fetchone()[0],1)
            self.assertIn("帮我",wren.last_user(db,"gpt")['text'])
            self.assertIsNone(wren.last_user(db,"claude"))
            db.execute("UPDATE emoi_v2_messages SET created_at=?",((datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(),))
        with patch.object(wren,'generate',return_value=dict(text='{"action":"say","text":"等你回来"}',receipt={'calls':[]})) as generate:
            self.assertEqual(asyncio.run(self.w['tick']('gpt',manual=uuid4().hex)),'say')
            self.assertEqual(generate.await_args.args[-1],self.ident)
        self.assertEqual(self.client.get(self.room+'/messages',headers=self.h).json()['messages'][-1]['text'],'等你回来')
