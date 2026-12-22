"""Weekly schedule delivery and the existing one-off occurrence boundary."""
import asyncio
from datetime import datetime, timedelta
import unittest

from backend.emoi_contacts import connect
from backend import home_schedule, workspace
import test_emoi_contacts_v2 as fixtures


class WeeklyReminderTests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post
    create = fixtures.ContactIsolationTests.create

    def test_weekly_opt_in_tracks_overrides_and_preserves_one_off_priority(self):
        first, second = self.create("甲"), self.create("乙")
        day = datetime.now(home_schedule.ZONE).date() + timedelta(days=2)
        base = "/emoi/workspace"
        weekly_path = base + "/schedule/weekly-reminders"
        routine = self.post(base, {"kind": "routine", "title": "每周共读",
            "data": {"weekday": day.weekday(), "start": "00:30", "end": "01:30"}}).json()["item"]
        request_path = weekly_path + "/" + routine["id"]
        weekly_settings = {"enabled": True, "target": "contact:" + first["contact"]["id"], "lead": 60, "revision": 0}

        def due(week, hour=0, minute=30, lead=60):
            local_day = day + timedelta(weeks=week)
            stamp = datetime(local_day.year, local_day.month, local_day.day, hour, minute, tzinfo=home_schedule.ZONE)
            return int(stamp.timestamp()) - lead * 60

        def tick(stamp):
            return asyncio.run(self.schedule["tick"](stamp))

        self.assertEqual(tick(due(0)), 0)
        self.assertEqual(self.client.get(weekly_path).status_code, 401)
        self.assertEqual(self.client.put(request_path, json=weekly_settings).status_code, 401)
        saved = self.client.put(request_path, headers=self.h, json=weekly_settings)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["item"]["revision"], 1)
        self.assertEqual(self.client.put(request_path, headers=self.h, json=weekly_settings).status_code, 409)
        workspace.init(self.path)
        self.assertEqual(self.client.get(weekly_path, headers=self.h).json()["items"], [saved.json()["item"]])

        self.assertEqual(tick(due(0) - 1), 0)
        self.assertEqual(tick(due(0) + 60), 1)  # recovered within the delivery grace window
        self.assertEqual(tick(due(0) + 120), 0)
        for week, args in ((1, {"start": "00:30", "end": "01:30", "skipped": True}),
                           (2, {"start": "08:30", "end": "09:30"})):
            changed = self.post(base, {"kind": "routine", "title": "当天安排",
                "data": {"date": str(day + timedelta(weeks=week)), "rule_id": routine["id"], **args}})
            self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual(tick(due(1)), 0)
        self.assertEqual(tick(due(2)), 0)
        self.assertEqual(tick(due(2, hour=8)), 1)

        one_day = base + f"/schedule/reminders/{routine['id']}/{day + timedelta(weeks=3)}"
        manual = self.client.put(one_day, headers=self.h, json={
            "enabled": True, "target":"contact:" + second["contact"]["id"], "lead": 0, "revision": 0,
        })
        self.assertEqual(manual.status_code, 200, manual.text)
        self.assertEqual(tick(due(3)), 0)
        self.assertEqual(tick(due(3, lead=0)), 1)
        paused = self.client.put(request_path, headers=self.h, json={"enabled": False, "revision": 1})
        self.assertEqual(paused.status_code, 200, paused.text)
        self.assertFalse(paused.json()["item"]["enabled"])
        self.assertEqual(tick(due(4)), 0)

        with connect(self.path) as db:
            rows = db.execute("SELECT conversation_id,text FROM emoi_v2_messages ORDER BY rowid").fetchall()
            self.assertEqual([row["conversation_id"] for row in rows],
                             [first["conversation_id"], first["conversation_id"], second["conversation_id"]])
            self.assertIn("当天安排", rows[1]["text"])
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")

    def test_weekly_configuration_rejects_one_off_and_private_routines(self):
        recipient = self.create("甲")
        base = "/emoi/workspace"
        day = datetime.now(home_schedule.ZONE).date() + timedelta(days=2)
        settings = {"enabled": True, "target":"contact:" + recipient["contact"]["id"], "lead":0, "revision":0}
        for scope, time in (("shared", {"date":str(day)}), ("gpt", {"weekday":day.weekday()})):
            routine = self.post(base, {"kind":"routine", "scope":scope, "title":"排除项",
                "data":{"start":"09:00", "end":"10:00", **time}}).json()["item"]
            path = base + "/schedule/weekly-reminders/" + routine["id"]
            self.assertEqual(self.client.put(path, headers=self.h, json=settings).status_code, 422)
        self.assertEqual(self.client.get(base+"/schedule/weekly-reminders", headers=self.h).json()["items"], [])


class FamilySharingTests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post
    create = fixtures.ContactIsolationTests.create

    def test_contact_wish_stays_out_of_shared_recap(self):
        recipient = self.create("甲")["contact"]["id"]
        base = "/emoi/workspace"
        for title, data in (("专属心愿", {"contact_id":recipient}), ("共同心愿", {})):
            result = self.post(base, {"kind":"wish", "title":title, "data":{**data, "status":"fulfilled"}})
            self.assertEqual(result.status_code, 200, result.text)
        day = datetime.now(home_schedule.ZONE).date().isoformat()
        date_range = {"start":day, "end":day, "zone":home_schedule.ZONE.key}
        feed = self.client.get(base+"/family", headers=self.h, params=date_range).json()["items"]
        private = next(row for row in feed if row["contact_id"] == recipient)
        shared = next(row for row in feed if row["kind"] == "wish_fulfilled" and not row["contact_id"])
        with connect(self.path) as db:
            context = workspace.family_context(db, home_schedule.ZONE.key)
        self.assertIn("实现了心愿 · 共同心愿", {row["title"] for row in context})
        self.assertNotIn("实现了心愿 · 专属心愿", {row["title"] for row in context})
        recap = {**date_range, "title":"共用回顾"}
        self.assertEqual(self.post(base+"/family/recaps", {**recap, "keys":[shared["key"], private["key"]]}).status_code, 403)
        published = self.post(base+"/family/recaps", {**recap, "keys":[shared["key"]]})
        self.assertEqual(published.status_code, 200, published.text)
        self.assertIn("共同心愿", published.json()["item"]["content"])
