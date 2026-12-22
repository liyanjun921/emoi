"""Verify that native music controls use authenticated, room-bound MCP calls."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
import unittest

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.home_music_mcp import register


class NetEaseTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        self.calls = AsyncMock()
        tools = [SimpleNamespace(name="netease_" + name)
                 for name in ("search_songs", "together_now", "together_goto", "add_to_playlist")]
        good = SimpleNamespace(status="online", tools=tools, call=self.calls)
        other = SimpleNamespace(status="online", tools=[SimpleNamespace(name="anything")], call=AsyncMock())

        def auth(request):
            if request.headers.get("authorization") != "Bearer local-fixture":
                raise HTTPException(401)

        register(app, SimpleNamespace(servers={"music": good, "other": other}), auth)
        self.client = TestClient(app)
        self.headers = {"Authorization": "Bearer local-fixture"}

    def tearDown(self):
        self.client.close()

    def post(self, action, **fields):
        return self.client.post("/loop/netease/action", headers=self.headers,
                                json={"server": "music", "action": action, **fields})

    @staticmethod
    def result(value):
        return SimpleNamespace(structuredContent=value, isError=False)

    def test_search_requires_auth_and_filters_unrelated_fields(self):
        url = "/loop/netease/capabilities"
        self.assertEqual(self.client.get(url).status_code, 401)
        names = self.client.get(url, headers=self.headers).json()["servers"]
        self.assertEqual([server["name"] for server in names], ["music"])
        self.calls.return_value = self.result(
            {"songs": [{"id": "12", "artist": "甲", "name": "夜曲", "token": "omit"}], "internal": "omit"})
        found = self.post("search", query="夜曲")
        self.assertEqual(found.json(), {"songs": [{"id": "12", "artist": "甲", "name": "夜曲"}]})
        self.calls.assert_awaited_once_with("netease_search_songs", {"query": "夜曲", "limit": 20})

    def test_playback_refuses_a_stale_room_and_requires_confirmation(self):
        self.calls.return_value = self.result({"inRoom": True, "roomId": "new"})
        self.assertEqual(self.post("play", song_id="45", room_id="old").status_code, 409)
        self.calls.assert_awaited_once_with("netease_together_now", {})
        self.calls.side_effect = [self.result({"inRoom": True, "roomId": "new"}),
                                  self.result({"ok": True, "roomId": "new"})]
        self.assertEqual(self.post("play", song_id="45", room_id="new").status_code, 502)
        self.calls.side_effect = [self.result({"inRoom": True, "roomId": "new"}),
                                  self.result({"ok": True, "confirmed": True, "roomId": "new", "songId": "45"})]
        self.assertTrue(self.post("play", song_id="45", room_id="new").json()["confirmed"])

    def test_mutations_accept_only_expected_actions_and_provider_ids(self):
        self.assertEqual(self.post("custom_command", query="anything").status_code, 422)
        self.assertEqual(self.post("add", playlist_id="12", song_id="invalid").status_code, 422)
        self.calls.assert_not_awaited()
        self.calls.return_value = self.result({"ok": True, "playlistId": "12"})
        self.assertEqual(self.post("add", playlist_id="12", song_id="23").status_code, 200)
        self.calls.assert_awaited_once_with("netease_add_to_playlist", {"playlistId": "12", "songIds": ["23"]})
