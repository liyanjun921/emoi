"""Scoped cross-origin access for a second cinema frontend."""
import os
os.environ.setdefault("RELAY_SECRET", "local-test-only")
import sqlite3
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json as jsonlib
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'examples'))
from backend import app as relay


class FakeCinemaClient:
    def __init__(self, **kwargs):
        self.kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def request(self, method, path, json=None, content=None, headers=None):
        body = json if json is not None else jsonlib.loads(content) if content else None
        return httpx.Response(200, json={"method": method, "path": path, "body": body, "headers": headers})


class FakeStreamResponse:
    status_code = 206
    headers = {
        "content-type": "video/mp4",
        "content-length": "4",
        "content-range": "bytes 0-3/10",
        "accept-ranges": "bytes",
    }

    async def aclose(self):
        return None

    async def aiter_raw(self):
        yield b"data"


class FakeStreamingClient:
    last_request = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def build_request(self, method, path, headers=None):
        request = {"method": method, "path": path, "headers": headers or {}}
        type(self).last_request = request
        return request

    async def send(self, request, stream=False):
        return FakeStreamResponse()

    async def aclose(self):
        return None


class CinemaScopedTokenTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="emoi-cinema-token-")
        self.addCleanup(self.temp.cleanup)
        self.owner_secret = "cinema-test-owner-secret"
        self.db_path = str(Path(self.temp.name) / "relay.sqlite")
        self.secret_patch = patch.object(relay, "SECRET", self.owner_secret)
        self.db_patch = patch.object(relay, "DB_PATH", self.db_path)
        self.origin = "https://xlc-cinema-web.uzhem20.chatgpt.site"
        self.origins_patch = patch.object(relay, "ALLOW_ORIGINS", [self.origin])
        self.secret_patch.start()
        self.db_patch.start()
        self.origins_patch.start()
        # Other test modules may already have built the application's middleware.
        cors = next(m for m in relay.app.user_middleware if m.cls.__name__ == "CORSMiddleware")
        for override in (patch.dict(cors.kwargs, {"allow_origins": [self.origin]}),
                         patch.object(relay.app, "middleware_stack", None)):
            override.start()
            self.addCleanup(override.stop)
        self.addCleanup(self.secret_patch.stop)
        self.addCleanup(self.db_patch.stop)
        self.addCleanup(self.origins_patch.stop)
        self.client = TestClient(relay.app)
        self.addCleanup(self.client.close)
        self.owner_headers = {"Authorization": "Bearer " + self.owner_secret}

    def issue(self, scopes=("cinema:read", "cinema:write"), **extra):
        response = self.client.post(
            "/emoi/cinema/access-tokens",
            headers=self.owner_headers,
            json={"label": "同帧", "origin": self.origin, "scopes": list(scopes), "ttl_seconds": 3600, **extra},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_cinema_owner_secret_is_not_accepted_in_query_strings(self):
        management = self.client.get(
            "/emoi/cinema/access-tokens?token=" + self.owner_secret
        )
        self.assertEqual(management.status_code, 401)

        proxy = self.client.get(
            "/emoi/cinema/api/health?token=" + self.owner_secret
        )
        self.assertEqual(proxy.status_code, 401)

    def test_owner_can_issue_list_and_revoke_scoped_token(self):
        issued = self.issue()
        self.assertTrue(issued["token"])
        self.assertEqual(set(issued["scopes"]), {"cinema:read", "cinema:write"})

        listed = self.client.get("/emoi/cinema/access-tokens", headers=self.owner_headers)
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["tokens"][0]["id"], issued["id"])
        self.assertNotIn(issued["token"], jsonlib.dumps(listed.json()))

        revoked = self.client.delete(
            "/emoi/cinema/access-tokens/" + issued["id"], headers=self.owner_headers
        )
        self.assertEqual(revoked.status_code, 200, revoked.text)
        self.assertTrue(revoked.json()["revoked"])

        denied = self.client.get(
            "/emoi/cinema/api/health",
            headers={"Authorization": "Bearer " + issued["token"], "Origin": self.origin},
        )
        self.assertEqual(denied.status_code, 401)

    def test_all_management_operations_require_owner_bearer(self):
        issued = self.issue()
        for headers, suffix in (({}, '?token=' + self.owner_secret),
                                ({'Authorization': 'Bearer ' + issued['token'], 'Origin': self.origin}, '')):
            for method, path, body in (('GET', '/access-tokens', None),
                                       ('DELETE', '/access-tokens/' + issued['id'], None),
                                       ('POST', '/access-tokens', {})):
                response = self.client.request(method, '/emoi/cinema' + path + suffix, headers=headers, json=body)
                self.assertEqual(response.status_code, 401, (method, response.text))

    def test_expired_token_and_missing_origin_are_rejected(self):
        issued = self.issue()
        headers = {'Authorization': 'Bearer ' + issued['token']}
        self.assertEqual(self.client.get('/emoi/cinema/api/health', headers=headers).status_code, 403)
        with sqlite3.connect(self.db_path) as db:
            db.execute('update emoi_cinema_tokens set expires_at=? where id=?',
                       ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(), issued['id']))
        headers['Origin'] = self.origin
        self.assertEqual(self.client.get('/emoi/cinema/api/health', headers=headers).status_code, 401)

    def test_existing_resource_ticket_is_invalid_after_revoke(self):
        issued = self.issue()
        headers = {'Authorization': 'Bearer ' + issued['token'], 'Origin': self.origin}
        ticket = self.client.post('/emoi/cinema/resource-tickets', headers=headers,
                                  json={'path': 'media/' + 'a'*24 + '/stream'}).json()
        path = ticket['url'].removeprefix('/relay')
        with patch('backend.emoi_cinema.httpx.AsyncClient', FakeStreamingClient):
            response = self.client.get(path, headers={'Origin': self.origin})
        self.assertEqual(response.status_code, 206)
        self.client.delete('/emoi/cinema/access-tokens/' + issued['id'], headers=self.owner_headers)
        self.assertEqual(self.client.get(path, headers={'Origin': self.origin}).status_code, 401)

    def test_origin_removed_from_whitelist_invalidates_token(self):
        issued = self.issue()
        with patch.object(relay, 'ALLOW_ORIGINS', []):
            response = self.client.get('/emoi/cinema/api/health', headers={
                'Authorization': 'Bearer ' + issued['token'], 'Origin': self.origin})
        self.assertEqual(response.status_code, 403)

    def test_token_database_contains_only_hashes(self):
        issued = self.issue()
        with sqlite3.connect(self.db_path) as db:
            row = db.execute('select token_hash from emoi_cinema_tokens where id=?', (issued['id'],)).fetchone()
        self.assertEqual(row[0], hashlib.sha256(issued['token'].encode()).hexdigest())
        self.assertNotEqual(row[0], issued['token'])

    def test_proxy_forwards_native_concurrency_guards_but_not_bearer(self):
        issued = self.issue()
        headers = {'Authorization': 'Bearer ' + issued['token'], 'Origin': self.origin,
                   'x-owc-expected-room': 'expected-room', 'x-owc-expected-seek-version': '7'}
        with patch('backend.emoi_cinema.httpx.AsyncClient', FakeCinemaClient):
            result = self.client.get('/emoi/cinema/api/ai/tick', headers=headers)
        self.assertEqual(result.status_code, 200, result.text)
        forwarded = result.json()['headers']
        self.assertEqual(forwarded['x-owc-expected-seek-version'], '7')
        self.assertNotIn('authorization', forwarded)

    def test_scoped_token_is_bound_to_the_exact_allowed_origin(self):
        issued = self.issue()
        response = self.client.get(
            "/emoi/cinema/api/health",
            headers={
                "Authorization": "Bearer " + issued["token"],
                "Origin": "https://another-site.example",
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_scopes_gate_reads_and_writes_and_delete_stays_owner_only(self):
        read_only = self.issue(("cinema:read",))
        write_only = self.issue(("cinema:write",))
        read_headers = {"Authorization": "Bearer " + read_only["token"], "Origin": self.origin}
        write_headers = {"Authorization": "Bearer " + write_only["token"], "Origin": self.origin}

        denied_write = self.client.post(
            "/emoi/cinema/api/rooms/open", headers=read_headers, json={}
        )
        self.assertEqual(denied_write.status_code, 403)

        denied_read = self.client.get("/emoi/cinema/api/health", headers=write_headers)
        self.assertEqual(denied_read.status_code, 403)

        room_id = "12345678-1234-4234-8234-123456789abc"
        denied_delete = self.client.delete(
            "/emoi/cinema/api/rooms/" + room_id, headers=write_headers
        )
        self.assertEqual(denied_delete.status_code, 403)

    def test_scoped_token_can_read_and_write_shared_notebook(self):
        issued = self.issue()
        headers = {"Authorization": "Bearer " + issued["token"], "Origin": self.origin}
        room_id = "12345678-1234-4234-8234-123456789abc"
        with patch("backend.emoi_cinema.httpx.AsyncClient", FakeCinemaClient):
            read = self.client.get(
                f"/emoi/cinema/api/rooms/{room_id}/notebook", headers=headers
            )
            self.assertEqual(read.status_code, 200, read.text)
            self.assertEqual(read.json()["path"], f"/api/rooms/{room_id}/notebook")

            write = self.client.post(
                f"/emoi/cinema/api/rooms/{room_id}/notebook",
                headers=headers,
                json={"id": room_id, "text": "共同手记", "expectedVersion": 1},
            )
            self.assertEqual(write.status_code, 200, write.text)
            self.assertEqual(write.json()["body"]["text"], "共同手记")

    def test_scoped_token_cannot_reach_unapproved_library_routes(self):
        issued = self.issue()
        response = self.client.get(
            "/emoi/cinema/api/library",
            headers={"Authorization": "Bearer " + issued["token"], "Origin": self.origin},
        )
        self.assertEqual(response.status_code, 404)

    def test_cross_origin_preflight_allows_the_private_sameframe_site(self):
        response = self.client.options(
            "/emoi/cinema/api/health",
            headers={
                "Origin": "https://xlc-cinema-web.uzhem20.chatgpt.site",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.headers.get("access-control-allow-origin"),
            "https://xlc-cinema-web.uzhem20.chatgpt.site",
        )


    def test_read_token_can_mint_short_lived_video_and_subtitle_urls(self):
        issued = self.issue()
        headers = {"Authorization": "Bearer " + issued["token"], "Origin": self.origin}
        media_id = "a" * 24
        for resource in (f"media/{media_id}/stream", f"media/{media_id}/subtitles/zh"):
            response = self.client.post(
                "/emoi/cinema/resource-tickets",
                headers=headers,
                json={"path": resource},
            )
            self.assertEqual(response.status_code, 200, response.text)
            ticket = response.json()
            parsed = urlparse(ticket["url"])
            query = parse_qs(parsed.query)
            self.assertTrue(parsed.path.endswith("/emoi/cinema/resource/" + resource))
            self.assertEqual(ticket["expiresIn"], 6 * 60 * 60)
            self.assertGreater(int(query["expires"][0]), 0)
            self.assertEqual(len(query["signature"][0]), 64)
            self.assertNotIn(issued["token"], ticket["url"])

    def test_only_read_scope_can_mint_resource_tickets_and_paths_are_allowlisted(self):
        write_only = self.issue(("cinema:write",))
        denied = self.client.post(
            "/emoi/cinema/resource-tickets",
            headers={"Authorization": "Bearer " + write_only["token"], "Origin": self.origin},
            json={"path": "media/" + "a" * 24 + "/stream"},
        )
        self.assertEqual(denied.status_code, 403)

        issued = self.issue()
        invalid = self.client.post(
            "/emoi/cinema/resource-tickets",
            headers={"Authorization": "Bearer " + issued["token"], "Origin": self.origin},
            json={"path": "rooms/" + "a" * 36 + "/messages"},
        )
        self.assertEqual(invalid.status_code, 422)

    def test_signed_video_resource_preserves_range_and_rejects_tampering(self):
        media_id = "b" * 24
        resource = f"media/{media_id}/stream"
        expires = int(__import__("time").time()) + 300
        payload = (resource + ":" + str(expires) + ":owner").encode("utf-8")
        signature = hmac.new(self.owner_secret.encode(), payload, hashlib.sha256).hexdigest()
        url = f"/emoi/cinema/resource/{resource}?expires={expires}&signature={signature}"

        with patch("backend.emoi_cinema.httpx.AsyncClient", FakeStreamingClient):
            response = self.client.get(url, headers={"Range": "bytes=0-3"})
        self.assertEqual(response.status_code, 206, response.text)
        self.assertEqual(response.content, b"data")
        self.assertEqual(response.headers.get("content-range"), "bytes 0-3/10")
        self.assertEqual(FakeStreamingClient.last_request["path"], "/api/" + resource)
        self.assertEqual(FakeStreamingClient.last_request["headers"]["range"], "bytes=0-3")

        tampered = self.client.get(
            f"/emoi/cinema/resource/{resource}?expires={expires}&signature={'0' * 64}"
        )
        self.assertEqual(tampered.status_code, 401)

        expired = self.client.get(
            f"/emoi/cinema/resource/{resource}?expires={expires - 1000}&signature={signature}"
        )
        self.assertEqual(expired.status_code, 401)


if __name__ == "__main__":
    unittest.main()
