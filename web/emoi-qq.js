(() => {
'use strict';
const relay = window.EmoiRelay;
const base = '/emoi/v2/qq';

async function open(root,u) {
 const el=u.create;
 root.className='ep-view ep-list-screen';
 root.append(u.header('QQ 群聊',u.openHome));
 const scroll=el('div','ep-list-scroll');
 const accountCard=el('section','ep-space-card form-stack');
 const groupCard=el('section','ep-space-card form-stack');
 const history=el('section','ep-space-card');
 const status=el('p','ep-space-status');
 status.setAttribute('role','status');
 root.append(scroll);
 scroll.append(status,accountCard,groupCard,history);
 const labels={off:'暂停',mention:'仅被点名时回复',natural:'可主动接话'};
 const states={queued:'等待发送',preparing:'正在准备',sending:'正在发送',sent:'收到 QQ 回执',
  uncertain:'发送结果待核对',failed:'失败',blocked:'授权受限',skipped:'本轮未接话'};
 const connection={unchecked:'待检查',online:'在线',offline:'离线',unavailable:'连接不可用'};
 const button=(label,handler)=>{const node=el('button','soft-button',label);node.type='button';node.onclick=handler;return node};
 const input=(parent,caption,node)=>{const label=el('label','',caption);node.setAttribute('aria-label',caption);label.append(node);parent.append(label);return node};
 let accounts=[],groups=[],contacts=[],bridges=[],busy=false,refreshToken=0;
 let bridge='';
 const endpoint=()=>base+'/accounts/'+encodeURIComponent(bridge);
 function options(node,rows){
  node.replaceChildren(...rows.map(([value,label])=>new Option(label,value)));
 }
 async function perform(fn){
  if(busy)return;
  busy=true;status.textContent='处理中…';
  try{await fn();status.textContent=''}
  catch(error){status.textContent=error.message}
  finally{busy=false}
 }
 async function refresh(){
  const token=++refreshToken;
  const [data,people]=await Promise.all([relay.request(base),relay.request('/emoi/v2/contacts')]);
  if(token!==refreshToken||!root.isConnected)return;
  ({accounts,groups,bridges}=data);contacts=people.contacts;
  bridge=bridges.some(item=>item.bridge===bridge)?bridge:(bridges[0]?.bridge||'');
  render();
 }
 function render(){
  accountCard.replaceChildren(el('h2','','QQ 账号'));
  groupCard.replaceChildren(el('h2','','授权群聊'));
  history.replaceChildren(el('h2','','群消息与发送记录'));
  if(!bridges.length){
   accountCard.append(el('p','ep-help','服务器尚未配置 OneBot 桥接。'));
   groupCard.hidden=history.hidden=true;
   return;
  }
  groupCard.hidden=history.hidden=false;
  const account=accounts.find(item=>item.bridge===bridge);
  const picker=input(accountCard,'QQ 桥接',el('select'));
  options(picker,bridges.map(item=>[item.bridge,`${item.bridge} · ${item.self_id}`]));
  picker.value=bridge;
  picker.onchange=()=>{bridge=picker.value;render()};
  const contact=input(accountCard,'绑定联系人',el('select'));
  options(contact,contacts.map(item=>[item.id,item.name]));
  if(account)contact.value=account.contact_id;
  contact.disabled=Boolean(account);
  const enabled=input(accountCard,'启用 QQ 连接',el('input'));
  enabled.type='checkbox';enabled.checked=Boolean(account?.enabled);
  accountCard.append(button('保存账号',()=>void perform(async()=>{
   await relay.json(endpoint(),'PUT',{contact_id:contact.value,enabled:enabled.checked,revision:account?.revision||0});
   await refresh();
  })));
  if(!account){groupCard.hidden=history.hidden=true;return}
  accountCard.append(el('p','ep-help','连接状态 '+(connection[account.status]||connection.unchecked)));
  if(account.last_event)accountCard.append(el('p','ep-help','最近接收 '+new Date(account.last_event*1000).toLocaleString('zh-CN')));
  accountCard.append(button('检查连接',()=>void perform(async()=>{
   await relay.json(endpoint()+'/probe','POST',{});await refresh();
  })),button('设置联系人发送权限',u.openCapabilities));

  const selection=input(groupCard,'已授权 QQ 群',el('select'));
  const entries=groups.filter(item=>item.bridge===bridge);
  options(selection,[['','添加 QQ 群'],...entries.map(item=>[item.group_id,item.group_id])]);
  const group=input(groupCard,'QQ群号',el('input'));
  group.inputMode='numeric';group.maxLength=20;
  const mode=input(groupCard,'回复模式',el('select'));
  options(mode,Object.entries(labels));
  const persona=input(groupCard,'群聊专用角色说明',el('textarea'));
  persona.maxLength=1500;
  let gid='';
  const choose=()=>{
   gid=selection.value;
   const entry=entries.find(item=>item.group_id===gid);
   group.value=gid;group.readOnly=Boolean(entry);
   mode.value=entry?.mode||'off';persona.value=entry?.persona||'';
   history.replaceChildren(el('h2','','群消息与发送记录'));
   if(gid)void loadHistory(gid);
  };
  selection.onchange=choose;
  groupCard.append(button('保存群权限',()=>void perform(async()=>{
   const value=group.value.trim();
   if(!/^[1-9][0-9]{0,19}$/.test(value))throw new Error('请输入有效的 QQ 群号');
   const entry=entries.find(item=>item.group_id===value);
   await relay.json(endpoint()+'/groups/'+value,'PUT',{mode:mode.value,persona:persona.value,revision:entry?.revision||0});
   await refresh();
  })));
  choose();
 }
 async function loadHistory(gid){
  const selected=bridge;
  const url=endpoint()+'/groups/'+gid;
  history.replaceChildren(el('h2','','群消息与发送记录'),el('p','ep-help','正在读取…'));
  try{
   const data=await relay.request(url+'/history');
   if(selected!==bridge||groupCard.querySelector('select')?.value!==gid||!root.isConnected)return;
   history.replaceChildren(el('h2','','群消息与发送记录'));
   history.append(button('刷新记录',()=>void loadHistory(gid)));
   const feed=el('ol','ep-native-list');
   const selectedMessages=new Set();
   let saveMemory;
   let memoryRequestId=null;
   for(const message of data.messages){
    const item=el('li','ep-native-text');
    item.append(el('strong','',message.direction==='out'?'角色':message.sender),el('p','',message.text));
    const select=input(item,'选入回忆',el('input'));
    select.type='checkbox';
    select.onchange=()=>{
     if(select.checked&&selectedMessages.size>=8){select.checked=false;return}
     if(select.checked)selectedMessages.add(message.sequence);
     else selectedMessages.delete(message.sequence);
     memoryRequestId=null;
     if(saveMemory)saveMemory.disabled=!selectedMessages.size;
    };
    feed.append(item);
   }
   history.append(feed);
   if(!data.messages.length)history.append(el('p','ep-help','这条桥接下暂无群消息。'));
   const log=el('details','ep-space-card');
   log.append(el('summary','','发送记录'));
   for(const job of data.jobs){
    const record=[new Date(job.created_at*1000).toLocaleString('zh-CN'),states[job.status]||job.status,job.error].filter(Boolean);
    log.append(el('p','ep-help',record.join(' · ')));
   }
   history.append(log);
   if(data.messages.length){
    const memoir=el('form','form-stack');
    const summary=input(memoir,'回忆摘要',el('textarea'));
    summary.maxLength=1500;summary.required=true;
    summary.oninput=()=>{memoryRequestId=null};
    saveMemory=el('button','soft-button','归档所选原话');
    saveMemory.type='submit';saveMemory.disabled=true;memoir.append(saveMemory);
    memoir.onsubmit=event=>{
     event.preventDefault();
     if(!selectedMessages.size||!summary.value.trim())return;
     if(!confirm('将所选 QQ 原话与摘要保存到此联系人的独立 OB 空间？'))return;
     memoryRequestId??=crypto.randomUUID();
     void perform(async()=>{
      const receipt=await relay.json(url+'/memories','POST',{id:memoryRequestId,
       confirmed:true,summary:summary.value.trim(),sources:[...selectedMessages]});
      await loadHistory(gid);
      if(receipt.status!=='saved')throw new Error('OB 尚未确认写入，请查看归档记录。');
     });
    };
    history.append(memoir);
   }
   if(data.memories?.length){
    const receipts=el('details','ep-space-card');receipts.append(el('summary','','OB 归档记录'));
    const archiveStates={saved:'已获回执',uncertain:'结果待核对',blocked:'权限受限',offline:'离线',unsupported:'服务不支持'};
    for(const item of data.memories)receipts.append(el('p','ep-help',
     new Date(item.stamp*1000).toLocaleString('zh-CN')+' · '+(archiveStates[item.status]||'处理中')));
    history.append(receipts);
   }
   const form=el('form','form-stack');
   const draft=input(form,'QQ 群消息',el('textarea'));draft.required=true;draft.maxLength=2000;
   const send=el('button','primary-button','加入发送队列');send.type='submit';form.append(send);history.append(form);
   let requestId=null;
   draft.oninput=()=>{requestId=null};
   form.onsubmit=event=>{
    event.preventDefault();
    if(!draft.value.trim())return;
    requestId??=crypto.randomUUID();
    void perform(async()=>{
     await relay.json(url+'/send','POST',{id:requestId,text:draft.value.trim()});
     await loadHistory(gid);
    });
   };
  }catch(error){
   if(selected===bridge&&groupCard.querySelector('select')?.value===gid)history.replaceChildren(el('p','ep-help',error.message));
  }
 }
 if(relay.enabled)await perform(refresh);
 else status.textContent='连接 Émoi 私人服务器后可管理 QQ 群聊。';
}
window.EmoiQQ={open};
})();
