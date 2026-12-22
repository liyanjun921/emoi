(() => {
'use strict';
const endpoint='/emoi/workspace/trip-memories';
const relay=()=>window.EmoiRelay;

function displayPhoto(img,attachment){
 img.loading='lazy';
 void relay().media(attachment).then(url=>{if(img.isConnected)img.src=url})
  .catch(()=>{img.alt='照片暂不可用'});
}

function pictureGrid(photos,{el,button}){
 const grid=el('div','ep-trip-pictures');
 for(const [index,photo] of photos.entries()){
  const image=el('img');image.alt='';
  const open=button('',()=>{
   const dialog=el('dialog','ep-edit-dialog ep-album-photo');
   dialog.setAttribute('aria-label','旅行照片');
   const full=el('img');full.alt='旅行照片 '+(index+1);
   dialog.append(full,button('关闭',()=>dialog.close()));document.body.append(dialog);
   dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
   displayPhoto(full,photo.attachment);
  });
  open.classList.add('ep-trip-thumbnail');open.setAttribute('aria-label','查看旅行照片 '+(index+1));
  open.append(image);grid.append(open);displayPhoto(image,photo.attachment);
 }
 return grid;
}

function shareCard(row,u,area,{el,button}){
 const draft={kind:'trip_memory',memory_id:row.id,version:row.version,title:row.title};
 if(!row.contact_id){
  window.EmoiHomeActivities.shareInMessage(area,u,'分享「'+row.title+'」',draft,{el,button});
  return;
 }
 area.replaceChildren();
 const person=u.contacts().find(entry=>entry.id===row.contact_id);
 if(person)area.append(el('h3','','分享专属回忆'),button('发给'+person.name,
  ()=>u.openContactConversation(person.id,'','','',draft)));
 else area.append(el('p','ep-space-status','联系人已不可用。'));
 area.append(button('取消',()=>{area.hidden=true}));area.hidden=false;
}

function card(row,u,ui,{edit,remove,open=false}={}){
 const {el,button}=ui;
 const record=el('details','ep-space-card ep-trip-memory');
 const summary=el('summary','',row.title),content=el('div','ep-trip-memory-body');
 const tools=el('div','ep-native-actions'),share=el('div','ep-native-actions'),feedback=el('p','ep-space-status');
 share.hidden=true;feedback.setAttribute('role','status');
 const person=u.contacts().find(entry=>entry.id===row.contact_id);
 content.append(el('small','',[row.day,row.trip_title,row.contact_id?(person?.name||'联系人')+'的专属回忆':'共享'].join(' · ')));
 if(row.note)content.append(el('p','ep-native-text',row.note));
 const gallery=el('div');
 if(row.photos.length)content.append(gallery);
 if(row.mentions.length){
  const links=el('div','ep-native-actions');
  for(const entry of row.mentions){
   const label='聊过 · '+entry.title;
   if(entry.archived)links.append(el('small','',label+'（已归档）'));
   else if(entry.kind==='group')links.append(button(label,()=>u.openGroupConversation(entry.conversation_id,entry.message_id)));
   else if(entry.contact_id)links.append(button(label,()=>u.openContactConversation(entry.contact_id,'','',entry.message_id)));
  }
  content.append(links);
 }
 tools.append(button('分享到聊天',()=>shareCard(row,u,share,ui)));
 if(edit)tools.append(button('编辑回忆',()=>edit(row)));
 else tools.append(button('打开原旅行',()=>u.openApp('trip',{tripId:row.trip_id,memoryId:row.id})));
 if(remove)tools.append(button('删除回忆',async()=>{
  if(!confirm('删除这条旅行回忆？已经发出的聊天卡片仍可查看。'))return;
  try{await remove(row)}catch(error){feedback.textContent=error.message}
 }));
 if(!row.contact_id)tools.append(button('存为番外草稿',async()=>{
  try{await window.EmoiSpaces.storyFromActivity('trip_memory',row.id)}
  catch(error){feedback.textContent=error.message}
 }));
 content.append(tools,share,feedback);
 record.append(summary,content);record.open=open;
 function loadPictures(){
  if(record.open&&row.photos.length&&!gallery.childElementCount)gallery.append(pictureGrid(row.photos,ui));
 }
 record.ontoggle=loadPictures;
 if(open)requestAnimationFrame(loadPictures);
 return record;
}

function mount(host,u,ui){
 const {el,button,field,status}=ui;
 const panel=el('section','ep-space-card ep-trip-memories');panel.hidden=true;
 const heading=el('h2','','旅行回忆'),list=el('div','ep-native-list');
 const form=el('form','ep-space-form');form.hidden=true;
 const title=field(form,'标题',el('input'));title.required=true;title.maxLength=140;
 const date=field(form,'回忆日期',el('input'));date.type='date';date.required=true;
 const audience=field(form,'保存位置',el('select'));
 const notes=field(form,'感想或旅行线索',el('textarea'));notes.rows=3;notes.maxLength=1600;
 const selectedPhotos=el('div','ep-trip-photo-selection');
 const picker=el('details','ep-trip-photo-picker');picker.append(el('summary','','从相册选照片'));
 const gallery=el('div','ep-trip-pictures'),albumFilter=el('select');
 albumFilter.setAttribute('aria-label','筛选相簿');
 const more=button('显示更多照片',()=>{cap+=18;paintPicker()});
 const openAlbums=button('打开相册',()=>u.openApp('albums'));
 picker.append(albumFilter,gallery,more,openAlbums);
 const save=el('button','ep-space-action','保存回忆');save.type='submit';
 const caption=el('span','ep-space-status');caption.setAttribute('role','status');
 const feedback=status(panel);
 form.append(caption,selectedPhotos,picker,save,button('收起编辑',()=>{form.hidden=true}));
 panel.prepend(heading,button('添加回忆',()=>begin()),button('收起旅行回忆',()=>{
  panel.hidden=true;journey=null;recordId=null;ticket++;
 }));
 panel.append(form,list);host.append(panel);
 let journey=null,recordId=null,focus='',ticket=0,revision=0,busy=false,picked=new Map();
 let albums=null,cap=18,albumRequest=0;
 const path=()=>'/emoi/workspace/trips/'+encodeURIComponent(journey.id)+'/memories';

 function audiences(previous=''){
  const options=u.contacts().map(person=>new Option(person.name+'的 Room',person.id));
  if(previous&&!options.some(item=>item.value===previous))options.push(new Option('原联系人（已不可用）',previous));
  audience.replaceChildren(new Option('共享旅行回忆',''),...options);audience.value=previous;
 }
 function begin(row,photo){
  if(!journey||busy)return;
  recordId=row?.id||crypto.randomUUID();revision=row?.version||0;form.hidden=false;
  title.value=row?.title||'';notes.value=row?.note||'';date.value=row?.day||journey.data.end;
  audiences(row?.contact_id||'');
  picked=new Map((row?.photos||(photo?[photo]:[])).map(photo=>[photo.id,photo]));
  picker.open=false;feedback.textContent='';paintSelection();form.scrollIntoView({block:'nearest'});
 }
 function paintSelection(){
  caption.textContent='已选 '+picked.size+' / 4 张';
  selectedPhotos.replaceChildren();
  for(const [index,photo] of [...picked.values()].entries()){
   const label=button('移除照片 '+(index+1),()=>{picked.delete(photo.id);paintSelection();paintPicker()});
   selectedPhotos.append(label);
  }
 }
 function paintPicker(){
  if(!picker.open||!albums)return;
  gallery.replaceChildren();
  const photos=albums.photos.filter(photo=>!albumFilter.value||photo.album_id===albumFilter.value);
  for(const [index,photo] of photos.slice(0,cap).entries()){
   const selected=picked.has(photo.id),item=button('',()=>{
    if(picked.has(photo.id))picked.delete(photo.id);
    else if(picked.size<4)picked.set(photo.id,photo);
    else{feedback.textContent='最多选四张照片。';return}
    item.setAttribute('aria-pressed',String(picked.has(photo.id)));paintSelection();
   });
   item.classList.add('ep-trip-thumbnail');item.setAttribute('aria-label','相册照片 '+(index+1));
   item.setAttribute('aria-pressed',String(selected));
   const image=el('img');image.alt='';item.append(image);gallery.append(item);displayPhoto(image,photo.attachment);
  }
  if(!photos.length)gallery.append(el('p','ep-space-status','这个相簿还没有照片。'));
  more.hidden=photos.length<=cap;
 }
 picker.ontoggle=async()=>{
  if(!picker.open)return;
  const ticket=++albumRequest;
  try{
   const latest=await relay().request('/emoi/v2/albums');
   if(ticket!==albumRequest||!panel.isConnected||!picker.open)return;
   albums=latest;const previous=albumFilter.value;
   albumFilter.replaceChildren(new Option('全部相簿',''),...albums.albums.map(album=>new Option(album.name,album.id)));
   if(albums.albums.some(album=>album.id===previous))albumFilter.value=previous;
   cap=18;paintPicker();
  }catch(error){if(ticket===albumRequest)feedback.textContent=error.message}
 };
 albumFilter.onchange=()=>{cap=18;paintPicker()};
 async function refresh(){
  if(!journey||!relay().enabled)return;
  const request=++ticket;
  try{
   const {items}=await relay().request(path());
   if(!panel.isConnected||request!==ticket)return;
   const opened=new Set([...list.children].filter(node=>node.open).map(node=>node.dataset.id));
   list.replaceChildren();
   for(const row of items){
    const open=focus===row.id||opened.has(row.id);
    const node=card(row,u,ui,{edit:begin,open,remove:async item=>{
     await relay().request(path()+'/'+encodeURIComponent(item.id)+'?version='+item.version,{method:'DELETE'});
     if(item.id===recordId){form.hidden=true;recordId=null}
     await refresh();
    }});
    node.dataset.id=row.id;list.append(node);
    if(focus===row.id)requestAnimationFrame(()=>{if(node.isConnected)node.scrollIntoView({block:'center'})});
   }
   if(focus&&!items.some(item=>item.id===focus))feedback.textContent='这条回忆已移除，聊天里仍可查看当时的卡片。';
   focus='';
   if(!items.length)list.append(el('p','ep-space-status','还没有旅行回忆。'));
  }catch(error){if(request===ticket)feedback.textContent=error.message}
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  if(!journey||!recordId||busy)return;
  if(!notes.value.trim()&&!picked.size){feedback.textContent='请写些感想或选择照片。';return}
  busy=save.disabled=true;
  const tripId=journey.id;
  try{
   const {item}=await relay().json(path()+'/'+encodeURIComponent(recordId),'PUT',{
    title:title.value,day:date.value,note:notes.value,contact_id:audience.value,photo_ids:[...picked.keys()],version:revision,
   });
   if(journey?.id!==tripId)return;
   form.hidden=true;focus=item.id;recordId=null;
   await refresh();feedback.textContent='已保存回忆。';
  }catch(error){if(journey?.id===tripId)feedback.textContent=error.message}
  finally{busy=save.disabled=false}
 };
 function open(row,memoryId='',photo=null){
  if(!relay().enabled)return;
  journey=row;focus=memoryId;panel.hidden=false;form.hidden=true;picker.open=false;recordId=null;
  heading.textContent='旅行回忆 · '+row.title;feedback.textContent='';list.replaceChildren();
  panel.scrollIntoView({block:'nearest'});void refresh();
  if(photo)begin(null,photo);
  void u.refreshContacts().then(()=>{if(!form.hidden)audiences(audience.value)}).catch(()=>{});
 }
 return {open,refresh};
}

function room(host,u,ui,contactId){
 const {el,status}=ui;
 if(!relay().enabled)return;
 const list=el('section','ep-native-list'),feedback=status(host);
 host.append(list);
 void relay().request(endpoint+'?contact_id='+encodeURIComponent(contactId)).then(({items})=>{
  if(!host.isConnected)return;
  for(const row of items)list.append(card(row,u,ui));
  if(!items.length)feedback.textContent='在旅行里保存专属回忆后，会出现在这个 Room。';
 }).catch(error=>{if(host.isConnected)feedback.textContent=error.message});
}

window.EmoiTripMemories={mount,room};
})();
