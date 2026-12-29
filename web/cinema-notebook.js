/* Uses native film-scoped revisions and field-level conflicts; never a local notebook. */
(()=>{'use strict';
const node=(tag,text)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;return el};
function mount(host,client,getRoom,onError=()=>{}){
 let dead=false,writing=false;const panel=node('section'),heading=node('h3','观影小本本'),list=node('div'),form=node('form'),draft=node('textarea'),save=node('button','保存笔记'),status=node('p');
 panel.className='cinema-notebook';draft.placeholder='写下这一幕的想法';draft.setAttribute('aria-label','观影笔记');draft.maxLength=4000;save.type='submit';form.append(draft,save);panel.append(heading,status,list,form);host.append(panel);let pending=null;
 async function refresh(){const room=getRoom();if(!room||dead)return;const rid=room.id,data=await client.request('/api/rooms/'+rid+'/notebook');if(dead||rid!==getRoom()?.id)return;
  const readOnly=data.readOnly||room.status!=='active';save.disabled=draft.disabled=readOnly;status.textContent=readOnly?'这场观影已存档，只供阅读':'与 Émoi、同帧共用同一本手记；同一字段冲突时保留草稿。';if(!readOnly&&list.querySelector('textarea:not([hidden])'))return;list.replaceChildren();
  for(const entry of data.entries||[]){const row=node('article'),text=node('p',entry.text||entry.name||entry.label||''),meta=node('small',(entry.author?.name||entry.author?.id||'观众')+' · '+new Date(entry.updatedAt).toLocaleString('zh-CN')+' · '+Math.round(entry.knownAtMs/1000)+' 秒 · 房间 '+entry.sourceRoomId);row.append(text,meta);
   if(!readOnly&&entry.kind==='note'){const edit=node('button','编辑'),input=node('textarea'),commit=node('button','保存修改');input.value=entry.text||'';input.setAttribute('aria-label','编辑已有笔记');input.hidden=commit.hidden=true;edit.type=commit.type='button';let expectedVersion=entry.version;edit.onclick=()=>{input.hidden=commit.hidden=false;input.focus()};commit.onclick=async()=>{commit.disabled=true;try{await client.request('/api/rooms/'+rid+'/notebook',{method:'POST',body:{id:entry.id,kind:entry.kind,text:input.value,expectedVersion,expectedRoomId:rid}});await refresh()}catch(error){status.textContent=error.status===409?'这条记录已有新版本。你的草稿保留在编辑框，请核对最新记录后重试。':error.message;if(error.status===409&&error.data?.current){const current=error.data.current,latest=node('p','最新记录：'+(current.text||'')),rebase=node('button','已核对最新记录，保留草稿继续编辑');rebase.type='button';rebase.onclick=()=>{expectedVersion=current.version;latest.remove();rebase.remove();status.textContent='已采用最新版本作为保存基准，草稿仍保留。'};row.append(latest,rebase)}onError(error)}finally{commit.disabled=false}};row.append(edit,input,commit)}list.append(row)
  }
  if(!data.entries?.length)list.append(node('p','还没有笔记，写下第一条吧。'));
 }
 form.onsubmit=async event=>{event.preventDefault();const room=getRoom(),text=draft.value.trim();if(!text||writing||room?.status!=='active')return;writing=true;save.disabled=true;
  if(!pending||pending.text!==text||pending.roomId!==room.id)pending={id:crypto.randomUUID(),text,roomId:room.id};
  try{await client.request('/api/rooms/'+room.id+'/notebook',{method:'POST',headers:{'Idempotency-Key':pending.id},body:{kind:'note',text,expectedRoomId:room.id}});draft.value='';pending=null;await refresh()}catch(error){status.textContent='保存未完成，草稿仍保留：'+error.message;onError(error)}finally{writing=false;save.disabled=getRoom()?.status!=='active'}
 };
 return {refresh,dispose(){dead=true;panel.remove()}};
}
globalThis.CinemaNotebook={mount};
})();
