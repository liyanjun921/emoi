"""Late card changes preserve the prompt and transcript of a running turn."""
import asyncio
import threading
import unittest
from uuid import uuid4
from unittest.mock import patch

import httpx

from backend.emoi_contacts import connect
import test_emoi_contacts_v2 as fixtures


class SceneTests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def test_deferred_change_activates_after_reply_and_keeps_room_history(self):
        people = [self.post("/emoi/v2/contacts",{"name":n,"model_route":"gpt"}).json()["contact"]["id"]
                  for n in ("甲","乙")]
        room = self.post("/emoi/v2/conversations", {"title":"同一房间","members":people}).json()["conversation"]["id"]
        base = f"/emoi/v2/conversations/{room}"
        endpoint = base + "/intimacy"

        def change(action, revision):
            response = self.client.put(endpoint, headers=self.h, json={"action":action,"revision":revision})
            self.assertEqual(response.status_code,200,response.text)
            return response.json()

        started, resume = threading.Event(), threading.Event()
        prompts = []

        async def reply(client, url, *, json, **kwargs):
            prompts.append(json["group_scene"])
            started.set()
            if not await asyncio.to_thread(resume.wait, 8):
                raise RuntimeError("fixture timed out")
            return httpx.Response(200,json={"text":"旧轮的回复"},request=httpx.Request("POST",url))

        first = change("draw", change("enable",0)["revision"])
        result = []
        send = threading.Thread(target=lambda:result.append(
            self.post(base+"/messages",{"text":"开场","nonce":uuid4().hex})))
        with patch("httpx.AsyncClient.post",new=reply):
            send.start()
            try:
                self.assertTrue(started.wait(8))
                pending = change("draw", first["revision"])
                self.assertTrue(pending["pending"])
                self.assertEqual(pending["round_id"],first["round_id"])
                self.assertEqual(len(self.client.get(endpoint+"/history",headers=self.h).json()["rounds"]),1)
            finally:
                resume.set()
                send.join(timeout=8)
        self.assertFalse(send.is_alive())
        self.assertEqual(result[0].status_code,200)
        current = self.client.get(endpoint,headers=self.h,params={"preview":"true"}).json()
        self.assertFalse(current["pending"])
        self.assertNotEqual(current["round_id"],first["round_id"])
        self.assertIn("turn_style",current["card"])
        rounds = self.client.get(endpoint+"/history",headers=self.h).json()["rounds"]
        self.assertEqual([row["round_id"] for row in rounds],[current["round_id"],first["round_id"]])
        self.assertTrue(rounds[1]["ended_at"])
        self.assertTrue(all(rounds[1]["card"]["activity"] in prompt for prompt in prompts))
        with connect(self.path) as db:
            saved = db.execute("SELECT scene_round FROM emoi_v2_messages WHERE text='旧轮的回复'").fetchall()
        self.assertTrue(saved)
        self.assertTrue(all(row[0]==first["round_id"] for row in saved))
        self.assertEqual(self.client.get(endpoint+"/history").status_code,401)
