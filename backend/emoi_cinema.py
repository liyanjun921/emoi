"""Authenticated Émoi bridge to the pinned loopback Open Watch Cinema runtime."""
import asyncio
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import secrets
import sqlite3
import uuid

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask


PORT = int(os.environ.get('EMOI_CINEMA_PORT', '4182'))
BASE = f'http://127.0.0.1:{PORT}'
DATA = Path(os.environ.get('EMOI_CINEMA_DATA') or Path(os.environ.get('RELAY_DB', 'relay.db')).resolve().parent / 'cinema').resolve()
VIDEO = {'.mp4', '.m4v', '.webm', '.mov', '.mkv'}
MAX_UPLOAD = 12 * 1024 ** 3
CHUNK = 8 * 1024 ** 2
SAFE_PATH = re.compile(r'[A-Za-z0-9/_-]+')
TOKEN_SCOPES = {'cinema:read', 'cinema:write'}
ALLOWED_EXACT = {'health', 'events', 'interaction-settings', 'quick-messages',
                 'subtitle-settings', 'viewing-settings', 'mcp-connection-info'}
ALLOWED_PREFIXES = ('media', 'rooms', 'jobs', 'observer', 'participants', 'ai')
RESOURCE_PATH = re.compile(r'media/[a-f0-9]{24}/(?:stream|subtitles/[A-Za-z0-9_-]+)')
RESOURCE_TICKET_TTL = 6 * 60 * 60


if __package__:
    from .emoi_cinema_site import SITE,register_site
else:
    from emoi_cinema_site import SITE,register_site


class CinemaCors:
    """The private Site may only use cinema endpoints with a scoped token."""
    def __init__(self, app):
        from fastapi.middleware.cors import CORSMiddleware
        self.app = app
        self.cors = CORSMiddleware(app,allow_origins=[SITE],allow_methods=['*'],allow_headers=['*'],
                                   expose_headers=['Content-Range','Accept-Ranges','ETag'])

    async def __call__(self, scope, receive, send):
        if (scope['type']=='http' and scope['path'].startswith(('/relay/emoi/cinema/', '/emoi/cinema/'))
                and dict(scope['headers']).get(b'origin')==SITE.encode()):
            return await self.cors(scope, receive, send)
        return await self.app(scope,receive,send)


