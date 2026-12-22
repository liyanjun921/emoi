"""Actual OneBot HTTP payloads exercised against a loopback bridge fixture."""
import asyncio
from hashlib import sha1
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from backend.emoi_contacts import connect
from backend.emoi_qq import register
import test_emoi_contacts_v2 as fixtures


class OneBotTests(unittest.TestCase):
    setUpBase = fixtures.ContactIsolationTests.setUp
    post = fixtures.ContactIsolationTests.post

    def setUp(self):
        self.setUpBase()
        self.addCleanup(fixtures.ContactIsolationTests.tearDown, self)
        self.sent = []

        class Bridge(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(handler):
                token = handler.headers.get("Authorization")
                payload = json.loads(handler.rfile.read(int(handler.headers["Content-Length"])))
                status, data = 200, {"online": True}
                if token not in ("Bearer fixture-alpha", "Bearer fixture-beta"):
                    status, data = 401, None
                elif handler.path == "/get_login_info":
                    data = {"user_id":1001 if token.endswith("alpha") else 1002}
                elif handler.path == "/send_group_msg":
                    self.sent.append((token,payload))
                    data = {"message_id":-5100-len(self.sent)}
                response = json.dumps({"status":"ok","retcode":0,"data":data}).encode()
                handler.send_response(status)
                handler.send_header("Content-Type","application/json")
                handler.send_header("Content-Length",str(len(response)))
                handler.end_headers()
                handler.wfile.write(response)

        server = ThreadingHTTPServer(("127.0.0.1",0),Bridge)
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.config = {name:{"url":f"http://127.0.0.1:{server.server_port}", "access_token":"fixture-"+name,
            "event_secret":"onebot-test-signature-"+name,"self_id":1001+index}
            for index,name in enumerate(("alpha","beta"))}
        cfg = Path(self.path).with_name("onebot.json")
        cfg.write_text(json.dumps(self.config))
        environment = patch.dict("os.environ", {"EMOI_ONEBOT_BRIDGES_FILE":str(cfg)})
        environment.start()
        self.addCleanup(environment.stop)
        self.qq = register(self.app,self.contact_options)
        self.qq["init"]()
        self.ids = {name:self.post("/emoi/v2/contacts",{"name":name,"model_route":"gpt"}).json()["contact"]["id"]
                    for name in self.config}
        for name, ident in self.ids.items():
            self.assertEqual(self.client.put(self.account(name), headers=self.h,
                 json={"contact_id":ident,"revision":0,"enabled":True}).status_code,200)
            self.assertEqual(self.client.put(self.group(name), headers=self.h,
                 json={"mode":"mention","revision":0}).status_code,200)
            for operation in ("send","execute"):
                self.assertEqual(self.grant(name,operation,"allow").status_code,200)

    def account(self,name):
        return "/emoi/v2/qq/accounts/"+name

    def group(self,name):
        return self.account(name)+"/groups/20000"

    def grant(self,name,operation,effect,revision=0):
        return self.client.put(f"/emoi/v2/contacts/{self.ids[name]}/capabilities/qq/{operation}",
                               headers=self.h,json={"effect":effect,"revision":revision})

    def signed(self,name,seq,*,mentioned=True,secret=None,sender=50001):
        ident = self.config[name]["self_id"]
        body = {"post_type":"message","message_type":"group","self_id":ident,"user_id":sender,
                "message_id":seq,"group_id":20000,"message":[{"type":"text","data":{"text":"[CQ:at,qq=all] 群聊文字"}}]}
        if mentioned:
            body["message"].insert(0,{"type":"at","data":{"qq":str(ident)}})
        encoded = json.dumps(body,ensure_ascii=False).encode()
        signature = hmac.new((secret or self.config[name]["event_secret"]).encode(),encoded,sha1).hexdigest()
        return self.client.post("/emoi/v2/qq/events/"+name,content=encoded,headers={"X-Signature":"sha1="+signature})

    def test_signed_event_isolation_and_real_http_send_shape(self):
        self.assertEqual(self.signed("alpha",123,secret="bogus").status_code,401)
        self.assertTrue(self.signed("alpha",124,mentioned=False).json()["accepted"])
        self.assertIsNone(self.qq["claim"]())
        self.assertTrue(self.signed("alpha",126).json()["accepted"])
        self.assertTrue(self.signed("alpha",126).json()["duplicate"])
        self.assertTrue(self.signed("beta",126).json()["accepted"])
        self.assertFalse(self.signed("alpha",127,sender=1002).json()["accepted"])
        self.assertEqual(self.post(self.account("alpha")+"/probe",{}).json()["status"],"online")
        sent_to_model = []
        original = httpx.AsyncClient.post

        async def reply(client,url,**kw):
            if url.endswith("/loop/living-generate"):
                sent_to_model.append(kw["json"])
                return httpx.Response(200,json={"text":"群回复 [CQ:at,qq=all]"},request=httpx.Request("POST",url))
            return await original(client,url,**kw)

        with patch.object(httpx.AsyncClient,"post",new=reply):
            for _ in range(2):
                asyncio.run(self.qq["run_once"](self.qq["claim"]()))
        self.assertEqual([token for token,_ in self.sent],["Bearer fixture-alpha","Bearer fixture-beta"])
        self.assertEqual(self.sent[0][1],{"group_id":20000,"message":[{"type":"text","data":{"text":"群回复 [CQ:at,qq=all]"}}]})
        for i,name in enumerate(("alpha","beta")):
            history = self.client.get(self.group(name)+"/history",headers=self.h).json()
            self.assertEqual(history["jobs"][0]["status"],"sent")
            self.assertEqual(len(sent_to_model[i]["messages"]),3 if name=="alpha" else 2)
            self.assertNotIn(name,self.sent[i][1]["message"][0]["data"]["text"])
        self.assertEqual(self.client.get(self.group("alpha")+"/history").status_code,401)
        self.assertNotIn("fixture-alpha",self.client.get("/emoi/v2/qq",headers=self.h).text)

    def test_pending_job_is_blocked_by_revocation_and_old_nonces_are_idempotent(self):
        send = self.group("alpha")+"/send"
        event = {"id":str(uuid4()),"text":"业主手动发送"}
        self.assertEqual(self.post(send,event).json()["status"],"queued")
        self.assertEqual(self.post(send,event).json()["status"],"queued")
        self.assertEqual(self.post(send,{**event,"text":"另一个请求"}).status_code,409)
        self.assertEqual(self.grant("alpha","send","deny",revision=1).status_code,200)
        asyncio.run(self.qq["run_once"](self.qq["claim"]()))
        self.assertEqual(self.sent,[])
        self.assertEqual(self.post(send,event).json()["status"],"blocked")
        self.assertEqual(self.post(send,{**event,"id":str(uuid4())}).status_code,403)
        self.assertEqual(self.qq["claim"](),None)

    def test_memory_requires_explicit_same_group_selection(self):
        self.signed("alpha",123,mentioned=False)
        self.signed("beta",123,mentioned=False)
        target = self.group("alpha")+"/memories"
        with connect(self.path) as db:
            seq, other = [r[0] for r in db.execute("SELECT sequence FROM emoi_qq_messages ORDER BY sequence")]
            db.execute("UPDATE emoi_v2_contacts SET profile=json_set(profile,'$.ob_server','one') WHERE id=?",
                       (self.ids["alpha"],))
        body = {"id":str(uuid4()),"summary":"群内共同回顾","confirmed":True,"sources":[seq]}
        self.assertEqual(self.post(target,{**body,"confirmed":False}).status_code,422)
        self.assertEqual(self.post(target,{**body,"sources":[other]}).status_code,422)
        seen = []

        async def save(client, url, *, json, **kwargs):
            seen.append(json)
            return httpx.Response(200,json={"status":"saved","bucket":"one.fixture"},
                                  request=httpx.Request("POST",url))

        with patch("httpx.AsyncClient.post",new=save):
            self.assertEqual(self.post(target,body).json()["bucket"],"one.fixture")
            self.assertEqual(self.post(target,body).json()["status"],"saved")
        self.assertEqual(len(seen),1)
        self.assertEqual((seen[0]["server"],seen[0]["contact_id"]),("one",self.ids["alpha"]))
        self.assertIn(f"原话 {seq}",seen[0]["evidence"])
