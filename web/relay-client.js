/* Émoi adapter for Tidal Echo. Model keys are sent to the server, never persisted here. */
(()=>{'use strict';
const $=s=>document.querySelector(s);
const preview=window.EMOI_PREVIEW===true;
const defaults={base:'/relay',remember:false};
let config={...defaults};try{config={...defaults,...JSON.parse(localStorage.getItem('emoi-connection')||'{}')}}catch{}
let secret=sessionStorage.getItem('emoi-secret')||(config.remember?localStorage.getItem('emoi-secret'):'')||'';
if(preview)secret='';
let planPoll=null,planState=null,planModels=[];
let stream=null,poll=null,owner='',activeRoom='gpt',epoch=0,speechVersion=0,speechEpoch=0,speechController=null,speechUrl=null;
const drafts=new Map(),blobUrls=new Map();
const emit=(name,detail)=>window.dispatchEvent(new CustomEvent('emoi-'+name,{detail}));
const toast=t=>emit('notice',t);
const apiUrl=path=>config.base.replace(/\/$/,'')+path;
async function request(path,opts={}){
 if(preview)throw new Error('界面预览未连接服务器，请勿在此填写密钥');
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),opts.timeout||30000),abort=()=>controller.abort();if(opts.signal?.aborted)controller.abort();else opts.signal?.addEventListener('abort',abort,{once:true});
 try{const r=await fetch(apiUrl(path),{...opts,signal:controller.signal,headers:{Authorization:'Bearer '+secret,...(opts.body&&typeof opts.body==='string'?{'Content-Type':'application/json'}:{}),...opts.headers}});
 if(!r.ok){let message='请求失败 HTTP '+r.status;try{const d=await r.json();message=typeof d.detail==='string'?d.detail:typeof d.error==='string'?d.error:message}catch{};const error=new Error(message);error.status=r.status;throw error}
 return opts.blob?await r.blob():await r.json();
 }finally{clearTimeout(timer);opts.signal?.removeEventListener('abort',abort)}
}
const json=(path,method,body)=>request(path,{method,body:JSON.stringify(body)});
async function replyEvents(path,receive,signal){
 if(preview||!secret)return;
 const response=await fetch(apiUrl(path),{
  headers:{Authorization:'Bearer '+secret,Accept:'text/event-stream'},signal,cache:'no-store'
 });
 if(!response.ok||!response.body||!response.headers.get('content-type')?.includes('text/event-stream'))return;
 const reader=response.body.getReader(), decoder=new TextDecoder();
 let buffer='';
 try{
  while(!signal.aborted){
   const {done,value}=await reader.read();
   if(done)return;
   buffer+=decoder.decode(value,{stream:true});
   let end;
   while((end=buffer.indexOf('\n\n'))>=0){
    const event=buffer.slice(0,end);buffer=buffer.slice(end+2);
    if(event.startsWith('data: '))receive(JSON.parse(event.slice(6)));
   }
  }
 }finally{void reader.cancel().catch(()=>{});reader.releaseLock()}
}
function db(){return Promise.resolve(window.EmoiLegacyStorageReady).then(()=>new Promise((resolve,reject)=>{const r=indexedDB.open('emoi-cloud-cache',1);r.onupgradeneeded=()=>r.result.createObjectStore('rooms');r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)}))}
async function cache(room,rows,limit=100){try{const d=await db(),tx=d.transaction('rooms','readwrite');tx.objectStore('rooms').put(rows.slice(-limit),owner+':'+room);tx.oncomplete=()=>d.close()}catch{}}
async function cached(room){try{const d=await db();return await new Promise(resolve=>{const r=d.transaction('rooms').objectStore('rooms').get(owner+':'+room);r.onsuccess=()=>{resolve(r.result||[]);d.close()};r.onerror=()=>{resolve([]);d.close()}})}catch{return []}}
function message(m){return {id:String(m.id),role:m.from==='human'?'user':(m.meta?.agent_id||'gpt'),text:m.text||'',ts:m.ts,kind:m.kind,meta:m.meta||{},time:m.meta?.date_unknown?'导入记录 · 日期未知':new Date(m.ts).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})}}
async function load(room,{before=0,quiet=false}={}){
 const current=epoch;
 if(!quiet&&!before){const rows=await cached(room);if(rows.length&&current===epoch)emit('room',{room,messages:rows,cached:true})}
 const result=await request(`/emoi/rooms/${room}/messages?limit=40${before?'&before='+before:''}`);
 if(current!==epoch)return;
 const rows=result.messages.map(message);
 emit('room',{room,messages:rows,older:!!before,hasMore:result.has_more,runs:result.runs});
 if(!before)cache(room,rows);
 return result;
}
async function sync(){if(!secret||document.hidden)return;try{await load(activeRoom,{quiet:true})}catch(e){emit('status','连接暂不可用，已显示本机缓存')}}
function realtime(){
 stream?.close();if(!secret)return;
 const current=epoch;
 stream=new EventSource(apiUrl('/app/stream?token='+encodeURIComponent(secret)));
 stream.onopen=()=>{if(current===epoch){emit('status','已连接 · 服务器保存');sync()}};
 stream.onerror=()=>emit('status','正在重连 · 已保存的消息会补取');
 stream.onmessage=e=>{if(current!==epoch)return;let m;try{m=JSON.parse(e.data)}catch{return}
  if(m.type==='emoi_run'){load(m.room,{quiet:true}).catch(()=>{});return}
  if(m.type==='workspace'){emit('workspace',m);return}
  if(m.type==='reply_delta'){
   const room=(m.api_session||'').replace('emoi-','');if(!['gpt','claude','group'].includes(room))return;
   const key=m.stream_id;const d=drafts.get(key)||{id:'stream-'+key,role:m.agent_id||room,text:'',kind:'stream',meta:{api_session:m.api_session},time:'正在回复…'};
   d.text+=m.text||'';drafts.set(key,d);emit('draft',{room,message:d});return;
  }
  if(m.from){const room=(m.meta?.api_session||'').replace('emoi-','');if(!['gpt','claude','group'].includes(room))return;
   if(m.meta?.stream_id){drafts.delete(m.meta.stream_id);emit('draft-remove',{room,id:'stream-'+m.meta.stream_id})}
   emit('message',{room,message:message(m)});
  }
 };
 clearInterval(poll);poll=setInterval(sync,12000);
}
async function connect(){
 if(!secret){emit('status',preview?'界面预览 · 示例内容，未连接模型':'尚未连接 · 可查看本机资料');return}
 const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(config.base+'\0'+secret));
 owner=Array.from(new Uint8Array(bytes)).map(n=>n.toString(16).padStart(2,'0')).join('');
 emit('connected',{});
 for(const room of ['gpt','claude','group']){const rows=await cached(room);if(rows.length)emit('room',{room,messages:rows,cached:true})}
 try{await request('/emoi/rooms')}catch(e){emit('status','服务器暂不可用 · 已显示本机缓存');throw e}realtime();
 await Promise.all(['gpt','claude','group'].map(room=>load(room).catch(e=>toast(e.message))));
 await memories();
}
async function memories(){const result=await request('/emoi/memories');emit('memories',result.memories.map(m=>({...m,date:m.updated_at.slice(0,10)})));return result.memories}
function disconnect(){stopSpeech();epoch++;stream?.close();clearInterval(poll);secret='';sessionStorage.removeItem('emoi-secret');localStorage.removeItem('emoi-secret');drafts.clear();for(const u of blobUrls.values())URL.revokeObjectURL(u);blobUrls.clear();emit('disconnected',{});emit('status','已断开连接')}
function pending(){try{return JSON.parse(localStorage.getItem('emoi-outbox-'+owner)||'[]')}catch{return []}}
function keepPending(m){const rows=pending().filter(x=>x.nonce!==m.nonce);rows.push({...m,status:'failed',time:'待核对发送状态'});localStorage.setItem('emoi-outbox-'+owner,JSON.stringify(rows))}
function clearPending(nonce){localStorage.setItem('emoi-outbox-'+owner,JSON.stringify(pending().filter(x=>x.nonce!==nonce)))}
async function media(att){
 const path=String(att.url||'');if(!/^\/[\w/-]*uploads\/[^/]+$/.test(path)||/[?#]/.test(path))throw new Error('附件来源无效');
 if(blobUrls.has(path))return blobUrls.get(path);
 const file=await request('/uploads/'+encodeURIComponent(path.split('/').pop()),{blob:true});const blob=att.kind==='voice'&&att.mime?file.slice(0,file.size,att.mime):file;
 const u=URL.createObjectURL(blob);blobUrls.set(path,u);return u;
}
function stopSpeech(){speechEpoch++;speechController?.abort();speechController=null;const audio=$('#speechAudio');audio.pause();audio.removeAttribute('src');audio.load();if(speechUrl)URL.revokeObjectURL(speechUrl);speechUrl=null;$('#speechPlayback').hidden=true;$('#speechAudio').hidden=true;window.EmoiRelay.audio=null}
async function tts(text){
 if(preview)throw new Error('界面预览不能合成语音，请连接正式服务器');
 if(window.EmoiRelay.audio||speechController){stopSpeech();return}
 if(text.length>900)throw new Error('单次朗读最多 900 字符，请分段朗读');
 const ticket=++speechEpoch,audio=$('#speechAudio');speechController=new AbortController();$('#speechPlayback').hidden=false;$('#speechStatus').textContent='正在合成朗读…';audio.hidden=true;
 try{const blob=await request('/app/tts',{method:'POST',body:JSON.stringify({text}),blob:true,timeout:60000,signal:speechController.signal});if(ticket!==speechEpoch)return;speechController=null;
 speechUrl=URL.createObjectURL(blob);audio.src=speechUrl;audio.hidden=false;window.EmoiRelay.audio=audio;$('#speechStatus').textContent='消息朗读';
 audio.onended=()=>{if(ticket===speechEpoch)stopSpeech()};audio.onerror=()=>{if(ticket===speechEpoch){stopSpeech();toast('音频未能播放，请重新点击朗读')}};
 try{await audio.play()}catch{if(ticket===speechEpoch)$('#speechStatus').textContent='音频已就绪，请点播放'}
 }catch(e){if(ticket===speechEpoch){stopSpeech();throw e}}
}
function paintSpeech(config){speechVersion=config.version;const f=$('#speechForm');f.elements.provider.value=config.provider;for(const [name,p]of Object.entries(config.providers))for(const key of ['key','voice_id','model','base_url','group_id']){const input=f.elements[name+'_'+key];if(!input)continue;if(key==='key'){input.value='';input.placeholder=p.key_set?'已保存；留空保持':'API Key'}else input.value=p[key]||''}speechProvider();$('#speechConfigStatus').textContent=Object.entries(config.providers).map(([n,p])=>(n==='minimax'?'MiniMax':'ElevenLabs')+' · '+(p.ready?'已配置，尚需实际试听':'待填写密钥与音色')).join(' / ')}
function speechProvider(){const name=$('#speechForm').elements.provider.value;document.querySelectorAll('[data-speech-provider]').forEach(e=>e.hidden=e.dataset.speechProvider!==name)}
async function speechSettings(){if(!preview&&secret)paintSpeech(await request('/emoi/speech'))}
async function notify(){
 if(preview)throw new Error('界面预览不申请通知权限；请在正式应用中订阅');
 if(!('Notification'in window)||!('serviceWorker'in navigator)||!('PushManager'in window))throw new Error('当前环境不支持通知，请在 iPhone 主屏幕应用中检查');
 if(Notification.permission!=='granted'&&await Notification.requestPermission()!=='granted')throw new Error('通知权限尚未开启');
 const reg=await navigator.serviceWorker.ready;
 const result=await request('/app/vapid_public');const key=result.public_key||result.key;
 if(!key)throw new Error('服务器尚未配置通知密钥');
 const str=key.replace(/-/g,'+').replace(/_/g,'/'),bytes=Uint8Array.from(atob(str+'='.repeat((4-str.length%4)%4)),c=>c.charCodeAt(0));
 const sub=await reg.pushManager.getSubscription()||await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes});
 await json('/app/subscribe','POST',sub.toJSON());toast('消息通知已订阅，锁屏送达仍需实机检查');
}

