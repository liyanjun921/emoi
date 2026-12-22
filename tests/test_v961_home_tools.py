"""Exercise home tool discovery, execution-time revocation and the real chat path."""

import json
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx

from backend import emoi_home_tools as tools
from backend.emoi_contacts import connect
import test_emoi_contacts_v2 as fixtures
from tests.test_emoi import loop


class HomeToolsTests(TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def person(self, name):
        payload = self.post("/emoi/v2/contacts", {"name": name, "model_route": "gpt"}).json()
        return payload["conversation_id"], payload["contact"]["id"]

    def grant(self, contact, feature, operation, effect="allow", revision=0):
        r = self.client.put(f"/emoi/v2/contacts/{contact}/capabilities/{feature}/{operation}",
                            headers=self.h, json={"effect": effect, "revision": revision})
        self.assertEqual(r.status_code, 200, r.text)

    def test_catalogue_has_all_ten_domains_and_rechecks_revocation_and_scope(self):
        room, contact = self.person("甲")
        other_room, other = self.person("乙")
        self.assertEqual(tools.discovery(self.path, room, contact), {})
        self.assertEqual(len(tools.TOOLS), 10)
        self.grant(contact, "health", "steps")
        catalogue = tools.discovery(self.path, room, contact)
        self.assertEqual(list(catalogue), ["health_read"])
        self.assertEqual(catalogue["health_read"]["schema"]["properties"]["metric"]["enum"], ["steps"])
        for wrong_room, speaker, args in (
                (room, other, {"metric": "steps"}),
                (other_room, contact, {"metric": "steps"}),
                (room, contact, {"metric": "weight"})):
            self.assertEqual(tools.execute(self.path, wrong_room, speaker, "health_read", args)["status"], "denied")
        self.grant(contact, "health", "steps", effect="deny", revision=1)
        self.assertEqual(tools.execute(self.path, room, contact, "health_read", {"metric": "steps"})["status"], "denied")

    def test_contact_message_can_use_granted_tool_and_only_its_result(self):
        room, person = self.person("甲")
        self.grant(person, "health", "steps")
        path = "/emoi/workspace/health/manual/2026-12-08/"
        for metric, value in (("steps", 15873), ("weight", 44.27)):
            r = self.client.put(path + metric, headers=self.h, json={"value": value, "revision": 0})
            self.assertEqual(r.status_code, 200, r.text)
        seen = []

        async def model(binding, route, messages, sink=None):
            seen.append(json.dumps(messages, ensure_ascii=False))
            return '[生活工具:health_read {"metric":"steps"}]' if len(seen) == 1 else "记录里是 15873 步。"

        async def request(client, url, *, json, **kwargs):
            self.assertEqual(json["home_tool_room"], room)
            reply = await loop.generate_contact_reply(json)
            return httpx.Response(200, json=reply, request=httpx.Request("POST", url))

        with patch.object(loop, "RELAY_DB", self.path), patch.object(loop, "contact_model", return_value=()), \
                patch.object(loop, "contact_model_text", side_effect=model), patch("httpx.AsyncClient.post", new=request):
            response = self.post(f"/emoi/v2/conversations/{room}/messages", {"text": "走了几步？", "nonce": uuid4().hex})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("health_read", seen[0])
        self.assertNotIn("15873", seen[0])
        self.assertIn("15873", seen[1])
        self.assertNotIn("44.27", seen[1])
        history = self.client.get(f"/emoi/v2/conversations/{room}/messages", headers=self.h).json()["messages"]
        self.assertIn("15873", history[-1]["text"])
        self.assertNotIn("[生活工具", str(history))
        with connect(self.path) as db:
            audit = db.execute("""SELECT decision FROM emoi_capability_audit
                WHERE contact_id=? AND source='health_read' ORDER BY sequence""", (person,)).fetchall()
        self.assertEqual([row[0] for row in audit], ["allow", "succeeded"])
