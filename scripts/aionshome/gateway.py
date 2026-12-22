"""Owner login for AionsHome's native HTTP, download and WebSocket routes."""

import asyncio
import hashlib
import html
import json
import os
import time
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs

import httpx

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response

from emoi_aionshome import DESTINATIONS, PIN, SNAPSHOT_KINDS, origin, signed, verify
from export_snapshot import snapshot

COOKIE = "__Host-EmoiAions"
SAFE = {"GET", "HEAD", "OPTIONS"}


class OwnerGateway:
    def __init__(self, app, key, emoi_origin, native_origin, database):
        self.orig_app = app
        self.key = key
        self.emoi = origin(emoi_origin)
        self.native = origin(native_origin)
        if len(key) != 32 or not self.emoi or not self.native or self.emoi == self.native:
            raise ValueError("AionsHome gateway requires a key and two distinct HTTPS origins")
        self.host = self.native.removeprefix("https://")
        self.frames = "frame-ancestors 'self' " + self.emoi
        self.database = database
        self.used = {}

    async def __call__(self, scope, receive, send):
        protocol = scope["type"]
        if protocol not in {"http", "websocket"}:
            await self.orig_app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        path = scope["path"]
        request_origin = headers.get("origin", "")
        host_matches = headers.get("host") == self.host
        method = scope.get("method", "")
        reply = None
        if protocol == "http" and path == "/__emoi/health" and method == "GET":
            reply = JSONResponse({"ok": self.database.is_file(), "revision": PIN},
                                 status_code=200 if self.database.is_file() else 503)
        elif not host_matches:
            reply = PlainTextResponse("Invalid host", status_code=421)
        elif protocol == "http" and path == "/__emoi/session":
            if method == "POST" and request_origin == self.emoi:
                reply = await self.login(Request(scope, receive))
            else:
                reply = PlainTextResponse("请从 Émoi 打开应用。", status_code=403)
        elif not self.session(headers):
            reply = HTMLResponse(self.sign_in(), status_code=401)
        elif request_origin != self.native and (protocol == "websocket" or method not in SAFE):
            reply = PlainTextResponse("Origin not allowed", status_code=403)
        elif protocol == "http" and path.startswith("/__emoi/"):
            reply = await self.bridge(path, method, scope, receive)
        if reply is not None:
            if protocol == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            reply.headers.setdefault("Cache-Control", "private, no-store")
            reply.headers.setdefault("Content-Security-Policy", self.frames)
            await reply(scope, receive, send)
            return

        async def private_response(message):
            if message["type"] == "http.response.start":
                # Native pages include owner data and share the dedicated origin.
                response_headers = [(k, v) for k, v in message.get("headers", [])
                                    if k.lower() not in (b"cache-control", b"referrer-policy", b"x-frame-options")]
                message["headers"] = response_headers + [
                    (b"cache-control", b"private, no-store"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"content-security-policy", self.frames.encode("ascii")),
                ]
            await send(message)

        # The dedicated origin is always terminated by the HTTPS gateway.
        native_scope = {**scope, "scheme": "wss" if protocol == "websocket" else "https"}
        await self.orig_app(native_scope, receive, private_response)

    def session(self, headers):
        cookie = SimpleCookie()
        try:
            cookie.load(headers.get("cookie", ""))
            return verify(self.key, cookie[COOKIE].value, "session", self.native) if COOKIE in cookie else None
        except CookieError:
            return None

    async def login(self, request):
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 2048:
                return PlainTextResponse("登录票据无效。", status_code=413)
            raw.extend(chunk)
        try:
            token = parse_qs(raw.decode("ascii"), max_num_fields=4).get("ticket", [""])[0]
        except (UnicodeError, ValueError):
            token = ""
        embedded = verify(self.key, token, "embed-ticket", self.native)
        payload = embedded or verify(self.key, token, "ticket", self.native)
        now = int(time.time())
        self.used = {key: deadline for key, deadline in self.used.items() if deadline > now}
        if not payload or payload.get("path") not in DESTINATIONS or payload["id"] in self.used:
            return HTMLResponse(self.sign_in(), status_code=401)
        self.used[payload["id"]] = payload["exp"]
        if embedded:
            response = HTMLResponse(self.embedded_view(payload["path"]), headers={"Cache-Control": "no-store"})
        else:
            response = RedirectResponse(payload["path"], status_code=303, headers={"Cache-Control": "no-store"})
        response.set_cookie(COOKIE, signed(self.key, "session", self.native, 8 * 3600),
                            max_age=8 * 3600, httponly=True, secure=True, samesite="lax")
        return response

    def sign_in(self):
        return self.page("请从 Émoi 打开 AionsHome", '<p><a href="' + html.escape(self.emoi) + '">返回 Émoi</a></p>')

    async def bridge(self, path, method, scope, receive):
        private = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"}
        if path == "/__emoi/phone" and method == "GET":
            return RedirectResponse(self.emoi + "/?mode=phone", status_code=303, headers=private)
        if path in {"/__emoi/shared/journal", "/__emoi/shared/book"} and method in {"GET", "POST"}:
            kind = path.rsplit("/", 1)[1]
            request = Request(scope, receive)
            try:
                offset = int(request.query_params.get("offset", "0"))
                entry = request.query_params.get("entry", "")
                if not 0 <= offset <= 2147483647 or len(entry) > 128:
                    raise ValueError
            except ValueError:
                return JSONResponse({"detail": "共享资料参数有误"}, status_code=422)
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 100000:
                    return JSONResponse({"detail": "内容过长"}, status_code=413)
                raw.extend(chunk)
            binding = f"{method}/{kind}/{offset}/{entry}/" + hashlib.sha256(raw).hexdigest()
            proof = signed(self.key, "workspace", self.native, 20, binding)
            url = f"http://emoi-chat:8080/relay/emoi/aionshome/shared/{kind}"
            try:
                async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                    result = await client.request(method, url, params={"offset": offset, "entry": entry},
                                                  content=bytes(raw), headers={"X-Emoi-Proof": proof})
                return JSONResponse(result.json(), status_code=result.status_code)
            except (httpx.HTTPError, ValueError):
                return JSONResponse({"detail": "暂时连不上 Émoi 的共享资料"}, status_code=502)
        if path == "/__emoi/return" and method == "GET":
            return RedirectResponse(self.emoi, status_code=303, headers=private)
        if path == "/__emoi/bridge" and method == "GET":
            links = "".join(f'<li><a href="/__emoi/export?kind={kind}">导出{label}</a></li>'
                            for kind, label in SNAPSHOT_KINDS.items())
            return HTMLResponse(self.page("Émoi 资料接力",
                '<p><a href="/">打开 AionsHome 桌面</a> · <a href="/__emoi/return">返回 Émoi</a></p>'
                '<p>导出后回到 Émoi 的备份与导入。书籍随文件携带正文，图片和批注保留在原书架。</p>'
                '<ul>' + links + '</ul><p><a href="/__emoi/export">导出三类资料</a></p>'), headers=private)
        if path == "/__emoi/export" and method == "GET":
            query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
            kind = query.get("kind", [""])[0]
            if kind and kind not in SNAPSHOT_KINDS:
                return PlainTextResponse("未知的资料类型。", status_code=422, headers=private)
            packet = await asyncio.to_thread(snapshot, self.database, {kind} if kind else SNAPSHOT_KINDS)
            return Response(packet,
                            media_type="application/json",
                            headers={**private, "Content-Disposition": 'attachment; filename="aionshome-to-emoi.json"'})
        return PlainTextResponse("Not found", status_code=404, headers=private)

    def embedded_view(self, target):
        # The original pages expect to talk to an AionsHome parent on their own
        # origin. Only navigation and appearance cross into the Émoi window.
        return """<!doctype html><html lang="zh-CN"><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Émoi</title>
<style>html,body{width:100%;height:100%;margin:0}body{background:#fff9f5}
iframe{display:block;width:100%;height:100%;border:0}</style>
<iframe title="当前功能" id="nativePage" allow="autoplay; camera; microphone; fullscreen"></iframe>
<script>
const emoiOrigin = __EMOI_ORIGIN__, initial = __NATIVE_PATH__;
const frame = document.querySelector('#nativePage'), prior = [];
let current = initial;
const notify = type => window.parent.postMessage({type}, emoiOrigin);
window.closeSubPage = () => {
  if (prior.length) { current = prior.pop(); frame.src = current; }
  else notify('emoi-aion-close');
};
window.navigateToHome = () => notify('emoi-aion-close');
window.openSubPage = path => {
  const next = new URL(path, location.origin);
  if (next.origin !== location.origin) return;
  if (next.pathname === '/' || next.pathname === '/__emoi/return') { window.closeSubPage(); return; }
  const route = next.pathname + next.search + next.hash;
  if (route !== current) { prior.push(current); current = route; frame.src = current; }
};
window.applyAionTheme = theme => { document.documentElement.dataset.theme = theme === 'dark' ? 'dark' : 'light'; };
window.addEventListener('message', event => {
  if (event.origin === emoiOrigin && event.source === window.parent && event.data?.type === 'emoi-aion-theme') {
    const theme = event.data.dark === true ? 'dark' : 'light';
    try { localStorage.setItem('aion_chat_theme', theme); } catch {}
    window.applyAionTheme(theme);
    if (!frame.hasAttribute('src')) frame.src = current;
  }
});
notify('emoi-aion-ready');
setTimeout(() => { if (!frame.hasAttribute('src')) frame.src = current; }, 400);
</script></html>""".replace("__EMOI_ORIGIN__", json.dumps(self.emoi)).replace("__NATIVE_PATH__", json.dumps(target))

    @staticmethod
    def page(title, inner):
        return ('<!doctype html><html lang="zh-CN"><meta charset="UTF-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<meta name="referrer" content="no-referrer"><title>' + title + '</title><main><h1>'
                + title + '</h1>' + inner + '</main></html>')


def create():
    import main
    from config import DB_PATH
    return OwnerGateway(main.app, bytes.fromhex(Path(os.environ["AIONS_BRIDGE_KEY"]).read_text().strip()),
                        os.environ["AIONS_EMOI_ORIGIN"], os.environ["AIONS_PUBLIC_ORIGIN"], DB_PATH)
