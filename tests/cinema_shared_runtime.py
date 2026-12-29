"""Real pinned runtime + Émoi HTTP bridge, disposable data only (no production access)."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import httpx

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get('EMOI_CINEMA_SOURCE', ROOT / 'backend/vendor/open_watch_cinema'))
ORIGIN = 'http://127.0.0.1:4173'


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class Harness:
    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix='emoi-shared-runtime-')
        self.data = Path(self.temp.name)
        self.secret = secrets.token_urlsafe(32)
        self.node_port, self.relay_port = free_port(), free_port()
        self.base = f'http://127.0.0.1:{self.relay_port}/relay/emoi/cinema'
        self.headers = {'Authorization': 'Bearer ' + self.secret}
        self.env = {**os.environ, 'RELAY_SECRET': self.secret, 'RELAY_DB': str(self.data/'emoi.db'),
                    'EMOI_CINEMA_DATA': str(self.data/'cinema'), 'EMOI_CINEMA_PORT': str(self.node_port),
                    'RELAY_ALLOW_ORIGINS': ORIGIN+',https://xlc-cinema-web.uzhem20.chatgpt.site',
                    'EMOI_LATENT_AUTO_SETUP':'0', 'EMOI_OMBRE_AUTO_SETUP':'0', 'EMOI_FOLIO_AUTO_SETUP':'0',
                    'EMOI_XINCHAO_AUTO_SETUP':'0', 'EMOI_OMBRE_SOURCE':'', 'EMOI_XINCHAO_SOURCE':''}
        self.log = open(self.data/'services.log', 'w')
        self.processes = []

    def start(self):
        self.processes = [subprocess.Popen(['node', str(SOURCE/'server.mjs')], cwd=SOURCE,
                           env={**self.env, 'LOCAL_DATA_ROOT':str(self.data/'cinema'), 'PORT':str(self.node_port),'OPEN_BROWSER':'0'}, stdout=self.log, stderr=self.log),
                          subprocess.Popen([sys.executable,'-m','uvicorn','backend.emoi_server:app','--host','127.0.0.1','--port',str(self.relay_port),'--no-access-log'], cwd=ROOT, env=self.env, stdout=self.log, stderr=self.log)]
        for _ in range(100):
            try:
                response = httpx.get(self.base+'/status', headers=self.headers, trust_env=False)
                if response.status_code == 200 and response.json()['connected']:
                    return
            except httpx.HTTPError:
                pass
            if any(p.poll() is not None for p in self.processes):
                raise RuntimeError('Runtime startup failed: '+(self.data/'services.log').read_text()[-2500:])
            time.sleep(.1)
        raise RuntimeError('Runtime readiness timeout')

    def stop(self):
        for p in self.processes:
            p.terminate()
        for p in self.processes:
            try: p.wait(timeout=10)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
        self.processes=[]

    def call(self, path, method='GET', body=None, scoped=False, headers=None, expected=None):
        auth=self.scoped if scoped else self.headers
        response=httpx.request(method,self.base+path,json=body,headers={**auth,**(headers or {})},trust_env=False,timeout=30)
        if expected is not None:
            assert response.status_code == expected, (path,response.status_code,response.text)
        else:
            response.raise_for_status()
        return response

    def fixture(self):
        media=self.data/'cinema/media';media.mkdir(parents=True,exist_ok=True)
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','12','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(media/'验收测试片.mp4')],check=True)
        (media/'验收测试片.zh.srt').write_text('1\n00:00:00,000 --> 00:00:05,000\n共享影院字幕验收\n\n2\n00:00:05,000 --> 00:00:12,000\n同一个房间与小本本\n')
        self.call('/api/media/rescan','POST',{})
        for _ in range(100):
            items=self.call('/api/media').json()['items']
            if items:break
            self.call('/api/media/rescan','POST',{})
            time.sleep(.1)
        assert items, 'fixture was not ingested'
        self.item=items[0]
        issued=self.call('/access-tokens','POST',{'origin':ORIGIN,'label':'disposable-integration','ttl_seconds':3600}).json()
        self.token_id=issued['id'];self.token=issued['token'];self.scoped={'Authorization':'Bearer '+self.token,'Origin':ORIGIN}

    def run(self):
        self.fixture()
        self.room=self.call('/api/rooms/open','POST',{'mediaId':self.item['id']}).json()['room'];rid=self.room['id']
        assert self.call('/api/rooms',scoped=True).json()['activeRoom']['id']==rid
        print('PASS same room and media through owner and scoped browser Origin')
        nonce=str(uuid.uuid4());body={'senderKind':'user','senderName':'同帧验收','content':'同帧写入，Émoi读取','mediaTimeMs':0,'nonce':nonce}
        a=self.call('/api/rooms/'+rid+'/messages','POST',body,scoped=True).json()['message']
        b=self.call('/api/rooms/'+rid+'/messages','POST',body,scoped=True).json()['message'];assert a['id']==b['id']
        assert self.call('/api/rooms/'+rid+'/messages').json()['messages'][-1]['content']==body['content']
        cursor=self.call('/api/rooms/'+rid+'/messages',scoped=True).json()['nextMessageId']
        self.call('/api/rooms/'+rid+'/messages','POST',{**body,'nonce':str(uuid.uuid4()),'content':'Émoi 写入，断线游标补读'})
        catchup=self.call('/api/rooms/'+rid+'/messages?sinceMessageId='+str(cursor),scoped=True).json();assert len(catchup['messages'])==1
        assert self.call('/api/rooms/'+rid+'/messages?sinceMessageId='+str(catchup['nextMessageId']),scoped=True).json()['messages']==[]
        print('PASS bidirectional messages, nonce replay, durable cursor catch-up without duplicates')
        def note(text,scoped=False):
            key=str(uuid.uuid4());args={'kind':'note','text':text,'expectedRoomId':rid,'returnEntry':True}
            result=self.call('/api/rooms/'+rid+'/notebook','POST',args,scoped=scoped,headers={'Idempotency-Key':key}).json()
            repeat=self.call('/api/rooms/'+rid+'/notebook','POST',args,scoped=scoped,headers={'Idempotency-Key':key}).json();assert result==repeat
            return result['entry']
        first=note('Émoi 的手记');second=note('同帧的手记',True)
        assert len(self.call('/api/rooms/'+rid+'/notebook',scoped=True).json()['entries'])==2
        self.call('/api/rooms/'+rid+'/notebook','POST',{'id':first['id'],'text':'Émoi 修改','expectedVersion':first['version']})
        self.call('/api/rooms/'+rid+'/notebook','POST',{'id':second['id'],'text':'同帧修改','expectedVersion':second['version']},scoped=True)
        self.call('/api/rooms/'+rid+'/notebook','POST',{'id':first['id'],'text':'过期修改','expectedVersion':first['version']},scoped=True,expected=409)
        print('PASS native notebook both directions, idempotent creation and stale-field conflict 409')
        expected={k:self.room.get(k) for k in ('lastPositionMs','playbackState','seekVersion')}
        self.call('/api/rooms/'+rid+'/playback','POST',{'mediaTimeMs':2000,'playbackState':'paused','expectedPlayback':expected})
        self.call('/api/rooms/'+rid+'/playback','POST',{'mediaTimeMs':3000,'playbackState':'playing','expectedPlayback':expected},scoped=True,expected=409)
        print('PASS playback compare-and-set rejects concurrent stale updates')
        ticket=self.call('/resource-tickets','POST',{'path':self.item['streamUrl'].removeprefix('/api/')},scoped=True).json()
        self.resource_url='http://127.0.0.1:'+str(self.relay_port)+ticket['url']
        assert self.token not in ticket['url'] and self.secret not in ticket['url']
        response=httpx.get(self.resource_url,headers={'Origin':ORIGIN,'Range':'bytes=0-63'},trust_env=False)
        assert response.status_code==206 and len(response.content)==64 and response.headers['access-control-allow-origin']==ORIGIN
        response=httpx.get(self.resource_url,headers={'Origin':ORIGIN,'Range':'bytes=100-199'},trust_env=False);assert response.status_code==206 and len(response.content)==100
        response=httpx.head(self.resource_url,headers={'Origin':ORIGIN},trust_env=False);assert response.status_code==200 and response.headers.get('accept-ranges')=='bytes'
        assert self.item['subtitleTracks'],self.item
        subtitle=self.call('/resource-tickets','POST',{'path':self.item['subtitleTracks'][0]['url'].removeprefix('/api/')},scoped=True).json()
        response=httpx.get('http://127.0.0.1:'+str(self.relay_port)+subtitle['url'],headers={'Origin':ORIGIN},trust_env=False);assert response.status_code==200 and 'WEBVTT' in response.text
        print('PASS actual video Range/HEAD/seek byte ranges, CORS and converted WebVTT subtitles')
        asyncio.run(self.sse(rid))
        self.stop();self.start()
        assert len(self.call('/api/rooms/'+rid+'/notebook',scoped=True).json()['entries'])==2
        assert len(self.call('/api/rooms/'+rid+'/messages',scoped=True).json()['messages'])==3
        print('PASS both processes restarted; same SQLite notes, messages, token and media persist')
        self.call('/api/rooms/'+rid+'/end','POST',{'mediaTimeMs':2000})
        self.call('/api/rooms/'+rid+'/messages','POST',body,scoped=True,expected=409)
        self.call('/api/rooms/'+rid+'/notebook','POST',{'id':first['id'],'text':'归档后修改','expectedVersion':first['version']},scoped=True,expected=409)
        assert self.call('/api/rooms/'+rid+'/notebook',scoped=True).json()['readOnly']
        print('PASS archive is read-only in both entrances')
        self.call('/access-tokens/'+self.token_id,'DELETE')
        self.call('/api/rooms',scoped=True,expected=401)
        response=httpx.get(self.resource_url,headers={'Origin':ORIGIN},trust_env=False);assert response.status_code==401
        print('PASS revocation blocks API and previously issued signed resources')
        db=self.data/'cinema/影院记录/open-watch-cinema.sqlite'
        with sqlite3.connect(db) as conn:
            assert conn.execute('pragma integrity_check').fetchone()[0]=='ok'
        print('PASS SQLite integrity; one native business database (relay token store is separate auth state)')

    async def sse(self,rid):
        async with httpx.AsyncClient(trust_env=False,timeout=5) as client:
            async with client.stream('GET',self.base+'/api/events',headers=self.scoped) as response:
                assert response.status_code==200
                lines=response.aiter_lines()
                async for line in lines:
                    if line.startswith('data:'):break
                await client.post(self.base+'/api/rooms/'+rid+'/messages',headers=self.scoped,json={'senderKind':'user','senderName':'SSE','content':'实时事件','nonce':str(uuid.uuid4()),'mediaTimeMs':0})
                async for line in lines:
                    if line.startswith('data:') and 'messages' in line:break
                else:raise AssertionError('missing live message event')
        print('PASS live fetch-compatible SSE carries actual message invalidation')


if __name__=='__main__':
    harness=Harness()
    try:
        harness.start();harness.run()
        if '--serve' in sys.argv:
            harness.fixture() # fresh token for browser verification; no credentials in logs
            receipt={'base':harness.base,'token':harness.token,'owner':harness.secret,'data':str(harness.data),'media':harness.item}
            path=ROOT.parent/'browser-test-connection.json';path.write_text(json.dumps(receipt));path.chmod(0o600)
            print('Browser fixture ready',flush=True)
            while True:time.sleep(1)
    finally:
        harness.stop();harness.log.close();harness.temp.cleanup()
