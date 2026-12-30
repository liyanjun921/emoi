"""One owner-selected direct contact, following only the active Cinema room."""
import asyncio
import base64
import json
import time
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException, Request

if __package__:
    from .emoi_capabilities import permission
    from .emoi_contacts import wake_target
    from .emoi_continuity import connection
    from .emoi_cinema import BASE
else:
    from emoi_capabilities import permission
    from emoi_contacts import wake_target
    from emoi_continuity import connection
    from emoi_cinema import BASE


def init(path):
    with connection(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS cinema_partner(
          singleton INTEGER PRIMARY KEY CHECK(singleton=1), epoch TEXT, actor TEXT,
          conversation TEXT, server TEXT, since REAL, state TEXT, receipt REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS cinema_memories(
          id TEXT PRIMARY KEY, epoch TEXT, payload TEXT, retry REAL DEFAULT 0,
          attempts INTEGER DEFAULT 0);
        """)


def candidate(db):
    row = wake_target(db, 'gpt')
    if row and row['model_route'] and permission(db, row['id'], 'contact', 'execute'):
        return dict(row)


def current(db, epoch=None):
    policy = db.execute('SELECT * FROM cinema_partner').fetchone()
    if not policy or (epoch and epoch != policy['epoch']):
        return None
    actor = candidate(db)
    if not actor or actor['id'] != policy['actor'] or actor['conversation_id'] != policy['conversation']:
        return None
    if json.loads(actor['profile']).get('ob_server') != policy['server']:
        return None
    return dict(policy), actor


def queue(db, p, room, key, at, text, role, speaker):
    if not permission(db, p['actor'], 'ob', 'write'):
        return
    ident = str(uuid.uuid5(uuid.NAMESPACE_URL, f"emoi:cinema:{p['actor']}:{room['id']}:{key}"))
    timestamp = time.strftime('%H:%M:%S', time.gmtime(at/1000))
    msg = dict(message_id=ident, role=role, speaker=speaker,
               text=f"【共同观影 · {room['mediaTitle'][:160]} · {timestamp}】{text[:800]}",
               created_at=datetime.now(timezone.utc).isoformat())
    db.execute('INSERT OR IGNORE INTO cinema_memories(id,epoch,payload) VALUES(?,?,?)',
               (ident, p['epoch'], json.dumps(msg, ensure_ascii=False)))


async def viewing(call, room, name, cursors):
    # v2 exposes private cursor state only on the managed endpoint. Its compact
    # messages omit senderKind, so consume human posts from the room ledger.
    body = dict(roomId=room['id'], consumerName=name, cursors=cursors)
    try:
        result = await call('POST', '/api/ai/tick', body)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 404:
            raise
        result = await call('POST', f"/api/rooms/{room['id']}/ai-tick", body)
    tick = result['tick']
    if 'state' in result:
        if result['state']['roomId'] != room['id']:
            raise ValueError('changed room')
        tick['cursors'] = result['state']['cursors']
        tick['room'] = room
        tick['playback']['playheadMs'] = tick['playback']['timeMs']
        rows = (await call('GET', f"/api/rooms/{room['id']}/messages"))['messages']
        tick['newMessages'] = [m for m in rows if cursors.get('messageId',0) < m['id'] <= tick['cursors']['messageId']]
    return tick


async def frame_for(rid, tick):
    frames = [s for s in tick.get('storyboards', []) if max(s.get('panelTimesMs') or [s['mediaTimeMs']]) <= tick['playback']['playheadMs']]
    if frames:
        last = frames[-1]
        try:
            async with httpx.AsyncClient(base_url=BASE, trust_env=False, timeout=8) as client:
                r = await client.get(f'/api/rooms/{rid}/ai-frame', params={
                    'storyboardRef': last['storyboardRef'], 'mediaTimeMs': last['mediaTimeMs']})
                if r.is_success and r.content.startswith(b'\xff\xd8') and len(r.content) <= 1000000:
                    return base64.b64encode(r.content).decode()
        except httpx.HTTPError:
            pass
    return ''


def register(app, relay, call):
    path = relay['DB_PATH']

    def status():
        with connection(path) as db:
            actor = candidate(db)
            saved = db.execute('SELECT * FROM cinema_partner').fetchone()
            active = current(db)
            state = json.loads(saved['state']) if active else {}
            return dict(enabled=bool(active), configured=bool(saved), name=actor and actor['name'],
                        contact_id=actor and actor['id'], room=state.get('id'), position=state.get('at',0),
                        following=state.get('status','等待开片'), replies=state.get('replies',0),
                        archive=bool(active and permission(db, actor['id'], 'ob','write')),
                        pending=db.execute('SELECT count(*) FROM cinema_memories').fetchone()[0],
                        receipt=saved['receipt'] if active else 0)

    @app.get('/emoi/cinema/following')
    async def following(request: Request):
        relay['cinema_bridge']['check_auth'](request,'cinema:read')
        data = status()
        return {key:data[key] for key in ('enabled','room','following','position','replies')}

    @app.get('/emoi/cinema/partner')
    async def info(request: Request):
        relay['cinema_bridge']['check_owner_auth'](request)
        return status()

    @app.post('/emoi/cinema/partner')
    async def change(request: Request):
        relay['cinema_bridge']['check_owner_auth'](request)
        body = await request.json()
        if not isinstance(body,dict) or type(body.get('enabled')) is not bool:
            raise HTTPException(422, '请明确选择开启或关闭')
        with connection(path) as db:
            db.execute('BEGIN IMMEDIATE')
            if not body['enabled']:
                db.execute('DELETE FROM cinema_partner')
                db.execute('DELETE FROM cinema_memories')
            else:
                actor = candidate(db)
                if not actor or actor['id'] != body.get('contact_id'):
                    raise HTTPException(409, '请先确认唯一的 GPT 主动联系对象')
                server = json.loads(actor['profile']).get('ob_server')
                if not server or not permission(db,actor['id'],'ob','write'):
                    raise HTTPException(409,'请先绑定并允许写入专属 OB')
                if db.execute('SELECT 1 FROM cinema_partner').fetchone() and not current(db):
                    raise HTTPException(409,'绑定已变化，请先关闭旧连接')
                db.execute("INSERT OR IGNORE INTO cinema_partner VALUES(1,?,?,?,?,?,'{}',0)",
                           (str(uuid.uuid4()),actor['id'],actor['conversation_id'],server,time.time()))
        return status()

    async def loop(endpoint, body):
        async with httpx.AsyncClient(timeout=70, trust_env=False) as client:
            response = await client.post('http://127.0.0.1:3020/loop/'+endpoint,
                headers={'Authorization':'Bearer '+relay['SECRET']}, json=body)
            response.raise_for_status()
            return response.json()

    async def dispatch(send=loop):
        with connection(path) as db:
            job = db.execute('SELECT * FROM cinema_memories WHERE retry<=? ORDER BY rowid LIMIT 1',(time.time(),)).fetchone()
            if not job:
                return
            pair = current(db, job['epoch'])
            if not pair or not permission(db, pair[0]['actor'],'ob','write'):
                db.execute('DELETE FROM cinema_memories WHERE epoch=?',(job['epoch'],))
                return
            p, actor = pair
            payload = dict(server=p['server'],contact_id=p['actor'],conversation_id=p['conversation'],
                           ob_guard=True,cinema_epoch=p['epoch'],messages=[json.loads(job['payload'])])
        try:
            result = await send('contact-archive', payload)
        except (httpx.HTTPError,ValueError,TimeoutError):
            result = {}
        with connection(path) as db:
            if result.get('ok') is True:
                db.execute('DELETE FROM cinema_memories WHERE id=? AND epoch=?',(job['id'],job['epoch']))
                db.execute('UPDATE cinema_partner SET receipt=? WHERE epoch=?',(time.time(),job['epoch']))
            else:
                db.execute('UPDATE cinema_memories SET attempts=attempts+1,retry=? WHERE id=?',
                           (time.time()+min(900,15*2**min(job['attempts'],6)),job['id']))

    def save(p, state, memories=()):
        with connection(path) as db:
            db.execute('BEGIN IMMEDIATE')
            if not current(db,p['epoch']):
                return False
            for args in memories:
                queue(db,p,*args)
            db.execute('UPDATE cinema_partner SET state=? WHERE epoch=?',(json.dumps(state),p['epoch']))
            return True

    async def follow(room, send=loop):
        with connection(path) as db:
            pair = current(db)
        if not pair:
            return
        p, actor = pair
        st = json.loads(p['state'])
        rid = room and room['id']
        if st.get('id') != rid:
            memories = []
            if st.get('seen') and st.get('at'):
                memories.append((st,'end',st['at'],'本次共同观影停在这里。','assistant',actor['name']))
            st = dict(id=rid, mediaTitle=room['mediaTitle']) if room else {}
            if room and room.get('updatedAt') and datetime.fromisoformat(room['updatedAt'].replace('Z','+00:00')).timestamp() < p['since']:
                st['idle_head']=[room['lastPositionMs'],room.get('playbackVersion',0),room.get('seekVersion',0)]
            if not save(p,st,memories):
                return
        if not room or st.get('retry',0) > time.time():
            return
        prefix = '/api/rooms/'+rid
        at = int(room['lastPositionMs'])
        seek = room.get('seekVersion',0)
        playing = room['playbackState']=='playing'
        try:
            if st.get('post'):
                post = st['post']
                if seek==post['seek'] and (playing or post['human']) and abs(at-post['body']['mediaTimeMs'])<60000:
                    with connection(path) as db:
                        if not current(db,p['epoch']):
                            return
                    body = post['body']
                    await call('POST',prefix+'/messages',body)
                    st.pop('post')
                    st.update(replies=st.get('replies',0)+1,status='已接话', retry=0)
                    save(p,st,[(room,body['nonce'],body['mediaTimeMs'],body['content'],'assistant',actor['name'])])
                    return
                st.pop('post')
                save(p,st)
            snapshot = await call('GET',prefix+'/messages')
            if snapshot.get('room',room).get('status')!='active':
                return
            rows = snapshot['messages']
            def fresh(m):
                return (m['senderKind']=='user' and m['id']>st.get('mid',0) and
                        datetime.fromisoformat(m['createdAt'].replace('Z','+00:00')).timestamp() >= p['since'])
            human = [m for m in rows if fresh(m)]
            if not human and st.get('idle_head')==[at,room.get('playbackVersion',0),seek]:
                return
            st.pop('idle_head',None)
            if not human and at==st.get('at') and seek==st.get('seek') and playing==st.get('playing') and not st.get('retry'):
                return
            advanced = at>st.get('at',0)
            was_playing = st.get('playing')
            if st.get('id') and not st.get('seen') and not human and not playing and at==0 and st.get('prepare'):
                return
            st.update(at=at,seek=seek,playing=playing,retry=0,status='跟片中' if playing else '已暂停')
            tick = {}
            try:
                tick = await viewing(call,room,actor['name'],st.get('cursor',{}))
                if tick['playback'].get('seekVersion',0)!=seek:
                    return
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code!=409:
                    raise
                st['status']='准备观影包中 · 可接话'
                if time.time()>=st.get('prepare',0):
                    st['prepare']=time.time()+300
                    item=next((m for m in (await call('GET','/api/media'))['items'] if m['id']==room['mediaId']),{})
                    if item and (not item.get('aiPackage') or (item['aiPackage'].get('status')=='failed' and not item['aiPackage'].get('needsStoryboardUpgrade'))):
                        tracks=item.get('subtitleTracks') or []
                        try:
                            await call('POST','/api/media/'+item['id']+'/prepare-ai',
                                       {'emoiAutoFollow':True,'dialogueTrackId':tracks[0]['id'] if tracks else None})
                        except httpx.HTTPError:
                            st['status']='需在原版影院准备观影包 · 可接话'
                st['retry']=time.time()+6
            cues = {k:tick.get(k,[])[-8:] for k in ('dialogueDelta','motionEvents','audioDescriptions')}
            evidence = any(cues.values()) or tick.get('storyboards')
            proactive = playing and advanced and not tick.get('skipRangeKey') and time.time()-st.get('last',0)>=100 and (evidence or at>=15000)
            memories = [(room,'user:'+str(m['id']),m['mediaTimeMs'],m['content'],'user',m['senderName']) for m in human]
            if at>0 and not st.get('seen') and (playing or human or was_playing):
                memories.insert(0,(room,'start',at,'我们一起看了这部影片。','assistant',actor['name']))
                st['seen']=True
            if human:
                memories=[m for m in memories if not m[1].startswith('user:') or int(m[1][5:])>st.get('archived_mid',0)]
                st['archived_mid']=max(m['id'] for m in human)
            if not save(p,st,memories):
                return
            if human or proactive:
                frame = await frame_for(rid,tick)
                latest_room = (await call('GET','/api/rooms'))['activeRoom']
                if not latest_room or latest_room['id'] != rid or latest_room.get('seekVersion',0)!=seek:
                    return
                data = dict(film=room['mediaTitle'],timeMs=at,playing=playing,**cues,
                            recent=[dict(name=m['senderName'],text=m['content'][:500]) for m in rows[-6:]],
                            viewer=[m['content'][:800] for m in human[-5:]])
                result = await send('cinema/contact',dict(epoch=p['epoch'],scene=data,frame=frame))
                reply = json.loads(result['text'].strip().removeprefix('```json').removesuffix('```').strip())
                if not isinstance(reply,dict) or reply.get('action') not in ('say','silent'):
                    raise ValueError('action')
                if reply['action']=='say':
                    text = reply.get('text')
                    if not isinstance(text,str) or not 1<=len(text.strip())<=800:
                        raise ValueError('text')
                    body = dict(senderKind='ai',senderName=actor['name'],content=text.strip(),mediaTimeMs=at,nonce=str(uuid.uuid4()))
                    st['post'] = dict(body=body,seek=seek,human=bool(human))
                st['last']=time.time()
            st.update(cursor=tick.get('cursors',{}),mid=max([st.get('mid',0)]+[m['id'] for m in rows]))
            if save(p,st) and st.get('post'):
                latest = (await call('GET','/api/rooms'))['activeRoom']
                if latest and latest['id']==rid:
                    await follow(latest,send)
        except (httpx.HTTPError,ValueError,TimeoutError,KeyError):
            st.update(retry=time.time()+32,status='跟片或接话失败，稍后重试')
            save(p,st)

    return follow, dispatch
