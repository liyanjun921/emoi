/* Émoi Messages: independent iMessage-inspired UI. No Uranus code reused.
   Real local conversation records are scoped by immutable contact/conversation ID.
   Model responses and receipts are NEVER fabricated.
*/
(()=>{
'use strict';
const KEY='emoi-ui-conversation-drafts-v1', PIN_KEY='emoi-message-pins-v1';
const {withoutEmoji,filterEmojiInput}=window.EmoiRich;
const MAX_MEDIA_BYTES=8*1024*1024;
const MAX_MEDIA_FILES=8,MAX_BATCH_BYTES=24*1024*1024;
const mediaLabels={image:'图片',sticker:'表情包',voice:'语音消息',video:'视频',collection:'附件',location:'位置',transfer:'虚拟转账',trip:'旅行卡片',trip_memory:'旅行回忆',todo:'待办卡片',wish:'心愿',track:'单曲卡片',meal:'菜单卡片',meal_proposal:'菜谱提案',reading:'共读卡片',reading_invite:'共读邀请',cinema_mark:'观影片段',reading_notes:'共读摘记',reading_review:'读后感',family_recap:'家庭回顾'};
const imageTypes=new Map([['image/jpeg','jpg'],['image/png','png'],['image/gif','gif'],['image/webp','webp'],['image/avif','avif']]);
const audioTypes=new Map([['audio/mp4','m4a'],['audio/webm','webm'],['audio/ogg','ogg'],['audio/wav','wav'],['audio/mpeg','mp3']]);
const videoTypes=new Map([['video/mp4','mp4'],['video/webm','webm']]);
const $=(s,r=document)=>r.querySelector(s);
const icons={
 close:'<path d="m6 6 12 12M18 6 6 18"/>',
 play:'<path d="m8 4 12 8-12 8Z" fill="currentColor"/>',
 pause:'<path d="M9 5v14m6-14v14"/>',
 wave:'<path d="M3 10v4m4-7v10m5-14v18m5-14v10m4-7v4"/>',
 smile:'<circle cx="12" cy="12" r="9"/><path d="M8 14c2 3 6 3 8 0M9 9h.1M15 9h.1"/>',
 sticker:'<path d="M5 3h14a2 2 0 0 1 2 2v8l-8 8H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm8 18v-6a2 2 0 0 1 2-2h6"/>',
 location:'<path d="M20 10c0 6-8 11-8 11S4 16 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 mic:'<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2m-7 9v3m-3 0h6"/>',
 video:'<rect x="2" y="5" width="14" height="14" rx="3"/><path d="m16 10 6-4v12l-6-4"/>',
 phone:'<path d="M7 3H4a1 1 0 0 0-1 1 17 17 0 0 0 17 17 1 1 0 0 0 1-1v-3l-5-2-2 2a13 13 0 0 1-7-7l2-2-2-5Z"/>',
 minimize:'<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="11" y="11" width="7" height="6" rx="1"/>',
 expand:'<path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4"/>',
 dial:'<path d="M6 5h.1M12 5h.1M18 5h.1M6 10h.1M12 10h.1M18 10h.1M6 15h.1M12 15h.1M18 15h.1M12 20h.1" stroke-width="3"/>',
 stop:'<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/>',
 pin:'<path d="m16 3 5 5-3 2-3 5-2 1-5-5 1-2 5-3 2-3ZM9 15l-6 6"/>',
 menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
 more:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
 back:'<path d="m15 18-6-6 6-6"/>',
 arrow:'<path d="m5 12 7-7 7 7m-7-7v14"/>',
 info:'<circle cx="12" cy="12" r="10"/><path d="M12 11v6m0-9v.5"/>',
 photo:'<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8" cy="8" r="1.5"/><path d="m4 17 5-5 4 4 3-3 4 4"/>',
 people:'<circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2"/><path d="M2 21c0-4 3-6 7-6s7 2 7 6m-2-5c4 0 7 2 8 5"/>'
};
const icon=name=>'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">'+(icons[name]||icons.info)+'</svg>';
function read(){
 try{const v=JSON.parse(localStorage.getItem(KEY)||'{}');return v&&typeof v==='object'&&!Array.isArray(v)?v:{}}catch{return{}}
}
function save(data){
 try{localStorage.setItem(KEY,JSON.stringify(data));return true}catch{return false}
}
const local=read();
function pins(){
 try{const value=JSON.parse(localStorage.getItem(PIN_KEY)||'[]');return new Set(Array.isArray(value)?value:[])}catch{return new Set()}
}
const pinned=(kind,id)=>pins().has(kind+':'+id);
function togglePin(kind,id){
 const values=pins(), key=kind+':'+id;
 if(values.has(key))values.delete(key);else values.add(key);
 localStorage.setItem(PIN_KEY,JSON.stringify([...values]));
 return values.has(key);
}
function mediaStore(id,blob){
 const batch=Array.isArray(id)?id:null;
 return new Promise((resolve,reject)=>{
  const open=indexedDB.open('emoi-message-media',1);
  open.onupgradeneeded=()=>open.result.createObjectStore('files');
  open.onerror=()=>reject(open.error);
  open.onsuccess=()=>{
   const db=open.result, tx=db.transaction('files',blob||batch?'readwrite':'readonly'), store=tx.objectStore('files');
   let request;
   if(batch)for(const [key,file] of batch)store.put(file,key);
   else request=blob?store.put(blob,id):store.get(id);
   tx.oncomplete=()=>{db.close();resolve(request?.result)};
   tx.onabort=()=>{db.close();reject(tx.error||new Error('本机附件存储失败'))};
  };
 });
}
const stickerKey='emoi-sticker-collection';
function stickerIndex(){
 try{return JSON.parse(localStorage.getItem(stickerKey)||'[]')}catch{return []}
}
let stickerSync=null;
function syncStickers(){
 const relay=window.EmoiRelay;
 if(!relay?.enabled)return Promise.reject(Error('请先连接 Émoi 服务器'));
 if(stickerSync)return stickerSync;
 stickerSync=(async()=>{
  const {items}=await relay.request('/emoi/v2/stickers/shared',{cache:'no-store'});
  const shared=new Map(items.map(item=>[item.id,item]));
  const failures=[];
  for(const item of stickerIndex()){
   const id=item.id.slice('sticker:'.length);
   if(shared.has(id))continue;
   try{
    const blob=await mediaStore(item.id);
    if(!blob||!imageTypes.has(blob.type))throw Error('图片已不在本机');
    const upload=await relay.upload(new File([blob],'sticker.'+imageTypes.get(blob.type),{type:blob.type}));
    const entry={id,name:item.name.trim().slice(0,120)||'表情包',pack:(item.pack||'我的表情').slice(0,120)};
    const stored=upload.url.split('/').pop();
    await relay.json('/emoi/v2/stickers/shared','POST',{...entry,upload:stored});
    shared.set(id,{...entry,attachment:{kind:'sticker',url:'/uploads/'+stored,mime:blob.type}});
   }catch(error){failures.push(item.name+'（'+error.message+'）')}
  }
  return {items:[...shared.values()],failures};
 })().finally(()=>{stickerSync=null});
 return stickerSync;
}
function openStickers(onSelect){
 const managing=!onSelect;
 const {dialog,close}=dialogFor(managing?'表情包管理':'表情包');
 dialog.classList.add('ep-sticker-tray');
 const title=dialog.querySelector('h2');
 const header=document.createElement('header');header.append(title,close);
 const search=document.createElement('input');search.type='search';search.placeholder='搜索表情包';search.setAttribute('aria-label','搜索表情包');
 const categories=document.createElement('div');categories.className='ep-sticker-categories';
 const grid=document.createElement('div');grid.className='ep-sticker-grid';
 const status=document.createElement('p');status.className='ep-sticker-empty';status.setAttribute('role','status');
 const controls=document.createElement('div');controls.className='ep-sticker-tools';controls.hidden=!managing;
 const file=document.createElement('input');file.type='file';file.accept=[...imageTypes.keys(),'.zip'].join(',');file.multiple=true;file.hidden=true;
 const add=document.createElement('button');add.type='button';add.className='ep-home-control';
 add.textContent='添加图片或导入 ZIP';add.onclick=()=>file.click();controls.append(add,file);
 const sync=document.createElement('button');sync.type='button';sync.className='ep-home-control';
 sync.textContent='重新同步共用表情包';controls.append(sync);
 let shared=[];
 async function updateShared(){
  if(!window.EmoiRelay?.enabled)return;
  sync.disabled=true;add.disabled=true;status.textContent='正在读取共用表情包…';
  try{
   const result=await syncStickers();
   shared=result.items;
   if(!dialog.open)return;
   paint();
   if(result.failures.length)status.textContent='未同步 '+result.failures.length+' 张：'+result.failures.slice(0,3).join('、');
   else if(managing)status.textContent='你和 AI 共用 '+shared.length+' 张表情包';
  }catch(e){if(dialog.open)status.textContent=e.message}
  finally{sync.disabled=false;add.disabled=false}
 }
 sync.onclick=updateShared;
 const urls=new Set();
 let category='全部';
 function editSticker(item){
  const {dialog:editor,close:back}=dialogFor(item.name);
  const description=document.createElement('textarea');description.rows=3;description.maxLength=240;
  description.value=item.description||'';description.placeholder='例如：生气的猫，写着「哼」，适合假装吃醋';
  const label=document.createElement('label');label.textContent='表情包梗概';label.append(description);
  const model=document.createElement('select');model.setAttribute('aria-label','识别图片的视觉模型');
  const recognize=document.createElement('button');recognize.type='button';recognize.textContent='识别图片';recognize.disabled=true;
  const saveDescription=document.createElement('button');saveDescription.type='button';saveDescription.textContent='保存梗概';
  const remove=document.createElement('button');remove.type='button';remove.textContent='删除表情包';
  const feedback=document.createElement('p');feedback.setAttribute('role','status');
  const relay=window.EmoiRelay,id=item.id.slice('sticker:'.length);
  const online=Boolean(item.attachment&&relay?.enabled);
  saveDescription.disabled=!online;model.hidden=!online;recognize.hidden=!online;
  if(!online)feedback.textContent='同步后可为这个表情包添加梗概。';
  if(online){
   void relay.request('/app/loop/model-connections').then(({connections})=>{
    if(!editor.open)return;
    model.add(new Option('选择支持图片输入的 API',''));
    for(const entry of connections||[])model.add(new Option(entry.name,entry.id));
    model.onchange=()=>{recognize.disabled=!model.value};
   }).catch(()=>{feedback.textContent='暂时无法加载视觉模型，仍可手动填写梗概。'});
  }
  recognize.onclick=async()=>{
   recognize.disabled=true;feedback.textContent='正在识别图片…';
   try{
    const result=await relay.json('/app/loop/stickers/describe','POST',{binding:model.value,picture:item.attachment});
    description.value=result.description;feedback.textContent='可以修改识别结果，再保存。';
   }catch(error){feedback.textContent=error.message}
   finally{recognize.disabled=!model.value}
  };
  saveDescription.onclick=async()=>{
   saveDescription.disabled=true;
   try{
    const result=await relay.json('/emoi/v2/stickers/shared/'+id,'PATCH',{description:description.value});
    const stored=shared.find(row=>row.id===id);if(stored)stored.description=result.description;
    editor.close();paint();
   }catch(error){feedback.textContent=error.message}
   finally{saveDescription.disabled=false}
  };
  remove.onclick=async()=>{
   if(!confirm('从你和 AI 的共用表情包中删除「'+item.name+'」？'))return;
   try{
    if(relay?.enabled){
     await stickerSync;
     await relay.request('/emoi/v2/stickers/shared/'+id,{method:'DELETE'});
    }
    shared=shared.filter(row=>row.id!==id);
    localStorage.setItem(stickerKey,JSON.stringify(stickerIndex().filter(row=>row.id!==item.id)));
    editor.close();paint();
   }catch(error){feedback.textContent=error.message}
  };
  const controls=document.createElement('footer');
  controls.append(back,remove,saveDescription);
  editor.append(label,model,recognize,feedback,controls);editor.showModal();
 }
 function paint(){
  urls.forEach(url=>URL.revokeObjectURL(url));urls.clear();grid.replaceChildren();categories.replaceChildren();
  const local=new Map(stickerIndex().map(item=>[item.id,item]));
  const items=shared.map(item=>({...item,id:'sticker:'+item.id}));
  const synced=new Set(items.map(item=>item.id));
  items.push(...[...local.values()].filter(item=>!synced.has(item.id)));
  for(const pack of new Set(['全部',...items.map(item=>item.pack||'我的表情')])){
   const chip=document.createElement('button');chip.type='button';chip.textContent=pack;
   chip.setAttribute('aria-pressed',String(pack===category));chip.onclick=()=>{category=pack;paint()};categories.append(chip);
  }
  const needle=search.value.trim().toLowerCase();
  const matches=items.filter(item=>(category==='全部'||category===(item.pack||'我的表情'))&&
   [item.name,item.description,item.pack,...(item.tags||[])].join(' ').toLowerCase().includes(needle));
  status.textContent=matches.length?'':needle?'没有匹配的表情包':managing?'可添加图片或导入已有 ZIP。':'在「设置 → 表情包」添加后即可选用。';
  for(const item of matches){
   const tile=document.createElement('button');tile.type='button';tile.setAttribute('aria-label',(managing?'编辑梗概 ':'选择 ')+item.name);
   const img=document.createElement('img');img.alt=item.name;img.loading='lazy';tile.append(img);grid.append(tile);
   tile.title=[item.name,...(item.tags||[])].join(' · ');
   const load=item.attachment
    ?window.EmoiRelay.media(item.attachment)
    :mediaStore(item.id).then(blob=>{if(!blob||!tile.isConnected)return '';const url=URL.createObjectURL(blob);urls.add(url);return url});
   void load.then(url=>{if(url&&tile.isConnected)img.src=url}).catch(()=>{});
   tile.onclick=async()=>{
    if(managing){
     editSticker(item);
    }else if(item.attachment){
     onSelect({kind:'sticker',sharedId:item.attachment.url.split('/').pop()});dialog.close();
    }else{
     const blob=await mediaStore(item.id);
     if(blob){onSelect(new File([blob],item.name,{type:blob.type}));dialog.close()}
    }
   };
  }
 }
 async function addImage(image,name,pack){
  if(!imageTypes.has(image.type)||!image.size||image.size>10*1024*1024)throw Error('请选择 10 MB 内的图片');
  const entries=stickerIndex();
  const bytes=await crypto.subtle.digest('SHA-256',await image.arrayBuffer());
  const id='sticker:'+Array.from(new Uint8Array(bytes),n=>n.toString(16).padStart(2,'0')).join('');
  if(entries.some(item=>item.id===id&&item.pack===pack))return;
  await mediaStore(id,image);
  localStorage.setItem(stickerKey,JSON.stringify([...entries,{id,name,pack}]));
 }
 file.onchange=async()=>{
  const selected=[...file.files];file.value='';add.disabled=true;status.textContent='正在导入…';
  try{
   for(const image of selected){
    if(!image.name.toLowerCase().endsWith('.zip')){await addImage(image,image.name,'我的表情');continue}
    if(!window.EmoiRelay?.enabled)throw Error('导入 ZIP 需要先连接 Émoi');
    await window.EmoiRelay.request('/emoi/v2/stickers/import-zip',{method:'POST',body:image,timeout:60000});
   }
   if(dialog.open){category='全部';paint();status.textContent='表情包已导入'}
   await updateShared();
  }catch(error){if(dialog.open){paint();status.textContent=error.message}}
  finally{add.disabled=false}
 };
 dialog.addEventListener('close',()=>urls.forEach(url=>URL.revokeObjectURL(url)),{once:true});
 search.oninput=paint;dialog.append(header,search,categories,controls,status,grid);dialog.showModal();paint();void updateShared();
 return dialog;
}
function button(label,glyph,action,className='ep-im-more'){
 const el=document.createElement('button');el.type='button';el.className=className;
 el.setAttribute('aria-label',label);el.title=label;el.innerHTML=icon(glyph);el.onclick=action;
 return el;
}
function dialogFor(title,{persistent=false}={}){
 const dialog=document.createElement('dialog');dialog.className='ep-edit-dialog ep-im-tool';
 const heading=document.createElement('h2');heading.textContent=title;
 const close=document.createElement('button');close.type='button';close.className='ep-home-control';close.textContent='关闭';
 close.onclick=()=>dialog.close();dialog.setAttribute('aria-label',title);
 dialog.append(heading);document.body.append(dialog);
 if(!persistent)dialog.addEventListener('close',()=>dialog.remove(),{once:true});
 return {dialog,close};
}
async function captureSnapshot(type, onReady){
 const screen=type==='screen',capture=screen?'getDisplayMedia':'getUserMedia';
 const devices=navigator.mediaDevices;
 if(!devices?.[capture])return;
 const title=screen?'屏幕快照':'摄像头快照';
 const {dialog,close}=dialogFor(title);
 dialog.classList.add('ep-snapshot');
 const preview=document.createElement('video');preview.muted=true;preview.playsInline=true;preview.autoplay=true;
 const status=document.createElement('p');status.setAttribute('role','status');
 status.textContent=screen?'请选择要截取的屏幕或窗口。':'请选择是否允许使用摄像头。';
 const take=document.createElement('button');take.type='button';take.textContent='截取并加入草稿';take.disabled=true;
 const actions=document.createElement('div');actions.className='ep-native-actions';actions.append(take,close);
 dialog.append(preview,status,actions);
 let stream;
 function stop(){
  stream?.getTracks().forEach(track=>track.stop());preview.srcObject=null;
  document.removeEventListener('visibilitychange',visibility);
 }
 function visibility(){if(document.hidden&&stream&&dialog.open)dialog.close()}
 dialog.addEventListener('close',stop,{once:true});
 dialog.showModal();
 try{
  stream=await devices[capture](screen?{video:true,audio:false}:{video:{facingMode:{ideal:'environment'}},audio:false});
  if(!dialog.open){stop();return}
  document.addEventListener('visibilitychange',visibility);
  const track=stream.getVideoTracks()[0];
  if(!track||track.readyState!=='live'){stop();status.textContent='没有可用的画面。';return}
  track.addEventListener('ended',()=>{if(dialog.open)dialog.close()},{once:true});
  preview.srcObject=stream;
  await preview.play();
  if(!dialog.open)return;
  take.disabled=false;status.textContent='确认画面后，截取一张加入草稿。';
 }catch{
  stop();if(dialog.open)status.textContent='没有打开画面。请检查权限或重试。';
 }
 take.onclick=()=>{
  if(!preview.videoWidth||!preview.videoHeight){status.textContent='画面还未准备好。';return}
  take.disabled=true;
  const canvas=document.createElement('canvas');
  const scale=Math.min(1,1440/Math.max(preview.videoWidth,preview.videoHeight));
  canvas.width=Math.max(1,Math.round(preview.videoWidth*scale));canvas.height=Math.max(1,Math.round(preview.videoHeight*scale));
  canvas.getContext('2d').drawImage(preview,0,0,canvas.width,canvas.height);
  stop();
  canvas.toBlob(blob=>{
   if(!dialog.open)return;
   if(!blob){status.textContent='快照保存失败，请重新打开。';return}
   dialog.close();onReady(blob);
  },'image/jpeg',.88);
 };
}
function captureVideo(onReady){
 const {dialog,close}=dialogFor('录制短视频');
 dialog.classList.add('ep-snapshot');
 const preview=document.createElement('video');preview.muted=true;preview.playsInline=true;preview.autoplay=true;
 const status=document.createElement('p');status.setAttribute('role','status');
 const record=document.createElement('button');record.type='button';record.disabled=true;record.textContent='开始录制';
 const actions=document.createElement('div');actions.className='ep-native-actions';actions.append(record,close);
 dialog.append(preview,status,actions);dialog.showModal();
 status.textContent='开启摄像头后，可录制最长 12 秒的画面。加入草稿后由你点发送。';
 let stream,recorder,timer,blobURL,chunks=[],size=0,failed=false,closed=false;
 function release(){
  clearTimeout(timer);
  stream?.getTracks().forEach(track=>track.stop());preview.srcObject=null;
 }
 function visibility(){if(document.hidden&&dialog.open)dialog.close()}
 document.addEventListener('visibilitychange',visibility);
 dialog.addEventListener('close',()=>{
  closed=true;document.removeEventListener('visibilitychange',visibility);
  if(recorder?.state==='recording')recorder.stop();
  release();if(blobURL)URL.revokeObjectURL(blobURL);
 },{once:true});
 void navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:640},height:{ideal:480}},audio:false}).then(feed=>{
  stream=feed;
  if(closed||!dialog.open||document.hidden){release();return}
  preview.srcObject=feed;record.disabled=false;
 }).catch(()=>{
  if(dialog.open)status.textContent='摄像头未打开，请检查系统权限。';
 });
 const finish=()=>{clearTimeout(timer);if(recorder?.state==='recording')recorder.stop()};
 record.onclick=()=>{
  if(recorder?.state==='recording'){finish();return}
  try{
   const preferred=[...videoTypes.keys()].find(mime=>MediaRecorder.isTypeSupported(mime));
   recorder=new MediaRecorder(stream,{...(preferred?{mimeType:preferred}:{}),videoBitsPerSecond:1_000_000});
   recorder.ondataavailable=event=>{
    if(closed||!event.data.size)return;
    size+=event.data.size;
    if(size>MAX_MEDIA_BYTES){failed=true;status.textContent='视频超过 8 MB，请缩短后重新录制。';finish();return}
    chunks.push(event.data);
   };
   recorder.onerror=()=>{
    failed=true;record.disabled=true;
    status.textContent='录制失败，请关闭后重试。';finish();release();
   };
   recorder.onstop=()=>{
    release();
    if(closed||!dialog.open)return;
    record.disabled=true;
    const mime=(recorder.mimeType||chunks[0]?.type||'').split(';')[0].toLowerCase();
    if(failed)return;
    if(!chunks.length||!videoTypes.has(mime)){status.textContent='没有录到可发送的视频。';return}
    const clip=new Blob(chunks,{type:mime});chunks=[];
    blobURL=URL.createObjectURL(clip);preview.autoplay=false;preview.controls=true;preview.src=blobURL;
    status.textContent='检查画面后，可放入聊天草稿。';
    record.textContent='加入草稿';record.disabled=false;
    record.onclick=()=>{dialog.close();onReady(clip)};
   };
   recorder.start(500);timer=setTimeout(finish,12000);record.textContent='结束录制';
   status.textContent='正在录制画面，12 秒后自动结束。';
  }catch{
   release();record.disabled=true;status.textContent='此设备未能开始录制。';
  }
 };
 return dialog;
}
let activeCall=null;
function draggable(handle, element, bounds){
 handle.addEventListener('pointerdown',event=>{
  if(event.button!==0||event.target.closest('button'))return;
  const origin=element.getBoundingClientRect(), area=bounds();
  handle.setPointerCapture(event.pointerId);
  function move(next){
   const x=Math.min(Math.max(origin.left-area.left+next.clientX-event.clientX,0),Math.max(0,area.width-origin.width));
   const y=Math.min(Math.max(origin.top-area.top+next.clientY-event.clientY,0),Math.max(0,area.height-origin.height));
   element.style.inset='auto';element.style.left=x+'px';element.style.top=y+'px';
  }
  handle.addEventListener('pointermove',move);
  handle.addEventListener('lostpointercapture',()=>handle.removeEventListener('pointermove',move),{once:true});
 });
}
function openCall(item,initialMode,endpoint,members=[]){
 if(activeCall){activeCall();return}
 const participants=members.length?members:[item];
 const dialog=document.createElement('dialog');dialog.className='ep-im-call';
 dialog.setAttribute('aria-label','通话');
 const heading=document.createElement('div');heading.className='ep-call-heading';
 const name=document.createElement('strong');name.textContent=item.name||'联系人';
 const status=document.createElement('p');status.setAttribute('role','status');heading.append(status,name);
 const camera=document.createElement('div');camera.className='ep-call-camera';
 const turns=document.createElement('div');turns.className='ep-call-turns';
 const exchange=document.createElement('form');exchange.className='ep-call-exchange';
 const utterance=document.createElement('input');utterance.placeholder='说一句，或输入文字';utterance.setAttribute('aria-label','通话内容');
 const send=document.createElement('button');send.type='submit';send.className='ep-home-control';send.textContent='发送';
 const response=document.createElement('p');response.className='ep-call-response';response.setAttribute('aria-live','polite');
 const audio=document.createElement('audio');audio.hidden=true;
 let queue=[],playback=0,playing=false,activeTurn=null;
 const stage=document.createElement('div');stage.className='ep-call-stage';
 const resumeAudio=button('播放回复','play',()=>void playReply(),'ep-call-resume-audio');resumeAudio.hidden=true;
 const interrupt=button('停一下','stop',()=>void interruptReply(),'ep-home-control ep-call-interrupt');
 const interruptMini=button('停一下','stop',()=>void interruptReply(),'ep-call-control ep-call-interrupt-mini');
 interrupt.textContent='停一下';interrupt.hidden=true;
 interruptMini.hidden=true;
 const updateInterrupt=()=>{
  interrupt.hidden=interruptMini.hidden=!activeTurn?.id&&!playing;
  interrupt.disabled=interruptMini.disabled=!!activeTurn?.stopping;
 };
 function stopPlayback(){
  playback++;queue=[];playing=false;
  audio.pause();audio.removeAttribute('src');resumeAudio.hidden=true;
  updateInterrupt();
 }
 async function playReply(revision=playback){
  try{await audio.play();if(revision===playback)resumeAudio.hidden=true}
  catch{if(dialog.open&&revision===playback)resumeAudio.hidden=false}
 }
 audio.onended=()=>{resumeAudio.hidden=true;void nextReply()};
 audio.onerror=()=>{if(dialog.open&&playing)void nextReply()};
 async function nextReply(revision=playback){
  while(queue.length&&dialog.open&&revision===playback){
   const row=queue.shift();
   response.textContent=(members.length?(participants.find(person=>person.id===row.contact_id)?.name||'成员')+'：':'')+row.text;
   if(row.attachment?.kind!=='voice')continue;
   try{
    playing=true;updateInterrupt();
    const source=await relay.media(row.attachment);
    if(!dialog.open||revision!==playback)return;
    audio.src=source;await playReply(revision);return;
   }catch{if(revision!==playback)return}
  }
  if(revision===playback){playing=false;updateInterrupt()}
 }
 const mic=button('开始听写','wave',()=>listen(),'ep-call-control');
 const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
 const [engine,abort]=[Recognition?new Recognition():null,new AbortController()];
 const relay=window.EmoiRelay;
 let busy=false,listening=false,serverAsr=false,micCapture=null,voiceDraft=null;
 function setCallBusy(value){
  busy=value;send.disabled=value;mic.disabled=value&&!activeTurn?.id;
 }
 function stopRemote(id,keepalive=false){
  return relay.request(endpoint.replace(/\/messages$/,'/reply-control'),{
   method:'POST',body:JSON.stringify({action:'stop',call_message_id:id}),keepalive,timeout:5000,
  });
 }
 async function interruptReply(){
  const turn=activeTurn;
  stopPlayback();
  if(!turn?.id||turn.stopping)return;
  turn.stopping=true;updateInterrupt();
  try{
   await stopRemote(turn.id);
   if(activeTurn===turn){
    activeTurn=null;turn.poll.abort();setCallBusy(false);status.textContent='已打断 · 通话中';
   }
  }catch(error){if(dialog.open)status.textContent=error.message||'暂时无法停止回复'}
  finally{turn.stopping=false;updateInterrupt()}
 }
 if(engine){
  engine.lang='zh-CN';engine.interimResults=false;
  engine.onstart=()=>{listening=true;mic.setAttribute('aria-pressed','true');status.textContent='正在听…'};
  engine.onend=()=>{listening=false;mic.setAttribute('aria-pressed','false');if(!busy&&status.textContent==='正在听…')status.textContent='通话中'};
  engine.onerror=()=>{status.textContent='听写不可用，可输入文字继续'};
  engine.onresult=event=>{if(!dialog.open)return;utterance.value=event.results[0][0].transcript;exchange.requestSubmit()};
 }
 async function listen(){
  if(!ready)return;
  if(activeTurn?.id)await interruptReply();
  if(busy||!dialog.open)return;
  if(serverAsr&&window.MediaRecorder&&navigator.mediaDevices?.getUserMedia){
   if(micCapture){micCapture.stop();return}
   stopPlayback();mic.disabled=true;
   let inputStream;
   try{
    inputStream=await navigator.mediaDevices.getUserMedia({audio:true});
    if(!dialog.open){inputStream.getTracks().forEach(track=>track.stop());return}
    const type=[...audioTypes.keys()].find(format=>MediaRecorder.isTypeSupported(format));
    if(!type)throw Error('没有可用的录音格式');
    const recorder=new MediaRecorder(inputStream,{mimeType:type}),chunks=[];
    recorder.ondataavailable=event=>{if(event.data.size)chunks.push(event.data)};
    const stop=()=>{if(recorder.state==='recording')recorder.stop()};
    recorder.onstop=()=>{
     clearTimeout(timer);inputStream.getTracks().forEach(track=>track.stop());
     micCapture=null;mic.setAttribute('aria-pressed','false');send.disabled=false;
     if(!dialog.open)return;
     const blob=new Blob(chunks,{type});
     if(!blob.size||blob.size>MAX_MEDIA_BYTES){status.textContent='录音为空或过大，请再试';return}
     voiceDraft=new File([blob],'call-audio.'+audioTypes.get(type),{type});
     exchange.requestSubmit();
    };
    recorder.onerror=()=>{chunks.length=0;stop()};
    recorder.start();const timer=setTimeout(stop,15000);
    micCapture={stop};send.disabled=true;mic.setAttribute('aria-pressed','true');
    status.textContent='麦克风录音中 · 再点一次发送';
   }catch(error){
    inputStream?.getTracks().forEach(track=>track.stop());
    if(dialog.open)status.textContent=error.message||'无法打开麦克风';
   }finally{mic.disabled=false}
   return;
  }
  if(!engine){status.textContent='尚无可用语音转写，可输入文字继续';utterance.focus();return}
  try{
   if(listening)engine.stop();
   else{stopPlayback();engine.start()}
  }catch{}
 }
 let clipRequested=false;
 async function callClip(){
  const mime=[...videoTypes.keys()].find(type=>MediaRecorder.isTypeSupported(type));
  if(!mime||!stream)throw Error('当前设备无法录制短视频');
  const recorder=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:1200000});
  const chunks=[];
  const blob=await new Promise((resolve,reject)=>{
   recorder.ondataavailable=event=>{if(event.data.size)chunks.push(event.data)};
   recorder.onstop=()=>{clearTimeout(timer);abort.signal.removeEventListener('abort',stop);resolve(new Blob(chunks,{type:mime}))};
   recorder.onerror=()=>{clearTimeout(timer);abort.signal.removeEventListener('abort',stop);reject(Error('通话视频录制失败'))};
   const stop=()=>{if(recorder.state!=='inactive')recorder.stop()};
   recorder.start();
   const timer=setTimeout(stop,3400);
   abort.signal.addEventListener('abort',stop,{once:true});
  });
  if(!dialog.open)return undefined;
  if(!blob.size||blob.size>MAX_MEDIA_BYTES)throw Error('未录到可发送的短视频');
  const file=new File([blob],'call-clip.'+videoTypes.get(mime),{type:mime});
  const uploaded=await relay.upload(file);
  return {kind:'video',id:uploaded.url.split('/').pop()};
 }
 async function frame(){
  if(mode!=='video'||!stream||!video.videoWidth)return undefined;
  const canvas=document.createElement('canvas');
  canvas.width=Math.min(768,video.videoWidth);canvas.height=Math.round(canvas.width*video.videoHeight/video.videoWidth);
  canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
  const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.8));
  if(!blob)throw Error('当前画面未能截取');
  const file=new File([blob],'call-frame.jpg',{type:'image/jpeg'});
  const result=await relay.upload(file);
  return {kind:'image',id:result.url.split('/').pop()};
 }
 exchange.append(utterance,send);exchange.hidden=true;
 exchange.onsubmit=async event=>{
  event.preventDefault();
  const withClip=clipRequested;clipRequested=false;
  const text=withoutEmoji(utterance.value).trim()||(withClip?'看看这段视频。':'');
  if((!text&&!voiceDraft)||busy||micCapture||!dialog.open)return;
  const recordingFile=voiceDraft;voiceDraft=null;
  const turn={id:null,poll:new AbortController(),stopping:false};activeTurn=turn;
  setCallBusy(true);stopPlayback();
  status.textContent=withClip?'正在录制约 3 秒画面…':'等待对方回复…';
  const callMode=mode;
  try{
   let attachment;
   if(recordingFile){
    const uploaded=await relay.upload(recordingFile);
    attachment={kind:'voice',id:uploaded.url.split('/').pop()};
   }else attachment=withClip?await callClip():await frame();
   if(!dialog.open)return;
   const result=await relay.request(endpoint,{method:'POST',body:JSON.stringify({
    text,attachment,nonce:crypto.randomUUID(),voice_reply:true,call_mode:callMode
   })});
   if(!result.model_dispatched)throw Error('请给联系人绑定可用的回复模型');
   turn.id=result.message.id;
   if(!dialog.open){void stopRemote(turn.id,true).catch(()=>{});return}
   updateInterrupt();mic.disabled=false;
   utterance.value='';
   const deadline=Date.now()+105000;
   while(dialog.open&&activeTurn===turn&&Date.now()<deadline){
    let state;
    try{
     state=await relay.request(endpoint+'?reply_to='+encodeURIComponent(turn.id),{signal:turn.poll.signal,timeout:6000});
    }catch(error){
     if(turn.poll.signal.aborted||error.status===401||error.status===404)throw error;
     status.textContent='连接暂时中断，正在恢复当前轮次…';
     await new Promise(resolve=>setTimeout(resolve,1800));continue;
    }
    if(!dialog.open||activeTurn!==turn)return;
    const submitted=state.messages.find(row=>row.id===turn.id);
    if(!turn.stopping&&submitted?.delivery!=='replying'){
     if(submitted?.delivery==='stopped'){status.textContent='已打断 · 通话中';return}
     queue=state.messages.filter(row=>row.author==='contact');
     if(!queue.length)throw Error('对方未能回复，请检查联系人的模型');
     status.textContent='通话中';void nextReply();return;
    }
    await new Promise(resolve=>setTimeout(resolve,1400));
   }
   if(dialog.open&&activeTurn===turn)throw Error('回复等待超时，可回聊天查看');
  }catch(error){if(dialog.open&&activeTurn===turn)status.textContent=error.message||'通话暂时不可用'}
  finally{if(activeTurn===turn){activeTurn=null;setCallBusy(false);updateInterrupt()}}
 };
 const video=document.createElement('video');video.autoplay=true;video.playsInline=true;video.muted=true;
 const flip=button('翻转摄像头','video',()=>{facing=facing==='user'?'environment':'user';void startCamera()},'ep-call-flip');
 flip.textContent='翻转';
 camera.append(video,flip);
 const controls=document.createElement('div');controls.className='ep-call-controls';
 const videoToggle=button('切换视频','video',()=>{if(!busy)setMode(mode==='video'?'voice':'video')},'ep-call-control');
 const minimize=button('缩小为浮窗','minimize',()=>setMinimized(true),'ep-call-control');
 const end=button('结束','close',endCall,'ep-call-control ep-call-end');
 const mini= document.createElement('div');mini.className='ep-call-mini-controls';
 const restore=button('返回通话','expand',()=>setMinimized(false),'ep-call-control');
 const endMini=button('结束通话','close',endCall,'ep-call-control ep-call-end');
 const miniName=document.createElement('span');miniName.textContent=name.textContent;
 mini.append(miniName,interruptMini,restore,endMini);
 const clipButton=button('发送三秒视频','video',()=>{
  if(busy||!ready||!stream)return;
  clipRequested=true;exchange.requestSubmit();
 },'ep-call-control');
 clipButton.textContent='短片';
 controls.append(minimize,mic,videoToggle,clipButton,end);
 turns.append(response,audio,resumeAudio,interrupt,exchange);
 dialog.append(stage,heading,camera,turns,controls,mini);document.body.append(dialog);
 draggable(camera,camera,()=>dialog.getBoundingClientRect());
 draggable(mini,dialog,()=>({left:0,top:0,width:document.documentElement.clientWidth,height:window.visualViewport?.height||window.innerHeight}));
 function setMinimized(value){
  if(dialog.hasAttribute('data-minimized')===value)return;
  dialog.close();dialog.removeAttribute('style');camera.removeAttribute('style');
  dialog.toggleAttribute('data-minimized',value);
  if(value)dialog.show();else dialog.showModal();
  if(stream)void video.play().catch(()=>{});
 }
 function endCall(){
  const turn=activeTurn;activeTurn=null;
  if(turn?.id&&!turn.stopping)void stopRemote(turn.id,true).catch(()=>{});
  turn?.poll.abort();abort.abort();engine?.abort();micCapture?.stop();stopPlayback();
  stopCamera();dialog.close();dialog.remove();activeCall=null;
 }
 dialog.addEventListener('cancel',event=>{event.preventDefault();endCall()});
 activeCall=()=>setMinimized(false);
 let facing='user',mode,stream,ticket=0;
 function stopCamera(){
  ticket++;stream?.getTracks().forEach(track=>track.stop());stream=null;video.srcObject=null;
 }
 async function startCamera(){
  stopCamera();const request=ticket;
  status.textContent='正在打开本机摄像头…';
  try{
   const next=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:facing}},audio:false});
   if(ticket!==request||!dialog.open){next.getTracks().forEach(track=>track.stop());return}
   stream=next;video.srcObject=stream;
   status.textContent=ready?'视频通话 · 发送时共享当前画面':'本机视频预览';
  }catch{
   if(ticket===request)status.textContent='无法打开摄像头，请检查权限';
  }
 }
 function setMode(next){
  mode=next;dialog.dataset.mode=mode;camera.hidden=mode!=='video';
  clipButton.hidden=mode!=='video'||!window.MediaRecorder;
  stage.replaceChildren();stage.toggleAttribute('data-group',participants.length>1&&mode==='video');
  for(const person of (mode==='video'?participants:participants.slice(0,1))){
   const tile=document.createElement('div');tile.className='ep-call-participant';
   const label=document.createElement('span');label.textContent=person.name;tile.append(label);stage.append(tile);
   const profile=person.profile||{};
   const background=profile[mode+'_background']||profile.character||profile.avatar;
   if(background&&relay?.enabled)void relay.media(background).then(url=>{
    if(tile.isConnected)tile.style.backgroundImage='linear-gradient(transparent 65%,#101d2799),url('+JSON.stringify(url)+')';
   }).catch(()=>{});
  }
  videoToggle.setAttribute('aria-pressed',String(mode==='video'));
  if(mode==='video')void startCamera();
  else{stopCamera();status.textContent=ready?'语音通话 · 点波形开始说话':'正在检查联系人连接…'}
 }
 let ready=false;
 mic.disabled=true;
 dialog.showModal();setMode(initialMode);
 void (async()=>{
  try{
   if(!endpoint||!relay?.enabled)throw Error('请先连接 Émoi 服务器并绑定联系人模型');
   const state=await relay.request(endpoint+'?limit=1',{signal:abort.signal});
   if(!state.model_connected)throw Error('请给联系人绑定回复模型');
   if(!dialog.open)return;
   ready=true;serverAsr=state.voice_transcription===true;exchange.hidden=false;mic.disabled=false;
   status.textContent=mode==='video'?'视频通话 · 发送时共享当前画面':'语音通话 · 点波形开始说话';
  }catch(error){if(dialog.open)status.textContent=error.message}
 })();
}
function mmss(seconds){
 const n=Number.isFinite(seconds)?Math.max(0,Math.floor(seconds)):0;
 return Math.floor(n/60)+':'+String(n%60).padStart(2,'0');
}
let playingBubble=null;
function voicePlayer(source,duration,segments=[]){
 let index=0,disposed=false;
 const nextPart=async()=>{
  if(++index>=segments.length){
   index=0;audio.src=source;paint();return;
  }
  try{
   const url=await window.EmoiRelay.media(segments[index]);
   if(!shell.isConnected||disposed)return;
   audio.src=url;await audio.play();
  }catch{time.textContent='后续语音载入失败'}
 };
 const shell=document.createElement('div');shell.className='ep-voice-player';
 const audio=document.createElement('audio');audio.preload='metadata';audio.src=source;
 const time=document.createElement('span');time.className='ep-voice-time';time.textContent=mmss(duration);
 const wave=document.createElement('span');wave.className='ep-voice-wave';wave.setAttribute('aria-hidden','true');
 const play=button('播放语音','play',async()=>{
  if(!audio.paused){audio.pause();return}
  if(playingBubble&&playingBubble!==audio)playingBubble.pause();
  playingBubble=audio;
  try{await audio.play()}catch{time.textContent='无法播放'}
 },'ep-voice-play');
 function paint(){
  play.innerHTML=icon(audio.paused?'play':'pause');
  play.setAttribute('aria-label',audio.paused?'播放语音':'暂停语音');
  const total=Number.isFinite(audio.duration)?audio.duration:duration;
  time.textContent=mmss(audio.paused||!total?total:total-audio.currentTime);
  wave.style.setProperty('--played',(total?100*audio.currentTime/total:0)+'%');
 }
 for(const event of ['loadedmetadata','play','pause','ended','timeupdate'])audio.addEventListener(event,paint);
 if(segments.length>1)audio.addEventListener('ended',()=>void nextPart());
 audio.addEventListener('emptied',()=>{if(!shell.isConnected)disposed=true});
 shell.append(play,wave,time,audio);return shell;
}
function renderAttachment(bubble,attachment,registerURL,grouped=false){
 if(attachment.kind==='collection'){
  const group=document.createElement('div');group.className='ep-im-media-collection';bubble.append(group);
  const items=Array.isArray(attachment.items)?attachment.items:[];
  const visual=items.filter(item=>item&&['image','video'].includes(item.kind));
  if(visual.length){
   const browse=button('浏览媒体','photo',()=>openMediaGallery(visual.map(item=>({attachment:item})),registerURL),'ep-space-action');
   browse.textContent='浏览 '+visual.length+' 项媒体';group.append(browse);
  }
  for(const item of items)if(item&&['image','video','voice'].includes(item.kind)){
   const cell=document.createElement('div');cell.className='ep-im-media-cell';group.append(cell);
   renderAttachment(cell,item,registerURL,true);
  }
  return;
 }
 if(attachment.kind==='location'){
  const link=document.createElement('a');link.className='ep-im-location';link.textContent='查看位置';
  const coords=encodeURIComponent(attachment.latitude+','+attachment.longitude);
  link.href='https://maps.apple.com/?ll='+coords;link.target='_blank';link.rel='noopener noreferrer';
  bubble.append(link);return;
 }
 const isVoice=attachment.kind==='voice',isVideo=attachment.kind==='video';
 const media=isVoice?null:document.createElement(isVideo?'video':'img');
 if(isVideo){media.controls=true;media.preload='metadata';media.playsInline=true}
 else if(media){media.alt=mediaLabels[attachment.kind]||'聊天图片';media.decoding='async';media.loading='lazy'}
 const status=document.createElement('span');status.textContent='正在载入'+mediaLabels[attachment.kind]+'…';
 bubble.append(status);
 const load=attachment.localId?mediaStore(attachment.localId).then(blob=>{
  if(!blob)throw new Error('找不到本机附件');
  return registerURL(attachment.localId,blob);
 }):window.EmoiRelay?.enabled?window.EmoiRelay.media(attachment):Promise.reject();
 load.then(url=>{
  if(!bubble.isConnected||!url)return;
  let content=isVoice?voicePlayer(url,attachment.duration,attachment.segments):media;
  if(attachment.kind==='image'&&!grouped){
   content=button('查看大图','photo',()=>openMediaGallery([{attachment}],registerURL),'ep-im-image-preview');
   content.replaceChildren(media);
  }
  if(attachment.url||attachment.localId){
   const open=document.createElement('a');open.className='ep-im-original';open.textContent='保存原件';
   open.href=url;open.download=attachment.original_name||attachment.url?.split('/').pop()||'attachment';bubble.append(open);
  }
  if(!isVoice){
   media.addEventListener('error',()=>{
    const failed=document.createElement('span');failed.textContent='此设备无法预览'+mediaLabels[attachment.kind];content.replaceWith(failed);
   },{once:true});
   media.src=url;
  }
  status.replaceWith(content);
 })
  .catch(()=>{status.textContent=mediaLabels[attachment.kind]+'暂不可用'});
 if(grouped&&isVoice&&attachment.transcript){
  const notes=document.createElement('details');notes.className='ep-im-transcript';
  const summary=document.createElement('summary');summary.textContent='转文字';
  const text=document.createElement('p');text.textContent=attachment.transcript;notes.append(summary,text);bubble.append(notes);
 }
}
function openMediaGallery(initial,registerURL,endpoint=''){
 const {dialog,close}=dialogFor('会话媒体');dialog.classList.add('ep-im-gallery');
 const stage=document.createElement('div'),bar=document.createElement('div');bar.className='ep-native-actions';
 const status=document.createElement('p');status.setAttribute('role','status');
 const album=document.createElement('select');album.setAttribute('aria-label','目标相册');album.hidden=true;
 const picks=new Set();let entries=initial.slice(),index=0,before='',loading=false,started=!endpoint,saving=false;
 const previous=button('上一项','back',()=>{index--;paint()},'ep-space-action');
 const next=button('下一项','back',async()=>{
  const wanted=entries.length?index+1:0;
  if(wanted===entries.length&&(!started||before))await load();
  if(dialog.open&&wanted<entries.length){index=wanted;paint()}
 },'ep-space-action');
 previous.textContent='上一项';next.textContent='下一项';
 const select=button('选入相册','photo',()=>{
  const id=photoId();if(!id)return;
  if(picks.has(id))picks.delete(id);else if(picks.size<8)picks.add(id);else{status.textContent='每次最多选择 8 张照片';return}
  syncSelection();
 },'ep-space-action');
 const save=button('保存所选到相册','photo',async()=>{
  saving=true;syncSelection();
  try{
   if(album.hidden){
    const {albums}=await window.EmoiRelay.request('/emoi/v2/albums');
    if(!dialog.open)return;
    if(!albums.length)throw Error('请先在相册里建一个相簿。');
    album.replaceChildren(new Option('选择相簿',''),...albums.map(item=>new Option(item.name,item.id)));album.hidden=false;
    status.textContent='选择相簿后再点保存。';return;
   }
   if(!album.value)throw Error('请选择相簿。');
   const receipt=await window.EmoiAlbums.saveBatch(album.value,[...picks]);
   picks.clear();status.textContent='已保存 '+receipt.created+' 张，已有 '+receipt.already_saved+' 张。';
  }catch(error){status.textContent=error.message}
  finally{saving=false;syncSelection()}
 },'ep-space-action');
 function photoId(){
  const item=entries[index]?.attachment;
  return item?.kind==='image'?/^\/uploads\/(att-[A-Za-z0-9_-]{14}\.(?:jpg|jpeg|png|webp|gif|avif))$/.exec(item.url||'')?.[1]:'';
 }
 function syncSelection(){
  const id=photoId(),marked=picks.has(id);
  select.hidden=!id;select.disabled=saving;select.textContent=marked?'取消选择':'选入相册';select.setAttribute('aria-pressed',String(marked));
  save.disabled=saving||!picks.size;save.textContent='保存所选到相册'+(picks.size?'（'+picks.size+'）':'');
 }
 function paint(){
  for(const clip of stage.querySelectorAll('video'))clip.pause();
  stage.replaceChildren();
  const current=entries[index];
  previous.disabled=index<=0;next.disabled=loading||(started&&!before&&index+1>=entries.length);
  if(current){
   const label=document.createElement('p');label.textContent=(index+1)+' / '+entries.length+(before?' · 有更早的媒体':'')+
    (current.created_at?' · '+formatDate(current.created_at):'');stage.append(label);
   const media=document.createElement('div');stage.append(media);renderAttachment(media,current.attachment,registerURL,true);
  }
  syncSelection();
 }
 async function load(){
  if(loading||!endpoint||(started&&!before))return;
  loading=true;next.disabled=true;status.textContent='正在加载…';
  try{
   const page=await window.EmoiRelay.request(endpoint+(before?'?before='+encodeURIComponent(before):''));
   if(!dialog.open)return;
   entries=entries.concat(page.items);before=page.before||'';started=true;
   status.textContent=entries.length?'':'这段会话还没有照片或视频。';
  }catch(error){status.textContent=error.message}
  finally{loading=false;if(dialog.open)paint()}
 }
 bar.append(previous,next,select,album,save,close);dialog.append(stage,bar,status);
 dialog.addEventListener('close',()=>{for(const clip of stage.querySelectorAll('video'))clip.pause()},{once:true});
 dialog.showModal();paint();
 if(endpoint)void load();else if(!entries.length)status.textContent='这段会话还没有照片或视频。';
 return dialog;
}
const formatDate=iso=>new Date(iso).toLocaleString('zh-CN',{month:'long',day:'numeric',hour:'2-digit',minute:'2-digit'});
const deliveryLabels={
 historical:'从旧群导入',
 local_only:'仅保存在本机 · 尚未发送给 AI',
 stored_not_delivered:'已存入会话 · 未绑定回复模型',
 group_manual:'已发送 · 等待你点名',
 read_without_reply:'已读 · 暂未回复', replying:'等待 AI 回复…', partial:'部分成员未能回复',
 model_failed:'模型回复失败 · 请检查联系人绑定和 API 设置',
 interrupted:'回复因服务重启中断', stopped:'已停止回复 · 原消息已保存'
};
const obLabels={
 read:{read:'OB 已读取',empty:'OB 暂无本群档案命中',unsupported:'此 OB 不支持按群检索',unavailable:'OB 暂未读到数据'},
 memory:{saved:'已存长期记忆',unavailable:'长期记忆未确认'},
 archive:{pending:'OB 待归档',saved:'OB 已归档',retry:'OB 归档等待重试',cancelled:'OB 归档已取消',unbound:'未绑定 OB 空间',unsupported:'此 OB 空间未开放归档接口'}
};
function stockProposal(bubble,stock,answer){
 bubble.classList.add('ep-im-transfer');
 const label=document.createElement('strong');label.textContent='厨房库存建议';
 const detail=document.createElement('div');
 detail.textContent=stock.title+' · '+stock.amount+' → '+stock.new_amount+' '+stock.unit+' · '+
  ({fridge:'冷藏',freezer:'冷冻',pantry:'常温'}[stock.storage]||'厨房');
 const state=document.createElement('small');state.setAttribute('role','status');
 state.textContent=({pending:'待确认',applied:'已更新库存',dismissed:'已忽略'})[stock.state]||'';
 bubble.append(label,detail,state);
 if(stock.state!=='pending'||!answer)return;
 const controls=document.createElement('div');controls.className='ep-native-actions';
 const buttons=[];
 for(const [text,action] of [['确认更新','apply'],['忽略','dismiss']]){
  const control=document.createElement('button');control.type='button';
  control.className='ep-im-invite-accept';control.textContent=text;
  control.onclick=async()=>{
   buttons.forEach(button=>button.disabled=true);
   state.textContent='正在提交…';
   try{await answer(action)}
   catch(error){state.textContent=error.message;buttons.forEach(button=>button.disabled=false)}
  };
  buttons.push(control);controls.append(control);
 }
 bubble.append(controls);
}
function todoCard(bubble,task,answer){
 bubble.classList.add('ep-im-transfer');
 const title=document.createElement('strong');title.textContent=task.title;
 const time=task.trigger_at?new Date(task.trigger_at).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):[task.due,task.time].filter(Boolean).join(' ');
 const state=document.createElement('small');state.setAttribute('role','status');
 state.textContent=['共享待办',time,(task.editable?'':'发出时')+(task.done?'已完成':'未完成')].filter(Boolean).join(' · ');
 bubble.append(title,state);
 if(task.note){const note=document.createElement('div');note.textContent=task.note;bubble.append(note)}
 if(task.editable&&answer){
  const control=document.createElement('button');control.type='button';control.className='ep-im-invite-accept';
  control.textContent=task.done?'撤销完成':'标为完成';
  control.onclick=async()=>{
   control.disabled=true;
   try{await answer({done:!task.done,version:task.version})}
   catch(error){state.textContent=error.message}
   finally{control.disabled=false}
  };
  bubble.append(control);
 }
}
function songCard(bubble,song){
 bubble.classList.add('ep-im-transfer');
 bubble.dataset.media='track';
 const title=document.createElement('strong');title.textContent=song.title;
 const meta=document.createElement('small');meta.textContent=['单曲',song.artist].filter(Boolean).join(' · ');
 bubble.append(title,meta);
 if(song.note){const note=document.createElement('div');note.textContent=song.note;bubble.append(note)}
 const state=document.createElement('small');state.setAttribute('role','status');state.hidden=true;
 const audio=document.createElement('audio');audio.controls=true;audio.preload='none';audio.hidden=true;
 const play=document.createElement('button');play.type='button';play.className='ep-im-invite-accept';play.textContent='播放单曲';
 const link=document.createElement('a');link.target='_blank';link.rel='noopener noreferrer';link.textContent='在来源打开';link.hidden=true;
 play.onclick=async()=>{
  play.disabled=true;state.hidden=false;state.textContent='正在读取曲目…';
  try{
   const {item}=await window.EmoiRelay.request('/emoi/workspace/tracks/'+encodeURIComponent(song.track_id)+'/record');
   const result=await window.EmoiHomeFeatures.resolveTrack(item);
   if(!bubble.isConnected)return;
   state.hidden=true;
   if(result.source){const url=new URL(result.source);if(url.protocol==='https:'&&!url.username&&!url.password){link.href=url.href;link.hidden=false}}
   if(!result.url){
    state.hidden=false;state.textContent=link.hidden?'当前没有可播放的音频。':'可在来源页面听这首歌。';return;
   }
   audio.src=result.url;audio.hidden=false;play.hidden=true;
   await audio.play().catch(()=>{state.hidden=false;state.textContent='点播放器开始。'});
  }catch(error){state.textContent=error.message}
  finally{play.disabled=false}
 };
 bubble.append(play,audio,link,state);
}
// AionsHome chatroom.js 062c713, MIT. Use Émoi identity and message actions.
function crBubbleParts(raw, isUser = false) {
  const text = raw || '';
  if (isUser) {
    return window.ChatroomMarkdown?.splitUserBubbleParts
      ? window.ChatroomMarkdown.splitUserBubbleParts(text)
      : text.split(/\n+/).map(part => part.trim()).filter(Boolean);
  }
  return text.trim() ? [text] : [];
}

