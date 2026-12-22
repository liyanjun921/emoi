"""Production guard contracts with temporary contact state and a controlled OB adapter."""

import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, patch

import test_emoi_contacts_v2 as fixtures
from tests.test_emoi import loop


class ObGuardTests(TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def test_bound_ob_alias_conflict_and_revocation_after_recall(self):
        def contact(name, server):
            return self.post("/emoi/v2/contacts", {
                "name": name, "model_route": "gpt", "profile": {"ob_server": server},
            }).json()["contact"]["id"]

        owner = contact("甲", "ob-space-one")
        other = contact("乙", "ob-space-two")
        body = {"contact_id": owner, "route": "gpt", "ob_guard": True,
                "profile": {"ob_server": "ob-space-one"}, "history": [{"author": "human", "text": "请回忆"}]}
        auth = {"Authorization": "Bearer " + loop.RELAY_SECRET}
        servers = {name: SimpleNamespace(cfg={"url": "https://ob.example.invalid/mcp"})
                   for name in ("ob-space-one", "ob-space-two")}
        permission = f"/emoi/v2/contacts/{owner}/capabilities/ob/read"

        async def controlled_recall(server, _query):
            if not server:
                return "unbound", ""
            changed = self.client.put(permission, headers=self.h, json={"effect": "deny", "revision": 0})
            self.assertEqual(changed.status_code, 200)
            return "read", "检索期间已撤权的原文"

        with fixtures.TestClient(loop.app) as client, patch.object(loop, "RELAY_DB", self.path), \
                patch.object(loop.mcp_manager, "servers", servers), \
                patch.object(loop, "contact_recall", new=AsyncMock(side_effect=controlled_recall)) as recall, \
                patch.object(loop, "contact_model", return_value=()), \
                patch.object(loop, "contact_model_text", new=AsyncMock(return_value="收到。")) as reply:
            self.assertEqual(client.post("/loop/contact-reply", json=body).status_code, 401)
            self.assertEqual(client.post("/loop/contact-archive", json={}).status_code, 401)
            recall.assert_not_called()
            conflict = client.post("/loop/contact-reply", headers=auth, json=body)
            self.assertEqual(conflict.status_code, 200)
            self.assertEqual(recall.await_args.args[0], "")
            self.assertEqual(self.client.patch(f"/emoi/v2/contacts/{other}", headers=self.h,
                json={"profile": {"ob_server": ""}}).status_code, 200)
            response = client.post("/loop/contact-reply", headers=auth, json=body)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["ob_read"], "denied")
            self.assertNotIn("检索期间已撤权的原文", json.dumps(reply.await_args.args, ensure_ascii=False))
