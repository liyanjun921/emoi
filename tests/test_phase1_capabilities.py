"""Authorization at actual Message execution paths, with an isolated SQLite store."""
import asyncio
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from backend.emoi_contacts import connect
import test_emoi_contacts_v2 as fixtures


class CapabilityTests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def character(self, name):
        return self.post("/emoi/v2/contacts", {
            "name": name, "model_route": "gpt", "profile": {"proactive_enabled": True}
        }).json()

    def change(self, ident, feature, operation, effect, revision=0, **fields):
        return self.client.put(f"/emoi/v2/contacts/{ident}/capabilities/{feature}/{operation}",
                               headers=self.h, json={"effect":effect,"revision":revision, **fields})

    def test_revoked_contact_permits_other_contact_and_audits_rejection(self):
        first, second = [self.character(name)["contact"]["id"] for name in ("甲", "乙")]
        base = f"/emoi/v2/contacts/{first}/capabilities"
        self.assertEqual(self.client.get(base).status_code, 401)
        self.assertEqual(self.change(first, "contact", "execute", "deny").status_code, 200)
        self.assertEqual(self.change(first, "contact", "execute", "allow").status_code, 409)
        self.assertEqual(self.change(first, "mail", "send", "allow").status_code, 404)
        proactive = {"event_id": uuid4().hex, "text": "主动发起"}
        self.assertEqual(self.post(f"/emoi/v2/contacts/{first}/proactive", proactive).status_code, 403)
        self.assertEqual(self.post(f"/emoi/v2/contacts/{second}/proactive", proactive).status_code, 200)
        events = self.client.get(base + "/audit", headers=self.h).json()["events"]
        self.assertEqual([(r["decision"], r["feature"], r["operation"]) for r in events],
                         [("deny", "contact", "execute"), ("change", "contact", "execute")])
        self.assertNotIn(proactive["text"], json.dumps(events, ensure_ascii=False))
        self.runtime["init"]()
        self.assertEqual(self.client.get(base + "/audit", headers=self.h).json()["events"], events)

    def test_expired_camera_permission_stays_denied_until_changed(self):
        ident = self.character("摄像头角色")["contact"]["id"]
        self.assertEqual(self.change(ident, "camera", "read", "allow", valid_for=60).status_code, 200)
        target = f"/emoi/v2/contacts/{ident}/camera-look"
        with connect(self.path) as db:
            db.execute("UPDATE emoi_contact_capabilities SET expires_at=1 WHERE contact_id=?", (ident,))
        with patch("httpx.AsyncClient.post") as vision:
            result = self.client.post(target, headers={**self.h,"Content-Type":"image/jpeg"},
                                      content=b"\xff\xd8frame\xff\xd9")
            self.assertEqual(result.status_code, 403)
            vision.assert_not_called()
        self.assertEqual(self.change(ident, "camera", "read", "inherit", revision=1).status_code, 200)

    def test_ob_read_and_write_are_independent_and_archive_queue_is_denied(self):
        target = self.character("存档角色")
        ident = target["contact"]["id"]
        cid = target["conversation_id"]
        with connect(self.path) as db:
            db.execute("UPDATE emoi_v2_contacts SET profile=json_set(profile,'$.ob_server','my-ob') WHERE id=?", (ident,))
        self.assertEqual(self.change(ident, "ob", "write", "deny").status_code, 200)
        calls = []

        async def reply(client, url, *, json, **kwargs):
            calls.append(json)
            return httpx.Response(200,json={"text":"回应"},request=httpx.Request("POST",url))

        with patch("httpx.AsyncClient.post", new=reply):
            sent = self.post(f"/emoi/v2/conversations/{cid}/messages", {"text":"原话", "nonce":uuid4().hex})
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertTrue(calls[0]["ob_read"])
        self.assertFalse(calls[0]["ob_write"])
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM emoi_ob_outbox").fetchone()[0], 0)
            archives = db.execute("SELECT json_extract(ob_status,'$.archive') FROM emoi_v2_messages").fetchall()
            self.assertEqual([r[0] for r in archives], ["denied", "denied"])

    def test_call_denial_blocks_owner_shortcut_and_model_invite(self):
        actor = self.character("来电角色")
        ident, cid = actor["contact"]["id"], actor["conversation_id"]
        self.assertEqual(self.change(ident, "voice", "send", "deny").status_code, 200)

        async def reply(client, url, **kwargs):
            return httpx.Response(200,json={"text":"回复", "call":"voice"},request=httpx.Request("POST",url))

        with patch("httpx.AsyncClient.post",new=reply):
            answer = self.post(f"/emoi/v2/conversations/{cid}/messages", {"text":"给我打语音电话", "nonce":uuid4().hex})
        self.assertEqual(answer.status_code, 200)
        self.assertFalse(answer.json().get("call_queued", False))
        inbox = self.client.get("/emoi/v2/call-inbox", headers=self.h)
        self.assertIsNone(inbox.json()["invite"])

    def test_private_ob_review_excludes_deleted_and_rechecks_all_sources_before_archiving(self):
        actor = self.character("回顾角色")
        ident, cid = actor["contact"]["id"], actor["conversation_id"]
        path = f"/emoi/v2/conversations/{cid}/ob-periods"
        params = {"period": "day", "date": "2026-12-03", "zone": "Asia/Shanghai"}
        with connect(self.path) as db:
            db.execute("UPDATE emoi_v2_contacts SET profile=json_set(profile,'$.ob_server','my-ob') WHERE id=?", (ident,))
            first, second, deleted = (str(uuid4()) for _ in range(3))
            db.executemany("""INSERT INTO emoi_v2_messages
                (id,conversation_id,author,text,nonce,created_at,delivery,deleted_at)
                VALUES(?,?,'human',?,?,'2026-12-03T05:00:00Z','delivered',?)""", [
                (first, cid, "引用原话", first, None),
                (second, cid, "未引用但模型可见的原话", second, None),
                (deleted, cid, "删除内容", deleted, "2026-12-03T06:00:00Z"),
            ])
        prompts, writes = [], []

        async def service(client, url, *, json, **kwargs):
            if url.endswith("/loop/living-generate"):
                prompts.append(str(json["messages"]))
                body = {"text": '[{"text":"回顾","refs":[1]}]'}
            else:
                writes.append(json)
                body = {"status":"saved", "bucket":"confirmed"}
            return httpx.Response(200, json=body, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=service):
            draft = self.post(path, params).json()
            self.assertEqual(draft["source_count"], 2)
            self.assertNotIn("删除内容", prompts[0])
            self.assertEqual(draft["items"][0]["sources"][0]["id"], first)
            save = f"{path}/{draft['id']}/save"
            self.assertEqual(self.change(ident, "ob", "write", "deny").status_code, 200)
            self.assertEqual(self.post(save, {}).status_code, 403)
            self.assertEqual(self.change(ident, "ob", "write", "allow", revision=1).status_code, 200)
            with connect(self.path) as db:
                db.execute("INSERT INTO emoi_message_edits VALUES(?,1,'修改后的原话',CURRENT_TIMESTAMP)", (second,))
            self.assertEqual(self.post(save, {}).status_code, 409)
            self.assertEqual(writes, [])
            new = self.post(path, params).json()
            self.assertNotEqual(new["id"], draft["id"])
            self.assertEqual(self.post(f"{path}/{new['id']}/save", {}).json()["status"], "saved")
            self.assertEqual((writes[0]["ob_guard"], writes[0]["contact_id"]), (True, ident))

    def test_group_digest_rechecks_ob_permission_after_model_reply(self):
        actor, other = [self.character(name)["contact"]["id"] for name in ("总结角色", "其他角色")]
        with connect(self.path) as db:
            db.execute("UPDATE emoi_v2_contacts SET profile=json_set(profile,'$.ob_server','my-ob') WHERE id=?", (actor,))
        group = self.post("/emoi/v2/conversations", {"title":"群聊", "members":[actor, other]}).json()["conversation"]["id"]
        path = f"/emoi/v2/conversations/{group}/ob-digest"
        settings = {"enabled": True, "contact_id": actor, "include_private": False}
        self.assertEqual(self.client.put(path, headers=self.h, json=settings).status_code, 200)
        with connect(self.path) as db:
            messages = [(str(uuid4()), f"第{i}条") for i in range(4)]
            db.executemany("""INSERT INTO emoi_v2_messages
                (id,conversation_id,author,text,nonce,created_at,delivery)
                VALUES(?,?,'human',?,?,'2026-01-01T00:00:00Z','delivered')""",
                [(ident, group, line, ident) for ident, line in messages])
        called = []

        async def service(client, url, **kwargs):
            called.append(url)
            self.assertTrue(url.endswith("/loop/living-generate"))
            self.assertEqual(self.change(actor, "ob", "write", "deny").status_code, 200)
            return httpx.Response(200, json={"text": '[{"text":"总结","refs":[1]}]'}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=service):
            asyncio.run(self.runtime["digest_tick"]())
        self.assertEqual(len(called), 1)
        self.assertEqual(self.client.get(path, headers=self.h).json()["status"], "blocked")
        self.assertEqual(self.client.put(path, headers=self.h, json=settings).status_code, 403)

    def test_shared_context_respects_contact_permissions_without_disabling_owner_settings(self):
        allowed, denied = (self.character(name) for name in ("允许的联系人", "拒绝的联系人"))
        for record in (allowed, denied):
            url = f"/emoi/v2/conversations/{record['conversation_id']}/family-context"
            self.assertEqual(self.client.put(url, headers=self.h, json={"enabled": True}).status_code, 200)
        for feature in ("schedule", "family", "kitchen"):
            self.assertEqual(self.change(denied["contact"]["id"], feature, "read", "deny").status_code, 200)
        for url, values in (
            ("schedule/settings", {"share": True}),
            ("kitchen/preferences", {"notes": "不吃香菜", "chat_enabled": True}),
        ):
            self.assertEqual(self.client.put("/emoi/workspace/" + url, headers=self.h,
                                            json={**values, "revision": 0}).status_code, 200)
        calls = {}

        async def model(client, url, *, json, **kwargs):
            calls[json["contact_id"]] = json
            return httpx.Response(200, json={"text": "回复"}, request=httpx.Request("POST", url))

        with patch("backend.home_schedule.upcoming", return_value={"active": ["共读"]}), \
             patch("backend.workspace.family_context",
                   return_value=[{"title":"家庭故事", "detail":"共读", "date":"2026-12-09"}]), \
             patch("backend.home_kitchen.inventory_context", return_value={"ingredients": ["菜"]}), \
             patch("httpx.AsyncClient.post", new=model):
            for record in (allowed, denied):
                url = f"/emoi/v2/conversations/{record['conversation_id']}/messages"
                self.assertEqual(self.post(url, {"text":"今日共读与菜单", "nonce":uuid4().hex}).status_code, 200)

        first, second = (calls[record["contact"]["id"]] for record in (allowed, denied))
        self.assertTrue(first["schedule_context"])
        self.assertTrue(first["family_context"])
        self.assertTrue(first["kitchen_inventory"])
        self.assertIsNone(second["schedule_context"])
        self.assertEqual(second["family_context"], [])
        self.assertIsNone(second["kitchen_inventory"])
        self.assertEqual(second["kitchen_stock"], {})
