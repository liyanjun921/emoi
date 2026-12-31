import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend import emoi_aions_live as live


class LiveTests(unittest.TestCase):
    def setUp(self):
        def auth(req):
            if req.headers.get("Authorization") != "Bearer owner":
                raise HTTPException(401)
        app = FastAPI()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = temp.name + "/groups.db"
        live.register(app, {"DB_PATH": self.db, "SECRET": "mock", "check_auth": auth}, lambda: "https://native.invalid")
        self.client = TestClient(app)
        self.paths = []
        self.room = {"id": "r", "title": "group", "message_count": 1, "type": "group", "persona": "private"}
        self.messages = [{"id": "m", "sender": "aion", "content": "hello", "created_at": 1700000000,
                          "room_id": "r", "attachments": [{"url": "https://invalid/img.png"},
                                                         {"url": "/uploads/../keys.png"},
                                                         {"url": "/cr-uploads/2025-01-02/a.png"}]}]

        def serve(req):
            self.assertEqual(req.headers["host"], "native.invalid")
            self.assertNotIn("Authorization", req.headers)
            self.assertIn("__Host-EmoiAions=", req.headers["cookie"])
            self.assertEqual(req.method, "GET")
            path = req.url.path
            self.paths.append(path)
            if path == "/api/chatroom/rooms":
                return httpx.Response(200, json=[self.room, {"id": "dm", "type": "peer_dm"}])
            if path == "/api/chatroom/rooms/r/messages":
                return httpx.Response(200, json=self.messages)
            if path == "/cr-uploads/2025-01-02/a.png":
                return httpx.Response(200, content=b"\x89PNG\r\n\x1a\n" + bytes(16))
            if path == "/api/timeline":
                return httpx.Response(200, json={"items": [
                    {"kind": "location", "title": "private"},
                    {"kind": "moment", "title": "news", "attachments": ["private"]}]})
            return httpx.Response(302, headers={"Location": "https://external.invalid"})
        cls = httpx.AsyncClient
        mock = patch.object(live.httpx, "AsyncClient", lambda **kw: cls(transport=httpx.MockTransport(serve), **kw))
        mock.start()
        self.addCleanup(mock.stop)
        self.addCleanup(self.client.close)

    def get(self, path):
        return self.client.get("/emoi/aionshome/" + path, headers={"Authorization": "Bearer owner"})

    def test_owner_only(self):
        for path in ["live/family", "groups", "groups/r", "updates/r"]:
            self.assertEqual(self.client.get("/emoi/aionshome/" + path).status_code, 401)
        self.assertEqual(self.get("live/settings").status_code, 404)
        self.assertFalse(self.paths)

    def test_current_records(self):
        result = self.get("live/family")
        self.assertEqual(result.json()["items"], [{"text": "news", "detail": "", "time": None}])
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual(self.get("live/journal").status_code, 502)
        self.assertEqual(self.paths, ["/api/timeline", "/api/diaries"])

    def test_private_rooms_and_media(self):
        index = self.get("groups")
        self.assertNotIn("private", index.text)
        self.assertEqual(len(index.json()["rooms"]), 1)
        self.assertEqual(self.get("groups/dm").status_code, 404)
        result = self.get("groups/r")
        self.assertNotIn("uploads", result.text)
        self.assertEqual(len(self.paths), 5)
        ident, rows, _, _, partial, media = live.groups.aions_room(result.json())
        self.assertEqual((ident, rows[0][3], partial, len(media["m"])), ("r", "hello", {"m"}, 1))

    def test_mixed_rooms_and_incomplete_page_rejected(self):
        self.room["message_count"] = 2
        self.assertEqual(self.get("groups/r").status_code, 409)
        self.messages[0]["room_id"] = "dm"
        self.assertEqual(self.get("groups/r").status_code, 502)

    def test_group_incremental(self):
        cid = live.conversation_id("r")
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE emoi_v2_conversations(id,kind,archived,profile)")
            db.execute("CREATE TABLE emoi_v2_messages(conversation_id,delivery,nonce)")
            db.execute("INSERT INTO emoi_v2_conversations VALUES(?, 'group', 0, ?)",
                       (cid, json.dumps({"aions_archive_digest": "fixture"})))
            db.execute("INSERT INTO emoi_v2_messages VALUES(?,'historical','aionshome:m')", (cid,))
        self.assertEqual(self.get("updates/other").status_code, 404)
        self.assertFalse(self.paths)
        self.assertEqual(self.get("updates/" + cid).json()["messages"], [])
        self.assertFalse(any("uploads" in path for path in self.paths))
        self.room["message_count"] = 3200
        self.messages.append({**self.messages[0], "id": "new", "sender": "user", "content": "fresh"})
        result = self.get("updates/" + cid).json()
        self.assertTrue(result["recent_only"])
        self.assertEqual([row["id"] for row in result["messages"]], ["new"])
        self.messages.pop(0)
        self.assertEqual(self.get("updates/" + cid).status_code, 409)

    def test_catalog_matches_runtime(self):
        path = Path(__file__).resolve().parents[1] / "web/aionshome/catalog.js"
        catalog = json.loads(path.read_text().split("window.EmoiAionsCatalog=")[1].rstrip(";\n"))
        self.assertEqual(catalog["groups"], live.native.CAPABILITIES)
        self.assertEqual(len(catalog["icons"]), 37)
        self.assertIn(live.native.PIN, path.read_text())