def register(app, relay):
    app.add_middleware(CinemaCors)
    lock = asyncio.Lock()
    def database_path():
        return relay.get('DB_PATH') or os.environ.get('RELAY_DB', 'relay.db')

    def ensure_token_table():
        with sqlite3.connect(database_path(), timeout=10) as db:
            db.execute("""
                create table if not exists emoi_cinema_tokens (
                    id text primary key,
                    token_hash text not null unique,
                    label text not null,
                    origin text not null default '',
                    scopes text not null,
                    created_at text not null,
                    expires_at text not null,
                    revoked_at text
                )
            """)
            db.execute("create index if not exists emoi_cinema_tokens_expiry on emoi_cinema_tokens(expires_at, revoked_at)")
            columns = {row[1] for row in db.execute('pragma table_info(emoi_cinema_tokens)').fetchall()}
            if 'origin' not in columns:
                db.execute("alter table emoi_cinema_tokens add column origin text not null default ''")
            db.commit()

    def check_owner_auth(request: Request):
        authorization = request.headers.get('authorization', '')
        token = authorization[7:].strip() if authorization.startswith('Bearer ') else ''
        owner_secret = relay.get('SECRET', '')
        if request.headers.get('origin')==SITE or not token or not owner_secret or not hmac.compare_digest(token, owner_secret):
            raise HTTPException(401, 'unauthorized')

    if __package__:
        from .emoi_cinema_native import register_native
    else:
        from emoi_cinema_native import register_native
    register_native(app,check_owner_auth,BASE)
    site_auth,site_resource=register_site(app,database_path,check_owner_auth)

    def check_cinema_auth(request: Request, scope: str):
        authorization = request.headers.get('authorization', '')
        token = authorization[7:].strip() if authorization.startswith('Bearer ') else ''
        owner_secret = relay.get('SECRET', '')
        if request.headers.get('origin')!=SITE and token and owner_secret and hmac.compare_digest(token, owner_secret):
            return 'owner'
        if not token:
            raise HTTPException(401, 'unauthorized')
        if token.count('.')==2 and len(token)<=1280:
            return site_auth(request,token)
        if len(token) > 512:
            raise HTTPException(401, '影院访问令牌无效')
        ensure_token_table()
        digest = hashlib.sha256(token.encode('utf-8')).hexdigest()
        with sqlite3.connect(database_path(), timeout=10) as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "select id, origin, scopes, expires_at, revoked_at from emoi_cinema_tokens where token_hash = ?",
                (digest,)
            ).fetchone()
        now = datetime.now(timezone.utc)
        if not row or row['revoked_at']:
            raise HTTPException(401, '影院访问令牌无效或已撤销')
        if (not row['origin'] or row['origin'] not in (set(relay.get('ALLOW_ORIGINS') or []) | {SITE})
                or request.headers.get('origin') != row['origin']):
            raise HTTPException(403, '影院访问令牌不适用于当前网站来源')
        try:
            expires = datetime.fromisoformat(row['expires_at'])
            scopes = set(json.loads(row['scopes']))
        except (TypeError, ValueError, json.JSONDecodeError):
            raise HTTPException(401, '影院访问令牌记录无效') from None
        if expires <= now:
            raise HTTPException(401, '影院访问令牌已过期')
        if scope not in scopes:
            raise HTTPException(403, '影院访问令牌权限不足')
        return row['id']

    async def cinema(method, path, *, body=None, timeout=30):
        try:
            async with httpx.AsyncClient(base_url=BASE, timeout=timeout, trust_env=False) as client:
                response = await client.request(method, path, json=body)
            return response
        except httpx.HTTPError as exc:
            raise HTTPException(503, '私人影院尚未启动，请检查本机服务与 Node 24') from exc

    @app.post('/emoi/cinema/access-tokens')
    async def create_access_token(request: Request):
        check_owner_auth(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, '令牌参数格式不正确') from None
        if not isinstance(body, dict):
            raise HTTPException(422, '令牌参数必须是对象')
        requested = body.get('scopes', ['cinema:read', 'cinema:write'])
        if not isinstance(requested, list):
            raise HTTPException(422, 'scopes 必须是数组')
        scopes = sorted(set(str(item) for item in requested))
        if not scopes or not set(scopes).issubset(TOKEN_SCOPES):
            raise HTTPException(422, '影院令牌权限范围无效')
        try:
            ttl = int(body.get('ttl_seconds', 43200))
        except (TypeError, ValueError):
            raise HTTPException(422, 'ttl_seconds 必须是整数') from None
        if not 60 <= ttl <= 86400:
            raise HTTPException(422, '令牌有效期必须在 60 秒至 24 小时之间')
        label = str(body.get('label', '同帧')).strip()[:80] or '同帧'
        origin = body.get('origin')
        allowed_origins = (set(relay.get('ALLOW_ORIGINS') or []) | {SITE})
        if not isinstance(origin, str) or origin not in allowed_origins:
            raise HTTPException(422, '必须选择已配置 CORS 白名单中的精确网站 Origin')
        token_id = str(uuid.uuid4())
        token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        created_at = now.isoformat()
        expires_at = (now + timedelta(seconds=ttl)).isoformat()
        ensure_token_table()
        with sqlite3.connect(database_path(), timeout=10) as db:
            db.execute(
                'insert into emoi_cinema_tokens(id, token_hash, label, origin, scopes, created_at, expires_at) values(?,?,?,?,?,?,?)',
                (token_id, hashlib.sha256(token.encode('utf-8')).hexdigest(), label, origin,
                 json.dumps(scopes), created_at, expires_at)
            )
            db.commit()
        return {'id': token_id, 'token': token, 'label': label, 'origin': origin, 'scopes': scopes, 'createdAt': created_at, 'expiresAt': expires_at}

    @app.get('/emoi/cinema/access-tokens')
    async def list_access_tokens(request: Request):
        check_owner_auth(request)
        ensure_token_table()
        with sqlite3.connect(database_path(), timeout=10) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                'select id, label, origin, scopes, created_at, expires_at, revoked_at from emoi_cinema_tokens order by created_at desc limit 50'
            ).fetchall()
        return {'tokens': [{
            'id': row['id'], 'label': row['label'], 'origin': row['origin'], 'scopes': json.loads(row['scopes']),
            'createdAt': row['created_at'], 'expiresAt': row['expires_at'], 'revokedAt': row['revoked_at']
        } for row in rows]}

    @app.delete('/emoi/cinema/access-tokens/{token_id}')
    async def revoke_access_token(token_id: str, request: Request):
        check_owner_auth(request)
        try:
            token_id = str(uuid.UUID(token_id))
        except ValueError:
            raise HTTPException(404, '令牌不存在') from None
        ensure_token_table()
        with sqlite3.connect(database_path(), timeout=10) as db:
            result = db.execute(
                'update emoi_cinema_tokens set revoked_at = ? where id = ? and revoked_at is null',
                (datetime.now(timezone.utc).isoformat(), token_id)
            )
            db.commit()
        return {'id': token_id, 'revoked': result.rowcount > 0}

    @app.get('/emoi/cinema/status')
    async def status(request: Request):
        check_cinema_auth(request, 'cinema:read')
        try:
            response = await cinema('GET', '/api/health', timeout=2)
            response.raise_for_status()
            return {'connected': True, 'cinema': response.json()}
        except (HTTPException, httpx.HTTPError, ValueError):
            return {'connected': False, 'cinema': None}

    @app.post('/emoi/cinema/resource-tickets')
    async def create_resource_ticket(request: Request):
        actor = check_cinema_auth(request, 'cinema:read')
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, '资源地址参数格式不正确') from None
        path = body.get('path') if isinstance(body, dict) else None
        if not isinstance(path, str) or not RESOURCE_PATH.fullmatch(path):
            raise HTTPException(422, '只允许为本片库的影片流或字幕签发短期地址')
        expires = int(datetime.now(timezone.utc).timestamp()) + RESOURCE_TICKET_TTL
        secret = relay.get('SECRET', '')
        if not secret:
            raise HTTPException(503, '影院签名服务尚未配置')
        payload = (path + ':' + str(expires) + ':' + actor).encode('utf-8')
        signature = hmac.new(secret.encode('utf-8'), payload, hashlib.sha256).hexdigest()
        prefix = str(relay.get('PUBLIC_PREFIX') or '/relay').rstrip('/')
        return {
            'url': f'{prefix}/emoi/cinema/resource/{path}?expires={expires}&actor={actor}&signature={signature}',
            'expiresAt': expires,
            'expiresIn': RESOURCE_TICKET_TTL,
        }

    @app.api_route('/emoi/cinema/resource/{path:path}', methods=['GET', 'HEAD'])
    async def signed_resource(path: str, request: Request, expires: int, signature: str, actor: str = 'owner'):
        if not RESOURCE_PATH.fullmatch(path):
            raise HTTPException(404, '影院资源不存在')
        now = int(datetime.now(timezone.utc).timestamp())
        if expires <= now or expires > now + RESOURCE_TICKET_TTL:
            raise HTTPException(401, '影院资源地址已过期或无效')
        if actor.startswith('site.'):
            site_resource(request,actor)
        elif actor != 'owner':
            ensure_token_table()
            with sqlite3.connect(database_path(), timeout=10) as db:
                row = db.execute('select expires_at, revoked_at, origin, scopes from emoi_cinema_tokens where id = ?', (actor,)).fetchone()
            if not row or row[1] or datetime.fromisoformat(row[0]) <= datetime.now(timezone.utc):
                raise HTTPException(401, '影院访问令牌已失效')
            if 'cinema:read' not in json.loads(row[3]):
                raise HTTPException(403, '影院访问令牌权限不足')
            if row[2] not in (set(relay.get('ALLOW_ORIGINS') or []) | {SITE}) or request.headers.get('origin') != row[2]:
                raise HTTPException(403, '影院资源不适用于当前网站来源')
        secret = relay.get('SECRET', '')
        payload = (path + ':' + str(expires) + ':' + actor).encode('utf-8')
        expected = hmac.new(secret.encode('utf-8'), payload, hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(signature, expected):
            raise HTTPException(401, '影院资源签名无效')
        client = httpx.AsyncClient(
            base_url=BASE, timeout=httpx.Timeout(30, read=90), trust_env=False
        )
        target = '/api/' + path
        headers = {key: request.headers[key] for key in ('range', 'if-range', 'last-event-id') if key in request.headers}
        try:
            upstream = await client.send(
                client.build_request(request.method, target, headers=headers), stream=True
            )
        except httpx.HTTPError as exc:
            await client.aclose()
            raise HTTPException(503, '私人影院尚未启动') from exc
        keep = {
            key: value for key, value in upstream.headers.items()
            if key.lower() in {
                'content-type', 'content-length', 'content-range', 'accept-ranges',
                'etag', 'last-modified'
            }
        }
        keep.update({
            'x-content-type-options': 'nosniff',
            'referrer-policy': 'no-referrer',
            'cache-control': 'private, no-store',
        })
        if request.method == 'HEAD':
            await upstream.aclose()
            await client.aclose()
            return Response(status_code=upstream.status_code, headers=keep)

        async def cleanup():
            await upstream.aclose()
            await client.aclose()

        return StreamingResponse(
            upstream.aiter_raw(), status_code=upstream.status_code,
            headers=keep, background=BackgroundTask(cleanup)
        )

    @app.api_route('/emoi/cinema/api/{path:path}', methods=['GET', 'HEAD', 'POST', 'DELETE'])
    async def proxy(path: str, request: Request):
        if not path or not SAFE_PATH.fullmatch(path) or '..' in path:
            raise HTTPException(404, '影院路径不存在')
        allowed = path in ALLOWED_EXACT or any(path == prefix or path.startswith(prefix + '/') for prefix in ALLOWED_PREFIXES)
        if not allowed:
            raise HTTPException(404, '影院路径不存在')
        auth_scope = 'cinema:write' if request.method in {'POST', 'DELETE'} else 'cinema:read'
        actor = check_cinema_auth(request, auth_scope)
        if request.method == 'DELETE' and actor != 'owner':
            raise HTTPException(403, '删除影院记录仅允许 Émoi 管理凭据')
        target = '/api/' + path
        if request.url.query:
            pairs = [(key, value) for key, value in request.query_params.multi_items() if key != 'token']
            if pairs:
                from urllib.parse import urlencode
                target += '?' + urlencode(pairs)
        stream = request.method in {'GET', 'HEAD'} and (path.endswith('/stream') or '/subtitles/' in path or path.endswith('/ai-frame') or path == 'events')
        if stream:
            timeout = httpx.Timeout(30, read=None) if path == 'events' else httpx.Timeout(30, read=90)
            client = httpx.AsyncClient(base_url=BASE, timeout=timeout, trust_env=False)
            try:
                headers = {key: request.headers[key] for key in ('range', 'if-range', 'last-event-id') if key in request.headers}
                upstream = await client.send(client.build_request(request.method, target, headers=headers), stream=True)
            except httpx.HTTPError as exc:
                await client.aclose()
                raise HTTPException(503, '私人影院尚未启动') from exc
            keep = {k: v for k, v in upstream.headers.items() if k.lower() in {'content-type', 'content-length', 'content-range', 'accept-ranges', 'cache-control', 'x-open-watch-frame-metadata', 'x-accel-buffering'}}
            keep.update({'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'cache-control': 'private, no-store'})
            if request.method == 'HEAD':
                await upstream.aclose()
                await client.aclose()
                return Response(status_code=upstream.status_code, headers=keep)
            async def cleanup():
                await upstream.aclose()
                await client.aclose()
            async def event_bytes():
                iterator = upstream.aiter_raw().__aiter__()
                pending = None
                try:
                    while True:
                        if pending is None:
                            pending = asyncio.create_task(iterator.__anext__())
                        done, _ = await asyncio.wait({pending}, timeout=1)
                        try:
                            check_cinema_auth(request, 'cinema:read')
                        except HTTPException:
                            yield b'event: auth-expired\ndata: {}\n\n'
                            break
                        if done:
                            try:
                                yield pending.result()
                            except StopAsyncIteration:
                                break
                            pending = None
                finally:
                    if pending and not pending.done():
                        pending.cancel()
                        await asyncio.gather(pending, return_exceptions=True)
                    await cleanup()
            return StreamingResponse(event_bytes() if path == 'events' else upstream.aiter_raw(), status_code=upstream.status_code, headers=keep, background=BackgroundTask(cleanup))
        body = await request.body() if request.method in {'POST', 'DELETE'} else None
        body_limit = 256 * 1024 if path.endswith('/notebook') or path == 'ai/notebook' else 65536
        if body is not None and len(body) > body_limit:
            raise HTTPException(413, '影院请求过大')
        receipt = None
        if request.method == 'POST' and re.fullmatch(r'rooms/[a-f0-9-]{36}/notebook', path):
            try:
                note = json.loads(body or b'{}')
            except ValueError:
                raise HTTPException(400, '笔记参数格式不正确') from None
            if isinstance(note, dict) and not note.get('id'):
                request_id = request.headers.get('idempotency-key', '')
                if not re.fullmatch(r'[a-f0-9-]{36}', request_id):
                    raise HTTPException(422, '新增笔记必须提供唯一 Idempotency-Key 请求头')
                db_path = DATA / '影院记录' / 'open-watch-cinema.sqlite'
                if not db_path.is_file():
                    raise HTTPException(503, '影院数据库尚未启动')
                digest = hashlib.sha256(body).hexdigest()
                key = path + ':' + request_id
                with sqlite3.connect(db_path, timeout=10) as db:
                    db.execute('create table if not exists emoi_bridge_receipts (key text primary key, digest text not null, status integer, response blob)')
                    db.execute('begin immediate')
                    row = db.execute('select digest,status,response from emoi_bridge_receipts where key=?', (key,)).fetchone()
                    if row:
                        if row[0] != digest:
                            raise HTTPException(409, '同一请求编号不能用于不同笔记')
                        if row[1] is None:
                            raise HTTPException(409, '前次保存结果待核对，请刷新笔记；不会自动重复新增')
                        return Response(row[2], status_code=row[1], media_type='application/json', headers={'cache-control':'no-store'})
                    db.execute('insert into emoi_bridge_receipts(key,digest) values(?,?)', (key,digest))
                    db.commit()
                receipt = (db_path, key)
        # The pinned runtime has one playback head. Explicit compare-and-set avoids silent overwrites.
        if request.method == 'POST' and re.fullmatch(r'rooms/[a-f0-9-]{36}/playback', path):
            try:
                playback = json.loads(body or b'{}')
            except ValueError:
                raise HTTPException(400, '播放参数格式不正确') from None
            expected = playback.get('expectedPlayback') if isinstance(playback, dict) else None
            if not isinstance(expected, dict):
                raise HTTPException(428, '更新播放头前须读取房间并提供 expectedPlayback')
            async with lock:
                current = await cinema('GET', '/api/' + path.rsplit('/', 1)[0])
                if current.status_code != 200:
                    return Response(current.content, status_code=current.status_code, media_type='application/json')
                room = current.json()['room']
                actual = {key: room.get(key) for key in ('lastPositionMs', 'playbackState', 'seekVersion')}
                if expected != actual:
                    return JSONResponse({'code':'PLAYBACK_VERSION_CONFLICT','error':'另一端已修改播放进度，请读取最新房间后重试','current':room}, status_code=409)
                # Older clients send position but no seek flag. Reset the v2 tick
                # cursor on a rewind or a jump beyond normal heartbeat spacing.
                at = playback.get('mediaTimeMs')
                if isinstance(at,(int,float)) and (at < room['lastPositionMs'] or at-room['lastPositionMs']>12000):
                    playback['seeked']=True
                updated = await cinema('POST', '/api/' + path, body=playback)
                return Response(updated.content, status_code=updated.status_code, media_type='application/json', headers={'cache-control':'no-store'})
        try:
            async with httpx.AsyncClient(base_url=BASE, timeout=30, trust_env=False) as client:
                forward = {key: request.headers[key] for key in ('x-owc-expected-room', 'x-owc-expected-seek-version', 'x-owc-notebook-after') if key in request.headers}
                if body is not None:
                    forward['content-type'] = 'application/json'
                response = await client.request(request.method, target, content=body, headers=forward)
            if receipt:
                with sqlite3.connect(receipt[0], timeout=10) as db:
                    db.execute('update emoi_bridge_receipts set status=?,response=? where key=?', (response.status_code, response.content, receipt[1]))
                    db.commit()
            if request.method == 'GET' and re.fullmatch(r'rooms/[a-f0-9-]{36}/messages', path) and response.status_code == 200:
                snapshot = response.json()
                try:
                    cursor = int(request.query_params.get('sinceMessageId', '0'))
                    if cursor < 0:
                        raise ValueError()
                except ValueError:
                    raise HTTPException(422, '消息游标不正确') from None
                rows = snapshot.get('messages', [])
                snapshot['messages'] = [row for row in rows if row['id'] > cursor]
                snapshot['nextMessageId'] = max([cursor] + [row['id'] for row in rows])
                return JSONResponse(snapshot, headers={'cache-control': 'no-store'})
            return Response(response.content, status_code=response.status_code, media_type=response.headers.get('content-type', 'application/json'), headers={'cache-control': 'no-store'})
        except httpx.HTTPError as exc:
            raise HTTPException(503, '私人影院尚未启动') from exc

    @app.put('/emoi/cinema/uploads/{upload_id}')
    async def upload_chunk(upload_id: uuid.UUID, request: Request):
        check_cinema_auth(request, 'cinema:write')
        name = request.headers.get('x-cinema-name', '')
        try:
            from urllib.parse import unquote
            name = unquote(name)
            size = int(request.headers.get('x-cinema-size', ''))
            offset = int(request.headers.get('x-cinema-offset', ''))
        except ValueError:
            raise HTTPException(422, '上传参数不正确') from None
        if (name != Path(name).name or '/' in name or '\\' in name or not 1 <= len(name) <= 180
                or Path(name).suffix.lower() not in VIDEO or not 1 <= size <= MAX_UPLOAD or not 0 <= offset < size):
            raise HTTPException(422, '只接受有文件名的本地影片')
        try:
            declared_length = int(request.headers.get('content-length', '0'))
        except ValueError:
            raise HTTPException(422, '分片长度不正确') from None
        if declared_length > CHUNK:
            raise HTTPException(413, '分片超过 8 MB')
        content = await request.body()
        if not content or len(content) > CHUNK or offset + len(content) > size:
            raise HTTPException(413, '分片大小不正确')
        async with lock:
            incoming = DATA / 'media' / '.incoming'
            incoming.mkdir(parents=True, exist_ok=True)
            part, meta = incoming / f'{upload_id}.part', incoming / f'{upload_id}.json'
            info = {'name': name, 'size': size}
            if offset == 0 and not meta.exists():
                with meta.open('x', encoding='utf-8') as file:
                    json.dump(info, file)
            try:
                if json.loads(meta.read_text(encoding='utf-8')) != info or (part.stat().st_size if part.exists() else 0) != offset:
                    raise HTTPException(409, '分片位置或影片信息不一致')
            except (OSError, ValueError) as exc:
                raise HTTPException(409, '上传记录不完整') from exc
            with part.open('ab') as file:
                file.write(content)
            return {'received': part.stat().st_size, 'size': size}

    @app.post('/emoi/cinema/uploads/{upload_id}/finish')
    async def finish_upload(upload_id: uuid.UUID, request: Request):
        check_cinema_auth(request, 'cinema:write')
        async with lock:
            incoming = DATA / 'media' / '.incoming'
            part, meta = incoming / f'{upload_id}.part', incoming / f'{upload_id}.json'
            try:
                info = json.loads(meta.read_text(encoding='utf-8'))
                if part.stat().st_size != info['size']:
                    raise HTTPException(409, '影片仍未上传完毕')
            except (OSError, ValueError, KeyError) as exc:
                raise HTTPException(404, '未找到完整的上传') from exc
            media = DATA / 'media'
            stem, suffix = Path(info['name']).stem, Path(info['name']).suffix
            name = info['name']
            for n in range(1, 1001):
                if not (media / name).exists():
                    break
                name = f'{stem} ({n}){suffix}'
            else:
                raise HTTPException(409, '同名影片过多')
            part.replace(media / name)
            meta.unlink()
        response = await cinema('POST', '/api/media/rescan', body={})
        if response.status_code != 200:
            raise HTTPException(503, '影片已保存；影院扫描暂未完成，请点重新扫描')
        return {'name': name, 'items': response.json()['items']}

    return {'status': status, 'check_auth': check_cinema_auth, 'check_owner_auth': check_owner_auth}
