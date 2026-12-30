"""Cinema 2.0 + real HTTP bridge + generated video. Model and OB are in-memory fakes."""
import asyncio
import os
import json
import sqlite3
import time
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
from cinema_shared_runtime import Harness


async def verify(h):
    os.environ['EMOI_CINEMA_PORT'] = str(h.node_port)
    from backend import emoi_contacts, emoi_cinema, emoi_cinema_partner as partner
    path = str(h.data/'partner.sqlite')
    emoi_contacts.init(path)
    partner.init(path)
    with sqlite3.connect(path) as db:
        profile = json.dumps(dict(proactive_enabled=True,desire_scope='gpt',ob_server='one'))
        db.execute("insert into emoi_v2_contacts(id,name,model_route,memory_namespace,desire_namespace,created_at,updated_at,profile) values('p','伙伴','gpt','m','d','','',?)",(profile,))
        db.execute("insert into emoi_v2_conversations(id,kind,title,memory_namespace,created_at,updated_at) values('c','direct','伙伴','m','','')")
        db.execute("insert into emoi_v2_members values('c','p')")
    app=FastAPI()
    relay=dict(DB_PATH=path,SECRET=h.secret)
    relay['cinema_bridge']=emoi_cinema.register(app,relay)
    jobs=[]
    async def call(method,url,body=None):
        async with httpx.AsyncClient(base_url=emoi_cinema.BASE,trust_env=False) as client:
            response=await client.request(method,url,json=body)
            if "prepare-ai" in url and response.is_error: raise AssertionError(response.text)
            response.raise_for_status()
            if "prepare-ai" in url: jobs.append(response.json()["job"]["id"])
            return response.json()
    follow,dispatch=partner.register(app,relay,call)
    api=TestClient(app)
    route='/emoi/cinema/partner'
    assert api.get(route).status_code==401
    assert api.post(route,headers=h.headers,json=dict(enabled=True,contact_id='other')).status_code==409
    assert api.post(route,headers=h.headers,json=dict(enabled=True,contact_id='p')).json()['enabled']
    token=h.call('/access-tokens','POST',dict(origin=emoi_cinema.SITE)).json()['token']
    site=dict(Origin=emoi_cinema.SITE,Authorization='Bearer '+token)
    assert h.call('/status',headers=site).headers['access-control-allow-origin']==emoi_cinema.SITE
    h.call('/partner',headers=site,expected=401)
    print('PASS scoped private site and owner-only settings')
    time.sleep(.02)
    room=h.call('/api/rooms/open','POST',dict(mediaId=h.item['id'])).json()['room']
    prefix='/api/rooms/'+room['id']
    async def position(at,mode):
        nonlocal room
        room=(await call('POST',prefix+'/playback',dict(mediaTimeMs=at,playbackState=mode)))['room']
    calls,receipts=[],[]
    async def send(endpoint,body):
        if endpoint=='contact-archive':
            assert body['server']=='one' and body['contact_id']=='p' and body['conversation_id']=='c' and body['ob_guard']
            receipts.append(body['messages'][0])
            return {'ok':len(receipts)>1}
        calls.append(body)
        return {'text':json.dumps(dict(action='say',text='这一刻很有意思'))}
    await follow(room,send)
    for _ in range(60):
        package=(await call('GET','/api/media'))['items'][0].get('aiPackage')
        if package and package.get('status')=='failed': raise AssertionError((await call('GET','/api/jobs/'+jobs[-1]))['job'].get('error'))
        if package and package.get('status')=='ready':
            break
        await asyncio.sleep(.25)
    print('package',package and package.get('status'),api.get(route,headers=h.headers).json())
    assert package and package['status']=='ready'
    with sqlite3.connect(path) as db:
        db.execute("UPDATE cinema_partner SET state=json_set(state,'$.retry',0)")
    await position(6000,'playing')
    await follow(room,send)
    print('after playback',api.get(route,headers=h.headers).json())
    assert len(calls)==1 and not calls[0]['scene']['viewer']
    assert calls[0]['scene']['dialogueDelta'] or calls[0]['frame']
    print('PASS auto prepare + proactive response on real media, image:',bool(calls[0]['frame']))
    await follow(room,send)
    await position(6100,'paused')
    await follow(room,send)
    assert len(calls)==1
    async def human():
        await call('POST',prefix+'/messages',dict(senderName='我',senderKind='user',content='喜欢吗',mediaTimeMs=6100))
    await human()
    await follow(room,send)
    await follow(room,send)
    assert len(calls)==2 and calls[1]['scene']['viewer']==['喜欢吗']
    async def count():
        return sum(m['senderKind']=='ai' and m['senderName']=='伙伴' for m in (await call('GET',prefix+'/messages'))['messages'])
    assert await count()==2
    print('PASS paused viewer reply and no echo')
    await dispatch(send)
    with sqlite3.connect(path) as db:
        db.execute('UPDATE cinema_memories SET retry=0')
    for _ in range(6):
        await dispatch(send)
    assert len(receipts)==5 and receipts[0]==receipts[1]
    assert '喜欢吗' in str(receipts) and '共享影院字幕验收' not in str(receipts)
    print('PASS dedicated OB guard, retry ID, chat and watch footprint')
    rewind=h.call(prefix+'/playback','POST',dict(mediaTimeMs=1500,playbackState='paused',
                  expectedPlayback={k:room[k] for k in ('lastPositionMs','playbackState','seekVersion')}),headers=site).json()['room']
    assert rewind['seekVersion']>room['seekVersion']
    room=rewind
    await human()
    async def ended(endpoint,body):
        await call('POST',prefix+'/end',dict(mediaTimeMs=6100))
        return await send(endpoint,body)
    await follow(room,ended)
    await follow(None,send)
    assert await count()==2
    with sqlite3.connect(path) as db:
        db.execute("UPDATE emoi_v2_contacts SET profile=json_set(profile,'$.ob_server','two')")
    await dispatch(send)
    assert len(receipts)==5 and not api.get(route,headers=h.headers).json()['enabled']
    print('PASS room end during generation and OB rebind isolation')


if __name__=='__main__':
    h=Harness()
    try:
        h.start()
        h.fixture()
        asyncio.run(verify(h))
    finally:
        h.stop()
        h.log.close()
        h.temp.cleanup()
