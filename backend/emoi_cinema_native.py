"""Same-origin, owner-only mount for the original Open Watch Cinema UI."""
import re
import secrets
import time
from urllib.parse import quote

import httpx
from fastapi import HTTPException, Request
from starlette.responses import JSONResponse, Response, StreamingResponse

ROOT='/emoi/cinema/native/'
PREFIX='/relay'+ROOT
COOKIE='emoi_watch_session'
TTL=6*3600
HEADERS={'cache-control':'private, no-store','x-content-type-options':'nosniff','referrer-policy':'no-referrer'}
# The original server assumes an origin root. Keep its ES modules, app, media
# and theme code unmodified on disk. Only prefix same-site resource addresses.
BOOTSTRAP="""<script>
(()=>{
 const root=location.pathname.replace(/\\/$/,'');
 const path=value=>typeof value==='string' && /^\\/(api|themes)\\//.test(value)?root+value:value;
 const request=window.fetch.bind(window);
 window.fetch=(url,init={})=>{
   if(typeof url!=='string'||url[0]!=='/'||url.startsWith('//'))return request(url,init);
   const headers=new Headers(init.headers);headers.set('X-Emoi-Native','1');
   return request(root+url,{...init,headers});
 };
 const Original=window.EventSource;
 window.EventSource=class extends Original{constructor(url,options){super(path(url),options)}};
 for(const [proto,key] of [[HTMLMediaElement,'src'],[HTMLTrackElement,'src'],[HTMLImageElement,'src'],[HTMLAnchorElement,'href'],[HTMLLinkElement,'href']]){
   const d=Object.getOwnPropertyDescriptor(proto.prototype,key);
   if(!d?.set||!d.configurable)continue;
   Object.defineProperty(proto.prototype,key,{...d,set(v){
     if(typeof v==='string'&&v.startsWith(location.origin+'/api/'))v=v.slice(location.origin.length);
     d.set.call(this,v==='/collection-folder.svg'?root+v:path(v));
   }});
 }
})();
</script>"""


def register_native(app, check_owner, base):
    sessions={}
    def valid(token):
        return bool(token) and sessions.get(token,0)>time.monotonic()

    @app.post('/emoi/cinema/native-session')
    async def start(request: Request):
        check_owner(request)
        for k in list(sessions):
            if not valid(k): sessions.pop(k,None)
        if len(sessions)>=64: sessions.pop(next(iter(sessions)))
        key=secrets.token_urlsafe(32)
        sessions[key]=time.monotonic()+TTL
        response=JSONResponse({'path':PREFIX},headers=HEADERS)
        response.set_cookie(COOKIE,key,max_age=TTL,secure=True,httponly=True,samesite='strict',path=PREFIX)
        return response

    @app.api_route(ROOT+'{path:path}',methods=['GET','HEAD','POST','DELETE'])
    async def original(path: str,request: Request):
        key=request.cookies.get(COOKIE,'')
        if not valid(key):
            raise HTTPException(401,'请重新从 Émoi 打开原版影院')
        if request.headers.get('sec-fetch-site','same-origin') not in ('same-origin','none'):
            raise HTTPException(403,'只允许从本站访问影院')
        write=request.method in ('POST','DELETE')
        if write and request.headers.get('x-emoi-native')!='1':
            raise HTTPException(403,'请从原版影院操作')
        if path=='_close' and request.method=='POST':
            sessions.pop(key,None)
            return Response(status_code=204,headers=HEADERS)
        if (any(part in ('.','..') for part in path.split('/')) or '//' in path or
                not re.fullmatch(r'[\w./ -]*',path) or path.startswith('/') or
                not (not path or '/' not in path or path.startswith(('api/','themes/'))) or
                (write and not path.startswith('api/')) or path.startswith('api/watch-bridge/chat/transport')):
            raise HTTPException(404,'无此影院路径')
        headers={h:request.headers[h] for h in ('range','if-range','last-event-id','content-type','content-length',
                    'x-owc-expected-room','x-owc-expected-seek-version','x-owc-notebook-after') if h in request.headers and (write or h!='content-length')}
        headers['accept-encoding']='identity'
        target='/'+quote(path,safe='/')
        client=httpx.AsyncClient(base_url=base,timeout=httpx.Timeout(120,read=None if path=='api/events' else 180),trust_env=False)
        try:
            req=client.build_request(request.method,target,params=list(request.query_params.multi_items()),
                headers=headers,content=request.stream() if write else None)
            upstream=await client.send(req,stream=True)
        except BaseException as exc:
            await client.aclose()
            if isinstance(exc,httpx.HTTPError): raise HTTPException(503,'原版影院连接失败') from exc
            raise
        keep={k:v for k,v in upstream.headers.items() if k.lower() in {
            'content-type','content-range','content-length','content-disposition','content-security-policy',
            'accept-ranges','x-accel-buffering','x-open-watch-frame-metadata','cross-origin-resource-policy'}}
        keep.update(HEADERS)
        async def cleanup():
            await upstream.aclose()
            await client.aclose()
        if not path and request.method=='GET' and upstream.status_code==200:
            try:
                html=(await upstream.aread()).decode('utf8')
                html=re.sub(r'(?:src|href)="/',lambda m:m.group()[:-1]+PREFIX,html)
                html=html.replace('</head>',BOOTSTRAP+'</head>',1)
                keep.pop('content-length',None)
                keep['content-security-policy']="frame-ancestors 'self'; object-src 'none'; base-uri 'none'"
                return Response(html,headers=keep)
            finally: await cleanup()
        if path=='theme-manager.js':
            try:
                js=(await upstream.aread()).replace(b'href="/theme-guide.md"',b'href="theme-guide.md"')
                keep.pop('content-length',None)
                return Response(js,headers=keep,status_code=upstream.status_code)
            finally: await cleanup()
        if request.method=='HEAD':
            await cleanup()
            return Response(headers=keep,status_code=upstream.status_code)
        async def stream():
            try:
                async for chunk in upstream.aiter_raw():
                    if not valid(key):break
                    yield chunk
            finally:await cleanup()
        return StreamingResponse(stream(),status_code=upstream.status_code,headers=keep)
