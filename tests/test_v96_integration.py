"""Owner-authorized integration paths added in v96."""
import asyncio
import base64
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from backend.emoi_contact_media import register as register_media
import test_emoi_contacts_v2 as fixtures


class V96Tests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def contact(self):
        response = self.post("/emoi/v2/contacts", {"name":"读者", "model_route":"gpt",
            "profile":{"worldbook":"雨夜\n专属灯光资料"}})
        self.assertEqual(response.status_code, 200)
        return response.json()["contact"]["id"]

    def permission(self, contact, feature, op, effect):
        response = self.client.put(f"/emoi/v2/contacts/{contact}/capabilities/{feature}/{op}",
                                   json={"effect":effect,"revision":0}, headers=self.h)
        self.assertEqual(response.status_code, 200, response.text)

    def test_workspace_receipt_matches_sent_prompt_and_deny_strips_named_and_inline(self):
        contact = self.contact()
        worldbooks = "/emoi/v2/worldbooks"
        book = self.post(worldbooks, {"name":"常驻设定", "is_global":True, "enabled":True,
            "entries":[{"text":"全局创作约定", "always":True, "keys":"", "enabled":True}]})
        self.assertEqual(book.status_code, 200, book.text)
        self.assertEqual(self.post("/emoi/workspace/ingredients/import", {"text":"番茄 2 个"}).status_code, 200)
        prompts = []

        async def reply(client, url, *, json, **kwargs):
            prompts.append(json["messages"][0]["content"])
            return httpx.Response(200, json={"text":"番茄炒蛋\n五分钟完成"}, request=httpx.Request("POST",url))

        args = {"day":"2026-12-12","slot":"lunch","contact_ids":[contact],"prompt":"雨夜的菜"}
        with patch("httpx.AsyncClient.post", new=reply):
            result = self.post("/emoi/workspace/kitchen/proposals", args)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["results"][0]["item"]["title"], "番茄炒蛋")
            self.permission(contact, "worldbook", "read", "deny")
            self.post("/emoi/workspace/kitchen/proposals", args)
        receipts = self.client.get(worldbooks+"/receipts", headers=self.h,
                                   params={"contact_id":contact}).json()["receipts"]
        self.assertEqual([(item["purpose"], bool(item["section"])) for item in receipts], [("meal",False),("meal",True)])
        self.assertIn(receipts[1]["section"], prompts[0])
        for marker in ("全局创作约定","专属灯光资料"):
            self.assertIn(marker, prompts[0])
            self.assertNotIn(marker, prompts[1])

    def test_guest_rotation_preserves_transcript_and_guest_never_receives_worldbook(self):
        contact = self.contact()
        invites = "/emoi/guestbook/invites"
        visit = "/emoi/guestbook/visit"
        original = self.post(invites, {"alias":"访客","ai_contact":contact}).json()
        path = f"{invites}/{original['id']}"
        old_header = {"Authorization":"Bearer "+original["secret"]}
        self.assertEqual(self.client.post(path+"/rotate", headers=old_header).status_code, 401)
        self.assertEqual(self.client.post(visit, headers=old_header,
                                         json={"text":"前一条留言","request_id":str(uuid4())}).status_code, 200)
        new = self.post(path+"/rotate", {}).json()
        headers = {"Authorization":"Bearer "+new["secret"]}
        self.assertEqual(new["id"],original["id"])
        self.assertEqual(new["expires_at"],original["expires_at"])
        self.assertNotEqual(new["secret"],original["secret"])
        self.assertEqual(self.client.get(visit, headers=old_header).status_code, 401)
        self.assertEqual(self.client.get(visit, headers=headers).json()["notes"][0]["text"], "前一条留言")
        prompts = []

        async def reply(client, url, *, json, **kwargs):
            prompts.append(json["messages"])
            return httpx.Response(200, json={"text":"欢迎来访"},request=httpx.Request("POST",url))

        with patch("httpx.AsyncClient.post", new=reply):
            answer=self.client.post(visit+"/talk", headers=headers,
                                    json={"text":"雨夜来访","request_id":str(uuid4())}).json()
            self.assertEqual(answer["reply"]["text"], "欢迎来访")
            self.permission(contact,"guest","send","deny")
            denied=self.client.post(visit+"/talk", headers=headers,
                                    json={"text":"再问一句","request_id":str(uuid4())})
            self.assertEqual(denied.status_code,403)
        self.assertEqual(len(prompts),1)
        self.assertNotIn("专属灯光资料",str(prompts[0]))

    def test_owner_moment_search_pages_and_removes_comment_safely(self):
        route = "/emoi/v2/moments"
        posts = [self.post(route, {"id":str(uuid4()), "text":text, "audience":[]}).json()["post"]
                 for text in ("周六散步", "周日读书", "周一清单")]
        self.assertEqual(self.client.get(route, params={"q":"周"}).status_code,401)
        first = self.client.get(route, headers=self.h, params={"q":"周","limit":1}).json()
        next_page = self.client.get(route, headers=self.h, params={"q":"周","before":first["older"]}).json()
        self.assertEqual(len(first["posts"]),1)
        self.assertEqual({row["id"] for row in first["posts"]+next_page["posts"]},{row["id"] for row in posts})
        mid = posts[0]["id"]
        owner_comment = {"text":"原评论","id":str(uuid4())}
        self.assertEqual(self.post(f"{route}/{mid}/comments", owner_comment).status_code,200)
        reply = {"text":"回复","id":str(uuid4()),"reply_to":owner_comment["id"]}
        self.assertEqual(self.post(f"{route}/{mid}/comments",reply).status_code,200)
        other_route=f"{route}/{posts[1]['id']}/comments/{owner_comment['id']}"
        self.assertEqual(self.client.delete(other_route, headers=self.h).status_code,200)
        owner_route=f"{route}/{mid}/comments/{owner_comment['id']}"
        after=self.client.delete(owner_route,headers=self.h).json()["my_comments"]
        self.assertEqual([(row["id"],row["reply_to"]) for row in after],[(reply["id"],None)])
        self.client.delete(f"{route}/{mid}",headers=self.h)
        self.assertEqual(self.client.get(route,headers=self.h,params={"q":"周六"}).json()["posts"],[])

    def test_gemini_image_uses_official_protocol_and_persists_original(self):
        runtime = register_media(self.app, self.contact_options)
        runtime["init"]()
        settings = {"provider":"images","image_protocol":"gemini","name":"Gemini","key":"fixture-key",
                    "base_url":"https://generativelanguage.googleapis.com/v1beta","model":"fixture-image"}
        bad = self.post("/emoi/v2/media-connections", {**settings, "base_url":"https://wrong.test/v1beta"})
        self.assertEqual(bad.status_code, 422)
        configured = self.post("/emoi/v2/media-connections", settings).json()["connections"][0]
        self.assertNotIn("key", configured)
        ref = self.save_fixture_upload(b"picture", "ref.png", "image/png")["url"].rsplit("/",1)[-1]
        options={"size":"1536x1024","quality":"hd"}
        encoded = base64.b64encode(b"\x89PNG\r\n\x1a\nprovider-original").decode()
        seen = []

        def provider(request):
            seen.append(request)
            return httpx.Response(200, json={"steps":[{"type":"model_output",
                        "content":[{"type":"image","data":encoded}]}]})

        real = httpx.AsyncClient
        with patch("httpx.AsyncClient", side_effect=lambda **kw: real(transport=httpx.MockTransport(provider), **kw)):
            saved = asyncio.run(runtime["image"](configured["id"], "风景", {"name":ref}, options=options))
        result = (self.uploads / saved["url"].rsplit("/",1)[-1]).read_bytes()
        self.assertEqual(result, base64.b64decode(encoded))
        request, = seen
        self.assertEqual(str(request.url), settings["base_url"]+"/interactions")
        self.assertEqual(request.headers["x-goog-api-key"],"fixture-key")
        body = json.loads(request.content)
        self.assertEqual(body["response_format"], {"type":"image","aspect_ratio":"3:2","image_size":"2K"})
        self.assertFalse(body["store"])
        self.assertEqual(base64.b64decode(body["input"][1]["data"]),b"picture")
        job = {"id":str(uuid4()),"connection":configured["id"],"prompt":"风景","references":[ref],"quality":"4k"}
        self.assertEqual(self.post("/emoi/v2/image-studio/jobs",job).status_code,202)
        self.assertEqual(self.post("/emoi/v2/image-studio/jobs",{**job,"id":str(uuid4()),"size":"1792x1024"}).status_code,422)

    def test_health_is_private_by_default_and_summary_revalidates_metric_permissions(self):
        contact = self.contact()
        root="/emoi/workspace/health"
        day="2026-12-09"
        weight=f"{root}/manual/{day}/weight"
        self.assertEqual(self.client.get(root).status_code,401)
        self.assertEqual(self.client.put(weight,headers=self.h,json={"value":61.5,"revision":0}).status_code,200)
        self.assertEqual(self.client.put(weight,headers=self.h,json={"value":60.2,"revision":0}).status_code,409)
        self.assertEqual(self.client.put(f"{root}/manual/{day}/cycle",headers=self.h,
                                         json={"value":1,"revision":0}).status_code,200)
        self.assertNotIn("61.5", self.client.get("/emoi/workspace",headers=self.h).text)
        args={"contact_id":contact,"day":day,"metrics":["weight"]}
        self.assertEqual(self.post(root+"/summary",args).status_code,403)
        self.permission(contact,"health","summary","allow")
        self.assertEqual(self.post(root+"/summary",args).status_code,403)
        self.permission(contact,"health","weight","allow")
        seen=[]
        async def reply(client,url,*,json,**kwargs):
            seen.append(json["messages"])
            return httpx.Response(200,json={"text":"手动记录 61.5 kg"},request=httpx.Request("POST",url))
        with patch("httpx.AsyncClient.post",new=reply):
            self.assertEqual(self.post(root+"/summary",args).json()["text"],"手动记录 61.5 kg")
            self.assertEqual(self.post(root+"/summary",{**args,"metrics":["weight","cycle"]}).status_code,403)
        self.assertNotIn("经期",str(seen[0]))
        self.assertEqual(self.client.delete(weight,headers=self.h,params={"revision":1}).status_code,200)

    def test_band_upload_requires_separate_credential_and_is_idempotent(self):
        from time import time
        target="/emoi/health/mi-band/daily-batch"
        stamp=time()-10
        data={"device":"mi_band_7","records":[{"day":"2026-12-09","metric":"steps","value":3412,"observed_at":stamp}]}
        token="fixture-device-secret" * 3
        headers={"Authorization":"Bearer "+token}
        with patch.dict("os.environ",{"EMOI_HEALTH_SYNC_TOKEN":token}):
            self.assertEqual(self.post(target,data).status_code,401)
            self.assertEqual(self.client.post(target,headers=headers,json=data).json(),{"accepted":1})
            self.assertEqual(self.client.post(target,headers=headers,json=data).json(),{"accepted":0})
            data["records"][0].update(value=1,observed_at=stamp-30)
            self.assertEqual(self.client.post(target,headers=headers,json=data).json(),{"accepted":0})
            root="/emoi/workspace/health"
            self.assertEqual(self.client.get(root,headers=headers).status_code,401)
            result=self.client.get(root,headers=self.h,params={"end":"2026-12-09"}).json()
            self.assertIsNotNone(result["device"]["last_sync"])
            self.assertEqual(result["items"][0]["value"],3412)

    def test_research_does_not_create_results_when_blocked_and_keeps_provider_provenance(self):
        endpoint="/emoi/workspace/research/taobao"
        self.assertEqual(self.client.get(endpoint).status_code,401)
        calls=[]
        async def provider(client,url,*,json,**kwargs):
            calls.append(json)
            if len(calls)==1:
                return httpx.Response(503,request=httpx.Request("POST",url))
            return httpx.Response(200,json={"items":[{"id":"123","title":"暖色便签","seller":"店铺",
                "price":"9.90","image":"","detail":"","url":"https://item.taobao.com/item.htm?id=123"}]},
                request=httpx.Request("POST",url))
        self.assertEqual(self.client.put(endpoint+"/saved/123",headers=self.h,json={
            "search_id":"made-up"}).status_code,404)
        with patch("httpx.AsyncClient.post",new=provider):
            self.assertEqual(self.post(endpoint+"/search",{"keyword":"便签"}).status_code,503)
            received=self.post(endpoint+"/search",{"keyword":"纸质便签"}).json()
        self.assertEqual(calls,[{"platform":"taobao","keyword":"便签"},{"platform":"taobao","keyword":"纸质便签"}])
        self.assertEqual(self.client.put(endpoint+"/saved/123",headers=self.h,json={
            "search_id":received["id"],"reason":"放书房","purpose":"随手记"}).status_code,200)
        state=self.client.get(endpoint,headers=self.h).json()
        self.assertEqual([item["status"] for item in state["history"]],["done","blocked"])
        self.assertEqual(state["saved"][0]["data"]["title"],"暖色便签")
        self.assertEqual(self.client.get("/emoi/workspace/research/xiaohongshu",headers=self.h).json()["saved"],[])
        self.assertEqual(self.client.delete(endpoint+"/saved/123",headers=self.h).status_code,200)

    def test_research_payload_strips_unsafe_urls_and_login_tokens(self):
        from backend.home_research import normalize
        item=normalize("taobao", {"products":[{"id":"123","title":"纸质便签",
            "productUrl":"https://item.taobao.com/item.htm?id=123&token=secret",
            "image":"https://alicdn.com.attacker.invalid/photo"}]})[0]
        self.assertEqual(item["url"],"https://item.taobao.com/item.htm?id=123")
        self.assertEqual(item["image"],"")
        note=normalize("xiaohongshu", {"feeds":[{"id":"abc123","xsecToken":"private","noteCard":{
             "displayTitle":"共读心得","user":{"nickname":"读者"}}}]})[0]
        self.assertEqual(note["url"],"https://www.xiaohongshu.com/explore/abc123")
        self.assertNotIn("private",json.dumps(note))

    def test_fund_valuation_uses_sourced_nav_and_permission_for_report(self):
        root="/emoi/workspace/funds"
        contact=self.contact()
        holding={"name":"示例基金","shares":"123.45","cost":"100","dividends":"3.25","revision":0}
        self.assertEqual(self.client.get(root).status_code,401)
        created=self.client.put(root+"/positions/000001",headers=self.h,json=holding).json()["positions"][0]
        self.assertIsNone(created["market_value"])
        self.assertEqual(self.client.put(root+"/positions/000001",headers=self.h,json=holding).status_code,409)
        for day,value in (("2026-12-07","1.1"),("2026-12-08","1.2")):
            url=root+"/nav/000001/"+day
            self.assertEqual(self.client.put(url,headers=self.h,json={"value":value,"source":""}).status_code,422)
            self.assertEqual(self.client.put(url,headers=self.h,json={"value":value,"source":"用户录入的对账单"}).status_code,200)
        item=self.client.get(root,headers=self.h).json()["positions"][0]
        self.assertEqual((item["market_value"],item["profit"],item["percent"]),("148.14","51.39","51.39"))
        self.assertEqual((item["nav_day"],item["nav_source"]),("2026-12-08","用户录入的对账单"))
        self.assertEqual(self.post(root+"/reports",{"contact_id":contact}).status_code,403)
        self.permission(contact,"fund","read","allow")
        async def reply(client,url,*,json,**kwargs):
            self.assertIn("2026-12-08",str(json["messages"]))
            return httpx.Response(200,json={"text":"使用手动净值计算。"},request=httpx.Request("POST",url))
        with patch("httpx.AsyncClient.post",new=reply):
            self.assertEqual(self.post(root+"/reports",{"contact_id":contact}).status_code,200)
        self.assertEqual(self.client.get(root,headers=self.h).json()["reports"][0]["text"],"使用手动净值计算。")

    def test_wish_progress_and_gift_metadata_round_trip_with_existing_ids(self):
        root = "/emoi/workspace"
        wish = {"kind":"wish","scope":"shared","title":"去看星星","content":"","data":{
            "stage":"paused","progress":35,"target_date":"2027-02-28"}}
        self.assertEqual(self.post(root, {**wish,"data":{**wish["data"],"progress":101}}).status_code, 422)
        wish = self.post(root, wish).json()["item"]
        self.assertEqual(wish["data"]["status"], "active")
        self.assertEqual(wish["data"]["progress"], 35)
        gift = self.post(root, {"kind":"gift","scope":"shared","title":"星图","content":"一起看",
            "data":{"gift_date":"2026-12-08","category":"纪念","origin":"手绘","occasion":"相识日",
                    "wish_id":wish["id"]}}).json()["item"]
        data = {**wish["data"],"stage":"accepted","progress":55}
        response = self.client.patch(root+"/"+wish["id"], headers=self.h, json={**wish,"data":data})
        self.assertEqual(response.status_code, 200, response.text)
        items = {item["id"]:item for item in self.client.get(root,headers=self.h).json()["items"]}
        self.assertEqual(items[wish["id"]]["data"], data)
        self.assertEqual(items[gift["id"]]["data"]["occasion"], "相识日")
        self.assertEqual(items[gift["id"]]["data"]["wish_id"], wish["id"])

    def test_ob_reconcile_flags_private_source_changes_without_returning_content(self):
        from backend.emoi_contacts import connect
        contact=self.contact()
        with connect(self.path) as db:
            cid=db.execute("SELECT conversation_id FROM emoi_v2_members WHERE contact_id=?",(contact,)).fetchone()[0]
            db.execute("UPDATE emoi_v2_contacts SET profile=json_set(profile,'$.ob_server','ob-one') WHERE id=?",(contact,))
            for reason in ("edited","deleted","legacy_receipt","current"):
                ident=str(uuid4())
                status={"archive":"saved"}
                if reason!="legacy_receipt":
                    status.update(archive_receipt_at="2026-12-08T00:00:00+00:00",archive_space="ob-one")
                db.execute("""INSERT INTO emoi_v2_messages
                    (id,conversation_id,author,text,nonce,created_at,deleted_at,ob_status)
                    VALUES(?,?,'human','绝不返回原话',?,'2026-12-07',?,?)""",
                    (ident,cid,ident,"2026-12-09" if reason=="deleted" else None,json.dumps(status)))
                if reason=="edited":
                    db.execute("INSERT INTO emoi_message_edits VALUES(?,1,'修订正文','2026-12-09')",(ident,))
        endpoint=f"/emoi/v2/conversations/{cid}/ob-reconcile"
        self.assertEqual(self.client.get(endpoint).status_code,401)
        result=self.client.get(endpoint,headers=self.h).json()
        self.assertEqual({item["reason"] for item in result["items"]},{"edited","deleted","legacy_receipt"})
        self.assertNotIn("绝不返回原话",str(result))
