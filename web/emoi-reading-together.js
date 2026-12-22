/* In-page book discussion on Émoi's regular conversation endpoints. */
(() => {
'use strict';
const sessions=new Map();
const node=(tag,text)=>{const item=document.createElement(tag);if(text!==undefined)item.textContent=text;return item};
const place=({para,end_para})=>'第 '+(para+1)+(end_para>para?'–'+(end_para+1):'')+' 段';

function session(id){
 if(!sessions.has(id))sessions.set(id,{room:'',draft:'',target:null,open:false,ticket:null,sending:false});
 return sessions.get(id);
}

function mount(host,ctx,book,seed){
 const state=session(book.id);
 if(seed){state.target=seed;state.open=true}
 if(!state.open||!ctx.relayEnabled||book.scope!=='shared')return;
 const panel=node('section');panel.className='reading-together';
 const title=node('h4','书页讨论');
 const selector=node('select');selector.setAttribute('aria-label','共读联系人或群聊');
 const status=node('p');status.className='reading-muted';status.setAttribute('role','status');
 const setup=node('div');setup.className='reading-together-controls';
 const close=node('button','收起');close.type='button';close.className='reading-action';
 close.onclick=()=>{state.open=false;panel.remove();clearTimeout(timer)};
 setup.append(selector,close);
 const lines=node('div');lines.className='reading-together-log';lines.setAttribute('aria-label','书页讨论记录');
 const stop=node('button','停止回复'),retry=node('button','再试一次');
 for(const button of [stop,retry]){button.type='button';button.className='reading-action';button.hidden=true}
 const form=node('form');form.className='reading-together-form';
 const quote=node('blockquote');
 const input=node('textarea');input.rows=2;input.maxLength=1200;input.required=true;input.value=state.draft;
 input.placeholder='和 TA 聊聊这段';input.setAttribute('aria-label','共读问题');
 const send=node('button','发送到所选会话');send.className='reading-action';
 const repaintQuote=()=>{
  quote.textContent=state.target?place(state.target)+' · '+state.target.excerpt:'请先选择一段正文';
  send.disabled=state.sending||!state.room||!state.target;
 };
 form.append(quote,input,send);panel.append(title,setup,status,stop,retry,lines,form);host.append(panel);
 let timer, sequence=0, people=new Map(), connection=null, listNames=new Map(), signature='', retryMessage=null, controlsBusy=false;
 const api=ctx.relay;
 const base=()=>'/emoi/v2/conversations/'+encodeURIComponent(state.room)+'/messages';
 input.oninput=()=>{state.draft=input.value};
 selector.onchange=()=>{state.room=selector.value;state.ticket=null;repaintQuote();lines.replaceChildren();stop.hidden=retry.hidden=true;void refresh()};
 stop.onclick=()=>void control('stop');
 retry.onclick=()=>void control('retry');
 async function control(action){
  if(controlsBusy||state.sending||!state.room)return;
  if(action==='retry'&&!retryMessage)return;
  controlsBusy=true;stop.disabled=retry.disabled=selector.disabled=true;
  try{
   await api.json(base().replace(/\/messages$/,'/reply-control'),'POST',{
    action,...(action==='retry'?{message_id:retryMessage.id,attempt:retryMessage.attempt}:{})
   });
   await refresh();
  }catch(error){status.textContent=error.message}
  finally{controlsBusy=false;stop.disabled=retry.disabled=selector.disabled=false}
 }
 function rowText(row){
  if(row.attachment?.kind==='reading'){
   const item=row.attachment;
   return item.invite?'邀请共读 · '+item.chapter+(item.question?' · '+item.question:''):item.question;
  }
  return row.text+(row.attachment?.kind==='sticker'?' [表情包]':'');
 }
 async function refresh(){
  clearTimeout(timer);
  if(!panel.isConnected||!state.room)return;
  const requestId=++sequence,room=state.room;
  try{
   const data=await api.request(base()+'?'+new URLSearchParams({reading_book:book.id,limit:'80'}),{timeout:7500});
   if(requestId!==sequence||room!==state.room||!panel.isConnected)return;
   const {messages,model_connected:model}=data;
   const key=JSON.stringify(messages.map(row=>[row.id,row.delivery]));
   if(key!==signature||connection!==room){
    const bottom=connection!==room||lines.scrollHeight-lines.scrollTop-lines.clientHeight<40;
    lines.replaceChildren();signature=key;connection=room;
    for(const row of messages){
     const article=node('article'),detail=node('p',rowText(row));
     const name=row.author==='human'?'我':people.get(row.contact_id)||'共读者';
     article.className='reading-together-turn';article.append(node('strong',name),detail);
     if(row.attachment?.kind==='reading')article.append(node('small',place(row.attachment)));
     if(row.author==='contact'&&row.delivery==='generated'){
      const keep=node('button','留作批注');keep.type='button';keep.className='reading-action';
      keep.onclick=async()=>{
       keep.disabled=true;
       try{
        const {item}=await api.json(base().replace(/\/messages$/,'/reading-annotation'),'POST',{reply_id:row.id});
        ctx.acceptRecord(item);ctx.renderPage();
       }catch(error){status.textContent=error.message;keep.disabled=false}
      };
      const review=node('button','留作读后感');review.type='button';review.className='reading-action';
      review.onclick=async()=>{
       review.disabled=true;
       try{
        await api.json(base().replace(/\/messages$/,'/reading-annotation'),'POST',{reply_id:row.id,save_as:'review'});
        if(article.isConnected)review.textContent='已收进读后感';
       }catch(error){status.textContent=error.message;review.disabled=false}
      };
      article.append(keep,review);
     }
     lines.append(article);
    }
    if(bottom)lines.scrollTop=lines.scrollHeight;
   }
   const latest=messages.findLast(row=>row.author==='human');
   retryMessage=data.retry_message?.id===latest?.id?data.retry_message:null;
   stop.hidden=latest?.delivery!=='replying';retry.hidden=!retryMessage;
   status.textContent=latest?.delivery==='model_failed'?'回复失败，原消息已保存。':latest?.delivery==='stopped'?'已停止回复，原问题已保存。':latest?.delivery==='replying'?'等待回复…':model?'讨论会同步到 '+(listNames.get(room)||'所选会话'):'该会话没有可用的回复模型。';
   if(panel.isConnected&&!document.hidden)timer=setTimeout(()=>void refresh(),latest?.delivery==='replying'?1500:6000);
  }catch(error){
   if(requestId===sequence&&panel.isConnected){status.textContent=error.message;timer=setTimeout(()=>void refresh(),8000)}
  }
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  const text=input.value.trim();
  if(!text||send.disabled||controlsBusy)return;
  const key=JSON.stringify([state.room,state.target,text]);
  if(state.ticket?.key!==key)state.ticket={key,id:crypto.randomUUID()};
  state.sending=true;selector.disabled=true;repaintQuote();
  try{
   await api.json(base(),'POST',{nonce:state.ticket.id,text,attachment:{...state.target,kind:'reading',book_id:book.id}});
   if(state.draft.trim()===text){state.draft='';input.value=''}
   state.ticket=null;await refresh();
  }catch(error){status.textContent=error.message}
  finally{state.sending=false;selector.disabled=false;repaintQuote()}
 };
 const visibility=()=>{if(!panel.isConnected){document.removeEventListener('visibilitychange',visibility);return}if(!document.hidden)void refresh()};
 document.addEventListener('visibilitychange',visibility);
 const observer=new MutationObserver(()=>{
  if(panel.isConnected)return;
  clearTimeout(timer);document.removeEventListener('visibilitychange',visibility);observer.disconnect();
 });
 observer.observe(host,{childList:true,subtree:true});
 Promise.all([api.request('/emoi/v2/contacts'),api.request('/emoi/v2/conversations')]).then(([contacts,conversations])=>{
  if(!panel.isConnected)return;
  people=new Map(contacts.contacts.map(person=>[person.id,person.name]));
  const rows=conversations.conversations.filter(room=>room.members.some(id=>people.has(id)));
  listNames=new Map(rows.map(room=>[room.id,room.kind==='direct'?people.get(room.members[0])||room.title:room.title]));
  selector.replaceChildren(new Option('选择联系人或群聊',''),...rows.map(room=>new Option(listNames.get(room.id),room.id)));
  state.room=listNames.has(state.room)?state.room:rows.length===1?rows[0].id:'';
  selector.value=state.room;repaintQuote();void refresh();
 }).catch(error=>{status.textContent=error.message});
 repaintQuote();
 return panel;
}

window.EmoiReadingTogether={mount,session};
})();
