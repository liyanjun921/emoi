(() => {
'use strict';
const relay=window.EmoiRelay;
const names={taobao:'逛淘宝',xiaohongshu:'小红书'};
function open(root,u,platform){
 const el=u.create,base='/emoi/workspace/research/'+platform;
 root.className='ep-view ep-list-screen ep-space ep-native-home';
 root.append(u.header(names[platform],()=>u.openApp('world')));
 const scroll=el('div','ep-list-scroll ep-space-body');
 const search=el('form','ep-space-card form-stack');
 const results=el('section','ep-space-card');
 const collection=el('section','ep-space-card');
 const log=el('section','ep-space-card');
 const feedback=el('p','ep-space-status');feedback.setAttribute('role','status');
 root.append(scroll);scroll.append(search,feedback,results,collection,log);
 const field=(parent,label,element)=>{
  const row=el('label','',label);element.setAttribute('aria-label',label);row.append(element);parent.append(row);return element;
 };
 const button=(label,kind='button')=>{const btn=el('button','soft-button',label);btn.type=kind;return btn};
 const keyword=field(search,'搜索关键词',el('input'));keyword.maxLength=120;keyword.required=true;keyword.type='search';
 const find=button('搜索','submit');search.append(find);
 const maker=el('details','ep-space-card');maker.append(el('summary','','请联系人拟搜索词'));
 const draft=el('form','form-stack');
 const chooser=field(draft,'研究联系人',el('select'));chooser.required=true;
 const prompt=field(draft,'寻找方向',el('input'));prompt.maxLength=600;prompt.required=true;
 const propose=button('生成搜索词草稿','submit');draft.append(propose);maker.append(draft);search.after(maker);
 let latest=null;
 function tasks(button,action){
  return async event=>{
   event?.preventDefault();
   if(button.disabled)return;
   button.disabled=true;feedback.textContent='正在处理…';
   try{await action();feedback.textContent=''}
   catch(error){feedback.textContent=error.message}
   finally{button.disabled=false}
  };
 }
 function itemCard(row){
  const card=el('article','ep-space-card');
  card.append(el('h3','',row.title));
  if(row.seller||row.price)card.append(el('small','',[row.seller,row.price].filter(Boolean).join(' · ')));
  if(row.detail)card.append(el('p','ep-native-text',row.detail));
  if(row.image){
   const photo=el('img','ep-native-media');photo.src=row.image;photo.alt=row.title;photo.loading='lazy';
   photo.referrerPolicy='no-referrer';card.append(photo);
  }
  if(row.url){
   const link=el('a','soft-button','查看来源');link.href=row.url;link.rel='noopener noreferrer';link.target='_blank';card.append(link);
  }
  return card;
 }
 function showResult(data){
  latest=data;results.replaceChildren(el('h2','','搜索结果'));
  if(!data.items.length)results.append(el('p','ep-help','这次搜索没有返回结果。'));
  for(const row of data.items){
   const card=itemCard(row),saveForm=el('form','form-stack');
   const reason=field(saveForm,'收藏理由',el('input'));reason.maxLength=320;
   const purpose=field(saveForm,'用途',el('input'));purpose.maxLength=320;
   const save=button('收藏','submit');
   saveForm.onsubmit=tasks(save,async()=>{
    await relay.json(base+'/saved/'+encodeURIComponent(row.id),'PUT',{
     search_id:data.id,reason:reason.value,purpose:purpose.value});
    await refresh();
   });
   saveForm.append(save);card.append(saveForm);results.append(card);
  }
 }
 async function refresh(){
  if(!relay.enabled){feedback.textContent='请先连接 Émoi 服务器。';find.disabled=propose.disabled=true;return}
  const data=await relay.request(base);
  if(!scroll.isConnected)return;
  collection.replaceChildren(el('h2','','收藏篮'));
  if(!data.saved.length)collection.append(el('p','ep-help','还没有收藏。'));
  for(const row of data.saved){
   const card=itemCard(row.data);
   if(row.reason||row.purpose)card.append(el('p','ep-native-text',[row.reason,row.purpose].filter(Boolean).join(' · ')));
   card.append(el('small','',new Date(row.stamp*1000).toLocaleString('zh-CN')));
   const remove=button('移出收藏');
   remove.onclick=tasks(remove,async()=>{await relay.request(base+'/saved/'+encodeURIComponent(row.result_id),{method:'DELETE'});await refresh()});
   card.append(remove);collection.append(card);
  }
  log.replaceChildren(el('h2','','搜索历史'));
  if(!data.history.length)log.append(el('p','ep-help','这里会保留搜索词和回执。'));
  const status={done:'已返回',pending:'等待回执',blocked:'连接未配置',failed:'未收到有效结果'};
  for(const item of data.history){
   const row=el('div','ep-native-row');
   row.append(el('span','',item.keyword+' · '+(status[item.status]||item.status)));
   if(item.status==='done'){
    const load=button('查看结果');
    load.onclick=tasks(load,async()=>{const result=await relay.request(base+'/search/'+item.id);if(scroll.isConnected)showResult(result)});
    row.append(load);
   }
   log.append(row);
  }
 }
 search.onsubmit=tasks(find,async()=>{
  try{const data=await relay.json(base+'/search','POST',{keyword:keyword.value});if(scroll.isConnected)showResult(data)}
  finally{await refresh()}
 });
 function contacts(){
  chooser.replaceChildren(new Option('选择联系人',''),...u.contacts().filter(row=>row.model_route).map(row=>new Option(row.name,row.id)));
 }
 contacts();
 if(relay.enabled)void u.refreshContacts().then(contacts).catch(()=>{});
 draft.onsubmit=tasks(propose,async()=>{
  const data=await relay.json(base+'/keyword-draft','POST',{contact_id:chooser.value,prompt:prompt.value});
  keyword.value=data.keyword;keyword.focus();
 });
 if(!latest)results.append(el('h2','','搜索结果'),el('p','ep-help','搜索后会显示连接返回的实际结果。'));
 void refresh().catch(error=>{feedback.textContent=error.message});
}
window.EmoiResearch={open};
})();
