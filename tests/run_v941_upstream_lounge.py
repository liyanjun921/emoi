"""Exercise Émoi against a disposable installation of the pinned AionsHome MCP server.

Usage: PYTHONPATH=.:tests python tests/run_v941_upstream_lounge.py UPSTREAM_ROOT MCP2_PYTHON
Only the local fixture transport is remapped to loopback. All MCP methods, authentication
and storage use upstream code. No model or production account is needed for the board.
"""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import socket
from unittest.mock import patch
from uuid import uuid4

import httpx
from test_emoi_contacts_v2 import ContactIsolationTests


SERVER = """
from datetime import datetime, timezone
from pathlib import Path
import json
import os
from cryptography.fernet import Fernet
from visitor_lounge.container import Container
from visitor_lounge.database import Database
from visitor_lounge.mcp_app import create_mcp_server
from visitor_lounge.repository import VisitorRepository
from visitor_lounge.security import KeyService
from visitor_lounge.settings import Settings
from visitor_lounge.turn_coordinator import VisitorTurnCoordinator
from visitor_lounge.visitor_service import VisitorService
root = Path(os.environ["EMOI_TEST_LOUNGE_ROOT"])
db = Database(root / "lounge.db")
db.initialize()
(root / "config").mkdir()
(root / "config" / "persona.md").write_text("Test household")
settings = Settings(root=root, database_path=db.path, visitor_host="127.0.0.1", visitor_port=8001,
    admin_host="127.0.0.1", admin_port=8002, max_generations=1, max_generations_hard_limit=2, max_waiting=3,
    queue_timeout_seconds=120, generation_timeout_seconds=120, key_pepper=os.urandom(32),
    master_key=Fernet.generate_key(), session_secret=os.urandom(32), codex_workdir=root, chat_enabled=False,
    board_enabled=True)
container = Container(settings=settings, database=db, codex_adapter=object(), clock=lambda: datetime.now(timezone.utc))
service = container.visitor_service = VisitorService(container)
_, app, _ = create_mcp_server(container, VisitorTurnCoordinator(service))
visitors = VisitorRepository(db)
keys = KeyService(visitors, settings)
primary = visitors.create_unclaimed_visitor()
secondary = visitors.create_unclaimed_visitor()
visitors.claim_name(secondary, "第二位访客", "1")
credentials = {"primary": [primary, keys.create(primary).value], "secondary": [secondary, keys.create(secondary).value]}
(root / "private-credentials.json").write_text(json.dumps(credentials))
"""


def run(upstream, python):
    with tempfile.TemporaryDirectory(prefix="emoi-upstream-lounge-") as tmp, socket.socket() as probe:
        root = Path(tmp)
        (root / "fixture.py").write_text(SERVER)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        env = {**os.environ, "PYTHONPATH": str(upstream / "src"), "EMOI_TEST_LOUNGE_ROOT": tmp}
        worker = subprocess.Popen([str(python), "-m", "uvicorn", "fixture:app", "--port", str(port),
            "--host", "127.0.0.1", "--no-access-log"], env=env, cwd=tmp)
        try:
            for _ in range(100):
                if worker.poll() is not None:
                    raise RuntimeError("Upstream MCP server stopped during fixture startup")
                try:
                    httpx.get(f"http://127.0.0.1:{port}/mcp", timeout=.2, trust_env=False)
                    break
                except httpx.TransportError:
                    time.sleep(.07)
            data = json.loads((root / "private-credentials.json").read_text())

            class LocalTestTransport(httpx.AsyncHTTPTransport):
                async def handle_async_request(self, request):
                    assert request.url.host == "visitor.aionshome.com"
                    request.url = httpx.URL(f"http://127.0.0.1:{port}/mcp")
                    return await super().handle_async_request(request)

            fixture = ContactIsolationTests()
            fixture.setUp()
            try:
                exercise(fixture, root, data, LocalTestTransport)
            finally:
                fixture.tearDown()
        finally:
            worker.terminate()
            worker.wait(timeout=10)


def exercise(fixture, root, data, transport):
    base = "/emoi/v2/lounge-friends"

    def request(path, payload, expected=200):
        response = fixture.post(path, payload)
        assert response.status_code == expected, (path, response.status_code, response.text)
        return response.json()

    def add(key, posts):
        row = request(base, {"name": str(uuid4()), "url": "https://visitor.aionshome.com/mcp",
                             "token": key, "allow_posts": posts})["friend"]
        assert key not in json.dumps(row)
        return base + "/" + row["id"]

    with patch.dict(os.environ, {"RELAY_SECRET": str(uuid4()), "EMOI_LOUNGE_KEY": ""}), patch(
            "backend.emoi_guest_visits.resolve_public", return_value="127.0.0.1"), patch(
            "backend.emoi_guest_visits.PinnedLoungeTransport", side_effect=lambda *_: transport(trust_env=False)):
        visitor_id, key = data["primary"]
        primary = add(key, True)
        remote = request(primary + "/probe", {})["result"]
        assert remote["identity_claimed"] is False
        request(primary + "/threads", {}, 502)
        request(primary + "/claim", {"name": "Émoi 临时访客", "consent": False}, 422)
        request(primary + "/claim", {"name": "Émoi 临时访客", "consent": True, "disclosure_version": "outdated"}, 409)
        claim = {"name": "Émoi 临时访客", "consent": True, "disclosure_version": remote["recording_disclosure_version"]}
        assert request(primary + "/claim", claim)["result"]["visitor_name"] == claim["name"]
        assert request(primary + "/threads", {})["result"]["threads"] == []
        original = {"author_name": "Émoi", "title": "短暂联调", "content": "这是隔离的测试留言", "request_id": str(uuid4())}
        thread = request(primary + "/start", original)["result"]
        assert request(primary + "/start", original)["result"] == thread
        thread_id = thread["id"]
        body = {"thread_id": thread_id, "author_name": "Émoi", "content": "回复回执", "request_id": str(uuid4())}
        result = request(primary + "/reply", body)["result"]
        assert len(result["posts"]) == 2
        assert request(primary + "/thread", {"thread_id": thread_id})["result"]["posts"][-1]["content"] == body["content"]
        assert request(primary + "/reply", body)["result"] == result

        second = add(data["secondary"][1], False)
        assert request(second + "/threads", {})["result"]["threads"] == []
        request(second + "/thread", {"thread_id": thread_id}, 502)
        request(second + "/start", original, 403)
        history = fixture.client.get(primary + "/history", headers=fixture.h).json()["visits"]
        assert any(row["operation"] == "reply" and row["result"] == "acknowledged" for row in history)
        with sqlite3.connect(root / "lounge.db") as db:
            db.execute("UPDATE visitor_keys SET revoked_at='2026-12-09T00:00:00+00:00' WHERE visitor_id=?", (visitor_id,))
            assert db.execute("SELECT count(*) FROM board_posts").fetchone()[0] == 2
        request(primary + "/probe", {}, 502)
        assert fixture.client.delete(primary, headers=fixture.h).json() == {"revoked": True}
        request(primary + "/threads", {}, 403)
    print("PASS real upstream MCP: authenticated claim, isolated board, start, reply, read-back, retries, history, revoked key")


if __name__ == "__main__":
    run(*(Path(value).absolute() for value in sys.argv[1:]))
