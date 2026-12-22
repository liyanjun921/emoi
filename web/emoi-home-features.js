/* AionsHome-inspired living features using the same workspace and contacts as Émoi. */
(() => {
'use strict';
const workspace=()=>window.EmoiApp;
const titles={wish:'许愿池',gift:'爱的印记',track:'音乐站',scene:'小剧场',doodle:'涂鸦板',...window.EmoiHomeActivities.titles,...window.EmoiHomeSocial.titles};
const sections={wish:'world',gift:'world',track:'play',scene:'study',doodle:'play',...window.EmoiHomeActivities.sections,...window.EmoiHomeSocial.sections};
const labels={wish:'心愿',gift:'礼物',track:'曲目',scene:'场景'};
function el(tag,className,text){
 const node=document.createElement(tag);
 if(className)node.className=className;
 if(text!==undefined)node.textContent=text;
 return node;
}
function button(label,action){
 const node=el('button','ep-space-action',label);
 node.type='button';node.onclick=action;
 return node;
}
function status(host){
 const node=el('p','ep-space-status');node.setAttribute('role','status');host.append(node);return node;
}
function field(form,label,control){
 const row=el('label','',label);row.append(control);form.append(row);return control;
}
function mediaUrl(value){
 const url=new URL(value);
 if(url.protocol!=='https:'||url.username||url.password)throw Error('请使用 HTTPS 链接。');
 return url.href;
}
function refreshWhileOpen(host,paint,feedback){
 let active=true, latest=0;
 const refresh=async()=>{
  const turn=++latest;
  try{
   await workspace().loadWorkspaceRecords();
   if(active&&turn===latest&&host.isConnected)await paint();
  }catch(error){if(active&&turn===latest&&host.isConnected)feedback.textContent=error.message}
 };
 const watch=new MutationObserver(()=>{
  if(host.isConnected)return;
  active=false;watch.disconnect();window.removeEventListener('emoi-workspace',refresh);
 });
 watch.observe(host.parentNode,{childList:true});
 window.addEventListener('emoi-workspace',refresh);
 void refresh();
}
function showGift(host,ident,item){
 const connected=window.EmoiRelay.enabled;
 const out=el('p','ep-space-status');out.setAttribute('role','status');
 const details=el('div','ep-gift-details');
 const request=operation=>window.EmoiRelay.json('/emoi/workspace/gifts/'+encodeURIComponent(ident)+'/'+operation,'POST',{});
 function paint(row,fulfilledWish){
  details.replaceChildren();
  const sealed=row?.data?.sealed&&!row.data.opened_at;
  if(!row||sealed){
   details.append(button('拆开礼物',async event=>{
    const control=event.currentTarget;
    control.disabled=true;
    try{const {item}=await request('open');if(host.isConnected)paint(item)}
    catch(error){out.textContent=error.message;control.disabled=false}
   }));
   return;
  }
  details.append(el('strong','',row.title));
  if(row.content)details.append(el('p','ep-native-text',row.content));
  if(row.data.upload||row.data.image_url){
   const media=el('img','ep-native-media');media.loading='lazy';media.alt=row.title;media.referrerPolicy='no-referrer';
   if(row.data.upload){
    void window.EmoiRelay.media({url:'/uploads/'+row.data.upload}).then(url=>{if(media.isConnected)media.src=url})
     .catch(()=>{out.textContent='配图暂时不可用'});
   }else{
    try{media.src=mediaUrl(row.data.image_url)}catch{out.textContent='配图地址无效'}
   }
   details.append(media);
  }
  if(connected){
   const favorite=button(row.data.favorite?'取消收藏':'收藏礼物',async event=>{
    const control=event.currentTarget;
    control.disabled=true;
    try{const {item}=await request(row.data.favorite?'unfavorite':'favorite');if(host.isConnected)paint(item)}
    catch(error){out.textContent=error.message;control.disabled=false}
   });
   favorite.setAttribute('aria-pressed',String(Boolean(row.data.favorite)));details.append(favorite);
   if(row.data.wish_id){
    const wish=fulfilledWish||workspace().workspaceRecords().find(item=>item.kind==='wish'&&item.id===row.data.wish_id);
    if(wish)details.append(el('small','','对应心愿 · '+wish.title));
    if(wish?.data.status==='fulfilled')details.append(el('small','','心愿已实现'));
    else{
     const fulfill=button('确认心愿已实现',async event=>{
      const control=event.currentTarget;control.disabled=true;
      try{const result=await request('fulfill');if(host.isConnected)paint(result.item,result.wish)}
      catch(error){out.textContent=error.message;control.disabled=false}
     });
     details.append(fulfill);
    }
   }
  }
 }
 host.classList.add('ep-gift');
 host.append(details,out);
 paint(item);
}

function collection(host,kind,u,initialQuery){
 const editor=el('section','ep-space-card');
 const form=el('form','ep-space-form');
 const editorTitle=el('h2','','添加'+labels[kind]);
 const name=field(form,'名称',el('input'));name.required=true;name.maxLength=160;
 const details=field(form,kind==='scene'?'场景设定':'备注',el('textarea'));details.rows=3;details.maxLength=12000;
 const url=kind==='track'||kind==='gift'?field(form,kind==='track'?'音频直链':'图片链接（可选）',el('input')):null;
 if(url){url.type='url';url.maxLength=1200;url.required=kind==='track'}
 let artist,lyrics,clipStart,clipEnd;
 if(kind==='track'){
  artist=field(form,'演唱者（可选）',el('input'));artist.maxLength=180;
  lyrics=field(form,'同步歌词（LRC，可选）',el('textarea'));lyrics.rows=3;lyrics.maxLength=5000;
  const cue=el('div','ep-space-form');
  clipStart=field(cue,'片段起点（秒，可选）',el('input'));
  clipEnd=field(cue,'片段终点（秒，可选）',el('input'));
  for(const input of [clipStart,clipEnd]){input.type='number';input.step='0.1';input.min='0';input.max='21600'}
  form.append(cue);
 }
 let onlyFavorites=false;
 const metadata={};
 if(kind==='wish'){
  metadata.target_date=field(form,'目标日期',el('input'));metadata.target_date.type='date';
  metadata.stage=field(form,'进展状态',el('select'));
  metadata.stage.append(new Option('未指定',''),new Option('待实现','wanted'),new Option('已接受','accepted'),new Option('已暂停','paused'));
  metadata.progress=field(form,'完成进度（%）',el('input'));
  Object.assign(metadata.progress,{type:'number',min:'0',max:'100',step:'1'});
 }
 if(kind==='gift'){
  metadata.gift_date=field(form,'赠送日期',el('input'));metadata.gift_date.type='date';
  for(const [key,label] of [['category','礼物分类'],['origin','礼物来源'],['occasion','相关纪念日']]){
   metadata[key]=field(form,label,el('input'));metadata[key].maxLength=120;
  }
  const filter=button('只看收藏',()=>{
   onlyFavorites=!onlyFavorites;filter.setAttribute('aria-pressed',String(onlyFavorites));paint();
  });
  filter.setAttribute('aria-pressed','false');editor.append(filter);
 }
 const usesContact=['scene','wish','gift'].includes(kind);
 const selectedContact=usesContact?field(form,kind==='scene'?'联系人':'关联联系人（可选）',el('select')):null;
 if(selectedContact)selectedContact.setAttribute('aria-label',kind==='scene'?'联系人':'关联联系人');
 const wishSelect=kind==='gift'?field(form,'关联心愿（可选）',el('select')):null;
 if(wishSelect)wishSelect.setAttribute('aria-label','关联心愿');
 const save=el('button','ep-space-action','保存');save.type='submit';
 const clear=button('取消编辑',()=>select(null));clear.hidden=true;
 form.append(save,clear);editor.append(editorTitle,form);
 const feedback=status(editor);
 const list=el('section','ep-native-list');
 host.append(editor);
 const jukebox=kind==='track'?musicTools(host,initialQuery,paint):null;
 const studio=jukebox?window.EmoiComposition.mount(host,u,{el,button,field,status},jukebox.pause,async()=>{
  await workspace().loadWorkspaceRecords();paint();
 }):null;
 const shares=jukebox||kind==='wish'?el('section','ep-space-card ep-native-actions'):null;
 if(shares){shares.hidden=true;host.append(shares)}
 const playlists=jukebox?playlistTools(host,jukebox,paint):null;
 host.append(list);
 let editing=null,opened=false;
 const wishes=()=>workspace().workspaceRecords().filter(item=>item.kind==='wish'&&item.scope==='shared');
 function paintContacts(contacts){
  if(!selectedContact)return;
  const selected=selectedContact.value;
  selectedContact.replaceChildren(new Option('选择联系人',''),...contacts.map(person=>new Option(person.name,person.id)));
  if(selected&&!contacts.some(person=>person.id===selected))selectedContact.append(new Option('原联系人暂不可用',selected));
  selectedContact.value=selected;
 }
 if(selectedContact)paintContacts(u.contacts());
 void u.refreshContacts().then(contacts=>{if(host.isConnected){paintContacts(contacts);paint()}}).catch(()=>{});
 function fillWishes(picked=wishSelect?.value||''){
  if(!wishSelect)return;
  const items=wishes();
  wishSelect.replaceChildren(new Option('不关联心愿',''),...items.map(wish=>new Option(wish.title,wish.id)));
  if(picked&&!items.some(wish=>wish.id===picked))wishSelect.append(new Option('原心愿暂不可用',picked));
  wishSelect.value=picked;
 }
 if(wishSelect)wishSelect.onchange=()=>{
  const bound=wishes().find(wish=>wish.id===wishSelect.value)?.data.contact_id;
  if(bound&&!editing?.data.sealed){selectedContact.value=bound;if(!selectedContact.value){
   selectedContact.append(new Option('原联系人暂不可用',bound));selectedContact.value=bound;
  }}
 };
 function select(row){
  editing=row;
  const heldGift=kind==='gift'&&Boolean(row?.data.sealed);
  editorTitle.textContent=heldGift?'关联礼物与心愿':(row?'编辑':'添加')+labels[kind];
  name.value=row?.title||'';details.value=row?.content||'';clear.hidden=!row;
  if(url)url.value=row?.data?.audio_url||row?.data?.image_url||'';
  for(const [key,input] of Object.entries(metadata)){
   input.disabled=heldGift;input.value=heldGift?'':row?.data?.[key]??'';
  }
  if(kind==='track'){
   url.required=!row?.data?.upload&&!row?.data?.provider;
   artist.value=row?.data?.artist||'';
   lyrics.value=row?.data?.lyrics||'';clipStart.value=row?.data?.clip_start??'';clipEnd.value=row?.data?.clip_end??'';
  }
  if(selectedContact){
   const contact=row?.data?.contact_id||'';
   if(contact&&!Array.from(selectedContact.options).some(option=>option.value===contact))selectedContact.append(new Option('原联系人暂不可用',contact));
   selectedContact.value=contact;
  }
  if(wishSelect){fillWishes(row?.data?.wish_id||'');for(const control of [name,details,url,selectedContact])control.disabled=heldGift}
  feedback.textContent='';
  if(row){host.scrollTop=0;(heldGift?wishSelect:name).focus()}
 }
 async function write(row){
  feedback.textContent='';
  try{const stored=await workspace().putWorkspaceRecord(row);paint();return stored}
  catch(error){feedback.textContent=error.message;return null}
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  const title=name.value.trim();if(!title)return;
  save.disabled=true;
  try{
   const data={...editing?.data};
   if(kind==='track'&&url.value.trim()){delete data.upload;delete data.provider;data.audio_url=mediaUrl(url.value)}
   if(kind==='track'&&!data.upload&&!data.audio_url&&!data.provider)throw Error('请填写音频地址。');
   if(kind==='track'){
    data.artist=artist.value.trim();
    data.lyrics=lyrics.value.trim();
    delete data.clip_start;delete data.clip_end;
    if(clipStart.value!==''||clipEnd.value!==''){
     if(clipStart.value===''||clipEnd.value===''||Number(clipEnd.value)-Number(clipStart.value)<1)throw Error('请填写相隔至少 1 秒的起点和终点。');
     data.clip_start=Number(clipStart.value);data.clip_end=Number(clipEnd.value);
    }
   }
   if(kind==='gift')data.image_url=url.value.trim()?mediaUrl(url.value):'';
   if(selectedContact)data.contact_id=selectedContact.value;
   if(wishSelect)data.wish_id=wishSelect.value;
   if(kind==='wish')data.status??='active';
   for(const [key,input] of Object.entries(metadata)){
    if(input.disabled)continue;
    if(!input.value)delete data[key];
    else data[key]=key==='progress'?Number(input.value):input.value.trim();
   }
   const saved=await write({...editing,kind,scope:editing?.scope||'shared',title,content:details.value.trim(),data});
   if(saved){select(null);feedback.textContent='已保存。'}
  }catch(error){feedback.textContent=error.message}
  finally{save.disabled=false}
 };
 function paint(){
  if(!host.isConnected)return;
  fillWishes();
  if(!opened&&wishSelect&&initialQuery?.wishId){
   const wish=wishes().find(item=>item.id===initialQuery.wishId);
   if(wish){opened=true;fillWishes(wish.id);wishSelect.onchange();name.value=[...wish.title].slice(0,160).join('');name.focus()}
  }
  list.replaceChildren();
  const rows=workspace().workspaceRecords().filter(row=>row.kind===kind&&row.scope==='shared')
   .sort((a,b)=>String(b.updated_at||'').localeCompare(a.updated_at||''));
  playlists?.refresh(rows);
  const visible=jukebox?jukebox.matches(rows):onlyFavorites?rows.filter(row=>row.data.favorite):rows;
  if(!visible.length)list.append(el('p','ep-space-status',rows.length?'没有匹配的曲目。':'还没有'+labels[kind]+'。'));
  for(const row of visible){
   const card=el('article','ep-space-card');
   const giftSealed=kind==='gift'&&row.data.sealed;
   card.append(el('h2','',giftSealed&&!row.data.opened_at?'未拆礼物':row.title));
   if(kind==='gift'&&(!giftSealed||row.data.opened_at)){
    const label=[row.data.gift_date,row.data.category,row.data.origin,row.data.occasion].filter(Boolean).join(' · ');
    if(label)card.append(el('small','',label));
   }
   const author=u.contacts().find(person=>person.id===row.author);
   const person=u.contacts().find(contact=>contact.id===row.data?.contact_id);
   if(author||person)card.append(el('small','',author?.name||person.name));
   if(row.data?.artist||row.data?.license)card.append(el('small','',[row.data.artist,row.data.license].filter(Boolean).join(' · ')));
   if(row.content&&kind!=='gift')card.append(el('p','ep-native-text',row.content));
   const actions=el('div','ep-native-actions');
   if(kind==='wish'){
    const state=row.data?.status||'active';
    const stage=state==='active'?({wanted:'待实现',accepted:'已接受',paused:'已暂停'})[row.data.stage]:null;
    const progress=state==='fulfilled'?100:row.data.progress;
    const caption=[stage||({active:'进行中',fulfilled:'已实现',released:'已放下'})[state],
     progress===undefined?'':progress+'%',row.data.target_date].filter(Boolean).join(' · ');
    card.append(el('small','',caption));
    const states=state==='active'?[['标为实现','fulfilled'],['放下心愿','released']]:[['恢复进行中','active']];
    for(const [title,next] of states){
     const change=button(title,async()=>{change.disabled=true;await write({...row,data:{...row.data,status:next}});change.disabled=false});
     actions.append(change);
    }
    if(state==='active')actions.append(button('为这个心愿准备礼物',()=>u.openApp('gift',{wishId:row.id})));
    if(window.EmoiRelay.enabled)actions.append(button('分享到聊天',()=>{
     const bound=row.data?.contact_id;
     const choices=bound?{...u,contacts:()=>u.contacts().filter(contact=>contact.id===bound),groups:()=>[]}:u;
     if(bound&&!choices.contacts().length){feedback.textContent='这位联系人已不可用。';return}
     window.EmoiHomeActivities.shareInMessage(shares,choices,'分享心愿 · '+row.title,
      {kind:'wish',wish_id:row.id,version:row.version,title:row.title},{el,button});
    }));
    const gifts=workspace().workspaceRecords().filter(item=>item.kind==='gift'&&item.scope==='shared'&&item.data?.wish_id===row.id);
    for(const gift of gifts)actions.append(button(gift.data.sealed&&!gift.data.opened_at?'查看关联礼物':'查看礼物 · '+gift.title,
     ()=>u.openApp('gift',{recordId:gift.id})));
   }
   if(jukebox){
    actions.append(button('播放',()=>jukebox.play(row,visible)));
    if(playlists.canAdd(row.id))actions.append(button('加到选中歌单',()=>void playlists.add(row.id)));
    if(window.EmoiRelay.enabled)actions.append(button('分享到聊天',()=>{
     window.EmoiHomeActivities.shareInMessage(shares,u,'分享「'+row.title+'」',
      {kind:'track',track_id:row.id,title:row.title},{el,button});
    }));
    if(row.data.composition){
     actions.append(button('继续编曲',()=>studio.open(row)));
     const download=button('下载 WAV',async()=>{
      download.disabled=true;
      try{
       const {url}=await resolveTrack(row);
       if(!url)throw Error('这首曲目的音频暂不可用。');
       const link=el('a');link.href=url;link.download=row.title.replace(/[\\/:*?"<>|]/g,'_')+'.wav';
       host.append(link);link.click();link.remove();
      }catch(error){feedback.textContent=error.message}
      finally{download.disabled=false}
     });
     actions.append(download);
    }
   }
   if(kind==='gift')showGift(card,row.id,row);
   if(kind==='scene')actions.append(button('在 Message 排演',()=>{
    if(!person){feedback.textContent='先编辑这个场景并选择现有联系人。';return}
    const draft='我们排演《'+row.title+'》。以下是这次的场景设定：\n'+row.content;
    u.openContactConversation(person.id,draft.slice(0,10000));
   }));
   if(!giftSealed||row.data.opened_at)actions.append(button(giftSealed?'关联心愿':'编辑',()=>{opened=true;select(row)}));
   actions.append(button('删除',async()=>{
    try{if(await workspace().deleteWorkspaceRecord(row)){if(editing?.id===row.id)select(null);paint()}}
    catch(error){feedback.textContent=error.message}
   }));
   card.append(actions);list.append(card);
   if(!opened&&row.id===initialQuery?.recordId){opened=true;requestAnimationFrame(()=>{if(card.isConnected)card.scrollIntoView({block:'start'})})}
  }
 }
 paint();refreshWhileOpen(host,paint,feedback);
}

function playlistTools(host,player,paint){
 const panel=el('section','ep-space-card'),toolbar=el('div','ep-native-actions');
 const form=el('form','ep-space-form'),picker=el('select');
 picker.setAttribute('aria-label','选择 Émoi 歌单');
 const name=field(form,'歌单名称',el('input'));name.maxLength=160;name.required=true;
 const save=el('button','ep-space-action','创建歌单');save.type='submit';form.append(save);
 const tracks=el('div','ep-native-list'),controls=el('div','ep-native-actions');
 const news=button('新建歌单',()=>select(''));
 toolbar.append(picker,news);panel.append(el('h2','','Émoi 歌单'),toolbar,form,controls,tracks);
 const feedback=status(panel);host.append(panel);
 let selected='',record=null,library=new Map(),busy=false;
 function select(id){
  selected=id;record=null;name.value='';
  paint();
 }
 async function commit(next){
  if(busy)return;
  busy=true;save.disabled=true;feedback.textContent='';
  try{
   const updated=await workspace().putWorkspaceRecord(next);
   selected=updated.id;name.value=updated.title;paint();
   feedback.textContent='歌单已保存。';
  }catch(error){feedback.textContent=error.message}
  finally{busy=false;save.disabled=false}
 }
 const change=ids=>record&&commit({...record,data:{track_ids:ids}});
 picker.onchange=()=>select(picker.value);
 form.onsubmit=event=>{
  event.preventDefault();
  const title=name.value.trim();
  if(title)void commit({...record,kind:'playlist',scope:'shared',title,content:'',data:{track_ids:record?.data.track_ids||[]}});
 };
 function refresh(rows){
  library=new Map(rows.map(row=>[row.id,row]));
  const lists=workspace().workspaceRecords().filter(row=>row.kind==='playlist'&&row.scope==='shared');
  const old=record;record=lists.find(row=>row.id===selected)||null;
  selected=record?.id||'';
  if(record?.id!==old?.id)name.value=record?.title||'';
  picker.replaceChildren(new Option('选择歌单',''),...lists.map(list=>new Option(list.title,list.id)));
  picker.value=selected;
  save.textContent=record?'保存名称':'创建歌单';
  controls.replaceChildren();tracks.replaceChildren();
  if(!record)return;
  const ids=record.data.track_ids;
  const playable=ids.map(id=>library.get(id)).filter(Boolean);
  const play=button('按顺序播放',()=>player.play(playable[0],playable));play.disabled=!playable.length;
  controls.append(play,button('删除歌单',async()=>{
   if(busy)return;
   try{if(await workspace().deleteWorkspaceRecord(record))select('')}
   catch(error){feedback.textContent=error.message}
  }));
  if(!ids.length)tracks.append(el('p','ep-space-status','从曲目库把歌曲加到这个歌单。'));
  function move(from,to){
   const order=ids.slice();
   [order[from],order[to]]=[order[to],order[from]];
   void change(order);
  }
  ids.forEach((id,index)=>{
   const row=el('div','ep-home-row'),actions=el('div','ep-native-actions');
   const track=library.get(id);
   const up=button('上移',()=>move(index,index-1)),down=button('下移',()=>move(index,index+1));
   up.disabled=index===0;down.disabled=index+1===ids.length;
   if(track)actions.append(button('从此曲播放',()=>player.play(track,playable)));
   actions.append(up,down,button('移出',()=>void change(ids.filter(item=>item!==id))));
   row.append(el('strong','',track?.title||'曲目已移出曲库'),actions);tracks.append(row);
  });
 }
 return {
  refresh,
  canAdd(id){return !!record&&record.data.track_ids.length<60&&!record.data.track_ids.includes(id)},
  add(id){if(this.canAdd(id))return change([...record.data.track_ids,id])},
 };
}

function timedLyrics(raw=''){
 const rows=[];
 for(const line of raw.split(/\r?\n/)){
  const tags=/^(?:\[\d{1,3}:[0-5]\d(?:[.:]\d{1,3})?\])+/.exec(line)?.[0];
  const text=tags?line.slice(tags.length).trim():'';
  if(!text)continue;
  for(const [,min,sec,fraction] of tags.matchAll(/\[(\d{1,3}):([0-5]\d)(?:[.:](\d{1,3}))?\]/g)){
   rows.push({at:Number(min)*60+Number(sec)+Number('0.'+(fraction||'0')),text});
  }
 }
 return rows.sort((a,b)=>a.at-b.at);
}
async function resolveTrack(track){
 const data=track.data;
 let online=null;
 if(data.provider){
  try{online=data.catalog||(await window.EmoiRelay.request('/emoi/workspace/music/'+encodeURIComponent(data.provider)+'/'+encodeURIComponent(data.item_id))).track}
  catch(error){
   if(data.provider!=='netease'||![404,422].includes(error.status))throw error;
   online={source_url:'https://music.163.com/song?id='+encodeURIComponent(data.item_id)};
  }
 }
 const address=online?online.audio_url:data.upload
  ?await window.EmoiRelay.media({url:'/uploads/'+data.upload})
  :data.audio_url;
 return {url:address?(data.upload?address:mediaUrl(address)):'',source:online?.source_url||'',
  lyrics:data.lyrics||online?.lyrics||''};
}

function musicTools(host,initialQuery,paint){
 const library=el('section','ep-space-card ep-music-station');
 library.append(el('h2','','曲目库'));
 const form=el('form','ep-space-form');
 const audioFile=field(form,'上传音频',el('input'));audioFile.type='file';
 audioFile.accept='.mp3,.m4a,.aac,.wav,.flac,.ogg';audioFile.required=true;
 const upload=el('button','ep-space-action','加入曲目库');upload.type='submit';form.append(upload);
 library.append(form);
 const search=el('input','ep-art-search');search.type='search';search.value=initialQuery||'';
 search.placeholder='搜索曲目';search.setAttribute('aria-label','搜索曲目');search.oninput=paint;
 library.append(search);
 const actions=el('div','ep-native-actions');
 const audio=el('audio','ep-native-media');audio.controls=true;audio.preload='none';audio.hidden=true;
 const now=status(library);
 let queue=[],index=-1,token=0,started=false,cues=[],clip=null,looping=false;
 const line=el('p','ep-native-text');line.hidden=true;
 const repeat=button('循环已保存片段',()=>{
  if(!clip)return;
  looping=!looping;repeat.setAttribute('aria-pressed',String(looping));
  repeat.textContent=looping?'退出片段循环':'循环已保存片段';
  if(looping){audio.currentTime=clip.start;void audio.play().catch(()=>{})}
 });
 repeat.hidden=true;repeat.setAttribute('aria-pressed','false');
 audio.ontimeupdate=()=>{
  if(looping&&clip&&(audio.currentTime>=clip.end||audio.currentTime<clip.start))audio.currentTime=clip.start;
  const cue=cues.findLast(row=>row.at<=audio.currentTime)?.text||'';
  if(line.textContent!==cue)line.textContent=cue;
  line.hidden=!cue;
 };
 audio.onloadedmetadata=()=>{repeat.hidden=!clip||!Number.isFinite(audio.duration)||clip.end>audio.duration};
 const sourceLink=el('a','ep-space-action','查看曲目来源');sourceLink.hidden=true;sourceLink.target='_blank';sourceLink.rel='noopener noreferrer';
 async function load(position,continueQueue=false){
  if(position<0||position>=queue.length)return;
  host.dispatchEvent(new Event('emoi-track-start'));
  const ticket=++token,track=queue[position];
  index=position;
  audio.pause();sourceLink.hidden=true;
  audio.hidden=repeat.hidden=line.hidden=true;line.textContent='';cues=[];clip=null;looping=false;
  repeat.textContent='循环已保存片段';repeat.setAttribute('aria-pressed','false');
  try{
   const data=track.data;
   const trackInfo=await resolveTrack(track);
   if(!host.isConnected||ticket!==token)return;
   sourceLink.hidden=!trackInfo.source;
   if(trackInfo.source)sourceLink.href=mediaUrl(trackInfo.source);
   if(!trackInfo.url){
    if(continueQueue&&position+1<queue.length)return load(position+1,true);
    now.textContent=(trackInfo.source?'这首歌可在来源页面打开 · ':'暂时没有可播放的音频 · ')+track.title;
    return;
   }
   cues=timedLyrics(trackInfo.lyrics);
   if(Number.isFinite(data.clip_start)&&Number.isFinite(data.clip_end)&&data.clip_end-data.clip_start>=1)clip={start:data.clip_start,end:data.clip_end};
   audio.src=trackInfo.url;
   audio.hidden=false;now.textContent='正在播放 · '+track.title;
   try{await audio.play()}catch(error){if(ticket===token)now.textContent='点播放器开始 · '+track.title}
  }catch(error){
   if(!host.isConnected||ticket!==token)return;
   if(continueQueue&&position+1<queue.length)return load(position+1,true);
   now.textContent=error.message;
  }
 }
 audio.onended=()=>{
  if(looping&&clip){audio.currentTime=clip.start;void audio.play().catch(()=>{})}
  else void load(index+1,true);
 };
 actions.append(button('上一首',()=>void load(index-1)),button('下一首',()=>void load(index+1)));
 library.append(actions,audio,repeat,line,sourceLink);host.append(library);
 const onlinePanel=el('section','ep-space-card');
 onlinePanel.append(el('h2','','在线曲库'));
 const onlineForm=el('form','ep-space-form');
 const onlineQuery=field(onlineForm,'歌名或关键词',el('input'));
 onlineQuery.value=initialQuery||'';onlineQuery.required=true;onlineQuery.maxLength=120;
 const provider=field(onlineForm,'曲库来源',el('select'));provider.append(new Option('Wikimedia Commons','commons'));
 const find=el('button','ep-space-action','搜索在线曲库');find.type='submit';onlineForm.append(find);
 onlinePanel.append(onlineForm);
 const feedback=status(onlinePanel);const onlineResults=el('div','ep-native-list');onlinePanel.append(onlineResults);
 host.append(onlinePanel);
 window.EmoiNetease.mount(host,{el,button,field,status});
 if(window.EmoiRelay.enabled)void window.EmoiRelay.request('/emoi/workspace/music/sources').then(data=>{
  if(host.isConnected&&data.providers.includes('netease'))provider.append(new Option('网易云音乐','netease'));
 }).catch(()=>{});
 onlineForm.onsubmit=async event=>{
  event.preventDefault();find.disabled=true;feedback.textContent='正在搜索…';
  try{
   if(!window.EmoiRelay.enabled)throw Error('连接 Émoi 服务器后可搜索在线曲库。');
   const query=new URLSearchParams({provider:provider.value,q:onlineQuery.value.trim()});
   const {tracks}=await window.EmoiRelay.request('/emoi/workspace/music/search?'+query);
   onlineResults.replaceChildren();feedback.textContent=tracks.length?'':'没有找到曲目。';
   for(const track of tracks){
    const card=el('article','ep-home-row'),label=el('div'),controls=el('div','ep-native-actions');
    label.append(el('strong','',track.title),el('small','',[track.artist,track.license].filter(Boolean).join(' · ')));
    controls.append(button('试听',()=>{
     queue=[{title:track.title,data:{provider:track.provider,item_id:track.item_id,catalog:track.audio_url?track:null}}];
     started=true;void load(0);
    }),button('收藏',async()=>{
     try{
      const path='/emoi/workspace/music/'+encodeURIComponent(track.provider)+'/'+encodeURIComponent(track.item_id)+'/save';
      await window.EmoiRelay.json(path,'POST',{});
      await workspace().loadWorkspaceRecords();paint();feedback.textContent='已加入曲目库。';
     }catch(error){feedback.textContent=error.message}
    }));
    const origin=el('a','ep-space-action','来源');origin.target='_blank';origin.rel='noopener noreferrer';origin.href=mediaUrl(track.source_url);controls.append(origin);
    card.append(label,controls);onlineResults.append(card);
   }
  }catch(error){feedback.textContent=error.message}
  finally{find.disabled=false}
 };
 form.onsubmit=async event=>{
  event.preventDefault();upload.disabled=true;
  try{
   if(!window.EmoiRelay.enabled)throw Error('连接 Émoi 服务器后可上传音频。');
   const file=audioFile.files[0];
   if(!file)return;
   if(file.size>10*1024*1024)throw Error('请选择不超过 10 MB 的音频。');
   const title=file.name.replace(/\.[^.]+$/,'').slice(0,160);
   const query=new URLSearchParams({name:file.name,title});
   now.textContent='正在上传…';
   await window.EmoiRelay.request('/emoi/workspace/tracks/upload?'+query,{
    method:'POST',headers:{'Content-Type':file.type||'application/octet-stream'},body:file,timeout:60000
   });
   form.reset();await workspace().loadWorkspaceRecords();paint();now.textContent='音频已加入曲目库。';
  }catch(error){now.textContent=error.message}
  finally{upload.disabled=false}
 };
 const observer=new MutationObserver(()=>{
  if(host.isConnected)return;
  observer.disconnect();if(started)audio.pause();
 });
 observer.observe(document.body,{childList:true,subtree:true});
 return {
  pause(){token++;audio.pause()},
  matches:rows=>rows.filter(row=>(row.title+' '+row.content).toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase())),
  play(row,rows){queue=rows;started=true;void load(queue.findIndex(item=>item.id===row.id))},
 };
}
function sketchbook(host){
 const panel=el('section','ep-space-card ep-native-board');
 const form=el('form','ep-space-form');
 const name=field(form,'画名',el('input'));name.maxLength=160;name.required=true;name.value='留一笔';
 const color=field(form,'颜色',el('input'));color.type='color';color.value='#376d83';
 const canvas=el('canvas','ep-doodle-canvas');canvas.width=900;canvas.height=1200;canvas.setAttribute('aria-label','涂鸦画布');
 const ctx=canvas.getContext('2d');
 const actions=el('div','ep-native-actions');
 const save=el('button','ep-space-action','保存画作');save.type='submit';
 const wall=el('section','ep-native-list');wall.setAttribute('aria-label','涂鸦回忆墙');
 const feedback=status(panel);
 let strokes=[],editing=null,live=null,brush='marker',expanded=null,pan=false;
 const erase=button('橡皮',()=>{brush=brush==='marker'?'eraser':'marker';erase.setAttribute('aria-pressed',String(brush==='eraser'))});
 erase.setAttribute('aria-pressed','false');
 actions.append(button('撤销一笔',()=>{strokes.pop();repaint()}),erase,
  button('新建画作',()=>{editing=null;strokes=[];name.value='留一笔';repaint()}),button('放大画布',expand),save);
 form.append(actions);panel.append(form,canvas);host.append(panel,wall);
 function expand(){
  if(expanded||live)return;
  const modal=el('dialog','ep-doodle-full');
  modal.setAttribute('aria-label','放大涂鸦画布');
  const bar=el('div','ep-native-actions');
  const size=button('放大到 2 倍',()=>{
   const zoom=modal.classList.toggle('ep-doodle-zoom');
   size.textContent=zoom?'适应宽度':'放大到 2 倍';
  });
  const panButton=button('拖动画布',()=>{
   pan=!pan;modal.classList.toggle('ep-doodle-pan',pan);
   panButton.textContent=pan?'继续绘画':'拖动画布';
  });
  bar.append(button('返回涂鸦板',()=>modal.close()),size,panButton);
  const board=el('div','ep-doodle-viewport');board.append(canvas);
  modal.append(bar,form,board);document.body.append(modal);expanded=modal;
  modal.addEventListener('close',()=>{
   panel.append(form,canvas);expanded=null;pan=false;modal.remove();
  },{once:true});
  modal.showModal();
 }
 function repaint(){
  ctx.clearRect(0,0,canvas.width,canvas.height);
  for(const stroke of live?[...strokes,live]:strokes){
   ctx.beginPath();
   ctx.globalCompositeOperation=stroke.brush==='eraser'?'destination-out':'source-over';
   ctx.strokeStyle=stroke.color;ctx.lineWidth=stroke.width;ctx.lineCap='round';ctx.lineJoin='round';
   stroke.points.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));
   ctx.stroke();
  }
  ctx.globalCompositeOperation='source-over';
 }
 function point(event){
  const rect=canvas.getBoundingClientRect();
  return [Math.round((event.clientX-rect.left)*canvas.width/rect.width),Math.round((event.clientY-rect.top)*canvas.height/rect.height)];
 }
 canvas.onpointerdown=event=>{
  if(pan)return;
  if(live||strokes.length>=70){if(!live)feedback.textContent='单张画作最多 70 笔。';return}
  if(event.button!==0)return;
  canvas.setPointerCapture(event.pointerId);
  live={pointer:event.pointerId,brush,color:color.value,width:brush==='eraser'?31:9,points:[point(event)]};
 };
 canvas.onpointermove=event=>{
  if(live?.pointer!==event.pointerId||live.points.length>=110)return;
  const next=point(event),last=live.points.at(-1);
  if(Math.hypot(next[0]-last[0],next[1]-last[1])>=3){live.points.push(next);repaint()}
 };
 function finish(event,cancel){
  if(live?.pointer!==event.pointerId)return;
  const {pointer,...stroke}=live;live=null;
  if(!cancel){
   if(stroke.points.length===1){const [x,y]=stroke.points[0];stroke.points.push([x+.5,y+.5])}
   strokes.push(stroke);
  }
  repaint();
 }
 canvas.onpointerup=event=>finish(event,false);
 canvas.onpointercancel=event=>finish(event,true);
 canvas.onlostpointercapture=event=>finish(event,true);
 form.onsubmit=async event=>{
  event.preventDefault();
  if(!strokes.length){feedback.textContent='先画一笔再保存。';return}
  const content=JSON.stringify(strokes);
  if(content.length>24000){feedback.textContent='画作太长，请撤回几笔再保存。';return}
  save.disabled=true;
  try{
   editing=await workspace().putWorkspaceRecord({...editing,kind:'doodle',scope:'shared',title:name.value.trim(),content,data:{}});
   feedback.textContent='画作已保存。';paint();
  }catch(error){feedback.textContent=error.message}
  finally{save.disabled=false}
 };
 function paint(){
  wall.replaceChildren();
  const rows=workspace().workspaceRecords().filter(row=>row.kind==='doodle'&&row.scope==='shared');
  for(const row of rows){
   const card=el('article','ep-space-card');card.append(el('h2','',row.title));
   const tools=el('div','ep-native-actions');
   tools.append(button('打开画作',()=>{
    try{strokes=JSON.parse(row.content);editing=row;name.value=row.title;repaint();host.scrollTop=0}
    catch{feedback.textContent='这幅画暂时无法打开。'}
   }),button('删除',async()=>{
    try{if(await workspace().deleteWorkspaceRecord(row)){if(editing?.id===row.id)editing=null;paint()}}
    catch(error){feedback.textContent=error.message}
   }));
   tools.append(button('放大画作',()=>{
    try{strokes=JSON.parse(row.content);editing=row;name.value=row.title;repaint();expand()}
    catch{feedback.textContent='这幅画暂时无法打开。'}
   }));
   card.append(tools);wall.append(card);
  }
 }
 paint();refreshWhileOpen(host,paint,feedback);
}
function open(root,kind,u,options){
 root.className='ep-view ep-list-screen ep-space ep-native-home';
 const back=()=>u.openApp(sections[kind]);
 const art=u.isArt();
 if(art)root.classList.add('ep-editorial-page');
 root.append(art?window.EmoiArtPages.title(u,titles[kind],back):u.header(titles[kind],back));
 const host=el('div','ep-list-scroll ep-space-body');
 root.append(host);
 window.EmoiAionsHome?.mount(host,kind);
 const activity=window.EmoiHomeActivities.views[kind]||window.EmoiHomeSocial.views[kind];
 if(activity)activity(host,u,{el,button,field,status,refreshWhileOpen},options);
 else if(kind==='doodle')sketchbook(host);
 else collection(host,kind,u,options);
 if(art)root.append(window.EmoiArtPages.nav(u,sections[kind]));
}
window.EmoiHomeFeatures={open,titles,resolveTrack,showGift};
})();
