"""Use real v2 storage, AionsHome deck and prompt builder, substituting only model transport."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import test_emoi_contacts_v2 as fixtures
from backend.emoi_contacts import connect
from backend.vendor.aionshome import intimacy_skill


class NativeScenes(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def exercise(self, group):
        examples = str(Path(__file__).resolve().parents[1] / "examples")
        sys.path.insert(0, examples)
        try:
            import api_loop
        finally:
            sys.path.remove(examples)
        people = [self.post("/emoi/v2/contacts", {"name":name, "model_route":"gpt"}).json()
                  for name in ("甲", "乙")]
        room = people[0]["conversation_id"]
        if group:
            room = self.post("/emoi/v2/conversations", {"title":"家", "members":[p["contact"]["id"] for p in people]}).json()["conversation"]["id"]
        base = f"/emoi/v2/conversations/{room}"
        url = base + "/intimacy"
        self.assertEqual(self.client.get(url).status_code,401)
        def change(action, rev):
            return self.client.put(url, headers=self.h, json={"action":action,"revision":rev,"deck":"aionshome"})
        enabled = change("enable", 0).json()
        state = change("draw", enabled["revision"]).json()
        self.assertEqual(state["state"], "active")
        self.assertNotIn("card",state)
        self.assertEqual(change("exit",0).status_code,409)
        self.runtime["init"]()
        preview = self.client.get(url+"?preview=true",headers=self.h).json()
        card = preview["card"]["native"]
        self.assertEqual(card["mode"], "group" if group else "private")
        self.assertEqual(self.client.get(f"/emoi/v2/conversations/{people[1]['conversation_id']}/intimacy",headers=self.h).json()["state"],"off")
        requests, prompts = [], []
        async def model(binding, route, messages, sink=None):
            prompts.append(messages[0]["content"])
            return "收到"
        async def loop_request(client,url,*,json,**kwargs):
            requests.append(json)
            result=await api_loop.generate_contact_reply(json)
            return httpx.Response(200,json=result,request=httpx.Request("POST",url))
        def send(text):
            response=self.post(base+"/messages",{"text":text,"nonce":uuid4().hex})
            self.assertEqual(response.status_code,200,response.text)
            return response.json()["message"]
        with patch.object(api_loop,"contact_model",return_value=({}, {}, False, False)), \
             patch.object(api_loop,"contact_model_text",side_effect=model), \
             patch("httpx.AsyncClient.post",new=loop_request):
            msg=send("本轮隔离内容")
            self.assertEqual(msg["scene_round"],state["round_id"])
            names=("甲","乙") if group else ("甲",)
            self.assertEqual(len(prompts),len(names))
            summary=self.client.get(url,headers=self.h).json()
            self.assertNotIn("card", summary)
            self.assertEqual(summary["deck"],"aionshome")
            self.assertEqual({p["name"] for p in summary["participants"] if p["replied"]}, set(names))
            for prompt,req in zip(prompts,requests):
                self.assertIn(intimacy_skill._full_card_prompt(card,card["mode"],actor_names=names),prompt)
                self.assertFalse(req["ob_write"] or req["ob_read"] or req["home_tool_room"])
            send("接着聊")
            self.assertIn(intimacy_skill._anchor_prompt(card,card["mode"],actor_names=names),prompts[-1])
            self.assertEqual(change("exit",state["revision"]).json()["state"],"off")
            send("回到普通会话")
            self.assertFalse(requests[-1]["group_scene"])
            self.assertNotIn("本轮隔离内容",str(requests[-1]["history"]))
        with connect(self.path) as db:
            self.assertFalse(db.execute("SELECT 1 FROM emoi_ob_outbox WHERE message_id=?", (msg["id"],)).fetchone())

    def test_private(self):
        self.exercise(False)

    def test_group(self):
        self.exercise(True)
