"""Message v93 regression tests against the real FastAPI application and SQLite."""
import asyncio
import json
import unittest
from uuid import uuid4
from unittest.mock import patch

import httpx

from backend.emoi_contacts import connect
import test_emoi_contacts_v2 as fixtures


class MessageTests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post
    create = fixtures.ContactIsolationTests.create

    def test_edit_history_upgrade_then_hide_preserves_identity_and_bytes(self):
        person = self.create("历史")
        other = self.create("另一会话")
        base = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
        alt = f"/emoi/v2/conversations/{other['conversation_id']}/messages"
        row = self.post(base, {"text": "第一稿", "nonce": uuid4().hex}).json()["message"]
        url = f"{base}/{row['id']}"
        for rev, text in enumerate(("第二稿", "第三稿")):
            update = self.client.patch(url + "/content", json={"revision": rev, "text": text}, headers=self.h)
            self.assertEqual(update.status_code, 200, update.text)
        with connect(self.path) as db:
            db.execute("DROP TABLE emoi_message_versions")
        self.runtime["init"]()
        self.runtime["init"]()
        recovered = self.client.get(url + "/versions", headers=self.h).json()["versions"]
        self.assertEqual([r["text"] for r in recovered], ["第一稿", "第三稿"])
        self.client.patch(url + "/content", json={"revision": 2, "text": "第四稿"}, headers=self.h)
        after = self.client.get(url + "/versions", headers=self.h).json()["versions"]
        self.assertEqual([(r["revision"], r["text"]) for r in after], [(0,"第一稿"),(2,"第三稿"),(3,"第四稿")])
        self.post(base, {"text": "引用示例", "nonce": uuid4().hex, "quote_id": row["id"]})
        self.assertEqual(self.client.delete(f"{alt}/{row['id']}", headers=self.h).status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 401)
        hidden = self.client.delete(url, headers=self.h).json()["message"]
        self.assertEqual(hidden, self.client.delete(url, headers=self.h).json()["message"])
        self.assertEqual((hidden["id"], hidden["created_at"], hidden["delivery"]), (row["id"],row["created_at"],"deleted"))
        hits = self.client.get("/emoi/v2/message-search?q=第四稿", headers=self.h).json()
        self.assertEqual(hits["matches"], [])
        page = self.client.get(base, headers=self.h).json()
        self.assertEqual(page["messages"][-1]["quote"]["text"],"原消息已隐藏")
        with connect(self.path) as db:
            old = db.execute("SELECT text, created_at FROM emoi_v2_messages WHERE id=?", (row["id"],)).fetchone()
            self.assertEqual(tuple(old), ("第一稿", row["created_at"]))

    def test_long_voice_is_segmented_in_order_and_cached(self):
        person = self.post("/emoi/v2/contacts", {"name": "甲", "model_route":"gpt",
                 "profile": {"voice_connection": "bound-voice"}}).json()
        supplied = []
        self.creative_media["voice"] = lambda voice, text: supplied.append((voice,text)) or b"fixture"
        answer = "一"*580+"。" + "二"*580+"。" + "三"*120
        async def fake_reply(client, url, *, json, **kwargs):
            return httpx.Response(200, json={"text":answer}, request=httpx.Request("POST",url))
        route = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
        with patch("httpx.AsyncClient.post", new=fake_reply):
            self.post(route, {"text":"长文本","nonce":uuid4().hex})
        reply = self.client.get(route,headers=self.h).json()["messages"][-1]
        endpoint = f"{route}/{reply['id']}/speech"
        response = self.post(endpoint,{})
        self.assertEqual(response.status_code,200,response.text)
        segments = response.json()["speech"]["segments"]
        self.assertEqual("".join(part["transcript"] for part in segments),answer)
        self.assertGreater(len(segments),1)
        self.assertEqual(response.json(),self.post(endpoint,{}).json())
        self.assertEqual([item[0] for item in supplied],["bound-voice"]*len(segments))

    def test_group_quote_scope_and_revocable_archive_read_access(self):
        people = [self.post("/emoi/v2/contacts", {"name":name, "model_route":model}).json()["contact"]
                  for name,model in (("甲","gpt"),("乙","claude"))]
        first, second = (person["id"] for person in people)
        group = self.post("/emoi/v2/conversations", {"title":"三人", "members":[first,second],
                      "profile":{"ob_server":"shared", "group_ob_read_members":[second]}}).json()["conversation"]
        base = f"/emoi/v2/conversations/{group['id']}"
        calls = []
        recalls = []
        async def fake(client, url, *, json, **kwargs):
            if url.endswith("group-recall"):
                recalls.append(json["conversation_id"])
                value = {"status":"read","rows":[{"text":"共享例句"}]}
            else:
                calls.append(json)
                value = {"text":"一条群聊答复", "quote_key":"1"}
            return httpx.Response(200, json=value, request=httpx.Request("POST",url))
        with patch("httpx.AsyncClient.post",new=fake):
            self.post(base+"/messages", {"text":"请引用群内原话", "nonce":uuid4().hex})
            self.assertEqual([call["group"]["archive"] for call in calls], [[],[{"text":"共享例句"}]])
            guard = self.client.patch(base,headers=self.h,json={"profile":{"group_ob_read_members":[]}})
            self.assertEqual(guard.status_code,200,guard.text)
            calls.clear()
            self.post(base+"/messages", {"text":"撤销后再问", "nonce":uuid4().hex})
            self.assertTrue(all(not call["group"]["archive"] for call in calls))
        self.assertEqual(recalls,[group["id"]])
        rows=self.client.get(base+"/messages",headers=self.h).json()["messages"]
        self.assertEqual(rows[1]["quote"]["id"],rows[0]["id"])

    def test_real_ndjson_deltas_are_filtered_and_saved_once_when_stopped(self):
        self.contact_options["CONTACT_STREAMS"] = True
        async def exercise():
            person=self.post("/emoi/v2/contacts", {"name":"甲","model_route":"gpt"}).json()
            base=f"/emoi/v2/conversations/{person['conversation_id']}"
            preview_seen=asyncio.Event()
            release=asyncio.Event()
            port_auth=self.h["Authorization"]
            class Chunks(httpx.AsyncByteStream):
                async def __aiter__(self):
                    yield b'{"text":"valid streamed words [TOY:9]"}\n'
                    preview_seen.set()
                    await release.wait()
                    yield b'{"result":{"text":"full reply"}}\n'
            async def provider(request):
                self.assertEqual(request.headers["Accept"],"application/x-ndjson")
                self.assertEqual(request.headers["Authorization"],port_auth)
                return httpx.Response(200,headers={"Content-Type":"application/x-ndjson"},stream=Chunks())
            original=httpx.AsyncClient
            async with original(transport=httpx.ASGITransport(app=self.app),base_url="http://test",
                                headers=self.h) as api:
                with patch("backend.emoi_contacts.httpx.AsyncClient",
                           side_effect=lambda **kwargs: original(transport=httpx.MockTransport(provider),**kwargs)):
                    sending=asyncio.create_task(api.post(base+"/messages",json={"text":"请回答","nonce":uuid4().hex}))
                    try:
                        await asyncio.wait_for(preview_seen.wait(),2)
                        stop=await api.post(base+"/reply-control",json={"action":"stop"})
                        self.assertEqual(stop.status_code,200)
                        await sending
                    finally:
                        release.set()
                        await asyncio.gather(sending,return_exceptions=True)
            rows=self.client.get(base+"/messages",headers=self.h).json()["messages"]
            self.assertEqual([(row["delivery"],row["text"]) for row in rows],
                             [("stopped","请回答"),("interrupted_reply","valid streamed words")])
        asyncio.run(exercise())


    def test_hiding_media_leaves_the_saved_original_and_source_id(self):
        person = self.create("附件")
        endpoint = f"/emoi/v2/conversations/{person['conversation_id']}"
        stored = "att-" + uuid4().hex[:14] + ".png"
        (self.uploads / stored).write_bytes(b"original fixture")
        response = self.post(endpoint + "/messages", {"nonce":uuid4().hex,"attachment":{"kind":"image","id":stored}})
        self.assertEqual(response.status_code,200,response.text)
        original = response.json()["message"]
        hidden = self.client.delete(endpoint + "/messages/" + original["id"],headers=self.h).json()["message"]
        self.assertIsNone(hidden["attachment"])
        self.assertEqual(self.client.get(endpoint + "/media",headers=self.h).json()["items"],[])
        with connect(self.path) as db:
            row=db.execute("SELECT id,created_at,attachment FROM emoi_v2_messages WHERE id=?",(original["id"],)).fetchone()
        self.assertEqual(row["created_at"],original["created_at"])
        self.assertEqual(json.loads(row["attachment"])["url"],"/uploads/"+stored)
        self.assertEqual((self.uploads/stored).read_bytes(),b"original fixture")

    def test_loop_stream_sends_partial_text_and_finalizes_without_device_command(self):
        import sys
        from pathlib import Path
        examples = Path(__file__).resolve().parents[1] / "examples"
        sys.path.insert(0,str(examples))
        try:
            import api_loop
        finally:
            sys.path.remove(str(examples))
        async def exercise():
            async def mocked(binding, model, messages, sink=None):
                if sink:
                    await sink("正文")
                    await sink("[TO")
                    await sink("Y:9]最后一句")
                return "正文[TOY:9]最后一句"
            payload={"route":"gpt","name":"甲","history":[{"author":"human","text":"测试"}]}
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api_loop.app),
                                         base_url="http://loop") as client:
                with patch.object(api_loop,"RELAY_SECRET","loop-fixture"), \
                     patch.object(api_loop,"contact_model",return_value=({}, {}, False, False)), \
                     patch.object(api_loop,"contact_model_text",side_effect=mocked):
                    denied=await client.post("/loop/contact-reply",json=payload,headers={"Accept":"application/x-ndjson"})
                    self.assertEqual(denied.status_code,401)
                    response=await client.post("/loop/contact-reply",json=payload,
                        headers={"Accept":"application/x-ndjson","Authorization":"Bearer loop-fixture"})
                    self.assertEqual(response.status_code,200,response.text)
                    events=[json.loads(line) for line in response.text.splitlines()]
                    self.assertEqual(events[0],{"text":"正文"})
                    self.assertEqual(events[-1]["result"]["text"],"正文最后一句")
                    self.assertNotIn("TOY",response.text)
        asyncio.run(exercise())