function agentMode(name){const f=$('#agent-'+name),mode=f.elements.connection_mode.value,api=mode==='api';document.querySelector('[data-api-for="'+name+'"]').hidden=!api;document.querySelector('[data-sub-for="'+name+'"]').hidden=api;for(const key of ['url','model','key','protocol'])f.elements[key].disabled=preview||!api;f.elements.url.required=api;f.elements.model.required=api}
function paintPlanModels(saved){const f=$('#agent-gpt'),select=f.elements.subscription_model,keep=saved===undefined?select.value:saved;select.replaceChildren();const first=document.createElement('option');first.value='';first.textContent='请选择已授权账户的可用模型';select.append(first);for(const model of planModels){const o=document.createElement('option');o.value=model.id;o.textContent=model.name;select.append(o)}if(keep&&!planModels.some(m=>m.id===keep)){const o=document.createElement('option');o.value=keep;o.textContent=keep+'（已保存，待刷新验证）';select.append(o)}select.value=keep||''}
async function loadPlanModels(){if(preview){toast('预览不读取真实账户模型');return}const result=await request('/app/loop/subscriptions/chatgpt/models');planModels=result.models;paintPlanModels();toast('已读取账户可用模型；请选择后保存配置')}
async function refreshPlanStatus(){if(preview){$('#planConnectionStatus').textContent='界面预览 · 未连接真实订阅。这里可以查看连接步骤，不能提交登录或授权文件。';return}if(!secret){$('#planConnectionStatus').textContent='请先连接自己的 Émoi 服务器。';return}const result=await request('/app/loop/subscriptions');planState=result.chatgpt;const picker=$('#planAccount');picker.replaceChildren();const blank=document.createElement('option');blank.value='';blank.textContent='连接新账户';picker.append(blank);for(const account of planState.accounts){const o=document.createElement('option');o.value=account.id;o.textContent=account.label+(account.needs_login?' · 需重新登录':account.sharing?' · 已授权套餐':' · 未授权套餐');picker.append(o)}picker.value=planState.active||'';const current=planState.accounts.find(x=>x.id===planState.active);$('#planConnectionStatus').textContent=(current?(current.sharing?'已授权使用套餐，实际模型请求仍需测试。':'此账户需要重新登录或授权套餐使用。'):'尚未连接 ChatGPT 订阅。')+(planState.last_attempt?.message?'\n'+planState.last_attempt.message:'');$('#claudePlanStatus').textContent=result.claude.message;$('#planSignOut').disabled=!current||current.needs_login;if(planState.last_attempt?.state&&planState.last_attempt.state!=='pending'){clearInterval(planPoll);planPoll=null;$('#planAuthorize').hidden=true;$('#planAuthorize').removeAttribute('href')}}
function openPlan(){if(!$('#planDialog').open)$('#planDialog').showModal();const local=['127.0.0.1','localhost'].includes(location.hostname);$('#planContinue').disabled=preview||!secret||!local;for(const id of ['planRefresh','planDownloadHelper','planImport','planAccount','planSignOut'])$('#'+id).disabled=preview||!secret;refreshPlanStatus().catch(e=>$('#planConnectionStatus').textContent=e.message)}
function wirePlan(){for(const name of ['gpt','claude']){$('#agent-'+name).elements.connection_mode.onchange=()=>agentMode(name);agentMode(name)}document.querySelectorAll('[data-plan-open]').forEach(b=>b.onclick=openPlan);$('#refreshPlanModels').onclick=()=>loadPlanModels().catch(e=>toast(e.message));$('#planRefresh').onclick=()=>refreshPlanStatus().catch(e=>toast(e.message));$('#planAccount').onchange=async e=>{if(!e.target.value)return;try{await json('/app/loop/subscriptions/chatgpt/select','POST',{account_id:e.target.value});planModels=[];paintPlanModels('');await refreshPlanStatus();await loadPlanModels()}catch(err){toast(err.message)}};
 $('#planContinue').onclick=async()=>{if(preview||!secret||!['127.0.0.1','localhost'].includes(location.hostname)){toast('请在运行服务的电脑上通过本地地址登录，远程服务器请使用连接助手');return}try{const r=await json('/app/loop/subscriptions/chatgpt/start','POST',{account_id:$('#planAccount').value||null});const a=$('#planAuthorize');a.href=r.authorization_url;a.hidden=false;$('#planConnectionStatus').textContent='登录监听已准备，请点“前往 OpenAI 官方登录页”。完成后回来刷新状态。';clearInterval(planPoll);planPoll=setInterval(()=>{if(!$('#planDialog').open){clearInterval(planPoll);planPoll=null;return}refreshPlanStatus().catch(()=>{})},3000)}catch(e){toast(e.message)}};
 $('#planDialog').addEventListener('close',()=>{clearInterval(planPoll);planPoll=null;$('#planAuthorize').hidden=true;$('#planAuthorize').removeAttribute('href')});
 $('#planDownloadHelper').onclick=async()=>{try{const blob=await request('/emoi/chatgpt-helper',{blob:true}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='Emoi-ChatGPT-Login-Helper.zip';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){toast(e.message)}};
 $('#planImport').onchange=async e=>{const file=e.target.files[0];e.target.value='';if(!file||preview)return;if(!secret){toast('请先连接自己的服务器');return}if(file.size>100000){toast('订阅连接文件过大');return}if(!confirm('此文件含订阅授权，将导入当前连接的私人 Émoi 服务器。确认这是你自己的服务器？'))return;try{await request('/app/loop/subscriptions/chatgpt/import',{method:'POST',body:await file.text()});await refreshPlanStatus();await loadPlanModels();toast('订阅连接已导入，请选择模型并保存')}catch(err){toast(err.message)}};
 $('#planSignOut').onclick=async()=>{const account=$('#planAccount').value;if(!account||!confirm('退出此订阅连接？再次使用需要重新授权。'))return;try{const r=await json('/app/loop/subscriptions/chatgpt/signout','POST',{account_id:account});planModels=[];paintPlanModels('');await refreshPlanStatus();toast(r.message)}catch(e){toast(e.message)}};
}

async function settings(){
 emit('settings-open',{});
 const dialog=$('#connectionDialog');$('#relayBase').value=config.base;$('#relaySecret').value='';$('#rememberConnection').checked=!!config.remember;if(!dialog.open)dialog.showModal();
 void window.EmoiModelConnections?.open();
 void window.EmoiContactMedia?.open();
 if(preview){$('#settingsStatus').textContent='当前为私人界面预览。模型、通知、MiniMax / ElevenLabs 朗读和 MCP 需部署正式服务后连接；请勿在这里填写密钥。生活页的本机保存可以实际使用。';document.querySelectorAll('#connectionForm input,#connectionForm button,#agent-gpt input,#agent-gpt textarea,#agent-gpt button:not([data-plan-open]),#agent-claude input,#agent-claude textarea,#agent-claude button:not([data-plan-open]),#mcpForm input,#mcpForm button,#contextForm input,#contextForm select,#contextForm button,#speechForm input,#speechForm button').forEach(e=>e.disabled=true);return}
 if(!secret)return;
 try{await speechSettings()}catch(e){$('#speechConfigStatus').textContent=e.message}
 try{const {agents}=await request('/app/loop/agents');for(const name of ['gpt','claude']){
 const f=$('#agent-'+name);for(const key of ['url','model','persona','protocol'])f.elements[key].value=agents[name][key]||'';f.elements.connection_mode.value=agents[name].connection_mode||'api';if(name==='gpt')paintPlanModels(agents[name].subscription_model||'');agentMode(name);f.elements.key.placeholder=agents[name].key_set?'已保存；留空保持':'API Key';f.elements.key.value='';
 }emit('agents',agents);const cfg=await request('/app/loop/config');const f=$('#contextForm');for(const key of ['history_n','history_images','max_tool_steps','vision'])if(cfg[key]!==undefined)f.elements[key].value=cfg[key];await toolStatus()}catch(e){$('#settingsStatus').textContent=e.message}
}
async function toolStatus(){const r=await request('/app/loop/mcp');$('#toolStatus').textContent=r.available?'MCP 客户端已安装':'MCP 客户端未安装';const list=$('#mcpServerList');list.replaceChildren();for(const server of r.servers||[]){const row=document.createElement('div');row.className='mcp-item';const text=document.createElement('span');text.textContent=server.name;const status=document.createElement('small');status.textContent=server.status+' · '+(server.tools?.length||0)+' 个工具';text.append(status);row.append(text);for(const [label,action]of [['重连',()=>json('/app/loop/mcp/'+encodeURIComponent(server.name)+'/reconnect','POST',{})],['移除',()=>request('/app/loop/mcp/'+encodeURIComponent(server.name),{method:'DELETE'})]]){const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=async()=>{try{await action();await toolStatus()}catch(e){toast(e.message)}};row.append(b)}list.append(row)}}
async function workspace(){try{const result=await request('/emoi/workspace');cache('workspace',result.items,2000);return result.items}catch(e){const rows=await cached('workspace');if(rows.length)return rows;throw e}}
function wire(){
 wirePlan();
 $('#speechStop').onclick=stopSpeech;$('#speechForm').elements.provider.onchange=speechProvider;
 $('#speechForm').onsubmit=async e=>{e.preventDefault();if(!secret){toast('请先连接自己的服务器');return}const f=e.target,name=f.elements.provider.value,values={};for(const key of ['key','voice_id','model','base_url','group_id']){const input=f.elements[name+'_'+key];if(input)values[key]=input.value}try{const config=await json('/emoi/speech','PATCH',{provider:name,version:speechVersion,providers:{[name]:values}});paintSpeech(config);toast('朗读设置已保存到服务器')}catch(err){toast(err.message)}};
 $('#speechTest').onclick=async()=>{if(preview){toast('此处仅预览朗读设置，不会提交语音请求');return}if(!secret){toast('请先连接自己的服务器');return}try{await tts('你好，这是 Émoi 的朗读测试。');if(window.EmoiRelay.audio){$('#settingsStatus').textContent='试听音频已就绪；如未自动播放，请关闭设置后点播放器。'}}catch(err){toast(err.message)}};

 document.querySelectorAll('[data-settings]').forEach(b=>b.onclick=settings);
 $('#closeConnection').onclick=()=>$('#connectionDialog').close();
 $('#connectionForm').onsubmit=async e=>{e.preventDefault();const raw=$('#relayBase').value.trim().replace(/\/$/,'');
 if(!raw.startsWith('/')&&!/^https:\/\//.test(raw)&&!/^http:\/\/(127\.0\.0\.1|localhost)(:|\/)/.test(raw)){toast('请使用同站路径或 HTTPS 地址');return}
 config={base:raw||'/relay',remember:$('#rememberConnection').checked};secret=$('#relaySecret').value.trim()||secret;
 localStorage.setItem('emoi-connection',JSON.stringify(config));sessionStorage.setItem('emoi-secret',secret);
 if(config.remember)localStorage.setItem('emoi-secret',secret);else localStorage.removeItem('emoi-secret');epoch++;
 try{await connect();$('#relaySecret').value='';$('#settingsStatus').textContent='连接成功';await settings()}catch(e){$('#settingsStatus').textContent=e.message}
 };
 $('#disconnectButton').onclick=()=>{disconnect();$('#connectionDialog').close()};
 for(const name of ['gpt','claude']){
 $('#agent-'+name).onsubmit=async e=>{e.preventDefault();const f=e.target,body={agent:name,connection_mode:f.elements.connection_mode.value,persona:f.elements.persona.value};if(body.connection_mode==='api')for(const key of ['url','model','key','protocol'])body[key]=f.elements[key].value;else if(name==='gpt')body.subscription_model=f.elements.subscription_model.value;
 try{const result=await json('/app/loop/agents','POST',body);f.elements.key.value='';emit('agents',result.agents);toast(name.toUpperCase()+' 连接配置已保存；订阅不会自动切到 API')}catch(e){toast(e.message)}};
 $('#test-'+name).onclick=async()=>{try{$('#settingsStatus').textContent='正在测试…';await json('/app/loop/agents/test','POST',{agent:name});$('#settingsStatus').textContent=name.toUpperCase()+' 测试通过'}catch(e){$('#settingsStatus').textContent=e.message}};
 }
 $('#mcpForm').onsubmit=async e=>{e.preventDefault();const f=e.target;try{const auth=f.elements.authorization.value.trim();await json('/app/loop/mcp','POST',{name:f.elements.serverName.value,transport:'http',url:f.elements.url.value,headers:auth?{Authorization:auth}:{},enabled:true});f.elements.authorization.value='';await toolStatus();toast('工具服务器已保存')}catch(e){toast(e.message)}};
 $('#notificationButton').onclick=()=>notify().catch(e=>toast(e.message));
 $('#pushTestButton').onclick=()=>json('/app/push_test','POST',{}).then(()=>toast('已发起通知测试，请检查实际送达')).catch(e=>toast(e.message));
 $('#exportDeviceButton').onclick=async event=>{
  const button=event.currentTarget;button.disabled=true;toast('正在打包本机数据…');
  try{
   const data=await window.EmoiDeviceBackup.snapshot();
   const url=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));
   const link=document.createElement('a');link.href=url;link.download='Emoi-device-'+new Date().toISOString().slice(0,10)+'.json';link.click();
   setTimeout(()=>URL.revokeObjectURL(url),60000);
  }catch(error){toast('本机备份失败：'+error.message)}
  finally{button.disabled=false}
 };
 $('#exportButton').onclick=async()=>{try{const data=secret?await request('/emoi/export'):{format:'emoi-local-v04',data:window.EmoiApp.snapshot()};const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='Emoi-backup-'+new Date().toISOString().slice(0,10)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}catch(e){toast(e.message)}};
 $('#importFile').onchange=async e=>{const file=e.target.files[0];e.target.value='';if(!file)return;
 try{const body=JSON.parse(await file.text());
 if(body.format==='emoi-device-v1'){
  if(!confirm('本机备份将覆盖同名设置和记录。建议在新设备恢复，或先导出当前设备。继续？'))return;
  await window.EmoiDeviceBackup.restore(body);location.reload();return;
 }
 if(file.size>20*1024*1024)throw Error('旧版备份最多 20 MB');
 if(!confirm('导入会追加聊天与记忆，不覆盖现有数据。示例记忆会跳过。继续？'))return;
 if(secret){const r=await json('/emoi/import','POST',body);toast(r.duplicate?'这份备份已导入':`已导入 ${r.messages} 条消息、${r.memories} 条记忆`);await connect()}else await window.EmoiApp.importData(body);
 }catch(e){toast('导入失败：'+e.message)}};
 window.addEventListener('online',()=>{if(secret)realtime();sync()});document.addEventListener('visibilitychange',()=>{if(document.hidden){stream?.close();stream=null}else{if(secret)realtime();sync()}});
 navigator.serviceWorker?.addEventListener('message',e=>{if(e.data?.type==='backfill')sync()});
 if(!preview&&'serviceWorker'in navigator)navigator.serviceWorker.register('./sw.js').catch(()=>toast('离线缓存暂不可用，在线聊天不受影响'));
}
window.EmoiRelay={get enabled(){return !!secret},get base(){return config.base},request,json,replyEvents,load,memories,media,tts,notify,settings,connect,wire,pending,keepPending,clearPending,workspace,
 cinemaClient(){return CinemaBridge.createClient({base:new URL(config.base,location.href).href.replace(/\/$/,'')+'/emoi/cinema',token:secret})},
 async cinemaResourceUrl(path){
  const match=String(path||'').match(/^\/api\/(media\/[a-f0-9]{24}\/(?:stream|subtitles\/[A-Za-z0-9_-]+))$/);
  if(!secret||!match)throw Error('影院资源地址不正确');
  const ticket=await json('/emoi/cinema/resource-tickets','POST',{path:match[1]});
  return new URL(ticket.url,new URL(config.base,location.href).origin).href;
 },
 select(room){activeRoom=room;if(secret)load(room).catch(e=>toast(e.message))},
 send(room,text,attachments,nonce){return json(`/emoi/rooms/${room}/send`,'POST',{text,attachments,nonce})},
 async upload(file,onProgress){
  const path='/app/upload?name='+encodeURIComponent(file.name);
  const type=file.type||'application/octet-stream';
  if(!onProgress)return request(path,{method:'POST',body:file,headers:{'Content-Type':type}});
  if(preview||!secret)throw new Error('请先连接 Émoi 服务器');
  return new Promise((resolve,reject)=>{
   const xhr=new XMLHttpRequest();
   xhr.open('POST',apiUrl(path));xhr.timeout=120000;xhr.responseType='json';
   xhr.setRequestHeader('Authorization','Bearer '+secret);
   xhr.setRequestHeader('Content-Type',type);
   xhr.upload.onprogress=event=>{if(event.lengthComputable)onProgress(event.loaded/event.total)};
   xhr.onload=()=>{
    if(xhr.status>=200&&xhr.status<300&&typeof xhr.response?.url==='string')resolve(xhr.response);
    else reject(new Error(typeof xhr.response?.detail==='string'?xhr.response.detail:'上传失败 HTTP '+xhr.status));
   };
   xhr.ontimeout=()=>reject(new Error('上传超时'));
   xhr.onerror=()=>reject(new Error('上传连接中断'));
   xhr.send(file);
  });
 },
 stop(id){return json('/emoi/runs/'+encodeURIComponent(id)+'/stop','POST',{})}
};
})();
