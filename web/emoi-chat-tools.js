(() => {
'use strict';
const relay=()=>window.EmoiRelay;
function make(tag,text='',className=''){
 const node=document.createElement(tag);if(text)node.textContent=text;if(className)node.className=className;return node;
}
function button(text,clicked){
 const node=make('button',text,'ep-space-action');node.type='button';node.onclick=clicked;return node;
}
function dialog(title){
 const node=make('dialog','','ep-edit-dialog ep-im-tool');
 node.setAttribute('aria-label',title);
 node.append(make('h2',title));
 document.body.append(node);
 node.addEventListener('close',()=>node.remove(),{once:true});
 return node;
}
function search(open,{starred=false,query='',conversationId=''}={}){
 const sheet=dialog(starred?'星标消息':conversationId?'搜索本会话':'搜索聊天记录');
 const form=make('form','','ep-space-form');
 const input=make('input');input.type='search';input.value=query.slice(0,160);input.placeholder='输入聊天原话';input.maxLength=160;
 input.setAttribute('aria-label','搜索聊天原话');input.required=!starred;
 const submit=button('搜索');submit.type='submit';
 const close=button('关闭',()=>sheet.close());
 const status=make('p','','ep-space-status');status.setAttribute('role','status');
 const results=make('div','','ep-native-list');
 const more=button('加载更多',()=>void load(true));more.hidden=true;
 form.append(input,submit);
 sheet.append(form,status,results,more,close);
 let controller=null,cursor=null,activeQuery='';
 async function load(next=false){
  controller?.abort();
  const ticket=new AbortController();controller=ticket;
  if(!next){activeQuery=input.value.trim();cursor=null;results.replaceChildren()}
  const params=new URLSearchParams({q:activeQuery});
  if(starred)params.set('starred','true');
  if(conversationId)params.set('conversation_id',conversationId);
  if(next&&cursor)params.set('before',cursor);
  more.hidden=true;status.textContent='正在搜索…';
  try{
   const data=await relay().request('/emoi/v2/message-search?'+params,{signal:ticket.signal});
   if(!sheet.open||controller!==ticket)return;
   for(const row of data.matches){
    const item=button('',()=>{sheet.close();void open(row)});
    item.classList.add('ep-im-search-result');
    item.append(make('strong',row.title+' · '+(row.author==='human'?'我':row.contact_name||'联系人')),
     make('span',row.text||'附件'),make('small',new Date(row.created_at).toLocaleString('zh-CN')));
    results.append(item);
   }
   cursor=data.next;more.hidden=!cursor;
   status.textContent=results.childElementCount?'':starred?'还没有符合条件的星标消息。':'没有找到这段原话。';
  }catch(error){if(sheet.open&&controller===ticket)status.textContent=error.message}
 }
 form.onsubmit=event=>{event.preventDefault();if(starred||input.value.trim())void load()};
 sheet.addEventListener('close',()=>controller?.abort(),{once:true});
 sheet.showModal();
 if(starred||query.trim())void load();
}
function editText(message,actions,generate){
 const sheet=dialog(generate?'重新生成回复':'编辑消息');
 const revision=message.revision??0;
 const form=make('form','','ep-space-form');
 const input=make('textarea');
 input.setAttribute('aria-label',generate?'新回复草稿':'消息正文');
 input.required=true;input.maxLength=10000;input.rows=5;input.value=generate?'':message.text;
 const submit=button('保存此版本');submit.type='submit';submit.disabled=generate;
 const status=make('p','','ep-space-status');status.setAttribute('role','status');
 const original=make('details');
 original.append(make('summary','查看原话'),make('textarea'));
 const originalText=original.lastElementChild;
 originalText.value=message.original_text??message.text;originalText.readOnly=true;
 originalText.rows=4;originalText.setAttribute('aria-label','原话');
 const restore=button('恢复原话',()=>void save(null));
 restore.hidden=message.original_text===undefined;
 form.append(input,submit,original,restore);
 sheet.append(form,make('p','保存后的版本用于之后的聊天。已归档的原话和后续消息都会保留。'),status,button('取消',()=>sheet.close()));
 let busy=false, active=null;
 const instruction=make('textarea');instruction.rows=2;instruction.maxLength=1600;
 instruction.placeholder='例如，接住上一位的观点，回复简短一点';instruction.setAttribute('aria-label','重写要求');
 const generateButton=button('生成草稿',()=>void draftReply());
 const stop=button('停止生成',()=>void stopDraft());stop.hidden=true;
 if(generate){
  const controls=make('div','','ep-im-draft-actions');controls.append(generateButton,stop);
  const label=make('label','重写要求（选填）');label.append(instruction);
  form.prepend(label,controls);
 }
 sheet.addEventListener('close',()=>{if(active)void stopDraft()},{once:true});
 async function save(text){
  if(busy)return;
  busy=true;submit.disabled=restore.disabled=true;status.textContent='正在保存…';
  try{await actions.save(text,revision);if(sheet.open)sheet.close()}
  catch(error){if(sheet.open)status.textContent=error.message}
  finally{busy=false;submit.disabled=restore.disabled=false}
 }
 form.onsubmit=event=>{event.preventDefault();if(input.value.trim())void save(input.value)};
 sheet.showModal();
 async function stopDraft(){
  if(!active)return;
  const current=active;
  stop.disabled=true;
  try{
   const result=await actions.stop(current);
   if(sheet.open&&active===current)status.textContent=result.stopped?'已停止生成草稿。':'生成请求即将结束。';
  }catch(error){if(sheet.open&&active===current)status.textContent=error.message}
  finally{stop.disabled=false}
 }
 async function draftReply(){
  if(busy)return;
  const generationId=crypto.randomUUID();
  active=generationId;busy=true;
  stop.hidden=false;generateButton.disabled=instruction.disabled=input.disabled=submit.disabled=restore.disabled=true;
  status.textContent='正在生成草稿…';
  try{
   const draft=await actions.regenerate(revision,instruction.value.trim(),generationId);
   if(sheet.open){input.value=draft.text;status.textContent='草稿已生成，可以先修改再保存。'}
  }catch(error){if(sheet.open)status.textContent=error.message}
  finally{
   active=null;busy=false;stop.hidden=true;
   generateButton.disabled=instruction.disabled=input.disabled=restore.disabled=false;
   submit.disabled=!input.value.trim();
  }
 }
}
function marks(message,save,revisionActions,quote,hide){
 const sheet=dialog('消息操作');
 const status=make('p','','ep-space-status');status.setAttribute('role','status');
 const form=make('form','','ep-space-form');
 const close=button('关闭',()=>sheet.close());
 const star=button(message.starred?'取消星标':'加星标',()=>void apply({starred:!message.starred}));
 const copy=button('复制原话',async()=>{
  try{await navigator.clipboard.writeText(message.original_text??message.text??'');status.textContent='已复制'}catch{status.textContent='当前无法复制。'}
 });
 form.append(star,copy);
 if(hide)form.append(button('从会话隐藏',async()=>{
  if(busy||!confirm('隐藏这条消息？服务器会保留原始记录与附件。'))return;
  busy=true;
  try{await hide();sheet.close()}
  catch(error){status.textContent=error.message}
  finally{busy=false}
 }));
 if(quote)form.append(button('引用回复',()=>{sheet.close();quote()}));
 if(revisionActions){
  const openEditor=generate=>{sheet.close();editText(message,revisionActions,generate)};
  form.append(button('编辑消息',()=>openEditor(false)));
  form.append(button('编辑历史',async()=>{
   if(busy)return;
   busy=true;
   try{
    const {versions}=await revisionActions.versions();
    if(!sheet.open)return;
    const history=dialog('编辑历史');
    for(const version of versions){
     history.append(make('strong',version.revision?'版本 '+version.revision:'原始消息'),
      make('small',new Date(version.saved_at).toLocaleString('zh-CN')),
      make('p',version.text,'ep-native-text'));
    }
    history.append(button('关闭',()=>history.close()));sheet.close();history.showModal();
   }catch(error){status.textContent=error.message}
   finally{busy=false}
  }));
  if(message.author==='contact')form.append(button('重新生成回复',()=>openEditor(true)));
 }
 if(message.author==='contact'&&message.attachment?.kind!=='routine_reminder'){
  const rating=make('select');rating.setAttribute('aria-label','点评');
  rating.append(new Option('喜欢这条回复','1'),new Option('不喜欢这条回复','-1'));
  rating.value=String(message.feedback?.rating??1);
  const note=make('textarea');note.maxLength=500;note.placeholder='可补充点评';note.value=message.feedback?.note||'';
  const submit=button('保存点评');submit.type='submit';
  form.append(rating,note,submit);
  if(message.feedback)form.append(button('清除点评',()=>void apply({feedback:null})));
  form.onsubmit=event=>{event.preventDefault();void apply({feedback:{rating:Number(rating.value),note:note.value}})};
 }
 let busy=false;
 async function apply(data){
  if(busy)return;
  busy=true;status.textContent='正在保存…';
  try{await save(data);sheet.close()}
  catch(error){if(sheet.open)status.textContent=error.message}
  finally{busy=false}
 }
 sheet.append(form,status,close);sheet.showModal();
}
function reviewProfile(person,updated){
 const sheet=dialog(person.name+'的人设复盘');
 const form=make('form','','ep-space-form');form.hidden=true;
 const current=make('details');
 const original=make('textarea');original.readOnly=true;original.rows=4;original.setAttribute('aria-label','当前角色指令');
 current.append(make('summary','查看当前角色指令'),original);
 const input=make('textarea');input.rows=5;input.required=true;input.setAttribute('aria-label','人设建议');
 const submit=button('追加到角色指令');submit.type='submit';
 form.append(current,input,submit);
 const status=make('p','','ep-space-status');status.setAttribute('role','status');status.textContent='正在根据已保存的点评整理建议…';
 sheet.append(make('p','看看这位联系人可以怎样调整说话方式。确认后才会追加到角色指令。'),
  form,status,button('关闭',()=>sheet.close()));
 const controller=new AbortController();
 sheet.addEventListener('close',()=>controller.abort(),{once:true});
 const url='/emoi/v2/contacts/'+encodeURIComponent(person.id);
 let base='';
 form.onsubmit=async event=>{
  event.preventDefault();
  const suggestion=input.value.trim();
  if(!suggestion||submit.disabled)return;
  const instructions=[base,suggestion].filter(Boolean).join('\n\n');
  if(Array.from(instructions).length>12000){status.textContent='人设最多 12000 字，请缩短建议或先整理现有指令。';return}
  submit.disabled=true;status.textContent='正在保存…';
  try{
   const data=await relay().json(url,'PATCH',{instructions_base:base,profile:{instructions}});
   updated(data.contact);if(sheet.open)sheet.close();
  }catch(error){if(sheet.open)status.textContent=error.message}
  finally{submit.disabled=false}
 };
 sheet.showModal();
 void (async()=>{
  try{
   const data=await relay().request(url+'/profile-review',{method:'POST',timeout:98000,signal:controller.signal});
   if(!sheet.open)return;
   base=data.instructions;original.value=base;current.hidden=!base;
   input.value=data.suggestion;form.hidden=false;
   status.textContent='根据 '+data.feedback_count+' 条点评整理，你可以先修改。';
  }catch(error){if(sheet.open)status.textContent=error.message}
 })();
}
function profileReviews(person,updated){
 const sheet=dialog(person.name+'的人设复盘记录');
 const list=make('div','','ep-native-list'),status=make('p','','ep-space-status');
 status.setAttribute('role','status');
 sheet.append(status,list,button('关闭',()=>sheet.close()));
 const url='/emoi/v2/contacts/'+encodeURIComponent(person.id)+'/profile-reviews';
 const controller=new AbortController();
 sheet.addEventListener('close',()=>controller.abort(),{once:true});
 async function load(){
  status.textContent='正在读取记录…';
  try{
   const {reviews}=await relay().request(url,{signal:controller.signal});
   if(!sheet.open)return;
   list.replaceChildren();
   status.textContent=reviews.length?'':'还没有已应用的人设复盘。';
   for(const row of reviews){
    const entry=make('details','','ep-space-form');
    const label=new Date(row.created_at).toLocaleString('zh-CN')+(row.undone_at?' · 已恢复':'');
    const original=make('textarea'),applied=make('textarea');
    original.readOnly=applied.readOnly=true;original.rows=applied.rows=4;
    original.value=row.original;applied.value=row.applied;
    original.setAttribute('aria-label','复盘前的角色指令');applied.setAttribute('aria-label','复盘后的角色指令');
    const before=make('label','复盘前'),after=make('label','复盘后');
    before.append(original);after.append(applied);
    entry.append(make('summary',label),before,after);
    if(row.can_restore){
     const restore=button('恢复这次复盘前的人设',async()=>{
      restore.disabled=true;status.textContent='正在恢复…';
      try{
       const result=await relay().json(url+'/'+encodeURIComponent(row.id)+'/undo','POST',{});
       updated(result.contact);
       if(sheet.open)await load();
      }catch(error){if(sheet.open)status.textContent=error.message}
      finally{restore.disabled=false}
     });
     entry.append(restore);
    }
    list.append(entry);
   }
  }catch(error){if(sheet.open)status.textContent=error.message}
 }
 sheet.showModal();
 void load();
}
function group(members,run){
 const sheet=dialog('请群成员发言');
 const form=make('form','','ep-space-form');
 const first=make('select');first.setAttribute('aria-label','先发言');
 const partner=make('select');partner.setAttribute('aria-label','接着发言');
 const rounds=make('select');rounds.setAttribute('aria-label','轮数');
 rounds.append(new Option('只请一位发言','0'),...([1,2,3].map(n=>new Option('两位轮流 '+n+' 轮',String(n)))));
 first.append(...members.map(m=>new Option(m.name,m.id)));
 function refresh(){
  const before=partner.value;partner.replaceChildren(...members.filter(m=>m.id!==first.value).map(m=>new Option(m.name,m.id)));
  if(Array.from(partner.options).some(o=>o.value===before))partner.value=before;
  partner.hidden=rounds.value==='0';
  if(members.length<2)rounds.disabled=true;
 }
 first.onchange=refresh;rounds.onchange=refresh;refresh();
 const status=make('p','','ep-space-status');status.setAttribute('role','status');
 const submit=button('开始发言');submit.type='submit';
 const voice=make('input');voice.type='checkbox';
 const voiceLabel=make('label','请求语音回复');voiceLabel.prepend(voice);
 form.append(first,rounds,partner,voiceLabel,submit);
 sheet.append(form,status,button('关闭',()=>sheet.close()));
 let last=null;
 form.onsubmit=async e=>{
  e.preventDefault();if(submit.disabled)return;
  const count=Number(rounds.value),values={contact_id:first.value,rounds:count,partner_id:count?partner.value:null,voice_reply:voice.checked};
  const key=JSON.stringify(values);
  if(last?.key!==key)last={key,id:crypto.randomUUID()};
  submit.disabled=true;status.textContent='正在开始…';
  try{await run({...values,id:last.id});sheet.close()}
  catch(error){if(sheet.open)status.textContent=error.message}
  finally{submit.disabled=false}
 };
 sheet.showModal();
}
function pat(members,stage){
 const sheet=dialog('拍拍');
 const form=make('form','','ep-space-form');
 const target=make('select');target.setAttribute('aria-label','拍拍对象');
 target.append(...members.map(m=>new Option(m.name,m.id)),new Option('自己','self'));
 const action=make('input');action.value='拍了拍';action.maxLength=20;action.required=true;action.setAttribute('aria-label','动作');
 const suffix=make('input');suffix.maxLength=80;suffix.placeholder='接在名字后面，可留空';suffix.setAttribute('aria-label','拍拍后缀');
 const preview=make('p','','ep-space-status');preview.setAttribute('aria-live','polite');
 const show=()=>{preview.textContent='我'+action.value+target.selectedOptions[0].text+suffix.value};
 form.oninput=show;show();
 const submit=button('放入消息');submit.type='submit';
 form.append(target,action,suffix,preview,submit,button('关闭',()=>sheet.close()));
 form.onsubmit=event=>{
  event.preventDefault();if(!action.value.trim())return;
  stage({kind:'pat',target_id:target.value,target_name:target.selectedOptions[0].text,action:action.value.trim(),suffix:suffix.value.trim()});
  sheet.close();
 };
 sheet.append(form);sheet.showModal();
}
window.EmoiChatTools={search,marks,reviewProfile,profileReviews,group,pat};
})();
