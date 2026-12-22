(() => {
 'use strict';
 const relay=window.EmoiRelay, path='/emoi/v2/worldbooks';
 const newEntry=()=>({title:'',text:'',keys:[],always:false,enabled:true,priority:0});
 function element(tag,label,className){
  const node=document.createElement(tag);
  if(label)node.textContent=label;
  if(className)node.className=className;
  return node;
 }
 function button(label,action){
  const node=element('button',label,'soft-button');
  node.type='button';node.onclick=action;return node;
 }
 function label(text,input){
  const wrap=element('label',text);wrap.append(input);return wrap;
 }
 function check(text,checked){
  const input=element('input');input.type='checkbox';input.checked=checked;
  const wrap=element('label','', 'ep-worldbook-check');wrap.append(input,text);
  return {input,wrap};
 }
 function edit(book,onSave){
  const dialog=element('dialog','','ep-edit-dialog ep-worldbook-editor');
  dialog.setAttribute('aria-label',book?'编辑世界书':'新建世界书');
  const form=element('form','','form-stack');
  const heading=element('h2',book?'编辑世界书':'新建世界书');
  const name=element('input');name.required=true;name.maxLength=80;name.value=book?.name||'';
  const enabled=check('启用这本世界书',book?.enabled??true);
  const global=check('全局启用',book?.is_global??false);
  const entries=element('div','','ep-worldbook-entries');
  const status=element('p');status.setAttribute('role','status');
  const save=element('button','保存','primary-button');save.type='submit';
  const remove=button('归档世界书',async()=>{
   if(!confirm('归档「'+book.name+'」并停止注入？可在归档里恢复。'))return;
   remove.disabled=true;save.disabled=true;
   try{await relay.request(path+'/'+encodeURIComponent(book.id)+'?revision='+book.revision,{method:'DELETE'});dialog.close();await onSave()}
   catch(error){status.textContent=error.message;remove.disabled=false;save.disabled=false}
  });
  function addEntry(value=newEntry(),expanded=true){
   if(entries.childElementCount>=80){status.textContent='每本最多 80 个条目';return}
   const section=element('details','','ep-worldbook-entry');section.open=expanded;
   const summary=element('summary',value.title||'未命名条目');
   const title=element('input');title.maxLength=80;title.value=value.title;
   title.oninput=()=>{summary.textContent=title.value||'未命名条目'};
   const text=element('textarea');text.rows=5;text.maxLength=6000;text.required=true;text.value=value.text;
   const keys=element('textarea');keys.rows=2;keys.maxLength=2400;keys.value=value.keys.join('，');
   const priority=element('input');priority.type='number';priority.min=-100;priority.max=100;priority.step=1;
   priority.value=value.priority??0;priority.required=true;
   keys.placeholder='用逗号或换行分隔';
   const always=check('常驻条目',value.always), usable=check('启用条目',value.enabled);
   function setKeyState(){keys.disabled=always.input.checked;keys.required=usable.input.checked&&!always.input.checked}
   always.input.onchange=setKeyState;usable.input.onchange=setKeyState;setKeyState();
   for(const [field,node] of Object.entries({title,text,keys,priority,always:always.input,enabled:usable.input}))node.dataset.field=field;
   section.append(summary,label('条目名称',title),usable.wrap,always.wrap,label('触发词',keys),label('注入优先级（数值高的靠前）',priority),label('条目内容',text),button('移除此条目',()=>section.remove()));
   entries.append(section);
  }
  for(const entry of book?.entries||[])addEntry(entry,false);
  if(!book)addEntry();
  const actions=element('footer');actions.append(button('取消',()=>dialog.close()),save);
  if(book)actions.prepend(remove,button('版本与恢复',()=>showVersions(book,async()=>{dialog.close();await onSave()})));
  form.append(heading,label('世界书名称',name),enabled.wrap,global.wrap,
   element('p','全局启用后，每位联系人都可触发此书。也可以在联系人档案里单独勾选。','ep-help'),
   entries,button('添加条目',()=>addEntry()),status,actions);
  form.addEventListener('invalid',event=>{
   const entry=event.target.closest('details');if(entry)entry.open=true;
  },true);
  form.onsubmit=async event=>{
   event.preventDefault();save.disabled=true;remove.disabled=true;status.textContent='';
   const body={name:name.value,...(book?{revision:book.revision}:{}),enabled:enabled.input.checked,is_global:global.input.checked,
    entries:[...entries.children].map(section=>Object.fromEntries([...section.querySelectorAll('[data-field]')]
     .map(node=>[node.dataset.field,node.type==='checkbox'?node.checked:node.type==='number'?node.valueAsNumber:node.value])))};
   try{
    await relay.json(book?path+'/'+encodeURIComponent(book.id):path,book?'PUT':'POST',body);
    dialog.close();await onSave();
   }catch(error){status.textContent=error.message}
   finally{save.disabled=false;remove.disabled=false}
  };
  dialog.append(form);document.body.append(dialog);
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
 }
 async function showVersions(book,onRestore){
  const dialog=element('dialog','','ep-edit-dialog ep-worldbook-editor');
  dialog.setAttribute('aria-label','世界书版本与恢复');
  const content=element('div','','form-stack');
  const notice=element('p','正在读取版本…');notice.setAttribute('role','status');
  const history=element('div','','ep-worldbook-entries');
  content.append(element('h2',book.name+' · 版本'),notice,history,button('关闭',()=>dialog.close()));
  dialog.append(content);document.body.append(dialog);
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
  function versionText(value){
   return [value.name,value.enabled?'已启用':'已停用',value.is_global?'全局':'按联系人',
    ...value.entries.map(entry=>[entry.title||'未命名条目',entry.enabled?'启用':'停用',
     '优先级 '+(entry.priority??0),entry.always?'常驻':entry.keys.join('、'),entry.text].join(' · '))].join('\n\n');
  }
  try{
   const {versions}=await relay.request(path+'/'+encodeURIComponent(book.id)+'/versions');
   const events={baseline:'升级前版本',created:'新建',edited:'编辑',archived:'归档',restored:'恢复'};
   notice.textContent='';
   for(const item of versions){
    const candidate=element('details','','ep-worldbook-entry');
    candidate.append(element('summary','版本 '+item.revision+' · '+(events[item.event]||item.event)+' · '+item.saved_at));
    const compare=element('div','','ep-worldbook-compare');
    for(const [title,value] of [['当前版本',book],['查看版本',item.snapshot]]){
     const column=element('section');column.append(element('h3',title),element('pre',versionText(value)));compare.append(column);
    }
    candidate.append(compare);
    if(book.archived||item.revision!==book.revision){
     const restore=button('恢复此版本',async()=>{
      if(!confirm('恢复该版本及其注入范围？此操作会保留现有历史。'))return;
      restore.disabled=true;
      try{
       await relay.json(path+'/'+encodeURIComponent(book.id)+'/restore','POST',{revision:book.revision,from_revision:item.revision});
       dialog.close();await onRestore();
      }catch(error){notice.textContent=error.message;restore.disabled=false}
     });
     candidate.append(restore);
    }
    history.append(candidate);
   }
  }catch(error){notice.textContent=error.message}
 }
 async function showReceipts(){
  const dialog=element('dialog','','ep-edit-dialog ep-worldbook-editor');
  dialog.setAttribute('aria-label','实际注入记录');
  const content=element('div','','form-stack');
  const person=element('select');person.setAttribute('aria-label','查看联系人');
  const notice=element('p','正在读取联系人…');notice.setAttribute('role','status');
  const list=element('div','','ep-worldbook-entries');
  const preview=element('details','','ep-worldbook-entry');
  const trigger=element('textarea');trigger.rows=3;trigger.maxLength=24000;
  const result=element('div');result.setAttribute('aria-live','polite');
  let previewGeneration=0;
  const tryPreview=button('运行预览',async()=>{
   const contact_id=person.value;
   if(!contact_id)return;
   const token=++previewGeneration;
   result.textContent='正在检查触发与权限…';
   try{
    const data=await relay.json(path+'/preview','POST',{contact_id,text:trigger.value});
    if(token!==previewGeneration)return;
    result.replaceChildren(element('pre',data.section||'未选中条目'));
    appendDecision(result,data.decision);
   }catch(error){if(token===previewGeneration)result.textContent=error.message}
  });
  preview.append(element('summary','预览世界书注入'),label('用于触发的原话',trigger),tryPreview,result);
  content.append(element('h2','实际注入记录'),person,notice,preview,list,button('关闭',()=>dialog.close()));
  dialog.append(content);document.body.append(dialog);
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
  let generation=0;
  async function refresh(){
   const token=++generation;
   list.replaceChildren();
   if(!person.value){notice.textContent='没有联系人';return}
   notice.textContent='正在读取模型回执…';
   try{
    const {receipts}=await relay.request(path+'/receipts?contact_id='+encodeURIComponent(person.value));
    if(token!==generation)return;
    notice.textContent=receipts.length?'':'这位联系人暂无已确认的注入记录';
    for(const item of receipts){
     const row=element('details','','ep-worldbook-entry');
     const purpose={reply:'回复',rewrite:'重写草稿',call:'通话',group_manual:'群聊点名',group_idle:'群聊主动',
      workspace:'生活应用',story:'创作',meal:'菜谱提案',composition:'编曲草稿',scene:'小剧场',
      moment:'朋友圈',reaction:'动态互动',idle:'主动消息',followup:'追发',
      camera:'摄像头快照',image_studio:'画图室'}[item.purpose]||'回复';
     row.append(element('summary',(item.title||'会话')+' · '+purpose+' · '+item.received_at+' UTC'),
      element('small','请求消息 '+item.turn_id),element('pre',item.section||'本次请求没有注入世界书条目'));
     appendDecision(row,item.decision);
     list.append(row);
    }
   }catch(error){if(token===generation)notice.textContent=error.message}
  }
  try{
   const {contacts}=await relay.request('/emoi/v2/contacts');
   for(const contact of contacts){const option=element('option',contact.name);option.value=contact.id;person.append(option)}
   person.onchange=()=>{previewGeneration++;result.replaceChildren();refresh()};await refresh();
  }catch(error){notice.textContent=error.message}
 }
 function appendDecision(host,decision){
  if(!decision){host.append(element('p','此回执只有注入文本'));return}
  if(!decision.allowed){host.append(element('p','联系人未获世界书读取权限'));return}
  if(!decision.entries.length)return;
  const entries=element('ul');
  const labels={injected:'已注入',disabled:'已停用',keyword_miss:'触发词未命中',budget:'超出上下文预算'};
  for(const item of decision.entries){
   const name=item.title||'条目 '+item.entry;
   entries.append(element('li',item.book+' · '+name+' · 版本 '+item.revision+' · '+labels[item.reason]));
  }
  host.append(entries);
  if(decision.excluded_omitted)host.append(element('small','另有 '+decision.excluded_omitted+' 个未注入条目'));
 }
 async function open({root,header}){
  root.className='ep-view ep-list-screen';root.append(header);
  window.EmoiAionsHome?.mount(root,'worldbooks');
  const body=element('div','','ep-list-scroll ep-worldbook-list');
  root.append(body);
  if(!relay.enabled){body.append(element('p','连接 Émoi 服务器后可管理世界书。'));return}
  const notice=element('p');notice.setAttribute('role','status');
  const list=element('div','','ep-worldbook-items');
  const create=button('新建世界书',()=>edit(null,refresh));create.disabled=true;
  let archived=false;
  const archive=button('查看归档',async()=>{archived=!archived;archive.textContent=archived?'返回启用列表':'查看归档';await refresh()});
  body.append(create,button('实际注入记录',showReceipts),archive,notice,list);
  async function refresh(){
   try{
    const {books}=await relay.request(path+(archived?'?archived=true':''));
    list.replaceChildren();create.disabled=archived;notice.textContent=books.length?'':archived?'没有归档的世界书':'还没有世界书';
    for(const book of books){
     const row=element('button','','ep-settings-panel ep-worldbook-row');row.type='button';
     row.append(element('strong',book.name),
      element('span',(book.enabled?(book.is_global?'全局启用':'按联系人启用'):'已停用')+' · '+book.entries.length+' 个条目'));
     row.onclick=()=>book.archived?showVersions(book,refresh):edit(book,refresh);list.append(row);
    }
   }catch(error){notice.textContent=error.message}
  }
  await refresh();
 }
 const pending=new WeakMap();
 async function contactSelector(target,ids){
  const ticket={};pending.set(target,ticket);
  delete target.dataset.ready;
  target.replaceChildren(element('p','正在读取世界书…','ep-help'));
  if(!relay.enabled){target.firstChild.textContent='连接服务器后可选择世界书。';return}
  try{
   const {books}=await relay.request(path);
   if(pending.get(target)!==ticket)return;
   target.replaceChildren();
   for(const book of books){
    const suffix=book.enabled?(book.is_global?'（已全局启用）':''):'（已停用）';
    const {input,wrap}=check(book.name+suffix,ids.includes(book.id));
    input.value=book.id;target.append(wrap);
   }
   if(!books.length)target.append(element('p','可在设置的「世界书」里新建。','ep-help'));
   target.dataset.ready='true';
  }catch(error){if(pending.get(target)===ticket)target.firstChild.textContent=error.message}
 }
 window.EmoiWorldbooks={open,contactSelector};
})();
