(() => {
 'use strict';
 const relay=window.EmoiRelay, path='/emoi/v2/albums';
 function el(tag,text){const node=document.createElement(tag);if(text)node.textContent=text;return node}
 function validatePhoto(file){
  if(!['image/jpeg','image/png','image/webp'].includes(file.type)||!file.size||file.size>12*1024*1024)
   throw Error('请选择 12 MB 内的 JPG、PNG 或 WebP 图片');
 }
 async function upload(file){
  validatePhoto(file);
  const result=await relay.upload(file);
  return result.url.split('/').pop();
 }
 async function saveBatch(albumId,ids,contact_id=''){
  return relay.json(path+'/'+encodeURIComponent(albumId)+'/photos/batch','POST',{ids,contact_id});
 }
 async function uploadFields(form){
  const fields={};
  for(const input of form.querySelectorAll('[data-profile-picture]')){
   if(input.files[0])fields[input.name]=await upload(input.files[0]);
  }
  return fields;
 }
 const MAX_SELECTED=8, MAX_PHOTO_BYTES=8*1024*1024, MAX_GROUP_BYTES=24*1024*1024;
 function button(text,action){
  const item=el('button',text);item.type='button';item.className='soft-button';item.onclick=action;return item;
 }
 function imageFor(photo){
  const image=el('img');image.alt='';image.loading='lazy';
  if(photo)void relay.media(photo.attachment).then(src=>{image.src=src}).catch(()=>{image.alt='图片暂不可用'});
  return image;
 }
 function togglePick(picks,photo,limit){
  if(picks.has(photo.id))picks.delete(photo.id);
  else if(picks.size<limit)picks.set(photo.id,photo);
  else return false;
  return true;
 }
 function shareError(photos){
  if(photos.length>MAX_SELECTED)return '每次最多选 8 张照片';
  const items=photos.map(photo=>photo.attachment);
  if(new Set(items.map(item=>item.url)).size!==items.length)return '请移除重复图片';
  if(items.some(item=>!item.size||item.size>MAX_PHOTO_BYTES))return '可分享的照片单张须在 8 MB 以内';
  if(items.reduce((total,item)=>total+item.size,0)>MAX_GROUP_BYTES)return '所选照片合计须在 24 MB 以内';
  return '';
 }
 function choose({selected=[],signal}={}){
  if(signal?.aborted)return Promise.resolve([]);
  const dialog=el('dialog');dialog.className='ep-edit-dialog ep-album-picker';dialog.setAttribute('aria-label','从相册选照片');
  const filter=el('select');filter.setAttribute('aria-label','选择相簿');
  const grid=el('div');grid.className='ep-album-grid';
  const actions=el('div');actions.className='settings-actions';
  const status=el('p','正在读取相册…');status.setAttribute('role','status');
  const done=button('使用所选照片',()=>{answer=[...picks.values()];dialog.close()});done.disabled=true;
  const cancel=button('取消',()=>dialog.close());
  actions.append(done,cancel);dialog.append(el('h2','从相册选照片'),filter,grid,status,actions);
  document.body.append(dialog);dialog.showModal();
  const picks=new Map(selected.map(photo=>[photo.id,photo]));let answer=[],photos=[];
  function counts(error=''){
   const validation=shareError([...picks.values()]);
   done.disabled=!picks.size||Boolean(validation);
   status.textContent=error||validation||'已选 '+picks.size+' / '+MAX_SELECTED+' 张';
  }
  function paint(){
   const matches=photos.filter(photo=>!filter.value||(filter.value==='family'?photo.family_added_at:photo.album_id===filter.value));
   grid.replaceChildren();
   for(const [index, photo] of matches.entries()){
    const cell=button('',()=>{
     if(!togglePick(picks,photo,MAX_SELECTED)){counts('每次最多选 8 张照片');return}
     cell.setAttribute('aria-pressed',String(picks.has(photo.id)));counts();
    });
    cell.className='ep-album-thumbnail ep-album-pick';
    cell.setAttribute('aria-label','选取第 '+(index+1)+' 张照片');
    cell.setAttribute('aria-pressed',String(picks.has(photo.id)));
    cell.append(imageFor(photo));grid.append(cell);
   }
   counts(matches.length?'':'此相簿还没有照片');
  }
  filter.onchange=paint;
  void relay.request(path,{cache:'no-store'}).then(result=>{
   if(!dialog.open)return;
   photos=result.photos;
   for(const id of picks.keys())if(!photos.some(photo=>photo.id===id))picks.delete(id);
   filter.append(new Option('全部照片',''),new Option('家庭相册','family'),...result.albums.map(item=>new Option(item.name,item.id)));
   paint();
  }).catch(error=>{if(dialog.open)status.textContent=error.message});
  const abort=()=>dialog.close();
  signal?.addEventListener('abort',abort,{once:true});
  return new Promise(resolve=>dialog.addEventListener('close',()=>{
   signal?.removeEventListener('abort',abort);dialog.remove();resolve(answer);
  },{once:true}));
 }
 function draft(photos){
  return {kind:'album_photos',photos};
 }
 async function open({root,header,contacts,options,sharePhotos,postPhotos}){
  root.className='ep-view ep-list-screen';root.append(header);
  const body=el('div');body.className='ep-list-scroll';root.append(body);
  if(!relay.enabled){body.append(el('p','连接私人服务器后可使用共享相册。'));return}
  window.EmoiAionsHome?.mount(body,'albums');
  const status=el('p');status.setAttribute('role','status');
  const settings=el('details');settings.className='ep-album-settings';settings.append(el('summary','相册设置'));
  const report=el('p');report.setAttribute('role','status');
  const tabs=el('nav');tabs.className='ep-album-tabs';tabs.setAttribute('aria-label','相册视图');
  const library=el('button','图库'), collections=el('button','精选集');
  tabs.append(library,collections);
  const form=el('form');form.className='form-stack';
  const name=el('input');name.required=true;name.maxLength=80;name.placeholder='相册名称';name.setAttribute('aria-label','相册名称');
  const create=el('button','新建相册');create.className='soft-button';form.append(name,create);
  const controls=el('form');controls.className='form-stack';
  const album=el('select');album.setAttribute('aria-label','查看相册');
  const file=el('input');file.type='file';file.accept='image/jpeg,image/png,image/webp';file.required=true;file.multiple=true;file.setAttribute('aria-label','上传相册照片，最多 8 张');
  const person=el('select');person.setAttribute('aria-label','标记联系人');person.add(new Option('不标记人物',''));
  for(const contact of contacts)person.add(new Option(contact.name,contact.id));
  const vision=el('select');vision.setAttribute('aria-label','人物识别 API');vision.add(new Option('选择人物识别 API',''));
  const automatic=el('input');automatic.type='checkbox';
  const autoLabel=el('label');autoLabel.append(automatic,'上传时自动按联系人的参考图分类');
  const visionKey='emoi-album-vision';
  let preferences={};
  try{preferences=JSON.parse(localStorage.getItem(visionKey)||'{}')}catch{}
  automatic.checked=preferences.automatic===true;
  const identify=el('button','建议照片人物');identify.type='button';identify.className='soft-button';
  void window.EmoiModelConnections?.load().then(rows=>{
   for(const row of rows)vision.add(new Option(row.name+' · '+row.model,row.id));
   vision.value=preferences.route||'';
  }).catch(()=>{});
  const submit=el('button','添加照片（最多 8 张）');submit.className='soft-button';
  controls.append(album,file,identify,person,submit);
  const savePreferences=()=>{preferences={route:vision.value,automatic:automatic.checked};localStorage.setItem(visionKey,JSON.stringify(preferences))};
  automatic.onchange=()=>{
   if(automatic.checked&&(!vision.value||!confirm('开启后，新照片和联系人的脸部参考图会发给所选视觉 API 进行分类。是否开启？')))automatic.checked=false;
   savePreferences();
  };
  vision.onchange=()=>{automatic.checked=false;savePreferences()};
  const uploaded=new Map();
  file.onchange=()=>{uploaded.clear();status.textContent=''};
  async function uploadSelected(selected){
   if(uploaded.has(selected))return uploaded.get(selected);
   const id=await upload(selected);uploaded.set(selected,id);return id;
  }
  identify.onclick=async()=>{
   if(!vision.value||!file.files[0]){status.textContent='请选择照片与支持视觉的 API';return}
   if(file.files.length!==1){status.textContent='手动识别时请选择一张照片。';return}
   if(!confirm('将这张照片和候选联系人的脸部参考图发给所选 API，生成标记建议？'))return;
   identify.disabled=submit.disabled=file.disabled=true;status.textContent='正在比对参考图…';
   const current=file.files[0], model_route=vision.value;
   try{
    const id=await uploadSelected(current);
    const result=await relay.json(path+'/suggest-person','POST',{id,model_route});
    if(current!==file.files[0])return;
    if(result.contact_id&&contacts.some(contact=>contact.id===result.contact_id)){
     person.value=result.contact_id;status.textContent='已填入模型建议，请检查后再保存';
    }else status.textContent='没有找到可信匹配，可手动标记';
   }catch(error){status.textContent=error.message}
   finally{identify.disabled=submit.disabled=file.disabled=false}
  };
  const content=el('div');content.className='ep-album-content';
  settings.append(form,vision,autoLabel,controls,status);
  body.append(settings,report,content,tabs);
  let photos=[],albums=[],view='collections',selection=null,organizing=false,busy=false;
  const picked=new Map();
  const familyFilter={label:'家庭相册',matches:photo=>Boolean(photo.family_added_at)};
  const activePhotos=()=>selection?photos.filter(selection.matches):photos;
  async function organize(ids,change){
   return relay.json(path+'/photos','PATCH',{ids,...change});
  }
  function changeView(next,selected=null){
   if(busy)return;
   view=next;selection=selected;organizing=false;picked.clear();report.textContent='';paint();
  }
  function share(photos,action){
   const error=shareError(photos);
   if(error){report.textContent=error;return}
   action(photos);
  }
  function shareToChat(photos){
   share(photos,selected=>{
    let panel=content.querySelector('.ep-album-share');
    if(!panel){panel=el('div');panel.className='ep-space-card ep-album-share';content.prepend(panel)}
    sharePhotos(panel,draft(selected));
   });
  }
  function toolbar(){
   const bar=el('div');bar.className='ep-native-actions ep-album-toolbar';
   const toggle=button(organizing?'完成整理':'批量整理',()=>{
    if(busy)return;
    organizing=!organizing;picked.clear();report.textContent='';paint();
   });
   toggle.disabled=busy;bar.append(toggle);
   if(!organizing)return bar;
   const amount=el('span','已选 '+picked.size+' 张');amount.setAttribute('role','status');bar.append(amount);
   const current=[...picked.values()];
   const add=async(change,receipt)=>{
    if(busy||!current.length)return;
    busy=true;paint();
    try{
     const result=await organize(current.map(photo=>photo.id),change);
     picked.clear();await refresh(album.value,true);report.textContent=receipt+' '+result.updated+' 张照片。';
    }catch(error){report.textContent=error.message}
    finally{busy=false;if(body.isConnected)paint()}
   };
   const box=el('form');box.className='ep-space-form';
   const destination=el('select');destination.setAttribute('aria-label','移动到相簿');
   destination.append(new Option('选择目标相簿',''),...albums.map(item=>new Option(item.name,item.id)));
   const reclassify=el('select');reclassify.setAttribute('aria-label','批量标记联系人');
   reclassify.append(new Option('选择人物',''),new Option('取消人物标记','none'),...contacts.map(item=>new Option(item.name,item.id)));
   box.append(destination,button('移动',()=>{if(destination.value)void add({album_id:destination.value},'已移动')}),
    reclassify,button('更新人物标记',()=>{if(reclassify.value)void add({contact_id:reclassify.value==='none'?'':reclassify.value},'已更新')}));
   bar.append(button('加入家庭相册',()=>void add({family:true},'已加入家庭相册')),
    button('移出家庭相册',()=>void add({family:false},'已移出家庭相册')),
    button('发到聊天',()=>shareToChat(current)),button('发朋友圈',()=>share(current,postPhotos)),box);
   for(const control of bar.querySelectorAll('button,select')){
    if(control!==toggle)control.disabled=busy||!current.length;
   }
   return bar;
  }
  function openPhoto(photo){
   const dialog=el('dialog');dialog.className='ep-edit-dialog ep-album-photo';dialog.setAttribute('aria-label','查看照片');
   const picture=imageFor(photo);picture.alt='相册照片';
   const actions=el('div');actions.className='settings-actions';
   const close=el('button','关闭');close.className='soft-button';close.onclick=()=>dialog.close();
   const message=el('p');message.setAttribute('role','status');
   const favorite=el('button',photo.favorite?'取消收藏':'收藏');favorite.className='soft-button';
   favorite.onclick=async()=>{
    favorite.disabled=true;
    try{
     const result=await relay.json(path+'/photos/'+encodeURIComponent(photo.id),'PATCH',{favorite:!photo.favorite});
     photo.favorite=result.favorite;favorite.textContent=photo.favorite?'取消收藏':'收藏';
     paint();
    }catch(error){message.textContent=error.message}
    finally{favorite.disabled=false}
   };
   const toTrip=el('button','收进旅行回忆');toTrip.className='soft-button';
   const trips=el('div');trips.className='settings-actions';trips.hidden=true;
   toTrip.onclick=async()=>{
    toTrip.disabled=true;message.textContent='';
    try{
     const records=await window.EmoiApp.loadWorkspaceRecords();
     if(!dialog.open)return;
     const available=records.filter(row=>row.kind==='trip'&&row.scope==='shared');
     if(!available.length){message.textContent='先在「旅行」里保存一份行程。';return}
     const select=el('select');select.setAttribute('aria-label','选择旅行');
     select.replaceChildren(...available.map(row=>new Option(row.title+' · '+row.data.start,row.id)));
     const open=el('button','开始记录');open.className='soft-button';
     open.onclick=()=>{const tripId=select.value;dialog.close();window.EmoiUiMode.openApp('trip',{tripId,photo})};
     trips.replaceChildren(select,open);trips.hidden=false;
    }catch(error){message.textContent=error.message}
    finally{toTrip.disabled=false}
   };
   const family=button(photo.family_added_at?'移出家庭相册':'加入家庭相册',async()=>{
    family.disabled=true;
    try{
     const added=!photo.family_added_at;
     await organize([photo.id],{family:added});
     await refresh(album.value,true);
     photo.family_added_at=photos.find(item=>item.id===photo.id)?.family_added_at||null;
     family.textContent=photo.family_added_at?'移出家庭相册':'加入家庭相册';
     message.textContent=added?'已加入家庭相册。':'已移出家庭相册。';
    }catch(error){message.textContent=error.message}
    finally{family.disabled=false}
   });
   const chat=button('发到聊天',()=>{dialog.close();shareToChat([photo])});
   const moment=button('发朋友圈',()=>{dialog.close();share([photo],postPhotos)});
   actions.append(favorite,family,chat,moment,toTrip,close);dialog.append(picture,actions,trips,message);document.body.append(dialog);
   dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
  }
  function tile(label,matches){
   const cover=el('button');cover.type='button';cover.className='ep-album-cover';
   cover.append(imageFor(photos.find(matches)),el('span',label));
   cover.onclick=()=>changeView('collections',{label,matches});
   return cover;
  }
  function section(title,tiles,empty){
   const area=el('section');area.append(el('h2',title));
   const row=el('div');row.className='ep-album-strip';row.append(...tiles);
   area.append(tiles.length?row:el('p',empty));content.append(area);
  }
  function paint(){
   content.replaceChildren();
   library.setAttribute('aria-pressed',String(view==='library'));
   collections.setAttribute('aria-pressed',String(view==='collections'));
   if(view==='library'||selection){
    if(selection){
     const back=button('‹ 精选集',()=>changeView('collections'));
     content.append(back,el('h2',selection.label));
    }
    content.append(toolbar());
    const grid=el('div');grid.className='ep-album-grid';
    for(const [index,photo] of activePhotos().entries()){
     const figure=el('figure'),image=imageFor(photo);
     const caption=contacts.find(contact=>contact.id===photo.contact_id)?.name;
     const open=el('button');open.className='ep-album-thumbnail';open.setAttribute('aria-label',caption?'查看 '+caption+' 的照片':'查看照片');
     open.onclick=()=>openPhoto(photo);
     if(organizing){
      open.classList.add('ep-album-pick');open.disabled=busy;
      open.setAttribute('aria-label','选择第 '+(index+1)+' 张照片');
      open.setAttribute('aria-pressed',String(picked.has(photo.id)));
      open.onclick=()=>{
       if(!togglePick(picked,photo,MAX_SELECTED)){report.textContent='每次最多选 8 张照片';return}
       report.textContent='';paint();
      };
     }
     open.append(image);
     figure.append(open);if(caption)figure.append(el('figcaption',caption));grid.append(figure);
    }
    content.append(grid.children.length?grid:el('p','还没有照片。可在相册设置里添加。'));
    return;
   }
   section('固定',[tile('个人收藏',photo=>photo.favorite),tile('家庭相册',familyFilter.matches),tile('最近保存',()=>true)],'');
   section('相簿',albums.map(item=>tile(item.name,photo=>photo.album_id===item.id)),'还没有相簿');
   section('人物',contacts.filter(contact=>photos.some(photo=>photo.contact_id===contact.id))
     .map(contact=>tile(contact.name,photo=>photo.contact_id===contact.id)),'标记人物的照片会自动归在这里');
  }
  library.onclick=()=>changeView('library');
  collections.onclick=()=>changeView('collections');
  async function refresh(selected=album.value,keepView=false){
   const result=await relay.request(path);photos=result.photos;albums=result.albums;
   album.replaceChildren();
   for(const item of albums)album.add(new Option(item.name,item.id));
   if(albums.some(item=>item.id===selected))album.value=selected;
   controls.hidden=!albums.length;
   if(!keepView)selection=null;paint();
  }
  form.onsubmit=async event=>{
   event.preventDefault();create.disabled=true;
   try{const item=await relay.json(path,'POST',{name:name.value});name.value='';await refresh(item.id);status.textContent='相册已创建'}
   catch(error){status.textContent=error.message}finally{create.disabled=false}
  };
  controls.onsubmit=async event=>{
   event.preventDefault();
   if(submit.disabled)return;
   const files=[...file.files],selected=album.value,personId=person.value;
   const model_route=automatic.checked&&!personId?vision.value:'';
   identify.disabled=submit.disabled=file.disabled=true;
   try{
    if(!files.length||files.length>8)throw Error('每次请选择 1 至 8 张照片。');
    files.forEach(validatePhoto);
    let recognitionFailed=false;
    const byPerson=new Map();
    for(const [index,selectedFile] of files.entries()){
     status.textContent='正在处理第 '+(index+1)+' / '+files.length+' 张照片…';
     const id=await uploadSelected(selectedFile);
     let contactId=personId;
     if(model_route){
      try{
       const match=await relay.json(path+'/suggest-person','POST',{id,model_route});
       if(contacts.some(contact=>contact.id===match.contact_id))contactId=match.contact_id;
      }catch{recognitionFailed=true}
     }
     if(!byPerson.has(contactId))byPerson.set(contactId,[]);
     byPerson.get(contactId).push(id);
    }
    let created=0,alreadySaved=0;
    for(const [contactId,ids] of byPerson){
     const result=await saveBatch(selected,ids,contactId);
     created+=result.created;alreadySaved+=result.already_saved;
    }
    file.value='';person.value='';uploaded.clear();await refresh(selected);
    status.textContent='';
    report.textContent='已保存 '+created+' 张，已有 '+alreadySaved+' 张。'+(recognitionFailed?'部分照片未能自动分类。':'');
   }catch(error){status.textContent=error.message}
   finally{identify.disabled=submit.disabled=file.disabled=false}
  };
  try{
   await refresh();
   if(options?.family)changeView('collections',familyFilter);
  }catch(error){status.textContent=error.message}
 }
 window.EmoiAlbums={open,uploadFields,saveBatch,choose,draft};
})();
