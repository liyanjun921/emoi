/* Shared browser transport. Business records always stay in Open Watch Cinema. */
(()=>{'use strict';
const delay=(ms,signal)=>new Promise(resolve=>{const finish=()=>{clearTimeout(timer);signal?.removeEventListener('abort',finish);resolve()},timer=setTimeout(finish,ms);signal?.addEventListener('abort',finish,{once:true})});
function createClient({base,token,onUnauthorized=()=>{}}){
 const url=new URL(base,location.href);
 if(url.protocol!=='https:'&&!(['localhost','127.0.0.1'].includes(url.hostname)&&url.protocol==='http:'))throw Error('请使用 HTTPS 影院地址');
 if(url.username||url.password||url.search||url.hash)throw Error('影院地址不能包含凭据、查询参数或片段');
 base=url.href.replace(/\/$/,'');let closed=false;const tickets=new Map(),controllers=new Set();
 async function request(path,{body,method='GET',signal,...options}={}){
  if(closed)throw Error('影院连接已断开');
  if(!path.startsWith('/')||path.startsWith('//')||path.includes('..'))throw Error('影院接口路径无效');
  const controller=new AbortController();controllers.add(controller);const abort=()=>controller.abort();signal?.addEventListener('abort',abort,{once:true});if(signal?.aborted)abort();
  try{
   const response=await fetch(base+path,{...options,method,body:body===undefined?undefined:JSON.stringify(body),headers:{'Content-Type':'application/json',...options.headers,Authorization:'Bearer '+token},signal:controller.signal,cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer'});
   const data=await response.json().catch(()=>({}));
   if(response.status===401){close();onUnauthorized();}
   if(!response.ok){const error=Error(data.detail||data.error||'影院请求失败');error.status=response.status;error.data=data;throw error;}
   return data;
  }finally{controllers.delete(controller);signal?.removeEventListener('abort',abort)}
 }
 async function ticket(path,force=false){
  const resource=String(path).replace(/^\/api\//,'');
  if(!/^media\/[a-f0-9]{24}\/(stream|subtitles\/[A-Za-z0-9_-]+)$/.test(resource))throw Error('影院资源路径无效');
  const existing=tickets.get(resource);
  if(existing&&(existing.pending||(!force&&existing.until>Date.now()+300000)))return existing.promise;
  const slot={until:Infinity,pending:true};slot.promise=request('/resource-tickets',{method:'POST',body:{path:resource}}).then(data=>{slot.pending=false;slot.until=data.expiresAt*1000;return {...data,url:new URL(data.url,url.origin).href}}).catch(error=>{if(tickets.get(resource)===slot)tickets.delete(resource);throw error});tickets.set(resource,slot);return slot.promise;
 }
 function events(onEvent,onState=()=>{}){
  const controller=new AbortController();controllers.add(controller);let attempt=0;
  (async()=>{while(!closed&&!controller.signal.aborted){let reader;
   try{onState(attempt?'正在重连':'正在连接');const response=await fetch(base+'/api/events',{headers:{Authorization:'Bearer '+token,Accept:'text/event-stream'},signal:controller.signal,cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer'});
    if(response.status===401){close();onUnauthorized();break}if(!response.ok)throw Error('实时连接失败');
    reader=response.body.getReader();const decoder=new TextDecoder();let buffer='';onState('实时连接已建立');
    // Each connection starts with a database catch-up, because pinned SSE is invalidation-only.
    await onEvent({type:'reconnected'});attempt=0;
    while(!closed&&!controller.signal.aborted){const {value,done}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true}).replace(/\r/g,'');let boundary;
     while((boundary=buffer.indexOf('\n\n'))>=0){const frame=buffer.slice(0,boundary);buffer=buffer.slice(boundary+2);if(frame.includes('event: auth-expired')){close();onUnauthorized();return}
      const raw=frame.split('\n').filter(line=>line.startsWith('data:')).map(line=>line.slice(5).trimStart()).join('\n');if(raw){let data;try{data=JSON.parse(raw)}catch{continue}await onEvent(data)}
     }if(buffer.length>1024*1024)throw Error('实时数据过大');
    }
   }catch(error){if(controller.signal.aborted||closed)break;onState('连接中断，等待重连')}
   finally{await reader?.cancel().catch(()=>{})}
   if(!closed&&!controller.signal.aborted)await delay(Math.min(15000,1000*2**Math.min(attempt++,4)),controller.signal);
  }} )().finally(()=>controllers.delete(controller));return ()=>{controller.abort();controllers.delete(controller)};
 }
 function close(){closed=true;token='';tickets.clear();for(const controller of controllers)controller.abort();controllers.clear()}
 return {request,ticket,events,close,get closed(){return closed}};
}
function attachPlayer(video,item,client,{onError=()=>{}}={}){
 let disposed=false,timer=null,serial=0,recovering=false,trackId='',initialized=false,errorRetries=0,metadataHandler=null;const tracks=new Map();video.crossOrigin='anonymous';video.playsInline=true;video.preload='metadata';
 for(const track of item.subtitleTracks||[]){const node=document.createElement('track');node.kind='subtitles';node.label=track.label||track.language||track.id;node.srclang=track.language||'zh';video.append(node);tracks.set(track.id,{node,track})}
 async function subtitle(id,force=false){trackId=id;for(const [key,{node}] of tracks)node.track.mode=key===id?'showing':'disabled';if(!id)return;const entry=tracks.get(id);if(!entry)return;const t=await client.ticket(entry.track.url,force);if(disposed||trackId!==id)return;entry.node.src=t.url;entry.node.track.mode='showing'}
 async function refresh(force=false){const current=++serial;const t=await client.ticket(item.streamUrl,force);if(disposed||current!==serial)return;
  const position=video.currentTime||0,paused=video.paused,rate=video.playbackRate,volume=video.volume;const first=!initialized;initialized=true;
  if(video.src!==t.url){if(metadataHandler)video.removeEventListener('loadedmetadata',metadataHandler);metadataHandler=()=>{metadataHandler=null;if(disposed||current!==serial)return;video.currentTime=Math.min(position,video.duration||Infinity);video.playbackRate=rate;video.volume=volume;if(!first&&!paused)video.play().catch(onError)};video.addEventListener('loadedmetadata',metadataHandler,{once:true});video.src=t.url}
  if(trackId)await subtitle(trackId,force);clearTimeout(timer);timer=setTimeout(()=>refresh(true).catch(onError),Math.max(1000,t.expiresAt*1000-Date.now()-300000));
 }
 const recover=async()=>{if(disposed||recovering)return;recovering=true;try{await refresh(true)}catch(error){onError(error)}finally{recovering=false}};
 const failed=()=>{onError(Error('影片暂时无法播放，请检查网络及影片格式，或点击恢复播放地址'));if(errorRetries++<1)recover()};
 video.addEventListener('error',failed);window.addEventListener('online',recover);refresh().catch(onError);
 return {subtitle,renew:()=>refresh(true),dispose(){disposed=true;serial++;clearTimeout(timer);if(metadataHandler)video.removeEventListener('loadedmetadata',metadataHandler);window.removeEventListener('online',recover);video.removeEventListener('error',failed);video.pause();video.removeAttribute('src');for(const {node} of tracks.values())node.remove();video.load()}};
}
globalThis.CinemaBridge={createClient,attachPlayer};
})();
