"""Short-lived, cinema-only assertions issued by a private ChatGPT Site."""
import base64
from contextlib import closing
import re
import sqlite3
import uuid

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import load_der_public_key
from fastapi import HTTPException, Request

SITE = 'https://emoi-tongframe.confidentcliff4096.chatgpt.site'
AUD = 'emoi:shared-cinema'
ROOM = r'rooms/[a-f0-9-]{36}'
# All paths below are relative to /emoi/cinema/. Never forward admin, native
# session, device, model, arbitrary /ai, or OB calls made with a Site assertion.
ALLOWED = {
    'GET': re.compile(r'(?:status|following|guests|api/(?:media|rooms|events|participants/(?:viewer|ai-profiles)|ai/activity|'
                      + ROOM + r'/(?:messages|notebook|observations)))'),
    'POST': re.compile(r'(?:resource-tickets|uploads/[a-f0-9-]{36}/finish|api/(?:rooms/open|'
                       + ROOM + r'/(?:playback|end|messages|notebook)))'),
    'PUT': re.compile(r'uploads/[a-f0-9-]{36}'),
}


def read_key(encoded):
    if not isinstance(encoded,str) or len(encoded)>256:
        raise ValueError('key length')
    key=load_der_public_key(base64.b64decode(encoded,validate=True))
    if not isinstance(key,ec.EllipticCurvePublicKey) or not isinstance(key.curve,ec.SECP256R1):
        raise ValueError('key type')
    return key


def register_site(app, path, owner):
    def connection():
        return closing(sqlite3.connect(path(),timeout=5))

    def get():
        with connection() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='emoi_cinema_site'").fetchone():
                return None
            return db.execute('SELECT public_key, link_id, enabled FROM emoi_cinema_site WHERE id=1').fetchone()

    def status():
        row=get()
        return {'configured':bool(row),'enabled':bool(row and row[2]),'site':SITE}

    @app.get('/emoi/cinema/site-link')
    async def state(request: Request):
        owner(request)
        return status()

    @app.post('/emoi/cinema/site-link')
    async def change(request: Request):
        owner(request)
        body=await request.json()
        if not isinstance(body,dict) or type(body.get('enabled')) is not bool:
            raise HTTPException(422,'请确认是否启用同帧')
        key=body.get('public_key')
        if key is not None:
            try:
                read_key(key)
            except (ValueError,TypeError):
                raise HTTPException(422,'站点公钥无效') from None
        with connection() as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS emoi_cinema_site(
                id INTEGER PRIMARY KEY CHECK(id=1), public_key TEXT NOT NULL,
                link_id TEXT NOT NULL, enabled INTEGER NOT NULL)''')
            old=db.execute('SELECT public_key,enabled FROM emoi_cinema_site WHERE id=1').fetchone()
            if not old and not key:
                raise HTTPException(409,'请先配置私密站点')
            if old and key and old[0]!=key and old[1]:
                raise HTTPException(409,'请先暂停旧连接')
            if not old or old[1]!=body['enabled'] or (key and old[0]!=key):
                db.execute('INSERT OR REPLACE INTO emoi_cinema_site VALUES(1,?,?,?)',
                           (key or old[0],uuid.uuid4().hex,body['enabled']))
        return status()

    def binding(request):
        if request.headers.get('origin')!=SITE:
            raise HTTPException(403,'限已绑定的同帧站点')
        row=get()
        if not row or not row[2]:
            raise HTTPException(403,'Émoi 已暂停同帧连接')
        return row

    def authorize(request, compact):
        pattern=ALLOWED.get(request.method)
        path=request.url.path.partition('/emoi/cinema/')[2]
        if not pattern or not pattern.fullmatch(path):
            raise HTTPException(403,'此操作只可在 Émoi 中进行')
        public,ident,_=binding(request)
        try:
            claims=jwt.decode(compact,read_key(public),algorithms=['ES256'],audience=AUD,issuer=SITE,
                              options={'require':['iat','exp','sub','iss','aud'],'strict_aud':True},leeway=8)
            if (type(claims['exp']) is not int or type(claims['iat']) is not int
                    or not 0 < claims['exp']-claims['iat'] <= 300 or not claims['sub']):
                raise ValueError('invalid site session')
        except (ValueError,TypeError,jwt.PyJWTError):
            raise HTTPException(401,'同帧登录已过期，请重新打开站点') from None
        return 'site.'+ident

    def resource(request, actor):
        if actor!='site.'+binding(request)[1]:
            raise HTTPException(403,'旧同帧播放地址已失效')

    return authorize,resource
