(() => {
'use strict';
const relay=window.EmoiRelay, base='/emoi/v2/image-studio/jobs';
const limit=4;
async function open(root,u){
 const el=u.create;
 root.className='ep-view ep-list-screen ep-image-studio';
 root.append(u.header('画图室',u.openHome));
 const scroll=el('div','ep-list-scroll ep-image-studio-grid');
 root.append(scroll);
 const form=el('form','ep-space-card form-stack'), gallery=el('section','ep-space-card ep-image-gallery');
 const notice=el('p','ep-space-status');notice.setAttribute('role','status');
 form.append(el('h2','','创作'));gallery.append(el('h2','','作品历史'));
 scroll.append(form,gallery);
 function field(parent,caption,input){
  input.setAttribute('aria-label',caption);
  const label=el('label','',caption);label.append(input);parent.append(label);return input;
 }
 function select(parent,caption,options=[]){
  const node=el('select');for(const [name,value] of options)node.add(new Option(name,value));
  return field(parent,caption,node);
 }
 function button(label,action,type='button'){
  const btn=el('button',type==='submit'?'primary-button':'soft-button',label);
  btn.type=type;if(action)btn.onclick=action;return btn;
 }
 const person=select(form,'联系人',[['不分类','']]);
 const route=select(form,'生图线路与模型');route.required=true;
 const addRoute=button('管理生图线路',()=>u.openConnection('#contactMediaForm'));form.append(addRoute);
 const prompt=field(form,'正向提示词',el('textarea'));prompt.rows=4;prompt.maxLength=6000;prompt.required=true;
 const negative=field(form,'负向提示词',el('textarea'));negative.rows=2;negative.maxLength=1500;
 const settings=el('div','form-grid');form.append(settings);
 const size=select(settings,'尺寸和比例',[
  ['线路默认',''],['正方形 1024 × 1024','1024x1024'],['横向 1536 × 1024','1536x1024'],
  ['纵向 1024 × 1536','1024x1536'],['横向 1792 × 1024','1792x1024'],['纵向 1024 × 1792','1024x1792']]);
 const quality=select(settings,'画质',[['线路默认',''],['自动','auto'],['低','low'],['中','medium'],
  ['高','high'],['标准','standard'],['高清','hd']]);
 const anchor=el('input');anchor.type='checkbox';
 const anchorLabel=el('label','inline-check');anchorLabel.append(anchor,'使用联系人生图参考图');form.append(anchorLabel);
 const files=field(form,'参考图，可多选',el('input'));files.type='file';files.multiple=true;
 files.accept='image/png,image/jpeg,image/webp';
 const referenceList=el('div','ep-image-reference-list');
 const submit=button('开始生图',null,'submit');submit.disabled=true;form.append(referenceList,submit,notice);
 const filter=select(gallery,'按联系人查看',[['全部作品','']]);
 const cards=el('div','ep-image-gallery-items');gallery.append(cards);
 const openAIQualities=[...quality.options].map(option=>[option.text,option.value]);
 const geminiQualities=[['线路默认',''],['1K','standard'],['2K','hd'],['4K','4k']];
 let configuredProtocol='';
 let connections=[],people=[],references=[],busy=false,refreshing=false,pending=null;
 let albumData=[];
 function paintOptions(pickBound=false){
  const who=people.find(row=>row.id===person.value);
  const bound=who?.profile?.image_connection;
  if(pickBound&&connections.some(row=>row.id===bound))route.value=bound;
  anchor.disabled=busy||!who?.profile?.face_reference;
  if(anchor.disabled&&!busy)anchor.checked=false;
  const connection=connections.find(row=>row.id===route.value);
  const protocol=connection?.image_protocol||'openai';
  if(configuredProtocol!==protocol){
   configuredProtocol=protocol;
   const selected=quality.value;
   quality.replaceChildren(...(protocol==='gemini'?geminiQualities:openAIQualities).map(([caption,value])=>new Option(caption,value)));
   if([...quality.options].some(option=>option.value===selected))quality.value=selected;
   for(const option of size.options)option.disabled=protocol==='gemini'&&['1792x1024','1024x1792'].includes(option.value);
   if(size.selectedOptions[0]?.disabled)size.value='';
  }
  negative.disabled=busy||connection?.negative_prompt!==true;
  negative.closest('label').hidden=connection?.negative_prompt!==true;
  submit.disabled=busy||!route.value;
 }
 const changed=()=>{pending=null};
 for(const node of [prompt,negative,size,quality,anchor])node.addEventListener('input',changed);
 person.onchange=()=>{changed();paintOptions(true)};
 route.onchange=()=>{changed();paintOptions()};
 function paintReferences(){
  referenceList.replaceChildren();
  for(const record of references){
   const item=el('div','ep-image-ref');
   item.append(el('span','',record.file.name),button('移除',()=>{
    references=references.filter(entry=>entry!==record);changed();paintReferences();
   }));
   item.lastElementChild.disabled=busy;referenceList.append(item);
  }
 }
 files.onchange=()=>{
  const selected=[...files.files];files.value='';
  if(!selected.length)return;
  if(selected.length+references.length>limit){notice.textContent='最多 4 张参考图，包含联系人参考图';return}
  if(selected.some(file=>!files.accept.split(',').includes(file.type)||!file.size||file.size>8*1024*1024)){
   notice.textContent='请选择 8 MB 内的 PNG、JPG 或 WebP';return;
  }
  references.push(...selected.map(file=>({file})));changed();paintReferences();notice.textContent='';
 };
 const labels={queued:'排队中',cancelled:'已取消',running:'生成中',done:'已生成',failed:'生成失败',interrupted:'任务中断'};
 function paintJobs(jobs){
  cards.replaceChildren();
  if(!jobs.length)cards.append(el('p','ep-space-status','暂无作品'));
  for(const job of jobs){
   const item=el('article','ep-image-job');
   const p=job.parameters,who=people.find(row=>row.id===job.contact_id);
   item.append(el('h3','',labels[job.status]||job.status),
    el('p','ep-help',[who?.name,p.connection_name,p.model,new Date(job.created_at*1000).toLocaleString('zh-CN')].filter(Boolean).join(' · ')));
   const meta=el('details','ep-worldbook-entry');
   meta.append(el('summary','','查看生成参数'),el('p','ep-native-text',p.prompt));
   if(p.negative)meta.append(el('p','ep-native-text','负向 · '+p.negative));
   meta.append(el('p','ep-help',[p.size||'默认尺寸',p.quality||'默认画质',p.references.length+' 张参考图','尝试 '+job.attempts+' 次'].join(' · ')));
   item.append(meta);
   if(job.error){
    item.append(el('p','',job.error),button('重试',async event=>{
     const control=event.currentTarget;control.disabled=true;
     try{await relay.json(base+'/'+encodeURIComponent(job.id)+'/retry','POST',{attempts:job.attempts});void refresh()}
     catch(error){notice.textContent=error.message;control.disabled=false}
    }));
   }
   if(job.status==='queued'||job.status==='running'){
    item.append(button('取消任务',async event=>{
     const control=event.currentTarget;control.disabled=true;
     try{await relay.json(base+'/'+encodeURIComponent(job.id)+'/cancel','POST',{});void refresh()}
     catch(error){notice.textContent=error.message;control.disabled=false}
    }));
   }
   if(job.attachment){
    const image=el('img');image.alt='作品 · '+p.prompt.slice(0,45);image.loading='lazy';
    const link=el('a','soft-button','下载原图');link.hidden=true;link.download=job.attachment.name||'emoi.png';
    void relay.media(job.attachment).then(url=>{if(image.isConnected){image.src=url;link.href=url;link.hidden=false}})
     .catch(()=>{image.alt='原图暂不可用'});
    item.prepend(image);item.append(link);
    if(albumData.length){
     const albums=select(item,'保存到相册',albumData.map(row=>[row.name,row.id]));
     item.append(button('收进相册',async event=>{
      const control=event.currentTarget;control.disabled=true;
      try{await relay.json(base+'/'+encodeURIComponent(job.id)+'/album','POST',{album_id:albums.value});notice.textContent='作品已保存到相册'}
      catch(error){notice.textContent=error.message}finally{control.disabled=false}
     }));
    }
   }
   cards.append(item);
  }
 }
 let fingerprint='',requestedFilter;
 async function refresh(){
  if(refreshing||!root.isConnected)return;
  refreshing=true;requestedFilter=filter.value;
  try{
   const data=await relay.request(base+(requestedFilter?'?contact_id='+encodeURIComponent(requestedFilter):''));
   if(requestedFilter!==filter.value)return;
   const current=JSON.stringify(data.jobs);
   if(current!==fingerprint){fingerprint=current;paintJobs(data.jobs)}
  }catch(error){if(!busy)notice.textContent=error.message}
  finally{
   refreshing=false;
   if(requestedFilter!==filter.value)void refresh();
  }
 }
 filter.onchange=()=>void refresh();
 form.onsubmit=async event=>{
  event.preventDefault();if(busy)return;
  if(references.length+Number(anchor.checked)>limit){notice.textContent='含联系人参考图最多 4 张';return}
  busy=true;
  for(const node of [person,route,prompt,negative,size,quality,anchor,files,submit])node.disabled=true;
  paintReferences();
  try{
   for(const [index,entry] of references.entries()){
    if(entry.id)continue;
    notice.textContent='上传参考图 '+(index+1)+' / '+references.length;
    entry.id=(await relay.upload(entry.file,ratio=>{
     notice.textContent='上传参考图 '+(index+1)+' / '+references.length+' · '+Math.round(ratio*100)+'%';
    })).url.split('/').pop();
   }
   pending??=crypto.randomUUID();
   await relay.json(base,'POST',{id:pending,contact_id:person.value,connection:route.value,prompt:prompt.value.trim(),
    negative:negative.closest('label').hidden?'':negative.value.trim(),size:size.value,quality:quality.value,
    use_anchor:anchor.checked,references:references.map(entry=>entry.id)});
   notice.textContent='已提交。结果会显示在作品历史里。';pending=null;void refresh();
  }catch(error){notice.textContent=error.message}
  finally{
   busy=false;for(const node of [person,route,prompt,size,quality,files])node.disabled=false;
   paintOptions();paintReferences();
  }
 };
 if(!relay.enabled){notice.textContent='连接 Émoi 私人服务器后可生图。';return}
 try{
  const [media,roster,albums]=await Promise.allSettled([
   relay.request('/emoi/v2/media-connections'),relay.request('/emoi/v2/contacts'),relay.request('/emoi/v2/albums')]);
  if(media.status!=='fulfilled')throw media.reason;
  connections=media.value.connections.filter(row=>row.provider==='images');
  people=roster.status==='fulfilled'?roster.value.contacts:[];
  albumData=albums.status==='fulfilled'?albums.value.albums:[];
  for(const row of connections)route.add(new Option(row.name+' · '+row.model,row.id));
  for(const row of people){person.add(new Option(row.name,row.id));filter.add(new Option(row.name,row.id))}
  notice.textContent=connections.length?'':'请在「生图与语音 API」里添加生图线路。';
  paintOptions();await refresh();
  const timer=setInterval(()=>{if(scroll.isConnected){if(!document.hidden)void refresh()}else clearInterval(timer)},2500);
 }catch(error){notice.textContent=error.message}
}
window.EmoiImageStudio={open};
})();
