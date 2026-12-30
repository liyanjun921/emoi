/* Second entrance into the same runtime. Local-only cinema remains a separate, explicit mode. */
(()=>{'use strict';
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n},button=(text,fn)=>{const b=el('button',text,'soft');b.type='button';b.onclick=fn;return b};
function mount(host){
 const panel=el('section',undefined,'glass shared-cinema'),heading=el('h2','连接共享影院'),form=el('form'),address=el('input'),token=el('input'),connect=el('button','连接共享影院','primary'),disconnect=button('断开连接',()=>stop()),status=el('p','请在 Émoi 影院的「与同帧共享」中创建 24 小时连接，复制令牌到这里。'),content=el('div');
 address.readOnly=true;address.hidden=true;address.type='url';address.placeholder='https://Émoi域名/relay/emoi/cinema';address.setAttribute('aria-label','Émoi 影院地址');address.value='https://emoi-129-226-199-192.sslip.io/relay/emoi/cinema';token.type='password';token.autocomplete='off';token.placeholder='粘贴 Émoi 签发的同帧访问令牌';token.setAttribute('aria-label','同帧访问令牌');connect.type='submit';form.append(address,token,connect,disconnect);panel.append(heading,form,status,content);host.querySelector('.layout')?.before(panel);if(!panel.isConnected)host.append(panel);
 let follower=null,client=null,room=null,items=[],rooms=[],picked=null,player=null,video=null,notebook=null,unsubscribe=null,busy=false,rerun=false,generation=0,messageCursor=0,messages=new Map(),messageList=null,roomLabel=null,roomSelect=null,sendForm=null,danmaku=null,showDanmaku=true,pendingMessage=null;
 const legacy=[...host.querySelectorAll('.layout,.bottom-row,#helpButton')];
 function localMode(active){host.classList.toggle('connected',active);disconnect.hidden=!active;connect.hidden=token.hidden=active;globalThis.TongframeSharedActive=active;for(const node of legacy)node.hidden=active;if(active)document.getElementById('video')?.pause()}
 function stop(message='已断开共享影院。令牌已从当前会话清除。'){generation++;unsubscribe?.();unsubscribe=null;player?.dispose();player=null;notebook?.dispose();notebook=null;client?.close();client=null;room=null;video=null;picked=null;content.replaceChildren();sessionStorage.removeItem('cinema-shared-token');token.value='';status.textContent=message;localMode(false)}
 async function refresh(){if(!client||client.closed)return;if(busy){rerun=true;return}busy=true;const current=generation;
  try{const [library,sessions]=await Promise.all([client.request('/api/media'),client.request('/api/rooms')]);if(current!==generation)return;items=library.items;rooms=sessions.rooms;
   const prev=room,selected=room&&rooms.find(r=>r.id===room.id);room=room?.status==='ended'?selected||null:sessions.activeRoom||selected||null;const item=items.find(i=>i.id===(room?.mediaId||picked?.id))||items[0]||null;
   if(!video||item?.id!==picked?.id||prev?.id!==room?.id||prev?.status!==room?.status){picked=item;draw()}else paintRoom();
   if(room){const result=await client.request('/api/rooms/'+room.id+'/messages?sinceMessageId='+messageCursor);if(current!==generation)return;room=result.room;const initial=messageCursor===0;for(const message of result.messages){if(!messages.has(message.id)&&!initial&&showDanmaku&&danmaku){const text=el('span',message.senderName+'：'+message.content);text.style.top=(8+Math.random()*60)+'%';danmaku.append(text);text.onanimationend=()=>text.remove()}messages.set(message.id,message)}messageCursor=result.nextMessageId;paintMessages();paintRoom();await notebook?.refresh()}
  }catch(error){if(current===generation)status.textContent='共享影院暂不可用：'+error.message}
  finally{busy=false;if(rerun){rerun=false;void refresh()}}
 }
 async function followStatus(){
  if(!client||!room||room.status!=='active'||!follower)return;
  const node=follower;
  try{const r=await client.request('/following');node.textContent=!r.enabled?'自动共看未开启':r.room===room?.id?'自动共看 · '+r.following+' · 已接话 '+r.replies+' 次':'自动共看 · 正在加入房间'}catch{node.textContent='共看状态暂不可用'}
 }
 const followTimer=setInterval(followStatus,10000);
 function paintRoom(){if(roomLabel)roomLabel.textContent=room?(room.status==='active'?'共看中 · ':'只读存档 · ')+room.mediaTitle+' · 共享播放头 '+Math.round(room.lastPositionMs/1000)+' 秒':'选择共享片库影片后开启房间';if(sendForm)for(const input of sendForm.elements)input.disabled=room?.status!=='active';if(roomSelect){roomSelect.replaceChildren(el('option','选择观影房间'));for(const entry of rooms){const option=el('option',(entry.status==='ended'?'已存档 · ':'进行中 · ')+entry.mediaTitle);option.value=entry.id;option.selected=entry.id===room?.id;roomSelect.append(option)}}}
 function paintMessages(){if(!messageList)return;messageList.replaceChildren();for(const message of [...messages.values()].sort((a,b)=>a.id-b.id)){const row=el('p',undefined,'cinema-message');row.append(el('small',message.senderName+' · '+Math.round(message.mediaTimeMs/1000)+' 秒'),el('span',message.content));messageList.append(row)}messageList.scrollTop=messageList.scrollHeight}
 function draw(){player?.dispose();notebook?.dispose();notebook=null;content.replaceChildren();messages=new Map();messageCursor=0;messageList=null;video=null;roomLabel=el('p');roomSelect=el('select');roomSelect.setAttribute('aria-label','共享观影房间');roomSelect.onchange=()=>{room=rooms.find(r=>r.id===roomSelect.value)||null;picked=items.find(i=>i.id===room?.mediaId)||picked;draw();void refresh()};follower=el('p');content.append(roomLabel,roomSelect,follower);void followStatus();
  const library=el('div',undefined,'shared-library');for(const item of items)library.append(button(item.title,()=>{if(room?.status==='active'&&room.mediaId!==item.id){status.textContent='请先结束当前房间再换片';return}picked=item;room=null;draw()}));content.append(el('h3','共享片库 · '+items.length),library);if(!items.length)content.append(el('p','共享片库还没有影片。本机影片需明确导入后才会出现在这里。'));
  const input=el('input');input.type='file';input.accept='video/*,.mkv';input.hidden=true;input.onchange=async()=>{const file=input.files?.[0];input.value='';if(!file||!confirm('将 '+file.name+' 上传到 Émoi 的共享片库？'))return;try{await upload(file);await refresh()}catch(error){status.textContent=error.message}};content.append(button('导入共享片库',()=>input.click()),input,button('刷新共享数据',()=>refresh()));
  if(picked){const stage=el('div',undefined,'stage');video=el('video');video.controls=true;player=CinemaBridge.attachPlayer(video,picked,client,{onError:error=>status.textContent=error.message});danmaku=el('div',undefined,'danmaku');stage.append(video,danmaku);content.append(el('h3',picked.title),stage);
   const cc=el('select');cc.setAttribute('aria-label','共享影片字幕');cc.append(el('option','字幕关闭'));for(const track of picked.subtitleTracks||[]){const option=el('option',track.label||track.language||track.id);option.value=track.id;cc.append(option)}cc.onchange=()=>player.subtitle(cc.selectedIndex?cc.value:'').catch(error=>status.textContent=error.message);content.append(cc,button('弹幕开关',()=>{showDanmaku=!showDanmaku;danmaku.hidden=!showDanmaku}),button('恢复播放地址',()=>player.renew().catch(error=>status.textContent=error.message)));
   const screen=video,session=room?.id,notice=el('p',room?.status==='active'?'播放时自动同步进度。另一端更新后可跟随其进度。':'开启共享房间后自动跟片。');
   content.append(notice);
   let base=room,last=0,blocked=false,sending=false,again=false;
   async function sync(){
    if(video!==screen||!session||session!==room?.id||room.status!=='active'||blocked)return;
    if(sending){again=true;return}
    sending=true;last=Date.now();
    const expectedPlayback=Object.fromEntries(['lastPositionMs','playbackState','seekVersion'].map(k=>[k,base[k]]));
    try{
     const r=await client.request('/api/rooms/'+session+'/playback',{method:'POST',body:{mediaTimeMs:Math.round(screen.currentTime*1000),playbackState:screen.paused?'paused':'playing',expectedPlayback}});
     if(video===screen&&session===room?.id){base=room=r.room;paintRoom();notice.textContent='已同步至 Émoi · '+Math.round(room.lastPositionMs/1000)+' 秒'}
    }catch(error){
     if(error.status===409){blocked=true;screen.pause();notice.textContent='另一端已更新进度，点「跟随另一端」继续。';await refresh()}
     else notice.textContent='同步中断，稍后重试。'+error.message;
    }finally{sending=false;if(again){again=false;void sync()}}
   }
   if(room?.status==='active'){
    for(const event of ['play','pause','seeked'])screen.addEventListener(event,()=>{if(event!=='seeked'||last||!screen.paused)void sync()});
    screen.addEventListener('timeupdate',()=>{if(!screen.paused&&Date.now()-last>4500)void sync()});
    content.append(button('跟随另一端',async()=>{await refresh();if(video!==screen||room?.id!==session)return;base=room;screen.currentTime=room.lastPositionMs/1000;blocked=false;notice.textContent='已对齐，点击播放继续。'}));
   }
   video.addEventListener('loadedmetadata',()=>{if(room?.lastPositionMs)video.currentTime=Math.min(room.lastPositionMs/1000,video.duration||Infinity)},{once:true});
   if(room?.status!=='active')content.append(button('开启共享房间',async()=>{if(!picked)return;try{room=(await client.request('/api/rooms/open',{method:'POST',body:{mediaId:picked.id}})).room;draw();await refresh()}catch(error){status.textContent=error.message}}));
  }
  if(room){if(room.status==='active')content.append(button('结束并存档',async()=>{if(!confirm('结束这个共享房间？两端均会进入只读。'))return;try{await client.request('/api/rooms/'+room.id+'/end',{method:'POST',body:{mediaTimeMs:Math.round(video.currentTime*1000)}});await refresh()}catch(error){status.textContent=error.message}}));
   messageList=el('div',undefined,'shared-messages');sendForm=el('form');const name=el('input'),text=el('textarea'),send=el('button','发送留言');name.placeholder='名字';name.value='我';name.setAttribute('aria-label','观影名字');text.placeholder='这一幕想说的话';text.maxLength=800;text.setAttribute('aria-label','共享观影消息');send.type='submit';sendForm.append(name,text,send);sendForm.onsubmit=async event=>{event.preventDefault();if(!text.value.trim()||room?.status!=='active')return;const content=text.value.trim();if(!pendingMessage||pendingMessage.content!==content||pendingMessage.roomId!==room.id)pendingMessage={nonce:crypto.randomUUID(),content,roomId:room.id};send.disabled=true;try{await client.request('/api/rooms/'+room.id+'/messages',{method:'POST',body:{senderName:name.value||'我',senderKind:'user',content,mediaTimeMs:Math.round(video.currentTime*1000),nonce:pendingMessage.nonce}});text.value='';pendingMessage=null;await refresh()}catch(error){status.textContent='发送未完成，草稿保留：'+error.message}finally{send.disabled=room?.status!=='active'}};content.append(el('h3','房间消息与 AI 留言'),messageList,sendForm);notebook=CinemaNotebook.mount(content,client,()=>room,error=>status.textContent=error.message);
   const data=el('details'),summary=el('summary','成员、AI 观影与分镜资料'),output=el('pre');data.append(summary,output);data.ontoggle=async()=>{if(!data.open)return;try{const [participants,profiles,guests,activity,observations]=await Promise.all([client.request('/api/participants/viewer'),client.request('/api/participants/ai-profiles'),client.request('/guests'),client.request('/api/ai/activity'),client.request('/api/rooms/'+room.id+'/observations')]);output.textContent=JSON.stringify({room,participants,profiles,guests,activity,observations,aiPackage:picked?.aiPackage},null,2)}catch(error){output.textContent=error.message}};content.append(data)
  }
  paintRoom();
 }
 async function upload(file){const id=crypto.randomUUID();let offset=0;while(offset<file.size){const part=file.slice(offset,offset+4*1024*1024);const response=await fetch(address.value.replace(/\/$/,'')+'/uploads/'+id,{method:'PUT',headers:{Authorization:'Bearer '+sessionStorage.getItem('cinema-shared-token'),'x-cinema-name':encodeURIComponent(file.name),'x-cinema-size':String(file.size),'x-cinema-offset':String(offset)},body:part,credentials:'omit',referrerPolicy:'no-referrer'});const data=await response.json();if(!response.ok)throw Error(data.detail||'导入失败');offset=data.received;status.textContent='正在导入共享片库 · '+Math.round(offset/file.size*100)+'%'}await client.request('/uploads/'+id+'/finish',{method:'POST',body:{}});status.textContent='影片已导入共享片库'}
 form.onsubmit=async event=>{event.preventDefault();if(connect.disabled)return;const value=token.value.trim(),base=address.value.trim().replace(/\/$/,'');if(!/^[A-Za-z0-9_-]{43}$/.test(value)){status.textContent='请使用新签发的 24 小时影院令牌，切勿输入主密钥。';return;}stop('正在连接共享影院…');connect.disabled=true;const attempt=generation;let link;try{link=CinemaBridge.createClient({base,token:value,onUnauthorized:()=>{if(client===link)stop('影院令牌已过期或被撤销，请在 Émoi 重新签发。')}});client=link;const result=await link.request('/status');if(attempt!==generation||client!==link)return;if(!result.connected)throw Error('Émoi 可达，但影院运行时尚未启动');sessionStorage.setItem('cinema-shared-base',base);sessionStorage.setItem('cinema-shared-token',value);token.value='';localMode(true);status.textContent='已连接 Émoi';await refresh();if(attempt===generation&&client===link)unsubscribe=link.events(()=>refresh(),message=>{if(client===link)status.textContent=message})}catch(error){if(attempt===generation)stop('连接失败：'+error.message)}finally{connect.disabled=false}};
 window.addEventListener('pagehide',()=>{clearInterval(followTimer);unsubscribe?.();player?.dispose();client?.close()},{once:true});window.addEventListener('online',()=>refresh());
 localMode(false);const saved=sessionStorage.getItem('cinema-shared-token');if(saved){token.value=saved;form.requestSubmit()}
 return {stop};
}
globalThis.CinemaSharedUI={mount};
})();
