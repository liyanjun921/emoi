"""The v2 contact API is a PRIVATE and isolated registry. No fake model delivery."""
import asyncio
import base64
import io
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import AsyncMock, patch
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import httpx
from backend import workspace
from backend.emoi_contacts import connect, register
from backend.emoi_autonomy import DEFAULTS, followup_delay, is_quiet, owner_call_request
from examples.contact_actions import decode, sticker_options
from datetime import datetime, timezone


class MockClock:
    def __init__(self, iso_timestamp):
        self.stamp = datetime.fromisoformat(iso_timestamp).timestamp()

    def time(self):
        return self.stamp

    def advance(self, seconds):
        self.stamp += seconds


class ContactIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = self.path = str(Path(self.tmp.name) / "emoi-v2-test.db")
        self.uploads = Path(self.tmp.name) / "uploads"
        self.uploads.mkdir()
        app = self.app = FastAPI()
        def check_auth(request):
            if request.headers.get("authorization") != "Bearer test-only-owner":
                raise HTTPException(401, "unauthorized")
        def save_upload(data, name, mime):
            stored = "att-" + uuid4().hex[:14] + Path(name).suffix.lower()
            (self.uploads / stored).write_bytes(data)
            return {"url": "/relay/uploads/" + stored}
        self.creative_media = {}
        self.contact_options = {"DB_PATH":path,"UPLOAD_DIR":self.uploads,"check_auth":check_auth,
                                "loop_base_url":lambda:"http://loop.test","RELAY_SECRET":"test-only-owner",
                                "save_upload_bytes":save_upload, "contact_media_runtime": self.creative_media}
        runtime = self.runtime = register(app, self.contact_options)
        runtime["init"]()
        self.save_fixture_upload = save_upload
        living = workspace.register(app, {
            "DB_PATH": path, "check_auth": check_auth, "UPLOAD_DIR": self.uploads, "save_upload_bytes": save_upload,
            "loop_base_url": lambda: "http://loop.test", "RELAY_SECRET": "test-only-owner",
            "contact_media_runtime": self.creative_media,
        })
        living["init"]()
        self.schedule = living["schedule"]
        self.client=TestClient(app)
        self.h={"Authorization":"Bearer test-only-owner"}
    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def post(self,url,payload):
        return self.client.post(url,headers=self.h,json=payload)
    def create(self,name):
        result=self.post("/emoi/v2/contacts",{"id":str(uuid4()),"name":name})
        self.assertEqual(result.status_code,200,result.text)
        return result.json()

    def test_conversation_media_pages_and_saves_photos_to_album_once(self):
        first, second = self.create("甲"), self.create("乙")
        chat = f"/emoi/v2/conversations/{first['conversation_id']}"
        other = f"/emoi/v2/conversations/{second['conversation_id']}"
        uploads = [self.save_fixture_upload(b"fixture", name, mime)["url"].split("/")[-1] for name, mime in
                   [("first.png", "image/png"), ("second.jpg", "image/jpeg"), ("clip.mp4", "video/mp4")]]
        image, second_image, video = [{"kind": kind, "id": ident}
                                      for kind, ident in zip(("image", "image", "video"), uploads)]

        def send(items):
            return self.post(chat + "/messages", {"attachment": {"kind": "collection", "items": items},
                                                  "nonce": uuid4().hex})

        self.assertEqual(send([image, image]).status_code, 422)
        self.assertEqual(send([image, {"kind": "collection", "items": [video]}]).status_code, 422)
        self.assertEqual(self.client.get(chat + "/media").status_code, 401)
        messages = []
        for _ in range(13):
            result = send([image, video])
            self.assertEqual(result.status_code, 200, result.text)
            messages.append(result.json()["message"])
        self.assertEqual(messages[0]["text"], "[附件]")
        self.post(chat + "/messages", {"text": "普通消息", "nonce": uuid4().hex})
        page = self.client.get(chat + "/media", headers=self.h).json()
        self.assertEqual(len(page["items"]), 24)
        self.assertEqual([item["attachment"]["kind"] for item in page["items"][:2]], ["image", "video"])
        self.assertEqual(page["items"][0]["message_id"], messages[-1]["id"])
        params = {"before": page["before"]}
        older = self.client.get(chat + "/media", headers=self.h, params=params).json()
        self.assertEqual([item["message_id"] for item in older["items"]], [messages[0]["id"]] * 2)
        self.assertEqual(older["before"], "")
        self.assertEqual(self.client.get(other + "/media", headers=self.h, params=params).status_code, 404)

        album = self.post("/emoi/v2/albums", {"name": "收藏的聊天照片"}).json()
        photos = f"/emoi/v2/albums/{album['id']}/photos/batch"
        self.assertEqual(self.post(photos, {"ids": [uploads[0], uploads[2]]}).status_code, 422)
        body = {"ids": [image["id"], second_image["id"]], "contact_id": first["contact"]["id"]}
        self.assertEqual(self.post(photos, body).json(), {"created": 2, "already_saved": 0})
        self.assertEqual(self.post(photos, body).json(), {"created": 0, "already_saved": 2})
        rows = self.client.get("/emoi/v2/albums", headers=self.h).json()["photos"]
        self.assertEqual({item["contact_id"] for item in rows}, {body["contact_id"]})

    def test_family_album_organization_share_and_timeline(self):
        root = "/emoi/v2/albums"
        src = self.post(root, {"name": "初始相簿"}).json()["id"]
        dst = self.post(root, {"name": "目的相簿"}).json()["id"]
        picture_ids = [self.save_fixture_upload(b"fixture", name, "image/png")["url"].split("/")[-1]
                       for name in ("one.png", "two.png", "three.png")]
        route = f"{root}/{src}/photos/batch"
        self.assertEqual(self.post(route, {"ids": picture_ids}).json()["created"], 3)
        listing = self.client.get(root, headers=self.h).json()["photos"]
        rows = {item["attachment"]["url"].rsplit("/", 1)[-1]: item for item in listing}
        photo_ids = [rows[key]["id"] for key in picture_ids]
        timeline = "/emoi/workspace/family"
        self.assertEqual(self.client.get(timeline, headers=self.h).json()["items"], [])

        edit = root + "/photos"
        who = self.create("照片联系人")
        edits = {"ids": photo_ids[:2], "album_id": dst, "family": True,
                 "favorite": True, "contact_id": who["contact"]["id"]}
        self.assertEqual(self.client.patch(edit, json=edits).status_code, 401)
        self.assertEqual(self.client.patch(edit, headers=self.h, json={**edits, "family": "false"}).status_code, 422)
        self.assertEqual(self.client.patch(edit, headers=self.h, json={**edits, "ids": [photo_ids[0]] * 2}).status_code, 422)
        self.assertEqual(self.client.patch(edit, headers=self.h, json={**edits, "ids": [photo_ids[0], str(uuid4())]}).status_code, 404)
        result = self.client.patch(edit, headers=self.h, json=edits)
        self.assertEqual(result.json(), {"updated": 2})
        updated = self.client.get(root, headers=self.h).json()["photos"]
        updated = {item["id"]: item for item in updated}
        for ident in photo_ids[:2]:
            self.assertEqual(updated[ident]["album_id"], dst)
            self.assertEqual(updated[ident]["contact_id"], who["contact"]["id"])
            self.assertTrue(updated[ident]["favorite"])
            self.assertTrue(updated[ident]["family_added_at"])
        self.assertIsNone(updated[photo_ids[2]]["family_added_at"])
        events = self.client.get(timeline, headers=self.h).json()["items"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["kind"], "family_album")
        self.assertIn("2 张", events[0]["title"])
        self.assertEqual(events[0]["attachments"], [])
        self.assertNotIn("/uploads/", json.dumps(events))
        self.client.patch(edit, headers=self.h, json=edits).raise_for_status()
        self.assertEqual(self.client.get(timeline, headers=self.h).json()["items"], events)

        chat = f"/emoi/v2/conversations/{who['conversation_id']}/messages"
        body = {"nonce": uuid4().hex, "attachment": {"kind": "album_photos", "ids": photo_ids[:2]}}
        sent = self.post(chat, body).json()["message"]
        self.assertEqual(sent["attachment"]["kind"], "collection")
        self.assertEqual([image["url"] for image in sent["attachment"]["items"]],
                         ["/uploads/" + key for key in picture_ids[:2]])
        self.assertEqual(self.post(chat, body).json()["message"]["id"], sent["id"])

        moments = "/emoi/v2/moments"
        self.assertEqual(self.post(moments, {"id": str(uuid4()), "album_photo_ids": [str(uuid4())]}).status_code, 404)
        self.assertEqual(self.post(moments, {"id": str(uuid4()), "album_photo_ids": photo_ids, "photo_id": picture_ids[0]}).status_code, 422)
        moment_id = str(uuid4())
        posted = self.post(moments, {"id": moment_id, "album_photo_ids": photo_ids[:2]}).json()["post"]
        self.assertEqual(posted["attachment"], sent["attachment"])
        self.assertEqual(posted["text"], "")
        self.client.patch(edit, headers=self.h, json={"ids": photo_ids[:2], "family": False, "contact_id": ""}).raise_for_status()
        self.assertEqual(self.client.get(timeline, headers=self.h).json()["items"], [])
        self.assertEqual(self.client.get(moments, headers=self.h).json()["posts"][0]["attachment"], posted["attachment"])

    def test_batch_photo_move_conflict_rolls_back_all_selected_changes(self):
        root = "/emoi/v2/albums"
        src = self.post(root, {"name": "初始相簿"}).json()["id"]
        dst = self.post(root, {"name": "有重复的相簿"}).json()["id"]
        one, two = [self.save_fixture_upload(b"fixture", name, "image/png")["url"].split("/")[-1]
                    for name in ("one.png", "two.png")]
        self.post(f"{root}/{src}/photos/batch", {"ids": [one, two]}).raise_for_status()
        self.post(f"{root}/{dst}/photos/batch", {"ids": [two]}).raise_for_status()
        listing = self.client.get(root, headers=self.h).json()["photos"]
        originals = {item["attachment"]["url"].rsplit("/", 1)[-1]: item for item in listing if item["album_id"] == src}
        changes = {"ids": [originals[one]["id"], originals[two]["id"]], "album_id": dst, "family": True}
        self.assertEqual(self.client.patch(root + "/photos", headers=self.h, json=changes).status_code, 409)
        self.assertEqual(self.client.get(root, headers=self.h).json()["photos"], listing)

    def test_global_search_star_and_context_respect_conversation(self):
        first, second = self.create("甲"), self.create("乙")
        first_path = f"/emoi/v2/conversations/{first['conversation_id']}/messages"
        other_path = f"/emoi/v2/conversations/{second['conversation_id']}/messages"
        rows = [self.post(first_path, {"text": text, "nonce": uuid4().hex}).json()["message"]
                for text in ("前文", "旧消息 50% 和下划线_", "后文")]
        ident = rows[1]["id"]
        self.assertEqual(self.client.get("/emoi/v2/message-search?q=旧消息").status_code, 401)
        route = "/emoi/v2/message-search"
        found = self.client.get(route, headers=self.h, params={"q": "50%"}).json()["matches"]
        self.assertEqual([row["id"] for row in found], [ident])
        self.assertEqual(found[0]["peer_id"], first["contact"]["id"])
        self.assertEqual(self.client.patch(f"{other_path}/{ident}/mark", headers=self.h, json={"starred": True}).status_code, 404)
        mark = f"{first_path}/{ident}/mark"
        self.assertTrue(self.client.patch(mark, headers=self.h, json={"starred": True}).json()["message"]["starred"])
        self.assertEqual(self.client.get(route, headers=self.h, params={"starred": True}).json()["matches"][0]["id"], ident)
        nearby = self.client.get(first_path, headers=self.h, params={"around": ident}).json()["messages"]
        self.assertEqual([row["id"] for row in nearby], [row["id"] for row in rows])
        self.assertTrue(nearby[1]["starred"])
        response = self.client.patch(mark, headers=self.h, json={"feedback": {"rating": 1}})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get(other_path, headers=self.h, params={"around": ident}).status_code, 404)

    def test_message_revision_is_searchable_and_preserves_original_and_marks(self):
        first, second = self.create("甲"), self.create("乙")
        root = f"/emoi/v2/conversations/{first['conversation_id']}"
        sent = self.post(root + "/messages", {"text": "原文", "nonce": uuid4().hex}).json()["message"]
        url = f"{root}/messages/{sent['id']}"
        self.client.patch(url + "/mark", headers=self.h, json={"starred": True})
        payload = {"revision": 0, "text": "改过的版本"}
        self.assertEqual(self.client.patch(url + "/content", json=payload).status_code, 401)
        foreign = f"/emoi/v2/conversations/{second['conversation_id']}/messages/{sent['id']}/content"
        self.assertEqual(self.client.patch(foreign, headers=self.h, json=payload).status_code, 404)
        result = self.client.patch(url + "/content", headers=self.h, json=payload)
        self.assertEqual(result.status_code, 200, result.text)
        edit = result.json()["message"]
        self.assertEqual((edit["text"], edit["original_text"], edit["revision"]), ("改过的版本", "原文", 1))
        self.assertEqual(self.client.patch(url + "/content", headers=self.h, json=payload).status_code, 409)
        found = self.client.get("/emoi/v2/message-search", headers=self.h, params={"q": "改过"}).json()["matches"]
        self.assertEqual([row["id"] for row in found], [sent["id"]])
        original = self.client.get("/emoi/v2/message-search", headers=self.h, params={"q": "原文"}).json()["matches"]
        self.assertEqual(original[0]["text"], "原文")
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT text FROM emoi_v2_messages WHERE id=?", (sent["id"],)).fetchone()[0], "原文")
        restored = self.client.patch(url + "/content", headers=self.h, json={"revision": 1, "text": None}).json()["message"]
        self.assertTrue(restored["starred"])
        self.assertEqual((restored["text"], restored["revision"]), ("原文", 2))
        self.assertNotIn("original_text", restored)

    def test_regenerate_uses_prior_visible_history_and_needs_confirmation(self):
        direct = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        root = f"/emoi/v2/conversations/{direct['conversation_id']}/messages"
        calls = []
        def provider(request):
            calls.append((request.url.path, json.loads(request.content)))
            text = "这是草稿" if request.url.path.endswith("/living-generate") else "这是原回复"
            return httpx.Response(200, json={"text": text})
        client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
            result = self.post(root, {"text": "原问题", "nonce": uuid4().hex})
            self.assertEqual(result.status_code, 200, result.text)
            rows = self.client.get(root, headers=self.h).json()["messages"]
            human, reply = rows
            self.client.patch(f"{root}/{human['id']}/content", headers=self.h, json={"revision": 0, "text": "更新后问题"})
            self.post(root, {"text": "未来一轮", "nonce": uuid4().hex})
            normal_prompt = json.dumps(calls[-1][1], ensure_ascii=False)
            self.assertIn("更新后问题", normal_prompt)
            self.assertNotIn("原问题", normal_prompt)
            draft = self.post(f"{root}/{reply['id']}/regenerate", {"revision": 0})
            self.assertEqual(draft.status_code, 200, draft.text)
            self.assertEqual(draft.json(), {"text": "这是草稿", "revision": 0})
            endpoint, payload = calls[-1]
            self.assertEqual((endpoint, payload["route"]), ("/loop/living-generate", "gpt"))
            context = "\n".join(row["content"] for row in payload["messages"])
            self.assertIn("更新后问题", context)
            self.assertNotIn("未来一轮", context)
            updated = self.client.get(root, headers=self.h).json()["messages"]
            self.assertEqual(len(updated), 4)
            self.assertEqual(updated[1]["text"], "这是原回复")

    def test_review_uses_only_this_contact_feedback_and_saves_after_confirmation(self):
        calls = []
        def provider(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200, json={"text": "多用短句"})
        client = httpx.AsyncClient
        people = [self.post("/emoi/v2/contacts", {"name": name, "model_route": "gpt",
                                               "profile": {"instructions": name + "的设定"}}).json()
                  for name in ("甲", "乙")]
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
            for person in people:
                route = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
                self.post(route, {"text": "聊两句", "nonce": uuid4().hex})
                answer = self.client.get(route, headers=self.h).json()["messages"][-1]["id"]
                self.client.patch(f"{route}/{answer}/mark", headers=self.h,
                                  json={"feedback": {"rating": 1, "note": person["contact"]["name"] + "的点评"}})
            person = people[0]["contact"]
            endpoint = f"/emoi/v2/contacts/{person['id']}"
            review = self.post(endpoint + "/profile-review", {}).json()
            self.assertEqual(review, {"suggestion": "多用短句", "instructions": "甲的设定", "feedback_count": 1})
            review_input = calls[-1]["messages"][-1]["content"]
            self.assertIn("甲的点评", review_input)
            self.assertNotIn("乙的点评", review_input)
            current = self.client.get("/emoi/v2/contacts", headers=self.h).json()["contacts"]
            self.assertEqual(current[0]["profile"]["instructions"], "甲的设定")
            change = {"instructions_base": review["instructions"], "profile": {"instructions": "甲的设定\n\n多用短句"}}
            self.assertEqual(self.client.patch(endpoint, headers=self.h, json=change).status_code, 200)
            self.assertEqual(self.client.patch(endpoint, headers=self.h, json=change).status_code, 409)
            log = endpoint + "/profile-reviews"
            self.assertEqual(self.client.get(log).status_code, 401)
            entry, = self.client.get(log, headers=self.h).json()["reviews"]
            self.assertTrue(entry["can_restore"])
            other = f"/emoi/v2/contacts/{people[1]['contact']['id']}/profile-reviews"
            self.assertEqual(self.client.get(other, headers=self.h).json()["reviews"], [])
            restore = f"{log}/{entry['id']}/undo"
            self.assertEqual(self.post(f"{other}/{entry['id']}/undo", {}).status_code, 404)
            self.client.patch(endpoint, headers=self.h, json={"profile": {"instructions": "更新的设定"}})
            self.assertEqual(self.post(restore, {}).status_code, 409)
            self.client.patch(endpoint, headers=self.h, json={"profile": change["profile"]})
            saved = self.post(restore, {}).json()
            self.assertEqual(saved["contact"]["profile"]["instructions"], "甲的设定")
            self.assertTrue(self.client.get(log, headers=self.h).json()["reviews"][0]["undone_at"])

    def test_group_whisper_has_its_own_chat_context_and_ob_outbox(self):
        people = [self.post("/emoi/v2/contacts", {"name": name, "model_route": route,
                  "profile": {"ob_server": f"ob-{route}", "ai_pat": True}}).json()
                  for name, route in (("甲", "gpt"), ("乙", "claude"))]
        one, two = [row["contact"]["id"] for row in people]
        profile = {"group_whisper": True, "group_pat": True, "ob_server": "ob-group",
                   "group_reply_mode": "priority", "group_priority_contact": two}
        group = self.post("/emoi/v2/conversations", {"title": "群", "members": [one, two],
                          "profile": profile}).json()["conversation"]["id"]
        root = f"/emoi/v2/conversations/{group}"
        dm = [f"/emoi/v2/conversations/{row['conversation_id']}/messages" for row in people]
        calls = []
        client = httpx.AsyncClient
        def provider(request):
            if request.url.path.endswith("/group-recall"):
                return httpx.Response(200, json={"status": "empty"})
            data = json.loads(request.content)
            calls.append(data)
            if data["contact_id"] == two:
                raw = "公开的话\n［悄悄话：只和你在私聊说］\n[pat:1|的肩膀]"
                return httpx.Response(200, json=decode(raw, {}, whisper=data["allow_whisper"],
                                      pat_targets=data["pat_targets"]))
            return httpx.Response(200, json={"skip": True})
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
            self.post(root + "/messages", {"text": "大家好", "nonce": uuid4().hex})
            self.assertEqual([call["contact_id"] for call in calls], [two, one])
            self.assertNotIn("只和你在私聊说", json.dumps(calls[1]["history"], ensure_ascii=False))
            group_rows = self.client.get(root + "/messages", headers=self.h).json()["messages"]
            self.assertEqual([r["text"] for r in group_rows], ["大家好", "公开的话", "乙拍了拍甲的肩膀"])
            self.assertEqual(group_rows[-1]["attachment"]["target_id"], one)
            self.assertEqual(self.client.get(dm[0], headers=self.h).json()["messages"], [])
            private, = self.client.get(dm[1], headers=self.h).json()["messages"]
            self.assertEqual((private["text"], private["attachment"]["kind"]), ("只和你在私聊说", "whisper"))
            with connect(self.path) as db:
                ob = db.execute("SELECT server,conversation_id FROM emoi_ob_outbox WHERE message_id=?", (private["id"],)).fetchone()
                self.assertEqual(tuple(ob), ("ob-claude", people[1]["conversation_id"]))
            self.client.patch(root, headers=self.h, json={"profile": {"group_whisper": False, "group_pat": False}})
            self.post(root + "/messages", {"text": "继续聊", "nonce": uuid4().hex})
            self.assertEqual(len(self.client.get(dm[1], headers=self.h).json()["messages"]), 1)
            group_rows = self.client.get(root + "/messages", headers=self.h).json()["messages"]
            self.assertNotIn("私聊说", json.dumps(group_rows, ensure_ascii=False))
            self.assertEqual(sum(row.get("attachment", {}).get("kind") == "pat" for row in group_rows
                                 if row.get("attachment")), 1)
            self.assertFalse(calls[-2]["allow_whisper"])
            self.assertEqual(calls[-2]["pat_targets"], {})

    def test_manual_reply_mode_waits_for_selected_speaker(self):
        person = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt",
                          "profile": {"ai_pat": True}}).json()
        one = person["contact"]["id"]
        group = self.post("/emoi/v2/conversations", {"title": "群", "members": [one],
                          "profile": {"group_reply_mode": "manual", "group_whisper": True}}).json()["conversation"]["id"]
        root = f"/emoi/v2/conversations/{group}"
        self.assertEqual(self.post("/emoi/v2/conversations", {"title": "群", "members": [one],
                         "profile": {"group_reply_mode": "priority", "group_priority_contact": str(uuid4())}}).status_code, 422)
        payloads = []
        def provider(request):
            data = json.loads(request.content)
            payloads.append(data)
            return httpx.Response(200, json={"text": "", "whisper": "私聊收到", "pat": {"target": "0"}})
        client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
            result = self.post(root + "/messages", {"text": "我在听", "delay_reply": True, "nonce": uuid4().hex}).json()
            self.assertEqual(result["message"]["delivery"], "group_manual")
            self.assertFalse(result["model_dispatched"])
            self.assertEqual(payloads, [])
            task = {"id": str(uuid4()), "contact_id": one}
            self.assertEqual(self.post(root + "/group-turn", task).status_code, 200)
            self.assertEqual(self.post(root + "/group-turn", task).json()["turn"]["state"], "done")
            self.assertEqual(len(payloads), 1)
            self.assertEqual(payloads[0]["turn_ids"], [result["message"]["id"]])
            rows = self.client.get(root + "/messages", headers=self.h).json()["messages"]
            self.assertEqual([(row["text"], row["delivery"]) for row in rows], [("我在听", "replied")])
            direct = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
            rows = self.client.get(direct, headers=self.h).json()["messages"]
            self.assertEqual([row["text"] for row in rows], ["私聊收到"])
            self.post(direct, {"text": "私下聊", "nonce": uuid4().hex})
            rows = self.client.get(direct, headers=self.h).json()["messages"]
            self.assertEqual(rows[-1]["text"], "甲拍了拍你")
            self.assertEqual(payloads[-1]["pat_targets"], {"0": "用户"})

    def test_social_markers_are_removed_when_disabled_or_incomplete(self):
        raw = "公开的话\n[whisper:只和你说]\n[pat:9|的肩膀]"
        self.assertEqual(decode(raw, {}), {"text": "公开的话"})
        self.assertEqual(decode(raw, {}, whisper=True, pat_targets={"0": "用户"}),
                         {"text": "公开的话", "whisper": "只和你说"})
        self.assertEqual(decode("公开的话\n[whisper:未闭合", {}), {"text": "公开的话"})

    def test_manual_group_turn_orders_speakers_deduplicates_and_scopes_feedback(self):
        people = [self.post("/emoi/v2/contacts", {"name": name, "model_route": "gpt"}).json()["contact"]
                  for name in ("甲", "乙", "丙")]
        one, two, outsider = [p["id"] for p in people]
        group = self.post("/emoi/v2/conversations", {"title": "一桌", "members": [one, two]}).json()["conversation"]["id"]
        root = f"/emoi/v2/conversations/{group}"
        payload = {"id": str(uuid4()), "contact_id": two, "partner_id": one, "rounds": 2}
        self.assertEqual(self.post(root + "/group-turn", {**payload, "partner_id": outsider}).status_code, 422)
        calls = []
        def provider(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200, json={"text": "接续前一位的话。"})
        client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
            self.assertEqual(self.post(root + "/group-turn", payload).status_code, 200)
            self.assertEqual(self.post(root + "/group-turn", payload).json()["turn"]["state"], "done")
            page = self.client.get(root + "/messages", headers=self.h).json()
            rows = page["messages"]
            self.assertEqual(page["group_turn"]["replies"], 4)
            self.assertEqual([row["contact_id"] for row in rows], [two, one, two, one])
            mark = f"{root}/messages/{rows[0]['id']}/mark"
            self.assertEqual(self.client.patch(mark, headers=self.h, json={"feedback": {"rating": -1, "note": "简洁一点"}}).status_code, 200)
            self.assertEqual(self.post(root + "/group-turn", {**payload, "id": str(uuid4()), "rounds": 1}).status_code, 200)
            self.assertEqual([call["contact_id"] for call in calls], [two, one, two, one, two, one])
            self.assertEqual(calls[-2]["reply_feedback"][0]["note"], "简洁一点")
            self.assertEqual(calls[-1]["reply_feedback"], [])

    def test_pat_cannot_target_a_contact_outside_the_room(self):
        first, second = self.create("甲"), self.create("乙")
        root = f"/emoi/v2/conversations/{first['conversation_id']}/messages"
        attachment = {"kind": "pat", "target_id": second["contact"]["id"], "action": "拍了拍"}
        self.assertEqual(self.post(root, {"nonce": uuid4().hex, "attachment": attachment}).status_code, 422)
        attachment["target_id"] = first["contact"]["id"]
        receipt = self.post(root, {"nonce": uuid4().hex, "attachment": attachment})
        self.assertEqual(receipt.json()["message"]["text"], "我拍了拍甲")

    def test_story_download_is_private_and_keeps_text_in_both_formats(self):
        import io
        from zipfile import ZipFile
        result = self.post("/emoi/workspace", {"kind": "journal", "scope": "gpt", "title": "番外",
                                             "content": "第一段\n第二段", "data": {"emoi_story": True}})
        ident = result.json()["item"]["id"]
        path = f"/emoi/workspace/stories/{ident}/export"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get(path, headers=self.h).text, "番外\n\n第一段\n第二段")
        doc = self.client.get(path + "?format=docx", headers=self.h)
        self.assertEqual(doc.status_code, 200, doc.text if doc.status_code != 200 else "")
        with ZipFile(io.BytesIO(doc.content)) as word:
            self.assertIn("第二段", word.read("word/document.xml").decode())

    def test_virtual_transfer_commits_once_with_message_and_rejects_other_contacts(self):
        a, b = self.create("甲"), self.create("乙")
        cid, other = a["contact"]["id"], b["contact"]["id"]
        route = "/emoi/v2/conversations/" + a["conversation_id"] + "/messages"
        wallet = "/emoi/workspace/wallet"
        payload = {"text": "这局请你玩", "nonce": uuid4().hex,
                   "attachment": {"kind": "transfer", "points": 100, "contact_id": cid}}
        response = self.post(route, payload)
        self.assertEqual(response.status_code, 200, response.text)
        msg = response.json()["message"]
        self.assertEqual(msg["attachment"]["contact_name"], "甲")
        self.assertIn("100 点", msg["text"])
        retry = self.post(route, payload).json()
        self.assertEqual(retry["message"]["id"], msg["id"])
        self.assertTrue(retry["already_saved"])
        payload["nonce"] = uuid4().hex
        payload["attachment"]["contact_id"] = other
        self.assertEqual(self.post(route, payload).status_code, 422)
        payload["attachment"].update(contact_id=cid, points=True)
        self.assertEqual(self.post(route, payload).status_code, 422)
        self.assertEqual(self.client.get(wallet).status_code, 401)
        result = self.client.get(wallet, headers=self.h).json()
        self.assertEqual({row["id"]: row["balance"] for row in result["accounts"]},
                         {"owner": 900, cid: 1100, other: 1000})
        self.assertEqual([entry["delta"] for entry in result["entries"]], [-100, 1000])
        self.assertEqual(result["entries"][0]["reference"], msg["id"])
        self.assertEqual(self.client.get(wallet, params={"account": cid}, headers=self.h).json()["entries"][0]["delta"], 100)

    def test_wallet_insufficient_points_does_not_write_chat_or_ledger(self):
        a = self.create("甲")
        route = "/emoi/v2/conversations/" + a["conversation_id"] + "/messages"
        payload = {"attachment": {"kind": "transfer", "points": 500, "contact_id": a["contact"]["id"]}}
        for idx in range(3):
            result = self.post(route, {**payload, "nonce": uuid4().hex})
            self.assertEqual(result.status_code, (200, 200, 409)[idx], result.text)
        self.assertEqual(len(self.client.get(route, headers=self.h).json()["messages"]), 2)
        ledger = self.client.get("/emoi/workspace/wallet", headers=self.h).json()
        self.assertEqual(ledger["accounts"][0]["balance"], 0)
        self.assertEqual([entry["delta"] for entry in ledger["entries"]], [-500, -500, 1000])

    def test_poker_hides_cards_resumes_and_can_refund_only_once(self):
        wallet, route = "/emoi/workspace/wallet", "/emoi/workspace/play/games"
        first, second = [self.create(name)["contact"]["id"] for name in ("甲", "乙")]
        payload = {"kind": "poker", "contact_id": first, "second_contact_id": second,
                   "buy_in": 50, "request_id": str(uuid4())}
        with patch("backend.home_poker._opponent_action", return_value="call"):
            initial = self.post(route, payload)
            self.assertEqual(initial.status_code, 200, initial.text)
            game = initial.json()["game"]
            self.assertIsNone(game["winner"])
            self.assertEqual([len(player["cards"]) for player in game["data"]["players"]], [2, 0, 0])
            self.assertNotIn("deck", game["data"])
            self.assertEqual(self.post(route, payload).json()["game"]["id"], game["id"])
            self.assertEqual(self.post(route, {**payload, "request_id": str(uuid4())}).status_code, 409)
            self.assertEqual(self.client.get(route, headers=self.h).json()["games"][0]["id"], game["id"])
            ledger = self.client.get(wallet, headers=self.h).json()
            self.assertEqual([account["balance"] for account in ledger["accounts"]], [950, 950, 950])
            move = route + "/" + game["id"] + "/move"
            action = {"version": game["version"], "poker_action": "cancel"}
            finished = self.post(move, action).json()["game"]
            self.assertTrue(finished["data"]["result"]["cancelled"])
            self.assertEqual(self.post(move, action).status_code, 409)
        ledger = self.client.get(wallet, headers=self.h).json()
        self.assertEqual([account["balance"] for account in ledger["accounts"]], [1000, 1000, 1000])
        self.assertEqual([entry["kind"] for entry in ledger["entries"]], ["table_refund", "table_buy_in", "opening"])

    def test_poker_showdown_conserves_points_and_requires_current_version(self):
        route = "/emoi/workspace/play/games"
        first = self.create("甲")["contact"]["id"]
        with patch("backend.home_poker._opponent_action", return_value="call"):
            game = self.post(route, {"kind": "poker", "contact_id": first, "buy_in": 30,
                                     "request_id": str(uuid4())}).json()["game"]
            move = route + "/" + game["id"] + "/move"
            for index in range(4):
                state = game["data"]
                self.assertEqual(len(state["players"][1]["cards"]), 0)
                action = {"version": game["version"], "poker_action": "raise"}
                result = self.post(move, action)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(self.post(move, action).status_code, 409)
                game = result.json()["game"]
                self.assertEqual(game["version"], index + 2)
        self.assertEqual(len(game["data"]["board"]), 5)
        self.assertEqual(len(game["data"]["players"][1]["cards"]), 2)
        self.assertTrue(game["data"]["result"]["winners"])
        ledger = self.client.get("/emoi/workspace/wallet", headers=self.h).json()
        self.assertEqual(sum(account["balance"] for account in ledger["accounts"]), 2000)
        self.assertEqual([entry["kind"] for entry in ledger["entries"]], ["table_payout", "table_buy_in", "opening"])

    def test_epub_book_import_and_embedded_reading_chat_use_existing_conversation(self):
        from test_emoi_epub import sample_epub

        route = "/emoi/workspace/reading/import?scope=shared"
        upload = self.client.post(route, headers=self.h, content=sample_epub())
        self.assertEqual(upload.status_code, 200, upload.text)
        book = upload.json()["item"]
        self.assertEqual(book["data"]["epub"]["chapters"][1]["index"], 2)
        self.assertEqual(book["title"], "海边手记")
        changed = self.client.patch("/emoi/workspace/" + book["id"], headers=self.h,
                                    json={**book, "content": "旁人改了原文"})
        self.assertEqual(changed.status_code, 422)
        person = self.post("/emoi/v2/contacts", {"name": "共读者", "model_route": "gpt"}).json()
        message_url = "/emoi/v2/conversations/" + person["conversation_id"] + "/messages"
        token = uuid4().hex
        payload = {"text": "你想到了什么？", "nonce": token, "attachment": {
            "kind": "reading", "book_id": book["id"], "para": 1, "excerpt": "雨停了。"}}

        async def reply(client, url, *, json, **kwargs):
            if url.endswith("/contact-reply"):
                self.assertIn("雨停了。", json["history"][-1]["text"])
                return httpx.Response(200, json={"text": "我想到那天的风。"}, request=httpx.Request("POST", url))
            self.fail(f"Unexpected model request: {url}")

        with patch("httpx.AsyncClient.post", new=reply):
            sent = self.post(message_url, payload)
        self.assertEqual(sent.status_code, 200, sent.text)
        timeline = self.client.get(message_url, headers=self.h).json()["messages"]
        embedded = self.client.get(message_url, params={"reading_book": book["id"]}, headers=self.h).json()["messages"]
        self.assertEqual(embedded, timeline)
        self.assertEqual([m["author"] for m in embedded], ["human", "contact"])
        self.assertEqual(embedded[0]["attachment"]["question"], payload["text"])
        self.assertTrue(self.post(message_url, payload).json()["already_saved"])
        note_url = message_url.replace("/messages", "/reading-annotation")
        annotation = self.post(note_url, {"reply_id": embedded[-1]["id"]})
        self.assertEqual(annotation.status_code, 200, annotation.text)
        saved_note = annotation.json()["item"]
        self.assertEqual(saved_note["data"]["author_name"], "共读者")
        self.assertEqual(saved_note["data"]["quote"], "雨停了。")
        self.assertEqual(self.post(note_url, {"reply_id": embedded[-1]["id"]}).json()["item"], saved_note)
        forbidden = self.client.post("/emoi/workspace/reading/import?scope=gpt", headers=self.h, content=sample_epub()).json()["item"]
        payload["nonce"], payload["attachment"]["book_id"] = uuid4().hex, forbidden["id"]
        self.assertEqual(self.post(message_url, payload).status_code, 403)

    def test_chapter_invite_keeps_discussion_and_attributed_reflection(self):
        book = self.post("/emoi/workspace", {
            "kind": "book", "title": "岛上的信", "scope": "shared", "data": {},
            "content": "第一章 风\n\n等潮水退了。\n\n第二章 灯\n\n把灯留着。",
        }).json()["item"]
        person = self.post("/emoi/v2/contacts", {"name": "共读者", "model_route": "gpt"}).json()
        other = self.create("另一位")
        url = "/emoi/v2/conversations/" + person["conversation_id"]
        payload = {"nonce": uuid4().hex, "attachment": {
            "kind": "reading", "book_id": book["id"], "para": 2, "invite": True, "excerpt": "伪造正文",
        }}

        async def reply(client, url, *, json, **kwargs):
            self.assertTrue(url.endswith("/contact-reply"), url)
            self.assertIn("邀请共读《岛上的信》 · 第二章 灯", json["history"][-1]["text"])
            self.assertIn("把灯留着。", json["history"][-1]["text"])
            self.assertNotIn("伪造正文", json["history"][-1]["text"])
            return httpx.Response(200, json={"text": "那盏灯在等人。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=reply):
            accepted = self.post(url + "/messages", payload)
        self.assertEqual(accepted.status_code, 200, accepted.text)
        card = accepted.json()["message"]["attachment"]
        self.assertEqual((card["chapter_start"], card["para"], card["chapter"], card["excerpt"]),
                         (2, 3, "第二章 灯", "把灯留着。"))
        self.assertTrue(card["invite"])
        self.assertTrue(self.post(url + "/messages", payload).json()["already_saved"])
        self.assertEqual(self.post(url + "/messages", {
            "nonce": uuid4().hex, "attachment": {**payload["attachment"], "para": 3}
        }).status_code, 409)
        timeline = self.client.get(url + "/messages", headers=self.h, params={"reading_book": book["id"]}).json()["messages"]
        self.assertEqual([item["author"] for item in timeline], ["human", "contact"])
        reflection = {"reply_id": timeline[1]["id"], "save_as": "review"}
        self.assertEqual(self.post("/emoi/v2/conversations/" + other["conversation_id"] + "/reading-annotation",
                                   reflection).status_code, 404)
        capture = self.post(url + "/reading-annotation", reflection)
        self.assertEqual(capture.status_code, 200, capture.text)
        saved = capture.json()["review"]
        self.assertEqual((saved["author"], saved["author_name"], saved["content"]),
                         (person["contact"]["id"], "共读者", "那盏灯在等人。"))
        self.assertEqual(self.post(url + "/reading-annotation", reflection).json()["review"], saved)
        review_url = f"/emoi/workspace/reading/books/{book['id']}/reviews"
        self.assertEqual(self.client.get(review_url, headers=self.h).json()["reviews"], [saved])
        attempt = self.client.patch(review_url + "/" + saved["id"], headers=self.h,
                                    json={"version": saved["version"], "content": "改写 AI 原话"})
        self.assertEqual(attempt.status_code, 403)

    def test_reading_review_shares_immutable_chat_and_journal_copies(self):
        root = "/emoi/workspace"
        book = self.post(root, {
            "kind": "book", "scope": "shared", "title": "共读短篇", "content": "这一章。", "data": {},
        }).json()["item"]
        created = {"id": uuid4().hex, "content": "这句让我想到家。"}
        url = f"{root}/reading/books/{book['id']}/reviews"
        self.assertEqual(self.client.post(url, json=created).status_code, 401)
        review = self.post(url, created).json()["review"]
        self.assertEqual(self.post(url, created).json()["review"], review)
        self.assertEqual(self.post(url, {**created, "content": "冲突内容"}).status_code, 409)
        feed = root + "/family"
        self.assertFalse(self.client.get(feed, headers=self.h).json()["items"])
        entry_url = url + "/" + review["id"]

        def patch_review(version, **fields):
            return self.client.patch(entry_url, headers=self.h, json={"version": version, **fields})

        result = patch_review(review["version"], family=True, journal=True).json()
        review, journal = result["review"], result["journal"]
        self.assertEqual(journal["scope"], "shared")
        self.assertIn(created["content"], journal["content"])
        self.assertEqual(patch_review(review["version"], journal=True).json()["journal"], journal)
        item = self.client.get(feed, headers=self.h).json()["items"][0]
        self.assertEqual((item["kind"], item["source_id"]), ("reading_review", book["id"] + ":" + review["id"]))
        self.assertNotIn(created["content"], json.dumps(item, ensure_ascii=False))

        who = self.create("共读者")
        chat = "/emoi/v2/conversations/" + who["conversation_id"] + "/messages"
        payload = {"nonce": uuid4().hex, "attachment": {
            "kind": "reading_review", "book_id": book["id"], "review_id": review["id"], "content": "伪造",
        }}
        message = self.post(chat, payload).json()["message"]
        self.assertEqual(message["attachment"]["content"], created["content"])
        self.assertEqual(patch_review(review["version"], content="看第二遍，有不同感受。").status_code, 200)
        self.assertEqual(patch_review(review["version"], content="过期修改").status_code, 409)
        stored = self.client.get(chat, headers=self.h).json()["messages"][0]["attachment"]
        self.assertEqual(stored, message["attachment"])
        current = self.client.get(url, headers=self.h).json()["reviews"][0]
        self.assertEqual(patch_review(current["version"], journal=True).json()["journal"], journal)

        private = self.client.patch(root + "/" + book["id"], headers=self.h, json={**book, "scope": "gpt"})
        self.assertEqual(private.status_code, 200, private.text)
        self.assertFalse(self.client.get(feed, headers=self.h).json()["items"])
        self.assertEqual(self.post(chat, {**payload, "nonce": uuid4().hex}).status_code, 403)
        current = self.client.get(url, headers=self.h).json()["reviews"][0]
        self.assertEqual(patch_review(current["version"], family=True).status_code, 422)

    def test_cross_paragraph_reading_anchors_and_book_metadata(self):
        route = "/emoi/workspace"
        book = self.post(route, {"kind": "book", "scope": "shared", "title": "夜路",
                                "content": "灯🌙亮灯🌙亮\n\n再看一眼。", "data": {"collection": "  夜读  ",
                                "bookmarks": [1, 0]}}).json()["item"]
        self.assertEqual(book["data"], {"collection": "夜读", "bookmarks": [1, 0]})
        self.assertEqual(self.client.patch(route + "/" + book["id"], headers=self.h,
            json={**book, "data": {"bookmarks": [0, 0]}}).status_code, 422)
        self.assertEqual(self.client.get(route + "?kind=book", headers=self.h).json()["items"][0], book)
        anchor = {"para": 0, "start": 4, "end_para": 1, "end": 2}
        quote = "🌙亮\n\n再看"
        note = {"kind": "annotation", "scope": "shared", "title": "选句", "content": "记下来",
                "data": {"book_id": book["id"], "quote": quote, **anchor}}
        self.assertEqual(self.post(route, note).status_code, 200)
        for invalid in ({"start": 1}, {"end": 20}, {"end_para": 24}, {"quote": "伪造引文"}):
            self.assertEqual(self.post(route, {**note, "data": {**note["data"], **invalid}}).status_code, 422)
        contact = self.post("/emoi/v2/contacts", {"name": "共读者", "model_route": "gpt"}).json()
        conversation = "/emoi/v2/conversations/" + contact["conversation_id"]
        payload = {"text": "这一刻像什么？", "nonce": uuid4().hex, "attachment": {
            "kind": "reading", "book_id": book["id"], "excerpt": quote, **anchor}}
        self.assertEqual(self.post(conversation + "/messages", {
            **payload, "attachment": {**payload["attachment"], "end": 3}}).status_code, 422)

        async def reply(client, url, *, json, **kwargs):
            self.assertTrue(url.endswith("/contact-reply"))
            self.assertIn("第 1–2 段", json["history"][-1]["text"])
            self.assertIn(quote, json["history"][-1]["text"])
            return httpx.Response(200, json={"text": "像有人在等你。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=reply):
            sent = self.post(conversation + "/messages", payload)
        self.assertEqual(sent.status_code, 200, sent.text)
        messages = self.client.get(conversation + "/messages", params={"reading_book": book["id"]},
                                   headers=self.h).json()["messages"]
        self.assertEqual({key: messages[0]["attachment"][key] for key in anchor}, anchor)
        save_note = conversation + "/reading-annotation"
        kept = self.post(save_note, {"reply_id": messages[1]["id"]})
        self.assertEqual(kept.status_code, 200, kept.text)
        saved = kept.json()["item"]
        self.assertEqual(saved["data"]["quote"], quote)
        self.assertEqual({key: saved["data"][key] for key in anchor}, anchor)
        self.assertEqual(self.post(save_note, {"reply_id": messages[1]["id"]}).json()["item"], saved)

        other = self.post("/emoi/v2/contacts", {"name": "另一位", "model_route": "claude"}).json()["contact"]["id"]
        group = self.post("/emoi/v2/conversations", {"title": "共读群",
            "members": [contact["contact"]["id"], other]}).json()["conversation"]["id"]
        room = "/emoi/v2/conversations/" + group

        async def group_reply(client, url, *, json, **kwargs):
            if url.endswith("/group-recall"):
                return httpx.Response(200, json={"status": "empty"}, request=httpx.Request("POST", url))
            self.assertTrue(url.endswith("/contact-reply"))
            self.assertTrue(any(quote in item["text"] for item in json["history"]))
            return httpx.Response(200, json={"text": "这段我也喜欢。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=group_reply):
            sent_to_group = self.post(room + "/messages", {**payload, "nonce": uuid4().hex})
        self.assertEqual(sent_to_group.status_code, 200, sent_to_group.text)
        group_turn = self.client.get(room + "/messages", params={"reading_book": book["id"]},
                                     headers=self.h).json()["messages"]
        self.assertEqual(len(group_turn), 3)
        for message in group_turn[1:]:
            result = self.post(room + "/reading-annotation", {"reply_id": message["id"]})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["item"]["data"]["quote"], quote)

    def test_read_aloud_is_cached_per_voice_and_reads_only_the_selected_source(self):
        home = "/emoi/workspace"
        readers = []
        for voice in ("A", "B"):
            person = self.post("/emoi/v2/contacts", {"name": voice, "profile": {"voice_connection": voice}})
            self.assertEqual(person.status_code, 200, person.text)
            readers.append(person.json()["contact"]["id"])
        a, b = readers
        asked, version = [], ["v1"]

        def voice(identity, text):
            asked.append((identity, text))
            return b"ID3-test-clip"

        self.creative_media.update(voice=voice, voice_version=lambda identity: identity + version[0])
        book = self.post(home, {"kind": "book", "title": "雨后", "content": "第一章 雨\n\n" +
                               "雨停了。" * 225 + "\n\n第二章 出门\n\n他们出门了。"}).json()["item"]
        path = home + "/read-aloud/" + book["id"]
        self.assertEqual(self.client.get(path, params={"contact_id": a}).status_code, 401)
        first = self.client.get(path, headers=self.h, params={"contact_id": a}).json()
        self.assertGreater(len(first["segments"]), 1)
        payload = {"contact_id": a, "start": 0, "segment": 0, "revision": first["revision"]}
        clip = self.post(path, payload).json()
        self.assertTrue(clip["segments"][0]["url"].endswith(".mp3"))
        self.assertEqual(asked[0][0], "A")
        self.assertNotIn("他们出门了。", asked[0][1])
        self.assertEqual(self.post(path, payload).json(), clip)
        self.assertEqual(len(asked), 1)
        other = self.client.get(path, headers=self.h, params={"contact_id": b}).json()
        self.assertFalse(other["segments"][0]["url"])
        version[0] = "v2"
        self.assertEqual(self.post(path, payload).status_code, 409)

        note = self.post(home, {"kind": "annotation", "title": "批注", "content": "像是刚醒来。",
                                "data": {"book_id": book["id"], "quote": "雨停了。", "para": 1}}).json()["item"]
        query = {"contact_id": b, "annotation_id": note["id"]}
        second = self.client.get(path, headers=self.h, params=query).json()
        self.assertEqual(self.post(path, {**query, "segment": 0, "revision": second["revision"]}).status_code, 200)
        self.assertEqual(asked[-1], ("B", "雨停了。\n像是刚醒来。"))
        another_book = self.post(home, {"kind": "book", "title": "别的书", "content": "别的内容"}).json()["item"]
        self.assertEqual(self.client.get(home + "/read-aloud/" + another_book["id"], headers=self.h,
                                         params=query).status_code, 404)

    def test_theater_uses_role_snapshot_and_keeps_play_outside_chat(self):
        person = self.post("/emoi/v2/contacts", {"name": "播演者", "model_route": "gpt", "notes": "私聊设定",
                                               "profile": {"image_connection": "artistry"}}).json()
        card = self.post("/emoi/workspace", {"kind": "theater_card", "title": "旅店掌柜", "content": "擅长猜谜",
                                             "data": {"player_role": "旅客"}}).json()["item"]
        route = "/emoi/workspace/living/generate"
        outline = {"title": "雨夜旅店", "outline": "两人商量如何避雨", "opening": "来坐吧。",
                   "ending_trigger": "天亮", "background": "背景-雨窗", "state": "交谈"}
        prompts = []

        async def model(client, url, **kwargs):
            prior = kwargs["json"]["messages"]
            prompts.append(prior[0]["content"])
            text = (json.dumps(outline, ensure_ascii=False) if len(prompts) == 1 else "我有个谜语。" if len(prompts) == 2
                    else '{"title":"雨夜旅店","summary":"旅客猜中了谜底。"}')
            return httpx.Response(200, json={"text": text}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=model):
            result = self.post(route, {"operation": "outline", "variant": "theater", "card_id": card["id"],
                                       "contact_id": person["contact"]["id"], "prompt": "一场大雨"})
            self.assertEqual(result.status_code, 200, result.text)
            show = result.json()["item"]
            self.assertEqual(show["data"]["theater"]["name"], "旅店掌柜")
            self.assertEqual(self.client.patch("/emoi/workspace/" + card["id"], headers=self.h,
                                               json={**card, "content": "现在不猜谜"}).status_code, 200)
            action = {"id": show["id"], "version": show["version"], "contact_id": person["contact"]["id"]}
            active = self.post(route, {**action, "operation": "start"}).json()["item"]
            updated = self.post(route, {**action, "version": active["version"], "operation": "reply", "prompt": "你会猜谜吗"})
            self.assertEqual(updated.status_code, 200, updated.text)
            finish = self.post(route, {**action, "version": updated.json()["item"]["version"], "operation": "finish"})
            self.assertEqual(finish.status_code, 200, finish.text)
        items = self.client.get("/emoi/workspace/family", headers=self.h).json()["items"]
        self.assertEqual([(event["kind"], event["source_id"], event["detail"]) for event in items],
                         [("theater_complete", show["id"], "")])
        imported = self.post("/emoi/workspace/stories/from-activity", {"kind": "theater", "id": show["id"]}).json()["item"]
        self.assertIn("旅店掌柜 · 我有个谜语。", imported["content"])
        self.assertIn("旅客 · 你会猜谜吗", imported["content"])
        self.assertTrue(all("擅长猜谜" in prompt and "私聊设定" not in prompt for prompt in prompts))
        self.assertEqual(self.client.get("/emoi/v2/conversations/" + person["conversation_id"] + "/messages",
                                         headers=self.h).json()["messages"], [])
        art = "/emoi/workspace/theater/" + show["id"] + "/art"
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jV2sAAAAASUVORK5CYII=")
        generated = []

        async def image(connection, prompt, reference):
            generated.append((connection, prompt, reference))
            return self.save_fixture_upload(png, "scene.png", "image/png")

        self.creative_media["image"] = image
        self.assertEqual(self.client.get(art).status_code, 401)
        self.assertEqual(self.post(art, {"frame": 100}).status_code, 422)
        open_art = self.post(art, {"frame": -1, "prompt": "屋檐雨滴"})
        self.assertEqual(open_art.status_code, 200, open_art.text)
        self.assertEqual(self.post(art, {"frame": -1}).json(), open_art.json())
        line_art = self.post(art, {"frame": 2, "prompt": "谜语纸条"})
        self.assertEqual(line_art.status_code, 200, line_art.text)
        self.assertEqual([item["frame"] for item in line_art.json()["items"]], [-1, 2])
        self.assertEqual(len(generated), 2)
        self.assertIn("我有个谜语。", generated[1][1])
        self.assertIsNone(generated[1][2])
        export = "/emoi/workspace/stories/" + show["id"] + "/export"
        doc = self.client.get(export, headers=self.h, params={"format": "docx"})
        self.assertEqual(doc.status_code, 200, doc.text if doc.status_code != 200 else "")
        with ZipFile(io.BytesIO(doc.content)) as word:
            self.assertTrue(any(path.startswith("word/media/") for path in word.namelist()))
            xml = word.read("word/document.xml").decode()
            self.assertEqual(xml.count("<w:drawing>"), 2)
            self.assertLess(xml.index("我有个谜语。"), xml.index("谜语纸条"))

    def test_native_gift_creates_one_chat_card_and_idempotent_open_and_collection(self):
        person = self.post("/emoi/v2/contacts", {"name": "送礼者", "model_route": "gpt", "profile": {
            "gift_art": True, "image_connection": "picture-a"}}).json()
        route = "/emoi/v2/conversations/" + person["conversation_id"] + "/messages"
        request = {"text": "好久不见", "nonce": uuid4().hex}

        async def model(client, url, **kwargs):
            reply = {"text": "你有个惊喜。", "home_item": {"kind": "gift", "title": "纸鹤", "content": "给你",
                                                         "image_prompt": "雨窗上的纸鹤"}}
            return httpx.Response(200, json=reply, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=model):
            self.assertEqual(self.post(route, request).status_code, 200)
            self.assertTrue(self.post(route, request).json()["already_saved"])
        rows = self.client.get(route, headers=self.h).json()["messages"]
        gift_id = rows[-1]["gift_id"]
        endpoint = "/emoi/workspace/gifts/" + gift_id
        self.assertEqual(self.post(endpoint + "/favorite", {}).status_code, 409)
        first = self.post(endpoint + "/open", {}).json()["item"]
        self.assertEqual(first["title"], "纸鹤")
        self.assertEqual(first, self.post(endpoint + "/open", {}).json()["item"])
        self.assertTrue(self.post(endpoint + "/favorite", {}).json()["item"]["data"]["favorite"])
        self.assertFalse(self.post(endpoint + "/unfavorite", {}).json()["item"]["data"]["favorite"])
        self.assertEqual(len(self.client.get("/emoi/workspace?kind=gift", headers=self.h).json()["items"]), 1)

    def test_gift_fulfills_a_linked_wish_once_and_keeps_notes_out_of_family_feed(self):
        base = "/emoi/workspace"
        person = self.create("甲")["contact"]["id"]
        other = self.create("乙")["contact"]["id"]
        wish = self.post(base, {"kind": "wish", "title": "收到一只纸鹤", "content": "不分享的心愿备注",
                                "data": {"contact_id": person}}).json()["item"]
        payload = {"kind": "gift", "title": "纸鹤", "content": "不分享的礼物备注",
                   "data": {"contact_id": person, "wish_id": wish["id"], "sealed": True}}
        self.assertEqual(self.post(base, {**payload, "data": {**payload["data"], "contact_id": other}}).status_code, 422)
        gift = self.post(base, payload).json()["item"]
        path = f"{base}/gifts/{gift['id']}"
        self.assertEqual(self.client.post(path + "/fulfill", json={}).status_code, 401)
        self.assertEqual(self.post(path + "/fulfill", {}).status_code, 409)
        opened = self.post(path + "/open", {}).json()["item"]
        self.assertEqual(opened["data"]["wish_id"], wish["id"])
        result = self.post(path + "/fulfill", {})
        self.assertEqual(result.status_code, 200, result.text)
        done = result.json()["wish"]
        self.assertEqual(done["data"]["status"], "fulfilled")
        self.assertEqual(done["version"], wish["version"] + 1)
        self.assertEqual(self.post(path + "/fulfill", {}).json()["wish"], done)
        feed = self.client.get(base + "/family", headers=self.h).json()["items"]
        self.assertEqual([(entry["kind"], entry["source_id"], entry["detail"]) for entry in feed],
                         [("wish_fulfilled", wish["id"], "")])
        self.assertNotIn("不分享的", str(feed))

    def test_campaign_versioned_turn_uses_items_and_tracks_chapter_progress(self):
        person = self.post("/emoi/v2/contacts", {"name": "主持人", "model_route": "gpt"}).json()["contact"]
        route = "/emoi/workspace/play/games"
        choices = [{"text": label, "approach": approach}
                   for approach, label in [("observe", "看线索"), ("improvise", "找绳子"), ("connect", "呼唤")]]
        async def model(client, url, **kwargs):
            return httpx.Response(200, json={"text": json.dumps({"story": "门开了。", "choices": choices})},
                                  request=httpx.Request("POST", url))
        with patch("httpx.AsyncClient.post", new=model), patch("backend.home_adventure.roll", return_value=10):
            game = self.post(route, {"kind": "adventure", "contact_id": person["id"], "character_name": "旅客"}).json()["game"]
            move = route + "/" + game["id"] + "/move"
            body = {"version": game["version"], "action_text": "数台阶", "approach": "observe", "item": "notebook"}
            won = self.post(move, body).json()["game"]
            self.assertEqual(won["data"]["campaign"]["items"]["notebook"], 0)
            self.assertEqual(won["data"]["turns"][0]["bonus"], 6)
            self.assertEqual(self.post(move, body).status_code, 409)
            second = self.post(move, {"version": won["version"], "choice": 0}).json()["game"]
            self.assertEqual(second["data"]["campaign"]["chapter"], 1)
            self.assertEqual(second["data"]["campaign"]["items"]["notebook"], 1)
            self.assertNotIn("seed", second["data"])

    def test_mood_is_only_valid_in_private_scope(self):
        content = {"kind": "mood", "title": "无效标题", "content": "今天想休息",
                   "data": {"date": "2026-12-03", "mood": "tired"}}
        self.assertEqual(self.post("/emoi/workspace", {**content, "scope": "shared"}).status_code, 422)
        saved = self.post("/emoi/workspace", {**content, "scope": "private"})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["item"]["title"], "疲惫")
        self.assertEqual(self.client.get("/emoi/workspace?scope=shared&kind=mood", headers=self.h).json()["items"], [])

    def test_model_action_formats_and_exact_shared_sticker_names(self):
        first, second = "a" * 64, "b" * 64
        options = sticker_options([{"id": first, "name": "抱抱.png"}, {"id": second, "name": "抱抱.webp"}])
        reply = decode("来接我呀。［表情包：抱抱 (2)］\n【我向你发起了视频通话】", options, calls=True)
        self.assertEqual(reply, {"call": "video", "sticker": second, "text": "来接我呀。"})
        self.assertEqual(decode("好呀 [call:voice]", options, calls=True)["call"], "voice")
        self.assertEqual(decode("【语音通话】", options), {"text": ""})
        self.assertEqual(decode("抱抱 [表情包:猜测]", options), {"text": "抱抱"})
        self.assertEqual(decode(f"[sticker:{first}]", options)["sticker"], first)

    def test_owner_call_words_create_invites_without_asking_model(self):
        created = self.create("GPT")
        ident = created["contact"]["id"]
        self.client.patch(f"/emoi/v2/contacts/{ident}", headers=self.h, json={"model_route": "gpt"})
        messages = "/emoi/v2/conversations/" + created["conversation_id"] + "/messages"
        inbox = "/emoi/v2/call-inbox"
        with patch("httpx.AsyncClient.post", side_effect=AssertionError("explicit calls must work without model output")):
            first_body = {"text": "老公给我打个电话试试", "nonce": uuid4().hex}
            first = self.post(messages, first_body)
            self.assertEqual(first.status_code, 200, first.text)
            self.assertTrue(first.json()["call_queued"])
            self.assertFalse(first.json()["model_dispatched"])
            voice = self.client.get(inbox, headers=self.h).json()["invite"]
            self.assertEqual((voice["mode"], voice["trigger"]), ("voice", "owner_request"))
            self.assertTrue(self.post(messages, first_body).json()["already_saved"])
            second = self.post(messages, {"text": "前端这个视频通话", "nonce": uuid4().hex})
            self.assertTrue(second.json()["call_queued"])
        video = self.client.get(inbox, headers=self.h).json()["invite"]
        self.assertEqual((video["mode"], video["trigger"]), ("video", "owner_request"))
        self.assertNotEqual(voice["id"], video["id"])
        expired = self.client.patch(inbox + "/" + voice["id"], headers=self.h, json={"action": "accept"})
        self.assertEqual(expired.status_code, 409)
        answered = self.client.patch(inbox + "/" + video["id"], headers=self.h, json={"action": "accept"})
        self.assertEqual(answered.status_code, 200, answered.text)
        rows = self.client.get(messages, headers=self.h).json()["messages"]
        self.assertEqual([row["author"] for row in rows], ["human", "contact", "human", "contact"])
        self.assertEqual(rows[1]["call_state"], "superseded")

    def test_chat_home_items_share_workspace_without_crossing_contacts(self):
        first, second = self.create("甲"), self.create("乙")
        for person in (first, second):
            self.assertEqual(self.client.patch(
                f"/emoi/v2/contacts/{person['contact']['id']}", headers=self.h,
                json={"model_route": "gpt"},
            ).status_code, 200)
        received = []
        gift = {"kind": "gift", "title": "纸月亮", "content": "放在你的书桌上"}
        wish = self.post("/emoi/workspace", {
            "kind": "wish", "title": "一起看雨", "content": "",
            "data": {"contact_id": first["contact"]["id"]},
        })
        self.assertEqual(wish.status_code, 200, wish.text)

        async def fake_reply(client, url, *, json, **kwargs):
            received.append(json["contact_home"])
            reply = {"text": "收下吧。", "home_item": gift}
            return httpx.Response(200, json=reply, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=fake_reply):
            for person in (first, second, first):
                messages = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
                response = self.post(messages, {"text": "我来啦。", "nonce": uuid4().hex})
                self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([(row["title"], row["source"]) for row in received[0]], [("一起看雨", "user")])
        self.assertEqual(received[1], [])
        self.assertEqual({(row["title"], row["source"]) for row in received[2]},
                         {("纸月亮", "contact"), ("一起看雨", "user")})
        self.assertEqual(self.client.get("/emoi/workspace?kind=gift").status_code, 401)
        rows = self.client.get("/emoi/workspace?kind=gift", headers=self.h).json()["items"]
        self.assertEqual(len(rows), 3)
        self.assertEqual({row["author"] for row in rows}, {first["contact"]["id"], second["contact"]["id"]})

    def test_living_study_and_appointment_use_bound_model_and_persist(self):
        first, second = self.create("甲"), self.create("乙")
        contact = first["contact"]["id"]
        self.client.patch(f"/emoi/v2/contacts/{contact}", headers=self.h, json={"model_route": "gpt"})
        with connect(self.path) as db:
            for owner, text in ((first, "本联系人的原话"), (second, "其他人的机密片段")):
                db.execute("""
                    INSERT INTO emoi_v2_messages(id,conversation_id,author,text,nonce,created_at)
                    VALUES(?,?,'human',?,?,?)
                """, (uuid4().hex, owner["conversation_id"], text, uuid4().hex, datetime.now(timezone.utc).isoformat()))
        endpoint = "/emoi/workspace/living/generate"
        brief = {"title": "雨夜", "outline": "散步后去看夜景", "opening": "准备好了吗？", "ending_trigger": "雨停",
                 "background": "背景-雨窗", "state": "平静"}
        card = {"title": "雨伞", "utterances": [
            {"speaker": "user", "english": "Is it still raining?", "translation": "还在下雨吗？"},
            {"speaker": "aion", "english": "Take my umbrella.", "translation": "带上我的伞。"},
        ], "vocabulary": [{"term": "umbrella", "ipa": "ʌmˈbrelə", "part_of_speech": "n.", "meaning": "伞"}]}
        answers = iter([
            "坏格式", json.dumps({"cards": [card] * 3}), json.dumps(brief),
            "雨停了。[DATE_BACKGROUND:背景-花园][DATE_END_READY]", '{"title":"雨停之后","summary":"一起看到了夜景。"}',
        ])
        prompts = []

        async def fake_reply(client, url, *, json, headers, **kwargs):
            self.assertTrue(url.endswith("/loop/living-generate"))
            self.assertEqual(headers["Authorization"], "Bearer test-only-owner")
            self.assertEqual(json["route"], "gpt")
            prompts.append(json["messages"])
            return httpx.Response(200, json={"text": next(answers)}, request=httpx.Request("POST", url))

        def step(name, row, **data):
            response = self.post(endpoint, {"operation": name, "contact_id": contact, "id": row["id"],
                                            "version": row["version"], **data})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["item"]

        with patch("httpx.AsyncClient.post", new=fake_reply):
            body = {"operation": "english", "contact_id": contact, "prompt": "在雨里", "use_history": True}
            self.assertEqual(self.client.post(endpoint, json=body).status_code, 401)
            self.assertEqual(self.post(endpoint, body).status_code, 422)
            pack = self.post(endpoint, body).json()["item"]
            self.assertIn("本联系人的原话", str(prompts[1]))
            self.assertNotIn("其他人的机密片段", str(prompts[1]))
            outline = self.post(endpoint, {"operation": "outline", "contact_id": contact, "prompt": "去花园"}).json()["item"]
            self.assertNotIn("本联系人的原话", str(prompts[2]))
            current = step("start", outline)
            self.assertEqual(self.post(endpoint, {
                "operation": "reply", "contact_id": contact, "id": current["id"], "version": outline["version"], "prompt": "走吧",
            }).status_code, 409)
            self.assertEqual(self.post(endpoint, {
                "operation": "reply", "contact_id": second["contact"]["id"], "id": current["id"], "version": current["version"], "prompt": "走吧",
            }).status_code, 422)
            current = step("reply", current, prompt="去散步")
            self.assertTrue(current["data"]["end_ready"])
            self.assertEqual(current["data"]["background"], "背景-花园")
            self.assertNotIn("DATE_BACKGROUND", current["content"])
            finished = step("finish", current)
            self.assertEqual(finished["data"]["stage"], "finished")
            self.assertEqual(json.loads(finished["content"])["summary"], "一起看到了夜景。")
        pack["data"]["learned"] = {"0": datetime.now(timezone.utc).isoformat()}
        marked = self.client.patch("/emoi/workspace/" + pack["id"], headers=self.h, json=pack)
        self.assertEqual(marked.status_code, 200, marked.text)
        feed = self.client.get("/emoi/workspace/family", headers=self.h).json()["items"]
        self.assertEqual(len(feed), 2)
        date_event = next(event for event in feed if event["kind"] == "date_complete")
        self.assertEqual((date_event["source_id"], date_event["detail"]), (finished["id"], ""))
        self.assertTrue(any("完成了 1 张" in event["title"] for event in feed))
        amended = self.client.patch("/emoi/workspace/" + finished["id"], headers=self.h,
                                    json={**finished, "title": "重新命名", "data": {**finished["data"], "completed_at": "2000-01-01"}}).json()["item"]
        self.assertEqual(amended["data"]["completed_at"], finished["data"]["completed_at"])

    def test_online_catalog_saves_source_id_and_rejects_untrusted_media(self):
        from backend import home_catalog
        endpoint = "/emoi/workspace/music"
        item = {"pageid": 21, "index": 1, "title": "File:City rain.ogg", "imageinfo": [{
            "url": "https://upload.wikimedia.org/audio.ogg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:City_rain.ogg",
            "mime": "application/ogg", "mediatype": "AUDIO", "extmetadata": {
                "Artist": {"value": "<b>Test artist</b>"}, "LicenseShortName": {"value": "CC BY 4.0"},
            },
        }]}
        untrusted = {**item, "pageid": 22, "imageinfo": [{**item["imageinfo"][0], "url": "https://example.test/not-a-source"}]}
        payload = {"query": {"pages": [untrusted, item]}}
        with patch.object(home_catalog.Catalog, "_read", new=AsyncMock(return_value=payload)) as provider:
            self.assertEqual(self.client.get(endpoint + "/search?q=rain").status_code, 401)
            found = self.client.get(endpoint + "/search?q=rain", headers=self.h).json()["tracks"]
            self.assertEqual([track["item_id"] for track in found], ["21"])
            self.assertEqual(found[0]["artist"], "Test artist")
            self.assertIn("filetype:audio", provider.await_args.args[1]["gsrsearch"])
            ident = endpoint + "/commons/21"
            saved = self.post(ident + "/save", {}).json()["item"]
            self.assertNotIn("audio_url", saved["data"])
            self.assertEqual(self.post(ident + "/save", {}).json()["item"]["id"], saved["id"])
            self.assertEqual(provider.await_args.args[1]["pageids"], "21")
            self.assertEqual(self.client.get(ident, headers=self.h).json()["track"]["license"], "CC BY 4.0")

    def test_guest_book_tokens_are_scoped_revocable_and_writes_are_idempotent(self):
        invites = "/emoi/guestbook/invites"
        visit = "/emoi/guestbook/visit"
        first = self.post(invites, {"alias": "朋友一", "hours": 24}).json()
        second = self.post(invites, {"alias": "朋友二", "hours": 24}).json()
        one, two = ({"Authorization": "Bearer " + row["secret"]} for row in (first, second))
        note = {"text": "第一条留言", "request_id": str(uuid4())}
        written = self.client.post(visit, json=note, headers=one)
        self.assertEqual(written.status_code, 200)
        self.assertEqual(self.client.post(visit, json=note, headers=one).json(), written.json())
        self.assertEqual(self.client.post(visit, json={**note, "text": "不同留言"}, headers=one).status_code, 409)
        self.assertEqual(self.client.get(visit, headers=two).json()["notes"], [])
        owner = invites + "/" + first["id"]
        self.assertEqual(self.client.get(owner, headers=one).status_code, 401)
        self.assertEqual(self.client.get("/emoi/workspace", headers=one).status_code, 401)
        self.assertNotIn(first["secret"], self.client.get(invites, headers=self.h).text)
        with sqlite3.connect(self.path) as db:
            self.assertNotEqual(db.execute("SELECT secret_hash FROM emoi_guest_invites WHERE id=?", (first["id"],)).fetchone()[0], first["secret"])
        self.assertEqual(self.post(owner + "/notes", {"text": "欢迎来玩", "request_id": str(uuid4())}).status_code, 200)
        self.assertEqual(len(self.client.get(visit, headers=one).json()["notes"]), 2)
        self.assertEqual(self.post(owner + "/close", {}).status_code, 200)
        self.assertEqual(self.client.get(visit, headers=one).status_code, 401)
        self.assertEqual(len(self.client.get(owner, headers=self.h).json()["notes"]), 2)

    def test_guest_ai_web_and_mcp_share_one_bounded_transcript(self):
        invites = "/emoi/guestbook/invites"
        visit = "/emoi/guestbook/visit"
        mcp = "/emoi/guestbook/mcp"
        created = self.create("会客联系人")
        contact = created["contact"]["id"]
        self.client.patch(f"/emoi/v2/contacts/{contact}", headers=self.h, json={"model_route": "gpt"})
        first = self.post(invites, {"alias": "访客", "ai_contact": contact, "ai_limit": 1}).json()
        second = self.post(invites, {"alias": "普通邀请"}).json()
        first_header = {"Authorization": "Bearer " + first["secret"]}
        second_header = {"Authorization": "Bearer " + second["secret"]}
        self.client.post(visit, headers=second_header, json={"text": "别的邀请的内容", "request_id": str(uuid4())})
        note = {"text": "你好，我来坐坐", "request_id": str(uuid4())}
        recorded = []

        async def answer(client, url, *, json, **kwargs):
            self.assertTrue(url.endswith("/loop/living-generate"))
            self.assertEqual(json["route"], "gpt")
            self.assertIn(note["text"], str(json["messages"]))
            self.assertNotIn("别的邀请的内容", str(json["messages"]))
            recorded.append(json)
            return httpx.Response(200, json={"text": "欢迎。"}, request=httpx.Request("POST", url))

        def rpc(headers, method, params=None):
            return self.client.post(mcp, headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})

        initialized = rpc(first_header, "initialize", {"protocolVersion": "2025-03-26"}).json()["result"]
        self.assertEqual(initialized["protocolVersion"], "2025-03-26")
        self.assertEqual(rpc({**first_header, "Origin": "https://other.test"}, "tools/list").status_code, 403)
        self.assertEqual(rpc({}, "tools/list").status_code, 401)
        self.assertEqual(len(rpc(second_header, "tools/list").json()["result"]["tools"]), 2)
        self.assertEqual(len(rpc(first_header, "tools/list").json()["result"]["tools"]), 3)

        with patch("httpx.AsyncClient.post", new=answer):
            result = self.client.post(visit + "/talk", headers=first_header, json=note)
            self.assertEqual(result.json()["reply"]["author"], "ai")
            same = rpc(first_header, "tools/call", {"name": "talk_to_host", "arguments": note}).json()["result"]
            self.assertEqual(json.loads(same["content"][0]["text"]), result.json())
            extra = self.client.post(visit + "/talk", headers=first_header,
                                     json={"text": "再聊一句", "request_id": str(uuid4())})
            self.assertEqual(extra.status_code, 429)
        self.assertEqual(len(recorded), 1)
        read = rpc(first_header, "tools/call", {"name": "read_guestbook"}).json()["result"]
        self.assertEqual([entry["text"] for entry in json.loads(read["content"][0]["text"])["notes"]], ["你好，我来坐坐", "欢迎。"])
        self.post(invites + "/" + first["id"] + "/close", {})
        self.assertEqual(rpc(first_header, "tools/list").status_code, 401)

    def test_pet_chat_persists_separate_history_and_keeps_failed_notes(self):
        first = self.create("甲")["contact"]["id"]
        second = self.create("乙")["contact"]["id"]
        for contact in (first, second):
            self.client.patch(f"/emoi/v2/contacts/{contact}", headers=self.h, json={"model_route": "gpt"})
        endpoint = "/emoi/workspace/play/pet"
        self.post(endpoint, {"version": 1, "action": "adopt", "name": "莓莓"})
        note = {"text": "和莓莓聊天", "request_id": str(uuid4()), "contact_id": first}

        async def answer(client, url, *, json, **kwargs):
            self.assertIn("莓莓", json["messages"][0]["content"])
            self.assertEqual(json["messages"][-1]["content"], note["text"])
            return httpx.Response(200, json={"text": "我在。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=answer):
            result = self.post(endpoint + "/chat", note)
            self.assertEqual(result.json(), {"status": "done", "reply": "我在。"})
        self.assertEqual(self.post(endpoint + "/chat", note).json(), result.json())
        self.assertEqual(self.client.get(endpoint + "/chat?contact_id=" + second, headers=self.h).json()["turns"], [])
        with patch("httpx.AsyncClient.post", side_effect=httpx.ConnectError("fixture unavailable")):
            failure = self.post(endpoint + "/chat", {**note, "request_id": str(uuid4()), "text": "停电了"})
        self.assertEqual(failure.json()["status"], "failed")
        history = self.client.get(endpoint + "/chat?contact_id=" + first, headers=self.h).json()["turns"]
        self.assertEqual([(row["text"], row["reply"]) for row in history], [(note["text"], "我在。"), ("停电了", None)])

    def test_play_round_commit_board_resume_and_pet_timeline(self):
        games = "/emoi/workspace/play/games"
        contact = self.create("小顾")["contact"]["id"]
        def start(kind):
            reply = self.post(games, {"kind": kind, "contact_id": contact, "topic": "一起玩"})
            self.assertEqual(reply.status_code, 200, reply.text)
            return reply.json()["game"]
        round_ = start("round")
        self.assertEqual(round_["data"], {"selection": "random"})
        self.assertNotIn("contact_hand", self.client.get(games, headers=self.h).text)
        endpoint = games + "/" + round_["id"] + "/move"
        result = self.post(endpoint, {"version": 1, "hand": "剪刀"}).json()["game"]
        self.assertEqual(result["data"]["owner_hand"], "剪刀")
        self.assertIn(result["data"]["contact_hand"], ["石头", "剪刀", "布"])
        self.assertEqual(self.post(endpoint, {"version": 1, "hand": "布"}).status_code, 409)
        grid = start("grid")
        endpoint = games + "/" + grid["id"] + "/move"
        move = self.post(endpoint, {"version": 1, "cell": 0}).json()["game"]
        self.assertEqual(move["data"]["board"][:5], ["X", None, None, None, "O"])
        loaded = next(game for game in self.client.get(games, headers=self.h).json()["games"] if game["id"] == grid["id"])
        self.assertEqual(move, loaded)
        self.assertEqual(self.post(endpoint, {"version": 2, "cell": 4}).status_code, 422)
        pet = "/emoi/workspace/play/pet"
        self.assertEqual(self.post(pet, {"version": 1, "action": "adopt", "name": "莓莓"}).status_code, 200)
        result = self.post(pet + "/care", {"version": 1, "action": "feed"}).json()["pet"]
        self.assertEqual(result["version"], 2)
        self.assertEqual(self.post(pet + "/care", {"version": 1, "action": "feed"}).status_code, 409)
        notes = self.client.get("/emoi/workspace/family", headers=self.h).json()["items"]
        self.assertEqual([item["title"] for item in notes], ["给莓莓喂了食"])

    def test_liar_dice_keeps_other_hands_hidden_until_a_versioned_challenge(self):
        route = "/emoi/workspace/play/games"
        first = self.create("甲")["contact"]["id"]
        second = self.create("乙")["contact"]["id"]
        payload = {"kind": "liar_dice", "contact_id": first, "second_contact_id": second}
        self.assertEqual(self.post(route, {**payload, "second_contact_id": first}).status_code, 422)
        with patch("backend.home_play.secrets.randbelow", return_value=0):
            reply = self.post(route, payload)
        self.assertEqual(reply.status_code, 200, reply.text)
        game = reply.json()["game"]
        move = route + "/" + game["id"] + "/move"
        self.assertEqual(game["data"]["dice"], [[1] * 5])
        self.assertEqual(self.post(move, {"version": 1, "challenge": True}).status_code, 422)
        raised = self.post(move, {"version": 1, "bid_quantity": 1, "bid_face": 1}).json()["game"]
        self.assertEqual([entry["seat"] for entry in raised["data"]["log"]], [0, 1, 2])
        self.assertEqual(raised["data"]["dice"], [[1] * 5])
        self.assertEqual(self.post(move, {"version": 2, "bid_quantity": 1, "bid_face": 1}).status_code, 422)
        self.assertEqual(self.post(move, {"version": 1, "challenge": True}).status_code, 409)
        settled = self.post(move, {"version": 2, "challenge": True}).json()["game"]
        self.assertEqual(settled["winner"], "contact")
        self.assertEqual(settled["data"]["dice"], [[1] * 5] * 3)
        self.assertEqual(settled["data"]["reveal"], {"challenger": 0, "winner": 2, "loser": 0, "actual": 15})
        self.assertEqual(self.post(move, {"version": 3, "challenge": True}).status_code, 409)
        latest = next(item for item in self.client.get(route, headers=self.h).json()["games"] if item["id"] == game["id"])
        self.assertEqual(latest, settled)

    def test_adventure_roll_and_saved_turns_are_authoritative(self):
        person = self.post("/emoi/v2/contacts", {"name": "主持人", "model_route": "gpt"}).json()["contact"]
        games = "/emoi/workspace/play/games"
        calls = []
        choices = [{"text": name, "approach": key} for key, name in
                   (("observe", "看月台"), ("improvise", "借一把伞"), ("connect", "问站长"))]

        def model(request):
            context = json.loads(json.loads(request.content)["messages"][-1]["content"])
            calls.append(context)
            if len(calls) == 2:
                return httpx.Response(200, json={"text": "这次不是有效的剧情"})
            scene = {"story": "海边小站" + str(len(calls)), "choices": [] if context["阶段"] == "结局" else choices}
            return httpx.Response(200, json={"text": json.dumps(scene, ensure_ascii=False)})

        real_client = httpx.AsyncClient
        with patch("backend.workspace.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(model), **kwargs)), patch("backend.home_adventure.roll", return_value=9):
            result = self.post(games, {"kind": "adventure", "contact_id": person["id"], "focus": "observe"})
            self.assertEqual(result.status_code, 200, result.text)
            game = result.json()["game"]
            self.assertNotIn("seed", game["data"])
            move = f"{games}/{game['id']}/move"
            self.assertEqual(self.client.post(move, json={"version": 1, "choice": 0}).status_code, 401)
            self.assertEqual(self.post(move, {"version": 1, "choice": True}).status_code, 422)
            self.assertEqual(self.post(move, {"version": 1, "choice": 0}).status_code, 502)
            saved = self.client.get(games, headers=self.h).json()["games"][0]
            self.assertEqual((saved["version"], saved["data"]["turns"]), (1, []))
            for version in range(1, 4):
                response = self.post(move, {"version": version, "choice": 0})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(self.post(move, {"version": version, "choice": 0}).status_code, 409)
            ended = response.json()["game"]
        self.assertEqual(ended["winner"], "owner")
        self.assertEqual(ended["data"]["choices"], [])
        self.assertEqual([(turn["face"], turn["bonus"], turn["success"]) for turn in ended["data"]["turns"]], [(9, 3, True)] * 3)
        self.assertEqual(calls[1], calls[2])
        self.assertEqual(calls[-1]["阶段"], "结局")
        self.assertEqual(self.client.get(games, headers=self.h).json()["games"][0], ended)

    def test_owner_profile_shares_only_with_approved_conversations_and_members(self):
        root, contacts = "/emoi/v2/conversations", "/emoi/v2/contacts"
        a = self.post(contacts, {"name": "甲", "model_route": "gpt"}).json()
        b = self.post(contacts, {"name": "乙", "model_route": "claude"}).json()
        c = self.post(contacts, {"name": "丙", "model_route": "default"}).json()
        alice, bob, carol = [item["contact"]["id"] for item in (a, b, c)]
        group = self.post(root, {"title": "共享群", "members": [alice, bob]}).json()["conversation"]["id"]
        elsewhere = self.post(root, {"title": "另一群", "members": [alice, bob]}).json()["conversation"]["id"]
        owner = "/emoi/v2/owner-profile"
        fields = {"name": "资料专用昵称", "boundaries": "请先问我"}
        calls = []

        def save(revision, *, for_groups=(), member_ids=None, data=fields, for_contacts=(alice,)):
            return self.client.put(owner, headers=self.h, json={
                "revision": revision, "fields": data, "contact_ids": for_contacts,
                "group_ids": for_groups, "group_members": member_ids or {},
            })

        def send(cid):
            calls.clear()
            result = self.post(f"{root}/{cid}/messages", {"text": "你好", "nonce": uuid4().hex})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertTrue(calls)
            return [call.get("owner_context") for call in calls]

        def generate(request):
            data = json.loads(request.content)
            calls.append(data)
            return httpx.Response(200, json={"text": "收到"})

        real_client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(generate), **kwargs)):
            self.assertEqual(self.client.get(owner).status_code, 401)
            fresh = self.client.get(owner, headers=self.h).json()
            self.assertEqual((fresh["revision"], fresh["contact_ids"], fresh["fields"]), (0, [], {}))
            self.assertEqual(send(a["conversation_id"]), [""])
            self.assertEqual(save(0, data={"name": "a" * 81}).status_code, 422)
            self.assertEqual(save(0).json()["revision"], 1)
            self.assertEqual(save(0).status_code, 409)
            self.assertIn("资料专用昵称", send(a["conversation_id"])[0])
            self.assertEqual(send(b["conversation_id"]), [""])
            self.assertEqual(send(group), ["", ""])

            snapshot = next(row["member_ids"] for row in fresh["groups"] if row["id"] == group)
            approved = save(1, for_groups=(group,), member_ids={group: snapshot})
            self.assertEqual(approved.status_code, 200, approved.text)
            self.assertTrue(all("资料专用昵称" in prompt for prompt in send(group)))
            self.assertEqual(send(elsewhere), ["", ""])
            calls.clear()
            self.assertEqual(self.post(f"{contacts}/{alice}/message-rules/run",
                                       {"mode": "moment", "photo": "text"}).status_code, 200)
            self.assertEqual(calls[-1]["owner_context"], "")

            modified = self.client.patch(f"{root}/{group}", headers=self.h, json={"members": [alice, carol]})
            self.assertEqual(modified.status_code, 200, modified.text)
            self.assertEqual(send(group), ["", ""])
            self.assertEqual(save(2, for_groups=(group,), member_ids={group: snapshot}).status_code, 409)
            current = self.client.get(owner, headers=self.h).json()
            listed = next(row for row in current["groups"] if row["id"] == group)
            self.assertTrue(listed["needs_review"])
            self.assertFalse(listed["shared"])
            self.assertEqual(sorted([alice, carol]), listed["member_ids"])
            self.assertEqual(save(2, for_contacts=()).status_code, 200)
            self.assertEqual(send(a["conversation_id"]), [""])

    def test_group_context_is_opt_in_and_only_applies_to_that_contacts_private_chat(self):
        a = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        b = self.post("/emoi/v2/contacts", {"name": "乙", "model_route": "claude"}).json()
        members = [a["contact"]["id"], b["contact"]["id"]]
        group = self.post("/emoi/v2/conversations", {"title": "群里的话", "members": members}).json()["conversation"]
        endpoints = [f"/emoi/v2/conversations/{ident}/messages" for ident in
                     (group["id"], a["conversation_id"], b["conversation_id"])]
        received = []

        def model(request):
            body = json.loads(request.content)
            received.append(body)
            return httpx.Response(200, json={"text": body["name"] + "的回答"})

        def send(endpoint, text):
            reply = self.post(endpoint, {"text": text, "nonce": uuid4().hex})
            self.assertEqual(reply.status_code, 200, reply.text)

        real_client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(model), **kwargs)):
            send(endpoints[0], "群里第一句话")
            send(endpoints[0], "群里后面的话")
            send(endpoints[1], "默认关闭")
            self.assertEqual(received[-1]["group_context"], [])
            profile_url = "/emoi/v2/contacts/" + members[0]
            self.assertEqual(self.client.patch(profile_url, headers=self.h,
                json={"profile": {"group_context_in_direct": True}}).status_code, 200)
            send(endpoints[1], "私聊试一下")
            context = received[-1]["group_context"]
            self.assertEqual([row["text"] for row in context], ["甲的回答", "群里后面的话", "甲的回答"])
            self.assertEqual({row["room"] for row in context}, {"群里的话"})
            self.assertNotIn("群里后面的话", [row["text"] for row in received[-1]["history"]])
            send(endpoints[2], "另一位联系人私聊")
            self.assertEqual(received[-1]["group_context"], [])
            send(endpoints[0], "继续群聊")
            self.assertTrue(all(not item["group_context"] for item in received[-2:]))
            self.assertNotIn("私聊试一下", [row["text"] for row in received[-1]["history"]])

    def test_kitchen_batch_weekly_override_and_audio_share_the_workspace(self):
        batch = "/emoi/workspace/ingredients/import"
        with self.subTest("batch validation and replay"):
            self.assertEqual(self.post(batch, {"text": "番茄 2 个\n库存格式不明"}).status_code, 422)
            empty = self.client.get("/emoi/workspace?kind=ingredient", headers=self.h)
            self.assertEqual(empty.json()["items"], [])
            for text in ("番茄 2 个\n鸡蛋 6 个", "番茄 3 个\n鸡蛋 6 个", "番茄 3 个\n鸡蛋 6 个"):
                self.assertEqual(self.post(batch, {"text": text}).status_code, 200)
            rows = self.client.get("/emoi/workspace?kind=ingredient", headers=self.h).json()["items"]
            self.assertEqual({item["title"]: item["data"]["amount"] for item in rows}, {"番茄": "3", "鸡蛋": "6"})
        with self.subTest("specific date override does not alter weekly rule"):
            day = "2026-12-07"
            base = {"kind": "routine", "title": "读书", "data": {"weekday": 0, "start": "08:00", "end": "09:00"}}
            weekly = self.post("/emoi/workspace", base).json()["item"]
            exception = {**base, "title": "读书推迟", "data": {
                "day": day, "date": day, "rule_id": weekly["id"], "start": "09:00", "end": "10:00",
            }}
            override = self.post("/emoi/workspace", exception)
            self.assertEqual(override.status_code, 200, override.text)
            self.assertEqual(self.post("/emoi/workspace", exception).status_code, 409)
            self.assertEqual(self.client.get(f"/emoi/workspace/routines?day={day}", headers=self.h).json()["items"][0]["start"], "09:00")
            self.assertEqual(self.client.get("/emoi/workspace/routines?day=2026-12-14", headers=self.h).json()["items"][0]["start"], "08:00")
        with self.subTest("authenticated audio upload"):
            upload = "/emoi/workspace/tracks/upload?name=track.mp3&title=Rain"
            content_type = {"Content-Type": "audio/mpeg"}
            self.assertEqual(self.client.post(upload, headers=content_type, content=b"sample").status_code, 401)
            audio = self.client.post(upload, headers={**self.h, **content_type}, content=b"sample")
            self.assertEqual(audio.status_code, 200, audio.text)
            key = audio.json()["item"]["data"]["upload"]
            self.assertEqual((self.uploads / key).read_bytes(), b"sample")

    def test_family_context_is_conversation_opt_in_and_persists_reply_sources(self):
        from datetime import datetime, timedelta
        from backend.home_schedule import ZONE

        first = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        second = self.post("/emoi/v2/contacts", {"name": "乙", "model_route": "claude"}).json()
        root = "/emoi/workspace"
        conv = f"/emoi/v2/conversations/{first['conversation_id']}"
        other = f"/emoi/v2/conversations/{second['conversation_id']}"
        settings = "/family-context"
        self.assertEqual(self.client.get(conv + settings).status_code, 401)
        self.assertFalse(self.client.get(conv + settings, headers=self.h).json()["enabled"])
        self.assertEqual(self.client.put(conv + settings, headers=self.h, json={"enabled": "true"}).status_code, 422)
        today = datetime.now(ZONE).date()
        trip = self.post(root, {"kind": "trip", "title": "海边旅行", "data": {
            "start": (today - timedelta(days=9)).isoformat(), "end": today.isoformat(), "destination": "码头",
        }}).json()["item"]
        yesterday = (today - timedelta(days=1)).isoformat()
        for title, owner, day in [
                ("一起看灯塔", "", yesterday), ("给乙的私密明信片", second["contact"]["id"], yesterday),
                ("一周以前的旅行照", "", (today - timedelta(days=8)).isoformat())]:
            response = self.client.put(f"{root}/trips/{trip['id']}/memories/{uuid4().hex}", headers=self.h,
                                       json={"title": title, "note": "做了记录", "contact_id": owner, "day": day, "version": 0})
            self.assertEqual(response.status_code, 200, response.text)
        self.post(root, {"kind": "wish", "title": "乙专属的已实现心愿",
                         "data": {"contact_id": second["contact"]["id"], "status": "fulfilled"}})
        requested = []

        async def model(client, url, *, json, **kwargs):
            requested.append(json["family_context"])
            return httpx.Response(200, json={"text": "最近发生了不少事。\n具体想聊哪一件？"},
                                  request=httpx.Request("POST", url))

        def send(path):
            response = self.post(path + "/messages", {"text": "最近有什么新鲜事？", "nonce": uuid4().hex})
            self.assertEqual(response.status_code, 200, response.text)

        with patch("httpx.AsyncClient.post", new=model):
            send(conv)
            self.assertEqual(requested[-1], [])
            self.assertTrue(self.client.put(conv + settings, headers=self.h, json={"enabled": True}).json()["enabled"])
            send(conv)
            self.assertEqual([item["title"] for item in requested[-1]], ["一起看灯塔"])
            self.assertNotIn("key", requested[-1][0])
            send(other)
            self.assertEqual(requested[-1], [])
        data = self.client.get(conv + "/messages", headers=self.h).json()["messages"]
        traced = [row for row in data if row.get("family_sources")]
        self.assertEqual(len(traced), 1)
        source = traced[0]["family_sources"][0]
        feed = self.client.get(root + "/family", headers=self.h, params={"start": yesterday, "end": yesterday}).json()["items"]
        self.assertEqual(source["key"], feed[0]["key"])
        self.assertEqual(source["date"], yesterday)
        self.assertFalse(self.client.put(conv + settings, headers=self.h, json={"enabled": False}).json()["enabled"])
        with patch("httpx.AsyncClient.post", new=model):
            send(conv)
        self.assertEqual(requested[-1], [])

    def test_wish_chat_card_updates_original_and_preserves_historical_content(self):
        first, second = self.create("甲"), self.create("乙")
        owner = first["contact"]["id"]
        group = self.post("/emoi/v2/conversations", {"title": "一家人",
                          "members": [owner, second["contact"]["id"]]}).json()["conversation"]["id"]
        root = "/emoi/workspace"
        group_chat = f"/emoi/v2/conversations/{group}/messages"
        direct = f"/emoi/v2/conversations/{first['conversation_id']}/messages"
        wish = self.post(root, {"kind": "wish", "title": "一起贴手账", "content": "用旅行捡到的票根"}).json()["item"]
        private = self.post(root, {"kind": "wish", "title": "私下的心愿", "data": {"contact_id": owner}}).json()["item"]

        def send(path, row):
            return self.post(path, {"nonce": uuid4().hex, "attachment": {
                "kind": "wish", "wish_id": row["id"], "version": row["version"], "detail": "伪造备注"}})

        self.assertEqual(send(group_chat, private).status_code, 403)
        self.assertEqual(send(direct, private).status_code, 200)
        message = send(group_chat, wish).json()["message"]
        alternate = send(direct, wish).json()["message"]
        self.assertEqual(message["attachment"]["detail"], wish["content"])
        self.assertEqual(message["attachment"]["status"], "active")
        url = f"{group_chat}/{message['id']}/wish"
        body = {"version": wish["version"], "status": "fulfilled"}
        self.assertEqual(self.client.patch(url, json=body).status_code, 401)
        self.assertEqual(self.client.patch(f"{direct}/{message['id']}/wish", headers=self.h, json=body).status_code, 404)
        changed = self.client.patch(url, headers=self.h, json=body).json()["message"]["attachment"]
        self.assertEqual(changed["status"], "fulfilled")
        self.assertEqual(self.client.patch(url, headers=self.h, json=body).status_code, 200)
        direct_rows = self.client.get(direct, headers=self.h).json()["messages"]
        self.assertEqual(next(row for row in direct_rows if row["id"] == alternate["id"])["attachment"]["status"], "fulfilled")
        feed = self.client.get(root + "/family", headers=self.h).json()["items"]
        self.assertTrue(any(item["kind"] == "wish_fulfilled" and item["source_id"] == wish["id"] for item in feed))
        self.assertEqual(send(group_chat, wish).status_code, 409)
        self.assertEqual(self.client.patch(url, headers=self.h, json={**body, "status": "active"}).status_code, 409)
        reopened = self.client.patch(url, headers=self.h, json={"version": changed["version"], "status": "active"}).json()
        self.assertEqual(reopened["message"]["attachment"]["status"], "active")
        current = next(item for item in self.client.get(root + "?kind=wish", headers=self.h).json()["items"] if item["id"] == wish["id"])
        self.assertEqual(self.client.patch(root + "/" + wish["id"], headers=self.h,
                         json={**current, "data": {**current["data"], "contact_id": owner}}).status_code, 200)
        self.assertEqual(self.client.patch(url, headers=self.h, json={"version": current["version"] + 1,
                                                     "status": "released"}).status_code, 409)
        older = self.client.get(group_chat, headers=self.h).json()["messages"][0]["attachment"]
        self.assertFalse(older["editable"])
        self.assertEqual(older["detail"], wish["content"])

    def test_trip_memories_link_album_room_chat_family_and_story(self):
        person, other = self.create("甲"), self.create("乙")
        owner = person["contact"]["id"]
        group = self.post("/emoi/v2/conversations", {"title": "一起旅行",
                          "members": [owner, other["contact"]["id"]]}).json()["conversation"]
        album = self.post("/emoi/v2/albums", {"name": "旅途相簿"}).json()["id"]
        upload = self.save_fixture_upload(b"picture", "trip.png", "image/png")
        photo_id = self.post(f"/emoi/v2/albums/{album}/photos", {"id": upload["url"].split("/")[-1]}).json()["id"]
        root = "/emoi/workspace"
        travel = self.post(root, {"kind": "trip", "title": "海边", "data":
                           {"start": "2026-12-06", "end": "2026-12-08", "destination": "码头"}}).json()["item"]
        entries = f"{root}/trips/{travel['id']}/memories"
        common, private = uuid4().hex, uuid4().hex
        shared = {"title": "风里的灯塔", "day": "2026-12-07", "note": "旧木门右侧有一枚铜铃",
                  "photo_ids": [photo_id], "contact_id": "", "version": 0}
        bound = {**shared, "title": "她留的明信片", "note": "今天才拆开", "contact_id": owner, "photo_ids": []}
        self.assertEqual(self.client.get(entries).status_code, 401)
        self.assertEqual(self.client.put(f"{entries}/{common}", headers=self.h,
                                         json={**shared, "photo_ids": [uuid4().hex]}).status_code, 422)

        def save(ident, body):
            result = self.client.put(f"{entries}/{ident}", headers=self.h, json=body)
            self.assertEqual(result.status_code, 200, result.text)
            return result.json()["item"]

        first = save(common, shared)
        self.assertEqual(save(common, shared)["version"], 1)
        second = save(private, bound)
        room = self.client.get(f"{root}/trip-memories", params={"contact_id": owner}, headers=self.h).json()["items"]
        self.assertEqual([row["id"] for row in room], [private])
        self.assertEqual(self.client.get(f"{root}/trip-memories", params={"contact_id": other["contact"]["id"]},
                                         headers=self.h).json()["items"], [])
        day_feed = self.client.get(f"{root}/family", headers=self.h,
                                   params={"start": shared["day"], "end": shared["day"]}).json()["items"]
        self.assertEqual([(row["kind"], row["title"]) for row in day_feed], [("trip_memory", shared["title"])])
        draft = self.post(root + "/stories/from-activity", {"kind": "trip_memory", "id": common}).json()["item"]
        self.assertIn(shared["note"], draft["content"])
        self.assertEqual(draft["data"]["activity_source"]["trip_id"], travel["id"])
        self.assertEqual(self.post(root + "/stories/from-activity",
                                   {"kind": "trip_memory", "id": private}).status_code, 403)

        group_chat = f"/emoi/v2/conversations/{group['id']}/messages"
        direct = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
        unauthorized = f"/emoi/v2/conversations/{other['conversation_id']}/messages"
        private_send = {"nonce": uuid4().hex, "attachment": {"kind": "trip_memory", "memory_id": private, "version": second["version"]}}
        self.assertEqual(self.post(group_chat, private_send).status_code, 403)
        self.assertEqual(self.post(unauthorized, private_send).status_code, 403)
        self.assertEqual(self.post(direct, private_send).status_code, 200)
        public_send = {"nonce": uuid4().hex, "text": "你也记得吗", "attachment":
                       {"kind": "trip_memory", "memory_id": common, "version": first["version"],
                        "note": "伪造回忆", "items": [{"kind": "image", "url": "https://example.test/forged"}]}}
        sent = self.post(group_chat, public_send).json()["message"]
        self.assertEqual(sent["attachment"]["note"], shared["note"])
        self.assertEqual(sent["attachment"]["message"], public_send["text"])
        self.assertTrue(sent["attachment"]["items"][0]["url"].endswith(upload["url"].split("/")[-1]))
        self.assertEqual(self.client.get(group_chat.removesuffix("/messages") + "/media", headers=self.h)
                         .json()["items"][0]["message_id"], sent["id"])
        self.assertEqual(self.post(group_chat, public_send).json()["message"]["id"], sent["id"])
        edited = save(common, {**shared, "version": 1, "note": "后来发现铜铃被取走了"})
        self.assertEqual([row["conversation_id"] for row in edited["mentions"]], [group["id"]])
        self.assertEqual(edited["mentions"][0]["message_id"], sent["id"])
        self.assertEqual(self.post(group_chat, {**public_send, "nonce": uuid4().hex}).status_code, 409)
        old = self.client.get(group_chat, headers=self.h).json()["messages"][0]["attachment"]
        self.assertEqual(old["note"], shared["note"])
        self.assertEqual(self.client.delete(f"{entries}/{common}", headers=self.h,
                                           params={"version": edited["version"]}).status_code, 200)
        self.assertEqual(self.client.get(f"{root}/trip-memories/{common}", headers=self.h).status_code, 404)
        self.assertEqual(self.client.get(group_chat, headers=self.h).json()["messages"][0]["attachment"], old)

    def test_trip_snapshot_stays_in_sent_conversation_and_family_completion_is_stable(self):
        root = "/emoi/workspace"
        item = {"kind": "trip", "title": "周末出行", "content": "带伞",
                "data": {"destination": "上海", "start": "2026-12-05", "end": "2026-12-06",
                         "stops": [{"day": "2026-12-06", "time": "13:00", "title": "去书店"},
                                   {"day": "2026-12-05", "title": "到达"}]}}
        invalid = {**item, "data": {**item["data"], "end": "2026-12-04"}}
        self.assertEqual(self.post(root, invalid).status_code, 422)
        trip = self.post(root, item).json()["item"]
        path = root + "/" + trip["id"]
        self.assertEqual([x["title"] for x in trip["data"]["stops"]], ["到达", "去书店"])
        a = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()["conversation_id"]
        b = self.post("/emoi/v2/contacts", {"name": "乙", "model_route": "claude"}).json()["conversation_id"]
        base = "/emoi/v2/conversations"
        send, other = f"{base}/{a}/messages", f"{base}/{b}/messages"
        histories = []

        def model(request):
            data = json.loads(request.content)
            histories.append(data["history"])
            return httpx.Response(200, json={"text": "收到。"})

        client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   client(transport=httpx.MockTransport(model), **kwargs)):
            payload = {"attachment": {"kind": "trip", "trip_id": trip["id"], "title": "伪造标题"}, "nonce": uuid4().hex}
            sent = self.post(send, payload)
            self.assertEqual(sent.status_code, 200, sent.text)
            message = sent.json()["message"]
            self.assertEqual(message["attachment"]["title"], "周末出行")
            self.assertNotIn("attachment", histories[0][-1])
            self.assertIn("去书店", histories[0][-1]["text"])
            self.assertEqual(self.post(other, {"text": "你好", "nonce": uuid4().hex}).status_code, 200)
            self.assertNotIn("去书店", histories[-1][-1]["text"])
            change_path = f"{root}/trips/{trip['id']}/stops/1"
            change = {"done": True, "version": trip["version"]}
            self.assertEqual(self.client.patch(change_path, json=change).status_code, 401)
            self.assertEqual(self.client.patch(change_path, headers=self.h, json={**change, "done": "true"}).status_code, 422)
            progress = self.client.patch(change_path, headers=self.h, json=change)
            self.assertEqual(progress.status_code, 200, progress.text)
            trip = progress.json()["item"]
            self.assertTrue(trip["data"]["stops"][1]["done"])
            self.assertEqual(self.client.patch(change_path, headers=self.h, json=change).status_code, 409)
            retry = self.client.patch(change_path, headers=self.h, json={**change, "version": trip["version"]})
            self.assertEqual(retry.json()["item"], trip)
            fresh = self.post(send, {**payload, "nonce": uuid4().hex}).json()["message"]
            self.assertTrue(fresh["attachment"]["stops"][1]["done"])
            self.assertFalse(message["attachment"]["stops"][1].get("done", False))
            completed = self.client.patch(path, headers=self.h, json={
                **trip, "title": "已完成的行程", "data": {**trip["data"], "status": "complete", "finished_at": "1990-01-01"}})
            self.assertEqual(completed.status_code, 200, completed.text)
            done = completed.json()["item"]
            amended = self.client.patch(path, headers=self.h, json={**done, "content": "改了备注"}).json()["item"]
            self.assertEqual(amended["data"]["finished_at"], done["data"]["finished_at"])
            self.assertNotEqual(amended["data"]["finished_at"], "1990-01-01")
            self.assertEqual(self.post(send, payload).json()["message"]["attachment"], message["attachment"])
            self.assertEqual(self.client.get(root + "/family", headers=self.h).json()["items"][0]["kind"], "trip_complete")

    def test_activity_draft_preserves_edits_and_published_book_shares_through_reading(self):
        base = "/emoi/workspace"
        source = base + "/stories/from-activity"
        film = self.post(base, {"kind": "cinema_entry", "title": "晚场", "content": "片尾下了一场雨",
                                "data": {"status": "finished"}}).json()["item"]
        body = {"id": film["id"], "kind": "cinema"}
        self.assertEqual(self.client.post(source, json=body).status_code, 401)
        draft = self.post(source, body).json()["item"]
        self.assertEqual(draft["content"], film["content"])
        edited = self.client.patch(base + "/" + draft["id"], headers=self.h, json={**draft, "content": "改成番外正文"}).json()["item"]
        self.assertEqual(self.post(source, body).json(), {"item": edited, "created": False})
        self.assertEqual(edited["data"]["activity_source"], body)
        published = self.post(f"{base}/stories/{draft['id']}/publish", {"version": edited["version"]}).json()["item"]
        feed = self.client.get(base + "/family", headers=self.h).json()["items"]
        self.assertEqual([(entry["kind"], entry["source_id"], entry["detail"]) for entry in feed],
                         [("story_published", published["id"], "")])
        contact = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        chat = f"/emoi/v2/conversations/{contact['conversation_id']}/messages"
        async def reply(client, url, **kwargs):
            return httpx.Response(200, json={"text": "来读。"}, request=httpx.Request("POST", url))
        with patch("httpx.AsyncClient.post", new=reply):
            sent = self.post(chat, {"nonce": uuid4().hex, "text": "一起读", "attachment": {
                "kind": "reading", "book_id": published["id"], "para": 0}})
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertEqual(sent.json()["message"]["attachment"]["excerpt"], "改成番外正文")

    def test_completed_adventure_opens_by_id_and_becomes_an_ordered_draft(self):
        from backend.emoi_contacts import connect

        route = "/emoi/workspace/play/games/archived-game"
        source = "/emoi/workspace/stories/from-activity"
        stamp = datetime.now(timezone.utc).isoformat()
        content = {"opening": "驿站开门", "turns": [{"action": "问路", "story": "拿到地图"}, {"action": "找月台", "story": "赶上末班车"}], "seed": "fixture"}
        with connect(self.path) as db:
            db.execute("INSERT INTO emoi_play_games VALUES(?,?,?,?,?,?,?,?,?,?)",
                       ("archived-game", "adventure", "peer", "甲", "雨夜车站", json.dumps(content), 3, None, stamp, stamp))
        body = {"id": "archived-game", "kind": "adventure"}
        self.assertEqual(self.post(source, body).status_code, 409)
        with connect(self.path) as db:
            db.execute("UPDATE emoi_play_games SET winner='owner' WHERE id='archived-game'")
        self.assertEqual(self.client.get(route).status_code, 401)
        game = self.client.get(route, headers=self.h).json()["game"]
        self.assertNotIn("seed", game["data"])
        draft = self.post(source, body).json()["item"]
        self.assertEqual(draft["content"].split("\n\n"), ["驿站开门", "行动 · 问路", "拿到地图", "行动 · 找月台", "赶上末班车"])
        feed = self.client.get("/emoi/workspace/family", headers=self.h).json()["items"]
        self.assertEqual([(entry["kind"], entry["source_id"]) for entry in feed], [("adventure_complete", "archived-game")])

    def test_story_editions_check_chapter_versions_and_keep_prior_books(self):
        root = "/emoi/workspace"
        story = self.post(root, {"kind": "journal", "title": "两章番外", "content": "引子",
                                 "data": {"emoi_story": True}}).json()["item"]
        item = {"kind": "story_chapter", "title": "回家", "content": "她推开门。",
                "data": {"story_id": story["id"], "number": 2}}
        second = self.post(root, item).json()["item"]
        self.assertEqual(self.post(root, item).status_code, 409)
        first = self.post(root, {**item, "title": "启程", "content": "她踏上火车。",
                                 "data": {**item["data"], "number": 1}}).json()["item"]
        routes = root + f"/stories/{story['id']}"
        versions = {first["id"]: first["version"], second["id"]: second["version"]}
        body = {"version": story["version"], "chapter_versions": versions}
        self.assertEqual(self.post(routes + "/publish", {"version": story["version"]}).status_code, 409)
        full = self.post(routes + "/publish", body).json()["item"]
        self.assertLess(full["content"].index("第1章"), full["content"].index("第2章"))
        one = self.post(routes + "/publish", {
            "version": story["version"], "chapter_id": second["id"], "chapter_versions": {second["id"]: second["version"]},
        }).json()["item"]
        self.assertEqual(one["content"], second["content"])
        self.assertEqual(one["data"]["source_chapter_id"], second["id"])
        self.assertIs(self.post(routes + "/publish", body).json()["created"], False)
        export = self.client.get(routes + "/export", headers=self.h, params={"chapter_id": first["id"]})
        self.assertIn("她踏上火车。", export.text)
        self.assertNotIn("她推开门。", export.text)
        changed = self.client.patch(root + "/" + second["id"], headers=self.h,
                                    json={**second, "content": "她推开蓝色的门。"}).json()["item"]
        self.assertEqual(self.post(routes + "/publish", body).status_code, 409)
        new = self.post(routes + "/publish", {**body, "chapter_versions": {**versions, changed["id"]: changed["version"]}}).json()["item"]
        self.assertNotEqual(new["id"], full["id"])
        self.assertNotIn("蓝色", full["content"])
        self.assertIn("蓝色", new["content"])
        self.assertEqual(self.client.delete(root + "/" + story["id"], headers=self.h,
                                           params={"version": story["version"]}).status_code, 200)
        self.assertEqual(self.client.get(root + "?kind=story_chapter", headers=self.h).json()["items"], [])
        self.assertEqual(len(self.client.get(root + "?kind=book", headers=self.h).json()["items"]), 3)

    def test_novel_writing_preview_and_confirmed_chapter_release(self):
        root = "/emoi/workspace"
        person = self.post("/emoi/v2/contacts", {"name": "旅人", "model_route": "gpt", "notes": "常规私聊设定"}).json()
        card = self.post(root, {"kind": "theater_card", "title": "列车员", "content": "口袋里有把银钥匙",
                                "data": {"player_role": "旅客"}}).json()["item"]
        story = self.post(root, {"kind": "journal", "title": "夜车", "content": "序言",
                                 "data": {"emoi_story": True, "story_outline": "调查不见的车厢"}}).json()["item"]
        first = self.post(root, {"kind": "story_chapter", "title": "出站", "content": "前一章的脚步声",
                                 "data": {"story_id": story["id"], "number": 1}}).json()["item"]
        second = self.post(root, {"kind": "story_chapter", "title": "寻找", "content": "第二章仍是草稿",
                                  "data": {"story_id": story["id"], "number": 2, "chapter_status": "draft"}}).json()["item"]
        path = root + "/stories/" + story["id"]
        proposal = {"contact_id": person["contact"]["id"], "card_id": card["id"], "version": story["version"],
                    "mode": "continue", "number": 2, "title": second["title"], "draft": second["content"],
                    "instructions": "由列车员开门"}
        proposals = []

        async def model(client, url, **kwargs):
            proposals.append(kwargs["json"])
            return httpx.Response(200, json={"text": "门向里开了。"}, request=httpx.Request("POST", url))

        self.assertEqual(self.client.post(path + "/writing", json=proposal).status_code, 401)
        self.assertEqual(self.post(path + "/writing", {**proposal, "version": 0}).status_code, 409)
        with patch("httpx.AsyncClient.post", new=model):
            custom = self.post(path + "/writing", proposal)
            self.assertEqual(custom.status_code, 200, custom.text)
            self.assertEqual(custom.json(), {"text": "门向里开了。", "author": "旅人"})
        self.assertEqual(proposals[0]["route"], "gpt")
        context = proposals[0]["messages"]
        self.assertIn("只输出新增的正文", context[0]["content"])
        for marker in ("银钥匙", "前一章的脚步声", "调查不见的车厢", "由列车员开门"):
            self.assertIn(marker, context[1]["content"])
        self.assertNotIn("常规私聊设定", str(context))
        self.assertEqual(self.client.get(root + "?kind=story_chapter", headers=self.h).json()["items"][0]["content"],
                         second["content"])
        self.assertEqual(self.client.get("/emoi/v2/conversations/" + person["conversation_id"] + "/messages",
                                         headers=self.h).json()["messages"], [])
        done_only = self.post(path + "/publish", {"version": story["version"],
                             "chapter_versions": {first["id"]: first["version"]}}).json()["item"]
        self.assertIn(first["content"], done_only["content"])
        self.assertNotIn(second["content"], done_only["content"])
        self.assertEqual(self.post(path + "/publish", {"version": story["version"], "chapter_id": second["id"],
                         "chapter_versions": {second["id"]: second["version"]}}).status_code, 409)
        self.assertNotIn(second["content"], self.client.get(path + "/export", headers=self.h).text)
        self.assertIn(second["content"], self.client.get(path + "/export", headers=self.h,
                      params={"include_drafts": True}).text)
        confirmed = self.client.patch(root + "/" + second["id"], headers=self.h,
                     json={**second, "data": {**second["data"], "chapter_status": "complete"}}).json()["item"]
        book = self.post(path + "/publish", {"version": story["version"], "chapter_id": confirmed["id"],
                         "chapter_versions": {confirmed["id"]: confirmed["version"]}}).json()["item"]
        self.assertEqual(book["content"], second["content"])
        self.assertEqual(book["data"]["epub"]["chapters"], [{"index": 0, "title": "第2章 寻找"}])

    def test_novel_illustration_attaches_to_its_original_edition(self):
        root = "/emoi/workspace"
        person = self.post("/emoi/v2/contacts", {"name": "画师", "model_route": "gpt",
                           "profile": {"image_connection": "pictures"}}).json()["contact"]
        story = self.post(root, {"kind": "journal", "title": "雨中车站", "content": "起笔",
                                 "data": {"emoi_story": True}}).json()["item"]
        chapter = self.post(root, {"kind": "story_chapter", "title": "等车", "content": "站台的蓝箱子。",
                                   "data": {"story_id": story["id"], "number": 1}}).json()["item"]
        path = root + "/stories/" + story["id"]
        art = path + "/chapters/" + chapter["id"] + "/art"
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jV2sAAAAASUVORK5CYII=")
        generated = []

        async def image(connection, prompt, reference):
            generated.append((connection, prompt, reference))
            return self.save_fixture_upload(png, "station.png", "image/png")

        self.creative_media["image"] = image
        request = {"contact_id": person["id"], "version": chapter["version"], "prompt": "站台插画"}
        self.assertEqual(self.client.get(art).status_code, 401)
        self.assertEqual(self.post(art, {**request, "version": 0}).status_code, 409)
        result = self.post(art, request)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.post(art, request).json(), result.json())
        self.assertEqual(len(generated), 1)
        self.assertIn(chapter["content"], generated[0][1])
        publish = {"version": story["version"], "chapter_versions": {chapter["id"]: chapter["version"]}}
        prior = self.post(path + "/publish", publish).json()["item"]
        self.assertEqual(prior["data"]["epub"]["images"], [
            {"file": result.json()["items"][0]["file"], "after": 1, "alt": "站台插画"}])
        doc = self.client.get(path + "/export", headers=self.h, params={"format": "docx"})
        self.assertEqual(doc.status_code, 200)
        with ZipFile(io.BytesIO(doc.content)) as word:
            xml = word.read("word/document.xml").decode()
            self.assertLess(xml.index("第1章 等车"), xml.index("<w:drawing>"))
            self.assertLess(xml.index("<w:drawing>"), xml.index(chapter["content"]))
        after = self.client.patch(root + "/" + chapter["id"], headers=self.h,
                                  json={**chapter, "content": "改成红色箱子。"}).json()["item"]
        self.assertEqual(self.client.get(art, headers=self.h).json()["items"], [])
        latest = self.post(path + "/publish", {**publish, "chapter_versions": {chapter["id"]: after["version"]}}).json()["item"]
        self.assertEqual(latest["data"]["epub"]["images"], [])
        books = self.client.get(root + "?kind=book", headers=self.h).json()["items"]
        self.assertEqual(next(row for row in books if row["id"] == prior["id"]), prior)

    def test_kitchen_proposals_survive_partial_failure_and_confirm_per_meal(self):
        contacts = "/emoi/v2/contacts"
        one = self.post(contacts, {"name": "甲", "model_route": "gpt"}).json()["contact"]["id"]
        two = self.post(contacts, {"name": "乙", "model_route": "claude"}).json()["contact"]["id"]
        base = "/emoi/workspace"
        self.assertEqual(self.post(base + "/ingredients/import", {"text": "鸡蛋 6 个"}).status_code, 200)
        day = "2026-12-05"
        proposals = base + "/kitchen/proposals"
        menu = base + "/kitchen/meals"
        lunch = menu + f"/{day}/lunch"
        args = {"day": day, "slot": "lunch", "contact_ids": [one, two]}
        ready = False
        seen = []

        def model(request):
            data = json.loads(request.content)
            seen.append(data)
            status = 503 if data["route"] == "claude" and not ready else 200
            return httpx.Response(status, json={"text": "番茄蛋汤\n煮 10 分钟" if data["route"] == "gpt" else "蒸蛋\n蒸 12 分钟"})

        client = httpx.AsyncClient
        with patch("backend.workspace.httpx.AsyncClient", side_effect=lambda **kwargs:
                   client(transport=httpx.MockTransport(model), **kwargs)):
            self.assertEqual(self.post(proposals, {**args, "contact_ids": [one, one]}).status_code, 422)
            batch = self.post(proposals, args).json()["results"]
            first = batch[0]["item"]
            self.assertEqual(batch[1]["contact_id"], two)
            self.assertIn("error", batch[1])
            self.assertEqual(len(seen), 2)
            self.assertEqual(seen[0]["messages"][1]["content"], seen[1]["messages"][1]["content"])
            self.assertEqual(first["data"], {"contact_id": one, "day": day, "slot": "lunch"})
            self.assertEqual(first["title"], "番茄蛋汤")
            ready = True
            second = self.post(proposals, {**args, "contact_ids": [two]}).json()["results"][0]["item"]

        def choose(endpoint, recipe, revision):
            return self.client.put(endpoint, headers=self.h, json={"recipe_id": recipe, "revision": revision})

        self.assertEqual(self.client.get(menu, params={"day": day}).status_code, 401)
        self.assertEqual(self.client.get(menu, headers=self.h, params={"day": "2026-02-31"}).status_code, 422)
        confirmed = choose(lunch, first["id"], 0).json()
        self.assertEqual((confirmed["revision"], confirmed["choice"]["contact"]), (1, "甲"))
        self.assertEqual(choose(lunch, first["id"], 0).json(), confirmed)
        self.assertEqual(choose(lunch, second["id"], 0).status_code, 409)
        self.assertEqual(choose(menu + f"/{day}/dinner", second["id"], 0).json()["choice"]["title"], "蒸蛋")
        self.assertEqual(self.client.delete(base + "/" + first["id"], headers=self.h,
                                           params={"version": first["version"]}).status_code, 200)
        slots = self.client.get(menu, headers=self.h, params={"day": day}).json()["meals"]
        self.assertEqual([(meal["slot"], (meal["choice"] or {}).get("title")) for meal in slots],
                         [("breakfast", None), ("lunch", "番茄蛋汤"), ("dinner", "蒸蛋")])
        items = self.client.get(base + "/family", headers=self.h).json()["items"]
        self.assertEqual({event["title"] for event in items}, {"选好了午餐", "选好了晚餐"})
        lunch_event = next(event for event in items if event["title"] == "选好了午餐")
        self.assertEqual(self.client.patch(lunch, json={"revision": 1, "cooked": True}).status_code, 401)
        cooked = self.client.patch(lunch, headers=self.h, json={"revision": 1, "cooked": True}).json()
        self.assertEqual(cooked["revision"], 2)
        self.assertTrue(cooked["choice"]["cooked_at"])
        self.assertEqual(self.client.patch(lunch, headers=self.h, json={"revision": 1, "cooked": False}).status_code, 409)
        events = self.client.get(base + "/family", headers=self.h).json()["items"]
        self.assertIn(lunch_event, events)
        self.assertTrue(any(event["kind"] == "meal_cooked" for event in events))

        room = self.post(contacts, {"name": "丙", "model_route": "gpt"}).json()["conversation_id"]
        path = f"/emoi/v2/conversations/{room}/messages"
        draft = {"nonce": uuid4().hex, "text": "一起吃", "attachment": {
            "kind": "meal", "day": day, "slot": "lunch", "revision": 1, "title": "伪造菜单"}}
        self.assertEqual(self.post(path, draft).status_code, 409)
        draft["attachment"]["revision"] = 2
        prompts = []

        async def reply(client, url, *, json, **kwargs):
            prompts.append(str(json["history"]))
            return httpx.Response(200, json={"text": "开饭。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=reply):
            sent = self.post(path, draft).json()["message"]
        self.assertEqual(sent["attachment"]["title"], "番茄蛋汤")
        self.assertIn("煮 10 分钟", prompts[0])
        self.assertNotIn("伪造菜单", prompts[0])
        self.assertEqual(choose(lunch, None, 2).json()["choice"], None)
        self.assertEqual(self.post(path, draft).json()["message"]["attachment"], sent["attachment"])
        self.assertEqual(choose(lunch, second["id"], 1).status_code, 409)
        self.assertEqual(len(self.client.get(base + "/family", headers=self.h).json()["items"]), 1)
        stock = self.client.get(base + "?kind=ingredient", headers=self.h).json()["items"]
        self.assertEqual(stock[0]["data"]["amount"], "6")

    def test_chat_stock_proposal_requires_owner_confirmation_and_original_inventory_version(self):
        person = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        other = self.post("/emoi/v2/contacts", {"name": "乙", "model_route": "claude"}).json()
        root = "/emoi/v2/conversations"
        path = f"{root}/{person['conversation_id']}/messages"
        group = self.post(root, {"title": "群", "members": [person["contact"]["id"], other["contact"]["id"]]})
        self.assertEqual(group.status_code, 200, group.text)
        group_path = f"{root}/{group.json()['conversation']['id']}/messages"
        batch = "/emoi/workspace/ingredients/import"
        stock_url = "/emoi/workspace?kind=ingredient"
        self.post(batch, {"text": "鸡蛋 6 个\n番茄 3 个"})
        seen = []

        def model(request):
            data = json.loads(request.content)
            seen.append(data["kitchen_stock"])
            return httpx.Response(200, json={"text": "你可以核对一下。", "stock_proposal": {"tag": "1", "amount": "4"}})

        def send(path, text):
            result = self.post(path, {"text": text, "nonce": uuid4().hex})
            self.assertEqual(result.status_code, 200, result.text)
            rows = self.client.get(path, headers=self.h).json()["messages"]
            return [row for row in rows if (row["attachment"] or {}).get("kind") == "stock_proposal"]

        def update(endpoint, action):
            return self.client.patch(endpoint, headers=self.h, json={"action": action})

        def stock():
            return {row["title"]: row for row in self.client.get(stock_url, headers=self.h).json()["items"]}

        client = httpx.AsyncClient
        prompt = "把厨房库存的鸡蛋改成还剩 4 个"
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   client(transport=httpx.MockTransport(model), **kwargs)):
            self.assertEqual(send(path, "我们吃什么？"), [])
            self.assertEqual(send(group_path, prompt), [])
            proposal = send(path, prompt)[0]
            self.assertEqual([value["title"] for value in seen[-1].values()], ["鸡蛋"])
            self.assertTrue(all(not context for context in seen[:-1]))
            self.assertEqual(stock()["鸡蛋"]["data"]["amount"], "6")
            url = f"{path}/{proposal['id']}/stock-proposal"
            self.assertEqual(self.client.patch(url, json={"action": "apply"}).status_code, 401)
            self.assertEqual(update(f"{group_path}/{proposal['id']}/stock-proposal", "apply").status_code, 404)
            self.assertEqual(update(url, "apply").json()["message"]["attachment"]["state"], "applied")
            snapshot = stock()["鸡蛋"]
            self.assertEqual(snapshot["data"]["amount"], "4")
            self.assertEqual(update(url, "apply").status_code, 200)
            self.assertEqual(stock()["鸡蛋"]["version"], snapshot["version"])
            self.post(batch, {"text": "鸡蛋 7 个"})
            older = send(path, prompt)[-1]
            self.post(batch, {"text": "鸡蛋 9 个"})
            conflict = f"{path}/{older['id']}/stock-proposal"
            self.assertEqual(update(conflict, "apply").status_code, 409)
            self.assertEqual(update(conflict, "dismiss").json()["message"]["attachment"]["state"], "dismissed")
            self.assertEqual(stock()["鸡蛋"]["data"]["amount"], "9")
            self.assertEqual(stock()["番茄"]["data"]["amount"], "3")

    def test_routine_reminder_follows_one_occurrence_and_delivers_once(self):
        import asyncio
        from datetime import datetime, timedelta
        from backend.home_schedule import ZONE

        person = self.create("甲")
        another = self.create("乙")
        group = self.post("/emoi/v2/conversations", {"title": "家庭", "members":
                          [person["contact"]["id"], another["contact"]["id"]]}).json()["conversation"]
        day = datetime.now(ZONE).date() + timedelta(days=2)
        workspace = "/emoi/workspace"
        api = workspace + "/schedule/reminders"
        routine_data = {"weekday": day.weekday(), "start": "09:00", "end": "10:00"}
        rule = self.post(workspace, {"kind": "routine", "title": "一起读书", "data": routine_data}).json()["item"]
        root = f"{api}/{rule['id']}/{day}"
        options = {"enabled": True, "target": f"group:{group['id']}", "lead": 15, "revision": 0}

        def put(payload):
            result = self.client.put(root, headers=self.h, json=payload)
            self.assertEqual(result.status_code, 200, result.text)
            return result.json()["item"]

        def record():
            return self.client.get(api, headers=self.h, params={"day": day.isoformat()}).json()["items"][0]

        self.assertEqual(self.client.get(api, params={"day": day.isoformat()}).status_code, 401)
        before = put(options)
        self.assertEqual(before["starts_at"] - before["due_at"], 900)
        self.assertEqual(self.client.put(root, headers=self.h, json=options).status_code, 409)
        self.assertEqual(put({**options, "revision": before["revision"]}), before)
        self.assertEqual(self.client.get(api, headers=self.h, params={"day": (day + timedelta(days=7)).isoformat()}).json()["items"], [])
        override = {"date": day.isoformat(), "rule_id": rule["id"], "start": "11:00", "end": "12:00"}
        moved = self.post(workspace, {"kind": "routine", "title": "上午共读", "data": override}).json()["item"]
        current = record()
        self.assertEqual((current["id"], current["due_at"]), (before["id"], before["due_at"] + 7200))
        tick = self.schedule["tick"]
        self.assertEqual(asyncio.run(tick(before["due_at"])), 0)
        patch = self.client.patch(f"{workspace}/{moved['id']}", headers=self.h,
                                  json={**moved, "data": {**override, "skipped": True}})
        self.assertEqual(patch.status_code, 200, patch.text)
        self.assertEqual(record()["state"], "cancelled")
        self.assertEqual(asyncio.run(tick(current["due_at"])), 0)
        restored = self.client.delete(f"{workspace}/{moved['id']}", headers=self.h,
                                      params={"version": patch.json()["item"]["version"]})
        self.assertEqual(restored.status_code, 200, restored.text)
        rescheduled = put({**options, "revision": record()["revision"]})
        self.assertEqual(rescheduled["due_at"], before["due_at"])
        self.assertEqual(asyncio.run(tick(rescheduled["due_at"])), 1)
        self.assertEqual(asyncio.run(tick(rescheduled["due_at"] + 15)), 0)
        self.assertEqual(record()["state"], "delivered")
        target = f"/emoi/v2/conversations/{group['id']}/messages"
        messages = self.client.get(target, headers=self.h).json()["messages"]
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["id"], record()["message_id"])
        self.assertIsNone(messages[0]["contact_id"])
        self.assertEqual(messages[0]["attachment"], {"kind": "routine_reminder", "title": "一起读书",
                         "day": day.isoformat(), "start": "09:00", "end": "10:00", "routine_id": rule["id"]})
        self.assertFalse(self.client.get(f"/emoi/v2/conversations/{person['conversation_id']}/messages",
                                         headers=self.h).json()["messages"])

    def test_copy_weekly_schedule_and_explicit_chat_context(self):
        from datetime import datetime
        from backend import home_schedule

        root = "/emoi/workspace"
        weekday = {"weekday": 0, "start": "23:00", "end": "23:50"}
        first = self.post(root, {"kind": "routine", "title": "共读", "data": weekday}).json()["item"]
        self.post(root, {"kind": "routine", "title": "私下安排", "scope": "gpt", "data": weekday})
        self.post(root, {"kind": "routine", "title": "单天", "data": {"date": "2026-12-07", "start": "21:00", "end": "22:00"}})
        self.post(root, {"kind": "routine", "title": "夜间日程", "data": {"weekday": 1, "start": "00:30", "end": "01:30"}})
        self.post(root, {"kind": "routine", "title": "太晚的安排", "data": {"weekday": 1, "start": "03:00", "end": "04:00"}})
        copy = root + "/schedule/copy-weekly"
        self.assertEqual(self.post(copy, {"from": 0, "to": [0]}).status_code, 422)
        self.assertEqual(self.post(copy, {"from": 0, "to": [1, 2, 2]}).json(), {"created": 2})
        self.assertEqual(self.post(copy, {"from": 0, "to": [1, 2]}).json(), {"created": 0})
        custom = self.client.patch(root + "/" + first["id"], headers=self.h, json={**first, "title": "更新后的共读"})
        self.assertEqual(custom.status_code, 200, custom.text)
        copies = self.client.get(root + "?kind=routine&scope=shared", headers=self.h).json()["items"]
        self.assertEqual({row["data"]["weekday"] for row in copies if row["title"] == "共读"}, {1, 2})
        stamp = datetime(2026, 12, 7, 23, 30, tzinfo=home_schedule.ZONE)

        def context():
            with sqlite3.connect(self.path) as db:
                db.row_factory = sqlite3.Row
                return home_schedule.upcoming(db, stamp)

        self.assertIsNone(context())
        settings = root + "/schedule/settings"
        self.assertEqual(self.client.put(settings, headers=self.h, json={"revision": 0, "share": True}).status_code, 200)
        current = context()
        self.assertEqual([item["title"] for item in current["active"]], ["更新后的共读"])
        self.assertEqual([item["title"] for item in current["upcoming"]], ["夜间日程"])
        adjusted = self.post(root, {"kind": "routine", "title": "略过", "data": {"rule_id": first["id"],
                             "date": "2026-12-07", "start": "23:00", "end": "23:50", "skipped": True}})
        self.assertEqual(adjusted.status_code, 200, adjusted.text)
        self.assertEqual(context()["active"], [])
        self.assertEqual(self.client.put(settings, headers=self.h, json={"revision": 0, "share": False}).status_code, 409)
        self.assertEqual(self.client.put(settings, headers=self.h, json={"revision": 1, "share": False}).status_code, 200)
        self.assertIsNone(context())

    def test_kitchen_preferences_and_inventory_follow_chat_opt_in(self):
        first = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        second = self.post("/emoi/v2/contacts", {"name": "乙", "model_route": "claude"}).json()
        chats = "/emoi/v2/conversations"
        group = self.post(chats, {"title": "厨房", "members": [first["contact"]["id"], second["contact"]["id"]]}).json()
        base = "/emoi/workspace"
        prefs = base + "/kitchen/preferences"
        self.assertEqual(self.client.get(prefs).status_code, 401)
        self.assertEqual(self.client.get(prefs, headers=self.h).json()["revision"], 0)
        self.post(base + "/ingredients/import", {"text": "鸡蛋 6 个\n番茄 2 个"})
        saved = self.client.put(prefs, headers=self.h,
                                json={"notes": "两人份，不吃香菜", "chat_enabled": True, "revision": 0})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.client.put(prefs, headers=self.h,
                                         json={"notes": "旧页面", "chat_enabled": False, "revision": 0}).status_code, 409)
        seen = []

        async def model(client, url, *, json, **kwargs):
            seen.append(json)
            return httpx.Response(200, json={"text": "番茄炒蛋\n翻炒五分钟"},
                                  request=httpx.Request("POST", url))

        def ask(path, text):
            answer = self.post(path, {"text": text, "nonce": uuid4().hex})
            self.assertEqual(answer.status_code, 200, answer.text)

        direct = f"{chats}/{first['conversation_id']}/messages"
        group_messages = f"{chats}/{group['conversation']['id']}/messages"
        with patch("httpx.AsyncClient.post", new=model):
            proposal = self.post(base + "/kitchen/proposals", {"day": "2026-12-05", "slot": "lunch",
                                 "contact_ids": [first["contact"]["id"]], "prompt": "今天吃清淡一点"})
            self.assertEqual(proposal.json()["results"][0]["item"]["title"], "番茄炒蛋")
            self.assertIn("两人份，不吃香菜", str(seen[-1]["messages"]))
            self.assertIn("今天吃清淡一点", str(seen[-1]["messages"]))
            ask(direct, "冰箱里还有多少鸡蛋？")
            self.assertEqual(seen[-1]["kitchen_inventory"]["items"][0],
                             {"title": "鸡蛋", "amount": "6", "unit": "个", "storage": "fridge"})
            offset = len(seen)
            ask(group_messages, "冰箱里还有什么？")
            self.assertTrue(seen[offset:])
            self.assertTrue(all(entry["kitchen_inventory"]["items"] and not entry["kitchen_stock"] for entry in seen[offset:]))
            ask(direct, "在厨房见？")
            self.assertIsNone(seen[-1]["kitchen_inventory"])
            self.client.put(prefs, headers=self.h, json={**saved.json(), "chat_enabled": False})
            ask(direct, "把厨房库存的鸡蛋改成 4 个，冰箱还有什么？")
            self.assertIsNone(seen[-1]["kitchen_inventory"])
            self.assertFalse(seen[-1]["kitchen_stock"])

    def test_chat_recipe_card_and_seven_day_menu_reuse(self):
        person = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        base = "/emoi/workspace"
        menu = base + "/kitchen/meals"
        before, today = "2026-11-30", "2026-12-05"
        item = self.post(base, {"kind": "meal_plan", "title": "煎蛋", "content": "小火两分钟",
                                "data": {"contact_id": person["contact"]["id"], "day": before, "slot": "breakfast"}}).json()["item"]
        path = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
        wire = {"kind": "meal_proposal", "recipe_id": item["id"], "recipe_version": item["version"],
                "day": before, "slot": "breakfast", "recipe": "伪造做法"}

        async def model(client, url, *, json, **kwargs):
            if "history" in json:
                self.assertIn("尚未确认的菜谱提案", str(json["history"]))
                self.assertNotIn("伪造做法", str(json["history"]))
            return httpx.Response(200, json={"text": "想试试这道。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=model):
            rejected = self.post(path, {"nonce": uuid4().hex, "attachment": {**wire, "recipe_version": 2}})
            self.assertEqual(rejected.status_code, 409)
            sent = self.post(path, {"nonce": uuid4().hex, "attachment": wire}).json()["message"]
        self.assertEqual(sent["attachment"]["recipe"], item["content"])
        self.assertEqual(sent["attachment"]["note"], "")
        self.assertEqual(self.client.get(menu, headers=self.h, params={"day": before}).json()["meals"][0]["choice"], None)
        source = f"{menu}/{before}/breakfast"
        chosen = self.client.put(source, headers=self.h, json={"recipe_id": item["id"],
                                 "recipe_version": item["version"], "revision": 0}).json()
        self.assertEqual(chosen["choice"]["title"], "煎蛋")
        self.client.patch(source, headers=self.h, json={"cooked": True, "revision": chosen["revision"]})
        self.client.put(f"{menu}/2026-11-28/dinner", headers=self.h, json={"recipe_id": item["id"], "revision": 0})
        self.client.delete(base + "/" + item["id"], headers=self.h, params={"version": item["version"]})
        history = menu + "/history"
        self.assertEqual(self.client.get(history, params={"through": today}).status_code, 401)
        past = self.client.get(history, headers=self.h, params={"through": today}).json()
        self.assertEqual(past["start"], "2026-11-29")
        self.assertEqual([meal["day"] for meal in past["meals"]], [before])
        reference = {"day": before, "slot": "breakfast", "revision": past["meals"][0]["revision"]}
        endpoint = f"{menu}/{today}/dinner"
        payload = {"revision": 0, "copy_from": reference}
        copied = self.client.put(endpoint, headers=self.h, json=payload)
        self.assertEqual(copied.status_code, 200, copied.text)
        self.assertEqual(copied.json()["choice"]["content"], item["content"])
        self.assertNotIn("cooked_at", copied.json()["choice"])
        self.assertEqual(self.client.put(endpoint, headers=self.h, json=payload).status_code, 409)
        self.assertTrue(self.client.get(menu, headers=self.h, params={"day": before}).json()["meals"][0]["choice"]["cooked_at"])
        events = self.client.get(base + "/family", headers=self.h).json()["items"]
        self.assertTrue(any(entry["kind"] == "meal_chosen" and entry["source_id"] == f"{today}:dinner" for entry in events))

    def test_contact_reactions_and_intentional_read_do_not_create_empty_replies(self):
        person = self.create("甲")
        contact = person["contact"]["id"]
        self.client.patch(f"/emoi/v2/contacts/{contact}", headers=self.h,
                          json={"model_route": "gpt", "profile": {"message_emoji_reaction": True, "autonomous_no_reply": True}})
        messages = f"/emoi/v2/conversations/{person['conversation_id']}/messages"

        async def fake_reply(client, url, *, json, **kwargs):
            replies = {"emoji_reaction": "❤️", "quiet_read": True} if json["allow_quiet_read"] else {"text": "答复。"}
            return httpx.Response(200, json=replies, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=fake_reply):
            for content in ("今天路上好漂亮", "你能帮我查一下？"):
                self.assertEqual(self.post(messages, {"text": content, "nonce": uuid4().hex}).status_code, 200)
        result = self.client.get(messages, headers=self.h).json()["messages"]
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0]["delivery"], "read_without_reply")
        self.assertEqual(result[0]["contact_reaction"], "❤️")
        self.assertEqual(result[2]["text"], "答复。")

    def test_call_command_does_not_match_negation_or_discussion(self):
        self.assertEqual(owner_call_request("老公…打电话…"), "voice")
        self.assertEqual(owner_call_request("给我打个视频通话"), "video")
        for message in ("不要给我打电话", "你说过要打电话", "我刚打了个电话", "什么是视频通话？", "‘给我打电话’"):
            self.assertIsNone(owner_call_request(message))

    def test_owner_can_like_unlike_and_comment_once_per_nonce(self):
        post_id = str(uuid4())
        path = "/emoi/v2/moments"
        self.assertEqual(self.post(path, {"id":post_id,"text":"今天天气好"}).status_code, 200)
        like, comment = f"{path}/{post_id}/like", f"{path}/{post_id}/comments"
        self.assertEqual(self.client.put(like, json={"liked":True}).status_code, 401)
        self.assertEqual(self.client.put(like, headers=self.h, json={"liked":"yes"}).status_code, 422)
        for _ in range(2):
            self.assertTrue(self.client.put(like, headers=self.h, json={"liked":True}).json()["liked_by_me"])
        body = {"id": str(uuid4()), "text": "我也喜欢"}
        self.assertEqual(self.client.post(comment, json=body).status_code, 401)
        for _ in range(2):
            response = self.post(comment, body)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(len(response.json()["my_comments"]), 1)
        self.assertEqual(self.post(comment, {**body, "text":"不同评论"}).status_code, 409)
        self.assertFalse(self.client.put(like, headers=self.h, json={"liked":False}).json()["liked_by_me"])
        post = self.client.get(path, headers=self.h).json()["posts"][0]
        self.assertFalse(post["liked_by_me"])
        self.assertEqual(post["my_comments"][0]["text"], body["text"])

    def test_ai_stickers_and_model_initiated_calls(self):
        created = self.create("甲")
        ident = created["contact"]["id"]
        endpoint = f"/emoi/v2/contacts/{ident}"
        self.client.patch(endpoint, headers=self.h, json={"model_route": "gpt"})
        rules = endpoint + "/message-rules"
        self.assertEqual(self.client.put(rules, headers=self.h, json={"calls": True}).status_code, 200)
        stored = "att-" + uuid4().hex[:14] + ".gif"
        (self.uploads / stored).write_bytes(b"test gif")
        sticker = "a" * 64
        result = self.post("/emoi/v2/stickers/shared", {
            "id": sticker, "name": "抱抱", "pack": "日常", "upload": stored,
        })
        self.assertEqual(result.status_code, 200, result.text)
        library = self.client.get("/emoi/v2/stickers/shared", headers=self.h)
        self.assertEqual(library.headers["cache-control"], "no-store")
        self.assertEqual(library.json()["items"][0]["attachment"]["url"], "/uploads/" + stored)
        self.assertEqual(self.client.patch("/emoi/v2/stickers/shared/" + sticker, headers=self.h,
                          json={"description": "小猫张开双手求抱抱"}).status_code, 200)
        messages = "/emoi/v2/conversations/" + created["conversation_id"] + "/messages"

        async def fake_reply(client, url, *, json, **kwargs):
            self.assertTrue(json["can_call"])
            is_call = json["history"][-1]["text"] == "抱抱 视频"
            self.assertEqual(json["stickers"][0]["id"], sticker)
            self.assertEqual(json["stickers"][0]["description"], "小猫张开双手求抱抱")
            raw = "接电话 【表情包：抱抱】【视频通话】" if is_call else "[表情包:抱抱]"
            reply = decode(raw, sticker_options(json["stickers"]), calls=json["can_call"])
            return httpx.Response(200, json=reply, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=fake_reply):
            for value in ("表情", "抱抱 视频"):
                sent = self.post(messages, {"text": value, "nonce": uuid4().hex})
                self.assertEqual(sent.status_code, 200, sent.text)
        rows = self.client.get(messages, headers=self.h).json()["messages"]
        self.assertEqual(rows[1]["attachment"]["kind"], "sticker")
        inbox = self.client.get("/emoi/v2/call-inbox", headers=self.h)
        self.assertEqual(inbox.headers["cache-control"], "no-store")
        invite = inbox.json()["invite"]
        self.assertEqual(invite["mode"], "video")
        self.assertGreater(invite["remaining_seconds"], 0)
        self.assertEqual(invite["id"], rows[3]["id"])
        self.assertEqual(rows[4]["attachment"]["url"], rows[1]["attachment"]["url"])
        answer = self.client.patch("/emoi/v2/call-inbox/" + invite["id"], headers=self.h, json={"action":"accept"})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertIsNone(self.client.get("/emoi/v2/call-inbox", headers=self.h).json()["invite"])

    def test_manual_moment_uses_bound_contact_and_skips_phantom_user_message(self):
        created = self.create("甲")
        ident = created["contact"]["id"]
        endpoint = f"/emoi/v2/contacts/{ident}"
        self.client.patch(endpoint, headers=self.h, json={"model_route": "gpt"})

        async def fake_reply(client, url, *, json, **kwargs):
            self.assertEqual(json["initiative"], "moment")
            self.assertEqual(json["history"], [])
            self.assertEqual(json["route"], "gpt")
            self.assertEqual(json["moment_photo"], "text")
            return httpx.Response(200, json={"text": "今晚看到了月亮。", "image_prompt": "月亮"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=fake_reply):
            result = self.post(endpoint + "/message-rules/run", {"mode": "moment", "photo": "text"})
        self.assertEqual(result.status_code, 200, result.text)
        required = self.post(endpoint + "/message-rules/run", {"mode": "moment", "photo": "image"})
        self.assertEqual(required.status_code, 422)
        feed = self.client.get("/emoi/v2/moments", headers=self.h).json()["posts"]
        self.assertEqual(feed[0]["contact_id"], ident)
        self.assertEqual(feed[0]["text"], "今晚看到了月亮。")
        self.assertIsNone(feed[0]["attachment"])

    def test_followup_delay_and_midnight_quiet_window(self):
        config = {**DEFAULTS, "threshold": 20, "quiet_start": "23:00", "quiet_end": "07:00", "zone": "UTC"}
        self.assertIsNone(followup_delay(config, 19))
        self.assertEqual(followup_delay(config, 20), 600)
        self.assertEqual(followup_delay(config, 60), 307.5)
        self.assertEqual(followup_delay(config, 100), 15)
        self.assertTrue(is_quiet(config, datetime(2026, 11, 15, 1, tzinfo=timezone.utc).timestamp()))
        self.assertFalse(is_quiet(config, datetime(2026, 11, 15, 7, tzinfo=timezone.utc).timestamp()))

    def test_offline_scheduler_delivers_one_message_and_one_reaction(self):
        created = self.create("甲")
        ident = created["contact"]["id"]
        endpoint = f"/emoi/v2/contacts/{ident}"
        self.client.patch(endpoint, headers=self.h, json={"model_route": "gpt"})
        rules = endpoint + "/message-rules"
        config = {"idle": True, "calls": True, "idle_minutes": 1, "quiet": False,
                  "reactions": True, "like_chance": 100, "comment_chance": 100, "comment_delay": 0}
        self.assertEqual(self.client.put(rules, headers=self.h, json=config).status_code, 200)
        with connect(self.path) as db:
            db.execute("UPDATE emoi_message_rules SET saved=?", (time.time() - 120,))
        self.assertEqual(self.post("/emoi/v2/moments", {"id": str(uuid4()), "text": "今天去散步"}).status_code, 200)

        async def fake_reply(client, url, *, json, **kwargs):
            self.assertEqual(json["history"], [])
            if json["initiative"] == "idle":
                reply = {"text": "想给你打电话", "call": "voice"}
            else:
                self.assertEqual(json["initiative"], "reaction")
                self.assertEqual(json["moment_text"], "今天去散步")
                reply = {"text": "下次一起走走"}
            return httpx.Response(200, json=reply, request=httpx.Request("POST", url))

        class StopWatch(Exception):
            pass

        async def stop(_):
            raise StopWatch

        with patch("httpx.AsyncClient.post", new=fake_reply), patch("backend.emoi_contacts.asyncio.sleep", new=stop):
            with self.assertRaises(StopWatch):
                asyncio.run(self.runtime["watch"]())
        invite = self.client.get("/emoi/v2/call-inbox", headers=self.h).json()["invite"]
        self.assertEqual(invite["mode"], "voice")
        self.assertEqual(self.client.get(rules, headers=self.h).json()["count"], 1)
        feed = self.client.get("/emoi/v2/moments", headers=self.h).json()["posts"]
        self.assertEqual(feed[0]["reactions"], [{"name": "甲", "liked": 1, "comment": "下次一起走走"}])

    def test_requires_owner_secret_even_for_lists(self):
        self.assertEqual(self.client.get("/emoi/v2/contacts").status_code,401)
        self.assertEqual(self.client.get("/emoi/v2/conversations").status_code,401)
        self.assertEqual(self.client.post("/emoi/v2/contacts",json={"name":"X"}).status_code,401)

    def test_two_contacts_never_share_identity_or_direct_messages(self):
        p=self.create("甲"); q=self.create("乙")
        a,b=p["contact"],q["contact"]
        self.assertNotEqual(a["id"],b["id"])
        self.assertNotEqual(a["memory_namespace"],b["memory_namespace"])
        self.assertNotEqual(a["desire_namespace"],b["desire_namespace"])
        self.assertNotEqual(p["conversation_id"],q["conversation_id"])
        self.assertFalse(a["connected"])
        route="/emoi/v2/conversations/"+p["conversation_id"]+"/messages"
        sent=self.post(route,{"text":"只有甲能看见这句话","nonce":"n"+uuid4().hex})
        self.assertEqual(sent.status_code,200,sent.text)
        self.assertFalse(sent.json()["model_dispatched"])
        first=self.client.get(route,headers=self.h).json()
        self.assertEqual(len(first["messages"]),1)
        other=self.client.get("/emoi/v2/conversations/"+q["conversation_id"]+"/messages",headers=self.h).json()
        self.assertEqual(other["messages"],[])
        self.assertFalse(other["model_connected"])

    def test_group_never_created_implicitly_and_members_only_user_choice(self):
        a=self.create("甲")["contact"]
        b=self.create("乙")["contact"]
        initial=self.client.get("/emoi/v2/conversations",headers=self.h).json()["conversations"]
        self.assertEqual(sum(x["kind"]=="group" for x in initial),0)
        group=self.post("/emoi/v2/conversations",{"title":"自建群","members":[a["id"],b["id"]]})
        self.assertEqual(group.status_code,200,group.text)
        data=group.json()["conversation"]
        self.assertEqual(set(data["members"]),{a["id"],b["id"]})
        self.assertNotEqual(data["memory_namespace"],a["memory_namespace"])
        self.assertNotEqual(data["memory_namespace"],b["memory_namespace"])
        self.assertEqual(self.post("/emoi/v2/conversations",{"title":"假群聊","members":["gpt"]}).status_code,422)
        patched=self.client.patch("/emoi/v2/conversations/"+data["id"],headers=self.h,json={"title":"自建新群","members":[b["id"]]})
        self.assertEqual(patched.status_code,200,patched.text)
        self.assertEqual(patched.json()["conversation"]["members"],[b["id"]])

    def test_namespace_cannot_be_changed_and_no_alias_crossover(self):
        a=self.create("第一位")["contact"]
        pid=a["id"]
        patched=self.client.patch("/emoi/v2/contacts/"+pid,headers=self.h,json={
            "name":"重命名","model_route":"private-model-name",
            "memory_namespace":"contact:other", "desire_namespace":"desire:other"})
        self.assertEqual(patched.status_code,200,patched.text)
        obj=patched.json()["contact"]
        self.assertEqual(obj["memory_namespace"],a["memory_namespace"])
        self.assertEqual(obj["desire_namespace"],a["desire_namespace"])
        self.assertEqual(obj["name"],"重命名")
        self.assertFalse(obj["memory_connected"])
        self.assertFalse(obj["desire_connected"])

    def test_message_nonce_idempotent_and_not_spoofable_as_ai(self):
        p=self.create("私人")["conversation_id"]
        url="/emoi/v2/conversations/"+p+"/messages"
        body={"text":"保存我自己的输入","nonce":"n"+uuid4().hex,"author":"contact","delivery":"delivered"}
        a=self.post(url,body)
        b=self.post(url,body)
        self.assertEqual(a.status_code,200,a.text)
        self.assertTrue(b.json()["already_saved"])
        self.assertEqual(a.json()["message"]["author"],"human")
        self.assertEqual(a.json()["message"]["delivery"],"stored_not_delivered")
        self.assertEqual(len(self.client.get(url,headers=self.h).json()["messages"]),1)

    def test_media_messages_round_trip_and_preserve_conversation_isolation(self):
        direct = self.create("甲")
        other = self.create("乙")
        url = "/emoi/v2/conversations/" + direct["conversation_id"] + "/messages"
        remote = "/emoi/v2/conversations/" + other["conversation_id"] + "/messages"
        for kind, suffix, mime in [
            ("image", "jpg", "image/jpeg"), ("sticker", "gif", "image/gif"),
            ("voice", "m4a", "audio/mp4"),
        ]:
            stored = "att-" + uuid4().hex[:14] + "." + suffix
            (self.uploads / stored).write_bytes(b"test media bytes")
            body = {"attachment": {"id": stored, "kind": kind, "url": "https://invalid.example"},
                    "nonce": uuid4().hex}
            response = self.post(url, body)
            self.assertEqual(response.status_code, 200, response.text)
            attachment = response.json()["message"]["attachment"]
            self.assertEqual((attachment["kind"], attachment["mime"]), (kind, mime))
            self.assertEqual(attachment["url"], "/uploads/" + stored)
            self.assertTrue(self.post(url, body).json()["already_saved"])
        invalid = {"attachment": {"id": stored, "kind": "image"}, "nonce": uuid4().hex}
        self.assertEqual(self.post(url, invalid).status_code, 422)
        rows = self.client.get(url, headers=self.h).json()["messages"]
        self.assertEqual([row["attachment"]["kind"] for row in rows], ["image", "sticker", "voice"])
        self.assertEqual(self.client.get(remote, headers=self.h).json()["messages"], [])

    def test_location_and_moments_require_owner_and_validate_inputs(self):
        url = "/emoi/v2/moments"
        self.assertEqual(self.client.get(url).status_code, 401)
        ident = str(uuid4())
        self.assertEqual(self.post(url, {"id": ident, "text": "今天见"}).status_code, 200)
        self.assertEqual(self.post(url, {"id": ident, "text": "今天见"}).status_code, 200)
        self.assertEqual(len(self.client.get(url, headers=self.h).json()["posts"]), 1)
        self.assertEqual(self.client.delete(url + "/" + ident, headers=self.h).status_code, 200)
        self.assertEqual(self.client.get(url, headers=self.h).json()["posts"], [])
        cid = self.create("甲")["conversation_id"]
        path = f"/emoi/v2/conversations/{cid}/messages"
        request = {"nonce": uuid4().hex, "attachment": {"kind": "location", "latitude": 31.25, "longitude": 121.5}}
        self.assertEqual(self.post(path, request).json()["message"]["attachment"], request["attachment"])
        request["attachment"]["latitude"] = 95
        self.assertEqual(self.post(path, request).status_code, 422)

    def test_owner_can_publish_a_photo_without_text(self):
        path = "/emoi/v2/moments"
        stored = "att-" + uuid4().hex[:14] + ".png"
        (self.uploads / stored).write_bytes(b"test photo")
        result = self.post(path, {"id": str(uuid4()), "photo_id": stored})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["post"]["attachment"]["url"], "/uploads/" + stored)
        self.assertEqual(self.client.get(path, headers=self.h).json()["posts"][0]["text"], "")
        self.assertEqual(self.post(path, {"id": str(uuid4()), "photo_id": "https://example.org/img"}).status_code, 422)

    def test_shared_photos_and_profile_survive_an_edit(self):
        saved = "att-" + uuid4().hex[:14] + ".png"
        (self.uploads / saved).write_bytes(b"image fixture")
        result = self.post("/emoi/v2/contacts", {
            "name": "角色", "profile": {"avatar": saved, "character": saved, "worldbook": "*\n常驻条目"},
        }).json()
        ident = result["contact"]["id"]
        self.assertEqual(result["contact"]["profile"]["avatar"]["url"], "/uploads/" + saved)
        changed = self.client.patch("/emoi/v2/contacts/" + ident, headers=self.h, json={"name":"新名"}).json()
        self.assertEqual(changed["contact"]["profile"], result["contact"]["profile"])
        album = self.post("/emoi/v2/albums", {"name":"人物相册"}).json()
        self.assertEqual(self.client.get("/emoi/v2/albums").status_code, 401)
        response = self.post(f'/emoi/v2/albums/{album["id"]}/photos', {"id": saved, "contact_id": ident})
        self.assertEqual(response.status_code, 200, response.text)
        photos = self.client.get("/emoi/v2/albums", headers=self.h).json()["photos"]
        self.assertEqual(photos[0]["contact_id"], ident)
        target = f'/emoi/v2/albums/photos/{photos[0]["id"]}'
        self.assertEqual(self.client.patch(target, json={"favorite": True}).status_code, 401)
        self.assertEqual(self.client.patch(target, headers=self.h, json={"favorite": True}).json(), {"favorite": True})
        photos = self.client.get("/emoi/v2/albums", headers=self.h).json()["photos"]
        self.assertTrue(photos[0]["favorite"])

    def test_room_wake_goes_only_to_opted_in_contact(self):
        from backend.emoi_contacts import connect, now, store_wake_message

        profile = {"proactive_enabled": True, "desire_scope": "gpt"}
        bound = self.post("/emoi/v2/contacts", {"name": "指定角色", "profile": profile}).json()
        other = self.create("其他角色")
        duplicate = self.post("/emoi/v2/contacts", {"name": "第二个角色", "profile": profile})
        self.assertEqual(duplicate.status_code, 409)
        with connect(str(Path(self.tmp.name) / "emoi-v2-test.db")) as db:
            self.assertIsNone(store_wake_message(db, "claude", "wake-1", "有人在吗", now()))
            self.assertEqual(store_wake_message(db, "gpt", "wake-1", "有人在吗", now())["title"], "指定角色")
            self.assertIsNone(store_wake_message(db, "gpt", "wake-1", "有人在吗", now()))
        for room, expected in ((bound, 1), (other, 0)):
            rows = self.client.get("/emoi/v2/conversations/" + room["conversation_id"] + "/messages",
                                   headers=self.h).json()["messages"]
            self.assertEqual(len(rows), expected)

    def test_proactive_opt_in_and_event_idempotency(self):
        info = self.create("角色")
        url = "/emoi/v2/contacts/" + info["contact"]["id"]
        payload = {"event_id":"fixture-event", "text":"忙完了", "mode":"video_invite"}
        self.assertEqual(self.post(url + "/proactive", payload).status_code, 403)
        result = self.client.patch(url, headers=self.h, json={"profile":{"proactive_enabled":True}})
        self.assertEqual(result.status_code, 200, result.text)
        sent = self.post(url + "/proactive", payload).json()
        self.assertFalse(sent["duplicate"])
        again = self.post(url + "/proactive", payload).json()
        self.assertEqual(again, {"id": sent["id"], "duplicate": True})
        route = "/emoi/v2/conversations/" + info["conversation_id"] + "/messages"
        rows = self.client.get(route, headers=self.h).json()["messages"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["attachment"], {"kind":"call_invite", "mode":"video"})

    def test_wake_can_ring_and_publish_a_moment_as_the_bound_contact(self):
        from backend.emoi_contacts import connect, now, store_wake_message

        person = self.post("/emoi/v2/contacts", {"name": "角色", "profile": {
            "proactive_enabled": True, "desire_scope": "gpt",
        }}).json()["contact"]
        video = {"contact_id": person["id"], "mode": "video_invite",
                 "attachment": {"kind": "call_invite", "mode": "video"}}
        moment = {"contact_id": person["id"], "mode": "moment"}
        path = str(Path(self.tmp.name) / "emoi-v2-test.db")
        with connect(path) as db:
            notice = store_wake_message(db, "gpt", "fixture-ring", "想打视频", now(), video)
            self.assertIn("视频", notice["body"])
            self.assertIsNotNone(store_wake_message(db, "gpt", "fixture-moment", "出去走走", now(), moment))
            self.assertIsNone(store_wake_message(db, "gpt", "fixture-moment", "出去走走", now(), moment))
        inbox = "/emoi/v2/call-inbox"
        self.assertEqual(self.client.get(inbox).status_code, 401)
        invite = self.client.get(inbox, headers=self.h).json()["invite"]
        self.assertEqual((invite["name"], invite["mode"]), ("角色", "video"))
        answer = self.client.patch(inbox + "/" + invite["id"], headers=self.h, json={"action": "accept"})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertIsNone(self.client.get(inbox, headers=self.h).json()["invite"])
        rows = self.client.get("/emoi/v2/moments", headers=self.h).json()["posts"]
        self.assertEqual([(row["author"], row["text"]) for row in rows], [("角色", "出去走走")])

    def test_sticker_zip_preserves_group_and_skips_non_images(self):
        import base64
        import io
        from zipfile import ZipFile

        archive = io.BytesIO()
        image = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jX1YAAAAASUVORK5CYII=")
        with ZipFile(archive, "w") as zipped:
            zipped.writestr("亲亲/小猫.png", image)
            zipped.writestr("__MACOSX/ignored.png", image)
            zipped.writestr("README.txt", "说明")
        route = "/emoi/v2/stickers/unpack"
        self.assertEqual(self.client.post(route, content=archive.getvalue()).status_code, 401)
        response = self.client.post(route, headers=self.h, content=archive.getvalue())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["stickers"], [{
            "name": "小猫.png", "pack": "亲亲", "mime": "image/png",
            "data": base64.b64encode(image).decode("ascii"),
        }])

    def test_sticker_manifest_updates_an_existing_image_without_overwriting_its_description(self):
        import hashlib
        import io
        import json
        from zipfile import ZipFile
        from backend.emoi_autonomy import catalog

        image = b"GIF89a" + b"fixture"
        ident = hashlib.sha256(image).hexdigest()
        stored = "att-" + uuid4().hex[:14] + ".gif"
        (self.uploads / stored).write_bytes(image)
        route = "/emoi/v2/stickers/shared"
        self.assertEqual(self.post(route, {"id": ident, "name": "tt.gif", "pack": "images", "upload": stored}).status_code, 200)
        self.assertEqual(self.client.patch(route + "/" + ident, headers=self.h,
                                          json={"description": "手写的梗概"}).status_code, 200)
        archive = io.BytesIO()
        with ZipFile(archive, "w") as zipped:
            zipped.writestr("images/tt.gif", image)
            zipped.writestr("manifest.json", json.dumps({"stickers": [{
                "file": "images/tt.gif", "title": "找老婆", "category": "想念", "tags": ["找你", "想你"],
            }]}))
        importer = "/emoi/v2/stickers/import-zip"
        self.assertEqual(self.client.post(importer, content=archive.getvalue()).status_code, 401)
        self.assertEqual(self.client.post(importer, headers=self.h, content=archive.getvalue()).json(),
                         {"total": 1, "linked": 1, "added": 0, "updated": 1, "repaired": 0})
        self.assertEqual(self.client.post(importer, headers=self.h, content=archive.getvalue()).json()["updated"], 0)
        row = self.client.get(route, headers=self.h).json()["items"][0]
        self.assertEqual((row["name"], row["pack"], row["tags"], row["description"]),
                         ("找老婆", "想念", ["找你", "想你"], "手写的梗概"))
        self.assertEqual(row["attachment"]["url"], "/uploads/" + stored)
        (self.uploads / stored).unlink()
        self.assertEqual(self.client.post(importer, headers=self.h, content=archive.getvalue()).json()["repaired"], 1)
        self.assertEqual((self.uploads / stored).read_bytes(), image)
        with connect(self.path) as db:
            self.assertEqual(catalog(db, "今天想你了")[0]["tags"], ["找你", "想你"])
            self.assertEqual(catalog(db, "今天几点"), [])
            for index in range(58):
                db.execute("INSERT INTO emoi_shared_stickers(id,name,pack,tags,attachment) VALUES(?,?,?,?,?)",
                           (f"{index:064x}", f"收藏{index:02d}", "测试", '["标签"]', "{}"))
            entries = catalog(db, "发表情包")
            self.assertEqual(len(sticker_options(entries)), 59)
            from backend.emoi_autonomy import named_sticker_request
            exact, explicit = named_sticker_request("发一张『找老婆』的表情包给我", entries)
            self.assertTrue(explicit)
            self.assertEqual(exact["id"], ident)
            self.assertEqual(named_sticker_request("发一张『没有这张』的表情包给我", entries), (None, True))
        self.assertEqual(len(list(self.uploads.iterdir())), 1)

    def test_contact_can_switch_between_named_api_and_subscription(self):
        named = "api:" + uuid4().hex
        new = self.post("/emoi/v2/contacts", {"name": "测试", "model_route": named}).json()
        path = "/emoi/v2/contacts/" + new["contact"]["id"]
        chat = "/emoi/v2/conversations/" + new["conversation_id"] + "/messages"
        bindings = []
        real_client = httpx.AsyncClient

        def reply(request):
            import json
            bindings.append(json.loads(request.content)["route"])
            return httpx.Response(200, json={"text": "你好"})

        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(reply), **kwargs)):
            self.assertTrue(self.post(chat, {"text": "第一次", "nonce": uuid4().hex}).json()["model_dispatched"])
            update = self.client.patch(path, headers=self.h, json={"model_route": "chatgpt-plan"})
            self.assertEqual(update.json()["contact"]["model_route"], "chatgpt-plan")
            self.assertTrue(self.post(chat, {"text": "第二次", "nonce": uuid4().hex}).json()["model_dispatched"])
        self.assertEqual(bindings, [named, "chatgpt-plan"])

    def test_worldbooks_trigger_globally_or_for_bound_contact(self):
        url = "/emoi/v2/worldbooks"

        def entry(text, *, always=False, enabled=True, keys="灯塔"):
            return {"text": text, "keys": keys, "always": always, "enabled": enabled}

        def book(name, entries, *, global_=False, enabled=True):
            response = self.post(url, {"name": name, "entries": entries, "is_global": global_, "enabled": enabled})
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()["book"]["id"]

        shared = book("公共", [entry("公共规则", always=True), entry("彩色灯塔"), entry("停用条目", always=True, enabled=False)], global_=True)
        personal = book("个人", [entry("私有规则", always=True)])
        book("停用书", [entry("停用内容", always=True)], global_=True, enabled=False)
        self.assertEqual(self.client.get(url).status_code, 401)
        first = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt",
                              "profile": {"worldbook_ids": [shared, personal]}}).json()
        second = self.post("/emoi/v2/contacts", {"name": "乙", "model_route": "gpt"}).json()
        captured = []
        real_client = httpx.AsyncClient

        def reply(request):
            import json
            captured.append(json.loads(request.content)["worldbook_section"])
            return httpx.Response(200, json={"text": "收到"})

        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(reply), **kwargs)):
            for contact, text in ((first, "去看灯塔"), (second, "出门")):
                chat = "/emoi/v2/conversations/" + contact["conversation_id"] + "/messages"
                self.post(chat, {"nonce": uuid4().hex, "text": text})
        self.assertEqual(captured[0].count("公共规则"), 1)
        self.assertIn("彩色灯塔", captured[0])
        self.assertIn("私有规则", captured[0])
        self.assertIn("公共规则", captured[1])
        for word in ("停用条目", "停用内容", "私有规则", "彩色灯塔"):
            self.assertNotIn(word, captured[1])
        self.assertEqual(self.client.delete(url + "/" + personal, headers=self.h).status_code, 200)
        rows = self.client.get("/emoi/v2/contacts", headers=self.h).json()["contacts"]
        updated = next(row for row in rows if row["id"] == first["contact"]["id"])
        self.assertEqual(updated["profile"]["worldbook_ids"], [shared])

    def test_call_reply_lookup_returns_only_the_requested_turn(self):
        new = self.post("/emoi/v2/contacts", {"name": "联系人", "model_route": "gpt"}).json()
        chat = "/emoi/v2/conversations/" + new["conversation_id"] + "/messages"
        call_modes = []
        real_client = httpx.AsyncClient

        def reply(request):
            import json
            call_modes.append(json.loads(request.content)["call_mode"])
            return httpx.Response(200, json={"text": "收到"})

        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(reply), **kwargs)):
            first = self.post(chat, {"text": "通话", "nonce": uuid4().hex, "call_mode": "voice"}).json()
            self.post(chat, {"text": "后续聊天", "nonce": uuid4().hex})
        result = self.client.get(chat, headers=self.h, params={"reply_to": first["message"]["id"]}).json()
        self.assertEqual(call_modes, ["voice", ""])
        self.assertEqual([row["text"] for row in result["messages"]], ["通话", "收到"])
        self.assertFalse(result["replying"])

    def test_stop_call_reply_keeps_waiting_chat_and_ignores_other_conversations(self):
        owner = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        other = self.post("/emoi/v2/contacts", {"name": "乙", "model_route": "gpt"}).json()
        room = "/emoi/v2/conversations/" + owner["conversation_id"]
        foreign = "/emoi/v2/conversations/" + other["conversation_id"]

        async def exercise():
            started = asyncio.Event()
            cancelled = asyncio.Event()

            async def model(client, url, *, json, **kwargs):
                if not json["call_mode"]:
                    return httpx.Response(200, json={"text": "聊天继续。"}, request=httpx.Request("POST", url))
                started.set()
                try:
                    await asyncio.Future()
                finally:
                    cancelled.set()

            with patch("httpx.AsyncClient.post", new=model):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                             base_url="http://emoi.test", headers=self.h) as client:
                    async def post(path, payload):
                        return await client.request("POST", path, json=payload)

                    job = asyncio.create_task(post(room + "/messages", {
                        "text": "通话原话", "nonce": uuid4().hex, "call_mode": "video"}))
                    try:
                        await asyncio.wait_for(started.wait(), 2)
                        call = (await client.get(room + "/messages")).json()["messages"][-1]["id"]
                        await post(room + "/messages", {"text": "排队聊天", "nonce": uuid4().hex})
                        other_stop = await post(foreign + "/reply-control", {"action": "stop", "call_message_id": call})
                        self.assertEqual(other_stop.json()["stopped_messages"], 0)
                        self.assertFalse(cancelled.is_set())
                        stop = await post(room + "/reply-control", {"action": "stop", "call_message_id": call})
                        self.assertEqual(stop.json()["stopped_messages"], 1)
                        await asyncio.wait_for(job, 2)
                        self.assertTrue(cancelled.is_set())
                        state = (await client.get(room + "/messages")).json()
                        self.assertTrue(state["queued"])
                        self.assertEqual([row["delivery"] for row in state["messages"]], ["stopped", "queued"])
                        advance = await post(room + "/reply-control", {"action": "now"})
                        self.assertEqual(advance.status_code, 200)
                        history = (await client.get(room + "/messages")).json()["messages"]
                        self.assertEqual([row["text"] for row in history], ["通话原话", "排队聊天", "聊天继续。"])
                    finally:
                        job.cancel()
                        await asyncio.gather(job, return_exceptions=True)

        asyncio.run(exercise())

    def test_group_initiative_uses_each_model_and_archives_only_to_group_space(self):
        import json

        members = []
        for name, model in (("谢临川", "gpt"), ("沈知予", "claude")):
            person = self.post("/emoi/v2/contacts", {
                "name": name, "model_route": model, "profile": {"ob_server": "ob-space-one"}
            }).json()
            members.append(person["contact"]["id"])
        group = self.post("/emoi/v2/conversations", {
            "kind": "group", "title": "群", "members": members,
            "profile": {"group_idle_minutes": 5, "ob_server": "ob-space-three"},
        }).json()["conversation"]
        cid = group["id"]
        chat = "/emoi/v2/conversations/" + cid + "/messages"
        with connect(self.path) as db:
            db.execute("UPDATE emoi_v2_conversations SET updated_at='2000-01-01T00:00:00+00:00' WHERE id=?", (cid,))
        requests, archive = [], []
        real_client = httpx.AsyncClient

        def loop(request):
            data = json.loads(request.content)
            if request.url.path == "/loop/group-recall":
                self.assertEqual(data, {"server": "ob-space-three", "conversation_id": cid, "query": ""})
                return httpx.Response(200, json={"status": "read", "rows": [{"text": "本群之前约过看电影"}]})
            if request.url.path == "/loop/contact-archive":
                self.assertEqual(data["server"], "ob-space-three")
                archive.extend(data["messages"])
                return httpx.Response(200, json={"ok": True})
            requests.append(data)
            if data["route"] == "gpt":
                return httpx.Response(200, json={"text": "晚上好"})
            self.assertEqual(data["history"][-1]["text"], "晚上好")
            return httpx.Response(200, json={"skip": True})

        async def drain():
            task = asyncio.create_task(self.runtime["delivery_watch"]())
            try:
                for _ in range(90):
                    if len(requests) == 2 and archive:
                        break
                    await asyncio.sleep(0.04)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(loop), **kwargs)):
            asyncio.run(drain())
        self.assertEqual([data["route"] for data in requests], ["gpt", "claude"])
        self.assertTrue(all(data["initiative"] == "group_idle" and not data["profile"]["ob_server"]
                            for data in requests))
        self.assertTrue(all(data["group"]["archive"] == [{"text": "本群之前约过看电影"}] for data in requests))
        self.assertEqual([(row["role"], row["speaker"], row["text"]) for row in archive],
                         [("assistant", "谢临川", "晚上好")])
        self.assertEqual([row["text"] for row in self.client.get(chat, headers=self.h).json()["messages"]], ["晚上好"])

    def test_group_history_and_scoped_ob_receipt(self):
        person = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        group = self.post("/emoi/v2/conversations", {
            "title": "群", "members": [person["contact"]["id"]], "profile": {"ob_server": "ob-group"},
        }).json()["conversation"]
        chat = f"/emoi/v2/conversations/{group['id']}"
        direct = f"/emoi/v2/conversations/{person['conversation_id']}"
        received = []

        def loop(request):
            payload = json.loads(request.content)
            received.append((request.url.path, payload))
            if request.url.path == "/loop/group-recall":
                self.assertEqual(request.headers["authorization"], "Bearer test-only-owner")
                return httpx.Response(200, json={"status": "empty", "rows": []})
            return httpx.Response(200, json={"text": "可以"})

        real_client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(loop), **kwargs)):
            self.post(direct + "/messages", {"text": "暗号仅在私聊", "nonce": uuid4().hex})
            text = "回忆『暗号』，还有今天的安排。"
            sent = self.post(chat + "/messages", {"text": text, "nonce": uuid4().hex})
            self.assertEqual(sent.status_code, 200, sent.text)
        scoped = [data for route, data in received if route == "/loop/group-recall"]
        self.assertEqual(scoped, [{"server": "ob-group", "conversation_id": group["id"], "query": "暗号"}])
        self.assertEqual(self.client.get(chat + "/group-history").status_code, 401)
        self.assertEqual(self.client.get(direct + "/group-history", headers=self.h).status_code, 404)
        found = self.client.get(chat + "/group-history", headers=self.h, params={"q": "暗号"}).json()["rows"]
        self.assertEqual([(row["text"], row["ob_status"]) for row in found], [(text, {"archive": "pending", "read": "empty"})])

    def test_reality_device_status_opt_in_and_removal(self):
        route = "/emoi/reality/devices"
        device = str(uuid4())
        self.assertEqual(self.client.get(route).status_code, 401)
        self.assertEqual(self.client.get(route, headers=self.h).json(), {"devices": []})
        self.assertEqual(self.client.patch(f"{route}/{device}", headers=self.h, json={}).status_code, 404)
        self.assertEqual(self.post(route, {"id": device, "label": "手机", "latitude": 31}).status_code, 422)
        for _ in range(2):
            self.assertEqual(self.post(route, {"id": device, "label": " 手机 "}).json(), {"id": device})
        updated = self.client.patch(f"{route}/{device}", headers=self.h, json={"battery": 65, "charging": True})
        self.assertEqual(updated.status_code, 200)
        actual, = self.client.get(route, headers=self.h).json()["devices"]
        self.assertEqual((actual["label"], actual["battery"], actual["charging"], actual["recent"]), ("手机", 65, True, True))
        with connect(self.path) as db:
            db.execute("UPDATE emoi_reality_devices SET last_seen=0")
        self.assertFalse(self.client.get(route, headers=self.h).json()["devices"][0]["recent"])
        self.assertEqual(self.client.delete(f"{route}/{device}", headers=self.h).status_code, 200)
        self.assertEqual(self.client.patch(f"{route}/{device}", headers=self.h, json={}).status_code, 404)

    def test_aionshome_import_keeps_original_text_and_is_idempotent(self):
        aion = self.create("甲")["contact"]["id"]
        connor = self.create("乙")["contact"]["id"]
        route = "/emoi/v2/conversations/import-aionshome"
        archive = [
            {"room_id": "source-room", "id": "two", "sender": "aion", "content": "  第二条 \n", "attachments": [{}], "created_at": 1700000020},
            {"room_id": "source-room", "id": "one", "sender": "user", "content": "第一条", "created_at": 1700000010},
            {"room_id": "source-room", "id": "three", "sender": "connor", "content": "第三条", "created_at": 1700000030},
            {"room_id": "source-room", "sender": "system", "content": "控制记录"},
        ]
        payload = {"title": "旧群", "mapping": {"aion": aion, "connor": connor}, "archive": archive}
        self.assertEqual(self.client.post(route, json=payload).status_code, 401)
        before = self.client.get("/emoi/v2/conversations", headers=self.h).json()
        preview = self.post(route, {"preview": True, "archive": archive})
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual((preview.json()["count"], preview.json()["with_media"], preview.json()["skipped"]), (3, 1, 1))
        self.assertEqual(self.client.get("/emoi/v2/conversations", headers=self.h).json(), before)
        self.assertEqual(self.post(route, {**payload, "archive": [*archive, {**archive[0], "room_id": "other"}]}).status_code, 422)
        self.assertEqual(self.post(route, {**payload, "mapping": {"aion": aion}}).status_code, 422)
        result = self.post(route, payload)
        self.assertEqual(result.status_code, 200, result.text)
        group = result.json()["conversation"]
        self.assertEqual(result.json()["imported"], 3)
        replay = self.post(route, {**payload, "archive": list(reversed(archive))}).json()
        self.assertEqual((replay["imported"], replay["conversation"]["id"]), (0, group["id"]))
        self.assertEqual(self.post(route, {**payload, "archive": [{**archive[0], "content": "有变化"}, *archive[1:]]}).status_code, 409)
        messages = self.client.get(f"/emoi/v2/conversations/{group['id']}/messages", headers=self.h).json()["messages"]
        self.assertEqual([(row["contact_id"], row["text"], row["delivery"]) for row in messages], [
            (None, "第一条", "historical"), (aion, "  第二条 \n", "historical"), (connor, "第三条", "historical"),
        ])
        self.assertEqual(messages[0]["created_at"], "2023-11-14T22:13:30.000000+00:00")
        self.assertNotIn("ob_server", group["profile"])

    def test_aionshome_backfill_preserves_v51_mapping_and_message_pagination(self):
        aion = self.create("甲")["contact"]["id"]
        connor = self.create("乙")["contact"]["id"]
        imp = "/emoi/v2/conversations/import-aionshome"

        def row(ident, stamp, sender="user"):
            return {"room_id": "source-backfill", "id": ident, "sender": sender,
                    "content": ident, "created_at": stamp}

        middle = row("旧批", 1700000100, "aion")
        archive = [middle, row("同一秒旧批", 1700000100)]
        payload = {"title": "旧群", "mapping": {"aion": aion}, "archive": archive}
        first = self.post(imp, payload)
        self.assertEqual(first.status_code, 200, first.text)
        group = first.json()["conversation"]["id"]
        route = f"/emoi/v2/conversations/{group}/messages"
        self.post(route, {"text": "新聊", "nonce": uuid4().hex})

        with connect(self.path) as db:
            db.execute("UPDATE emoi_v2_conversations SET profile=json_remove(profile,'$.aions_archive_mapping') WHERE id=?", (group,))
        extras = [row("更早", 1700000000), middle, row("同一秒补导", 1700000100, "connor")]
        preview = self.post(imp, {"preview": True, "archive": extras}).json()
        self.assertEqual((preview["new"], preview["duplicates"], preview["existing"]["mapping"]), (2, 1, None))
        self.assertEqual(self.post(imp, {**payload, "mapping": {"aion": connor}, "archive": extras[:2]}).status_code, 409)
        backfill = self.post(imp, {**payload, "mapping": {"aion": aion, "connor": connor}, "archive": extras})
        self.assertEqual(backfill.status_code, 200, backfill.text)
        self.assertEqual((backfill.json()["imported"], backfill.json()["duplicates"]), (2, 1))
        self.assertEqual(backfill.json()["conversation"]["id"], group)
        self.assertEqual(backfill.json()["conversation"]["title"], "旧群")
        self.assertEqual(self.post(imp, {"mapping": {}, "archive": extras}).json()["imported"], 0)
        conflict = self.post(imp, {"mapping": {}, "archive": [
            row("待写入但须撤销", 1700000090), {**middle, "content": "篡改"}]})
        self.assertEqual(conflict.status_code, 409)

        cursor = ""
        gathered = []
        while True:
            page = self.client.get(route, headers=self.h, params={"limit": 2, "before": cursor}).json()
            gathered[0:0] = [message["text"] for message in page["messages"]]
            if not page["has_more"]:
                break
            cursor = page["messages"][0]["id"]
        self.assertEqual(gathered, ["更早", "同一秒旧批", "旧批", "同一秒补导", "新聊"])
        history = self.client.get(f"/emoi/v2/conversations/{group}/group-history", headers=self.h).json()["rows"]
        self.assertEqual([item["text"] for item in history], list(reversed(gathered)))
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM emoi_ob_outbox").fetchone()[0], 0)

    def test_aionshome_backfills_media_without_duplicate_files_or_original_messages(self):
        import base64
        import io
        import wave

        route = "/emoi/v2/conversations/import-aionshome"
        contact = self.create("甲")["contact"]["id"]
        original = {"room_id": "family-with-media", "id": "image1", "sender": "aion",
                    "content": "这张是照片", "created_at": 1700000010, "attachments": [{}]}
        payload = {"title": "旧群", "mapping": {"aion": contact}, "archive": [original]}
        first = self.post(route, payload).json()
        group = first["conversation"]["id"]
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aawn//wAAAABJRU5ErkJggg=="
        output = io.BytesIO()
        with wave.open(output, "wb") as sound:
            sound.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
            sound.writeframes(b"\x80" * 80)
        audio = {"mime": "audio/wav", "base64": base64.b64encode(output.getvalue()).decode(), "transcript": "保留原转写"}
        with_image = {**original, "emoi_media": [{"mime": "image/png", "base64": png}, audio]}
        blank = {**original, "id": "only-voice", "content": None, "created_at": 1700000020, "emoi_media": [audio]}
        batch = {**payload, "archive": [blank, with_image]}
        preview = self.post(route, {**batch, "preview": True}).json()
        self.assertEqual((preview["new"], preview["duplicates"], preview["media_available"]), (1, 1, 3))
        self.assertEqual(list(self.uploads.iterdir()), [])
        bad = self.post(route, {**batch, "archive": [with_image, {**blank, "emoi_media": [{**audio, "mime": "image/png"}]}]})
        self.assertEqual(bad.status_code, 422)
        self.assertEqual(list(self.uploads.iterdir()), [])
        response = self.post(route, batch)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["imported"], response.json()["media_imported"]), (1, 3))
        messages = f"/emoi/v2/conversations/{group}/messages"
        rows = self.client.get(messages, headers=self.h).json()["messages"]
        self.assertEqual([(r["text"], r["delivery"]) for r in rows], [("这张是照片", "historical"), ("", "historical")])
        self.assertEqual(rows[0]["attachment"]["kind"], "collection")
        self.assertEqual([i["kind"] for i in rows[0]["attachment"]["items"]], ["image", "voice"])
        self.assertEqual(rows[1]["attachment"]["transcript"], "保留原转写")
        gallery = self.client.get(f"/emoi/v2/conversations/{group}/media", headers=self.h).json()
        self.assertEqual([item["attachment"]["kind"] for item in gallery["items"]], ["image"])
        for item, expected in zip(rows[0]["attachment"]["items"], [base64.b64decode(png), output.getvalue()]):
            self.assertEqual((self.uploads / item["url"].rsplit("/", 1)[-1]).read_bytes(), expected)
        replay = self.post(route, batch).json()
        self.assertEqual((replay["imported"], replay["media_imported"]), (0, 0))
        self.assertEqual(len(list(self.uploads.iterdir())), 2)
        conflict = self.post(route, {**batch, "archive": [{**with_image, "content": "已经改了"}]})
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(len(list(self.uploads.iterdir())), 2)

    def test_group_review_scope_and_validated_source_quotes(self):
        a, b = (self.create(name) for name in ("甲", "乙"))
        people = [p["contact"]["id"] for p in (a, b)]
        root = "/emoi/v2/conversations"
        group = self.post(root, {"title": "群", "members": people}).json()["conversation"]["id"]
        quotes = [(group, "暗号属于群消息" + "余" * 300), (a["conversation_id"], "暗号属于甲私聊"),
                  (b["conversation_id"], "暗号属于乙私聊")]
        for cid, text in quotes:
            self.post(f"{root}/{cid}/messages", {"text": text, "nonce": uuid4().hex})
        self.client.patch("/emoi/v2/contacts/"+people[0], headers=self.h, json={"model_route":"gpt"})
        received = []
        first_ref = [1]
        def loop(request):
            body = json.loads(request.content)
            received.append(body)
            return httpx.Response(200, json={"text": json.dumps([{"text": "回顾", "refs": first_ref}], ensure_ascii=False)})
        client = httpx.AsyncClient
        route = f"{root}/{group}/group-review"
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   client(transport=httpx.MockTransport(loop), **kwargs)):
            selected = {"contact_id": people[0], "focus": "暗号"}
            group_only = self.post(route, selected)
            self.assertEqual(group_only.status_code, 200, group_only.text)
            self.assertEqual(group_only.json()["source_count"], 1)
            self.assertEqual(group_only.json()["items"][0]["sources"][0]["text"], quotes[0][1])
            first_ref[:] = [1, 2]
            shared = self.post(route, {**selected, "include_private": True})
            self.assertEqual(shared.status_code, 200, shared.text)
            self.assertEqual({row["scope"] for row in shared.json()["items"][0]["sources"]}, {"群聊", "私聊"})
            first_ref[:] = [99]
            self.assertEqual(self.post(route, selected).status_code, 502)
            self.assertEqual(self.post(route, {**selected, "focus":"其他关键词"}).status_code, 422)
        self.assertNotIn("甲私聊", received[0]["messages"][-1]["content"])
        self.assertIn("甲私聊", received[1]["messages"][-1]["content"])
        self.assertNotIn("乙私聊", received[1]["messages"][-1]["content"])
        self.assertEqual(len(received), 3)

    def test_cross_scene_ob_digest_uses_private_space_and_pauses_on_ambiguous_write(self):
        owner = self.create("甲")
        other = self.create("乙")
        member = owner["contact"]["id"]
        self.client.patch(f"/emoi/v2/contacts/{member}", headers=self.h,
                          json={"model_route": "gpt", "profile": {"ob_server": "ob-private"}})
        root = "/emoi/v2/conversations"
        group = self.post(root, {"title": "群", "members": [member, other["contact"]["id"]],
                                 "profile": {"ob_server": "ob-group"}}).json()["conversation"]["id"]
        path = f"{root}/{group}/ob-digest"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get(path, headers=self.h).json()["status"], "off")
        self.assertEqual(self.client.put(path, headers=self.h, json={"enabled": True, "contact_id": member}).status_code, 200)

        def add(cid, text, contact_id=None):
            with connect(self.path) as db:
                ident = uuid4().hex
                db.execute("""INSERT INTO emoi_v2_messages(id,conversation_id,author,contact_id,text,nonce,created_at)
                    VALUES(?,?,?,?,?,?,?)""", (ident, cid, "contact" if contact_id else "human", contact_id,
                    text, ident, "2020-01-01T00:00:00+00:00"))
            return ident

        stamp = add(group, "我们约好了\n保留换行", member)
        add(owner["conversation_id"], "甲的单独对话")
        add(group, "乙的群发言", other["contact"]["id"])
        add(other["conversation_id"], "乙的私聊")
        add(group, "你们两个的群内原话")
        add(group, "四条之后才能归纳")
        seen = []
        ack = [True]

        def service(request):
            data = json.loads(request.content)
            seen.append((request.url.path, data))
            if request.url.path == '/loop/living-generate':
                context = json.dumps(data, ensure_ascii=False)
                self.assertNotIn('乙的群发言', context)
                self.assertNotIn('乙的私聊', context)
                return httpx.Response(200, json={"text": json.dumps([{"text": "已确认安排", "refs": [1,2]}])})
            self.assertEqual(data['server'], 'ob-private')
            self.assertIn('ob-group', data['excluded'])
            if ack[0]:
                self.assertIn('我们约好了\n保留换行', data['evidence'])
                self.assertIn(stamp, data['evidence'])
                return httpx.Response(200, json={"status": "saved", "bucket": "test-bucket"})
            raise httpx.ReadTimeout('unknown outcome')

        client = httpx.AsyncClient
        with patch("backend.emoi_ob_digest.httpx.AsyncClient", side_effect=lambda **kwargs:
                   client(transport=httpx.MockTransport(service), **kwargs)):
            asyncio.run(self.runtime['digest_tick']())
            state = self.client.get(path, headers=self.h).json()
            self.assertEqual((state['status'], state['bucket'], state['source_count']), ('saved', 'test-bucket', 2))
            with connect(self.path) as db:
                db.execute('UPDATE emoi_ob_digest SET next_at=0')
            asyncio.run(self.runtime['digest_tick']())
            self.assertEqual(len(seen), 2)
            for i in range(4):
                add(group, f'本轮新材料 {i}')
            ack[0] = False
            with connect(self.path) as db:
                db.execute('UPDATE emoi_ob_digest SET next_at=0')
            asyncio.run(self.runtime['digest_tick']())
            self.assertEqual(self.client.get(path, headers=self.h).json()['status'], 'uncertain')
            self.runtime['init']()
            asyncio.run(self.runtime['digest_tick']())
            self.assertEqual(len(seen), 4)

    def test_private_period_review_scopes_sources_and_saves_once(self):
        owner, other = self.create("甲"), self.create("乙")
        cid, member = owner["conversation_id"], owner["contact"]["id"]
        peer = other["contact"]["id"]
        self.client.patch(f"/emoi/v2/contacts/{member}", headers=self.h,
                          json={"model_route": "gpt", "profile": {"ob_server": "ob-private"}})
        self.client.patch(f"/emoi/v2/contacts/{peer}", headers=self.h,
                          json={"model_route": "gpt", "profile": {"ob_server": "ob-peer"}})
        root = "/emoi/v2/conversations"
        group = self.post(root, {"title": "群", "members": [member, peer],
                                 "profile": {"ob_server": "ob-group"}}).json()["conversation"]["id"]
        path = f"{root}/{cid}/ob-periods"
        params = {"period": "day", "date": "2026-12-03", "zone": "Asia/Shanghai"}
        inputs, writes = [], []

        def add(conversation, text, stamp, contact_id=None, delivery="delivered"):
            with connect(self.path) as db:
                ident = str(uuid4())
                db.execute("""INSERT INTO emoi_v2_messages
                    (id,conversation_id,author,contact_id,text,nonce,created_at,delivery)
                    VALUES(?,?,?,?,?,?,?,?)""", (ident, conversation, "contact" if contact_id else "human",
                                                contact_id, text, ident, stamp, delivery))
            return ident

        before = add(other["conversation_id"], "另一位角色的私聊", "2026-12-02T17:00:00Z")
        add(group, "群聊的原文", "2026-12-02T17:00:00Z")
        add(cid, "上一天的原文", "2026-12-02T15:59:59Z")
        add(cid, "下一天的原文", "2026-12-03T16:00:00Z")
        add(cid, "正在生成", "2026-12-03T12:00:00Z", delivery="queued")
        for minute in range(32):
            add(cid, f"第 {minute} 条", f"2026-12-02T17:{minute:02}:00Z")

        def service(request):
            data = json.loads(request.content)
            if request.url.path == "/loop/living-generate":
                inputs.append(json.dumps(data["messages"], ensure_ascii=False))
                return httpx.Response(200, json={"text": '[{"text":"条目","refs":[1]}]'})
            writes.append(data)
            if len(writes) > 1:
                raise httpx.ReadTimeout("missing receipt")
            return httpx.Response(200, json={"status": "saved", "bucket": "memory-a"})

        async_client = httpx.AsyncClient
        with patch("backend.emoi_ob_period.httpx.AsyncClient", side_effect=lambda **kwargs:
                   async_client(transport=httpx.MockTransport(service), **kwargs)):
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertEqual(self.post(f"{root}/{group}/ob-periods", params).status_code, 404)
            self.assertEqual(self.post(path, {**params, "before": before}).status_code, 422)
            page = self.post(path, params).json()
            self.assertEqual((page["source_count"], page["status"]), (32, "draft"))
            self.assertIsNone(page["next_before"])
            first = add(cid, "第一句话\n保留换行", "2026-12-02T16:00:00Z", member)
            refreshed = self.post(path, params).json()
            self.assertEqual(refreshed["id"], page["id"])
            self.assertIsNotNone(refreshed["next_before"])
            self.assertEqual(len(inputs), 1)
            self.assertTrue(all(text not in inputs[0] for text in (
                "另一位角色的私聊", "群聊的原文", "上一天的原文", "下一天的原文", "正在生成")))
            response = self.post(path, {**params, "before": refreshed["next_before"]})
            self.assertEqual(response.status_code, 200, response.text)
            older = response.json()
            self.assertEqual(older["items"][0]["sources"][0]["id"], first)
            self.assertIsNone(older["next_before"])
            save = f"{path}/{older['id']}/save"
            self.assertEqual(self.post(save, {}).json()["bucket"], "memory-a")
            self.assertEqual(self.post(save, {}).json()["status"], "saved")
            self.assertEqual(len(writes), 1)
            self.assertEqual(writes[0]["kind"], "private_period")
            self.assertEqual(writes[0]["server"], "ob-private")
            self.assertIn("ob-group", writes[0]["excluded"])
            self.assertIn("第一句话\n保留换行", writes[0]["evidence"])
            add(cid, "后来的一句话", "2026-12-02T18:00:00Z")
            updated = self.post(path, params).json()
            self.assertNotEqual(page["id"], updated["id"])
            updated_save = f"{path}/{updated['id']}/save"
            self.assertEqual(self.post(updated_save, {}).json()["status"], "uncertain")
            self.assertEqual(self.post(updated_save, {}).json()["status"], "uncertain")
            self.assertEqual(len(writes), 2)
            history = self.client.get(path, headers=self.h).json()["reviews"]
            self.assertEqual([row["status"] for row in history], ["uncertain", "saved", "draft"])

    def test_private_review_schedule_resumes_and_only_creates_drafts(self):
        first, other = self.create("甲"), self.create("乙")
        member = first["contact"]["id"]
        other_member = other["contact"]["id"]
        self.client.patch(f"/emoi/v2/contacts/{member}", headers=self.h,
                          json={"model_route": "gpt", "profile": {"ob_server": "private"}})
        root = "/emoi/v2/conversations"
        cid, other_cid = first["conversation_id"], other["conversation_id"]
        history = f"{root}/{cid}/ob-periods"
        schedule = history + "/schedule"
        group = self.post(root, {"title": "群", "members": [member, other_member]}).json()["conversation"]["id"]
        clock = MockClock("2026-12-04T07:55:00+08:00")
        params = {"period": "day", "zone": "Asia/Shanghai", "clock": "08:00"}
        self.assertEqual(self.client.get(schedule).status_code, 401)
        self.assertEqual(self.client.get(schedule, headers=self.h).json()["period"], "off")
        self.assertEqual(self.client.get(f"{root}/{group}/ob-periods/schedule", headers=self.h).status_code, 404)
        paths = []

        with connect(self.path) as db:
            for conversation, note, stamp in [
                *[(cid, f"批次内第 {i} 条", f"2026-12-03T10:{i:02}:00+08:00") for i in range(33)],
                (cid, "新一天的内容", "2026-12-04T00:00:00+08:00"),
                (other_cid, "别的联系人", "2026-12-03T10:00:00+08:00"),
                (group, "群里的内容", "2026-12-03T10:00:00+08:00"),
            ]:
                ident = str(uuid4())
                db.execute("""INSERT INTO emoi_v2_messages(id,conversation_id,author,text,nonce,created_at)
                    VALUES(?,?,'human',?,?,?)""", (ident, conversation, note, ident, stamp))

        def service(request):
            paths.append(request.url.path)
            self.assertEqual(request.url.path, "/loop/living-generate")
            self.assertNotIn("新一天的内容", request.content.decode())
            self.assertNotIn("别的联系人", request.content.decode())
            self.assertNotIn("群里的内容", request.content.decode())
            return httpx.Response(200, json={"text": '[{"text":"回顾草稿","refs":[1]}]'})

        client = httpx.AsyncClient
        tick = self.runtime["period_schedule"]["tick"]
        with patch("backend.emoi_ob_schedule.time", clock), patch(
            "backend.emoi_ob_period.HISTORY_ROWS", 1
        ), patch("backend.emoi_ob_period.httpx.AsyncClient", side_effect=lambda **kwargs:
                 client(transport=httpx.MockTransport(service), **kwargs)):
            def configure(payload):
                return self.client.put(schedule, headers=self.h, json=payload)

            self.assertEqual(configure({**params, "clock": "25:00"}).status_code, 422)
            state = configure(params).json()
            self.assertEqual(state["next_at"], clock.time() + 300)
            asyncio.run(tick())
            self.assertEqual(paths, [])
            clock.advance(300)
            asyncio.run(tick())
            self.assertEqual(self.client.get(schedule, headers=self.h).json()["status"], "generating")
            self.assertEqual(configure(params).json()["status"], "generating")
            self.runtime["init"]()
            asyncio.run(tick())
            asyncio.run(tick())
            self.assertEqual(paths, ["/loop/living-generate"] * 2)
            state = self.client.get(schedule, headers=self.h).json()
            self.assertEqual((state["last_status"], state["last_date"], state["last_batches"]),
                             ("ready", "2026-12-03", 2))
            page = self.client.get(history, headers=self.h).json()
            self.assertEqual(page["reviews"][0]["source_count"], 1)
            self.assertEqual(page["reviews"][0]["status"], "draft")
            cursor = page["next_before"]
            self.assertEqual(self.client.get(f"{root}/{other_cid}/ob-periods", headers=self.h,
                                             params={"before": cursor}).status_code, 422)
            older = self.client.get(history, headers=self.h, params={"before": cursor}).json()
            self.assertEqual(older["reviews"][0]["source_count"], 32)
            self.assertIsNone(older["next_before"])
            self.assertEqual(configure({"period": "off"}).json()["period"], "off")
            clock.advance(86400)
            asyncio.run(tick())
            self.assertEqual(len(paths), 2)

    def test_private_review_schedule_retries_and_drops_result_after_switch_off(self):
        first = self.create("甲")
        cid, contact = first["conversation_id"], first["contact"]["id"]
        self.client.patch(f"/emoi/v2/contacts/{contact}", headers=self.h, json={"model_route": "gpt"})
        history = f"/emoi/v2/conversations/{cid}/ob-periods"
        schedule = history + "/schedule"
        clock = MockClock("2026-12-04T07:59:00+08:00")
        attempts = []

        with connect(self.path) as db:
            stamp = "2026-12-03T10:00:00+08:00"
            ident = str(uuid4())
            db.execute("""INSERT INTO emoi_v2_messages(id,conversation_id,author,text,nonce,created_at)
                VALUES(?,?,'human','待回顾的原话',?,?)""", (ident, cid, ident, stamp))

        def model(request):
            attempts.append(request.url.path)
            if len(attempts) == 1:
                return httpx.Response(503)
            self.assertEqual(self.client.put(schedule, headers=self.h, json={"period": "off"}).status_code, 200)
            return httpx.Response(200, json={"text": '[{"text":"未保存的结果","refs":[1]}]'})

        client = httpx.AsyncClient
        tick = self.runtime["period_schedule"]["tick"]
        with patch("backend.emoi_ob_schedule.time", clock), patch(
                "backend.emoi_ob_period.httpx.AsyncClient", side_effect=lambda **kwargs:
                client(transport=httpx.MockTransport(model), **kwargs)):
            saved = self.client.put(schedule, headers=self.h, json={
                "period": "day", "zone": "Asia/Shanghai", "clock": "08:00"})
            self.assertEqual(saved.status_code, 200, saved.text)
            clock.advance(60)
            asyncio.run(tick())
            state = self.client.get(schedule, headers=self.h).json()
            self.assertEqual((state["status"], state["next_at"]), ("retry", clock.time() + 300))
            asyncio.run(tick())
            self.assertEqual(len(attempts), 1)
            clock.advance(300)
            asyncio.run(tick())
            self.assertEqual(len(attempts), 2)
            self.assertEqual(self.client.get(schedule, headers=self.h).json()["status"], "off")
            self.assertEqual(self.client.get(history, headers=self.h).json()["reviews"], [])

    def test_private_review_week_and_month_schedule_respect_local_date(self):
        from backend.emoi_ob_schedule import schedule_slots

        for period, now, previous, following in [
            ("week", "2026-12-07T07:59:00+08:00", "2026-11-30", "2026-12-07T08:00:00+08:00"),
            ("week", "2026-12-07T08:00:00+08:00", "2026-12-07", "2026-12-14T08:00:00+08:00"),
            ("month", "2027-01-01T08:00:00+08:00", "2027-01-01", "2027-02-01T08:00:00+08:00"),
            ("day", "2026-03-08T01:59:00-05:00", "2026-03-07", "2026-03-08T03:30:00-04:00"),
        ]:
            zone, clock = ("America/New_York", "02:30") if period == "day" else ("Asia/Shanghai", "08:00")
            start, next_at = schedule_slots(period, zone, clock, MockClock(now).time())
            self.assertEqual((start.isoformat(), next_at), (previous, MockClock(following).time()))

    def test_group_digest_migration_preserves_cursor_receipt_and_scope(self):
        from backend import emoi_ob_digest

        with sqlite3.connect(":memory:") as db:
            db.execute("""
                CREATE TABLE emoi_ob_digest (
                    group_id TEXT PRIMARY KEY, contact_id TEXT NOT NULL, generation TEXT NOT NULL,
                    cursor INTEGER NOT NULL, status TEXT NOT NULL, next_at REAL NOT NULL,
                    updated_at INTEGER, bucket TEXT, source_count INTEGER NOT NULL DEFAULT 0
                )
            """)
            db.execute("INSERT INTO emoi_ob_digest VALUES ('room','a','g',123,'writing',10,9,'receipt',2)")
            emoi_ob_digest.init(db)
            emoi_ob_digest.init(db)
            self.assertEqual(db.execute("""
                SELECT cursor,status,updated_at,bucket,source_count,include_private FROM emoi_ob_digest
            """).fetchone(), (123, "uncertain", 9, "receipt", 2, 1))
            db.execute("INSERT INTO emoi_ob_digest VALUES ('room','b','g2',124,'waiting',11,NULL,NULL,0,0)")
            self.assertEqual(db.execute("SELECT count(*) FROM emoi_ob_digest").fetchone()[0], 2)

    def test_group_ob_digest_multiple_members_and_group_only_routing(self):
        from backend import emoi_ob_digest

        a, b = self.create("甲"), self.create("乙")
        first, second = a["contact"]["id"], b["contact"]["id"]
        for member, space in ((first, "private-a"), (second, "private-b")):
            self.assertEqual(self.client.patch(f"/emoi/v2/contacts/{member}", headers=self.h,
                json={"model_route": "gpt", "profile": {"ob_server": space}}).status_code, 200)
        root = "/emoi/v2/conversations"
        group, another = [self.post(root, {"title": title, "members": [first, second]}).json()["conversation"]["id"]
                          for title in ("第一群", "第二群")]
        path = f"{root}/{group}/ob-digest"
        other_path = f"{root}/{another}/ob-digest"

        def configure(route, member, **changes):
            return self.client.put(route, headers=self.h, json={"enabled": True, "contact_id": member, **changes})

        self.assertEqual(configure(path, first, include_private=True).status_code, 200)
        self.assertEqual(configure(path, second, include_private=False).status_code, 200)
        jobs = self.client.get(path, headers=self.h).json()["jobs"]
        self.assertEqual({item["contact_id"]: item["include_private"] for item in jobs}, {first: True, second: False})
        self.assertEqual(configure(other_path, first, include_private=True).status_code, 409)
        self.assertEqual(configure(other_path, first, include_private=False).status_code, 200)
        self.assertEqual(configure(path, second, include_private=True).status_code, 409)
        self.assertEqual(self.client.put(path, headers=self.h, json={"enabled": False}).status_code, 409)

        records = [(group, first, "甲在第一群"), (group, second, "乙在第一群"),
                   (group, None, "我在第一群"), (another, first, "甲在第二群"),
                   (another, None, "我在第二群"), (a["conversation_id"], first, "甲的私聊"),
                   (b["conversation_id"], second, "乙的私聊")]
        with connect(self.path) as db:
            for cid, member, caption in records:
                ident = uuid4().hex
                db.execute("""INSERT INTO emoi_v2_messages(id,conversation_id,author,contact_id,text,nonce,created_at)
                              VALUES(?,?,?,?,?,?,?)""", (ident, cid, "contact" if member else "human", member,
                              caption, ident, "2020-01-01T00:00:00+00:00"))
            observed = {
                (job["group_id"], job["contact_id"]): {row["text"] for row in emoi_ob_digest.pending_sources(db, job)}
                for job in db.execute("SELECT * FROM emoi_ob_digest")
            }
        self.assertEqual(observed, {(group, first): {"甲在第一群", "我在第一群", "甲的私聊"},
                                    (group, second): {"乙在第一群", "我在第一群"},
                                    (another, first): {"甲在第二群", "我在第二群"}})
        self.assertEqual(configure(path, second, enabled=False).json()["status"], "off")
        self.assertEqual({item["contact_id"]: item["status"] for item in self.client.get(path, headers=self.h).json()["jobs"]},
                         {first: "waiting", second: "off"})

    def test_device_activity_is_opt_in_and_reporter_has_one_device_scope(self):
        root = '/emoi/reality/devices'
        first, second = str(uuid4()), str(uuid4())
        for ident in (first, second):
            self.post(root, {"id": ident, "label": ident})
        activity = f'{root}/{first}/activity'
        reporter = f'{root}/{first}/reporter'
        issued = self.post(reporter, {}).json()
        token = {"Authorization": 'Bearer '+issued['token']}
        report = issued['path']
        self.assertEqual(self.client.post(report, headers=token, json={"battery": 27}).status_code, 200)
        self.assertEqual(self.client.get(activity, headers=self.h).json(), {"buckets": []})
        self.assertEqual(self.client.get(activity, headers=token).status_code, 401)
        self.assertEqual(self.client.post(report.replace(first, second), headers=token, json={}).status_code, 401)
        self.assertEqual(self.client.put(activity, headers=self.h, json={"enabled": True}).status_code, 200)
        for _ in range(3):
            self.assertEqual(self.client.post(report, headers=token, json={}).status_code, 200)
        self.assertEqual(self.client.get(activity, headers=self.h).json()['buckets'][0]['samples'], 1)
        self.assertEqual(self.client.delete(reporter, headers=self.h).status_code, 200)
        self.assertEqual(self.client.post(report, headers=token, json={}).status_code, 401)
        with connect(self.path) as db:
            db.execute('UPDATE emoi_reality_activity SET minute=0')
        self.assertEqual(self.client.get(activity, headers=self.h).json(), {"buckets": []})

    def test_pc_activity_opt_in_clear_and_does_not_overwrite_battery(self):
        root = "/emoi/reality/devices"
        device = str(uuid4())
        self.post(root, {"id": device, "label": "Windows", "battery": 64, "charging": True})
        route = f"{root}/{device}/activity"
        receipt = self.post(f"{root}/{device}/reporter", {}).json()
        report = receipt["path"]
        scoped = {"Authorization": "Bearer " + receipt["token"]}
        record = lambda state: self.client.post(report, headers=scoped, json={"pc_state": state})
        load = lambda: self.client.get(route, headers=self.h).json()
        self.assertEqual(record("active").status_code, 200)
        self.assertEqual(load(), {"buckets": []})
        self.assertEqual(self.client.put(route, json={"enabled": True}, headers=scoped).status_code, 401)
        self.assertEqual(self.client.put(route, json={"enabled": True}, headers=self.h).status_code, 200)
        from backend import emoi_reality
        clock = emoi_reality.datetime
        with patch.object(emoi_reality, "datetime") as fixed:
            fixed.now.return_value = clock.fromtimestamp(1800, emoi_reality.timezone.utc)
            self.assertEqual(record("active").status_code, 200)
            self.assertEqual(record("idle").status_code, 200)
            self.assertEqual(load(), {"buckets": [], "pc_buckets": [{"at": 1800, "state": "idle", "samples": 1}]})
            row = self.client.get(root, headers=self.h).json()["devices"][0]
            self.assertEqual((row["battery"], row["charging"]), (64, True))
            self.assertEqual(self.client.post(report, headers=scoped,
                             json={"pc_state": "active", "screen_on": True}).status_code, 422)
            self.assertEqual(self.client.delete(route, headers=self.h).status_code, 200)
            self.assertEqual(load(), {"buckets": []})
            self.assertEqual(record("active").status_code, 200)
            fixed.now.return_value = clock.fromtimestamp(1800 + 8 * 3600, emoi_reality.timezone.utc)
            self.assertEqual(load(), {"buckets": []})

    def test_short_video_is_saved_as_a_conversation_attachment(self):
        person = self.create("短片测试")
        route = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
        video = "att-" + uuid4().hex[:14] + ".mp4"
        (self.uploads / video).write_bytes(b"fixture")
        self_msg = {"text": "", "attachment": {"kind": "video", "id": video}, "nonce": uuid4().hex}
        result = self.post(route, self_msg)
        self.assertEqual(result.status_code, 200, result.text)
        row = self.client.get(route, headers=self.h).json()["messages"][-1]
        self.assertEqual(row["text"], "[视频]")
        self.assertEqual(row["attachment"]["mime"], "video/mp4")
        with (self.uploads / video).open("ab") as file:
            file.truncate(8 * 1024 * 1024 + 1)
        self.assertEqual(self.post(route, {**self_msg, "nonce": uuid4().hex}).status_code, 422)

    def test_camera_only_sends_an_authorized_frame_to_the_selected_model(self):
        import base64
        import json
        from backend import emoi_contacts

        person = self.post("/emoi/v2/contacts", {"name": "看画面", "model_route": "claude"}).json()
        route = f"/emoi/v2/contacts/{person['contact']['id']}/camera-look"
        frames = b"\xff\xd8test-frame\xff\xd9"
        headers = {**self.h, "Content-Type": "image/jpeg"}
        self.assertEqual(self.client.post(route, content=frames).status_code, 401)
        self.assertEqual(self.client.post(route, content=b"other", headers=headers).status_code, 422)
        self.assertEqual(self.client.post(route, content=b"0" * (384 * 1024 + 1), headers=headers).status_code, 413)

        calls = []
        def provider(request):
            self.assertEqual(str(request.url), "http://loop.test/loop/camera-look")
            self.assertEqual(request.headers["Authorization"], self.h["Authorization"])
            calls.append(json.loads(request.content))
            return httpx.Response(200, json={"text": "画面中有一本书。"})

        client = httpx.AsyncClient
        with patch.object(emoi_contacts.httpx, "AsyncClient", side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
            response = self.client.post(route, content=frames, headers=headers)
            self.assertEqual(response.json(), {"text": "画面中有一本书。", "contact": "看画面"})
            self.assertEqual(self.client.post(route, content=frames, headers=headers).status_code, 429)
        self.assertEqual(calls, [{"jpeg": base64.b64encode(frames).decode(), "name": "看画面", "route": "claude", "worldbook_section": ""}])
        self.assertEqual(list(self.uploads.iterdir()), [])
        history = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
        self.assertEqual(self.client.get(history, headers=self.h).json()["messages"], [])

    def test_android_app_activity_needs_separate_opt_in_and_keeps_one_sample_per_minute(self):
        root = "/emoi/reality/devices"
        device = str(uuid4())
        self.post(root, {"id": device, "label": "Android"})
        path = f"{root}/{device}/app-activity"
        receipt = self.post(f"{root}/{device}/reporter", {}).json()
        headers = {"Authorization": "Bearer " + receipt["token"]}
        report = receipt["path"]
        sample = {"battery": 93, "screen_on": True, "foreground_app": "com.example.notes"}
        from backend import emoi_reality

        clock = emoi_reality.datetime
        with patch.object(emoi_reality, "datetime") as fixed:
            fixed.now.return_value = clock.fromtimestamp(1800, emoi_reality.timezone.utc)
            self.assertEqual(self.client.post(report, headers=headers, json=sample).status_code, 200)
            self.assertEqual(self.client.get(path, headers=self.h).json(), {"buckets": []})
            self.assertEqual(self.client.get(path, headers=headers).status_code, 401)
            self.assertEqual(self.client.put(path, headers=headers, json={"enabled": True}).status_code, 401)
            self.assertEqual(self.client.put(path, headers=self.h, json={"enabled": True}).status_code, 200)
            for _ in range(3):
                self.assertEqual(self.client.post(report, headers=headers, json=sample).status_code, 200)
            self.assertEqual(self.client.get(path, headers=self.h).json(), {"buckets": [
                {"at": 1800, "app": "com.example.notes", "screen_on": 1, "samples": 1},
            ]})
            self.assertEqual(self.client.get(f"{root}/{device}/activity", headers=self.h).json(), {"buckets": []})
            self.assertEqual(self.client.post(report, headers=headers, json={**sample, "foreground_app": "https://invalid"}).status_code, 422)
            fixed.now.return_value = clock.fromtimestamp(1860, emoi_reality.timezone.utc)
            self.assertEqual(self.client.post(report, headers=headers, json={**sample, "screen_on": False}).status_code, 200)
            rows = self.client.get(path, headers=self.h).json()["buckets"]
            self.assertIn({"at": 1800, "app": None, "screen_on": 0, "samples": 1}, rows)
            self.assertEqual(self.client.put(path, headers=self.h, json={"enabled": False}).status_code, 200)
            self.assertEqual(self.client.post(report, headers=headers, json=sample).status_code, 200)
            self.assertEqual(self.client.get(path, headers=self.h).json(), {"buckets": []})

    def test_timed_location_is_coarse_stops_and_rejects_stale_updates(self):
        root = "/emoi/reality/devices"
        device = str(uuid4())
        self.post(root, {"id": device, "label": "手机"})
        route = f"{root}/{device}/location"
        data = {"latitude": 31.123456, "longitude": 121.987654, "minutes": 15}
        self.assertEqual(self.client.post(route, json=data).status_code, 401)
        invalid = self.post(route, {**data, "minutes": 16})
        self.assertEqual(invalid.status_code, 422)
        started = self.post(route, data).json()["location"]
        self.assertEqual((started["latitude"], started["longitude"]), (31.12, 121.99))
        self.assertEqual(started["expires_at"] - started["updated_at"], 900)
        self.assertEqual(self.post(route, data).status_code, 409)
        self.client.delete(f"{route}/{started['session_id']}", headers=self.h)
        self.assertIsNone(self.client.get(route, headers=self.h).json()["location"])
        again = self.post(route, data).json()["location"]
        self.client.delete(f"{route}/{started['session_id']}", headers=self.h)
        self.assertEqual(self.client.get(route, headers=self.h).json()["location"]["session_id"], again["session_id"])
        patch_data = {"latitude": 1, "longitude": 2, "session_id": started["session_id"]}
        self.assertEqual(self.client.patch(route, headers=self.h, json=patch_data).status_code, 409)
        patch_data["session_id"] = again["session_id"]
        self.assertEqual(self.client.patch(route, headers=self.h, json=patch_data).status_code, 200)
        with connect(self.path) as db:
            db.execute("UPDATE emoi_reality_locations SET expires_at=0")
        self.assertIsNone(self.client.get(root, headers=self.h).json()["devices"][0]["location"])
        self.assertEqual(self.client.patch(route, headers=self.h, json=patch_data).status_code, 409)

    def test_keyboard_hold_archives_each_message_before_releasing_one_reply(self):
        import json

        person = self.post("/emoi/v2/contacts", {
            "name": "联系人", "model_route": "gpt", "profile": {"ob_server": "ob-space-one"}
        }).json()
        route = "/emoi/v2/conversations/" + person["conversation_id"]
        chat = route + "/messages"
        first = self.post(chat, {"text": "第一条", "nonce": uuid4().hex, "wait_keyboard": True}).json()
        second = self.post(chat, {"text": "第二条", "nonce": uuid4().hex, "wait_keyboard": True}).json()
        self.assertEqual(first["message"]["delivery"], "queued")
        self.assertEqual(second["message"]["delivery"], "queued")
        with connect(self.path) as db:
            db.execute("UPDATE emoi_pending_replies SET due=0")
            self.assertEqual(db.execute("SELECT keyboard_held FROM emoi_pending_replies").fetchone()[0], 1)

        requests = []
        real_client = httpx.AsyncClient

        def loop(request):
            data = json.loads(request.content)
            requests.append((request.url.path, data))
            if request.url.path == "/loop/contact-reply":
                self.assertEqual(data["turn_ids"], [first["message"]["id"], second["message"]["id"]])
                return httpx.Response(200, json={"text": "第一行\n\n第二行", "ob_read": "read"})
            self.assertEqual(request.url.path, "/loop/contact-archive")
            self.assertEqual(data["server"], "ob-space-one")
            return httpx.Response(200, json={"ok": True})

        async def wait_for_posts(count):
            for _ in range(90):
                if len(requests) >= count:
                    return
                await asyncio.sleep(0.04)
            self.fail("Émoi did not send the expected requests")

        async def drain():
            task = asyncio.create_task(self.runtime["delivery_watch"]())
            try:
                await wait_for_posts(2)
                self.assertEqual([path for path, _ in requests], ["/loop/contact-archive"] * 2)
                self.assertEqual(self.post(route + "/reply-state", {"held": False}).status_code, 200)
                self.assertEqual(self.post(route + "/reply-state", {"held": True}).status_code, 200)
                await asyncio.sleep(0.75)
                self.assertEqual(len(requests), 2)
                self.assertEqual(self.post(route + "/reply-state", {"held": False}).status_code, 200)
                await wait_for_posts(4)
                await asyncio.sleep(0.07)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(loop), **kwargs)):
            asyncio.run(drain())
        archived = [message["text"] for path, data in requests if path == "/loop/contact-archive"
                    for message in data["messages"]]
        self.assertEqual(archived, ["第一条", "第二条", "第一行", "第二行"])
        result = self.client.get(chat, headers=self.h).json()
        self.assertFalse(result["queued"])
        self.assertEqual([row["text"] for row in result["messages"]], archived)
        self.assertEqual(result["messages"][1]["ob_status"], {"read": "read", "archive": "saved"})

    def test_shared_todo_card_tracks_completion_and_never_discloses_task_notes(self):
        route = "/emoi/workspace"
        day = "2026-12-04"
        payload = {"kind": "todo", "title": "交材料", "content": "不在聊天公开的材料明细",
                   "data": {"due": day, "done": False}}
        task = self.post(route, {**payload, "scope": "shared"}).json()["item"]
        secret = self.post(route, {**payload, "scope": "gpt"}).json()["item"]
        people = [self.post("/emoi/v2/contacts", {"name": name, "model_route": "gpt"}).json() for name in ("甲", "乙")]
        group = self.post("/emoi/v2/conversations", {"title": "家庭", "members": [
            person["contact"]["id"] for person in people]}).json()["conversation"]
        chat = f"/emoi/v2/conversations/{group['id']}/messages"
        private_chat = f"/emoi/v2/conversations/{people[0]['conversation_id']}/messages"
        sent = {"text": "请一起确认", "nonce": uuid4().hex, "attachment": {"kind": "todo", "todo_id": task["id"]}}
        received = []

        async def model(client, url, *, json, **kwargs):
            received.append("\n".join(row["text"] for row in json["history"]))
            return httpx.Response(200, json={"text": "收到。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=model):
            self.assertEqual(self.post(chat, {**sent, "attachment": {"kind": "todo", "todo_id": secret["id"]}}).status_code, 404)
            response = self.post(chat, sent)
            self.assertEqual(response.status_code, 200, response.text)
            message = response.json()["message"]
            card = message["attachment"]
            self.assertEqual((card["title"], card["due"], card["note"], card["done"]), ("交材料", day, "请一起确认", False))
            self.assertNotIn(payload["content"], json.dumps(card, ensure_ascii=False))
            self.assertTrue(card["editable"])
            update = chat + "/" + message["id"] + "/todo"
            change = {"done": True, "version": card["version"]}
            self.assertEqual(self.client.patch(update, json=change).status_code, 401)
            other = private_chat + "/" + message["id"] + "/todo"
            self.assertEqual(self.client.patch(other, headers=self.h, json=change).status_code, 404)
            done = self.client.patch(update, headers=self.h, json=change).json()["message"]["attachment"]
            self.assertTrue(done["done"])
            self.assertEqual(self.client.patch(update, headers=self.h, json=change).json()["message"]["attachment"], done)
            self.assertEqual(self.client.patch(update, headers=self.h, json={**change, "done": False}).status_code, 409)
            saved = next(item for item in self.client.get(route, headers=self.h).json()["items"] if item["id"] == task["id"])
            self.assertTrue(saved["data"]["done"])
            self.assertTrue(self.post(chat, sent).json()["message"]["attachment"]["done"])
            self.post(chat, {"nonce": uuid4().hex, "text": "进度怎样？"})
        self.assertTrue(any("待办卡片状态：未完成" in result for result in received))
        self.assertTrue(any("待办卡片状态：已完成" in result for result in received))
        self.assertTrue(all(payload["content"] not in result for result in received))
        moved = self.client.patch(route + "/" + task["id"], headers=self.h,
                                  json={**saved, "scope": "gpt", "title": "改成私密标题"})
        self.assertEqual(moved.status_code, 200, moved.text)
        historical = self.client.get(chat, headers=self.h).json()["messages"][0]["attachment"]
        self.assertEqual(historical["title"], "交材料")
        self.assertFalse(historical["editable"])
        self.assertNotIn("version", historical)
        self.assertEqual(self.client.patch(update, headers=self.h, json={"done": False, "version": done["version"]}).status_code, 409)

    def test_daily_todo_cards_do_not_edit_tomorrows_checklist(self):
        from zoneinfo import ZoneInfo

        work = "/emoi/workspace"
        zone = "Asia/Shanghai"
        date = datetime.now(ZoneInfo(zone)).date()
        task = self.post(work, {"kind": "todo", "title": "浇花", "data": {
            "cycle": "daily", "timezone": zone, "cycle_day": date.isoformat(), "done": False}}).json()["item"]
        contact = self.create("甲")
        chat = f"/emoi/v2/conversations/{contact['conversation_id']}/messages"
        payload = {"nonce": uuid4().hex, "attachment": {"kind": "todo", "todo_id": task["id"]}}
        msg = self.post(chat, payload).json()["message"]
        self.assertTrue(msg["attachment"]["editable"])
        next_day = date.fromordinal(date.toordinal() + 1).isoformat()
        new_task = self.client.patch(work + "/" + task["id"], headers=self.h,
            json={**task, "data": {**task["data"], "cycle_day": next_day}}).json()["item"]
        stop = self.client.patch(f"{chat}/{msg['id']}/todo", headers=self.h,
                                 json={"done": True, "version": new_task["version"]})
        self.assertEqual(stop.status_code, 409)
        card = self.client.get(chat, headers=self.h).json()["messages"][0]["attachment"]
        self.assertFalse(card["editable"])
        fresh = self.post(chat, {**payload, "nonce": uuid4().hex}).json()["message"]["attachment"]
        self.assertTrue(fresh["editable"])
        self.assertNotEqual(fresh["occurrence"], msg["attachment"]["occurrence"])

    def test_shared_playlists_and_chat_cards_use_canonical_track_metadata(self):
        route = "/emoi/workspace"
        audio = "https://example.net/private-source.wav"
        tracks = [self.post(route, {"kind": "track", "scope": scope, "title": title,
                                   "data": {"artist": "演唱者", "audio_url": audio}}).json()["item"]
                  for title, scope in (("第一首", "shared"), ("第二首", "shared"), ("私密曲目", "gpt"))]
        first, second, secret = [track["id"] for track in tracks]
        payload = {"kind": "playlist", "title": "今晚听", "data": {"track_ids": [first, second]}}
        playlist = self.post(route, payload).json()["item"]
        update = route + "/" + playlist["id"]
        bad = self.client.patch(update, headers=self.h, json={**playlist, "data": {"track_ids": [secret]}})
        self.assertEqual(bad.status_code, 422)
        reordered = self.client.patch(update, headers=self.h, json={**playlist, "data": {"track_ids": [second, first]}})
        self.assertEqual(reordered.status_code, 200, reordered.text)
        listed = self.client.get(route, headers=self.h).json()["items"]
        self.assertEqual(next(rec for rec in listed if rec["id"] == playlist["id"])["data"]["track_ids"], [second, first])

        record = f"{route}/tracks/{first}/record"
        self.assertEqual(self.client.get(record).status_code, 401)
        self.assertEqual(self.client.get(f"{route}/tracks/{secret}/record", headers=self.h).status_code, 404)
        self.assertEqual(self.client.get(record, headers=self.h).json()["item"]["id"], first)
        contacts = [self.post("/emoi/v2/contacts", {"name": name, "model_route": "gpt"}).json()
                    for name in ("甲", "乙")]
        group = self.post("/emoi/v2/conversations", {"title": "家庭", "members": [c["contact"]["id"] for c in contacts]}).json()
        chats = [f"/emoi/v2/conversations/{cid}/messages" for cid in
                 (contacts[0]["conversation_id"], group["conversation"]["id"])]
        received = []

        async def model(client, url, *, json, **kwargs):
            received.append(str(json["history"]))
            return httpx.Response(200, json={"text": "收到。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=model):
            for chat in chats:
                sent = {"nonce": uuid4().hex, "text": "一起听", "attachment": {
                    "kind": "track", "track_id": first, "title": "伪造曲名", "audio_url": audio}}
                self.assertEqual(self.post(chat, {**sent, "attachment": {"kind": "track", "track_id": secret}}).status_code, 404)
                response = self.post(chat, sent)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["message"]["attachment"], {
                    "kind": "track", "track_id": first, "title": "第一首", "artist": "演唱者", "note": "一起听"})
        self.assertTrue(received)
        self.assertTrue(all("第一首" in prompt and "演唱者" in prompt and audio not in prompt and "伪造曲名" not in prompt
                            for prompt in received))
        self.assertEqual(self.client.delete(f"{route}/{first}?version=1", headers=self.h).status_code, 200)
        self.assertEqual(self.client.get(record, headers=self.h).status_code, 404)
        historical = self.client.get(chats[0], headers=self.h).json()["messages"][0]["attachment"]
        self.assertEqual(historical["title"], "第一首")
        renamed = self.client.patch(update, headers=self.h, json={**reordered.json()["item"], "title": "改名"})
        self.assertEqual(renamed.status_code, 200, renamed.text)

    def test_instrument_studio_creates_playable_reusable_track_and_stage_soundtrack(self):
        import wave

        root = "/emoi/workspace"
        studio = root + "/music/studio"
        contact = self.post("/emoi/v2/contacts", {"name": "编曲者", "model_route": "gpt"}).json()
        contact_id = contact["contact"]["id"]
        score = {
            "tempo": 96, "key": "D", "mode": "minor", "repeats": 3,
            "tracks": {name: [note] + [0] * 15 for name, note in
                       (("bells", 3), ("bass", 1), ("kick", 1), ("hat", 0))},
        }
        body = {"title": "雨后的鼓点", "contact_id": contact_id, "score": score}
        self.assertEqual(self.client.post(studio + "/preview", json=score).status_code, 401)
        self.assertEqual(self.post(studio + "/preview", {**score, "tempo": True}).status_code, 422)
        silent = {name: [0] * 16 for name in score["tracks"]}
        self.assertEqual(self.post(studio + "/save", {**body, "score": {**score, "tracks": silent}}).status_code, 422)
        preview = self.post(studio + "/preview", score)
        self.assertEqual(preview.status_code, 200, preview.text[:100])
        self.assertEqual(preview.headers["content-type"], "audio/wav")
        with wave.open(io.BytesIO(preview.content)) as one_bar:
            frames = one_bar.getnframes()
            self.assertEqual((one_bar.getnchannels(), one_bar.getframerate()), (1, 22050))
            self.assertGreater(len(set(one_bar.readframes(frames))), 32)

        model_calls = []
        answer = "\n```json\n" + json.dumps({"title": body["title"], "score": score}, ensure_ascii=False) + "\n```"
        async def draft(client, url, *, json, **kwargs):
            model_calls.append(json)
            return httpx.Response(200, json={"text": answer}, request=httpx.Request("POST", url))
        with patch("httpx.AsyncClient.post", new=draft):
            response = self.post(studio + "/draft", {"contact_id": contact_id, "prompt": "慢一些，像雨声"})
            self.assertEqual(response.json(), {"title": body["title"], "score": score})
        self.assertIn("慢一些，像雨声", model_calls[0]["messages"][-1]["content"])
        self.assertEqual(list(self.uploads.iterdir()), [])

        response = self.post(studio + "/save", body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["created"])
        track = response.json()["item"]
        self.assertEqual(track["data"]["composition"], {"score": score, "contact_id": contact_id})
        file = self.uploads / track["data"]["upload"]
        with wave.open(str(file)) as full:
            self.assertEqual(full.getnframes(), frames * 3)
        again = self.post(studio + "/save", body).json()
        self.assertFalse(again["created"])
        self.assertEqual(again["item"]["id"], track["id"])
        self.assertEqual(len(list(self.uploads.iterdir())), 1)
        edited = self.client.patch(root + "/" + track["id"], headers=self.h,
                                   json={**track, "content": "伴读用", "data": {"upload": file.name}})
        self.assertEqual(edited.json()["item"]["data"]["composition"], track["data"]["composition"])
        playlist = self.post(root, {"kind": "playlist", "title": "今晚听", "data": {"track_ids": [track["id"]]}})
        self.assertEqual(playlist.status_code, 200, playlist.text)
        for key, ident in (("reading_track", track["id"]), ("reading_playlist", playlist.json()["item"]["id"])):
            book = self.post(root, {"kind": "book", "title": "阅读", "content": "第一段", "data": {key: ident}})
            self.assertEqual(book.status_code, 200, book.text)

        scene = {"kind": "date_scene", "title": "庭院", "content": json.dumps(
                 {"turns": [], "outline": "大纲", "opening": "开场", "ending_trigger": "天亮"}),
                 "data": {"stage": "outline", "background": "背景-花园", "state": "平静",
                          "contact_id": contact_id, "music_track": track["id"]}}
        saved = self.post(root, scene)
        self.assertEqual(saved.status_code, 200, saved.text)
        stage = saved.json()["item"]
        start = self.post(root + "/living/generate", {"operation": "start", "id": stage["id"],
                          "version": stage["version"], "contact_id": contact_id})
        self.assertEqual(start.status_code, 200, start.text)
        self.assertEqual(start.json()["item"]["data"]["music_track"], track["id"])
        private = self.post(root, {"kind": "track", "scope": "gpt", "title": "私有",
                                   "data": {"audio_url": "https://example.org/audio.wav"}}).json()["item"]
        self.assertEqual(self.post(root, {**scene, "data": {**scene["data"], "music_track": private["id"]}}).status_code, 404)

    def test_cinema_watch_note_links_one_film_and_adds_a_dated_family_event(self):
        from zoneinfo import ZoneInfo

        route = "/emoi/workspace"
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        payload = {"kind": "cinema_entry", "title": "今夜的电影", "content": "留在观影记录里的短评",
                   "data": {"date": today, "status": "planned"}}
        created = self.post(route, payload).json()["item"]
        progress = {"media_id": "test-film", "progress_ms": 34100}
        saved = {**created, "data": {**payload["data"], **progress, "status": "finished", "rating": 4}}
        url = f"{route}/{created['id']}"
        self.assertEqual(self.client.patch(url, headers=self.h, json=saved).status_code, 422)
        saved["data"]["progress_key"] = "734700:2026-12-04T10:00:00Z"
        done = self.client.patch(url, headers=self.h, json=saved)
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json()["item"]["data"], saved["data"])
        self.assertEqual(self.post(route, {**payload, "data": {"media_id": "test-film"}}).status_code, 409)
        self.post(route, {**payload, "title": "明天也想看"})
        self.post(route, {**payload, "data": {"status": "finished"}})
        family = self.client.get(route + "/family", headers=self.h).json()["items"]
        movies = [entry for entry in family if entry["kind"] == "cinema_watched"]
        self.assertEqual([(entry["title"], entry["source_id"]) for entry in movies],
                         [("看完电影 · 今夜的电影", created["id"])])
        self.assertNotIn(payload["content"], str(movies))

    def test_reading_note_sets_share_selected_notes_and_create_independent_drafts(self):
        root = "/emoi/workspace"

        def book(title):
            return self.post(root, {"kind": "book", "title": title, "content": "原文甲。\n\n原文乙。"}).json()["item"]

        def note(source, para, text):
            return self.post(root, {"kind": "annotation", "title": "页边笔记", "content": text,
                                    "data": {"book_id": source["id"], "quote": ("原文甲。", "原文乙。")[para],
                                             "para": para, "start": 0, "end": 4}}).json()["item"]

        original, foreign = book("今日共读"), book("另一本书")
        here = note(original, 0, "记下前一页。")
        later = note(original, 1, "记下后一页。")
        outside = note(foreign, 0, "不要带出另一本书的批注。")
        set_id, other_id = uuid4().hex, uuid4().hex
        first = {"id": set_id, "title": "两页对照", "note_ids": [later["id"], here["id"]]}
        other = {"id": other_id, "title": "只读后一页", "note_ids": [later["id"]]}
        edit = root + "/" + original["id"]

        def save_sets(sets):
            return self.client.patch(edit, headers=self.h, json={**original, "data": {"note_sets": sets}})

        self.assertEqual(save_sets([{**first, "note_ids": [outside["id"]]}]).status_code, 422)
        self.assertEqual(save_sets([{**first, "note_ids": [here["id"]] * 2}]).status_code, 422)
        self.assertEqual(save_sets([first, first]).status_code, 422)
        saved = save_sets([first, other])
        self.assertEqual(saved.status_code, 200, saved.text)
        original = saved.json()["item"]

        drafts = root + "/stories/from-activity"
        seed = {"kind": "reading_notes", "id": original["id"], "set_id": set_id}
        draft = self.post(drafts, seed)
        self.assertEqual(draft.status_code, 200, draft.text)
        story = draft.json()["item"]
        self.assertLess(story["content"].index(here["content"]), story["content"].index(later["content"]))
        self.assertEqual(story["data"]["activity_source"], seed)
        self.assertFalse(self.post(drafts, seed).json()["created"])
        self.assertNotEqual(self.post(drafts, {**seed, "set_id": other_id}).json()["item"]["id"], story["id"])

        peer = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        chat = f"/emoi/v2/conversations/{peer['conversation_id']}/messages"
        message = {"text": "聊聊这两处", "attachment": {
            "kind": "reading_notes", "book_id": original["id"], "set_id": set_id, "notes": ["伪造内容"]}}
        calls = []

        async def model(client, url, *, json, **kwargs):
            calls.append(str(json["history"]))
            return httpx.Response(200, json={"text": "我也注意到了这两处。"}, request=httpx.Request("POST", url))

        with patch("httpx.AsyncClient.post", new=model):
            posted = self.post(chat, {**message, "nonce": uuid4().hex})
        self.assertEqual(posted.status_code, 200, posted.text)
        card = posted.json()["message"]["attachment"]
        self.assertEqual([note["id"] for note in card["notes"]], [here["id"], later["id"]])
        self.assertTrue(calls and here["content"] in calls[0])
        self.assertNotIn(outside["content"], calls[0])
        self.assertNotIn("伪造内容", calls[0])

        self.assertEqual(self.client.delete(root + "/" + here["id"], headers=self.h, params={"version": 1}).status_code, 200)
        self.assertEqual(self.post(chat, {**message, "nonce": uuid4().hex}).status_code, 409)
        hidden = self.client.patch(edit, headers=self.h, json={**original, "scope": "gpt"})
        self.assertEqual(hidden.status_code, 200, hidden.text)
        self.assertEqual(self.post(chat, {**message, "nonce": uuid4().hex}).status_code, 404)
        stored = self.client.get(chat, headers=self.h).json()["messages"][0]["attachment"]
        self.assertEqual(stored, card)

    def test_family_recap_filters_dates_and_preserves_selected_activity_snapshots(self):
        from backend.home_family import period

        root = "/emoi/workspace"
        timeline = root + "/family"
        recaps = timeline + "/recaps"
        self.assertEqual(self.client.get(timeline).status_code, 401)
        self.assertEqual(self.client.get(timeline, headers=self.h, params={"start": "2024-03-10"}).status_code, 422)
        self.assertEqual(self.client.get(timeline, headers=self.h, params={
            "start": "2020-01-01", "end": "2024-01-01"}).status_code, 422)
        _, _, since, until, _ = period("2024-03-10", "2024-03-10", "America/New_York")
        self.assertEqual((until - since).total_seconds(), 23 * 3600)

        book = self.post(root, {"kind": "book", "title": "读完的书", "content": "原文",
                                "data": {"status": "finished", "reading_finished_on": "2024-03-10"}}).json()["item"]
        film = self.post(root, {"kind": "cinema_entry", "title": "看完的电影", "content": "电影笔记留在原处",
                                "data": {"status": "finished", "date": "2024-03-11"}}).json()["item"]
        window = {"start": "2024-03-10", "end": "2024-03-10", "zone": "Asia/Shanghai"}
        feed = self.client.get(timeline, headers=self.h, params=window).json()
        self.assertEqual([item["source_id"] for item in feed["items"]], [book["id"]])
        wide = self.client.get(timeline, headers=self.h, params={**window, "end": "2024-03-11"}).json()
        self.assertEqual([item["source_id"] for item in wide["items"]], [film["id"], book["id"]])
        keys = [item["key"] for item in wide["items"]]
        payload = {**window, "end": "2024-03-11", "title": "这两天", "note": "单独留在日记的附记", "keys": keys}
        self.assertEqual(self.post(recaps, {**payload, "end": "2024-03-10"}).status_code, 409)
        saved = self.post(recaps, payload)
        self.assertEqual(saved.status_code, 200, saved.text)
        recap = saved.json()["item"]
        self.assertEqual([item["source_id"] for item in recap["data"]["family_recap"]["items"]], [book["id"], film["id"]])
        self.assertIn(payload["note"], recap["content"])
        self.assertNotIn("电影笔记留在原处", recap["content"])
        self.assertEqual(self.post(recaps, {**payload, "keys": keys[::-1]}).json(),
                         {"item": recap, "created": False})

        draft = self.post(root + "/stories/from-activity", {"kind": "family_recap", "id": recap["id"]})
        self.assertEqual(draft.status_code, 200, draft.text)
        self.assertEqual(draft.json()["item"]["content"], recap["content"])
        self.assertEqual(draft.json()["item"]["data"]["activity_source"]["id"], recap["id"])

        personal = self.client.patch(f"{root}/{book['id']}", headers=self.h, json={**book, "scope": "gpt"})
        self.assertEqual(personal.status_code, 200, personal.text)
        new_feed = self.client.get(timeline, headers=self.h, params={**window, "end": "2024-03-11"}).json()
        self.assertEqual([item["source_id"] for item in new_feed["items"]], [film["id"]])
        peer = self.create("甲")
        chat = f"/emoi/v2/conversations/{peer['conversation_id']}/messages"
        wire = {"kind": "family_recap", "recap_id": recap["id"], "items": [{"title": "伪造动态"}]}
        sent = self.post(chat, {"nonce": uuid4().hex, "attachment": wire, "text": "一起回顾"})
        self.assertEqual(sent.status_code, 200, sent.text)
        card = sent.json()["message"]["attachment"]
        self.assertEqual([item["title"] for item in card["items"]], ["读完书 · 读完的书", "看完电影 · 看完的电影"])
        self.assertNotIn("source_id", str(card))
        self.assertNotIn(payload["note"], sent.json()["message"]["text"])
        hidden = self.client.patch(f"{root}/{recap['id']}", headers=self.h, json={**recap, "scope": "gpt"})
        self.assertEqual(hidden.status_code, 200, hidden.text)
        self.assertEqual(self.post(chat, {"nonce": uuid4().hex, "attachment": wire}).status_code, 404)

    def test_cinema_marks_share_canonical_snapshots_and_seed_an_ordered_story(self):
        root = "/emoi/workspace"
        mark = {"id": uuid4().hex, "at_ms": 61000, "title": "下雪", "note": "窗边开始下雪。",
                "source_key": "734700:2026-12-04T10:00:00Z"}
        later = {**mark, "id": uuid4().hex, "at_ms": 108000, "title": "场景切换", "note": "她打开了门。"}
        body = {"kind": "cinema_entry", "title": "今夜的电影", "data": {
            "media_id": "test-film", "marks": [later, mark]}}
        self.assertEqual(self.post(root, {**body, "data": {"marks": [mark]}}).status_code, 422)
        self.assertEqual(self.post(root, {**body, "data": {**body["data"], "marks": [mark, mark]}}).status_code, 422)
        self.assertEqual(self.post(root, {**body, "data": {**body["data"], "marks": [{**mark, "at_ms": -1}]}}).status_code, 422)
        saved = self.post(root, body)
        self.assertEqual(saved.status_code, 200, saved.text)
        record = saved.json()["item"]
        self.assertEqual(record["data"]["marks"], [mark, later])
        edit_url = root + "/" + record["id"]
        self.assertEqual(self.client.patch(edit_url, headers=self.h, json={
            **record, "data": {**record["data"], "media_id": "unrelated-film"}}).status_code, 409)

        draft = self.post(root + "/stories/from-activity", {"kind": "cinema", "id": record["id"]})
        self.assertEqual(draft.status_code, 200, draft.text)
        self.assertEqual(draft.json()["item"]["content"], "01:01 · 下雪\n窗边开始下雪。\n\n01:48 · 场景切换\n她打开了门。")
        self.assertFalse(self.post(root + "/stories/from-activity", {"kind": "cinema", "id": record["id"]}).json()["created"])

        contact = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        chat = f"/emoi/v2/conversations/{contact['conversation_id']}/messages"
        received = []

        async def model(client, url, *, json, **kwargs):
            received.append(str(json["history"]))
            return httpx.Response(200, json={"text": "看到你留下的那一幕了。"}, request=httpx.Request("POST", url))
        with patch("httpx.AsyncClient.post", new=model):
            response = self.post(chat, {"nonce": uuid4().hex, "text": "一起回看", "attachment": {
                "kind": "cinema_mark", "entry_id": record["id"], "mark_id": mark["id"],
                "note": "伪造笔记", "at_ms": 9000}})
        self.assertEqual(response.status_code, 200, response.text)
        attachment = response.json()["message"]["attachment"]
        self.assertEqual(attachment["note"], mark["note"])
        self.assertEqual(attachment["at_ms"], mark["at_ms"])
        self.assertEqual(attachment["media_id"], body["data"]["media_id"])
        self.assertEqual(attachment["source_key"], mark["source_key"])
        self.assertTrue(received and "一起回看" in received[0] and mark["note"] in received[0])
        self.assertNotIn(later["note"], received[0])
        self.assertNotIn(mark["source_key"], received[0])
        self.assertNotIn("伪造笔记", received[0])

        changed = self.client.patch(edit_url, headers=self.h, json={
            **record, "data": {**record["data"], "marks": [later]}})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(self.post(chat, {"nonce": uuid4().hex, "attachment": {
            "kind": "cinema_mark", "entry_id": record["id"], "mark_id": mark["id"]}}).status_code, 404)
        history = self.client.get(chat, headers=self.h).json()["messages"]
        self.assertEqual(history[0]["attachment"], attachment)

    def test_reply_control_releases_a_held_batch_and_retries_the_latest_once(self):
        contact = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
        room = "/emoi/v2/conversations/" + contact["conversation_id"]
        control = room + "/reply-control"
        messages = room + "/messages"
        originals = [self.post(messages, {"text": text, "nonce": uuid4().hex, "wait_keyboard": True}).json()["message"]
                     for text in ("前半句", "后半句")]
        attempts = []

        async def model(client, url, *, json, **kwargs):
            attempts.append(json["turn_ids"])
            if len(attempts) == 1:
                return httpx.Response(502, request=httpx.Request("POST", url))
            return httpx.Response(200, json={"text": "已经听见。"}, request=httpx.Request("POST", url))

        self.assertEqual(self.client.post(control, json={"action": "now"}).status_code, 401)
        with patch("httpx.AsyncClient.post", new=model):
            self.assertEqual(self.post(control, {"action": "now"}).status_code, 200)
            failed = self.client.get(messages, headers=self.h).json()
            self.assertFalse(failed["queued"])
            self.assertEqual([row["delivery"] for row in failed["messages"]], ["model_failed"] * 2)
            candidate = failed["retry_message"]
            self.assertEqual(candidate, {"id": originals[-1]["id"], "attempt": 0})
            retry = {"action": "retry", "message_id": candidate["id"], "attempt": candidate["attempt"]}
            self.assertEqual(self.post(control, {**retry, "message_id": originals[0]["id"]}).status_code, 409)
            self.assertEqual(self.post(control, retry).status_code, 200)
            self.assertEqual(self.post(control, retry).status_code, 409)
            self.assertEqual(self.post(control, {"action": "now"}).status_code, 409)
        self.assertEqual(attempts, [[row["id"] for row in originals], [originals[-1]["id"]]])
        result = self.client.get(messages, headers=self.h).json()
        self.assertEqual([row["text"] for row in result["messages"]], ["前半句", "后半句", "已经听见。"])
        self.assertIsNone(result["retry_message"])

    def test_reply_control_stops_active_work_and_preserves_saved_group_replies(self):
        people = [self.post("/emoi/v2/contacts", {"name": name, "model_route": route}).json()
                  for name, route in (("甲", "gpt"), ("乙", "claude"))]
        members = [person["contact"]["id"] for person in people]
        group = self.post("/emoi/v2/conversations", {"title": "客厅", "members": members,
                          "profile": {"group_reply_mode": "manual"}}).json()["conversation"]["id"]
        direct = "/emoi/v2/conversations/" + people[0]["conversation_id"]
        living = "/emoi/v2/conversations/" + group

        async def exercise():
            entered = asyncio.Event()
            cancelled = asyncio.Event()
            finish_direct = False
            pending = []

            async def model(client, url, *, json, **kwargs):
                if json.get("group") and json["name"] == "甲":
                    return httpx.Response(200, json={"text": "第一位已经说完。"}, request=httpx.Request("POST", url))
                if finish_direct:
                    return httpx.Response(200, json={"text": "收到，再接着聊。"}, request=httpx.Request("POST", url))
                entered.set()
                try:
                    await asyncio.Future()
                finally:
                    cancelled.set()

            with patch("httpx.AsyncClient.post", new=model):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                             base_url="http://emoi.test", headers=self.h) as client:
                    try:
                        async def post(path, body):
                            return await client.request("POST", path, json=body)

                        job = asyncio.create_task(post(direct + "/messages", {"text": "原话", "nonce": uuid4().hex}))
                        pending.append(job)
                        await asyncio.wait_for(entered.wait(), timeout=2)
                        other = await post(living + "/reply-control", {"action": "stop"})
                        self.assertEqual(other.status_code, 200)
                        self.assertFalse(cancelled.is_set())
                        later = await post(direct + "/messages", {"text": "新消息", "nonce": uuid4().hex})
                        self.assertEqual(later.json()["message"]["delivery"], "queued")
                        stopped = await asyncio.wait_for(post(direct + "/reply-control", {"action": "stop"}), 2)
                        self.assertEqual(stopped.json()["stopped_messages"], 2)
                        await asyncio.wait_for(job, 2)
                        self.assertTrue(cancelled.is_set())
                        saved = (await client.get(direct + "/messages")).json()
                        self.assertFalse(saved["replying"] or saved["queued"])
                        self.assertEqual([(row["text"], row["delivery"]) for row in saved["messages"]],
                                         [("原话", "stopped"), ("新消息", "stopped")])
                        finish_direct = True
                        retry = saved["retry_message"]
                        self.assertEqual((await post(direct + "/reply-control", {"action": "retry",
                                         "message_id": retry["id"], "attempt": retry["attempt"]})).status_code, 200)
                        finish_direct = False
                        entered.clear()
                        cancelled.clear()
                        await post(living + "/messages", {"text": "轮流聊", "nonce": uuid4().hex})
                        job = asyncio.create_task(post(living + "/group-turn", {"id": str(uuid4()),
                            "contact_id": members[0], "partner_id": members[1], "rounds": 1}))
                        pending.append(job)
                        await asyncio.wait_for(entered.wait(), timeout=2)
                        group_stop = await asyncio.wait_for(post(living + "/reply-control", {"action": "stop"}), 2)
                        self.assertEqual(group_stop.status_code, 200)
                        await asyncio.wait_for(job, 2)
                        self.assertTrue(cancelled.is_set())
                        result = (await client.get(living + "/messages")).json()
                        self.assertFalse(result["replying"])
                        self.assertEqual(result["group_turn"]["state"], "stopped")
                        self.assertEqual(result["group_turn"]["replies"], 1)
                        self.assertEqual([row["text"] for row in result["messages"]], ["轮流聊", "第一位已经说完。"])
                    finally:
                        for task in pending:
                            task.cancel()
                        await asyncio.gather(*pending, return_exceptions=True)

        asyncio.run(exercise())

    def test_group_replies_are_ordered_isolated_and_idempotent(self):
        a = self.post("/emoi/v2/contacts", {"name":"甲","notes":"甲的私有档案","model_route":"gpt"}).json()
        b = self.post("/emoi/v2/contacts", {"name":"乙","notes":"乙的私有档案","model_route":"claude"}).json()
        direct = "/emoi/v2/conversations/" + a["conversation_id"] + "/messages"
        payloads = []

        def reply(request):
            import json
            data = json.loads(request.content)
            payloads.append(data)
            return httpx.Response(200, json={"text": data["name"] + "的回复"})

        real_client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient", side_effect=lambda **kwargs:
                   real_client(transport=httpx.MockTransport(reply), **kwargs)):
            self.post(direct, {"text":"私聊独有内容","nonce":uuid4().hex})
            payloads.clear()
            members = [a["contact"]["id"], b["contact"]["id"]]
            group = self.post("/emoi/v2/conversations", {"title":"测试群","members":members}).json()["conversation"]
            url = "/emoi/v2/conversations/" + group["id"] + "/messages"
            message = {"text":"群聊问候","nonce":uuid4().hex}
            self.assertTrue(self.post(url, message).json()["model_dispatched"])
            self.assertTrue(self.post(url, message).json()["already_saved"])

        self.assertEqual([data["route"] for data in payloads], ["gpt","claude"])
        self.assertEqual([row["text"] for row in payloads[1]["history"]], ["群聊问候","甲的回复"])
        self.assertEqual([data["notes"] for data in payloads], ["甲的私有档案","乙的私有档案"])
        result = self.client.get(url, headers=self.h).json()
        self.assertFalse(result["replying"])
        self.assertEqual([row["contact_id"] for row in result["messages"]], [None,*members])
        self.assertEqual(result["messages"][0]["delivery"], "replied")

    def test_thread_quotes_and_search_keep_sources_in_same_conversation(self):
        first, second = self.create("甲"), self.create("乙")
        one, two = [f"/emoi/v2/conversations/{p['conversation_id']}/messages" for p in (first, second)]
        original = self.post(one, {"text": "同一个关键词", "nonce": uuid4().hex}).json()["message"]
        self.post(two, {"text": "同一个关键词", "nonce": uuid4().hex})
        payload = {"text": "引用你的原话", "nonce": uuid4().hex, "quote_id": original["id"]}
        self.assertEqual(self.post(two, payload).status_code, 404)
        quote = self.post(one, payload).json()["message"]
        self.assertEqual(quote["quote"], {"id": original["id"], "text": original["text"], "speaker": "我"})
        self.assertTrue(self.post(one, payload).json()["already_saved"])
        self.client.patch(f"{one}/{original['id']}/content", headers=self.h, json={"revision": 0, "text": "改了文字"})
        page = self.client.get(one, headers=self.h).json()["messages"]
        self.assertEqual(page[-1]["quote"], quote["quote"])
        result = self.client.get("/emoi/v2/message-search", headers=self.h,
                                 params={"q": "关键词", "conversation_id": first["conversation_id"]}).json()
        self.assertEqual([row["id"] for row in result["matches"]], [original["id"]])

    def test_alternating_group_caps_turns_routes_members_and_stops_on_repetition(self):
        one, two = [self.post("/emoi/v2/contacts", {"name": name, "model_route": route}).json()["contact"]["id"]
                    for name, route in (("谢临川", "gpt"), ("苏谨闻", "claude"))]
        group = self.post("/emoi/v2/conversations", {"title": "三人聊天", "members": [one, two],
                          "profile": {"group_reply_mode": "alternating", "group_rounds": 3}}).json()["conversation"]
        url = f"/emoi/v2/conversations/{group['id']}/messages"
        calls = []
        def provider(request):
            calls.append(json.loads(request.content))
            text = "继续聊一个可以核对的新观点" if len(calls) != 2 else "我补充另一个不同方向的意见"
            return httpx.Response(200, json={"text": text})
        client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient",
                   side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
            self.assertEqual(self.post(url, {"text": "讨论一下", "nonce": uuid4().hex}).status_code, 200)
            self.assertEqual([call["route"] for call in calls], ["gpt", "claude", "gpt"])
            self.assertIn("继续聊一个", calls[1]["history"][-1]["text"])
            rows = self.client.get(url, headers=self.h).json()["messages"]
            self.assertEqual([row["contact_id"] for row in rows], [None, one, two])
            calls.clear()
            self.assertEqual(self.post(url, {"text": "@苏谨闻 你怎么看", "nonce": uuid4().hex}).status_code, 200)
            self.assertEqual([call["route"] for call in calls], ["claude"])
        selected = self.client.get(url.removesuffix("/messages") + "/group-history", headers=self.h,
                                   params={"speaker": one}).json()
        self.assertEqual(len(selected["rows"]), 1)
        self.assertEqual(selected["rows"][0]["speaker"], "谢临川")

    def test_saved_speech_routes_to_contact_voice_and_expires_when_edited(self):
        one, two = [self.post("/emoi/v2/contacts", {"name": name, "model_route": route,
                     "profile": {"voice_connection": name + "-voice"}}).json()
                    for name, route in (("甲", "gpt"), ("乙", "claude"))]
        generated = []
        self.creative_media["voice"] = lambda voice, text: generated.append((voice, text)) or b"fixture"
        client = httpx.AsyncClient
        with patch("backend.emoi_contacts.httpx.AsyncClient",
                   side_effect=lambda **_: client(transport=httpx.MockTransport(
                       lambda _: httpx.Response(200, json={"text": "一条回复"})))):
            for person in (one, two):
                url = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
                self.assertEqual(self.post(url, {"text": "读一段", "nonce": uuid4().hex}).status_code, 200)
                reply = self.client.get(url, headers=self.h).json()["messages"][-1]
                route = f"{url}/{reply['id']}"
                saved = self.post(route + "/speech", {})
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertEqual(saved.json(), self.post(route + "/speech", {}).json())
                self.assertIn("speech", self.client.get(url, headers=self.h).json()["messages"][-1])
                updated = self.client.patch(route + "/content", headers=self.h, json={"text": "更正", "revision": 0})
                self.assertNotIn("speech", updated.json()["message"])
                self.assertEqual(self.post(route + "/speech", {}).status_code, 200)
        self.assertEqual(generated, [("甲-voice", "一条回复"), ("甲-voice", "更正"),
                                     ("乙-voice", "一条回复"), ("乙-voice", "更正")])

    def test_stop_regenerating_cancels_only_matching_request(self):
        async def exercise():
            person = self.post("/emoi/v2/contacts", {"name": "甲", "model_route": "gpt"}).json()
            url = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
            generation = str(uuid4())
            started = asyncio.Event()
            release = asyncio.Event()
            async def provider(request):
                body = json.loads(request.content)
                if request.url.path.endswith("/living-generate"):
                    self.assertIn("只写一句", body["messages"][-1]["content"])
                    started.set()
                    await release.wait()
                return httpx.Response(200, json={"text": "原回复"})
            client = httpx.AsyncClient
            async with client(transport=httpx.ASGITransport(app=self.app), base_url="http://emoi",
                              headers=self.h) as api:
                with patch("backend.emoi_contacts.httpx.AsyncClient",
                           side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
                    await api.post(url, json={"text": "来聊天", "nonce": uuid4().hex})
                    reply = (await api.get(url)).json()["messages"][-1]
                    route = f"{url}/{reply['id']}/regenerate"
                    draft = asyncio.create_task(api.post(route, json={"revision": 0, "generation_id": generation,
                                                                      "instruction": "只写一句"}))
                    try:
                        await asyncio.wait_for(started.wait(), 2)
                        unrelated = await api.post(route + "/stop", json={"generation_id": str(uuid4())})
                        self.assertFalse(unrelated.json()["stopped"])
                        stop = await api.post(route + "/stop", json={"generation_id": generation})
                        self.assertTrue(stop.json()["stopped"])
                        self.assertEqual((await draft).status_code, 409)
                    finally:
                        release.set()
                        await asyncio.gather(draft, return_exceptions=True)
                    self.assertEqual((await api.get(url)).json()["messages"][-1]["text"], "原回复")
        asyncio.run(exercise())

    def test_manual_group_archive_requires_confirmation_and_never_queues_private_rows(self):
        first, second = self.create("甲"), self.create("乙")
        people = [person["contact"]["id"] for person in (first, second)]
        group = self.post("/emoi/v2/conversations", {"title": "群", "members": people,
                          "profile": {"ob_server": "shared", "group_ob_manual": True}}).json()["conversation"]
        root = f"/emoi/v2/conversations/{group['id']}"
        private = self.post(f"/emoi/v2/conversations/{first['conversation_id']}/messages",
                            {"text": "私聊", "nonce": uuid4().hex}).json()["message"]
        chat = self.post(root + "/messages", {"text": "群聊", "nonce": uuid4().hex}).json()["message"]
        def archive(row):
            return self.post(root + f"/group-history/{row['id']}/archive", {})
        with connect(self.path) as db:
            self.assertFalse(db.execute("SELECT 1 FROM emoi_ob_outbox").fetchone())
        self.assertEqual(archive(private).status_code, 404)
        self.assertEqual(archive(chat).json(), {"status": "pending"})
        self.assertEqual(archive(chat).json(), {"status": "pending"})
        with connect(self.path) as db:
            job, = db.execute("SELECT message_id,server,contact_id FROM emoi_ob_outbox").fetchall()
            self.assertEqual(tuple(job), (chat["id"], "shared", ""))

    def test_owner_interjection_preempts_active_alternating_discussion(self):
        async def exercise():
            one, two = [self.post("/emoi/v2/contacts", {"name": name, "model_route": route}).json()["contact"]["id"]
                        for name, route in (("甲", "gpt"), ("乙", "claude"))]
            group = self.post("/emoi/v2/conversations", {"title": "三人", "members": [one,two],
                              "profile": {"group_reply_mode": "alternating", "group_rounds": 2}}).json()["conversation"]
            room = f"/emoi/v2/conversations/{group['id']}/messages"
            entered = asyncio.Event()
            cancelled = asyncio.Event()
            release = asyncio.Event()
            async def provider(request):
                entered.set()
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    cancelled.set()
                    raise
                return httpx.Response(200, json={"text":"过时的发言"})
            client = httpx.AsyncClient
            async with client(transport=httpx.ASGITransport(app=self.app), base_url="http://emoi",
                              headers=self.h) as api:
                with patch("backend.emoi_contacts.httpx.AsyncClient",
                           side_effect=lambda **_: client(transport=httpx.MockTransport(provider))):
                    discussion = asyncio.create_task(api.post(room, json={"text": "开始", "nonce": uuid4().hex}))
                    try:
                        await asyncio.wait_for(entered.wait(), 2)
                        live = (await api.get(room)).json()["group_progress"]
                        self.assertEqual((live["speaker_id"], live["step"], live["total"]), (one, 1, 4))
                        await api.post(room, json={"text": "我先插一句", "nonce": uuid4().hex})
                        await asyncio.wait_for(cancelled.wait(), 2)
                        await discussion
                        rows = (await api.get(room)).json()["messages"]
                        self.assertEqual([row["text"] for row in rows], ["开始","我先插一句"])
                        self.assertEqual([row["delivery"] for row in rows], ["interrupted","queued"])
                    finally:
                        release.set()
                        await asyncio.gather(discussion, return_exceptions=True)
        asyncio.run(exercise())

    def test_v91_messages_keep_identity_and_time_after_message_schema_upgrade(self):
        person = self.create("乙")
        url = f"/emoi/v2/conversations/{person['conversation_id']}/messages"
        old = self.post(url, {"text": "旧消息", "nonce": uuid4().hex}).json()["message"]
        with connect(self.path) as db:
            db.execute("ALTER TABLE emoi_v2_messages DROP COLUMN quoted_message")
            db.execute("ALTER TABLE emoi_v2_messages DROP COLUMN speech")
        self.runtime["init"]()
        self.runtime["init"]()
        page = self.client.get(url, headers=self.h).json()["messages"]
        self.assertEqual(page, [old])


if __name__ == "__main__":
    unittest.main()
