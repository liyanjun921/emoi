"""Authenticated v94 routes with real SQLite and provider requests to fixtures."""
import asyncio
import base64
import json
import sys
import unittest
from pathlib import Path
from contextlib import asynccontextmanager
from unittest.mock import patch
from uuid import uuid4

import httpx

from backend.emoi_contact_media import register as register_media
from backend.emoi_contacts import connect
import test_emoi_contacts_v2 as fixtures


class FusionTests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def test_worldbook_revision_priority_archive_restore_and_migration(self):
        url = "/emoi/v2/worldbooks"
        data = {"name": "测试书", "is_global": True, "enabled": True, "entries": [
            {"title": "次条", "text": "次条正文", "keys": "关键", "always": False, "enabled": True},
            {"title": "先读", "text": "先读正文", "keys": "", "always": True, "enabled": True, "priority": 30},
        ]}
        original = self.post(url, data).json()["book"]
        item = url + "/" + original["id"]
        self.assertEqual(self.client.get(item + "/versions").status_code, 401)
        updated = self.client.put(item, headers=self.h, json={**data, "name":"改名", "revision":0})
        self.assertEqual(updated.json()["book"]["revision"], 1)
        self.assertEqual(self.client.put(item, headers=self.h, json={**data, "revision":0}).status_code, 409)
        self.assertEqual(self.client.delete(item + "?revision=1", headers=self.h).status_code, 200)
        self.assertEqual(self.client.get(url, headers=self.h).json()["books"], [])
        archived = self.client.get(url + "?archived=true", headers=self.h).json()["books"][0]
        self.assertEqual(archived["revision"], 2)
        restored = self.post(item + "/restore", {"revision":2, "from_revision":0}).json()["book"]
        self.assertEqual((restored["revision"], restored["name"]), (3, original["name"]))
        before = self.client.get(item + "/versions", headers=self.h).json()
        self.runtime["init"]()
        self.assertEqual(self.client.get(item + "/versions", headers=self.h).json(), before)
        from backend.emoi_worldbooks import context
        with connect(self.path) as db:
            self.assertLess(context(db, "关键").index("先读正文"), context(db, "关键").index("次条正文"))
            self.assertNotIn("次条正文", context(db, "离题"))

    def test_worldbook_receipt_records_actual_model_section_and_is_contact_scoped(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        sys.path.insert(0, str(examples))
        try:
            import api_loop
        finally:
            sys.path.remove(str(examples))
        first = self.post("/emoi/v2/contacts", {"name":"甲", "model_route":"gpt",
              "profile":{"worldbook":"灯塔\n旧书正文"}}).json()
        second = self.post("/emoi/v2/contacts", {"name":"乙", "model_route":"claude"}).json()
        book = self.post("/emoi/v2/worldbooks", {"name":"光", "is_global":False, "enabled":True,
              "entries":[{"text":"专属灯塔", "always":True, "keys":"", "enabled":True}]}).json()["book"]
        aid, bid = first["contact"]["id"], second["contact"]["id"]
        self.client.patch("/emoi/v2/contacts/"+aid, headers=self.h, json={"profile":{"worldbook_ids":[book["id"]]}})
        calls = []
        async def model(binding, route, messages, sink=None):
            calls.append(messages[0]["content"])
            return "模型答复"
        async def loop_request(client, url, *, json, **kwargs):
            receipt = await api_loop.generate_contact_reply(json)
            return httpx.Response(200, json=receipt, request=httpx.Request("POST", url))
        with patch.object(api_loop,"contact_model",return_value=({}, {}, False, False)), \
             patch.object(api_loop,"contact_model_text",side_effect=model), \
             patch("httpx.AsyncClient.post",new=loop_request):
            for room in (first, second):
                response=self.post(f"/emoi/v2/conversations/{room['conversation_id']}/messages",
                                   {"text":"灯塔", "nonce":uuid4().hex})
                self.assertEqual(response.status_code,200,response.text)
                if room is first:
                    message=response.json()["message"]["id"]
        receipts="/emoi/v2/worldbooks/receipts"
        trace=self.client.get(receipts,headers=self.h,params={"contact_id":aid}).json()["receipts"][0]
        self.assertEqual(trace["turn_id"],message)
        self.assertIn(trace["section"],calls[0])
        self.assertIn("旧书正文",trace["section"])
        self.assertIn("专属灯塔",trace["section"])
        named = next(item for item in trace["decision"]["entries"] if item.get("book_id") == book["id"])
        self.assertEqual((named["entry"], named["revision"], named["reason"]), (1, 0, "injected"))
        self.assertNotIn("专属灯塔",calls[1])
        other_receipts=self.client.get(receipts,headers=self.h,params={"contact_id":bid}).json()["receipts"]
        self.assertEqual([receipt["section"] for receipt in other_receipts],[""])

    def test_worldbook_preview_respects_versions_exclusions_and_contact_permission(self):
        person = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()["contact"]
        book = {
            "name": "原书", "enabled": True, "is_global": True,
            "entries": [
                {"title": "日常", "text": "注入正文", "keys": "", "enabled": True, "always": True},
                {"title": "节日", "text": "排除正文", "keys": "节日", "enabled": True, "always": False},
                {"title": "旧稿", "text": "停用正文", "keys": "", "enabled": False, "always": True},
            ],
        }
        url = "/emoi/v2/worldbooks"
        created = self.post(url, book).json()["book"]
        ident = created["id"]
        edited = self.client.put(url + "/" + ident, headers=self.h,
                                 json={**book, "name": "新书", "revision": 0})
        self.assertEqual(edited.status_code, 200)
        request = {"contact_id": person["id"], "text": "早餐"}
        preview = url + "/preview"
        self.assertEqual(self.client.post(preview, json=request).status_code, 401)
        result = self.post(preview, request).json()
        self.assertIn("注入正文", result["section"])
        self.assertNotIn("排除正文", str(result))
        self.assertNotIn("停用正文", str(result))
        self.assertEqual([(item["entry"], item["revision"], item["reason"]) for item in result["decision"]["entries"]],
                         [(1, 1, "injected"), (2, 1, "keyword_miss"), (3, 1, "disabled")])
        endpoint = f'/emoi/v2/contacts/{person["id"]}/capabilities/worldbook/read'
        self.assertEqual(self.client.put(endpoint, headers=self.h, json={"effect": "deny", "revision": 0}).status_code, 200)
        denied = self.post(preview, request).json()
        self.assertEqual(denied, {"section": "", "decision": {"allowed": False, "entries": []}})

    def test_rewrite_records_exact_keyword_triggered_prompt_and_does_not_publish_draft(self):
        target = self.post("/emoi/v2/contacts", {"name":"甲", "model_route":"gpt",
                    "profile":{"worldbook":"雨天\n旧式雨天设定"}}).json()
        ident, cid = target["contact"]["id"], target["conversation_id"]
        book = self.post("/emoi/v2/worldbooks", {"name":"雾海", "is_global":False, "enabled":True,
            "entries":[{"text":"角色专属雨天设定", "keys":"雨天", "always":False, "enabled":True}]}).json()["book"]
        self.client.patch("/emoi/v2/contacts/"+ident, headers=self.h, json={"profile":{"worldbook_ids":[book["id"]]}})
        url = f"/emoi/v2/conversations/{cid}/messages"
        model_inputs = []

        async def model(client, endpoint, *, json, **kwargs):
            if endpoint.endswith("/loop/living-generate"):
                model_inputs.append(json["messages"][0]["content"])
                result = {"text":"重写草稿"}
            else:
                result = {"text":"已经发送的回复"}
            return httpx.Response(200, json=result, request=httpx.Request("POST", endpoint))

        with patch("httpx.AsyncClient.post", new=model):
            sent = self.post(url, {"text":"想去散步", "nonce":uuid4().hex})
            self.assertEqual(sent.status_code, 200)
            with connect(self.path) as db:
                message_id = db.execute("""SELECT id FROM emoi_v2_messages
                    WHERE conversation_id=? AND author='contact'""", (cid,)).fetchone()[0]
            rewrite = self.post(f"{url}/{message_id}/regenerate", {"revision":0, "instruction":"加入雨天场景"})
            self.assertEqual(rewrite.status_code, 200, rewrite.text)
            self.assertEqual(rewrite.json()["text"], "重写草稿")
        receipts = self.client.get("/emoi/v2/worldbooks/receipts", headers=self.h,
                                   params={"contact_id":ident}).json()["receipts"]
        receipt = receipts[0]
        self.assertEqual((receipt["purpose"],receipt["turn_id"]), ("rewrite",message_id))
        self.assertIn(receipt["section"], model_inputs[0])
        self.assertIn("角色专属雨天设定", receipt["section"])
        self.assertIn("旧式雨天设定", receipt["section"])
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT text FROM emoi_v2_messages WHERE id=?", (message_id,)).fetchone()[0],
                             "已经发送的回复")

    def test_group_scene_scopes_models_quotes_memories_and_exit(self):
        first, second = [self.post("/emoi/v2/contacts",
            {"name":name,"model_route":route,"profile":{"group_context_in_direct":True}}).json()
            for name,route in [("甲","gpt"),("乙","claude")]]
        a,b=first["contact"]["id"],second["contact"]["id"]
        group=self.post("/emoi/v2/conversations", {"title":"三人", "members":[a,b],
                  "profile":{"ob_server":"test-ob", "group_whisper":True}}).json()["conversation"]
        base=f"/emoi/v2/conversations/{group['id']}"
        mode=base+"/intimacy"
        self.assertEqual(self.client.get(mode).status_code,401)
        self.assertEqual(self.client.get(f"/emoi/v2/conversations/{first['conversation_id']}/intimacy",headers=self.h).json()["state"], "off")
        def action(verb, revision):
            response=self.client.put(mode,headers=self.h,json={"action":verb,"revision":revision})
            self.assertEqual(response.status_code,200,response.text)
            return response.json()
        sent, requests=[] ,[]
        async def loop_request(client,url,*,json,**kwargs):
            if url.endswith("group-recall"):
                return httpx.Response(200,json={"status":"empty"},request=httpx.Request("POST",url))
            requests.append(json)
            result={"text":"角色答复 "+json["name"]}
            if json.get("group_scene"):
                result["whisper"]="禁止送往私聊的标记"
            return httpx.Response(200,json=result,request=httpx.Request("POST",url))
        def send(caption, path=base, **extra):
            r=self.post(path+"/messages",{"text":caption,"nonce":uuid4().hex,**extra})
            self.assertEqual(r.status_code,200,r.text)
            return r.json()["message"]
        with patch("httpx.AsyncClient.post",new=loop_request):
            ordinary=send("普通群原话")
            state=action("enable",0)
            self.assertEqual(state["state"],"armed")
            state=action("draw",state["revision"])
            self.runtime["init"]()
            preview=self.client.get(mode,headers=self.h,params={"preview":True}).json()
            self.assertTrue(preview["card"]["activity"])
            msg=send("隔离测试原话")
            sent=[r for r in requests if r.get("group_scene")]
            self.assertEqual({r["route"] for r in sent},{"gpt","claude"})
            for item in sent:
                self.assertIn(preview["card"]["activity"],item["group_scene"])
                self.assertFalse(item["allow_whisper"])
                self.assertFalse(item["group"]["archive"])
                self.assertNotIn("普通群原话",str(item["history"]))
            self.assertEqual(msg["scene_round"],state["round_id"])
            denied=self.post(base+"/group-history/"+msg["id"]+"/archive",{})
            self.assertEqual(denied.status_code,409)
            with connect(self.path) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM emoi_ob_outbox WHERE message_id=?", (msg["id"],)).fetchone()[0],0)
            rerolled=action("draw",state["revision"])
            self.assertNotEqual(rerolled["round_id"],state["round_id"])
            preview2=self.client.get(mode,headers=self.h,params={"preview":True}).json()
            self.assertNotEqual(preview2["card"],preview["card"])
            self.assertEqual(action("exit",rerolled["revision"])["state"],"off")
            self.assertEqual(self.post(base+"/messages",{"text":"试跨轮引用","nonce":uuid4().hex,"quote_id":msg["id"]}).status_code,404)
            send("恢复普通",quote_id=ordinary["id"])
            send("私聊检查",f"/emoi/v2/conversations/{first['conversation_id']}")
        for item in requests[-3:]:
            self.assertFalse(item.get("group_scene"))
            self.assertNotIn("隔离测试原话",str(item))
            self.assertNotIn("禁止送往私聊的标记",str(item))

    def test_image_studio_retry_real_http_shape_and_idempotent_album_save(self):
        fixture = b"\x89PNG\r\n\x1a\n" + b"fixture-provider-original"
        relay_options={**self.contact_options,"save_upload_bytes":self.save_fixture_upload}
        media_runtime = register_media(self.app, relay_options)
        media_runtime["init"]()
        media=self.post("/emoi/v2/media-connections", {"provider":"images","name":"测试线路",
             "base_url":"https://provider.example/v1","model":"fixture-image","key":"test-image-key",
             "negative_prompt":True}).json()["connections"][0]
        one=self.save_fixture_upload(b"one","one.png","image/png")["url"].rsplit("/",1)[-1]
        two=self.save_fixture_upload(b"two","two.jpg","image/jpeg")["url"].rsplit("/",1)[-1]
        contact=self.post("/emoi/v2/contacts", {"name":"画室角色","profile":{"face_reference":one,
            "image_connection":media["id"]}}).json()["contact"]
        album=self.post("/emoi/v2/albums", {"name":"作品"}).json()["id"]
        base="/emoi/v2/image-studio/jobs"
        seen=[]
        def provider(request):
            seen.append(request)
            if len(seen)==1:
                return httpx.Response(503,json={"error":"test"})
            return httpx.Response(200,json={"data":[{"b64_json":base64.b64encode(fixture).decode()}]})
        real=httpx.AsyncClient

        async def check(client, outcome):
            for _ in range(140):
                row=(await client.get(base)).json()["jobs"][0]
                if row["status"]==outcome:
                    return row
                await asyncio.sleep(.01)
            self.fail(row)

        @asynccontextmanager
        async def worker():
            task = asyncio.create_task(media_runtime["watch"]())
            try:
                yield
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        async def exercise():
            async with real(transport=httpx.ASGITransport(app=self.app),base_url="http://test",headers=self.h) as client:
                body={"id":str(uuid4()),"contact_id":contact["id"],"prompt":"一座房屋","size":"1536x1024",
                      "negative":"阴影","use_anchor":True,"references":[two]}
                denied=await client.get(base,headers={"Authorization":"Bearer incorrect"})
                self.assertEqual(denied.status_code,401)
                with patch("httpx.AsyncClient",side_effect=lambda **kwargs:real(transport=httpx.MockTransport(provider),**kwargs)):
                    async with worker():
                        sent=await client.post(base,json=body)
                        self.assertEqual(sent.status_code,202,sent.text)
                        self.assertEqual((await client.post(base,json=body)).status_code,200)
                        self.assertEqual((await client.post(base,json={**body,"prompt":"不同"})).status_code,409)
                        failed=await check(client,"failed")
                        self.assertIn("503",failed["error"])
                        r=await client.post(base+"/"+body["id"]+"/retry",json={"attempts":failed["attempts"]})
                        self.assertEqual(r.status_code,202,r.text)
                        done=await check(client,"done")
                params=done["parameters"]
                self.assertEqual(params["model"],"fixture-image")
                self.assertNotIn("route_base",params)
                self.assertEqual(len(params["references"]),2)
                self.assertEqual(len(seen),2)
                self.assertTrue(all(r.url.path=="/v1/images/edits" for r in seen))
                self.assertIn(b'name="negative_prompt"',seen[-1].content)
                self.assertIn(b'1536x1024',seen[-1].content)
                self.assertEqual(seen[-1].content.count(b'name="image[]"'),2)
                saved=[]
                for _ in range(2):
                    result=await client.post(base+"/"+body["id"]+"/album",json={"album_id":album})
                    self.assertEqual(result.status_code,200,result.text)
                    saved.append(result.json()["id"])
                self.assertEqual(*saved)
                self.assertEqual((self.uploads/done["attachment"]["url"].rsplit("/",1)[-1]).read_bytes(),fixture)
                self.assertEqual((await client.get(base,params={"contact_id":contact["id"]})).json()["jobs"],[done])

        asyncio.run(exercise())

    def test_moments_multiple_images_revocable_audience_reply_and_soft_delete(self):
        base="/emoi/v2/moments"
        first, second = [self.post("/emoi/v2/contacts",{"name":name,"model_route":"gpt"}).json()["contact"]["id"]
                         for name in ("甲","乙")]
        with connect(self.path) as db:
            for who in (first,second):
                db.execute("""
                    INSERT INTO emoi_message_rules(contact_id,settings,saved,next_moment) VALUES(?,?,0,0)
                """, (who,json.dumps({"reactions":True,"like_chance":100,"comment_chance":100})))
        stored=[self.save_fixture_upload(b"original",filename,"image/png")["url"].rsplit("/",1)[-1]
                for filename in ("a.png","b.png")]
        ident=str(uuid4())
        payload={"id":ident,"text":"照片日记","photo_ids":stored,"audience":[first]}
        post=self.post(base,payload).json()["post"]
        self.assertEqual(post["audience"],[first])
        self.assertEqual(len(post["attachment"]["items"]),2)
        self.assertEqual(self.post(base,payload).json()["post"],post)
        self.assertEqual(self.post(base,{**payload,"audience":[]}).status_code,409)
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT contact_id FROM emoi_moment_reactions").fetchone()[0],first)
            db.execute("UPDATE emoi_moment_reactions SET done=1,comment='第一条' WHERE moment_id=?",(ident,))
        member_comment={"id":str(uuid4()),"text":"收到","reply_to":"ai:"+first}
        reply=self.post(base+"/"+ident+"/comments",member_comment).json()["my_comments"][0]
        self.assertEqual(reply["reply_to"],"ai:"+first)
        self.assertEqual(self.post(base+"/"+ident+"/comments",{**member_comment,"id":str(uuid4()),"reply_to":"ai:"+second}).status_code,404)
        target=base+"/"+ident+"/audience"
        self.assertEqual(self.client.patch(target,json={"audience":[]}).status_code,401)
        self.assertEqual(self.client.patch(target,headers=self.h,json={"audience":[second]}).json()["audience"],[second])
        self.assertEqual(self.client.patch(target,headers=self.h,json={"audience":[]}).status_code,200)
        with connect(self.path) as db:
            self.assertEqual([tuple(row) for row in db.execute("SELECT contact_id,done FROM emoi_moment_reactions")],[(first,1)])
        self.assertEqual(self.client.delete(base+"/"+ident,headers=self.h).status_code,200)
        self.assertEqual(self.client.get(base,headers=self.h).json()["posts"],[])
        self.assertEqual(self.post(base+"/"+ident+"/comments",member_comment).status_code,404)
        with connect(self.path) as db:
            self.assertTrue(db.execute("SELECT deleted_at FROM emoi_v2_moments WHERE id=?",(ident,)).fetchone()[0])
        self.assertTrue(all((self.uploads/name).is_file() for name in stored))

    def test_external_lounge_mcp_read_post_and_revoke(self):
        base="/emoi/v2/lounge-friends"
        token="visitor-token-fixture"
        credentials={"name":"外部会客室","url":"https://lounge.invalid/mcp", "token":token}
        self.assertEqual(self.client.get(base).status_code,401)
        with patch("backend.emoi_guest_visits.resolve_public", return_value="93.184.216.34"), patch.dict(
                "os.environ", {"RELAY_SECRET": "fixture-only"}):
            friend=self.post(base,credentials).json()["friend"]
        self.assertNotIn(token,json.dumps(friend))
        url=base+"/"+friend["id"]
        sent={"title":"话题","author_name":"甲","content":"手写留言","request_id":str(uuid4())}
        self.assertEqual(self.post(url+"/start",sent).status_code,403)
        with patch("backend.emoi_guest_visits.resolve_public", return_value="93.184.216.34"):
            patched=self.post(base,{**credentials,"token":"","id":friend["id"],"revision":0,"allow_posts":True})
        self.assertEqual(patched.status_code,200,patched.text)
        methods=[]
        thread=str(uuid4())

        async def upstream(request):
            self.assertEqual(request.headers["Authorization"],"Bearer "+token)
            body=json.loads(await request.aread())
            method=body["method"]
            if "id" not in body:
                return httpx.Response(202)
            if method=="initialize":
                payload={"protocolVersion":body["params"]["protocolVersion"],
                         "capabilities":{"tools":{}},"serverInfo":{"name":"fixture","version":"1"}}
            elif method=="tools/list":
                payload={"tools":[{"name":name,"inputSchema":{"type":"object","properties":{}}}
                          for name in ("get_lounge_info","list_message_threads","read_message_thread","start_message_thread",
                                       "reply_message_thread")]}
            else:
                n=body["params"]["name"]
                args=body["params"]["arguments"]
                methods.append((n,args))
                response={"status":"ok","host_name":"会客室"} if n=="get_lounge_info" else (
                    {"threads":[{"id":thread,"title":"话题"}]} if n=="list_message_threads" else
                    {"id":thread,"title":"话题","posts":[{"author_name":"甲","content":"手写留言"}]})
                payload={"content":[],"structuredContent":response,"isError":False}
            return httpx.Response(200,json={"jsonrpc":"2.0","id":body["id"],"result":payload})
        note = {"thread_id": thread, "author_name": "甲", "content": "回复测试", "request_id": str(uuid4())}
        with patch("backend.emoi_guest_visits.resolve_public", return_value="93.184.216.34"), patch(
                "backend.emoi_guest_visits.PinnedLoungeTransport", return_value=httpx.MockTransport(upstream)), patch.dict(
                "os.environ", {"RELAY_SECRET": "fixture-only"}):
            for op,body in (("probe",{}),("threads",{}),("thread",{"thread_id":thread}),("start",sent),
                            ("start",sent),("reply",note),("reply",note),("thread",{"thread_id":thread})):
                reply=self.post(url+"/"+op,body)
                self.assertEqual(reply.status_code,200,reply.text)
                self.assertEqual(reply.json()["status"],"acknowledged")
            self.assertEqual(self.post(url+"/start",{**sent,"content":"不同"}).status_code,409)
            self.assertEqual(self.client.delete(url,headers=self.h).json(),{"revoked":True})
            self.assertEqual(self.post(url+"/threads",{}).status_code,403)
        self.assertEqual(methods,[("get_lounge_info",{}),("list_message_threads",{}),
                                  ("read_message_thread",{"thread_id":thread}),
                                  ("start_message_thread",sent),("reply_message_thread",note),
                                  ("read_message_thread",{"thread_id":thread})])
        self.assertEqual(len(self.client.get(url+"/history",headers=self.h).json()["visits"]),6)
        with connect(self.path) as db:
            self.assertEqual(tuple(db.execute("SELECT authorization,credential_cipher FROM emoi_lounge_friends").fetchone()), ("", ""))
