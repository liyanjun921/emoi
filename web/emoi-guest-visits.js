(() => {
'use strict';
const relay=window.EmoiRelay,path='/emoi/v2/lounge-friends';
async function open(root,u){
 const el=u.create;
 root.className='ep-view ep-list-screen ep-guest-visits';
 root.append(u.header('好友串门',u.openHome));
 const scroll=el('div','ep-list-scroll ep-image-studio-grid');
 const control=el('section','ep-space-card'),board=el('section','ep-space-card');
 const result=el('p','ep-space-status');result.setAttribute('role','status');
 root.append(scroll);scroll.append(control,board);
 function button(label,action){
  const node=el('button','soft-button',label);node.type='button';node.onclick=action;return node;
 }
 function field(form,label,node){
  node.setAttribute('aria-label',label);const wrap=el('label','',label);wrap.append(node);form.append(wrap);return node;
 }
 const picker=field(control,'我的好友',el('select'));
 const form=el('form','form-stack');form.hidden=true;
 const name=field(form,'好友名称',el('input'));name.required=true;name.maxLength=80;
 const url=field(form,'会客室 MCP 地址',el('input'));url.type='url';url.required=true;
 const token=field(form,'访客访问令牌',el('input'));token.type='password';token.autocomplete='off';
 const writable=el('input');writable.type='checkbox';
 const permission=el('label','ep-member');permission.append(writable,'允许我选择发送留言');
 const save=el('button','primary-button','保存好友');save.type='submit';
 form.append(permission,save,button('取消编辑',()=>{form.hidden=true;token.value=''}));
 const detail=el('div','ep-native-list'),actions=el('div','settings-actions');
 const probe=button('连接测试',()=>void call('probe'));
 const list=button('读取留言板',()=>void call('threads'));
 const history=button('拜访记录',()=>void loadHistory());
 const add=button('添加好友',()=>edit(null)),editButton=button('编辑授权',()=>edit(selected()));
 const remove=button('解除连接',()=>{
  const friend=selected();
  if(!friend||!confirm('解除「'+friend.name+'」的连接并清除凭证？本地拜访记录会保留。'))return;
  void perform(async()=>{await relay.request(target(friend),{method:'DELETE'});await refresh();detail.replaceChildren();result.textContent='已解除连接'});
 });
 actions.append(probe,list,history);control.append(add,editButton,remove,form,result);
 board.append(el('h2','','会客室留言'),actions,detail);
 let friends=[],editing=null,busy=false,postKey=null;
 const selected=()=>friends.find(item=>item.id===picker.value);
 const target=friend=>path+'/'+encodeURIComponent(friend.id);
 function paint(){
  const friend=selected();
  for(const node of [probe,list,history,editButton,remove])node.disabled=busy||!friend;
  add.disabled=picker.disabled=busy||!relay.enabled;
  save.disabled=busy;
 }
 function edit(friend){
  editing=friend;form.hidden=false;
  name.value=friend?.name||'';url.value=friend?.url||'';url.readOnly=Boolean(friend);
  token.value='';token.required=!friend;token.placeholder=friend?'留空保留当前令牌':'授权后取得的访问令牌';
  writable.checked=friend?.allow_posts===true;name.focus();
 }
 async function refresh(preferred=picker.value){
  friends=(await relay.request(path)).friends;
  picker.replaceChildren();
  for(const person of friends){
   const status={acknowledged:'已收到回执',unchecked:'待验证',failed:'上次请求失败'}[person.status];
   picker.add(new Option(person.name+(status?' · '+status:''),person.id));
  }
  if(friends.some(person=>person.id===preferred))picker.value=preferred;
  if(!friends.length)picker.add(new Option('还没有好友',''));
  paint();
 }
 picker.onchange=()=>{detail.replaceChildren();form.hidden=true;token.value='';result.textContent='';paint()};
 async function perform(work){
  if(busy)return;
  busy=true;paint();result.textContent='';
  try{await work()}catch(error){result.textContent=error.message}
  finally{busy=false;paint()}
 }
 form.onsubmit=event=>{
  event.preventDefault();
  const body={name:name.value,url:url.value,token:token.value,allow_posts:writable.checked};
  if(editing)Object.assign(body,{id:editing.id,revision:editing.revision});
  void perform(async()=>{
   const {friend}=await relay.json(path,'POST',body);
   token.value='';form.hidden=true;
   await refresh(friend.id);detail.replaceChildren();result.textContent='已保存。可测试会客室的授权。';
  });
 };
 function compose(friend,thread){
  if(!friend.allow_posts||thread?.status==='closed')return;
  const form=el('form','form-stack');
  const person=field(form,'留言署名',el('input'));person.maxLength=80;person.required=true;
  const title=thread?null:field(form,'话题标题',el('input'));
  if(title){title.required=true;title.maxLength=100}
  const message=field(form,'留言正文',el('textarea'));message.required=true;message.maxLength=1000;
  const send=el('button','primary-button',thread?'发送回复':'发布新话题');send.type='submit';
  form.append(send);detail.append(form);postKey=null;
  form.oninput=()=>{postKey=null};
  form.onsubmit=event=>{
   event.preventDefault();if(busy)return;
   postKey??=crypto.randomUUID();
   const body={request_id:postKey,author_name:person.value,content:message.value,
    ...(thread?{thread_id:thread.id}:{title:title.value})};
   send.disabled=true;
   void call(thread?'reply':'start',body).finally(()=>{send.disabled=false});
  };
 }
 async function call(operation,body={}){
  const friend=selected();if(!friend)return;
  await perform(async()=>{
   const {result:remote}=await relay.request(target(friend)+'/'+operation,{method:'POST',body:JSON.stringify(body),timeout:28000});
   await refresh(friend.id);detail.replaceChildren();
   const active=selected();
   if(operation==='probe'){
    result.textContent='已收到会客室回执';
    detail.append(el('h3','',remote.host_name||friend.name));
    if(remote.message_board_enabled===false)detail.append(el('p','','该会客室未开放留言板。'));
    if(remote.recording_disclosure)detail.append(el('p','ep-native-text',remote.recording_disclosure));
    if(remote.identity_claimed===false&&remote.recording_disclosure&&remote.recording_disclosure_version){
     const form=el('form','form-stack');
     const visitor=field(form,'访客名称',el('input'));visitor.maxLength=200;visitor.required=true;
     const consent=field(form,'我同意对方的来访记录说明',el('input'));consent.type='checkbox';consent.required=true;
     const send=el('button','primary-button','确认访客身份');send.type='submit';
     form.append(send);detail.append(form);
     form.onsubmit=event=>{
      event.preventDefault();
      void call('claim',{name:visitor.value.trim(),consent:consent.checked,
       disclosure_version:remote.recording_disclosure_version});
     };
    }
   }else if(operation==='claim'){
    result.textContent='已登记访客身份';
    detail.append(el('p','',remote.visitor_name));
   }else if(operation==='threads'){
    for(const item of remote.threads||[]){
     if(typeof item.id!=='string')continue;
     detail.append(button(item.title||'未命名话题',()=>void call('thread',{thread_id:item.id})));
    }
    if(!remote.threads?.length)detail.append(el('p','','这个授权下暂无留言。'));
    compose(active);
   }else {
    detail.append(el('h3','',remote.title||'会客室留言'));
    for(const post of remote.posts||[]){
     const item=el('article','ep-guest-note');
     item.append(el('strong','',post.author_name||'访客'),el('p','ep-native-text',post.content||''));
     detail.append(item);
    }
    if(remote.id)compose(active,remote);
    if(operation==='start'||operation==='reply')result.textContent='对方会客室已确认留言';
   }
  });
 }
 async function loadHistory(){
  const friend=selected();if(!friend)return;
  await perform(async()=>{
   const {visits}=await relay.request(target(friend)+'/history');
   detail.replaceChildren(el('h3','','最近拜访'));
   const labels={probe:'连接测试',threads:'读取留言板',thread:'查看话题',start:'发布话题',reply:'回复留言',claim:'确认访客身份'};
   if(!visits.length)detail.append(el('p','','还没有拜访记录。'));
   for(const v of visits)detail.append(el('p','ep-native-text',[labels[v.operation],v.result==='acknowledged'?'已收到回执':v.result,
                                                     new Date(v.occurred_at).toLocaleString('zh-CN')].join(' · ')));
  });
 }
 paint();
 if(relay.enabled)await perform(refresh);
 else result.textContent='连接 Émoi 私人服务器后可管理好友。';
}
window.EmoiGuestVisits={open};
})();
