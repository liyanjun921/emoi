"""Regression tests for scoped Moments, durable image jobs and lounge safety."""
import asyncio
import json
import os
import socket
import sqlite3
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import HTTPException

from backend import emoi_autonomy, emoi_guest_visits, emoi_image_studio, emoi_lounge_vault
from backend.emoi_contact_media import register as register_media
from backend.emoi_contacts import connect
from backend.emoi_lounge_transport import PinnedLoungeTransport, endpoint_url, resolve_public
import test_emoi_contacts_v2 as fixtures

SECRET = {"RELAY_SECRET": "disposable-placement-key", "EMOI_LOUNGE_KEY": ""}
TOKEN = "one-off-visiting-token-at-rest"


class LoungeTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_dns_fails_closed_if_any_ipv4_or_ipv6_answer_is_private(self):
        url = endpoint_url("https://lounge.example/mcp")
        addresses = ["::1", "::ffff:127.0.0.1", "fe80::1", "fc00::1", "ff02::1", "64:ff9b::7f00:1",
                     "127.0.0.1", "10.0.0.1", "169.254.169.254", "168.63.129.16", "240.0.0.1", "100.100.100.200"]
        public = (socket.AF_INET, 1, 6, "", ("93.184.216.34", 443))
        for ip in addresses:
            with self.subTest(ip=ip), patch.object(asyncio.get_running_loop(), "getaddrinfo", AsyncMock(return_value=[
                    public, (socket.AF_INET6 if ":" in ip else socket.AF_INET, 1, 6, "", (ip, 443))])):
                with self.assertRaises(HTTPException) as blocked:
                    await resolve_public(url)
                self.assertEqual(blocked.exception.status_code, 422)
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", AsyncMock(return_value=[public])):
            self.assertEqual(await resolve_public(url), "93.184.216.34")

    async def test_pins_wire_destination_keeps_host_and_sni_and_rejects_unsafe_responses(self):
        url = endpoint_url("https://lounge.example/mcp")
        with self.assertRaises(HTTPException):
            endpoint_url("https://lounge.example:8443/mcp")
        with self.assertRaises(HTTPException):
            endpoint_url("http://lounge.example/mcp")
        with self.assertRaises(HTTPException):
            endpoint_url("https://localhost/mcp")
        with self.assertRaises(HTTPException):
            endpoint_url("https://lounge.example/mcp?token=query")
        for response in (
            httpx.Response(307, headers={"location": "https://other.example/mcp"}),
            httpx.Response(200, headers={"content-encoding": "gzip"}),
            httpx.Response(200, headers={"content-length": "5000000"}),
        ):
            async def outgoing(request):
                self.assertEqual(request.url.host, "93.184.216.34")
                self.assertEqual(request.headers["host"], "lounge.example")
                self.assertEqual(request.extensions["sni_hostname"], "lounge.example")
                return response
            with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=outgoing):
                async with httpx.AsyncClient(transport=PinnedLoungeTransport(url, "93.184.216.34")) as client:
                    with self.assertRaises(httpx.ProtocolError):
                        await client.post(url, json={"method": "initialize"})

        class WireBody(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b"a" * (300 * 1024)
                yield b"b" * (300 * 1024)

        response = httpx.Response(200, stream=WireBody())
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", return_value=response):
            async with httpx.AsyncClient(transport=PinnedLoungeTransport(url, "93.184.216.34")) as client:
                with self.assertRaises(httpx.ProtocolError):
                    await client.post(url)

    def test_migrates_v94_plaintext_in_place_and_backup_without_stale_credential_echo(self):
        with TemporaryDirectory() as root, patch.dict(os.environ, SECRET):
            path = Path(root) / "v94.db"
            with sqlite3.connect(path) as db:
                emoi_guest_visits.init(db)
                db.execute("ALTER TABLE emoi_lounge_friends DROP COLUMN credential_cipher")
                db.execute("""INSERT INTO emoi_lounge_friends(id,name,url,authorization) VALUES(?,?,?,?)""",
                           ("friend", "Lounge", "https://lounge.example/mcp", TOKEN))
                db.execute("""INSERT INTO emoi_lounge_posts(friend_id,request_id,operation,arguments,result)
                              VALUES(?,?,?,?,?)""", ("friend", "post", "start", "{}", json.dumps({"text": TOKEN})))
            with sqlite3.connect(path) as db:
                db.row_factory = sqlite3.Row
                emoi_guest_visits.init(db)
                saved = dict(db.execute("SELECT * FROM emoi_lounge_friends").fetchone())
                self.assertEqual(saved["authorization"], "")
                self.assertEqual(emoi_lounge_vault.credential(saved), TOKEN)
                self.assertIsNone(db.execute("SELECT result FROM emoi_lounge_posts").fetchone()[0])
                emoi_guest_visits.init(db)
                self.assertEqual(saved["credential_cipher"],
                                 db.execute("SELECT credential_cipher FROM emoi_lounge_friends").fetchone()[0])
                with self.assertRaises(ValueError):
                    emoi_lounge_vault.credential({**saved, "id": "another-friend"})
                backup = Path(root) / "backup.db"
                with sqlite3.connect(backup) as copy:
                    db.backup(copy)
                    self.assertEqual(copy.execute("PRAGMA quick_check").fetchone()[0], "ok")
                self.assertNotIn(TOKEN.encode(), backup.read_bytes())


class IntegrationTests(unittest.TestCase):
    setUp = fixtures.ContactIsolationTests.setUp
    tearDown = fixtures.ContactIsolationTests.tearDown
    post = fixtures.ContactIsolationTests.post

    def test_queue_survives_registration_restart_reclaims_waiting_and_cancels(self):
        media = register_media(self.app, self.contact_options)
        media["init"]()
        conn = self.post("/emoi/v2/media-connections", {"provider": "images", "name": "Fixture",
            "base_url": "https://image.example/v1", "model": "image", "key": "test-token"}).json()["connections"][0]["id"]
        base = "/emoi/v2/image-studio/jobs"
        ids = [str(uuid4()) for _ in range(4)]
        for job_id in ids:
            body = {"id": job_id, "connection": conn, "prompt": "一张小画"}
            self.assertEqual(self.post(base, body).json()["job"]["status"], "queued")
            self.assertEqual(self.post(base, body).status_code, 200)
        first = emoi_image_studio.claim(self.path)
        second = emoi_image_studio.claim(self.path)
        self.assertIsNone(emoi_image_studio.claim(self.path))
        self.assertEqual([first["id"], second["id"]], ids[:2])
        self.assertEqual(self.post(base + "/" + ids[1] + "/cancel", {}).json()["job"]["status"], "cancelled")
        self.assertIsNone(emoi_image_studio.claim(self.path))
        self.assertEqual(self.post(base + "/" + ids[2] + "/cancel", {}).json()["job"]["status"], "cancelled")
        with connect(self.path) as db:
            db.execute("UPDATE emoi_image_jobs SET lease_until=? WHERE id IN (?,?)", (time.time() - 10, *ids[:2]))
            db.execute("UPDATE emoi_image_jobs SET dispatch_started=1 WHERE id=?", (ids[0],))
        media["init"]()
        self.assertEqual(emoi_image_studio.claim(self.path)["id"], ids[3])
        jobs = {row["id"]: row for row in self.client.get(base, headers=self.h).json()["jobs"]}
        self.assertEqual([jobs[i]["status"] for i in ids], ["interrupted", "cancelled", "cancelled", "running"])
        self.assertEqual(self.post(base + "/" + ids[0] + "/retry", {"attempts": 1}).json()["job"]["status"], "queued")
        self.assertEqual(self.post(base + "/" + ids[0] + "/retry", {"attempts": 1}).json()["job"]["attempts"], 2)
        with connect(self.path) as db:
            db.execute("UPDATE emoi_image_jobs SET lease_until=? WHERE id=?", (time.time() - 10, ids[3]))
        self.assertEqual(emoi_image_studio.claim(self.path)["id"], ids[0])
        recovered = emoi_image_studio.claim(self.path)
        self.assertEqual((recovered["id"], recovered["attempts"]), (ids[3], 1))

    def test_moments_revocation_before_worker_dispatch_and_owner_only(self):
        people = [self.post("/emoi/v2/contacts", {"name": name, "model_route": "gpt"}).json()["contact"]["id"]
                  for name in ("甲", "乙")]
        base = "/emoi/v2/moments"
        for who in people:
            endpoint = "/emoi/v2/contacts/" + who + "/message-rules"
            self.assertEqual(self.client.put(endpoint, headers=self.h, json={
                "reactions": True, "quiet": False, "like_chance": 100, "comment_chance": 100,
                "comment_delay": 0}).status_code, 200)
        for scope, visible in ((None, people), ([], []), ([people[0]], people[:1])):
            pid = str(uuid4())
            self.assertEqual(self.post(base, {"id": pid, "text": "范围正文", "audience": scope}).status_code, 200)
            with connect(self.path) as db:
                self.assertEqual([who for who in people if emoi_autonomy.read_moment(db, pid, contact_id=who)], visible)
            self.assertEqual(self.client.get(base).status_code, 401)
            self.assertEqual(self.client.get(base, headers=self.h).json()["posts"][0]["text"], "范围正文")
            self.assertEqual(self.client.delete(base + "/" + pid, headers=self.h).status_code, 200)
            with connect(self.path) as db:
                self.assertFalse(any(emoi_autonomy.read_moment(db, pid, contact_id=who) for who in people))

        pid = str(uuid4())
        self.post(base, {"id": pid, "text": "撤销后不发送的正文", "audience": people[:1]})

        class StopWatch(Exception):
            pass

        async def sleep(_):
            raise StopWatch

        async def revoke(client):
            with connect(self.path) as db:
                db.execute("UPDATE emoi_v2_moments SET audience='[]' WHERE id=?", (pid,))
            return client

        with patch("backend.emoi_contacts.asyncio.sleep", new=sleep), patch.object(
                httpx.AsyncClient, "__aenter__", new=revoke), patch.object(httpx.AsyncClient, "post", new_callable=AsyncMock) as model:
            with self.assertRaises(StopWatch):
                asyncio.run(self.runtime["watch"]())
            model.assert_not_awaited()
        with connect(self.path) as db:
            self.assertFalse(emoi_autonomy.read_moment(db, pid, contact_id=people[0]))

    def test_lounge_timeout_permission_and_rotation_with_mcp_client(self):
        base = "/emoi/v2/lounge-friends"

        async def upstream(request):
            self.assertEqual(request.headers["authorization"], "Bearer replacement-token")
            if outcome == "timeout":
                raise httpx.ReadTimeout("test fixture")
            return httpx.Response(outcome, json={"error": "upstream fixture"})

        with patch.dict(os.environ, SECRET), patch("backend.emoi_guest_visits.resolve_public",
                return_value="93.184.216.34"), patch("backend.emoi_guest_visits.PinnedLoungeTransport",
                return_value=httpx.MockTransport(upstream)):
            body = {"name": "Lounge", "url": "https://lounge.example/mcp", "token": TOKEN}
            saved = self.post(base, body).json()["friend"]
            override = self.post(base, {**body, "id": saved["id"], "revision": saved["revision"],
                                       "token": "replacement-token"}).json()["friend"]
            self.assertNotIn("replacement-token", json.dumps(override))
            for outcome, expected in ((401, 502), (403, 502), (503, 502), ("timeout", 504)):
                target = base + "/" + saved["id"]
                result = self.post(target + "/probe", {})
                self.assertEqual(result.status_code, expected, result.text)
            visits = self.client.get(target + "/history", headers=self.h).json()["visits"]
            self.assertEqual(len(visits), 4)
            self.assertTrue(all("token" not in row["result"] for row in visits))
