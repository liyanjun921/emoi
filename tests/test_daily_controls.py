"""Émoi v98 integration tests. No physical hardware or live model required."""
import asyncio
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import test_emoi_contacts_v2 as fixtures
from backend import emoi_whisper, emoi_reality
from backend.emoi_contacts import connect, without_device_commands


class DailyTests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def person(self, name):
        result = self.post("/emoi/v2/contacts", {"name":name, "model_route":"gpt"}).json()
        return result["contact"]["id"], "/emoi/v2/conversations/" + result["conversation_id"]

    def permit(self, person, operation, allow=True, revision=0):
        response = self.client.put(f"/emoi/v2/contacts/{person}/capabilities/reality/{operation}",
            headers=self.h, json={"effect":"allow" if allow else "deny","revision":revision})
        self.assertEqual(response.status_code, 200, response.text)

    def test_private_device_grants_and_expiry(self):
        person, base = self.person("甲")
        other, second = self.person("乙")
        ident = str(uuid4())
        root = "/emoi/reality/devices"
        url = root + "/" + ident
        self.post(root, {"id":ident,"label":"不可透露的标签","battery":21})
        self.assertEqual(self.client.get(base+"/daily-context").status_code,401)
        def preview(room=base):
            return self.client.get(room+"/daily-context",headers=self.h).json()["reality"]
        self.assertEqual(preview(),[])
        for op in ("presence","environment","activity","location"):
            self.permit(person,op)
        for flag in ("activity","app-activity"):
            self.client.put(url+"/"+flag,json={"enabled":True},headers=self.h).raise_for_status()
        reporter = self.post(url+"/reporter",{}).json()
        self.client.post(reporter["path"],headers={"Authorization":"Bearer "+reporter["token"]},
            json={"battery":22,"screen_on":True,"foreground_app":"com.tencent.mm",
                  "light":"dim","motion":"still","posture":"portrait"}).raise_for_status()
        self.post(url+"/location",{"minutes":15,"latitude":31.223,"longitude":120.451}).raise_for_status()
        snapshot=str(preview())
        for term in ("22%","微信","竖屏","静止","31.22"):
            self.assertIn(term,snapshot)
        for term in (ident,reporter["token"],"不可透露","31.223"):
            self.assertNotIn(term,snapshot)
        self.assertEqual(preview(second),[])
        group = self.post("/emoi/v2/conversations", {"members":[person,other],"title":"群"}).json()["conversation"]["id"]
        self.assertEqual(self.client.get("/emoi/v2/conversations/"+group+"/daily-context",headers=self.h).status_code,403)
        self.permit(person,"location",False,1)
        self.assertNotIn("31.22",str(preview()))
        self.client.put(url+"/activity",headers=self.h,json={"enabled":False}).raise_for_status()
        self.assertNotIn("静止",str(preview()))
        self.client.put(url+"/app-activity",headers=self.h,json={"enabled":False}).raise_for_status()
        self.assertNotIn("微信",str(preview()))
        with connect(self.path) as db:
            self.assertEqual(emoi_reality.shared_context(db,person,now=int(time.time())+151),[])
        self.permit(person,"presence",False,1)
        self.assertEqual(preview(),[])

    def test_note_and_room_projection(self):
        person, base = self.person("甲")
        notes="/emoi/workspace/family/notes"
        note={"id":str(uuid4()),"title":"刚到家","detail":"准备做饭"}
        self.assertTrue(self.post(notes,note).json()["created"])
        self.assertFalse(self.post(notes,note).json()["created"])
        self.assertEqual(self.post(notes,{**note,"title":"不同内容"}).status_code,409)
        self.assertEqual(self.client.get(base+"/daily-context",headers=self.h).json()["family"],[])
        self.client.put(base+"/family-context",headers=self.h,json={"enabled":True}).raise_for_status()
        self.post("/emoi/reality/devices",{"id":str(uuid4()),"label":"手机","battery":38})
        self.permit(person,"presence")
        seen=[]
        async def loop(client,url,*,json,**kw):
            seen.append(json)
            return httpx.Response(200,json={"text":"收到"},request=httpx.Request("POST",url))
        with patch("httpx.AsyncClient.post",new=loop):
            self.post(base+"/messages",{"nonce":uuid4().hex,"text":"现在呢"}).raise_for_status()
            self.assertEqual(seen[-1]["family_context"][0]["title"],note["title"])
            self.assertIn("38%",str(seen[-1]["reality_context"]))
            self.client.delete(notes+"/"+note["id"],headers=self.h).raise_for_status()
            self.permit(person,"presence",False,1)
            self.post(base+"/messages",{"nonce":uuid4().hex,"text":"现在呢"}).raise_for_status()
            self.assertEqual(seen[-1]["family_context"],[])
            self.assertEqual(seen[-1]["reality_context"],[])

    def test_request_model_delivery_and_no_history_replay(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"examples"))
        try:
            import api_loop
        finally:
            sys.path.remove(str(Path(__file__).resolve().parents[1]/"examples"))
        _,base=self.person("甲")
        cid=base.split("/")[-1]
        seen=[]
        async def model(binding,route,messages,sink=None):
            seen.append(messages[0]["content"])
            return "请确认\n[TOY:2]"
        async def loop(client,url,*,json,**kw):
            result=await api_loop.generate_contact_reply(json)
            return httpx.Response(200,json=result,request=httpx.Request("POST",url))
        route=next(r for r in self.app.routes if getattr(r,"name",None)=="reply_events")
        class Request:
            headers=httpx.Headers(self.h)
            async def is_disconnected(self):return False
        async def exercise():
            import json
            response=await route.endpoint(cid,Request())
            it=response.body_iterator
            key=json.loads((await anext(it))[6:])["device_stream"]
            body={"nonce":uuid4().hex,"text":"请提出预设","device_request":
                {"profile":"sosexy","stream":key,"request":"unique","epoch":"v1"}}
            await asyncio.to_thread(self.post,base+"/messages",body)
            event=json.loads((await asyncio.wait_for(anext(it),2))[6:])["device"]
            self.assertEqual((event["command"],event["request"]),("2","unique"))
            self.assertIn("SOSEXY",seen[-1])
            await it.aclose()
            await asyncio.to_thread(self.post,base+"/messages",{**body,"nonce":uuid4().hex})
            self.assertNotIn("SOSEXY",seen[-1])
            history=self.client.get(base+"/messages",headers=self.h).text
            self.assertNotIn("TOY",history)
            self.assertNotIn("device_command",history)
        with patch.object(api_loop,"contact_model",return_value=({}, {}, False, False)), \
             patch.object(api_loop,"contact_model_text",side_effect=model),patch("httpx.AsyncClient.post",new=loop):
            asyncio.run(exercise())

    def test_chatroom_local_order_and_second_context(self):
        first, _ = self.person("松枝")
        second, _ = self.person("晨光")
        group = self.post("/emoi/v2/conversations", {"members":[first,second],"title":"家"}).json()["conversation"]["id"]
        requests=[]
        async def loop(client,url,*,json,**kw):
            requests.append(json)
            return httpx.Response(200,json={"text":"第一位成员的回复"},request=httpx.Request("POST",url))
        with patch("httpx.AsyncClient.post",new=loop):
            self.post("/emoi/v2/conversations/"+group+"/messages",{"nonce":uuid4().hex,
                      "text":"晨光先说，再请松枝聊聊"}).raise_for_status()
        self.assertEqual([r["name"] for r in requests],["晨光","松枝"])
        self.assertEqual(requests[1]["history"][-1]["text"],"第一位成员的回复")

    def test_commands_and_stream_isolation(self):
        self.assertEqual(emoi_whisper.extract("[TOY:3][TOY:STOP]","sosexy"),"STOP")
        self.assertEqual(emoi_whisper.extract("[ANKNI:LOOP:2000,2]","ankni"),"LOOP:2000,2")
        self.assertEqual(emoi_whisper.extract("[SVAKOM:LOOP:1,2,3,4,5]","svakom"),"LOOP:1,2,3,4,5")
        for raw in ("[ANKNI:LOOP:50,9]", "[TOY:1]", "[ANKNI:SET:2,3]", "[ANKNI:LOOP:500,1"):
            self.assertIsNone(emoi_whisper.extract(raw,"ankni"))
            self.assertEqual(without_device_commands("聊天"+raw),"聊天")
        controls=emoi_whisper.LiveControls()
        key=controls.subscribe("a")
        request=dict(stream=key,request="unique",epoch="e",profile="sosexy")
        controls.arm("b","x",request)
        self.assertIsNone(controls.take("b","x")[1])
        controls.arm("a","x",request)
        _,grant=controls.take("a","x")
        self.assertIsNone(controls.take("a","x")[1])
        controls.arm("a","y",request)
        controls.deliver(key,"x",grant,"2")
        self.assertIsNone(controls.poll(key))
