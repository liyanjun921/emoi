'use strict';
const $=selector=>document.querySelector(selector);
const codePattern=/^eg_[A-Za-z0-9_-]{43}$/;
const address=new URL(location.href);
const relay=address.searchParams.get('relay')||'/relay';
const prefix=/^\/[\w-]*(?:\/[\w-]+)*\/?$/.test(relay)?relay.replace(/\/$/,''):'/relay';
const route=prefix+'/emoi/guestbook/visit';
const arrival=$('#arrival'),room=$('#room'),letter=$('#letter'),input=$('#text'),status=$('#status');
const invite=$('#invite-code'),talk=$('#talk');
let access='',rows=[],older=null,nonce='',revision=0,aiName='',sending=false;
if(codePattern.test(address.hash.slice(1)))invite.value=address.hash.slice(1);
if(address.hash){address.hash='';history.replaceState(null,'',address.href)}

async function request(before=null,text=null,ai=false){
 const response=await fetch(route+(ai?'/talk':'')+(before?'?before='+before:''),{
  method:text===null?'GET':'POST',cache:'no-store',credentials:'omit',
  headers:{Authorization:'Bearer '+access,...(text===null?{}:{'content-type':'application/json'})},
  body:text===null?undefined:JSON.stringify({text,request_id:nonce}),
 });
 const data=await response.json();
 if(!response.ok){
  const error=Error(typeof data.detail==='string'?data.detail:'当前无法连接会客室。');
  error.status=response.status;throw error;
 }
 return data;
}
function paint(){
 const wall=$('#letters');wall.replaceChildren();
 for(const row of rows){
  const note=document.createElement('article');note.dataset.side=row.author;
  const author=document.createElement('small');author.textContent=row.author==='guest'?'我':row.author==='ai'?(aiName||'接待 AI'):'主人';
  const text=document.createElement('p');text.textContent=row.text;
  note.append(author,text);wall.append(note);
 }
 if(!rows.length){const empty=document.createElement('p');empty.textContent='还没有留言。';wall.append(empty)}
 $('#older').hidden=!older;
}
async function getRoom(before=null){
 const current=++revision;
 const data=await request(before);
 if(current!==revision||!access)return;
 $('#visitor').textContent='欢迎，'+data.invite.alias+(data.invite.ai_enabled
  ?' · 接待 AI '+data.invite.ai_name+' · 剩余 '+data.invite.ai_remaining+' 次':'');
 aiName=data.invite.ai_name||'';talk.hidden=!data.invite.ai_enabled||!data.invite.ai_remaining;
 rows=before?[...data.notes,...rows]:data.notes;
 older=data.older;paint();
}
function leave(){
 revision++;access='';rows=[];older=null;nonce='';
 room.hidden=true;arrival.hidden=false;arrival.reset();invite.value='';input.value='';
 $('#letters').replaceChildren();$('#visitor').textContent='';
}
function busy(handler){
 return async event=>{
  event.preventDefault();
  const button=event.submitter||event.currentTarget;
  button.disabled=true;status.textContent='';
  try{await handler(event)}
  catch(error){if(error.status===401)leave();status.textContent=error.message}
  finally{button.disabled=false}
 };
}
arrival.onsubmit=busy(async()=>{
 if(!codePattern.test(invite.value.trim()))throw Error('请填写链接附带的完整邀请码。');
 access=invite.value.trim();await getRoom();invite.value='';
 arrival.hidden=true;room.hidden=false;
});
input.oninput=()=>{nonce=''};
letter.onsubmit=busy(async event=>{
 if(sending)return;
 const ai=event.submitter===talk, current=access;
 nonce||=crypto.randomUUID();sending=true;
 const buttons=[...letter.querySelectorAll('button')];buttons.forEach(button=>{button.disabled=true});
 input.readOnly=true;
 try{
  if(ai)status.textContent='接待 AI 正在回复…';
  const result=await request(null,input.value,ai);
  if(access!==current)return;
  input.value='';nonce='';await getRoom();
  status.textContent=ai?({done:'收到 AI 回复。',failed:'留言已保存，AI 暂未作答。',pending:'AI 正在处理，可刷新查看。'}[result.status]||'留言已保存。'):'留言已送出。';
 }finally{
  sending=false;input.readOnly=false;buttons.forEach(button=>{button.disabled=false});
 }
});
$('#older').onclick=busy(()=>getRoom(older));
$('#refresh').onclick=busy(()=>getRoom());
$('#exit').onclick=()=>{leave();status.textContent='已退出会客室。'};