function crMessageContentItems(raw, isUser = false) {
  const items = [];
  const monologueRe = /[\[【]心里嘀咕[：:]\s*([^\]】]+?)[\]】]/g;
  for (const part of crBubbleParts(raw, isUser)) {
    let last = 0;
    let match;
    monologueRe.lastIndex = 0;
    while ((match = monologueRe.exec(part)) !== null) {
      const before = part.slice(last, match.index).trim();
      if (before) items.push({ type: 'bubble', text: before });
      const thought = (match[1] || '').trim();
      if (thought) items.push({ type: 'monologue', text: thought });
      last = monologueRe.lastIndex;
    }
    const tail = part.slice(last).trim();
    if (tail) items.push({ type: 'bubble', text: tail });
  }
  return items;
}

function messageBubble(msg,members,showName,registerURL,joinCall,answerCard){
 const row=document.createElement('article');row.className='ep-im-row ep-im-'+(msg.author==='human'?'mine':'theirs');
 if(msg.author==='contact'&&showName&&msg.attachment?.kind!=='routine_reminder'){
  const name=document.createElement('small');name.className='ep-im-sender';name.textContent=members.get(msg.contact_id)||'原群成员';row.append(name);
 }
 const bubble=document.createElement('div');bubble.className='ep-im-bubble';
 if(msg.scene_round){
  row.classList.add('ep-im-scene-message');
  const label=document.createElement('small');label.className='ep-im-scene-caption';label.textContent='亲密玩法 · 仅本会话';
  row.append(label);
 }
 if(msg.attachment?.kind==='routine_reminder'){
  const reminder=msg.attachment;
  bubble.classList.add('ep-im-transfer','ep-im-schedule');
  bubble.append(
   Object.assign(document.createElement('small'),{textContent:'日程提醒'}),
   Object.assign(document.createElement('strong'),{textContent:reminder.title}),
   Object.assign(document.createElement('time'),{textContent:reminder.day+' · '+reminder.start+'–'+reminder.end}));
  const open=document.createElement('button');open.type='button';open.className='ep-im-invite-accept';
  open.textContent='打开当天日程';
  open.onclick=()=>window.EmoiUiMode.openApp('routine',{day:reminder.day,routineId:reminder.routine_id});
  bubble.append(open);
 }else if(msg.attachment?.kind==='call_invite'){
  const label=msg.attachment.mode==='video'?'视频通话邀请':'语音通话邀请';
  const answered=msg.call_state==='accept'?'已接听':msg.call_state==='decline'?'已拒接':msg.call_state==='superseded'?'已替换':'';
  bubble.textContent=[label,withoutEmoji(msg.text||''),answered].filter(Boolean).join(' · ');
  if(joinCall&&!answered&&Date.now()-Date.parse(msg.created_at)<90000){
   const connect=button('接听',msg.attachment.mode==='video'?'video':'phone',async()=>{
    connect.disabled=true;
    try{
     await window.EmoiRelay.json('/emoi/v2/call-inbox/'+encodeURIComponent(msg.id),'PATCH',{action:'accept'});
     joinCall(msg.attachment.mode);
    }catch{connect.textContent='邀请已处理或已过期'}
   },'ep-im-invite-accept');
   connect.append(document.createTextNode('接听'));bubble.append(connect);
  }
 }else if(msg.attachment?.kind==='reading'){
  const reading=msg.attachment;
  const label=document.createElement('strong');
  label.textContent=reading.invite?'邀请共读《'+reading.title+'》 · '+reading.chapter:'共读《'+reading.title+'》';
  if(!reading.invite&&reading.end_para>reading.para)label.textContent+=' · 第 '+(reading.para+1)+'–'+(reading.end_para+1)+' 段';
  const quote=document.createElement('blockquote');quote.textContent=reading.excerpt;
  bubble.classList.add('ep-im-reading');bubble.append(label,quote,document.createTextNode(reading.question));
  if(typeof reading.book_id==='string'&&Number.isInteger(reading.para)){
   const feedback=document.createElement('small');feedback.setAttribute('role','status');
   const open=document.createElement('button');open.type='button';open.className='ep-im-invite-accept';open.textContent=reading.invite?'打开章节并继续共读':'打开原书段落';
   open.onclick=async()=>{
    open.disabled=true;feedback.textContent='';
    try{
     const records=await window.EmoiApp.loadWorkspaceRecords();
     if(bubble.isConnected)window.EmoiReading.openExcerpt(records.find(row=>row.kind==='book'&&row.id===reading.book_id),reading,msg.conversation_id);
    }catch(error){feedback.textContent=error.message}
    finally{open.disabled=false}
   };
   bubble.append(open,feedback);
  }
 }else if(msg.attachment?.kind==='reading_notes'){
  const collection=msg.attachment;
  const title=document.createElement('strong');title.textContent=collection.title;
  const details=document.createElement('details'),summary=document.createElement('summary');
  summary.textContent='《'+collection.book+'》 · '+collection.notes.length+' 条摘记';details.append(summary);
  const feedback=document.createElement('small');feedback.setAttribute('role','status');
  for(const note of collection.notes){
   const item=document.createElement('div');item.className='ep-reading-note-entry';
   const meta=document.createElement('small');meta.textContent=note.author+' · 第 '+(note.para+1)+' 段';
   const quote=document.createElement('blockquote');quote.textContent=note.quote;
   item.append(meta,quote);
   if(note.comment){const comment=document.createElement('p');comment.textContent=note.comment;item.append(comment)}
   const open=button('打开原书段落','info',async()=>{
    open.disabled=true;feedback.textContent='';
    try{
     const rows=await window.EmoiApp.loadWorkspaceRecords();
     if(bubble.isConnected)window.EmoiReading.openNoteOrigin(rows.find(row=>row.kind==='book'&&row.id===collection.book_id),note);
    }catch(error){feedback.textContent=error.message}
    finally{open.disabled=false}
   },'ep-im-invite-accept');
   open.textContent='打开原书段落';item.append(open);details.append(item);
  }
  bubble.classList.add('ep-im-reading');bubble.append(title,details,feedback);
  if(collection.message)bubble.append(document.createTextNode(collection.message));
 }else if(msg.attachment?.kind==='reading_review'){
  const review=msg.attachment,details=document.createElement('details'),title=document.createElement('summary');
  title.textContent='《'+review.title+'》 · '+review.author_name+'的读后感';
  const content=document.createElement('blockquote');content.textContent=review.content;
  details.append(title,content);bubble.classList.add('ep-im-reading');bubble.append(details);
  if(review.message)bubble.append(document.createTextNode(review.message));
  const open=button('打开书中读后感','info',async()=>{
   open.disabled=true;
   try{
    const records=await window.EmoiApp.loadWorkspaceRecords();
    if(!records.some(row=>row.id===review.book_id&&row.kind==='book'&&row.scope==='shared'))throw Error('原书已移出共享书架。');
    if(bubble.isConnected)window.EmoiUiMode.openApp('reading',{bookId:review.book_id,reviewId:review.review_id});
   }catch(error){status.textContent=error.message}
   finally{open.disabled=false}
  },'ep-im-invite-accept');
  const status=document.createElement('small');status.setAttribute('role','status');
  open.textContent='打开书中读后感';bubble.append(open,status);
 }else if(msg.attachment?.kind==='family_recap'){
  const recap=msg.attachment;
  const title=document.createElement('strong');title.textContent=recap.title;
  const details=document.createElement('details'),summary=document.createElement('summary');
  summary.textContent=recap.start+' 至 '+recap.end+' · '+recap.items.length+' 件事';
  const items=document.createElement('ul');
  for(const item of recap.items){
   const line=document.createElement('li');line.textContent=item.date+' · '+item.title;
   if(item.detail){const detail=document.createElement('small');detail.textContent=item.detail;line.append(detail)}
   items.append(line);
  }
  const open=button('打开家庭回顾','info',()=>window.EmoiUiMode.openApp('family',{recordId:recap.recap_id}),'ep-im-invite-accept');
  open.textContent='打开家庭回顾';
  details.append(summary,items);bubble.classList.add('ep-im-transfer','ep-im-family-recap');bubble.append(title,details,open);
  if(recap.message){const note=document.createElement('div');note.textContent=recap.message;bubble.append(note)}
 }else if(msg.attachment?.kind==='whisper'){
  const label=document.createElement('strong');label.textContent='悄悄话';
  const content=document.createElement('div');content.textContent=msg.text;
  bubble.append(label,content);
 }else if(msg.attachment?.kind==='pat'){
  bubble.textContent=msg.text||'拍拍';
 }else if(msg.attachment?.kind==='stock_proposal'){
  stockProposal(bubble,msg.attachment,answerCard? action=>answerCard({action}):null);
 }else if(msg.attachment?.kind==='wish'){
  const wish=msg.attachment;
  const title=document.createElement('strong');title.textContent=wish.title;
  const status=document.createElement('small');
  status.textContent=({active:'进行中',fulfilled:'已实现',released:'已放下'})[wish.status];
  if(!wish.editable)status.textContent+=' · 历史卡片';
  bubble.classList.add('ep-im-transfer');bubble.append(title,status);
  for(const value of [wish.detail,wish.note]){
   if(!value)continue;
   const text=document.createElement('p');text.className='ep-native-text';text.textContent=value;bubble.append(text);
  }
  const controls=document.createElement('div');controls.className='ep-native-actions';
  const open=document.createElement('button');open.type='button';open.className='ep-im-invite-accept';open.textContent='查看心愿';
  open.onclick=()=>window.EmoiUiMode.openApp('wish',{recordId:wish.wish_id});
  controls.append(open);bubble.append(controls);
  if(wish.editable&&answerCard){
   const feedback=document.createElement('small');feedback.setAttribute('role','status');bubble.append(feedback);
   const options=wish.status==='active'?[['标为实现','fulfilled'],['放下心愿','released']]:[['恢复进行中','active']];
   const choices=options.map(([label,next])=>{
    const choose=document.createElement('button');
    choose.type='button';choose.className='ep-im-invite-accept';choose.textContent=label;
    choose.onclick=async()=>{
     for(const item of choices)item.disabled=true;
     try{await answerCard({version:wish.version,status:next})}
     catch(error){feedback.textContent=error.message}
     finally{for(const item of choices)item.disabled=false}
    };
    return choose;
   });
   controls.prepend(...choices);
  }
 }else if(msg.attachment?.kind==='todo'){
  todoCard(bubble,msg.attachment,answerCard);
 }else if(msg.attachment?.kind==='track'){
  songCard(bubble,msg.attachment);
 }else if(msg.attachment?.kind==='cinema_mark'){
  const mark=msg.attachment;
  const title=document.createElement('strong');title.textContent=mark.title;
  const meta=document.createElement('small');
  const seconds=Math.floor(mark.at_ms/1000);
  meta.textContent=mark.film+' · '+String(Math.floor(seconds/60)).padStart(2,'0')+':'+String(seconds%60).padStart(2,'0');
  const open=button('打开影片时间点','play',()=>window.EmoiUiMode.openApp('cinema',{mark}),'ep-im-invite-accept');
  open.textContent='打开影片时间点';
  bubble.classList.add('ep-im-transfer');bubble.append(title,meta);
  for(const text of [mark.note,mark.message])if(text){const note=document.createElement('div');note.textContent=text;bubble.append(note)}
  bubble.append(open);
 }else if(['meal','meal_proposal'].includes(msg.attachment?.kind)){
  const meal=msg.attachment;
  const proposal=meal.kind==='meal_proposal';
  const title=document.createElement('strong');title.textContent=meal.title;
  const meta=document.createElement('small');meta.textContent=[meal.day,meal.label,meal.contact,proposal?'菜谱提案':meal.cooked?'发送时已做完':''].filter(Boolean).join(' · ');
  const recipe=document.createElement('details'),summary=document.createElement('summary'),content=document.createElement('p');
  summary.textContent='查看菜谱';content.className='ep-native-text';content.textContent=meal.recipe;
  recipe.append(summary,content);
  const open=document.createElement('button');open.type='button';open.className='ep-im-invite-accept';open.textContent='打开厨房餐次';
  const actions=document.createElement('div');actions.className='ep-native-actions ep-im-meal-actions';
  const target=document.createElement('select');target.setAttribute('aria-label','安排餐次');
  const labels={breakfast:'早餐',lunch:'午餐',dinner:'晚餐'};
  target.append(...Object.entries(labels).map(([value,label])=>new Option(label,value)));
  target.value=meal.slot;
  open.onclick=()=>window.EmoiUiMode.openApp('ingredient',{day:meal.day,slot:proposal?target.value:meal.slot});
  actions.append(open);
  bubble.classList.add('ep-im-transfer');bubble.append(title,meta,recipe,actions);
  if(proposal&&window.EmoiRelay.enabled){
   const choose=document.createElement('button');choose.type='button';choose.className='ep-im-invite-accept';choose.textContent='选入餐桌';
   const result=document.createElement('small');result.setAttribute('role','status');result.className='ep-im-meal-status';
   actions.prepend(target,choose);bubble.append(result);
   choose.onclick=async()=>{
    if(choose.disabled)return;
    target.disabled=choose.disabled=true;result.textContent='';
    const menu='/emoi/workspace/kitchen/meals',day=encodeURIComponent(meal.day),slot=target.value;
    try{
     const data=await window.EmoiRelay.request(menu+'?day='+day);
     const current=data.meals.find(row=>row.slot===slot);
     if(!current)throw Error('找不到这个餐次。');
     if(current.choice){
      if(current.choice.id!==meal.recipe_id)throw Error('这一餐已选了'+current.choice.title+'，可在厨房更换。');
      result.textContent='已在'+labels[slot]+'餐桌上。';return;
     }
     await window.EmoiRelay.json(menu+'/'+day+'/'+slot,'PUT',{
      recipe_id:meal.recipe_id,recipe_version:meal.recipe_version,revision:current.revision,
     });
     result.textContent='已选为'+labels[slot]+'。';
    }catch(error){result.textContent=error.message}
    finally{target.disabled=choose.disabled=false}
   };
  }
  if(meal.note){const note=document.createElement('div');note.textContent=meal.note;bubble.append(note)}
 }else if(msg.attachment?.kind==='trip_memory'){
  const memory=msg.attachment;
  const title=document.createElement('strong');title.textContent=memory.title;
  const dates=document.createElement('small');dates.textContent=memory.trip_title+' · '+memory.day;
  bubble.classList.add('ep-im-transfer');bubble.append(title,dates);
  for(const value of [memory.note,memory.message]){
   if(!value)continue;
   const text=document.createElement('p');text.className='ep-native-text';text.textContent=value;bubble.append(text);
  }
  if(memory.items?.length)renderAttachment(bubble,{kind:'collection',items:memory.items},registerURL);
  const open=document.createElement('button');open.type='button';open.className='ep-im-invite-accept';
  open.textContent='打开旅行回忆';
  open.onclick=()=>window.EmoiUiMode.openApp('trip',{tripId:memory.trip_id,memoryId:memory.memory_id});
  bubble.append(open);
 }else if(msg.attachment?.kind==='trip'){
  const trip=msg.attachment;
  const title=document.createElement('strong');title.textContent=trip.title;
  const dates=document.createElement('small');dates.textContent=trip.destination+' · '+trip.start+' 至 '+trip.end+(trip.status==='complete'?' · 发送时已完成':'');
  bubble.classList.add('ep-im-transfer');bubble.append(title,dates);
  if(trip.note||trip.stops.length){
   const details=document.createElement('details'),hint=document.createElement('summary');hint.textContent='查看发送时的行程';
   details.append(hint);
   for(const stop of trip.stops){
    const row=document.createElement('div');row.textContent=[stop.day,stop.time,stop.title,stop.place,stop.note,stop.done?'已完成':''].filter(Boolean).join(' · ');
    details.append(row);
   }
   if(trip.note){const note=document.createElement('div');note.textContent=trip.note;details.append(note)}
   bubble.append(details);
  }
  if(msg.text&&msg.text!=='旅行卡片 · '+trip.title){
   const note=document.createElement('div');note.textContent=msg.text;bubble.append(note);
  }
  if(trip.trip_id){
   const feedback=document.createElement('small');feedback.setAttribute('role','status');
   const open=document.createElement('button');open.type='button';open.className='ep-im-invite-accept';open.textContent='打开最新行程';
   open.onclick=async()=>{
    open.disabled=true;feedback.textContent='';
    try{
     const records=await window.EmoiApp.loadWorkspaceRecords();
     if(!records.some(item=>item.kind==='trip'&&item.scope==='shared'&&item.id===trip.trip_id))throw Error('原行程已移除。');
     if(bubble.isConnected)window.EmoiUiMode.openApp('trip',trip.trip_id);
    }catch(error){feedback.textContent=error.message}
    finally{open.disabled=false}
   };
   bubble.append(open,feedback);
  }
 }else if(msg.attachment?.kind==='transfer'){
  const transfer=msg.attachment;
  bubble.classList.add('ep-im-transfer');
  const title=document.createElement('strong');title.textContent=transfer.points+' 点';
  const info=document.createElement('small');info.textContent='虚拟转账 · 已转给 '+transfer.contact_name;
  bubble.append(title,info);
  if(transfer.note){const note=document.createElement('div');note.textContent=withoutEmoji(transfer.note);bubble.append(note)}
 }else if(msg.attachment){
  bubble.dataset.media=msg.attachment.kind;renderAttachment(bubble,msg.attachment,registerURL);
   if(msg.attachment.kind==='voice'){
   const transcript=document.createElement('details');transcript.className='ep-im-transcript';
   const label=document.createElement('summary');label.textContent='转文字';
   const text=document.createElement('p');text.textContent=withoutEmoji(msg.attachment.transcript||'')||'暂无转写 · 录音转写需要服务端配置';
   transcript.append(label,text);bubble.append(transcript);
  }
  if(msg.text&&msg.text!==msg.attachment.transcript&&msg.text!=='['+mediaLabels[msg.attachment.kind]+']'
      )bubble.append(document.createElement('br'),withoutEmoji(msg.text));
 }else if(window.ChatroomMarkdown){
  const parts=crMessageContentItems(withoutEmoji(msg.text||''),msg.author==='human');
  for(const [index,part] of parts.entries()){
   const node=index?document.createElement('div'):bubble;
   node.classList.add('ep-im-bubble','em-room-text');
   if(part.type==='monologue')node.classList.add('em-room-thought');
   node.innerHTML=window.ChatroomMarkdown.render(part.text,{chatParagraphs:true});
   for(const link of node.querySelectorAll('a')){
    if(!/^https?:\/\//i.test(link.getAttribute('href')||''))link.replaceWith(link.textContent);
    else link.target='_blank';
   }
   row.append(node);
  }
 }else bubble.textContent=withoutEmoji(msg.text||'');
 if(!bubble.parentNode)row.append(bubble);
 if(msg.family_sources?.length){
  const references=document.createElement('details');references.className='ep-im-family-sources';
  const label=document.createElement('summary');label.textContent='本次可参考的家庭动态 · '+msg.family_sources.length;
  references.append(label);
  for(const entry of msg.family_sources){
   const source=document.createElement('button');source.type='button';source.className='ep-im-invite-accept';
   source.textContent=entry.date+' · '+entry.title;
   source.onclick=()=>window.EmoiUiMode.openApp('family',{day:entry.date,eventKey:entry.key});
   references.append(source);
  }
  row.append(references);
 }
 if(msg.gift_id){
  const gift=document.createElement('div');gift.className='ep-im-bubble ep-im-gift';
  const label=document.createElement('strong');label.textContent='收到礼物';gift.append(label);
  const known=window.EmoiApp?.workspaceRecords().find(item=>item.kind==='gift'&&item.id===msg.gift_id);
  window.EmoiHomeFeatures?.showGift(gift,msg.gift_id,known);
  row.append(gift);
 }
 if(msg.author==='human'&&msg.contact_reaction){
  const reaction=document.createElement('span');reaction.className='ep-im-contact-reaction';
  reaction.textContent=msg.contact_reaction;reaction.setAttribute('aria-label','联系人回应 '+msg.contact_reaction);
  row.append(reaction);
 }
 if(msg.author==='human'&&deliveryLabels[msg.delivery]){
  const status=document.createElement('small');status.className='ep-im-delivery';status.textContent=deliveryLabels[msg.delivery];row.append(status);
 }
 if(msg.author==='human'&&msg.ob_status){
  const {read,archive,memory}=msg.ob_status;
  const text=[obLabels.read[read],obLabels.archive[archive],obLabels.memory[memory]].filter(Boolean).join(' · ');
  if(text){
   const status=document.createElement('small');status.className='ep-im-delivery';status.textContent=text;row.append(status);
  }
 }
 if(msg.receipt&&window.EmoiUsage)row.append(window.EmoiUsage.receipt(msg.receipt));
 return row;
}
function open(root,{kind='contact',item,conversationId,goBack,members=[],manage,syncOriginal,jump,draft='',storyId='',focusMessage='',pendingAttachment=null,nav,openRail,changeMode}){
 const ident=item.id;
 const key=kind+':'+ident;
 const endpoint=conversationId?'/emoi/v2/conversations/'+encodeURIComponent(conversationId)+'/messages':'';
 const names=new Map(members.map(member=>[member.id,member.name]));
 root.className='ep-view ep-im-screen';
 const header=document.createElement('header');header.className='ep-im-header';
 const back=button('返回信息','back',goBack,'ep-im-back');
 const menu=button('展开导航','menu',openRail,'ep-im-back ep-art-only');
 const person=button(item.name||'联系人','info',null,'ep-im-peer');
 person.replaceChildren();
 const avatar=document.createElement('span');avatar.className='ep-im-avatar';
 if(kind==='group')avatar.innerHTML=icon('people');else avatar.textContent=item.name?.slice(0,1)||'A';
 const info=document.createElement('span');info.className='ep-im-peer-info';
 const title=document.createElement('strong');title.textContent=(item.name||'联系人')+' ›';
 const activity=document.createElement('small');activity.className='ep-art-only ep-im-activity';
 info.append(title,activity);person.append(avatar,info);
 const {dialog:options,close:closeOptions}=dialogFor(item.name||'会话设置',{persistent:true});
 const pin=button('置顶会话','pin',()=>{
  try{paintPin(togglePin(kind,ident))}catch{report('无法保存置顶状态')}
 },'ep-home-control');
 function paintPin(state){
  const label=state?'取消置顶':'置顶会话';pin.textContent=label;pin.setAttribute('aria-label',label);pin.title=label;
 }
 paintPin(pinned(kind,ident));
 if(endpoint&&window.EmoiRelay?.enabled){
  const search=button('搜索本会话','info',()=>{
   options.close();
   window.EmoiChatTools?.search(row=>jump?.(row.id),{conversationId});
  },'ep-home-control');
  search.textContent='搜索本会话';options.append(search);
 }
 if(kind==='group'&&item.profile?.aions_archive_digest&&syncOriginal){
  const sync=button('同步原版群聊','info',()=>{options.close();syncOriginal()},'ep-home-control');
  sync.textContent='同步原版群聊';options.append(sync);
 }
 const wallpaper=button('更换聊天背景','photo',()=>{
  options.close();
  void window.EmoiWallpapers?.activate('chat:'+key);
  window.EmoiWallpapers?.open();
 },'ep-home-control');
 wallpaper.textContent='更换聊天背景';
 options.append(pin,wallpaper);
 if(['contact','group'].includes(kind)&&window.EmoiWhisperDevice){
  const privateMode=button('密语时刻','info',()=>{options.close();window.EmoiWhisperDevice.open(conversationId)},'ep-home-control');
  privateMode.textContent='密语时刻';options.append(privateMode);
 }
 let sceneChip=null;
 if(['contact','group'].includes(kind)&&endpoint&&window.EmoiRelay?.enabled){
  sceneChip=button('亲密玩法进行中','heart',()=>openScene(),'ep-im-scene-chip');
  sceneChip.textContent='亲密玩法进行中';sceneChip.hidden=true;
  const entry=button('亲密玩法','heart',()=>{options.close();openScene()},'ep-home-control');
  entry.textContent='亲密玩法';options.append(entry);
 }
 // AionsHome static/chatroom.js @ 062c713b, MIT. See backend/vendor/aionshome/LICENSE.
function renderIntimacyPreviewCard(container, card) {
  card = card || {};
  const lines = [];
  const add = (label, value) => {
    const text = Array.isArray(value) ? value.filter(Boolean).join('、') : String(value || '').trim();
    if (text) lines.push(`${label}：${text}`);
  };
  lines.push('核心');
  add('主类', card.category);
  add('子玩法', card.subtypes);
  lines.push('', '场景与姿势');
  add('地点', card.location);
  add('主位', card.position);
  add('换位', card.transition_position);
  lines.push('', '心理与辅助');
  add('暴露风险', card.exposure);
  add('束缚', card.restraint);
  add('道具', card.props);
  add('服装玩法', card.clothing_play);
  add('心理', card.psychology);
  add('三人结构', card.group_dynamic);
  add('射精玩法', card.ejaculation_play);
  lines.push('', '最终设定');
  if (card.mode === 'group') {
    add('男性位 A', card.final_finish?.a);
    add('男性位 B', card.final_finish?.b);
    add('关系', card.final_finish?.relation);
  } else {
    add('目标', card.final_finish?.target);
  }
  container.textContent = lines.join('\n').replace(/\n{3,}/g, '\n\n');
}

 function openScene(){
  const relay=window.EmoiRelay, url=endpoint.replace(/\/messages$/,'/intimacy');
  const dialog=document.createElement('dialog');
  dialog.className='ep-edit-dialog ep-worldbook-editor';dialog.setAttribute('aria-label','亲密玩法');
  const pane=document.createElement('div');pane.className='form-stack';dialog.append(pane);
  const heading=document.createElement('h2');heading.textContent='亲密玩法';
  const stateLabel=document.createElement('p');stateLabel.setAttribute('role','status');
  const description=document.createElement('p');description.className='ep-help';
  description.textContent='原版卡池含成人亲密主题。仅限成年人自愿参与，可随时退出。玩法记录会保存在当前会话。';
  const deck=document.createElement('select');deck.setAttribute('aria-label','选择玩法卡池');
  if(kind==='group')deck.add(new Option('Émoi · 日常互动','emoi'));
  deck.add(new Option('AionsHome · 原版'+(kind==='group'?'群聊':'私聊')+'卡池','aionshome'));
  const card=document.createElement('div');card.className='ep-space-card';card.hidden=true;
  const controls=document.createElement('div');controls.className='settings-actions';
  const error=document.createElement('p');error.setAttribute('role','alert');
  let state=null,busy=false,timer=null;
  const control=(label,handler)=>{
   const node=document.createElement('button');node.type='button';node.className='soft-button';
   node.textContent=label;node.onclick=handler;return node;
  };
  const enable=control('开启玩法',()=>void change('enable'));
  const draw=control('抽取本轮玩法',()=>void change('draw'));
  const preview=control('预览本轮玩法',()=>void load(true));
  const exit=control('退出玩法',()=>void change('exit'));
  const close=control('关闭',()=>dialog.close());
  const roundHistory=document.createElement('div');roundHistory.className='form-stack';
  const past=control('玩法历史',()=>void loadHistory());
  controls.append(enable,draw,preview,exit,past,close);
  pane.append(heading,description,deck,stateLabel,card,error,controls,roundHistory);
  document.body.append(dialog);dialog.addEventListener('close',()=>{clearTimeout(timer);dialog.remove()},{once:true});
  dialog.showModal();

  function paint(){
   const active=state?.state==='active';
   stateLabel.textContent=state?({active:'正在进行 · 仅此会话',armed:'已开启，等你抽卡',off:'已关闭'}[state.state]):'正在读取房间…';
   if(active&&state.participants)stateLabel.textContent+=' · '+state.participants.map(p=>p.name+(p.replied?'已回复':'待回复')).join('、');
   if(state?.pending)stateLabel.textContent='下一张卡已排队，本轮回复结束后换卡';
   enable.hidden=state?.enabled===true;draw.hidden=exit.hidden=state?.enabled!==true;preview.hidden=!active;
   draw.textContent=active?'换一张玩法卡':'抽取本轮玩法';
   enable.disabled=preview.disabled=exit.disabled=busy||!state;
   draw.disabled=busy||!state||state.pending;deck.disabled=draw.disabled;
   if(sceneChip&&state)sceneChip.hidden=!active;
   card.hidden=!state?.card;card.replaceChildren();
   if(state?.card?.native){
    const body=document.createElement('div');body.style.whiteSpace='pre-wrap';
    renderIntimacyPreviewCard(body,state.card.native);card.append(body);
   }else if(state?.card){
    const heading=document.createElement('h3');heading.textContent=state.card.activity;
    const detail=document.createElement('p');detail.textContent=[state.card.setting,state.card.direction,
     state.card.detail,state.card.turn_style].filter(Boolean).join(' · ');card.append(heading,detail);
   }
  }
  function followPending(){
   clearTimeout(timer);
   if(dialog.open&&state?.pending)timer=setTimeout(()=>void load(),2000);
  }
  async function loadHistory(){
   try{
    const {rounds}=await relay.request(url+'/history');roundHistory.replaceChildren();
    const heading=document.createElement('strong');heading.textContent='近期玩法';roundHistory.append(heading);
    if(!rounds.length){const line=document.createElement('p');line.textContent='还没有玩法记录';roundHistory.append(line)}
    for(const turn of rounds){
     const line=document.createElement('p');
     line.textContent=[turn.card.activity,turn.card.setting,turn.ended_at?'已结束':'进行中'].join(' · ');
     roundHistory.append(line);
    }
   }catch(failure){error.textContent=failure.message}
  }
  async function load(showCard=false){
   if(busy)return;
   busy=true;error.textContent='';paint();
   try{
    state=await relay.request(url+(showCard?'?preview=true':''));
    if(!showCard&&state.deck)deck.value=state.deck;
   }
   catch(failure){error.textContent=failure.message}
   finally{busy=false;paint();followPending()}
  }
  async function change(action){
   if(busy||!state)return;
   busy=true;error.textContent='';paint();
   try{state=await relay.json(url,'PUT',{action,revision:state.revision,...(action==='draw'?{deck:deck.value}:{})});void refresh()}
   catch(failure){
    error.textContent=failure.message;
    try{state=await relay.request(url)}catch{}
   }finally{busy=false;paint();followPending()}
  }
  void load();
 }
 const browseMedia=button('会话媒体','photo',()=>{
  options.close();
  const drafts=(local[key]||[]).filter(row=>row.delivery==='local_only').slice().reverse();
  const entries=drafts.flatMap(row=>{
   const items=row.attachment?.kind==='collection'?(row.attachment.items||[]):[row.attachment];
   return items.filter(item=>item&&['image','video'].includes(item.kind))
    .map(attachment=>({attachment,created_at:row.created_at}));
  });
  galleryTray=openMediaGallery(entries,registerURL,endpoint&&window.EmoiRelay?.enabled?endpoint.replace(/\/messages$/,'/media'):'');
 },'ep-home-control');
 browseMedia.textContent='会话媒体';options.append(browseMedia);
 if(manage){
  const label=kind==='group'?'管理群聊':'联系人档案';
  const more=button(label,'info',()=>{options.close();manage()},'ep-home-control');more.textContent=label;
  options.append(more);
 }
 if(changeMode){const theme=button('切换界面模式','info',()=>{options.close();changeMode()},'ep-home-control');theme.textContent='切换界面模式';options.append(theme)}
 let loadFamilySettings;
 if(endpoint){
  const path=endpoint.replace(/\/messages$/,'/family-context');
  const toggle=document.createElement('button'),description=document.createElement('small');
  toggle.type='button';toggle.className='ep-home-control';toggle.textContent='参考家庭动态';
  description.setAttribute('role','status');
  let enabled=null;
  const paint=()=>{
   toggle.textContent=enabled?'关闭家庭动态参考':'开启家庭动态参考';
   toggle.setAttribute('aria-pressed',String(enabled===true));
   description.textContent='仅此会话。开启后，回复可参考近七天最多六条共享动态。';
  };
  loadFamilySettings=async()=>{
   if(!window.EmoiRelay?.enabled||toggle.disabled)return;
   toggle.disabled=true;
   try{enabled=(await window.EmoiRelay.request(path)).enabled;paint()}
   catch(error){enabled=null;description.textContent=error.message}
   finally{toggle.disabled=false}
  };
  toggle.onclick=async()=>{
   if(toggle.disabled)return;
   if(enabled===null){await loadFamilySettings();return}
   toggle.disabled=true;
   try{enabled=(await window.EmoiRelay.json(path,'PUT',{enabled:!enabled})).enabled;paint()}
   catch(error){description.textContent=error.message}
   finally{toggle.disabled=false}
  };
  options.append(toggle,description);
 }
 if(endpoint&&kind==='contact'){
  const daily=button('日常与现实感知','info',()=>{options.close();window.EmoiReality.daily(conversationId,item.name)},'ep-home-control');
  daily.textContent='日常与现实感知';options.append(daily);
 }
 options.append(closeOptions);root.append(options);
 const openOptions=()=>{options.showModal();void loadFamilySettings?.()};
 person.onclick=openOptions;
 const actions=document.createElement('div');actions.className='ep-im-actions';
 actions.append(button('视频','video',()=>openCall(item,'video',endpoint,members)),button('语音通话','phone',()=>openCall(item,'voice',endpoint,members)));
 actions.append(button('会话选项','more',openOptions,'ep-art-only'));
 header.append(back,menu,person,actions);root.append(header);
 if(sceneChip)root.append(sceneChip);
 const startedFromStory=Boolean(storyId);
 const storyTurns=new Set();
 void window.EmoiAvatars?.paint(avatar,item.id,item.profile?.avatar);
 const body=document.createElement('main');body.className='ep-im-timeline';body.setAttribute('aria-label','与'+(item.name||'联系人')+'的消息');
 const content=document.createElement('div');content.className='ep-im-content';
 const initial=document.createElement('div');initial.className='ep-im-conversation-start';
 const note=document.createElement('p');note.textContent='信息';
 const hint=document.createElement('small');hint.textContent='还没有消息';
 initial.append(note,hint);content.append(initial);
 const history=document.createElement('div');history.className='ep-im-history';
 const older=document.createElement('button');older.className='ep-home-control';older.type='button';
 older.textContent='查看更多消息';older.hidden=true;
 const newest=button('返回最新消息','back',returnToLatest,'ep-space-action');
 newest.textContent='返回最新消息';newest.hidden=!focusMessage;
 content.append(newest,older,history);body.append(content);root.append(body);
 const notice=document.createElement('div');notice.className='ep-im-notice';notice.setAttribute('role','status');notice.hidden=true;root.append(notice);
 const uploadBar=document.createElement('div');uploadBar.className='ep-im-upload';uploadBar.hidden=true;
 const uploadStatus=document.createElement('span');uploadStatus.setAttribute('role','status');
 const uploadMeter=document.createElement('progress');uploadMeter.max=1;uploadMeter.setAttribute('aria-label','附件上传进度');
 const retrySend=button('重试发送','arrow',()=>footer.requestSubmit(),'ep-home-control');retrySend.textContent='重试发送';retrySend.hidden=true;
 uploadBar.append(uploadStatus,uploadMeter,retrySend);root.append(uploadBar);
 const replyControls=document.createElement('div');replyControls.className='ep-im-reply-controls';replyControls.hidden=true;
 const stopReply=button('停止回复','stop',()=>void controlReply('stop'),'ep-home-control');stopReply.textContent='停止回复';
 const replyNow=button('现在回复','arrow',()=>void controlReply('now'),'ep-home-control');replyNow.textContent='现在回复';
 const retryReply=button('再试一次','arrow',()=>void controlReply('retry'),'ep-home-control');retryReply.textContent='再试一次';
 replyControls.append(stopReply,replyNow,retryReply);root.append(replyControls);
 const footer=document.createElement('form');footer.className='ep-im-footer';footer.id='ep-im-send-form';footer.autocomplete='off';
 const composer=document.createElement('div');composer.className='ep-im-composer';
 const input=document.createElement('textarea');input.rows=1;input.maxLength=10000;input.placeholder='iMessage';input.setAttribute('aria-label','输入消息');input.value=draft||pendingAttachment?.draft||'';
 const submit=document.createElement('button');submit.type='submit';submit.className='ep-im-submit';submit.setAttribute('aria-label','发送消息');submit.innerHTML=icon('arrow');submit.disabled=true;
 const attach=button('添加附件','plus',()=>{input.blur();setPicker(picker.hidden)},'ep-im-attach');
 function setPicker(open){picker.hidden=!open;attach.setAttribute('aria-expanded',String(open));syncKeyboardReply();}
 attach.setAttribute('aria-expanded','false');
 attach.setAttribute('aria-controls','ep-im-picker');
 const mic=button('录制语音','wave',recordVoice,'ep-im-attach ep-im-mic');
 mic.title='轻点录音预览，按住录音后松开发送';
 let hold=null,ignoreMicClick=false;
 mic.addEventListener('pointerdown',event=>{
  if(!event.isPrimary||event.button!==0||sending||recording||starting||attachment)return;
  ignoreMicClick=false;
  const gesture={id:event.pointerId,held:false,released:false,cancelled:false};
  hold=gesture;mic.setPointerCapture?.(gesture.id);
  gesture.timer=setTimeout(()=>{
   gesture.held=true;ignoreMicClick=true;void recordVoice(false,gesture);
  },350);
 });
 function releaseMic(event){
  const gesture=hold;
  if(!gesture||event.pointerId!==gesture.id)return;
  hold=null;clearTimeout(gesture.timer);
  gesture.released=true;gesture.cancelled=event.type==='pointercancel';
  if(gesture.held&&recording)stopRecording();
 }
 for(const type of ['pointerup','pointercancel'])mic.addEventListener(type,releaseMic);
 mic.addEventListener('contextmenu',event=>event.preventDefault());
 mic.addEventListener('click',event=>{
  if(ignoreMicClick){event.stopImmediatePropagation();ignoreMicClick=false}
 },true);
 const artMic=document.createElement('span');artMic.className='ep-art-only ep-art-mic';artMic.innerHTML=icon('mic');mic.append(artMic);
 const picker=document.createElement('div');picker.className='ep-im-picker';picker.id='ep-im-picker';picker.hidden=true;picker.setAttribute('aria-label','信息附件');
 const preview=document.createElement('div');preview.className='ep-im-pending';preview.hidden=true;
 const quotePreview=document.createElement('div');quotePreview.className='ep-im-quote ep-im-quote-draft';quotePreview.hidden=true;
 const quoteText=document.createElement('span');
 const removeQuote=button('取消引用','x',()=>setQuote(null),'ep-home-control');
 quotePreview.append(quoteText,removeQuote);
 const recorderBar=document.createElement('div');recorderBar.className='ep-record-bar';recorderBar.hidden=true;
 const redWave=document.createElement('span');redWave.className='ep-voice-wave';redWave.setAttribute('aria-hidden','true');
 const elapsed=document.createElement('span');elapsed.className='ep-voice-time';elapsed.textContent='0:00';
 const stop=button('结束录制','stop',()=>stopRecording(),'ep-voice-play');
 recorderBar.append(redWave,elapsed,stop);
 const resume=button('回到聊天','back',()=>{returnToLatest();input.focus()},'ep-resume-input');
 resume.textContent='返回最新消息，继续聊天';resume.hidden=!focusMessage;
 composer.append(input,mic,submit);footer.append(attach,composer,recorderBar,resume);root.append(picker,preview,quotePreview,footer);
 if(nav){nav.classList.add('ep-im-bottom-nav','ep-art-only');root.append(nav)}
 let sending=false,replying=false,queued=false,timer,remoteRows=[],pendingRequest=null,attachment=null,recording=null,starting=false;
 const draftURLs=[];
 let refreshRequest, oldestServerId, serverHasOlder=false, galleryTray, albumPicker;
 let visibleCount=60, sentCount=0;
 let retryMessage=null,controlBusy=false,quoteDraft=null,groupProgress=null;
 function setQuote(row){
  quoteDraft=row;
  quotePreview.hidden=!row;
  quoteText.textContent=row?'回复 '+(row.author==='human'?'我':names.get(row.contact_id)||item.name)+' · '+(row.text||'附件').slice(0,140):'';
  if(row)input.focus();
 }
 const isOpen=()=>root.contains(history);
 let typingTimer,lastTyping=0,inputRevision=0,composing=false,stickerTray=null,transferTray=null,captureTray=null,wakeTray=null,tripTray=null,todoTray=null,trackTray=null,wishTray=null;
 const mobile=matchMedia('(pointer: coarse)').matches||navigator.maxTouchPoints>0;
 const replyDelay=()=>localStorage.getItem('emoi-message-reply-delay')!=='off';
 const keyboardMode=()=>mobile&&replyDelay();
 const viewport=window.visualViewport;
 let clearHeight=viewport?.height??window.innerHeight,clearWindow=window.innerHeight,width=window.innerWidth;
 let sawOpen=false,closedWithFocus=false,reportedHold=null,holdRequest=null,lastHold=0;
 function keyboardIsOpen(){
  const height=viewport?.height??window.innerHeight;
  if(Math.abs(window.innerWidth-width)>=80){
   width=window.innerWidth;clearHeight=height;clearWindow=window.innerHeight;
   sawOpen=false;closedWithFocus=false;
  }
  clearHeight=Math.max(clearHeight,height);clearWindow=Math.max(clearWindow,window.innerHeight);
  const focused=document.activeElement===input;
  const inset=viewport?window.innerHeight-height-viewport.offsetTop:0;
  const contracted=inset>=80||clearHeight-height>=48||clearWindow-window.innerHeight>=48;
  if(contracted&&(focused||sawOpen)){sawOpen=true;closedWithFocus=false;return true}
  if(sawOpen){sawOpen=false;closedWithFocus=focused}
  return focused&&!closedWithFocus;
 }
 function syncKeyboardReply(){
  if(!isOpen()||!queued||!endpoint||!window.EmoiRelay?.enabled||sending||holdRequest||document.hidden)return;
  const enabled=keyboardMode();
  if(!enabled&&reportedHold===null)return;
  const held=enabled&&(composing||!picker.hidden||Boolean(stickerTray?.open)||Boolean(transferTray?.open)||Boolean(tripTray?.open)||Boolean(todoTray?.open)||Boolean(trackTray?.open)||Boolean(wishTray?.open)||Boolean(albumPicker)||Boolean(recording)||starting
                        ||Boolean(attachment)||Boolean(input.value.trim())||keyboardIsOpen());
  if(held===reportedHold&&(!held||Date.now()-lastHold<12000))return;
  holdRequest=window.EmoiRelay.request(endpoint.replace(/\/messages$/,'/reply-state'),{
   method:'POST',body:JSON.stringify({held}),timeout:5000
  }).then(()=>{reportedHold=held;lastHold=Date.now()})
   .catch(()=>{})
   .finally(()=>{holdRequest=null});
 }
 const checkKeyboard=()=>{
  if(!isOpen())return;
  if(keyboardMode())keyboardIsOpen();
  syncKeyboardReply();
 };
 const keyboardTimer=mobile?setInterval(checkKeyboard,300):null;
 const releaseWhenHidden=()=>{
  if(!endpoint||!queued||!keyboardMode()||!window.EmoiRelay?.enabled)return;
  void window.EmoiRelay.request(endpoint.replace(/\/messages$/,'/reply-state'),{
   method:'POST',body:JSON.stringify({held:false}),keepalive:true,timeout:5000
  }).catch(()=>{});
  reportedHold=null;
 };
 const onVisibility=()=>{
  if(document.hidden){
   haltGroupSpeech();
   history.querySelectorAll('audio').forEach(audio=>audio.pause());
  }
  if(document.hidden){releaseWhenHidden();stopRecording()}else if(isOpen())void refresh();
 };
 document.addEventListener('visibilitychange',onVisibility);
 viewport?.addEventListener('resize',checkKeyboard);
 input.addEventListener('focus',()=>{closedWithFocus=false;checkKeyboard()});
 input.addEventListener('blur',()=>{closedWithFocus=false;checkKeyboard()});
 // The send button must not dismiss an already focused mobile composer.
 submit.addEventListener('pointerdown',event=>{if(keyboardMode()&&document.activeElement===input)event.preventDefault()});
 const signalTyping=()=>{
  if(!isOpen()||!queued||!endpoint||!window.EmoiRelay?.enabled||keyboardMode())return;
  clearTimeout(typingTimer);
  const send=()=>{
   if(!isOpen()||!queued)return;
   lastTyping=Date.now();
   void window.EmoiRelay.request(endpoint.replace(/\/messages$/,'/typing'),{method:'POST',timeout:4000}).catch(()=>{});
  };
  const wait=700-(Date.now()-lastTyping);
  if(wait>0)typingTimer=setTimeout(send,wait);else send();
 };
 const outside=e=>{if(!picker.hidden&&!picker.contains(e.target)&&!attach.contains(e.target))setPicker(false)};
 const escape=e=>{if(e.key==='Escape'&&!picker.hidden){setPicker(false);attach.focus()}};
 root.addEventListener('pointerdown',outside);
 root.addEventListener('keydown',escape);
 function stopRecording(){if(recording?.recorder.state==='recording')recording.recorder.stop()}
 function clearDraft(){for(const url of draftURLs.splice(0))URL.revokeObjectURL(url)}
 function previewURL(blob){
  const url=URL.createObjectURL(blob);draftURLs.push(url);return url;
 }

 const mediaURLs=new Map();
 function registerURL(id,blob){
  if(!isOpen())return null;
  if(!mediaURLs.has(id))mediaURLs.set(id,URL.createObjectURL(blob));
  return mediaURLs.get(id);
 }
 const groupAudio=new Audio();
 let speechGeneration=0,groupSpeechRunning=false,activeVoiceContact=null,finishGroupClip=null;
 const speechQueue=[],heard=new Set();
 const speechPrefKey='emoi-group-speech:'+key;
 let groupSpeechSettings={};
 try{groupSpeechSettings=JSON.parse(localStorage.getItem(speechPrefKey)||'{}')||{}}catch{}
 function haltGroupSpeech(){
  speechGeneration++;
  speechQueue.length=0;
  groupAudio.pause();
  finishGroupClip?.();
  groupAudio.removeAttribute('src');
  groupAudio.load();
 }
 function queueGroupSpeech(rows,speakNow){
  if(kind!=='group')return;
  for(const row of rows){
   if(row.author!=='contact'||heard.has(row.id)||row.deleted_at)continue;
   heard.add(row.id);
   if(speakNow&&row.text&&groupSpeechSettings[row.contact_id]?.enabled&&
      (!row.attachment||row.attachment.kind==='voice'))speechQueue.push(row);
  }
  if(speechQueue.length&&!groupSpeechRunning)void playGroupSpeech();
 }
 async function playGroupSpeech(){
  groupSpeechRunning=true;
  const generation=speechGeneration;
  try{
   while(speechQueue.length&&isOpen()&&generation===speechGeneration){
    const row=speechQueue.shift();
    const prefs=groupSpeechSettings[row.contact_id];
    if(!prefs?.enabled)continue;
    try{
     const media=row.speech||row.attachment||(await window.EmoiRelay.request(endpoint+'/'+encodeURIComponent(row.id)+'/speech',{
      method:'POST',timeout:180000
     })).speech;
     for(const clip of media.segments||[media]){
      if(generation!==speechGeneration||!isOpen())break;
      const url=await window.EmoiRelay.media(clip);
      if(generation!==speechGeneration||!isOpen())break;
      const current=groupSpeechSettings[row.contact_id];
      if(!current?.enabled)break;
      activeVoiceContact=row.contact_id;groupAudio.src=url;groupAudio.volume=current.volume;
      const finished=new Promise(resolve=>{
       const cleanup=()=>{
        groupAudio.removeEventListener('ended',cleanup);
        groupAudio.removeEventListener('error',cleanup);
        finishGroupClip=null;
        resolve();
       };
       groupAudio.addEventListener('ended',cleanup);
       groupAudio.addEventListener('error',cleanup);
       finishGroupClip=cleanup;
       groupAudio.play().catch(cleanup);
      });
      await finished;
     }
    }catch{
     if(isOpen()&&generation===speechGeneration)report('群聊语音暂时无法播放');
    }
   }
  }finally{
   groupSpeechRunning=false;
   if(speechQueue.length&&isOpen())void playGroupSpeech();
  }
 }
 if(kind==='group'&&endpoint){
  const settings=document.createElement('details');
  const heading=document.createElement('summary');heading.textContent='群聊自动朗读';settings.append(heading);
  for(const member of members){
   const row=document.createElement('div');row.className='ep-im-speech-pref';
   const label=document.createElement('label');
   const enabled=document.createElement('input');enabled.type='checkbox';
   enabled.checked=groupSpeechSettings[member.id]?.enabled===true;
   label.append(enabled,member.name);
   const volume=document.createElement('input');
   volume.type='range';volume.min='0';volume.max='1';volume.step='0.1';
   volume.value=String(groupSpeechSettings[member.id]?.volume??0.8);
   volume.setAttribute('aria-label',member.name+'音量');
   function save(){
    groupSpeechSettings[member.id]={enabled:enabled.checked,volume:Number(volume.value)};
    try{localStorage.setItem(speechPrefKey,JSON.stringify(groupSpeechSettings))}catch{}
   }
   enabled.onchange=()=>{save();if(!enabled.checked)haltGroupSpeech()};
   volume.oninput=()=>{save();if(!groupAudio.paused&&activeVoiceContact===member.id)groupAudio.volume=Number(volume.value)};
   row.append(label,volume);settings.append(row);
  }
  const stop=button('停止自动朗读','stop',haltGroupSpeech,'ep-home-control');stop.textContent='停止朗读';
  settings.append(stop);options.append(settings);
 }
 const streamController=new AbortController();
 const removal=new MutationObserver(()=>{
  if(isOpen())return;
  haltGroupSpeech();streamController.abort();window.EmoiWhisperDevice?.leave(conversationId);
  history.querySelectorAll('audio').forEach(audio=>{audio.pause();audio.removeAttribute('src');audio.load()});
  removal.disconnect();modeObserver.disconnect();clearTimeout(timer);clearTimeout(typingTimer);clearInterval(keyboardTimer);clearDraft();
  viewport?.removeEventListener('resize',checkKeyboard);
  document.removeEventListener('visibilitychange',onVisibility);
  releaseWhenHidden();
  root.removeEventListener('pointerdown',outside);root.removeEventListener('keydown',escape);
  if(recording?.recorder.state==='recording')recording.recorder.stop();
  recording?.stream.getTracks().forEach(track=>track.stop());
  transferTray?.close();
  tripTray?.close();
  todoTray?.close();
  wishTray?.close();
  trackTray?.close();
  albumPicker?.abort();
  galleryTray?.close();
  captureTray?.close();
  wakeTray?.close();
  history.querySelectorAll('[data-media="track"] audio').forEach(audio=>audio.pause());
  mediaURLs.forEach(url=>URL.revokeObjectURL(url));
 });
 removal.observe(root,{childList:true});
 function pickerButton(label,glyph,action,tone){
  const tile=button(label,glyph,action,'ep-im-menu-item');
  tile.dataset.tone=tone;tile.append(document.createTextNode(label));return tile;
 }
 function filePicker(kind){
  const pick=document.createElement('input');pick.type='file';pick.hidden=true;
  const visual=kind==='image';pick.multiple=visual;
  pick.accept=[...imageTypes.keys(),...(visual?videoTypes.keys():[])].join(',');
  pick.onchange=()=>{
   const files=[...pick.files];pick.value='';
   if(!files.length)return;
   if(visual)setMediaFiles(files);else setAttachment(files[0],kind);
  };
  return pick;
 }
 const photos=filePicker('image'),stickers=filePicker('sticker');
 const audioPicker=document.createElement('input');audioPicker.type='file';audioPicker.hidden=true;
 audioPicker.accept=[...audioTypes.keys()].join(',');
 audioPicker.onchange=()=>{
  const file=audioPicker.files[0];audioPicker.value='';
  if(file)setAttachment(file,'voice');
 };
 function showStickers(){
  stickerTray=openStickers(item=>item.sharedId?setPending(item):setAttachment(item,'sticker'));
  setPicker(false);stickerTray.addEventListener('close',syncKeyboardReply,{once:true});
 }
 const shortcuts=document.createElement('div');shortcuts.className='ep-art-only ep-im-shortcuts';
 shortcuts.append(button('照片或视频','photo',()=>photos.click()),button('表情包','smile',showStickers));
 composer.append(shortcuts);
 picker.append(pickerButton('照片或视频','photo',()=>photos.click(),'photo'),photos,
  pickerButton('贴纸','sticker',()=>stickers.click(),'sticker'),stickers,
  pickerButton('表情包','sticker',showStickers,'sticker'),
  pickerButton('录音','wave',recordVoice,'audio'),
  pickerButton('上传音频','wave',()=>audioPicker.click(),'audio'),audioPicker);
 if(window.EmoiSensors){
  if(window.AudioContext||window.webkitAudioContext){
   picker.append(pickerButton('停顿结束录音','wave',()=>void recordVoice(true),'audio'));
  }
  picker.append(pickerButton('语音唤醒','mic',()=>{
   if(starting||sending||recording||attachment)return;
   input.blur();setPicker(false);
   const {dialog,close}=dialogFor('语音唤醒');
   wakeTray=dialog;dialog.addEventListener('close',syncKeyboardReply,{once:true});
   window.EmoiSensors.wakeDialog(dialog,close,text=>{
    if(!isOpen()||document.hidden)return;
    input.value=[input.value,text].filter(Boolean).join('\n').slice(0,input.maxLength>0?input.maxLength:10000);
    input.dispatchEvent(new Event('input',{bubbles:true}));
    report('语音已加入草稿。');
   });
   dialog.showModal();
  },'audio'));
 }
 for(const [type,label,method,glyph] of [
  ['camera','摄像头快照','getUserMedia','video'],['screen','屏幕快照','getDisplayMedia','photo'],
 ]){
  if(!navigator.mediaDevices?.[method])continue;
  picker.append(pickerButton(label,glyph,()=>{
   setPicker(false);void captureSnapshot(type,blob=>{if(isOpen())setAttachment(blob,'image')});
  },'photo'));
 }
 if(endpoint&&window.MediaRecorder&&navigator.mediaDevices?.getUserMedia){
  picker.append(pickerButton('录制短视频','video',()=>{
   if(attachment||sending||recording)return;
   setPicker(false);
   captureTray=captureVideo(blob=>{if(isOpen())setAttachment(blob,'video')});
  },'photo'));
 }
 if(endpoint&&window.EmoiRelay?.enabled&&(kind==='contact'||members.length)){
  if(sceneChip)picker.append(pickerButton('亲密玩法','heart',()=>{setPicker(false);openScene()},'sticker'));
  if(endpoint&&kind==='contact')picker.append(pickerButton('日常与现实感知','info',()=>{setPicker(false);window.EmoiReality.daily(conversationId,item.name)},'audio'));
  if(endpoint&&window.EmoiUsage)picker.append(pickerButton('用量与唤醒','info',()=>{setPicker(false);void window.EmoiUsage.panel(kind==='contact'?item.id:null)},'audio'));
  if(window.EmoiWhisperDevice)picker.append(pickerButton('密语时刻','info',()=>{setPicker(false);window.EmoiWhisperDevice.open(conversationId)},'audio'));
  picker.append(pickerButton('虚拟转账','heart',showTransfer,'location'));
 }
 if(kind==='group'&&endpoint&&window.EmoiRelay?.enabled&&window.EmoiChatTools){
  const ask=()=>{
   setPicker(false);
   const available=members.filter(member=>member.model_route!=='');
   if(!available.length){report('请先为群成员绑定回复模型');return}
   window.EmoiChatTools.group(available,async selection=>{
    const result=await window.EmoiRelay.json(endpoint.replace(/\/messages$/,'/group-turn'),'POST',selection);
    if(!isOpen())return;
    replying=result.turn.state==='running';updateSend();void refresh();
   });
  };
  picker.append(pickerButton('请群成员发言','contacts',ask,'audio'));
  if(item.profile?.group_reply_mode==='manual'){
   const choose=button('点名回复','contacts',ask,'ep-im-attach');
   footer.append(choose);
  }
 }
 if(endpoint&&window.EmoiRelay?.enabled&&window.EmoiChatTools){
  picker.append(pickerButton('拍拍','heart',()=>{
   if(sending||recording||attachment)return;
   setPicker(false);
   window.EmoiChatTools.pat(kind==='group'?members:[item],value=>{if(isOpen())setPending(value)});
  },'sticker'));
 }
 function showTransfer(){
  const people=kind==='group'?members:[item];
  const {dialog,close}=dialogFor('虚拟转账');
  transferTray=dialog;
  const form=document.createElement('form');form.className='ep-space-form ep-transfer-form';
  const recipient=document.createElement('select');recipient.required=true;
  recipient.append(new Option('选择联系人',''),...people.map(person=>new Option(person.name,person.id)));
  if(people.length===1)recipient.value=people[0].id;
  const recipientField=document.createElement('label');recipientField.append('收款联系人',recipient);
  const points=document.createElement('input');points.type='number';points.min='1';points.max='500';
  points.step='1';points.inputMode='numeric';points.required=true;
  const amountField=document.createElement('label');amountField.append('点数',points);
  const hint=document.createElement('p');hint.textContent='放入消息后，点聊天的发送键才会转出。可附 500 字以内的留言。';
  const add=button('放入消息','plus',null,'ep-home-control');add.type='submit';add.textContent='放入消息';
  form.append(recipientField,amountField,hint,add);
  form.onsubmit=event=>{
   event.preventDefault();
   const person=people.find(p=>p.id===recipient.value);
   if(!person||sending||recording)return;
   setPending({kind:'transfer',points:points.valueAsNumber,contact_id:person.id,contact_name:person.name});
   dialog.close();
  };
  dialog.append(form,close);dialog.addEventListener('close',syncKeyboardReply,{once:true});
  dialog.showModal();setPicker(false);
 }
 if(kind==='contact'&&endpoint&&window.EmoiRelay?.enabled){
  picker.append(pickerButton('约一局','plus',()=>{
   setPicker(false);window.EmoiUiMode?.openApp('tabletop',{contactId:item.id});
  },'sticker'));
 }
 const location=pickerButton('位置','location',()=>{
  if(!navigator.geolocation){report('当前浏览器无法获取位置');return}
  navigator.geolocation.getCurrentPosition(({coords})=>{
   if(isOpen()&&!sending&&!recording)setPending({kind:'location',latitude:coords.latitude,longitude:coords.longitude});
  },()=>{if(isOpen())report('无法获取位置，请检查定位权限')},{timeout:10000});
 },'location');
 const voiceReply=document.createElement('label');voiceReply.className='ep-im-voice-option';
 const voiceCheck=document.createElement('input');voiceCheck.type='checkbox';
 voiceCheck.disabled=!endpoint||!window.EmoiRelay?.enabled;
 voiceReply.append(voiceCheck,'请用语音回复');
 picker.append(location,voiceReply);
 if(endpoint&&window.EmoiRelay?.enabled){
  picker.append(pickerButton('分享单曲','play',async()=>{
   if(sending||recording||starting)return;
   const {dialog,close}=dialogFor('从共享曲库选一首歌');
   const search=document.createElement('input');search.type='search';search.placeholder='搜索歌名或演唱者';search.setAttribute('aria-label','搜索共享曲目');
   const feedback=document.createElement('p');feedback.setAttribute('role','status');feedback.textContent='正在读取曲库…';
   const list=document.createElement('div');list.className='ep-native-list';
   dialog.append(search,feedback,list,close);dialog.addEventListener('close',syncKeyboardReply,{once:true});
   trackTray=dialog;dialog.showModal();setPicker(false);
   try{
    const {items}=await window.EmoiRelay.request('/emoi/workspace?kind=track&scope=shared');
    if(!dialog.open)return;
    function paintTracks(){
     const query=search.value.trim().toLocaleLowerCase();
     const found=items.filter(item=>(item.title+' '+(item.data.artist||'')).toLocaleLowerCase().includes(query));
     feedback.textContent=found.length?'选好后可附上一句留言。':query?'没有匹配的曲目。':'先到音乐站收藏或上传一首歌。';
     list.replaceChildren();
     for(const item of found.slice(0,60)){
      const choice=button('选取 '+item.title,'play',()=>{
       if(isOpen()&&!sending&&!recording)setPending({kind:'track',track_id:item.id,title:item.title});
       dialog.close();
      },'ep-space-action');
      choice.textContent=[item.title,item.data.artist].filter(Boolean).join(' · ');list.append(choice);
     }
    }
    search.oninput=paintTracks;paintTracks();
   }catch(error){if(dialog.open)feedback.textContent=error.message}
  },'location'));
  picker.append(pickerButton('从相册选图','photo',async()=>{
   if(sending||recording||starting)return;
   const selected=attachment?.kind==='album_photos'?attachment.photos:[];
   if(attachment&&!selected.length){report('请先发送或移除当前附件。');return}
   albumPicker=new AbortController();
   setPicker(false);
   try{
    const photos=await window.EmoiAlbums.choose({selected,signal:albumPicker.signal});
    if(isOpen()&&!sending&&!recording&&photos.length)setPending(window.EmoiAlbums.draft(photos));
   }finally{albumPicker=null;if(isOpen())syncKeyboardReply()}
  },'photo'));
  picker.append(pickerButton('待办卡片','plus',async()=>{
   if(sending||recording||starting)return;
   const {dialog,close}=dialogFor('共享清单');
   const status=document.createElement('p');status.setAttribute('role','status');status.textContent='正在读取共享清单…';
   const search=document.createElement('input');search.type='search';search.placeholder='搜索共享待办';search.setAttribute('aria-label','搜索共享待办');
   const list=document.createElement('div');list.className='ep-native-list';
   const create=document.createElement('details'),summary=document.createElement('summary');summary.textContent='新建共享待办';
   const form=document.createElement('form'),title=document.createElement('input'),save=document.createElement('button');
   form.className='ep-space-form';title.required=true;title.maxLength=160;title.placeholder='写下一件事';title.setAttribute('aria-label','新待办标题');
   save.type='submit';save.className='ep-home-control';save.textContent='创建并放入消息';
   function pickTask(item){
    if(isOpen()&&!sending&&!recording)setPending({kind:'todo',todo_id:item.id,title:item.title});
    if(dialog.open)dialog.close();
   }
   form.onsubmit=async event=>{
    event.preventDefault();
    const text=title.value.trim();
    if(!text||save.disabled)return;
    save.disabled=true;
    try{
     const {item}=await window.EmoiRelay.json('/emoi/workspace','POST',{
      kind:'todo',scope:'shared',title:text,content:'',data:{done:false},
     });
     if(dialog.open)pickTask(item);
    }catch(error){if(dialog.open)status.textContent=error.message}
    finally{save.disabled=false}
   };
   form.append(title,save);create.append(summary,form);
   dialog.append(status,search,list,create,close);dialog.addEventListener('close',syncKeyboardReply,{once:true});
   todoTray=dialog;dialog.showModal();setPicker(false);
   try{
    const {items}=await window.EmoiRelay.request('/emoi/workspace?kind=todo&scope=shared');
    if(!dialog.open)return;
    function paintTasks(){
     const query=search.value.trim().toLocaleLowerCase();
     const options=items.filter(item=>item.title.toLocaleLowerCase().includes(query))
      .sort((a,b)=>Number(Boolean(a.data?.done))-Number(Boolean(b.data?.done)));
     list.replaceChildren();
     status.textContent=options.length?'发送后会共享标题、时间和完成状态。可另写一条留言。':
      query?'没有匹配的待办。':'共享清单还没有待办。';
     for(const item of options.slice(0,60)){
      const pick=document.createElement('button');pick.type='button';pick.className='ep-space-action';
      pick.textContent=(item.data?.done?'已完成 · ':'')+item.title;
      pick.onclick=()=>pickTask(item);
      list.append(pick);
     }
    }
    search.oninput=paintTasks;paintTasks();
   }catch(error){if(dialog.open)status.textContent=error.message}
  },'location'));
  picker.append(pickerButton('心愿卡片','plus',async()=>{
   if(sending||recording||starting)return;
   const {dialog,close}=dialogFor('选择心愿');
   const status=document.createElement('p');status.setAttribute('role','status');status.textContent='正在读取心愿…';
   const list=document.createElement('div');list.className='ep-native-list';
   dialog.append(status,list,close);dialog.addEventListener('close',syncKeyboardReply,{once:true});
   wishTray=dialog;dialog.showModal();setPicker(false);
   try{
    const {items}=await window.EmoiRelay.request('/emoi/workspace?kind=wish&scope=shared');
    if(!dialog.open)return;
    const visible=items.filter(entry=>!entry.data.contact_id||(kind==='contact'&&entry.data.contact_id===ident));
    status.textContent=visible.length?'选好后可以附一句留言。':'没有可发到此会话的心愿。';
    for(const entry of visible.slice(0,60)){
     const pick=document.createElement('button');pick.type='button';pick.className='ep-space-action';pick.textContent=entry.title;
     pick.onclick=()=>{
      if(isOpen()&&!sending&&!recording)setPending({kind:'wish',wish_id:entry.id,version:entry.version,title:entry.title});
      dialog.close();
     };
     list.append(pick);
    }
   }catch(error){if(dialog.open)status.textContent=error.message}
  },'location'));
  picker.append(pickerButton('旅行卡片','location',async()=>{
   if(sending||recording||starting)return;
   const {dialog,close}=dialogFor('选择旅行卡片');
   const status=document.createElement('p');status.setAttribute('role','status');status.textContent='正在读取旅行…';
   const list=document.createElement('div');list.className='ep-native-list';
   dialog.append(status,list,close);dialog.addEventListener('close',syncKeyboardReply,{once:true});
   tripTray=dialog;dialog.showModal();setPicker(false);
   try{
    const {items}=await window.EmoiRelay.request('/emoi/workspace?kind=trip&scope=shared');
    if(!dialog.open)return;
    status.textContent=items.length?'发送后，本会话成员会看到日期、地点、行程和备注。':'先在 My World 的「旅行」里保存行程。';
    for(const item of items){
     const pick=document.createElement('button');pick.type='button';pick.className='ep-space-action';
     pick.textContent=item.title+' · '+item.data.start;
     pick.onclick=()=>{if(isOpen()&&!sending&&!recording)setPending({kind:'trip',trip_id:item.id,title:item.title});dialog.close()};
     list.append(pick);
    }
   }catch(error){if(dialog.open)status.textContent=error.message}
  },'location'));
 }
 const typing=document.createElement('div');typing.className='ep-im-typing';typing.hidden=true;typing.setAttribute('aria-label','等待 AI 回复');
 for(let i=0;i<3;i++)typing.append(document.createElement('i'));
 const speakingLabel=document.createElement('span');typing.append(speakingLabel);
 const streaming=document.createElement('article');streaming.className='ep-im-row ep-im-streaming';streaming.hidden=true;
 const streamSpeaker=document.createElement('small');streamSpeaker.className='ep-im-sender';
 const streamText=document.createElement('div');streamText.className='ep-im-bubble';
 streaming.append(streamSpeaker,streamText);
 content.append(streaming,typing);
 function showPreview(preview){
  streaming.hidden=!preview?.text;
  streamSpeaker.textContent=preview?(names.get(preview.contact_id)||item.name):'';
  streamText.textContent=preview?.text||'';
  if(stickToBottom&&!streaming.hidden)body.scrollTop=body.scrollHeight;
 }
 async function watchReplies(){
  const relay=window.EmoiRelay;
  if(!endpoint||!relay?.enabled||focusMessage)return;
  while(isOpen()&&!streamController.signal.aborted){
   try{
    await relay.replyEvents(endpoint.replace(/\/messages$/,'/reply-events'),state=>{
     if(!isOpen())return;
     window.EmoiWhisperDevice?.event(conversationId,state);
     const hadPreview=!streaming.hidden;
     showPreview(state.preview);
     if(state.group_progress){groupProgress=state.group_progress;replying=true;updateSend()}
     if(hadPreview&&!state.preview)void refresh();
    },streamController.signal);
   }catch{if(isOpen())showPreview(null)}
   if(streamController.signal.aborted)return;
   window.EmoiWhisperDevice?.offline(conversationId);
   await new Promise(resolve=>setTimeout(resolve,2200));
  }
 }
 let stickToBottom=true;
 body.addEventListener('scroll',()=>{stickToBottom=body.scrollHeight-body.scrollTop-body.clientHeight<60},{passive:true});
 const observer=window.ResizeObserver&&new ResizeObserver(()=>{
  if(!isOpen()){observer.disconnect();return}
  if(stickToBottom)body.scrollTop=body.scrollHeight;
 });
 observer?.observe(body);
 const report=text=>{notice.textContent=text;notice.hidden=!text};
 const updateSend=()=>{
  const ready=Boolean(withoutEmoji(input.value).trim()||attachment);
  submit.disabled=!!focusMessage||!ready||sending||controlBusy||Boolean(recording)||starting||(startedFromStory&&Boolean(endpoint)&&!hydrated);
  const voiceMode=attachment?.kind==='voice';
  submit.hidden=!ready;mic.hidden=ready;
  input.hidden=voiceMode;attach.hidden=!!focusMessage||Boolean(recording)||voiceMode;
  composer.hidden=!!focusMessage||Boolean(recording)||voiceMode;recorderBar.hidden=!recording;
  if(voiceMode){const send=preview.querySelector('button[type=submit]');if(send)send.disabled=submit.disabled}
  typing.hidden=!replying;
  const connected=!!endpoint&&!!window.EmoiRelay?.enabled&&!focusMessage;
  stopReply.hidden=!connected||(!replying&&!queued);
  replyNow.hidden=!connected||!queued||replying;
  retryReply.hidden=!connected||replying||queued||!retryMessage;
  retrySend.disabled=submit.disabled;
  const speaker=groupProgress&&names.get(groupProgress.speaker_id);
  const nextSpeaker=groupProgress?.discussion&&names.get(groupProgress.next_speaker_id);
  speakingLabel.textContent=speaker?
   [speaker+' 正在发言 · '+groupProgress.step+'/'+groupProgress.total,nextSpeaker&&'下一位 '+nextSpeaker].filter(Boolean).join(' · '):
   '正在回复…';
  typing.setAttribute('aria-label',speakingLabel.textContent);
  replyControls.hidden=stopReply.hidden&&replyNow.hidden&&retryReply.hidden;
  stopReply.disabled=replyNow.disabled=retryReply.disabled=controlBusy||sending;
  activity.textContent=replying?(speaker?speaker+' 正在发言':'正在回复…'):queued?'等待本轮回复':endpoint?(kind==='group'?'群聊已连接':'私聊已连接'):'本机记录';
 };
 async function controlReply(action){
  if(controlBusy||sending||!isOpen()||!endpoint||!window.EmoiRelay?.enabled)return;
  const choice=retryMessage;
  if(action==='retry'&&!choice)return;
  controlBusy=true;sentCount++;updateSend();
  try{
   const data=await window.EmoiRelay.json(endpoint.replace(/\/messages$/,'/reply-control'),'POST',{
    action,...(action==='retry'?{message_id:choice.id,attempt:choice.attempt}:{})
   });
   if(!isOpen())return;
   replying=Boolean(data.replying);queued=false;retryMessage=null;reportedHold=null;
   if(refreshRequest)await refreshRequest.catch(()=>{});
   await refresh();
  }catch(error){if(isOpen())report(error.message)}
  finally{controlBusy=false;if(isOpen())updateSend()}
 }
 function uploadFile(blob,kind,mime,extension){
  const basename=(blob.name||'').split(/[\\/]/).pop().replace(/\.[^.]+$/,'').trim().slice(0,100);
  return new File([blob],(basename||kind)+'.'+extension,{type:mime});
 }
 function setAttachment(blob,kind,duration){
  if(sending||recording)return;
  const mime=blob.type.split(';')[0].toLowerCase();
  const ext=(kind==='voice'?audioTypes:kind==='video'?videoTypes:imageTypes).get(mime);
  if(!ext||!blob.size||blob.size>MAX_MEDIA_BYTES){report('请选择支持的格式，附件大小须在 8 MB 以内');return}
  setPending({file:uploadFile(blob,kind,mime,ext),kind,duration});
 }
 function setMediaFiles(files){
  if(sending||recording||starting)return;
  const items=attachment?.kind==='collection'?[...attachment.items]:[];
  if(attachment&&attachment.kind!=='collection'){
   if(!attachment.file||!['image','video'].includes(attachment.kind)){report('请先发送或移除当前附件。');return}
   items.push(attachment);
  }
  if(items.length+files.length>MAX_MEDIA_FILES){report('每条消息最多添加 8 项媒体。');return}
  for(const file of files){
   const mime=file.type.toLowerCase(),kind=videoTypes.has(mime)?'video':'image';
   const ext=(kind==='video'?videoTypes:imageTypes).get(mime);
   if(!ext||!file.size||file.size>MAX_MEDIA_BYTES){report('请选择支持的图片或视频格式，单个文件须在 8 MB 以内。');return}
   items.push({kind,file:uploadFile(file,kind,mime,ext)});
  }
  if(items.filter(item=>item.kind==='video').length>1){report('每条消息最多添加 1 个视频。');return}
  if(items.reduce((size,item)=>size+item.file.size,0)>MAX_BATCH_BYTES){report('本条消息的附件合计须在 24 MB 以内。');return}
  report('');setPending(items.length===1?items[0]:{kind:'collection',items});
 }
 function setPending(value){
  attachment=value;
  clearDraft();
  if(!value){preview.hidden=true;preview.replaceChildren();updateSend();return}
  const {kind}=value;
  const remove=button('移除附件','close',()=>{if(!sending)setPending(null)},'ep-im-remove');
  preview.classList.toggle('ep-voice-draft',kind==='voice');
  if(kind==='voice'){
   const send=button('发送语音','arrow',null,'ep-im-submit');send.type='submit';send.setAttribute('form','ep-im-send-form');
   const capsule=document.createElement('div');capsule.className='ep-voice-capsule';
   capsule.append(voicePlayer(previewURL(value.file),value.duration),send);preview.replaceChildren(remove,capsule);
  }else if(kind==='album_photos'){
   const strip=document.createElement('div');strip.className='ep-im-media-draft';
   value.photos.forEach((photo,index)=>{
    const tile=document.createElement('div');tile.className='ep-im-draft-tile';
    const thumb=document.createElement('img');thumb.alt='相册照片预览';
    void window.EmoiRelay.media(photo.attachment).then(url=>{if(thumb.isConnected)thumb.src=url})
     .catch(()=>{thumb.alt='图片暂不可用'});
    const more=button('移除第 '+(index+1)+' 张照片','close',()=>{
     if(sending)return;
     const photos=value.photos.filter(item=>item.id!==photo.id);
     setPending(photos.length?window.EmoiAlbums.draft(photos):null);
    },'ep-im-draft-remove');
    tile.append(thumb,more);strip.append(tile);
   });
   preview.replaceChildren(strip);
  }else if(kind==='collection'||(['image','video'].includes(kind)&&value.file)){
   const items=kind==='collection'?value.items:[value];
   const strip=document.createElement('div');strip.className='ep-im-media-draft';
   items.forEach((item,index)=>{
    const tile=document.createElement('div');tile.className='ep-im-draft-tile';
    const thumb=document.createElement(item.kind==='video'?'video':'img');
    if(item.kind==='video'){thumb.preload='metadata';thumb.muted=true;thumb.playsInline=true;thumb.setAttribute('aria-label','视频预览')}
    else thumb.alt='照片预览';
    thumb.src=previewURL(item.file);
    const more=button('移除第 '+(index+1)+' 项附件','close',()=>{
     if(sending)return;
     const left=items.filter((_,position)=>position!==index);
     setPending(left.length>1?{kind:'collection',items:left}:left[0]||null);
    },'ep-im-draft-remove');
    tile.append(thumb,more);strip.append(tile);
   });
   preview.replaceChildren(strip);
  }else{
   const description=kind==='transfer'?'转给 '+value.contact_name+' · '+value.points+' 点':
    kind==='pat'?value.action+value.target_name+value.suffix:['trip','trip_memory','todo','wish','track','meal','meal_proposal','reading','reading_invite','cinema_mark','reading_notes','reading_review','family_recap'].includes(kind)?value.title:mediaLabels[kind];
   remove.textContent='移除';preview.replaceChildren(document.createTextNode(description+' · 待发送'),remove);
  }
  preview.hidden=false;setPicker(false);updateSend();
 }
 async function recordVoice(stopOnSilence=false,gesture=null){
  if(recording){stopRecording();return}
  if(starting||sending||attachment)return;
  input.blur();setPicker(false);
  if(!window.MediaRecorder||!navigator.mediaDevices?.getUserMedia){report('当前浏览器无法录音');return}
  starting=true;updateSend();
  let stream;
  try{
   stream=await navigator.mediaDevices.getUserMedia({audio:true});
   if(!isOpen()||document.hidden||gesture?.released){stream.getTracks().forEach(track=>track.stop());return}
   const mime=[...audioTypes.keys()].find(type=>MediaRecorder.isTypeSupported(type));
   const recorder=mime?new MediaRecorder(stream,{mimeType:mime}):new MediaRecorder(stream);
   const chunks=[];
   let stopMeter=()=>{};
   recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
   recorder.onstop=()=>{
    clearTimeout(limit);clearInterval(clock);stopMeter();stream.getTracks().forEach(track=>track.stop());recording=null;
    if(!isOpen())return;
    if(chunks.length&&!failed&&!gesture?.cancelled){
     setAttachment(new Blob(chunks,{type:recorder.mimeType||chunks[0].type}),'voice',(performance.now()-startedAt)/1000);
     if(gesture?.released&&attachment?.kind==='voice')footer.requestSubmit();
    }
    updateSend();
   };
   let failed=false;
   recorder.onerror=()=>{failed=true;if(recorder.state==='recording')recorder.stop();stream.getTracks().forEach(track=>track.stop());report('录音中断')};
   recorder.start();
   const startedAt=performance.now();elapsed.textContent='0:00';
   const clock=setInterval(()=>{elapsed.textContent=mmss((performance.now()-startedAt)/1000)},250);
   const limit=setTimeout(()=>{if(recorder.state==='recording')recorder.stop()},60000);
   recording={recorder,stream};
   if(stopOnSilence===true)stopMeter=window.EmoiSensors.monitorSpeech(stream,stopRecording);

  }catch{stream?.getTracks().forEach(track=>track.stop());report('无法录音 · 请检查麦克风权限')}
  finally{starting=false;updateSend()}
 }
 const rendered=new Map();
 let hydrated=false;
 function paint(){
  const drafts=focusMessage?[]:(local[key]||[]).filter(msg=>msg.delivery==='local_only');
  const count=drafts.length+remoteRows.length;
  const rows=[...drafts.slice(-visibleCount),...remoteRows.slice(-visibleCount)];
  rows.sort((a,b)=>String(a.created_at).localeCompare(String(b.created_at)));
  if(rows.length>visibleCount)rows.splice(0,rows.length-visibleCount);
  older.hidden=count<=visibleCount&&!serverHasOlder;
  const atBottom=stickToBottom;
  const scrollPosition=body.scrollTop;
  initial.hidden=rows.length>0;
  const fragments=[], keep=new Set();
  let prior=null;
  for(const row of rows){
   const showTime=!prior||Date.parse(row.created_at)-Date.parse(prior.created_at)>=30*60*1000;
   const sameSender=!showTime&&row.author===prior.author&&row.contact_id===prior.contact_id;
   const signature=JSON.stringify([row.deleted_at,row.text,row.attachment,row.delivery,row.call_state,row.ob_status,row.receipt,row.contact_reaction,row.gift_id,row.starred,row.feedback,row.revision,row.family_sources,row.quote,row.speech,sameSender]);
   let entry=rendered.get(row.id);
   if(!entry||entry.signature!==signature){
    const cardAction={stock_proposal:'stock-proposal',todo:'todo',wish:'wish'}[row.attachment?.kind];
    const answerCard=endpoint&&cardAction?async changes=>{
     if(cardAction==='todo')sentCount++;
     try{
      const {message}=await window.EmoiRelay.json(endpoint+'/'+encodeURIComponent(row.id)+'/'+cardAction,'PATCH',changes);
      const results=[message];
      if(cardAction==='todo'){
       const card=message.attachment;
       for(const other of remoteRows){
        const linked=other.attachment;
        if(other.id!==message.id&&linked?.kind==='todo'&&linked.todo_id===card.todo_id&&linked.occurrence===card.occurrence){
         results.push({...other,attachment:{...linked,editable:card.editable,done:card.done,version:card.version}});
        }
       }
      }
      if(cardAction==='wish'){
       const card=message.attachment;
       for(const other of remoteRows){
        const linked=other.attachment;
        if(other.id!==message.id&&linked?.kind==='wish'&&linked.wish_id===card.wish_id&&linked.contact_id===card.contact_id){
         results.push({...other,attachment:{...linked,status:card.status,editable:card.editable,version:card.version}});
        }
       }
      }
      if(isOpen()&&mergeMessages(results))paint();
     }catch(error){if((cardAction==='todo'||cardAction==='wish')&&error.status===409)void refresh();throw error}
    }:null;
    const node=messageBubble(row,names,kind==='group'&&!sameSender,registerURL,
     endpoint?mode=>openCall(item,mode,endpoint,members):null,answerCard);
    if(kind==='group'&&row.author==='contact'){
     const slot=members.findIndex(member=>member.id===row.contact_id);
     if(slot>=0)node.dataset.groupSpeaker=String(slot%2);
    }
    if(row.deleted_at)node.querySelector('.ep-im-bubble').textContent='此消息已隐藏';
    if(row.delivery==='interrupted_reply'){
     const interrupted=document.createElement('small');interrupted.className='ep-im-delivery';
     interrupted.textContent='生成已中止';node.append(interrupted);
    }
    if(row.quote){
     const source=button('定位引用原话','info',()=>{
      const existing=rendered.get(row.quote.id)?.node;
      if(existing){existing.tabIndex=-1;existing.focus({preventScroll:true});existing.scrollIntoView({block:'center'});return}
      if(sending||input.value.trim()||attachment||quoteDraft){report('请先发送当前草稿，再定位较早的引用。');return}
      jump?.(row.quote.id);
     },'ep-im-quote');
     source.textContent=row.quote.speaker+' · '+row.quote.text;
     node.querySelector('.ep-im-bubble')?.prepend(source);
    }
    if(row.speech){
     renderAttachment(node.querySelector('.ep-im-bubble'),row.speech,registerURL);
    }else if(endpoint&&window.EmoiRelay?.enabled&&row.author==='contact'&&!row.attachment&&!row.gift_id
         &&row.delivery!=='historical'&&row.text?.trim()&&row.text.length<=5000){
     const speak=button('生成语音','wave',async()=>{
      speak.disabled=true;
      try{
       const {speech}=await window.EmoiRelay.request(endpoint+'/'+encodeURIComponent(row.id)+'/speech',{method:'POST',timeout:180000});
       if(isOpen()&&mergeMessages([{...row,speech}]))paint();
      }catch(error){if(isOpen())report(error.message)}
      finally{speak.disabled=false}
     },'ep-im-read-aloud');
     node.append(speak);
    }
    if(row.id===focusMessage){
     node.classList.add('ep-im-search-target');node.tabIndex=-1;
    }
    if(endpoint&&!row.deleted_at&&row.delivery!=='local_only'&&window.EmoiChatTools){
     const menu=button([row.starred?'已加星标':'',row.original_text!==undefined?'已编辑':'','消息操作'].filter(Boolean).join(' · '),'info',()=>{
      if(!window.EmoiRelay?.enabled)return;
      const url=endpoint+'/'+encodeURIComponent(row.id);
      const update=async(path,changes)=>{
       const data=await window.EmoiRelay.json(url+path,'PATCH',changes);
       if(isOpen()&&mergeMessages([data.message]))paint();
      };
      const editable=!row.attachment&&!row.gift_id&&!row.call_state&&!['historical','queued','replying'].includes(row.delivery);
      window.EmoiChatTools.marks(row,changes=>update('/mark',changes),editable?{
       save:(text,revision)=>update('/content',{text,revision}),
       regenerate:(revision,instruction,generation_id)=>window.EmoiRelay.request(url+'/regenerate',{
        method:'POST',body:JSON.stringify({revision,instruction,generation_id}),timeout:98000
       }),
       stop:generation_id=>window.EmoiRelay.json(url+'/regenerate/stop','POST',{generation_id}),
       versions:()=>window.EmoiRelay.request(url+'/versions')
      }:null,focusMessage?null:()=>setQuote(row),async()=>{
       const {message}=await window.EmoiRelay.request(url,{method:'DELETE'});
       if(quoteDraft?.id===row.id)setQuote(null);
       if(isOpen()&&mergeMessages([message]))paint();
       void refresh();
      });
     },'ep-im-message-menu');
     menu.textContent=row.starred?'★':'⋯';node.append(menu);
     let pressTimer;
     const release=()=>clearTimeout(pressTimer);
     node.addEventListener('pointerdown',event=>{
      if(event.pointerType!=='touch'||event.target.closest('button,a,audio,video'))return;
      const {clientX:x,clientY:y}=event;
      release();pressTimer=setTimeout(()=>{
       if(window.getSelection()?.toString())return;
       menu.click();
      },550);
      node.onpointermove=move=>{if(Math.hypot(move.clientX-x,move.clientY-y)>10)release()};
     });
     for(const type of ['pointerup','pointerleave','pointercancel'])node.addEventListener(type,release);
    }
    if(!sameSender&&row.author==='contact'&&row.attachment?.kind!=='routine_reminder'){
     const speaker=kind==='group'?members.find(member=>member.id===row.contact_id):item;
     const thumb=document.createElement('span');thumb.className='ep-art-only ep-im-sender-avatar';
     thumb.textContent=(speaker?.name||'AI').slice(0,1);
     if(speaker)void window.EmoiAvatars?.paint(thumb,speaker.id,speaker.profile?.avatar);
     node.prepend(thumb);
    }
    if(startedFromStory&&row.nonce?.startsWith('reply:')&&storyTurns.has(row.nonce.split(':')[1])&&row.author==='contact'&&row.text&&!row.attachment){
     const clip=button('收进这篇番外','info',async()=>{
      clip.disabled=true;
      try{
       const records=await window.EmoiApp.loadWorkspaceRecords();
       const chapter=records.find(record=>record.id===storyId&&(record.kind==='story_chapter'||record.data?.emoi_story));
       if(!chapter)throw Error('找不到这篇番外');
       const ids=chapter.data.story_replies||[];
       if(!ids.includes(row.id)){
        const content=[chapter.content,row.text].filter(Boolean).join('\n\n');
        if(content.length>24000)throw Error('番外达到本篇保存上限');
        await window.EmoiApp.putWorkspaceRecord({...chapter,content,data:{...chapter.data,
         ...(chapter.kind==='story_chapter'?{chapter_status:'draft'}:{}),story_replies:[...ids,row.id].slice(-100)}});
       }
       clip.textContent='已收进番外';
      }catch(error){report(error.message);clip.disabled=false}
     },'ep-space-action ep-story-clip');
     clip.textContent='收进这篇番外';node.append(clip);
    }
    if(hydrated&&!entry)node.classList.add('ep-im-arriving');
    entry={signature,node,time:entry?.time};rendered.set(row.id,entry);
   }
   if(showTime){
    if(!entry.time){entry.time=document.createElement('time');entry.time.className='ep-im-date';entry.time.textContent=formatDate(row.created_at)}
    fragments.push(entry.time);
   }
   if(sameSender)rendered.get(prior.id).node.classList.add('ep-im-continues');
   entry.node.classList.remove('ep-im-continues');
   entry.node.classList.toggle('ep-im-joined',sameSender);
   fragments.push(entry.node);keep.add(row.id);prior=row;
  }
  for(const id of rendered.keys())if(!keep.has(id))rendered.delete(id);
  // Keep audio, focus and existing bubbles attached during polling.
  const nextNodes=new Set(fragments);
  for(const node of [...history.children])if(!nextNodes.has(node)){
   node.querySelector('[data-media="track"] audio')?.pause();node.remove();
  }
  let anchor=history.firstChild;
  for(const node of fragments){
   if(node===anchor)anchor=anchor.nextSibling;
   else history.insertBefore(node,anchor);
  }
  body.scrollTop=atBottom?body.scrollHeight:scrollPosition;
 }
 function schedule(){
  clearTimeout(timer);
  if(isOpen()&&endpoint&&!focusMessage)timer=setTimeout(refresh,queued||replying?1000:8000);
 }
 function mergeMessages(incoming){
  const saved=new Map(remoteRows.map(row=>[row.id,row]));
  let changed=false;
  for(let row of incoming){
   const previous=saved.get(row.id);
   if(previous&&!row.deleted_at&&(previous.deleted_at||(previous.revision??0)>(row.revision??0)))continue;
   if(row.attachment?.kind==='stock_proposal'&&row.attachment.state==='pending'&&
      previous?.attachment?.kind==='stock_proposal'&&previous.attachment.state!=='pending'){
    row={...row,attachment:previous.attachment};
   }
   if(!previous||JSON.stringify(previous)!==JSON.stringify(row)){saved.set(row.id,row);changed=true}
  }
  if(changed){
   remoteRows=[...saved.values()].sort((a,b)=>a.created_at.localeCompare(b.created_at));
   saveConversation();
  }
  return changed;
 }
 older.onclick=async()=>{
  const position=body.scrollTop, previousHeight=body.scrollHeight;
  older.disabled=true;
  try{
   if(serverHasOlder&&oldestServerId&&(remoteRows.length<=visibleCount||remoteRows[0]?.id===oldestServerId)){
    const result=await window.EmoiRelay.request(endpoint+'?before='+encodeURIComponent(oldestServerId),{timeout:8000});
    if(!isOpen())return;
    mergeMessages(result.messages);
    oldestServerId=result.messages[0]?.id||oldestServerId;serverHasOlder=result.has_more;
   }
   visibleCount+=60;stickToBottom=false;paint();
   body.scrollTop=position+body.scrollHeight-previousHeight;
  }catch{if(isOpen())report('暂时无法加载更早的消息')}
  finally{older.disabled=false}
 };
 async function refresh(){
  if(!isOpen()||!endpoint||!window.EmoiRelay?.enabled||refreshRequest||focusMessage)return;
  if(document.hidden){schedule();return}
  const observedSend=sentCount;
  refreshRequest=window.EmoiRelay.request(endpoint,{timeout:8000});
  try{
   const result=await refreshRequest;
   if(!isOpen()||observedSend!==sentCount)return;
   const incoming=result.messages||[];
   if(!oldestServerId){oldestServerId=incoming[0]?.id;serverHasOlder=Boolean(result.has_more)}
   if(incoming.some(row=>row.attachment?.kind==='call_invite'&&!row.call_state))window.dispatchEvent(new Event('emoi-call-available'));
   queueGroupSpeech(incoming,hydrated);
   const changed=mergeMessages(incoming);
   replying=Boolean(result.replying);queued=Boolean(result.queued);retryMessage=result.retry_message||null;
   if(!replying)showPreview(null);
   groupProgress=result.group_progress||null;
   if(sceneChip&&result.intimacy)sceneChip.hidden=result.intimacy.state!=='active';
   if(!queued)reportedHold=null;
   syncKeyboardReply();
   const state=result.group_turn?.state;
   const groupNotice={unavailable:'这次群聊发言没有收到模型回复',partial:'群成员完成了部分发言',skipped:'群成员跳过了这轮',interrupted:'这轮群聊发言已中断',stopped:'已停止这轮群聊发言'}[state]||'';
   report(!result.model_connected?'未绑定回复模型':queued?(keyboardMode()?'收起键盘后回复':'等你说完再回复…'):replying?'':groupNotice);
   if(changed||!hydrated)paint();
   hydrated=true;updateSend();
  }catch{
   if(isOpen())report('暂时无法同步会话');
  }finally{
   refreshRequest=null;schedule();
  }
 }
 async function locateMessage(){
  const target=focusMessage;
  try{
   report('正在定位原话…');
   const result=await window.EmoiRelay.request(endpoint+'?around='+encodeURIComponent(target)+'&limit=58');
   if(!isOpen()||focusMessage!==target)return;
   remoteRows=result.messages;oldestServerId=remoteRows[0]?.id;serverHasOlder=Boolean(result.has_more);
   stickToBottom=false;paint();report('');
   requestAnimationFrame(()=>{
    const node=rendered.get(target)?.node;if(!node?.isConnected)return;
    node.focus({preventScroll:true});node.scrollIntoView({block:'center'});
   });
  }catch(error){if(isOpen()&&focusMessage===target)report(error.message)}
 }
 function returnToLatest(){
  focusMessage='';newest.hidden=true;resume.hidden=true;oldestServerId=undefined;serverHasOlder=false;visibleCount=60;
  remoteRows=(local[key]||[]).filter(msg=>msg.delivery!=='local_only');
  stickToBottom=true;paint();updateSend();void refresh();
 }
 // Previously synced rows remain available during a temporary disconnect.
 remoteRows=focusMessage?[]:(local[key]||[]).filter(msg=>msg.delivery!=='local_only');
 paint();
 if(endpoint&&window.EmoiRelay?.enabled)void (focusMessage?locateMessage():refresh());
 else{report('未连接会话服务器 · 消息保存在本机');hydrated=true}
 updateSend();
 const refreshPlaceholder=()=>{input.placeholder='输入消息…'};
 refreshPlaceholder();
 const modeObserver=new MutationObserver(()=>{if(isOpen())refreshPlaceholder();else modeObserver.disconnect()});
 modeObserver.observe(document.body,{attributes:true,attributeFilter:['data-ui-mode']});
 input.addEventListener('compositionstart',()=>{composing=true;inputRevision++;signalTyping();checkKeyboard()});
 input.addEventListener('compositionend',()=>{
  composing=false;inputRevision++;signalTyping();filterEmojiInput(input);updateSend();checkKeyboard();
 });
 input.addEventListener('input',event=>{
  inputRevision++;signalTyping();checkKeyboard();
  if(!event.isComposing)filterEmojiInput(input);
  updateSend();input.style.height='32px';input.style.height=Math.min(input.scrollHeight,94)+'px';
 });
 input.addEventListener('paste',event=>{
  if(focusMessage||sending||recording||starting)return;
  const clipboard=event.clipboardData;
  if(!clipboard)return;
  const files=clipboard.files.length?[...clipboard.files]:[...clipboard.items]
   .filter(item=>item.kind==='file').map(item=>item.getAsFile());
  const images=files.filter(file=>file&&imageTypes.has(file.type.toLowerCase()));
  if(images.length){event.preventDefault();setMediaFiles(images)}
 });
 input.addEventListener('keydown',e=>{if(e.key==='Enter'&&localStorage.getItem('emoi-message-enter')!=='off'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();if(!submit.disabled)footer.requestSubmit()}});
 footer.onsubmit=async e=>{
  e.preventDefault();
  const text=withoutEmoji(input.value).trim(), media=attachment, voice=voiceCheck.checked;
  if(focusMessage||(!text&&!media)||sending||controlBusy||recording||starting)return;
  if(media?.kind==='transfer'&&[...text].length>500){report('虚拟转账留言最多 500 字');return}
  const sentRevision=inputRevision;
  const quote=quoteDraft;
  if(quote&&(!endpoint||!window.EmoiRelay?.enabled)){report('连接服务器后可发送引用回复。');return}
  const files=media?.kind==='collection'?media.items.map(item=>item.file):media?.file?[media.file]:[];
  const totalBytes=files.reduce((total,file)=>total+file.size,0);
  retrySend.hidden=true;uploadBar.hidden=!totalBytes;uploadMeter.hidden=!totalBytes;uploadMeter.value=0;
  uploadStatus.textContent=totalBytes?'准备上传…':'';
  function paintUpload(ratio){
   uploadMeter.value=ratio;
   uploadStatus.textContent=ratio===1?'附件已上传，正在发送…':'正在上传 '+Math.round(ratio*100)+'%';
  }
  sending=true;updateSend();
  try{
   if(endpoint&&window.EmoiRelay?.enabled){
    if(pendingRequest?.text!==text||pendingRequest?.media!==media||pendingRequest?.voice!==voice||pendingRequest?.quote!==quote)
     pendingRequest={text,media,voice,quote,nonce:crypto.randomUUID()};
    if(media?.kind==='album_photos')pendingRequest.attachment={kind:'album_photos',ids:media.photos.map(photo=>photo.id)};
    if(media?.kind==='location')pendingRequest.attachment=media;
    if(media?.kind==='transfer')pendingRequest.attachment={kind:'transfer',points:media.points,contact_id:media.contact_id};
    if(media?.kind==='pat')pendingRequest.attachment=media;
    if(media?.kind==='trip')pendingRequest.attachment={kind:'trip',trip_id:media.trip_id};
    if(media?.kind==='trip_memory')pendingRequest.attachment={kind:'trip_memory',memory_id:media.memory_id,version:media.version};
    if(media?.kind==='todo')pendingRequest.attachment={kind:'todo',todo_id:media.todo_id};
    if(media?.kind==='wish')pendingRequest.attachment={kind:'wish',wish_id:media.wish_id,version:media.version};
    if(media?.kind==='track')pendingRequest.attachment={kind:'track',track_id:media.track_id};
    if(media?.kind==='cinema_mark')pendingRequest.attachment={kind:'cinema_mark',entry_id:media.entry_id,mark_id:media.mark_id};
    if(media?.kind==='reading_notes')pendingRequest.attachment={kind:'reading_notes',book_id:media.book_id,set_id:media.set_id};
    if(media?.kind==='reading_review')pendingRequest.attachment={kind:'reading_review',book_id:media.book_id,review_id:media.review_id};
    if(media?.kind==='family_recap')pendingRequest.attachment={kind:'family_recap',recap_id:media.recap_id};
    if(media?.kind==='meal')pendingRequest.attachment={kind:'meal',day:media.day,slot:media.slot,revision:media.revision};
    if(media?.kind==='meal_proposal')pendingRequest.attachment={kind:'meal_proposal',day:media.day,slot:media.slot,
     recipe_id:media.recipe_id,recipe_version:media.recipe_version};
    if(media?.kind==='reading_invite')pendingRequest.attachment={kind:'reading',book_id:media.book_id,para:media.para,invite:true};
    if(media?.kind==='reading')pendingRequest.attachment={kind:'reading',book_id:media.book_id,para:media.para};
    if(media?.sharedId)pendingRequest.attachment={kind:'sticker',id:media.sharedId};
    if(media?.kind==='collection'&&!pendingRequest.attachment){
     const parts=pendingRequest.parts??=[];
     let uploadedBytes=0;
     for(const [index,item] of media.items.entries()){
      if(!parts[index]){
       const uploaded=await window.EmoiRelay.upload(item.file,ratio=>paintUpload((uploadedBytes+ratio*item.file.size)/totalBytes));
       parts[index]={kind:item.kind,id:uploaded.url.split('/').pop(),name:item.file.name};
      }
      uploadedBytes+=item.file.size;
      paintUpload(uploadedBytes/totalBytes);
     }
     pendingRequest.attachment={kind:'collection',items:parts};
    }
    if(media?.file&&!pendingRequest.attachment){
     const uploaded=await window.EmoiRelay.upload(media.file,paintUpload);
     pendingRequest.attachment={kind:media.kind,id:uploaded.url.split('/').pop(),duration:media.duration,name:media.file.name};
    }
    const {nonce,attachment:uploaded}=pendingRequest;
    const answer=await window.EmoiRelay.request(endpoint,{method:'POST',
     body:JSON.stringify({text,nonce,device_request:window.EmoiWhisperDevice?.prepare(conversationId),attachment:uploaded,quote_id:quote?.id,voice_reply:voice,delay_reply:replyDelay(),wait_keyboard:keyboardMode()}),timeout:media?.kind==='voice'?60000:30000});
    pendingRequest=null;sentCount++;
    const row=answer.message;
    if(startedFromStory)storyTurns.add(row.id);
    remoteRows=remoteRows.filter(msg=>msg.id!==row.id);
    remoteRows.push(row);replying=replying||row.delivery==='replying';queued=queued||row.delivery==='queued';
    if(row.delivery==='queued'&&keyboardMode()){reportedHold=true;lastHold=Date.now()}
    if(inputRevision!==sentRevision)signalTyping();
    saveConversation();
    if(!isOpen())return;
    if(answer.call_queued)window.dispatchEvent(new Event('emoi-call-available'));
    report(replying?'等待 AI 回复…':queued?(keyboardMode()?'收起键盘后回复':'等你说完再回复…'):
     row.delivery==='stored_not_delivered'?'未绑定回复模型':row.delivery==='group_manual'?'已发送，点名后开始回复':'');
    schedule();
   }else{
    if(media?.kind==='album_photos')throw Error('连接 Émoi 服务后才能发送相册照片。');
    if(media?.kind==='transfer')throw Error('连接 Émoi 服务后才能转账。');
    if(media?.kind==='pat')throw Error('连接 Émoi 服务后才能发送拍拍。');
    if(media?.kind==='trip')throw Error('连接 Émoi 服务后才能发送旅行卡片。');
    if(media?.kind==='trip_memory')throw Error('连接 Émoi 服务后才能分享旅行回忆。');
    if(media?.kind==='todo')throw Error('连接 Émoi 服务后才能发送待办卡片。');
    if(media?.kind==='wish')throw Error('连接 Émoi 服务后才能分享心愿。');
    if(media?.kind==='track')throw Error('连接 Émoi 服务后才能分享单曲。');
    if(media?.kind==='meal')throw Error('连接 Émoi 服务后才能分享菜单。');
    if(media?.kind==='meal_proposal')throw Error('连接 Émoi 服务后才能分享菜谱提案。');
    if(media?.kind==='reading')throw Error('连接 Émoi 服务后才能分享共读卡片。');
    if(media?.kind==='cinema_mark')throw Error('连接 Émoi 服务后才能分享观影片段。');
    if(media?.kind==='reading_invite')throw Error('连接 Émoi 服务后才能发送共读邀请。');
    if(media?.kind==='reading_notes')throw Error('连接 Émoi 服务后才能分享共读摘记。');
    if(media?.kind==='reading_review')throw Error('连接 Émoi 服务后才能分享读后感。');
    if(media?.kind==='family_recap')throw Error('连接 Émoi 服务后才能分享家庭回顾。');
    const id=crypto.randomUUID(), rows=local[key]??=[];
    let savedAttachment=media;
    if(media?.kind==='collection'){
     const files=media.items.map((item,index)=>[id+'-'+index,item]);
     await mediaStore(files.map(([localId,item])=>[localId,item.file]));
     savedAttachment={kind:'collection',items:files.map(([localId,item])=>({kind:item.kind,localId}))};
    }else if(media?.file){
     await mediaStore(id,media.file);savedAttachment={localId:id,kind:media.kind,duration:media.duration};
    }
    rows.push({id,author:'human',text:text||'['+mediaLabels[media.kind]+']',
     attachment:savedAttachment,created_at:new Date().toISOString(),delivery:'local_only'});
    if(!save(local)){rows.pop();throw new Error('本机存储已满，消息没有保存')}
   }
   if(!isOpen())return;
   hydrated=true;voiceCheck.checked=false;uploadBar.hidden=true;
   if(quoteDraft===quote)setQuote(null);
   if(inputRevision===sentRevision){input.value='';input.style.height=''}
   if(attachment===media){attachment=null;clearDraft();preview.hidden=true}
   paint();if(stickToBottom)body.scrollTop=body.scrollHeight;
  }catch(error){
   if(isOpen()){
    uploadBar.hidden=false;uploadMeter.hidden=true;retrySend.hidden=false;
    uploadStatus.textContent='未发送 · '+(error.message||'请重试');
   }
  }finally{sending=false;updateSend();syncKeyboardReply()}
 };
 function saveConversation(){
  if(focusMessage)return;
  local[key]=[...(local[key]||[]).filter(msg=>msg.delivery==='local_only'),...remoteRows];
  save(local);
 }
 if(['album_photos','trip','trip_memory','wish','meal','meal_proposal','reading','reading_invite','track','cinema_mark','reading_notes','reading_review','family_recap'].includes(pendingAttachment?.kind)){
  if(endpoint&&window.EmoiRelay.enabled)setPending(pendingAttachment);
  else report('连接会话服务器后才能发送'+(mediaLabels[pendingAttachment.kind]||'相册照片')+'。');
 }
 window.EmoiWallpapers?.activate('chat:'+key);
 void watchReplies();
}
function latest(kind,id){
 return (local[kind+':'+id]||[]).reduce((recent,row)=>!recent||row.created_at>recent.created_at?row:recent,null);
}
window.EmoiMessageApp={startCall:openCall,isInCall:()=>Boolean(activeCall),manageStickers:()=>openStickers(),syncStickers,localMedia:mediaStore,open,latest,pinned,togglePin};
})();
