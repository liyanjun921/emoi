from unittest import TestCase
from uuid import uuid4

from backend.emoi_contacts import connect
import test_emoi_contacts_v2 as fixtures


class HomeEventTests(TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def test_notifications_survive_initialization_and_duplicate_guest_note(self):
        path = "/emoi/workspace/notifications"
        self.assertEqual(self.client.get(path).status_code, 401)
        invite = self.post("/emoi/guestbook/invites", {"alias": "朋友"}).json()
        auth = {"Authorization": "Bearer " + invite["secret"]}
        note = {"request_id": str(uuid4()), "text": "只应在留言里出现的正文"}
        for _ in range(2):
            self.assertEqual(self.client.post("/emoi/guestbook/visit", json=note, headers=auth).status_code, 200)
        self.assertEqual(self.client.get(path, headers=auth).status_code, 401)
        from backend import workspace
        workspace.init(self.path)
        data = self.client.get(path, headers=self.h).json()
        self.assertNotIn(note["text"], str(data))
        item, = data["items"]
        self.assertEqual((item["source_id"], item["event_type"]), (invite["id"], "guest_note_received"))
        endpoint = f'{path}/{item["event_id"]}/read'
        first = self.client.put(endpoint, headers=self.h).json()
        self.assertTrue(first["read_at"])
        self.assertEqual(self.client.put(endpoint, headers=self.h).json(), first)
        self.assertEqual(self.client.get(path + "?unread=true", headers=self.h).json()["items"], [])

    def test_events_keep_business_ids_and_privacy(self):
        wish = self.post("/emoi/workspace", {"kind": "wish", "scope": "gpt", "title": "私人愿望"}).json()["item"]
        response = self.client.patch("/emoi/workspace/" + wish["id"], headers=self.h,
                                     json={**wish, "data": {"status": "fulfilled"}})
        self.assertEqual(response.status_code, 200, response.text)
        with connect(self.path) as db:
            row = db.execute("SELECT * FROM emoi_home_events").fetchone()
            self.assertEqual((row["source_id"], row["event_type"], row["visibility"], row["permission_scope"]),
                             (wish["id"], "wish_fulfilled", "private", "owner"))
            self.assertNotIn("私人愿望", row["payload"])
