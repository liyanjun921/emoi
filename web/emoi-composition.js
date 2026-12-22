(() => {
'use strict';
const route='/emoi/workspace/music/studio';
const tracks={bells:'铃音',bass:'低音',kick:'底鼓',hat:'沙锤'};
const presets={
 rain:{tempo:82,key:'D',mode:'minor',repeats:4,tracks:{
  bells:[1,0,0,5,0,0,3,0,0,7,0,5,0,0,2,0],bass:[1,0,0,0,0,0,0,0,6,0,0,0,0,0,0,0],
  kick:[1,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0],hat:[0,0,1,0,0,0,0,1,0,0,1,0,0,0,1,0]}},
 light:{tempo:108,key:'G',mode:'major',repeats:4,tracks:{
  bells:[1,0,3,0,5,0,6,0,5,0,3,5,0,3,2,0],bass:[1,0,0,0,5,0,0,0,6,0,0,0,5,0,0,0],
  kick:[1,0,0,0,0,0,1,0,1,0,0,0,0,0,0,0],hat:[0,0,1,0,0,0,1,0,0,0,1,0,0,0,1,1]}},
};

function mount(host,u,{el,button,field,status},pauseTrack,onSaved){
 const panel=el('details','ep-space-card ep-composition');
 panel.append(el('summary','','器乐工作台'));
 const settings=el('div','ep-space-form'),steps=el('div','ep-composition-grid');
 const heading=el('div','ep-native-actions'),feedback=status(panel);
 const name=field(settings,'曲名',el('input'));name.maxLength=160;name.placeholder='给这段器乐起个名字';
 const tempo=field(settings,'速度（BPM）',el('input'));tempo.type='number';tempo.min='60';tempo.max='150';tempo.step='1';
 const repeats=field(settings,'重复小节数',el('input'));repeats.type='number';repeats.min='1';repeats.max='8';repeats.step='1';
 const key=field(settings,'主音',el('select'));key.append(...['C','D','F','G','A'].map(note=>new Option(note,note)));
 const mode=field(settings,'调式',el('select'));mode.append(new Option('大调','major'),new Option('小调','minor'));
 const pitch=field(settings,'落下的音级',el('select'));pitch.append(...Array.from({length:8},(_,i)=>new Option(String(i+1),String(i+1))));
 const form=el('form','ep-space-form');
 const person=field(form,'请联系人起草',el('select'));
 const idea=field(form,'编曲想法',el('input'));idea.maxLength=500;idea.required=true;idea.placeholder='例如雨夜里缓慢的铃音和轻鼓';
 const generate=el('button','ep-space-action','生成可编辑谱面');generate.type='submit';form.append(generate);
 const audio=el('audio','ep-native-media');audio.controls=true;audio.loop=true;audio.preload='none';audio.hidden=true;
 const actions=el('div','ep-native-actions');
 const tiles=new Map();
 let pattern,credit='',previewURL='',previewRun=0,revision=0,saving=false;

 function contacts(rows){
  const selected=person.value;
  const available=rows.filter(row=>row.id);
  person.replaceChildren(new Option('选择联系人',''),...available.map(row=>new Option(row.name,row.id)));
  if(available.some(row=>row.id===selected))person.value=selected;
 }
 contacts(u.contacts());
 const connected=()=>{
  if(!window.EmoiRelay?.enabled)throw Error('连接 Émoi 服务器后可试听、生成或保存器乐。');
 };
 function stop(){
  previewRun++;
  audio.pause();
  if(previewURL){audio.removeAttribute('src');audio.load();URL.revokeObjectURL(previewURL);previewURL=''}
  audio.hidden=true;
 }
 function changed(){revision++;stop();feedback.textContent=''}
 function sound(item,title,contactId=''){
  changed();pattern=structuredClone(item.tracks);credit=contactId;
  name.value=title;tempo.value=item.tempo;repeats.value=item.repeats;key.value=item.key;mode.value=item.mode;
  for(const track of Object.keys(tracks))pattern[track].forEach((_,step)=>paintCell(track,step));
 }
 function score(){
  return {tempo:Number(tempo.value),repeats:Number(repeats.value),key:key.value,mode:mode.value,tracks:pattern};
 }
 function paintCell(track,step){
  const cell=tiles.get(track)[step],note=pattern[track][step];
  cell.textContent=note?(track==='bells'||track==='bass'?String(note):'●'):'·';
  cell.setAttribute('aria-pressed',String(Boolean(note)));
  cell.setAttribute('aria-label',tracks[track]+'第 '+(step+1)+' 格，'+(note?'音符 '+note:'休止'));
 }
 for(const [track,label] of Object.entries(tracks)){
  const row=el('div','ep-composition-row');row.setAttribute('role','group');row.setAttribute('aria-label',label);
  row.append(el('span','ep-composition-label',label));
  const buttons=Array.from({length:16},(_,step)=>{
   const cell=button('',()=>{
    const value=track==='bells'||track==='bass'?Number(pitch.value):1;
    changed();pattern[track][step]=pattern[track][step]===value?0:value;paintCell(track,step);
   });
   cell.className='ep-composition-step';row.append(cell);return cell;
  });
  tiles.set(track,buttons);steps.append(row);
 }
 heading.append(button('雨夜预设',()=>sound(presets.rain,'雨夜铃音')),
  button('晴日预设',()=>sound(presets.light,'晴日散步')),
  button('清空音符',()=>{changed();credit='';for(const track of Object.keys(tracks)){pattern[track].fill(0);pattern[track].forEach((_,step)=>paintCell(track,step))}}));
 for(const control of [tempo,repeats,key,mode])control.onchange=changed;
 name.oninput=()=>{revision++};
 sound(presets.rain,'');
 const preview=button('试听一小节',async()=>{
  stop();const ticket=previewRun;preview.disabled=true;
  try{
   connected();feedback.textContent='正在准备试听…';
   const blob=await window.EmoiRelay.request(route+'/preview',{method:'POST',body:JSON.stringify(score()),blob:true});
   if(!panel.open||!panel.isConnected||ticket!==previewRun)return;
   pauseTrack();previewURL=URL.createObjectURL(blob);audio.src=previewURL;audio.hidden=false;feedback.textContent='';
   await audio.play().catch(()=>{if(ticket===previewRun)feedback.textContent='音频已就绪，点播放器开始。'});
  }catch(error){if(ticket===previewRun)feedback.textContent=error.message}
  finally{preview.disabled=false}
 });
 const save=button('存入曲目库',async()=>{
  if(saving)return;
  saving=true;save.disabled=true;
  try{
   connected();feedback.textContent='正在生成完整曲目…';
   const {item,created}=await window.EmoiRelay.json(route+'/save','POST',{title:name.value,score:score(),contact_id:credit});
   if(!panel.isConnected)return;
   feedback.textContent=created?'已存入曲目库 · '+item.title:'曲目库已有 · '+item.title;
   await onSaved();
  }catch(error){feedback.textContent=error.message}
  finally{saving=false;save.disabled=false}
 });
 form.onsubmit=async event=>{
  event.preventDefault();if(generate.disabled)return;
  const contactId=person.value;
  if(!contactId){feedback.textContent='请选择一位联系人。';return}
  const before=revision;generate.disabled=true;
  try{
   connected();feedback.textContent='联系人正在编曲…';
   const draft=await window.EmoiRelay.request(route+'/draft',{
    method:'POST',body:JSON.stringify({contact_id:contactId,prompt:idea.value.trim()}),timeout:100000,
   });
   if(!panel.isConnected||!panel.open)return;
   if(before!==revision){feedback.textContent='谱面已被你修改，保留了当前编辑。';return}
   sound(draft.score,draft.title,contactId);feedback.textContent='谱面已准备好，可以修改和试听。';
  }catch(error){feedback.textContent=error.message}
  finally{generate.disabled=false}
 };
 panel.ontoggle=()=>{
  if(!panel.open){stop();return}
  void u.refreshContacts().then(rows=>{if(panel.isConnected)contacts(rows)}).catch(()=>{});
 };
 actions.append(preview,button('停止试听',stop),save);
 panel.append(settings,heading,el('p','ep-space-status','一小节分为 16 格。先选音级，再点铃音或低音。鼓和沙锤点一下即可开关。'),
  steps,actions,audio,form);
 host.append(panel);
 host.addEventListener('emoi-track-start',stop);
 const watcher=new MutationObserver(()=>{
  if(panel.isConnected)return;
  watcher.disconnect();host.removeEventListener('emoi-track-start',stop);stop();
 });
 watcher.observe(document.body,{childList:true,subtree:true});
 return {stop,open(row){
  const composition=row.data.composition;
  sound(composition.score,row.title,composition.contact_id);
  panel.open=true;panel.scrollIntoView({block:'nearest'});
 }};
}
window.EmoiComposition={mount};
})();
