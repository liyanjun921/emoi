/* Émoi's cinema page; the pinned Open Watch Cinema service owns media and rooms. */
(()=>{'use strict';
const $=(q,r=document)=>r.querySelector(q),el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
const btn=(label,fn,cls='soft-button')=>{const n=el('button',cls,label);n.type='button';n.onclick=fn;return n};
let sharedClient=null,playerControl=null,sharedNotebook=null,stopEvents=null;
let ctx,root,epoch=0,poll=null,media=[],selected=null,room=null,rooms=[],guests=[],messages=[],video=null,lastPost=0,posting=Promise.resolve(),subtitleUrl=null,archiveSeen=new Set(),lastSeen=0;
let notebook=null,marksPane=null,pendingMark=null,mediaLoaded=false,recordsLoaded=false;
const api=(path,options)=>ctx.relay.request('/emoi/cinema'+path,options);
const post=(path,body)=>ctx.relay.json('/emoi/cinema'+path,'POST',body);
const clock=ms=>`${Math.floor(ms/60000).toString().padStart(2,'0')}:${Math.floor(ms/1000%60).toString().padStart(2,'0')}`;
const readyKey=m=>'emoi-cinema-ready-'+m.id+'-'+m.size+'-'+m.modifiedAt;
const progressKey=m=>m.size+':'+m.modifiedAt;
const ready=m=>localStorage.getItem(readyKey(m))==='yes';
const action=(promise)=>Promise.resolve().then(promise).catch(e=>ctx.toast(e.message));

function leave(){stopEvents?.();stopEvents=null;sharedNotebook?.dispose();sharedNotebook=null;playerControl?.dispose();playerControl=null;sharedClient?.close();sharedClient=null;epoch++;clearInterval(poll);poll=null;if(video){video.pause();video.removeAttribute('src');video.load();video=null}if(subtitleUrl){URL.revokeObjectURL(subtitleUrl);subtitleUrl=null}root=null;notebook=null;marksPane=null;pendingMark=null}

function render({host,toolbar,relay,toast}){leave();ctx={relay,toast};$('#pageAdd').hidden=true;toolbar.replaceChildren();root=el('div','cinema-page');host.append(root);$('#pageFoot').textContent='本机私人片库 · 观影资料按播放头解锁 · 已结束房间只读';
 media=[];mediaLoaded=recordsLoaded=false;notebook=movieNotebook(host);
 if(!relay.enabled){root.append(el('p','cinema-hint','先在设置中连接自己的 Émoi 服务器，才能打开私人片库与观影房间。'));return}
 const diary=notebook;void window.EmoiApp.loadWorkspaceRecords().then(()=>{
  if(notebook!==diary)return;
  recordsLoaded=true;
  diary.refresh();
  openPendingMark();
  if(video?.readyState>=1&&video.paused&&video.currentTime===0)video.onloadedmetadata?.();
 }).catch(error=>{if(notebook===diary)toast(error.message)});
 const current=epoch;root.append(el('p','cinema-hint','正在连接本机影院…'));action(async()=>{const status=await api('/status');if(current!==epoch)return;if(!status.connected){root.replaceChildren(el('p','cinema-hint','影院侧服务尚未启动。请使用包含 Node 24 与 FFmpeg 的 Émoi 运行端；影片保存在该运行端的私人持久目录。'));return}sharedClient=relay.cinemaClient();await refresh();if(current!==epoch)return;stopEvents=sharedClient.events(async event=>{if(!root)return;if(event.type==='room'||event.type==='reconnected'||event.type==='ready')await refresh();else if(!event.roomId||event.roomId===room?.id)await refreshRoom()})});
 const dialog=$('#workspaceDialog');
 dialog.addEventListener('close',()=>{if(!dialog.open)leave()},{once:true});
}

async function refresh(){const current=epoch;
 const beforeRoom=room?.id,beforeMedia=selected?.id,beforeStatus=room?.status,beforeLibrary=JSON.stringify(media);const [library,sessions,settings]=await Promise.all([api('/api/media'),api('/api/rooms'),api('/guests')]);if(current!==epoch)return;
 media=library.items;rooms=sessions.rooms;guests=settings.guests.filter(g=>g.room_id===sessions.activeRoom?.id).map(g=>g.agent);
 if(sessions.activeRoom)room=sessions.activeRoom;else if(room?.status==='active')room=null;
 selected=media.find(m=>m.id===(room?.mediaId||selected?.id))||media[0]||null;
 if(room?.status==='ended'&&room.mediaId!==selected?.id){room=null;messages=[];archiveSeen.clear();lastSeen=0}
 mediaLoaded=true;if(!video||beforeRoom!==room?.id||beforeMedia!==selected?.id||beforeStatus!==room?.status||beforeLibrary!==JSON.stringify(media))draw();notebook?.refresh();openPendingMark();
 if(room)await refreshRoom();
}

function drawPartner(host){
 clearInterval(poll);
 const panel=el('section','cinema-share'),head=el('div','cinema-share-head'),title=el('h3','','自动共看'),note=el('p','cinema-hint','正在读取共看状态…');
 const toggle=btn('设置',()=>action(async()=>{
  const now=await api('/partner');
  if(now.contact_id!==info?.contact_id||now.configured!==info?.configured)return update();
  if(now.configured&&!confirm('关闭共看会清除还没送达 OB 的观影记录。确定关闭？'))return;
  if(!now.configured&&!confirm('开启后，房间留言和已播放片段会交给'+now.name+'的模型，观影记录会写入专属 OB，可能消耗额度。'))return;
  await post('/partner',{enabled:!now.configured,contact_id:now.contact_id});await update();
 }));
 toggle.disabled=true;head.append(title,toggle);panel.append(head,note);host.append(panel);
 let info;
 async function update(){
  try{
   const r=await api('/partner');info=r;
   title.textContent=(r.name||'联系人')+' · 自动共看';
   toggle.disabled=!r.configured&&!r.contact_id;toggle.textContent=r.configured?'关闭共看':'开启共看';
   note.textContent=r.enabled?[r.following,clock(r.position),'已接话 '+r.replies+' 次',!r.archive?'OB 未授权':r.pending?'OB 待送达 '+r.pending+' 条':r.receipt?'OB 最近写入 '+new Date(r.receipt*1000).toLocaleString('zh-CN'):'等待首条观影记忆'].join(' · '):r.configured?'绑定或授权变化，已暂停。请确认联系人后重新开启。':'开启后，原版影院和同帧都会自动跟片，房间互动进入专属 OB。';
  }catch(e){note.textContent='共看状态暂不可用';toggle.disabled=true}
 }
 void update();poll=setInterval(update,8000);
}
function drawShare(host){
 const panel=el('section','cinema-share'),head=el('div','cinema-share-head'),note=el('p','cinema-hint','正在检查同帧…');
 const link=el('a','primary-button','打开同帧 ↗'),more=el('details'),summary=el('summary','','连接管理');
 link.href='https://emoi-tongframe.confidentcliff4096.chatgpt.site';link.target='_blank';link.rel='noopener noreferrer';
 head.append(el('h3','','ChatGPT · 同帧'),link);
 let state;
 const toggle=btn('暂停自动连接',()=>action(async()=>{
  if(!state)return;
  if(state.enabled&&!confirm('暂停后，两边账号都不能从同帧进入影院，Émoi 仍可使用。'))return;
  const result=await post('/site-link',{enabled:!state.enabled});paint(result);
 }),'quiet-button');
 function paint(data){
  state=data;toggle.hidden=!data.configured;
  toggle.textContent=data.enabled?'暂停自动连接':'恢复自动连接';
  note.textContent=data.enabled?'已自动连接 · 用授权的 ChatGPT 账号打开同帧即可共用片库、进度和手记。':data.configured?'已暂停同帧，Émoi 仍可独立播放。':'此服务器尚未绑定同帧。';
 }
 toggle.hidden=true;
 api('/site-link').then(paint).catch(()=>{note.textContent='暂时无法确认同帧状态。Émoi 仍可独立播放。'});
 const legacy=el('details'),status=el('p','cinema-hint',''),reveal=el('div','cinema-share-reveal'),list=el('div','cinema-share-tokens');
 legacy.append(el('summary','','旧版站点连接'),btn('为旧版站点签发临时连接',()=>action(()=>create('https://xlc-cinema-web.uzhem20.chatgpt.site')),'quiet-button'),status,reveal,list);
 more.append(summary,toggle,legacy);panel.append(head,note,more);host.append(panel);
 async function refresh(){
  const result=await api('/access-tokens');
  list.replaceChildren();
  const rows=result.tokens||[];
  if(!rows.length)list.append(el('p','cinema-hint','还没有签发过同帧访问令牌。'));
  for(const item of rows){
   const row=el('div','cinema-share-token'),meta=el('div','cinema-share-token-meta');
   meta.append(el('strong','',item.label||'影院客户端'));
   meta.append(el('small','',String(item.origin||'未绑定来源')+' · 到期 '+new Date(item.expiresAt).toLocaleString('zh-CN')+(item.revokedAt?' · 已撤销':'')));
   row.append(meta);
   if(!item.revokedAt&&new Date(item.expiresAt).getTime()>Date.now())row.append(btn('撤销',()=>action(async()=>{await api('/access-tokens/'+encodeURIComponent(item.id),{method:'DELETE'});await refresh();ctx.toast('同帧访问令牌已撤销')}),'quiet-button'));
   list.append(row);
  }
  status.textContent='已登记 '+rows.length+' 个连接令牌；明文只在创建时显示一次。';
 }
 async function create(origin){
  const issued=await post('/access-tokens',{
   label:'同帧',
   origin,
   scopes:['cinema:read','cinema:write'],
   ttl_seconds:86400
  });
  reveal.replaceChildren();
  reveal.append(el('strong','','请立即复制这枚令牌'));
  const input=el('input');input.type='text';input.readOnly=true;input.value=issued.token;input.autocomplete='off';input.spellcheck=false;
  const actions=el('div','cinema-share-actions');
  actions.append(btn('复制令牌',async()=>{try{await navigator.clipboard.writeText(issued.token);ctx.toast('已复制，请妥善保管')}catch{prompt('请复制这枚一次性令牌',issued.token)}}));
  actions.append(btn('隐藏明文',()=>reveal.replaceChildren(el('p','cinema-hint','令牌明文已隐藏；如未复制，需要撤销并重新签发。')),'quiet-button'));
  reveal.append(input,actions,el('p','cinema-hint','不要把令牌发到聊天记录或公开页面。若遗失，请撤销后重新创建。'));
  await refresh();
 }
 legacy.ontoggle=()=>{if(legacy.open)refresh().catch(e=>{status.textContent='旧版连接管理暂不可用：'+e.message})};
}
async function nativeCinema(){
 const relay=ctx.relay;
 const here=new URL(relay.base,location.href);
 if(here.origin!==location.origin||here.pathname.replace(/\/$/,'')!=='/relay')throw Error('请在自己的 HTTPS Émoi 正式站打开原版影院');
 const current=epoch;
 const session=await post('/native-session',{});
 if(current!==epoch||!root)return;
 if(session.path!=='/relay/emoi/cinema/native/')throw Error('影院地址无效');
 video?.pause();
 const dlg=el('dialog','ep-native'),bar=el('header'),frame=el('iframe');
 frame.title='Open Watch Cinema';frame.allow='fullscreen; autoplay; picture-in-picture';
 bar.append(btn('返回 Émoi',()=>dlg.close()),el('strong','','Open Watch Cinema'),btn('全屏',()=>action(()=>frame.requestFullscreen())));
 dlg.style.cssText='width:100vw;height:100dvh;border-radius:0;background:#101119';
 dlg.append(bar,frame);document.body.append(dlg);
 const close=()=>dlg.close();window.addEventListener('emoi-disconnected',close);
 dlg.onclose=()=>{
  window.removeEventListener('emoi-disconnected',close);dlg.remove();
  fetch(session.path+'_close',{method:'POST',headers:{'X-Emoi-Native':'1'},keepalive:true}).catch(()=>{});
  if(current===epoch&&root&&relay.enabled)action(refresh);
 };
 frame.src=session.path;dlg.showModal();
}
function draw(position){if(!root)return;marksPane=null;sharedNotebook?.dispose();sharedNotebook=null;playerControl?.dispose();playerControl=null;if(video){video.pause();video.removeAttribute('src');video.load();video=null}if(subtitleUrl){URL.revokeObjectURL(subtitleUrl);subtitleUrl=null}root.replaceChildren();const original=btn('打开原版影院 · 放映与换肤',()=>action(nativeCinema),'primary-button');original.style.cssText='width:100%;margin:0 0 12px';root.append(original);drawPartner(root);drawShare(root);const top=el('div','cinema-top'),intro=el('div','cinema-intro');intro.append(el('div','cinema-heading','把电影放进这一晚'),el('p','cinema-hint','选自己的影片，试播画面和声音，再打开房间。AI 只能收到已播放的片段。'));top.append(intro);
 const actions=el('div','cinema-actions'),input=el('input');input.type='file';input.accept='.mp4,.m4v,.webm,.mov,.mkv';input.hidden=true;input.onchange=()=>{const file=input.files?.[0];input.value='';if(file)action(()=>upload(file))};actions.append(btn('＋ 导入影片',()=>input.click()),btn('重新扫描',()=>action(refreshScan)));top.append(actions,input);root.append(top);
 const progress=el('p','cinema-progress');progress.id='cinemaProgress';root.append(progress);
 const layout=el('div','cinema-layout'),library=el('section','cinema-library'),screen=el('section','cinema-main');library.append(el('h3','','片库 · '+media.length));
 if(!media.length)library.append(el('p','cinema-hint','还没有影片。可以从这台设备导入，或把影片放进运行端的 cinema/media 文件夹后重新扫描。'));
 for(const item of media){const card=el('article','cinema-film'+(selected?.id===item.id?' selected':'')),pick=btn(item.title,()=>selectMedia(item),'cinema-film-title');card.append(pick,el('small','',`${item.extension.replace('.','').toUpperCase()} · ${(item.size/1048576).toFixed(1)} MB · ${ready(item)?'本浏览器已试播':'待试播'}`));
 const ai=item.aiPackage,info=ai?.status==='ready'?`AI 观影包 · ${ai.aiReadiness?.experienceMode||'已备好'}`:ai?.status==='error'?'AI 观影包准备失败':'AI 观影包未准备';card.append(el('small','',info));
 const tools=el('div','cinema-card-actions');tools.append(btn('准备 AI 观影',()=>action(()=>prepareAi(item))));const repair=el('select');for(const [v,t] of [['safe','稳妥兼容'],['audio','有画没声'],['video','有声没画'],['remux','无法载入']]){const o=el('option','',t);o.value=v;repair.append(o)}repair.setAttribute('aria-label','播放问题');tools.append(repair,btn('修复播放',()=>action(()=>preparePlayback(item,repair.value))),btn('删除',()=>action(()=>deleteMedia(item)),'quiet-button danger'));card.append(tools);library.append(card)}
 layout.append(library);if(selected)drawScreen(screen,position);else screen.append(el('p','cinema-hint','先导入一部影片。'));layout.append(screen);root.append(layout);
 if(rooms.some(r=>r.status==='ended')){const archive=el('section','cinema-archive');archive.append(el('h3','','往日场次'));for(const past of rooms.filter(r=>r.status==='ended').slice(0,20))archive.append(btn(past.mediaTitle+' · '+new Date(past.openedAt).toLocaleDateString('zh-CN'),()=>action(()=>openArchive(past))));root.append(archive)}
}

function selectMedia(item,position){
 if(room?.status==='active'&&room.mediaId!==item.id){ctx.toast('先结束正在看的房间');return false}
 if(room?.mediaId!==item.id){room=null;messages=[];lastSeen=0;archiveSeen.clear()}
 selected=item;draw(position);if(room)refreshRoom().catch(()=>{});return true;
}

function seek(player,ms){
 if(!Number.isInteger(ms)||ms<0)return;
 const target=Number.isFinite(player.duration)?Math.min(ms/1000,player.duration):ms/1000;
 player.currentTime=target;
}

function openPendingMark(){
 if(!pendingMark||!mediaLoaded||!recordsLoaded)return;
 const mark=pendingMark;pendingMark=null;
 const record=notebook?.byId(mark.entry_id);
 const item=record?.data.media_id===mark.media_id?media.find(film=>film.id===mark.media_id):null;
 if(!item||progressKey(item)!==mark.source_key){ctx.toast('找不到同一版本的影片。聊天里的片段笔记仍可查看。');return}
 if(room?.status==='active'){
  ctx.toast('观影房间正在进行。结束当前场次后，可以从聊天卡片打开原时间点。');
  return;
 }
 selectMedia(item,mark.at_ms);
 video?.scrollIntoView({block:'nearest'});
}

function exportCinemaNotes(record){
 const lines=[record.title,record.content,...(record.data.marks||[]).map(mark=>
  clock(mark.at_ms)+' · '+mark.title+(mark.note?'\n'+mark.note:''))];
 const url=URL.createObjectURL(new Blob([lines.filter(Boolean).join('\n\n')],{type:'text/plain;charset=utf-8'}));
 const link=el('a');link.href=url;link.download=record.title.replace(/[\\/:*?"<>|]/g,'_')+'-观影笔记.txt';
 document.body.append(link);link.click();link.remove();
 setTimeout(()=>URL.revokeObjectURL(url),30000);
}

function movieNotebook(host){
 const section=el('section','cinema-notebook'),form=el('form','cinema-entry-form');
 const title=el('input'),mediaPicker=el('select'),state=el('select'),rating=el('select'),date=el('input'),note=el('textarea');
 const names={planned:'想看',watching:'在看',finished:'看过'};
 title.required=true;title.maxLength=160;date.type='date';note.rows=3;note.maxLength=3000;
 state.append(...Object.entries(names).map(([id,label])=>new Option(label,id)));
 rating.append(new Option('未评分','0'),...[1,2,3,4,5].map(value=>new Option(value+' 星',String(value))));
 for(const [label,input] of [['片名',title],['关联片库',mediaPicker],['观看状态',state],['评分',rating],['观影日期',date],['短评',note]]){
  const field=el('label','',label);field.append(input);form.append(field);
 }
 const save=el('button','primary-button','保存观影记录');save.type='submit';
 const reset=btn('新建记录',()=>edit(null));
 form.append(save,reset);
 const filters=el('select');filters.setAttribute('aria-label','筛选观影记录');
 filters.append(new Option('全部记录',''),...Object.entries(names).map(([id,label])=>new Option(label,id)));
 const list=el('div','cinema-entry-list'),feedback=el('p','cinema-hint');feedback.setAttribute('role','status');
 section.append(el('h3','','我的观影清单'),form,feedback,filters,list);host.append(section);
 let editing=null,writing=false,requested='';
 const rows=()=>window.EmoiApp.workspaceRecords().filter(row=>row.kind==='cinema_entry'&&row.scope==='shared');
 const forFilm=id=>rows().find(row=>row.data.media_id===id);
 function choices(id){
  mediaPicker.replaceChildren(new Option('暂未关联片库',''),...media.map(item=>new Option(item.title,item.id)));
  if(id&&!media.some(item=>item.id===id))mediaPicker.append(new Option('原片库影片暂不可用',id));
  mediaPicker.value=id;
 }
 function edit(row,item){
  editing=row;
  title.value=row?.title||item?.title||'';note.value=row?.content||'';date.value=row?.data.date||'';
  state.value=row?.data.status||'planned';rating.value=String(row?.data.rating||0);
  choices(row?.data.media_id||item?.id||'');
  mediaPicker.disabled=Boolean(row?.data.marks?.length);
 }
 mediaPicker.onchange=()=>{if(!title.value.trim())title.value=media.find(item=>item.id===mediaPicker.value)?.title||''};
 function refresh(){
  if(!section.isConnected)return;
  if(requested){
   const found=rows().find(row=>row.id===requested);
   if(found){requested='';edit(found);section.scrollIntoView({block:'start'});title.focus({preventScroll:true})}
  }
  choices(mediaPicker.value);
  const visible=rows().filter(row=>!filters.value||row.data.status===filters.value)
   .sort((a,b)=>String(b.updated_at).localeCompare(a.updated_at));
  list.replaceChildren();
  for(const row of visible){
   const card=el('article','cinema-film'),buttons=el('div','cinema-actions');
   const data=row.data,item=media.find(item=>item.id===data.media_id);
   card.append(el('strong','',row.title),el('small','',[names[data.status],data.rating?data.rating+' 星':'',data.date,
    item&&data.progress_ms&&data.progress_key===progressKey(item)?'进度 '+clock(data.progress_ms):''].filter(Boolean).join(' · ')));
   if(row.content)card.append(el('p','cinema-entry-note',row.content));
   if(data.marks?.length){
    const details=el('details','cinema-note-archive');
    details.append(el('summary','','片段笔记 · '+data.marks.length+' 条'));
    for(const mark of data.marks){
     const noteRow=el('div','cinema-mark');
     noteRow.append(el('strong','',clock(mark.at_ms)+' · '+mark.title));
     if(mark.note)noteRow.append(el('p','cinema-entry-note',mark.note));
     if(item&&mark.source_key===progressKey(item))noteRow.append(btn('回到这一幕',()=>{
      if(selectMedia(item,mark.at_ms))video?.scrollIntoView({block:'nearest'});
     }));
     details.append(noteRow);
    }
    card.append(details);
   }
   buttons.append(btn('编辑',()=>{edit(row);title.focus()}));
   if(item)buttons.append(btn('打开影片',()=>selectMedia(item)));
   if(row.content?.trim()||data.marks?.length){
    buttons.append(btn('下载观影笔记',()=>exportCinemaNotes(row)));
    if(ctx.relay.enabled){
     const toStory=btn('用观影笔记建番外',async()=>{
      toStory.disabled=true;
      try{await window.EmoiSpaces.storyFromActivity('cinema',row.id)}
      catch(error){feedback.textContent=error.message}
      finally{toStory.disabled=false}
     });
     buttons.append(toStory);
    }
   }
   buttons.append(btn('删除记录',async()=>{
    if(writing)return;
    try{if(await window.EmoiApp.deleteWorkspaceRecord(row)){if(editing?.id===row.id)edit(null);refresh()}}
    catch(error){feedback.textContent=error.message}
   }));
   card.append(buttons);list.append(card);
  }
  if(!visible.length)list.append(el('p','cinema-hint','还没有这一类观影记录。'));
  marksPane?.refresh();
 }
 filters.onchange=refresh;
 async function write(body){
  if(writing)return null;
  writing=true;save.disabled=true;
  try{
   const stored=await window.EmoiApp.putWorkspaceRecord({kind:'cinema_entry',scope:'shared',...body});
   refresh();feedback.textContent='观影记录已保存。';
   return stored;
  }catch(error){feedback.textContent=error.message;ctx.toast(error.message);return null}
  finally{writing=false;save.disabled=false}
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  const name=title.value.trim();
  if(!name||writing)return;
  const chosen=mediaPicker.value;
  const preserved=editing?.data.media_id===chosen?editing.data:{};
  const saved=await write({...editing,title:name,content:note.value.trim(),data:{...preserved,media_id:chosen,
   status:state.value,rating:Number(rating.value),date:date.value}});
  if(saved)edit(saved);
 };
 refresh();
 return {
  refresh,forFilm,
  byId:id=>rows().find(row=>row.id===id),
  openRecord(id){requested=id;refresh()},
  editFilm(item){edit(forFilm(item.id),item);title.focus()},
  async savePosition(item,ms){
   const record=forFilm(item.id);
   const data=record?.data||{rating:0};
   const saved=await write({...record,title:record?.title||item.title,content:record?.content||'',
    data:{...data,media_id:item.id,progress_ms:ms,progress_key:progressKey(item),
     status:data.status==='finished'?'finished':'watching'}});
   if(saved){
    if(editing?.id===saved.id)editing=saved;
    ctx.toast('播放位置已保存 · '+clock(ms));
   }
  },
  async changeMark(item,mark,previous){
   if(writing)throw Error('请等观影记录保存后再试。');
   writing=true;save.disabled=true;
   try{
    for(let attempt=0;attempt<2;attempt++){
     const row=forFilm(item.id),data=row?.data||{media_id:item.id,status:'watching',rating:0};
     const marks=data.marks||[],existing=marks.find(item=>item.id===mark.id);
     if(previous&&(!existing||JSON.stringify(existing)!==JSON.stringify(previous)))throw Error('这个片段已经改变，请重新打开后修改。');
     if(!previous&&existing)return row;
     const updated=marks.filter(item=>item.id!==mark.id);
     if(!mark.deleted)updated.push(mark);
     try{
      const saved=await window.EmoiApp.putWorkspaceRecord({...row,kind:'cinema_entry',scope:'shared',
       title:row?.title||item.title,content:row?.content||'',data:{...data,marks:updated}});
      if(editing?.id===saved.id)editing=saved;
      refresh();return saved;
     }catch(error){
      if(attempt||error.status!==409)throw error;
      await window.EmoiApp.loadWorkspaceRecords();
     }
    }
   }finally{writing=false;save.disabled=false}
  },
 };
}

function cinemaMarks(host,item,player){
 const panel=el('details','cinema-marks'),summary=el('summary','','片段笔记');
 const form=el('form','cinema-mark-editor'),title=el('input'),note=el('textarea');
 const time=el('p','cinema-hint'),feedback=el('p','cinema-hint'),list=el('div','cinema-mark-list');
 title.maxLength=80;title.required=true;title.placeholder='给这一幕起个标题';title.setAttribute('aria-label','片段标题');
 note.maxLength=240;note.rows=2;note.placeholder='留一句想记的话';note.setAttribute('aria-label','片段笔记');
 feedback.setAttribute('role','status');
 const save=el('button','primary-button','保存片段');save.type='submit';
 let current=null,writing=false;
 function start(mark=null){
  if(writing)return;
  current=mark;form.hidden=!mark;
  if(mark){
   panel.open=true;time.textContent='时间点 '+clock(mark.at_ms);title.value=mark.title;note.value=mark.note;
   title.focus({preventScroll:true});
  }
 }
 function capture(){
  if(player.readyState<1){feedback.textContent='影片加载后就能记下当前这一幕。';return}
  const at_ms=Math.round(player.currentTime*1000);
  start({at_ms,id:crypto.randomUUID(),source_key:progressKey(item),title:'片段 '+clock(at_ms),note:''});
  current.isNew=true;
 }
 function refresh(){
  const marks=notebook?.forFilm(item.id)?.data.marks||[];
  const word=search.value.trim().toLowerCase();
  summary.textContent=marks.length?'片段笔记 · '+marks.length+' 条':'片段笔记';
  list.replaceChildren();
  for(const mark of marks){
   if(word&&![clock(mark.at_ms),mark.title,mark.note].join(' ').toLowerCase().includes(word))continue;
   const row=el('article','cinema-mark'),tools=el('div','cinema-actions');
   row.append(el('strong','',clock(mark.at_ms)+' · '+mark.title));
   if(mark.note)row.append(el('p','cinema-entry-note',mark.note));
   if(mark.source_key===progressKey(item))tools.append(btn('回到这一幕',()=>seek(player,mark.at_ms)));
   else row.append(el('small','cinema-hint','来自这个片名的另一版影片'));
   tools.append(btn('编辑',()=>start(mark)),btn('分享到聊天',()=>{
    const entry=notebook?.forFilm(item.id);
    if(!entry)return;
    window.EmoiUiMode?.shareWorkspaceAttachment(shares,{kind:'cinema_mark',entry_id:entry.id,mark_id:mark.id,title:mark.title});
   }),btn('删除片段',()=>{if(!writing&&confirm('删除这条片段笔记？'))void write({id:mark.id,deleted:true},mark)}));
   row.append(tools);list.append(row);
  }
  if(!list.childElementCount)list.append(el('p','cinema-hint',word?'没有找到匹配的片段。':'可以记下想回看的时间点。'));
 }
 async function write(mark,previous){
  if(writing)return;
  writing=true;save.disabled=true;feedback.textContent='';
  try{
   await notebook.changeMark(item,mark,previous);
   if(!panel.isConnected)return;
   current=null;form.hidden=true;feedback.textContent=mark.deleted?'片段已删除。':'片段已保存。';
   refresh();
  }catch(error){if(panel.isConnected)feedback.textContent=error.message}
  finally{writing=false;save.disabled=false}
 }
 form.hidden=true;form.append(time,title,note,save,btn('取消编辑',()=>start()));
 form.onsubmit=event=>{
  event.preventDefault();
  if(!current||!title.value.trim())return;
  const {isNew,...mark}=current;
  void write({...mark,title:title.value.trim(),note:note.value.trim()},isNew?null:current);
 };
 const search=el('input','cinema-mark-search'),shares=el('div','cinema-actions');
 search.type='search';search.placeholder='搜索时间、标题或笔记';search.setAttribute('aria-label','搜索片段');search.oninput=refresh;
 shares.hidden=true;
 panel.append(summary,btn('记下当前这一幕',capture),form,feedback,search,list,shares);
 host.append(panel);refresh();
 return {refresh,captureFromMessage(message){
  if(!Number.isInteger(message.mediaTimeMs)||message.mediaTimeMs<0||writing)return;
  const at_ms=message.mediaTimeMs;
  start({at_ms,id:crypto.randomUUID(),source_key:progressKey(item),
   title:(message.senderName+' · '+clock(at_ms)).slice(0,80),note:message.content.slice(0,240),isNew:true});
  panel.scrollIntoView({block:'nearest'});
 }};
}

function drawScreen(host,position){const item=selected,stage=el('div','cinema-stage');video=el('video');video.controls=true;video.playsInline=true;video.preload='metadata';video.crossOrigin='anonymous';const player=video;playerControl=CinemaBridge.attachPlayer(player,item,sharedClient,{onError:e=>{if(video===player&&root)ctx.toast(e.message)}});stage.append(video);const overlay=el('div','cinema-danmaku');stage.append(overlay);host.append(stage);
 const info=el('div','cinema-screen-head');info.append(el('h3','',item.title),el('p','cinema-hint',room?room.status==='active'?'正在共看 · '+clock(room.lastPositionMs):'只读回放 · '+clock(room.lastPositionMs):'先确认当前浏览器的画面与声音'));host.append(info);
 const controls=el('div','cinema-actions');const confirm=btn(ready(item)?'已确认可播放':'画面与声音正常 · 标记就绪',()=>{if(video.readyState<2){ctx.toast('请先试播并确认有画面和声音');return}localStorage.setItem(readyKey(item),'yes');draw();if(room)refreshRoom().catch(()=>{})});controls.append(confirm);
 if(!room||room.status==='ended')controls.append(btn('开启新场次',()=>action(openRoom),'primary-button'));
 if(room?.status==='active')controls.append(btn('结束并存档',()=>action(endRoom),'quiet-button'));
 controls.append(btn('写观影记录',()=>notebook?.editFilm(item)),btn('记下播放位置',()=>{
  if(!video||video.readyState<1){ctx.toast('影片加载后就能保存播放位置。');return}
  void notebook?.savePosition(item,Math.round(video.currentTime*1000));
 }),btn('全屏',()=>stage.requestFullscreen?.()));host.append(controls);
 if(item.subtitleTracks?.length){const cc=el('select');cc.setAttribute('aria-label','画面字幕');const none=el('option','','字幕关闭');none.value='';cc.append(none);for(const track of item.subtitleTracks){const o=el('option','',track.label||track.language||track.id);o.value=track.id;cc.append(o)}cc.onchange=()=>playerControl.subtitle(cc.value).catch(e=>ctx.toast(e.message));host.append(cc)}
 const local=el('input');local.type='file';local.accept='.srt,.vtt';local.hidden=true;local.setAttribute('aria-label','加载本机字幕');local.onchange=()=>action(async()=>{const file=local.files?.[0];if(!file)return;let text=await file.text();if(!text.startsWith('WEBVTT'))text='WEBVTT\n\n'+text.replace(/\r/g,'').replace(/(\d\d:\d\d:\d\d),(\d{3})/g,'$1.$2').replace(/^\d+\n(?=\d\d:\d\d:\d\d)/gm,'');if(subtitleUrl)URL.revokeObjectURL(subtitleUrl);subtitleUrl=URL.createObjectURL(new Blob([text],{type:'text/vtt'}));const track=el('track');track.kind='subtitles';track.label='本机字幕';track.srclang='zh';track.src=subtitleUrl;video.append(track);track.addEventListener('load',()=>{for(const t of video.textTracks)t.mode=t.label==='本机字幕'?'showing':'disabled'});ctx.toast('字幕只在当前设备显示，不会交给 AI')});host.append(btn('＋ 本机 SRT/VTT 字幕',()=>local.click()),local);
 marksPane=cinemaMarks(host,item,video);
 if(room){drawRoom(host);sharedNotebook=CinemaNotebook.mount(host,sharedClient,()=>room,e=>ctx.toast(e.message));sharedNotebook.refresh().catch(e=>ctx.toast(e.message))}
 video.onloadedmetadata=()=>{
  const record=notebook?.forFilm(item.id);
  const resume=position??(room?.mediaId===item.id?room.lastPositionMs:
   record?.data.progress_key===progressKey(item)?record.data.progress_ms:0);
  if(resume&&video.currentTime===0)seek(video,resume);
 };
 video.ontimeupdate=()=>{if(room?.status==='active'&&Date.now()-lastPost>3000)syncPlayback();if(room?.status==='ended')replayMessages()};video.onplay=video.onpause=video.onseeked=()=>{if(room?.status==='active')syncPlayback(true);else archiveSeen.clear()};
}

function drawRoom(host){const panel=el('div','cinema-room'),control=el('div','cinema-room-head');control.append(el('h3','','房间里的声音'));
 const dan=el('label','','弹幕');const checkbox=el('input');checkbox.type='checkbox';checkbox.checked=localStorage.getItem('emoi-cinema-danmaku')!=='off';checkbox.onchange=()=>{localStorage.setItem('emoi-cinema-danmaku',checkbox.checked?'on':'off')};dan.prepend(checkbox);control.append(dan);panel.append(control);
 if(room.status==='active'){const guest=el('div','cinema-guests');guest.append(el('span','','邀请共看'));for(const agent of ['gpt','claude']){const l=el('label','',agent.toUpperCase()),c=el('input');c.type='checkbox';c.value=agent;c.checked=guests.includes(agent);c.disabled=selected.aiPackage?.status!=='ready';l.prepend(c);guest.append(l)}guest.append(btn('保存邀请',()=>action(async()=>{const agents=[...guest.querySelectorAll('input:checked')].map(x=>x.value);const result=await post('/guests',{room_id:room.id,agents});guests=result.agents;ctx.toast('共看成员已更新')})));panel.append(guest);if(selected.aiPackage?.status!=='ready')panel.append(el('p','cinema-hint','先准备 AI 观影包，模型才能按播放进度安全地看和聊。'))}
 const list=el('div','cinema-messages');list.id='cinemaMessages';panel.append(list);
 if(room.status==='active'){const form=el('form','cinema-composer'),name=el('input');name.maxLength=60;name.placeholder='你的名字';name.value=localStorage.getItem('emoi-cinema-name')||'我';name.setAttribute('aria-label','观影名字');const input=el('input');input.maxLength=800;input.placeholder='和大家聊聊这一幕…';input.setAttribute('aria-label','观影消息');const submit=el('button','primary-button','发送');form.append(name,input,submit);form.onsubmit=e=>{e.preventDefault();const text=input.value.trim();if(!text)return;localStorage.setItem('emoi-cinema-name',name.value.trim()||'我');action(async()=>{await post(`/api/rooms/${room.id}/messages`,{senderName:name.value.trim()||'我',senderKind:'user',content:text,mediaTimeMs:Math.round(video.currentTime*1000),nonce:crypto.randomUUID()});input.value='';await refreshRoom()})};panel.append(form)}host.append(panel);paintMessages()}

function paintMessages(){
 const list=$('#cinemaMessages',root);if(!list)return;
 const sorted=room?.status==='ended'?messages.slice().sort((a,b)=>a.mediaTimeMs-b.mediaTimeMs||a.id-b.id):messages;
 const follow=!list.childElementCount||(room?.status!=='ended'&&list.scrollHeight-list.scrollTop-list.clientHeight<40);
 const previousTop=list.scrollTop,listKey=sorted.map(message=>message.id).join(',');
 if(list.dataset.messages===listKey)return;
 list.replaceChildren();list.dataset.messages=listKey;
 for(const m of sorted){
  const row=el('p','cinema-message '+(m.senderKind==='ai'?'ai':''));
  const time=room?.status==='ended'?btn(clock(m.mediaTimeMs),()=>seek(video,m.mediaTimeMs),'cinema-time-link'):el('small','',clock(m.mediaTimeMs));
  row.append(time,el('small','',m.senderName),el('span','',m.content));
  if(room?.status==='ended')row.append(btn('存为片段笔记',()=>marksPane?.captureFromMessage(m),'cinema-time-link'));
  list.append(row);
 }
 list.scrollTop=follow&&room?.status!=='ended'?list.scrollHeight:previousTop;
}
function floatMessage(m){if(localStorage.getItem('emoi-cinema-danmaku')==='off')return;const layer=$('.cinema-danmaku',root);if(!layer)return;const bubble=el('span','',m.senderName+'：'+m.content);bubble.style.top=(6+Math.random()*65)+'%';layer.append(bubble);setTimeout(()=>bubble.remove(),8000)}
function replayMessages(){const position=video.currentTime*1000;for(const m of messages)if(!archiveSeen.has(m.id)&&m.mediaTimeMs<=position&&m.mediaTimeMs>position-1000){archiveSeen.add(m.id);floatMessage(m)}}
function syncPlayback(force=false){if(!room||room.status!=='active'||!video)return;const rid=room.id,at=Math.round(video.currentTime*1000),state=video.paused?'paused':'playing';lastPost=Date.now();posting=posting.catch(()=>{}).then(async()=>{if(room?.id===rid){const expectedPlayback=Object.fromEntries(['lastPositionMs','playbackState','seekVersion'].map(k=>[k,room[k]]));try{const result=await post(`/api/rooms/${rid}/playback`,{mediaTimeMs:at,playbackState:state,expectedPlayback});if(room?.id===rid)room=result.room}catch(e){await refreshRoom();throw e}}}).catch(()=>{});return posting}
async function refreshRoom(){if(!room||!root)return;const current=epoch,rid=room.id,result=await api(`/api/rooms/${rid}/messages`);if(current!==epoch||room?.id!==rid)return;const archived=room.status!==result.room.status;room=result.room;if(archived)draw();const next=result.messages;for(const m of next)if(m.id>lastSeen&&lastSeen&&room.status==='active')floatMessage(m);lastSeen=Math.max(lastSeen,...next.map(x=>x.id));messages=next;paintMessages();await sharedNotebook?.refresh()}
async function openRoom(){if(!selected)return;if(room?.status==='active')return;if(!ready(selected)){ctx.toast('先试播并确认画面和声音');return}const result=await post('/api/rooms/open',{mediaId:selected.id});room=result.room;messages=[];lastSeen=0;guests=[];draw();await refreshRoom()}
async function endRoom(){if(!room||!confirm('结束这场电影并保存为只读回放？'))return;await syncPlayback(true);await post(`/api/rooms/${room.id}/end`,{mediaTimeMs:Math.round(video.currentTime*1000)});guests=[];await refresh()}
async function openArchive(past){
 const item=media.find(m=>m.id===past.mediaId);
 if(!item){ctx.toast('影片文件已不在片库中');return}
 if(room?.status==='active'){ctx.toast('先结束正在看的房间');return}
 room=past;selected=item;messages=[];archiveSeen.clear();lastSeen=0;draw();await refreshRoom();
}
async function refreshScan(){await post('/api/media/rescan',{});await refresh()}
async function upload(file){if(!['.mp4','.m4v','.webm','.mov','.mkv'].some(ext=>file.name.toLowerCase().endsWith(ext))||file.size>12*1024**3){ctx.toast('支持 12 GB 内的 MP4、M4V、WebM、MOV、MKV');return}const id=crypto.randomUUID();let offset=0;const label=$('#cinemaProgress',root);while(offset<file.size){const part=file.slice(offset,offset+4*1024*1024),r=await api('/uploads/'+id,{method:'PUT',body:part,headers:{'x-cinema-name':encodeURIComponent(file.name),'x-cinema-size':String(file.size),'x-cinema-offset':String(offset)},timeout:120000});offset=r.received;if(label)label.textContent=`正在导入 ${file.name} · ${Math.round(offset/file.size*100)}%`}await post('/uploads/'+id+'/finish',{});if(label)label.textContent='影片已保存在私人片库';ctx.toast('导入完成');await refresh()}
async function waitJob(job){const label=$('#cinemaProgress',root);for(let i=0;i<240;i++){const state=(await api('/api/jobs/'+job.id)).job;if(label)label.textContent=state.message||state.stage||state.status;if(['done','completed','failed','error'].includes(state.status)){if(['failed','error'].includes(state.status))throw Error(state.error||state.message||'影片准备失败');await refreshScan();return}await new Promise(r=>setTimeout(r,2000))}throw Error('处理仍在后台继续，稍后点重新扫描')}
async function prepareAi(item){if(item.aiPackage?.status==='ready'){ctx.toast('这部影片的 AI 观影包已备好');return}const tracks=item.subtitleTracks||[];let dialogueTrackId=null;if(tracks.length){const labels=tracks.map((t,i)=>`${i+1}. ${t.label||t.language||t.id}`).join('\n');const value=prompt(`选择 AI 读取的对白轨（屏幕字幕可以另选）：\n${labels}\n输入编号，或留空只准备视觉`, '1');if(value===null)return;if(value.trim()){const index=Number(value)-1;if(!Number.isInteger(index)||!tracks[index])throw Error('字幕轨编号不正确');dialogueTrackId=tracks[index].id}}if(!confirm('准备 AI 观影包可能需要较长时间和本机计算。现在开始？'))return;const r=await post(`/api/media/${item.id}/prepare-ai`,{dialogueTrackId});await waitJob(r.job)}
async function preparePlayback(item,repairMode){if(!confirm('仅在刚才试播有问题时修复。处理会使用 FFmpeg，成功后仍需重新试播并确认。继续？'))return;const r=await post(`/api/media/${item.id}/prepare`,{repairMode});await waitJob(r.job)}
async function deleteMedia(item){const result=await api(`/api/media/${item.id}/delete-preview`),preview=result.preview;const answer=prompt(`这会永久删除影片、字幕、AI 包及关联场次。\n${JSON.stringify(preview,null,2).slice(0,1200)}\n\n要删除请准确输入影片 ID：${item.id}`);if(answer!==item.id)return;await api(`/api/media/${item.id}`,{method:'DELETE',body:JSON.stringify({cascade:true,confirmMediaId:item.id})});if(selected?.id===item.id){selected=null;room=null}await refresh();ctx.toast('影片及关联资料已删除')}
window.EmoiCinema={render,leave,refreshDiary(){notebook?.refresh()},openRecord(id){notebook?.openRecord(id)},
 openMark(mark){pendingMark=mark;openPendingMark()}};
})();
