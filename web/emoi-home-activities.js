/* AionsHome living activities over Émoi contacts and workspace records. */
(() => {
'use strict';

const titles={ingredient:'厨房',english_pack:'英语角',date_scene:'约会剧场',theater:'小剧场',routine:'每周例行',family:'家庭动态',memo:'私密备忘',mood:'我的心情',trip:'旅行'};
const sections={ingredient:'world',english_pack:'study',date_scene:'study',theater:'study',routine:'calendar',family:'world',memo:'world',mood:'world',trip:'world'};
const fridge={fridge:'冷藏',freezer:'冷冻',pantry:'常温'};
const mealLabels={breakfast:'早餐',lunch:'午餐',dinner:'晚餐'};
const weekdays=['周一','周二','周三','周四','周五','周六','周日'];
const reminderStates={pending:'等待发送',delivered:'已发到聊天',cancelled:'已取消',expired:'已过发送时间'};
const records=kind=>window.EmoiApp.workspaceRecords().filter(row=>row.kind===kind&&row.scope==='shared');
const relay=()=>window.EmoiRelay;
const put=item=>window.EmoiApp.putWorkspaceRecord({scope:'shared',...item});
const today=()=>{
 const now=new Date();
 return [now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
};

function contactField(form,u,field,el,label='联系人',required=true){
 const select=field(form,label,el('select'));
 select.setAttribute('aria-label',label);
 function fill(){
  const previous=select.value;
  const people=u.contacts();
  select.replaceChildren(new Option(required?'选择联系人':'不邀请第二位',''),...people.map(person=>new Option(person.name,person.id)));
  select.value=people.some(person=>person.id===previous)?previous:required&&people.length===1?people[0].id:'';
 }
 select.required=required;fill();void u.refreshContacts().then(fill).catch(()=>{});
 return select;
}
function run(button,output,work){
 return async event=>{
  event?.preventDefault();
  if(button.disabled)return;
  button.disabled=true;output.textContent='';
  try{await work()}
  catch(error){output.textContent=error.message}
  finally{button.disabled=false}
 };
}
function connected(){
 if(!relay().enabled)throw new Error('连接 Émoi 服务器后可使用此功能。');
}
async function generate(body){
 connected();
 return (await relay().request('/emoi/workspace/living/generate',{
  method:'POST',body:JSON.stringify(body),timeout:100000
 })).item;
}
function speakerName(u,id){return u.contacts().find(person=>person.id===id)?.name||'联系人'}

function shareInMessage(panel,u,caption,attachment,{el,button}){
 panel.replaceChildren(el('h2','',caption));
 for(const person of u.contacts())panel.append(button(person.name,()=>u.openContactConversation(person.id,attachment.draft||'','','',attachment)));
 for(const group of u.groups())panel.append(button('群聊 · '+group.name,()=>u.openGroupConversation(group.id,'',attachment)));
 if(!u.contacts().length&&!u.groups().length)panel.append(el('p','ep-space-status','请先添加联系人或建立群聊。'));
 panel.append(button('取消',()=>{panel.hidden=true}));panel.hidden=false;panel.scrollIntoView({block:'nearest'});
}

function kitchen(host,u,{el,button,field,status,refreshWhileOpen},initial){
 const editor=el('section','ep-space-card');
 const heading=el('h2','','食材库存');
 const feedback=status(editor);
 const form=el('form','ep-space-form');
 const title=field(form,'食材名称',el('input'));title.required=true;title.maxLength=160;
 const amount=field(form,'数量',el('input'));amount.required=true;amount.maxLength=24;
 const unit=field(form,'单位',el('input'));unit.maxLength=12;
 const storage=field(form,'存放位置',el('select'));
 storage.append(...Object.entries(fridge).map(([key,label])=>new Option(label,key)));
 const save=el('button','ep-space-action','保存食材');save.type='submit';
 let editing=null;
 const select=row=>{
  editing=row;title.value=row?.title||'';amount.value=row?.data?.amount||'';
  unit.value=row?.data?.unit||'';storage.value=row?.data?.storage||'fridge';
 };
 form.append(save,button('清空输入',()=>select(null)));
 form.onsubmit=run(save,feedback,async()=>{
  const quantity=amount.value.trim();
  if(!/^(?:[0-9]+(?:\.[0-9]+)?|[半一两二三四五六七八九十]|四分之一|少量|一些|一点|大半|小半)$/.test(quantity))throw Error('数量可填写数字、半或少量。');
  await put({...editing,kind:'ingredient',title:title.value.trim(),content:'',
   data:{amount:quantity,unit:unit.value.trim(),storage:storage.value}});
  select(null);paint();feedback.textContent='已保存。';
 });
 editor.prepend(heading,form);
 const batch=el('details');batch.append(el('summary','','批量添加食材'));
 const batchForm=el('form','ep-space-form');
 const lines=field(batchForm,'食材清单',el('textarea'));
 lines.placeholder='黄瓜 2 根\n鸡蛋 6 个';lines.rows=4;lines.maxLength=6000;lines.required=true;
 const importButton=el('button','ep-space-action','导入清单');importButton.type='submit';batchForm.append(importButton);
 batch.append(batchForm);editor.append(batch);
 batchForm.onsubmit=run(importButton,feedback,async()=>{
  connected();
  const result=await relay().json('/emoi/workspace/ingredients/import','POST',{text:lines.value});
  lines.value='';await window.EmoiApp.loadWorkspaceRecords();paint();feedback.textContent='已处理 '+result.count+' 项食材。';
 });
 const inventory=el('section','ep-native-list');
 const planner=el('section','ep-space-card');planner.append(el('h2','','安排一餐'));
 const settings=el('details','ep-kitchen-settings');
 settings.append(el('summary','','我的口味与聊天库存'));
 const settingsForm=el('form','ep-space-form');
 const notes=field(settingsForm,'常用口味、忌口、人数和做饭时间',el('textarea'));
 notes.rows=3;notes.maxLength=1200;
 const chat=field(settingsForm,'允许在聊天里查看库存和提出修改建议',el('input'));
 chat.type='checkbox';
 const saveSettings=el('button','ep-space-action','保存口味与库存设置');saveSettings.type='submit';saveSettings.disabled=true;
 const settingsStatus=status(settings);
 const preferencesPath='/emoi/workspace/kitchen/preferences';
 let prefs=null,dirty=false,settingsTurn=0;
 async function loadSettings(){
  if(!relay().enabled){settingsStatus.textContent='连接 Émoi 服务器后可保存。';return}
  const turn=++settingsTurn;
  try{
   const value=await relay().request(preferencesPath);
   if(turn!==settingsTurn||!host.isConnected)return;
   prefs=value;notes.value=value.notes;chat.checked=value.chat_enabled;dirty=false;saveSettings.disabled=false;
   settingsStatus.textContent='';
  }catch(error){if(turn===settingsTurn)settingsStatus.textContent=error.message}
 }
 settingsForm.oninput=()=>{dirty=true};
 settingsForm.onsubmit=run(saveSettings,settingsStatus,async()=>{
  if(!prefs)return;
  prefs=await relay().json(preferencesPath,'PUT',{notes:notes.value,chat_enabled:chat.checked,revision:prefs.revision});
  notes.value=prefs.notes;chat.checked=prefs.chat_enabled;dirty=false;
  settingsStatus.textContent='已保存。下次生成菜谱时会使用这份口味。';
 });
 const reloadSettings=button('重新载入',()=>{if(!saveSettings.disabled||!prefs)void loadSettings()});
 settingsForm.append(saveSettings,reloadSettings);settings.append(settingsForm,settingsStatus);
 settings.ontoggle=()=>{if(settings.open&&!dirty&&!prefs)void loadSettings()};
 const askForm=el('form','ep-space-form');
 const day=field(askForm,'日期',el('input'));day.type='date';day.value=(typeof initial==='string'?initial:initial?.day)||today();day.required=true;
 const slot=field(askForm,'餐次',el('select'));
 slot.append(...Object.entries(mealLabels).map(([id,label])=>new Option(label,id)));
 slot.value=Object.hasOwn(mealLabels,initial?.slot)?initial.slot:'dinner';
 const who=contactField(askForm,u,field,el,'第一位联系人');
 const partner=contactField(askForm,u,field,el,'第二位联系人（选填）',false);
 const preference=field(askForm,'用餐偏好',el('textarea'));
 preference.rows=2;preference.maxLength=1200;preference.placeholder='份数、做法、口味或忌口';
 const make=el('button','ep-space-action','生成菜谱提案');make.type='submit';askForm.append(make);
 planner.append(settings,askForm);
 const result=status(planner);
 const confirmed=el('div','ep-native-list');
 const meals=el('section','ep-native-list');host.append(editor,inventory,planner,meals);
 planner.append(confirmed);
 const shares=el('section','ep-space-card');shares.hidden=true;planner.append(shares);
 const menuPath='/emoi/workspace/kitchen/meals';
 const history=el('details','ep-space-card ep-kitchen-history');
 history.append(el('summary','','近七天的菜单'));
 const historyStatus=status(history),pastMeals=el('section','ep-native-list');
 history.append(pastMeals);host.append(history);
 let plan=null,read=0,selecting=false,historyTurn=0,historyRows=null;
 const focused=()=>plan?.day===day.value?plan.meals.find(item=>item.slot===slot.value):null;
 const openedMeals=new Set();
 async function refreshHistory(){
  if(!history.open||!day.value)return;
  if(!relay().enabled){historyStatus.textContent='连接 Émoi 服务器后可查看菜单记录。';return}
  const turn=++historyTurn,through=day.value;
  try{
   const value=await relay().request(menuPath+'/history?through='+encodeURIComponent(through));
   if(turn!==historyTurn||day.value!==through||!host.isConnected)return;
   historyRows=value;historyStatus.textContent='';paintHistory();
  }catch(error){if(turn===historyTurn)historyStatus.textContent=error.message}
 }
 history.ontoggle=()=>{if(history.open)void refreshHistory()};
 function paintHistory(){
  if(!history.open)return;
  pastMeals.replaceChildren();
  if(historyRows?.through!==day.value){
   pastMeals.append(el('p','ep-space-status','正在载入菜单…'));return;
  }
  pastMeals.append(el('small','',historyRows.start+' 至 '+historyRows.through));
  const target=focused();
  for(const source of historyRows.meals){
   const key=source.day+'/'+source.slot,choice=source.choice;
   const entry=el('details','ep-guest-note');entry.open=openedMeals.has(key);
   entry.ontoggle=()=>{if(entry.open)openedMeals.add(key);else openedMeals.delete(key)};
   entry.append(el('summary','',source.day+' · '+mealLabels[source.slot]+' · '+choice.title),
    el('small','',[choice.contact,choice.cooked_at?'已做完':'已选'].filter(Boolean).join(' · ')),
    el('p','ep-native-text',choice.content));
   if(target&&(source.day!==day.value||source.slot!==target.slot)){
    const label=mealLabels[target.slot];
    const copy=button(target.choice?'将'+label+'换成这道菜':'选作'+label,()=>{
     void updateMeal(target,'PUT',{copy_from:{day:source.day,slot:source.slot,revision:source.revision}},'已复用这份菜谱。');
    });
    copy.disabled=selecting;entry.append(copy);
   }
   pastMeals.append(entry);
  }
  if(!historyRows.meals.length)pastMeals.append(el('p','ep-space-status','这七天还没有选过餐。'));
 }
 async function refreshPlan(){
  if(!relay().enabled||!day.value){plan=null;paint();return}
  const turn=++read,requested=day.value;
  try{
   const value=await relay().request(menuPath+'?day='+encodeURIComponent(requested));
   if(turn===read&&host.isConnected){plan=value;paint()}
  }catch(error){if(turn===read){plan=null;result.textContent=error.message;paint()}}
 }
 async function updateMeal(meal,method,payload,message){
  const chosen=day.value;
  if(!meal||selecting)return;
  selecting=true;paint();
  let error='';
  try{await relay().json(menuPath+'/'+encodeURIComponent(chosen)+'/'+meal.slot,method,{revision:meal.revision,...payload})}
  catch(failure){error=failure.message}
  finally{selecting=false}
  await Promise.all([refreshPlan(),refreshHistory()]);
  if(host.isConnected&&day.value===chosen)result.textContent=error||message;
  if(host.isConnected&&day.value===chosen&&history.open&&payload.copy_from)historyStatus.textContent=error||message;
 }
 function selectDish(ident){
  void updateMeal(focused(),'PUT',{recipe_id:ident},ident?'已确认这餐，已记入家庭动态。':'已取消这餐安排。');
 }
 day.onchange=()=>{shares.hidden=true;historyStatus.textContent='';paint();void refreshPlan();void refreshHistory()};
 slot.onchange=()=>{shares.hidden=true;paint()};
 askForm.onsubmit=run(make,result,async()=>{
  connected();
  if(who.value===partner.value)throw Error('请选择不同的联系人。');
  result.textContent='正在拟菜谱…';
  const {results}=await relay().request('/emoi/workspace/kitchen/proposals',{
   method:'POST',timeout:100000,body:JSON.stringify({day:day.value,slot:slot.value,
    contact_ids:[who.value,partner.value].filter(Boolean),prompt:preference.value}),
  });
  await window.EmoiApp.loadWorkspaceRecords();paint();
  const done=results.filter(entry=>entry.item).length;
  result.textContent=[done?'已保存 '+done+' 份菜谱提案。':'',
   ...results.filter(entry=>entry.error).map(entry=>entry.contact+' · '+entry.error)].filter(Boolean).join(' ');
 });
 function paint(){
  inventory.replaceChildren();meals.replaceChildren();confirmed.replaceChildren();
  for(const row of records('ingredient')){
   const card=el('article','ep-space-card ep-home-row');
   const label=el('div');label.append(el('strong','',row.title),
    el('small','',row.data.amount+' '+row.data.unit+' · '+fridge[row.data.storage]));
   const tools=el('div','ep-native-actions');
   tools.append(button('调整',()=>{select(row);host.scrollTop=0;title.focus()}),button('移除',async()=>{
    try{await window.EmoiApp.deleteWorkspaceRecord(row);if(editing?.id===row.id)select(null);paint()}
    catch(error){feedback.textContent=error.message}
   }));
   card.append(label,tools);inventory.append(card);
  }
  if(!inventory.childElementCount)inventory.append(el('p','ep-space-status','还没有登记食材。'));
  if(plan?.day===day.value){
   for(const meal of plan.meals){
    const line=el('details','ep-guest-note');line.open=meal.slot===slot.value&&Boolean(meal.choice);
    line.append(el('summary','',mealLabels[meal.slot]+' · '+(meal.choice?.title||'待选')+(meal.choice?.cooked_at?' · 已做完':'')));
    if(meal.choice){
     if(meal.choice.contact)line.append(el('small','',meal.choice.contact));
     line.append(el('p','ep-native-text',meal.choice.content));
     const cooked=Boolean(meal.choice.cooked_at);
     const toggle=button(cooked?'撤销做完':'标为做完',()=>updateMeal(meal,'PATCH',{cooked:!cooked},cooked?'已撤销做完。':'已标记做完。'));
     toggle.disabled=selecting;
     line.append(toggle,button('分享到聊天',()=>shareInMessage(shares,u,'分享'+mealLabels[meal.slot],
      {kind:'meal',day:plan.day,slot:meal.slot,revision:meal.revision,title:meal.choice.title},{el,button})));
     if(meal.slot===slot.value){
      const cancel=button('取消这餐安排',()=>selectDish(null));cancel.disabled=selecting;line.append(cancel);
     }
    }
    confirmed.append(line);
   }
  }
  const choices=records('meal_plan').filter(row=>!row.data.day||(row.data.day===day.value&&row.data.slot===slot.value));
  for(const row of choices){
   const card=el('article','ep-space-card');card.append(el('h2','',row.title),el('small','',speakerName(u,row.data.contact_id)),
    el('p','ep-native-text',row.content));
   const selected=focused()?.choice?.id===row.id;
   const apply=button(selected?'已选为'+mealLabels[slot.value]:'选作'+mealLabels[slot.value],()=>selectDish(row.id));
   apply.disabled=!focused()||selecting||selected;
   const tools=el('div','ep-native-actions');tools.append(apply,button('移除菜谱',async()=>{
    try{await window.EmoiApp.deleteWorkspaceRecord(row);paint()}
    catch(error){result.textContent=error.message}
   }));
   if(relay().enabled&&day.value)tools.prepend(button('分享到聊天',()=>shareInMessage(shares,u,'分享这份菜谱提案',
    {kind:'meal_proposal',recipe_id:row.id,recipe_version:row.version,day:day.value,slot:slot.value,title:row.title},{el,button})));
   card.append(tools);
   meals.append(card);
  }
  paintHistory();
 }
 paint();refreshWhileOpen(host,async()=>{paint();await Promise.all([refreshPlan(),refreshHistory()])},feedback);
}

function english(host,u,{el,button,field,status,refreshWhileOpen}){
 const editor=el('section','ep-space-card');editor.append(el('h2','','生成三张口语卡'));
 const form=el('form','ep-space-form');
 const who=contactField(form,u,field,el);
 const topic=field(form,'练习主题',el('input'));topic.required=true;topic.maxLength=1200;
 const history=field(form,'参考与这位联系人的最近私聊',el('input'));history.type='checkbox';
 const submit=el('button','ep-space-action','生成练习');submit.type='submit';form.append(submit);editor.append(form);
 const feedback=status(editor);
 const packs=el('section','ep-native-list');host.append(editor,packs);
 const openPacks=new Set();
 form.onsubmit=run(submit,feedback,async()=>{
  feedback.textContent='正在生成双语练习…';
  const item=await generate({operation:'english',contact_id:who.value,prompt:topic.value,use_history:history.checked});
  openPacks.add(item.id);await window.EmoiApp.loadWorkspaceRecords();paint();feedback.textContent='练习已保存。';
 });
 function read(text){
  if(!('speechSynthesis' in window)){feedback.textContent='当前浏览器没有系统朗读功能。';return}
  const line=new SpeechSynthesisUtterance(text);line.lang='en-US';line.rate=.9;
  window.speechSynthesis.cancel();window.speechSynthesis.speak(line);
 }
 function paint(){
  packs.replaceChildren();
  for(const row of records('english_pack')){
   let cards;try{cards=JSON.parse(row.content).cards}catch{continue}
   if(!Array.isArray(cards))continue;
   const wrap=el('details','ep-space-card ep-english-pack');wrap.open=openPacks.has(row.id);
   wrap.append(el('summary','',row.title+' · '+speakerName(u,row.data.contact_id)));
   wrap.ontoggle=()=>{if(wrap.open)openPacks.add(row.id);else openPacks.delete(row.id)};
   cards.forEach((card,index)=>{
    const lesson=el('article','ep-home-lesson');lesson.append(el('h3','',card.title));
    for(const line of card.utterances){
     const speech=el('div','ep-home-line');
     const words=el('div');words.append(el('small','',line.speaker==='user'?'我':speakerName(u,row.data.contact_id)),
      el('p','',line.english),el('p','',line.translation));
     speech.append(words,button('朗读',()=>read(line.english)));lesson.append(speech);
    }
    const vocab=el('details');vocab.append(el('summary','','词汇与音标'));
    const list=el('ul');
    for(const word of card.vocabulary)list.append(el('li','',[word.term,word.ipa,word.part_of_speech,word.meaning].join(' · ')));
    vocab.append(list);lesson.append(vocab);
    const learned=row.data.learned?.[index];
    const finish=button(learned?'已练习':'标为已练习',null);
    finish.disabled=Boolean(learned);
    finish.onclick=run(finish,feedback,async()=>{
     const data={...row.data,learned:{...row.data.learned,[index]:new Date().toISOString()}};
     await put({...row,data});openPacks.add(row.id);paint();
    });
    lesson.append(finish);wrap.append(lesson);
   });
   packs.append(wrap);
  }
  if(!packs.childElementCount)packs.append(el('p','ep-space-status','生成一组练习后，可以随时继续。'));
 }
 paint();refreshWhileOpen(host,paint,feedback);
}

function roleCards(host,u,{el,button,field,status},onChange){
 const shelf=el('details','ep-space-card');
 shelf.append(el('summary','','剧场角色卡'));
 const form=el('form','ep-space-form');
 const title=field(form,'角色名',el('input'));title.required=true;title.maxLength=160;
 const player=field(form,'我的剧中角色（可选）',el('input'));player.maxLength=80;
 const persona=field(form,'角色设定',el('textarea'));persona.required=true;persona.rows=3;persona.maxLength=3000;
 const save=el('button','ep-space-action','保存角色卡');save.type='submit';
 const clear=button('新建角色卡',()=>select(null));
 form.append(save,clear);
 const feedback=status(shelf),rows=el('div','ep-native-list');
 shelf.append(form,rows,button('旧场景资料',()=>u.openApp('scene')));host.append(shelf);
 let editing=null;
 function select(row){
  editing=row;title.value=row?.title||'';player.value=row?.data.player_role||'';persona.value=row?.content||'';
 }
 form.onsubmit=run(save,feedback,async()=>{
  const item=await put({...editing,kind:'theater_card',title:title.value.trim(),content:persona.value.trim(),data:{player_role:player.value.trim()}});
  select(null);paint();onChange(item.id);feedback.textContent='角色卡已保存。';
 });
 function paint(){
  rows.replaceChildren();
  for(const item of records('theater_card')){
   const line=el('article','ep-home-row');line.append(el('strong','',item.title));
   const actions=el('div','ep-native-actions');
   actions.append(button('编辑',()=>select(item)),button('删除',async()=>{
    try{await window.EmoiApp.deleteWorkspaceRecord(item);if(editing?.id===item.id)select(null);paint();onChange()}
    catch(error){feedback.textContent=error.message}
   }));
   line.append(actions);rows.append(line);
  }
 }
 paint();
 return paint;
}
function theaterArtwork(panel,row,story,{el,field,status}){
 if(!relay().enabled)return;
 const art=el('details','ep-guest-note');art.append(el('summary','','场景插画'));
 const form=el('form','ep-space-form');
 const frame=field(form,'对应场景',el('select'));
 frame.append(new Option('开场','-1'));
 story.turns.forEach((turn,i)=>frame.append(new Option('对白 '+(i+1)+' · '+turn.content.slice(0,36),String(i))));
 const prompt=field(form,'画面要求（选填）',el('textarea'));prompt.rows=2;prompt.maxLength=600;
 const anchor=field(form,'使用播演联系人的人物参考图',el('input'));anchor.type='checkbox';
 const generate=el('button','ep-space-action','生成插画');generate.type='submit';form.append(generate);
 const output=status(art),gallery=el('section','ep-native-list');
 art.append(form,gallery);panel.append(art);
 const path='/emoi/workspace/theater/'+encodeURIComponent(row.id)+'/art';
 let loaded=false,working=false;
 function paint(items){
  gallery.replaceChildren();
  for(const item of items){
   const picture=el('figure','ep-space-card'),image=el('img','reading-illustration'),caption=el('figcaption','',item.caption);
   image.alt=item.caption;image.loading='lazy';image.hidden=true;
   picture.append(image,caption);gallery.append(picture);
   void relay().media({url:'/uploads/'+item.file}).then(url=>{
    if(image.isConnected){image.src=url;image.hidden=false}
   }).catch(()=>{caption.textContent+=' · 图片暂不可用'});
  }
 }
 art.addEventListener('toggle',async()=>{
  if(!art.open||loaded||working)return;
  try{
   const {items}=await relay().request(path);
   if(art.isConnected&&!working){loaded=true;paint(items)}
  }catch(error){if(art.isConnected)output.textContent=error.message}
 });
 form.onsubmit=run(generate,output,async()=>{
  working=true;output.textContent='正在为这段场景生成插画…';
  try{
   const {items}=await relay().request(path,{method:'POST',timeout:75000,body:JSON.stringify({
    frame:Number(frame.value),prompt:prompt.value,use_reference:anchor.checked,
   })});
   if(art.isConnected){loaded=true;paint(items);output.textContent='插画已保存，可随 Word 导出。'}
  }finally{working=false}
 });
}
function stageSoundtrack(host,{el,button,field,status},onSave){
 const panel=el('details','ep-space-card');panel.hidden=true;
 panel.append(el('summary','','本场配乐'));
 const controls=el('div','ep-space-form'),actions=el('div','ep-native-actions');
 const picker=field(controls,'共享曲目',el('select'));
 const audio=el('audio','ep-native-media');audio.controls=true;audio.loop=true;audio.hidden=true;audio.preload='none';
 const feedback=status(panel);
 let scene,track,ticket=0;
 function stop(){
  ticket++;audio.pause();audio.removeAttribute('src');audio.load();audio.hidden=true;
 }
 const apply=button('保存配乐',null);
 apply.onclick=run(apply,feedback,async()=>{
  const row=scene,id=picker.value;
  if(!row)return;
  await onSave(row,id);
  feedback.textContent=id?'本场配乐已保存。':'已取消本场配乐。';
 });
 const play=button('播放本场配乐',null);
 play.onclick=run(play,feedback,async()=>{
  if(!track)return;
  stop();const runId=ticket;
  const {url}=await window.EmoiHomeFeatures.resolveTrack(track);
  if(!panel.isConnected||runId!==ticket)return;
  if(!url)throw Error('这首曲目没有可直接播放的音频。');
  audio.src=url;audio.hidden=false;
  await audio.play().catch(()=>{if(ticket===runId)feedback.textContent='点播放器开始。'});
 });
 actions.append(apply,play,button('停止配乐',stop));
 panel.append(controls,actions,audio);
 panel.addEventListener('toggle',()=>{if(!panel.open)stop()});
 host.append(panel);
 const observer=new MutationObserver(()=>{if(!host.isConnected){observer.disconnect();stop()}});
 observer.observe(document.body,{childList:true,subtree:true});
 return row=>{
  const changed=scene?.id!==row?.id||scene?.data.music_track!==row?.data.music_track;
  if(changed){stop();feedback.textContent=''}
  const picked=changed?row?.data.music_track||'':picker.value;
  scene=row;panel.hidden=!row;
  const library=records('track');
  track=library.find(item=>item.id===row?.data.music_track);
  if(!track&&!audio.hidden)stop();
  picker.replaceChildren(new Option('不选配乐',''),...library.map(item=>new Option(item.title,item.id)));
  if(picked&&!library.some(item=>item.id===picked))picker.append(new Option('原配乐已移出曲库',picked));
  picker.value=picked;play.disabled=!track;
  if(!row)panel.open=false;
 };
}

function dates(host,u,{el,button,field,status,refreshWhileOpen},theater=false,initial=''){
 const editor=el('section','ep-space-card');editor.append(el('h2','',theater?'新开一场':'构思一次约会'));
 const form=el('form','ep-space-form');
 const who=contactField(form,u,field,el);
 const role=theater?field(form,'选择剧场角色卡',el('select')):null;
 if(role)role.required=true;
 const idea=field(form,theater?'剧场设定':'约会设定',el('textarea'));idea.rows=3;idea.maxLength=1200;idea.required=theater;
 const create=el('button','ep-space-action',theater?'拟定剧场大纲':'拟定约会大纲');create.type='submit';form.append(create);editor.append(form);
 if(theater)form.append(button('用此设定写番外',()=>u.openSpace('story',{
  contactId:who.value,roleCardId:role.value,instructions:idea.value,
 })));
 const feedback=status(editor);
 const room=el('section','ep-native-list');
 const history=el('section','ep-native-list');host.append(editor,room);
 const soundtrack=stageSoundtrack(host,{el,button,field,status},async(row,id)=>{
  if(pending)throw Error('请等本轮剧情更新后再保存配乐。');
  await put({...row,data:{...row.data,music_track:id}});
  await window.EmoiApp.loadWorkspaceRecords();paint();
 });
 host.append(history);
 const scenes={'背景-客厅':'lilies','背景-雨窗':'rain','背景-花园':'canopy','背景-夜色':'night'};
 const refreshRoles=(picked=role?.value)=>{
  if(!role)return;
  const cards=records('theater_card');
  role.replaceChildren(new Option('选择角色卡',''),...cards.map(card=>new Option(card.title,card.id)));
  if(cards.some(card=>card.id===picked))role.value=picked;
  else if(cards.length===1)role.value=cards[0].id;
 };
 const paintRoles=theater?roleCards(host,u,{el,button,field,status},refreshRoles):null;
 refreshRoles();
 const labels={outline:'大纲待确认',active:'进行中',finished:'已结束'};
 let selected=typeof initial==='string'?initial:'',draft='',pending=false;
 async function perform(body){
  pending=true;
  try{
   const item=await generate(body);selected=item.id;draft='';
   await window.EmoiApp.loadWorkspaceRecords();feedback.textContent='';
  }finally{pending=false}
  paint();
 }
 form.onsubmit=run(create,feedback,()=>perform({operation:'outline',contact_id:who.value,prompt:idea.value,
  ...(theater?{variant:'theater',card_id:role.value}:{})}));
 function paint(){
  room.replaceChildren();history.replaceChildren();
  const rows=records('date_scene').filter(row=>Boolean(row.data.theater)===theater);
  const row=rows.find(item=>item.id===selected);
  soundtrack(row);
  for(const item of rows){
   const open=button(item.title+' · '+labels[item.data.stage],()=>{if(pending)return;selected=item.id;draft='';paint()});
   open.setAttribute('aria-pressed',String(item.id===selected));
   history.append(open);
  }
  if(!row)return;
  const story=JSON.parse(row.content),data=row.data,role=data.theater;
  const panel=el('article','ep-space-card ep-date-stage');panel.dataset.scene=scenes[data.background];
  panel.append(el('h2','',row.title),el('small','',(role?role.name+' · '+speakerName(u,data.contact_id)+' 播演':speakerName(u,data.contact_id))+' · '+data.background.replace('背景-','')+' · '+data.state));
  const news=status(panel);
  const change=async (operation,prompt='')=>perform({operation,prompt,id:row.id,version:row.version,contact_id:data.contact_id});
  function step(label,operation){
   const next=button(label,null);next.disabled=pending;
   next.onclick=run(next,news,async()=>{news.textContent=theater?'正在更新剧场…':'正在更新约会…';await change(operation)});
   return next;
  }
  if(data.stage==='outline'){
   panel.append(el('p','ep-native-text',story.outline),el('p','','开场 · '+story.opening),
    el('p','','结束契机 · '+story.ending_trigger),step('确认并开始', 'start'));
  }
  if(data.stage!=='outline'){
   if(data.music){
    const music=el('div','ep-native-actions');
    music.append(el('small','','点歌 · '+data.music),button('打开音乐站',()=>u.openApp('track',data.music)));
    panel.append(music);
   }
   const lines=el('section','ep-date-lines');
   story.turns.forEach(turn=>{
    const line=el('article','ep-home-line');line.dataset.speaker=turn.role;
    const words=el('div');words.append(el('small','',turn.role==='user'?(role?.player_role||'我'):(role?.name||speakerName(u,data.contact_id))),
     el('p','ep-native-text',turn.content));line.append(words);lines.append(line);
   });
   panel.append(lines);
  }
  if(data.stage==='active'){
   if(data.end_ready)panel.append(el('p','ep-space-status','现在可以收尾了。'));
   if(story.turns.length<25){
    const conversation=el('form','ep-space-form');
    const input=field(conversation,'我的回应',el('textarea'));input.value=draft;input.required=true;input.rows=2;input.maxLength=600;
    input.oninput=()=>{draft=input.value};
    const send=el('button','ep-space-action',theater?'推进剧情':'继续约会');send.type='submit';send.disabled=pending;conversation.append(send);
    conversation.onsubmit=run(send,news,async()=>{news.textContent='正在等待回应…';await change('reply',input.value)});
    panel.append(conversation);
   }
   panel.append(step('结束并生成小结','finish'));
  }
  if(data.stage==='finished'){
   panel.append(el('h3','',theater?'本场小结':'约会小结'),el('p','ep-native-text',story.summary),
    button('把小结带回 Message',()=>{
     if(!u.contacts().some(person=>person.id===data.contact_id)){news.textContent='联系人已不可用。';return}
     u.openContactConversation(data.contact_id,'【'+(theater?'小剧场':'约会')+' · '+row.title+'】\n'+story.summary);
    }));
  }
  if(theater&&window.EmoiSpaces){
   theaterArtwork(panel,row,story,{el,field,status});
   if(data.stage==='finished'){
    const save=button('保存为番外',null);
    save.onclick=run(save,news,()=>window.EmoiSpaces.storyFromActivity('theater',row.id));panel.append(save);
   }
   for(const [format,label] of [['txt','导出 TXT'],['docx','导出 Word']]){
    const download=button(label,null);
    download.onclick=run(download,news,()=>window.EmoiSpaces.saveStoryFile(row,format));
    panel.append(download);
   }
  }
  room.append(panel);
 }
 paint();refreshWhileOpen(host,()=>{if(!pending){refreshRoles();paintRoles?.();paint()}},feedback);
}

function dateWeekday(day){return (new Date(day+'T12:00:00').getDay()+6)%7}
function routineForDay(all,day){
 const weekly=all.filter(row=>row.data.weekday===dateWeekday(day));
 const dated=all.filter(row=>row.data.date===day);
 const effective=weekly.map(row=>dated.find(change=>change.data.rule_id===row.id)||row)
  .concat(dated.filter(row=>!row.data.rule_id));
 return effective.filter(row=>!row.data.skipped).sort((a,b)=>a.data.start.localeCompare(b.data.start));
}
function routines(host,u,{el,button,field,status,refreshWhileOpen},initialDay){
 const editor=el('section','ep-space-card');editor.append(el('h2','','每周例行'));
 const zone='Asia/Shanghai',base='/emoi/workspace/schedule';
 const localDay=new Intl.DateTimeFormat('sv-SE',{timeZone:zone,dateStyle:'short'});
 const localTime=new Intl.DateTimeFormat('sv-SE',{timeZone:zone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
 const requested=typeof initialDay==='string'?initialDay:initialDay?.day;
 let focusRoutine=initialDay?.routineId;
 const day=el('input');day.type='date';day.value=/^\d{4}-\d\d-\d\d$/.test(requested||'')?requested:localDay.format(new Date());
 const dayForm=el('div','ep-space-form');field(dayForm,'查看日期',day);
 function shift(days){
  const date=new Date((day.value||localDay.format(new Date()))+'T12:00:00Z');
  date.setUTCDate(date.getUTCDate()+days);day.value=date.toISOString().slice(0,10);day.onchange();
 }
 dayForm.append(button('前一天',()=>shift(-1)),button('今天',()=>{day.value=localDay.format(new Date());day.onchange()}),
  button('后一天',()=>shift(1)));
 const form=el('form','ep-space-form');
 const title=field(form,'事项',el('input'));title.required=true;title.maxLength=160;
 const start=field(form,'开始',el('input'));start.type='time';start.required=true;
 const end=field(form,'结束',el('input'));end.type='time';end.required=true;
 const scope=field(form,'重复',el('select'));scope.append(new Option('每周同一天','weekly'),new Option('仅选中日期','date'));
 const save=el('button','ep-space-action','保存例行');save.type='submit';
 const feedback=status(editor);
 let editing=null,override='',request=0;
 function reset(row=null,rule=''){
  editing=row;override=rule;
  title.value=row?.title||'';start.value=row?.data?.start||'08:00';end.value=row?.data?.end||'09:00';
  scope.value=rule||row?.data?.date?'date':'weekly';scope.disabled=Boolean(rule);
 }
 form.append(save,button('新建例行',()=>reset()));editor.prepend(dayForm);editor.append(form);reset();
 const list=el('section','ep-native-list ep-routine-list');
 const settings=el('details','ep-space-card ep-schedule-box');
 settings.hidden=!relay().enabled;
 settings.append(el('summary','','共享作息与复制每周安排'));
 const share=button('读取共享设置',null),settingsStatus=status(settings);
 const copyForm=el('form','ep-space-form');
 const options=el('div','ep-native-actions ep-schedule-weekdays');
 const copy=el('button','ep-space-action','复制每周安排');copy.type='submit';
 copyForm.append(options,copy);
 settings.append(share,el('small','','开启后，聊天可参考当前安排和未来两小时内的例行。'),copyForm);
 let shareSettings=null,reminders=new Map(),weeklyReminders=new Map(),savingReminder=false;
 const settingsPath=base+'/settings';
 function shareLabel(){
  share.textContent=shareSettings?.share?'关闭聊天里的共享作息':'开启聊天里的共享作息';
  share.setAttribute('aria-pressed',String(Boolean(shareSettings?.share)));
 }
 async function readPreferences(){
  shareSettings=await relay().request(settingsPath);shareLabel();
 }
 settings.ontoggle=()=>{if(settings.open&&!share.disabled)void readPreferences().catch(error=>{settingsStatus.textContent=error.message})};
 share.onclick=run(share,settingsStatus,async()=>{
  if(!shareSettings){await readPreferences();return}
  shareSettings=await relay().json(settingsPath,'PUT',{share:!shareSettings.share,revision:shareSettings.revision});
  shareLabel();settingsStatus.textContent='已保存。';
 });
 copyForm.onsubmit=run(copy,settingsStatus,async()=>{
  const to=[...options.querySelectorAll('input:checked')].map(box=>Number(box.value));
  if(!to.length||!day.value)throw Error('请先选择要复制到的星期。');
  const {created}=await relay().json(base+'/copy-weekly','POST',{from:weekday(),to});
  await window.EmoiApp.loadWorkspaceRecords();await paint();
  settingsStatus.textContent=created?'已复制 '+created+' 条每周安排。':'目标星期已有相同安排，或当天没有可复制的例行。';
 });
 function paintWeekdays(){
  options.replaceChildren();
  for(const [index,name] of weekdays.entries()){
   if(index===weekday())continue;
   const label=el('label','',name),box=el('input');box.type='checkbox';box.value=String(index);
   label.prepend(box);options.append(label);
  }
  copy.textContent='复制'+(weekdays[weekday()]||'当天')+'的每周安排';
 }
 const reminderPanel=el('section','ep-space-card ep-schedule-box');reminderPanel.hidden=true;
 const reminderHeading=el('h2','','提醒'),reminderForm=el('form','ep-space-form'),reminderStatus=status(reminderPanel);
 const target=field(reminderForm,'提醒发到',el('select'));target.required=true;
 const lead=field(reminderForm,'提前多久',el('select'));
 lead.append(...[0,5,10,15,30,60,120].map(value=>new Option(value?'提前 '+value+' 分钟':'到开始时间',String(value))));
 const confirm=el('button','ep-space-action','保存提醒');confirm.type='submit';
 const cancel=button('取消这次提醒',null);
 reminderForm.append(confirm,cancel,button('关闭',()=>{reminderPanel.hidden=true;selectedReminder=null}));
 reminderPanel.prepend(reminderHeading,reminderForm);
 host.append(editor,settings,reminderPanel,list);
 let selectedReminder=null;
 const reminderPath=base+'/reminders',weeklyReminderPath=base+'/weekly-reminders';

 function refreshTargets(previous){
  const choices=[...u.contacts().map(person=>new Option(person.name,'contact:'+person.id)),
   ...u.groups().map(group=>new Option('群聊 · '+group.name,'group:'+group.id))];
  target.replaceChildren(new Option('选择会话',''),...choices);
  target.value=choices.some(choice=>choice.value===previous)?previous:'';
 }
 function openReminder(row,weekly=false){
  const root=row.data.rule_id||row.id;
  const existing=(weekly?weeklyReminders:reminders).get(root);
  selectedReminder={root,day:day.value,revision:existing?.revision||0,weekly};
  reminderHeading.textContent=(weekly?'每周提醒 · ':'提醒 · ')+row.title;
  confirm.textContent=weekly?'保存每周提醒':'保存提醒';
  cancel.textContent=weekly?'关闭每周提醒':'取消这次提醒';
  reminderStatus.textContent=weekly?'跟随每周例行和当天的临时调整。已设置的单次提醒优先。':
   existing?.state==='pending'?'将于 '+localDay.format(new Date(existing.due_at*1000))+' '+
   localTime.format(new Date(existing.due_at*1000))+'（上海时间）发送。':'';
  lead.value=String(existing?.lead??0);
  refreshTargets(existing?.target);
  const selection=selectedReminder;
  void u.refreshContacts().then(()=>{if(selectedReminder===selection)refreshTargets(target.value||existing?.target)}).catch(()=>{});
  cancel.hidden=weekly?!existing?.enabled:existing?.state!=='pending';
  reminderPanel.hidden=false;reminderPanel.scrollIntoView({block:'nearest'});
 }
 async function changeReminder(enabled){
  if(!selectedReminder||savingReminder)return;
  const {root,day:date,revision,weekly}=selectedReminder;
  savingReminder=true;
  try{
   const path=(weekly?weeklyReminderPath:reminderPath)+'/'+encodeURIComponent(root)+(weekly?'':'/'+date);
   await relay().json(path,'PUT',
    {enabled,revision,target:target.value,lead:Number(lead.value)});
   reminderPanel.hidden=true;selectedReminder=null;
   await paint();
   feedback.textContent=weekly?(enabled?'已保存每周提醒。':'已关闭每周提醒。'):
    enabled?'已保存这次提醒。':'已取消这次提醒。';
  }finally{savingReminder=false}
 }
 reminderForm.onsubmit=run(confirm,reminderStatus,()=>changeReminder(true));
 cancel.onclick=run(cancel,reminderStatus,()=>changeReminder(false));
 const weekday=()=>dateWeekday(day.value);
 function itemData(skipped=false){
  return {date:scope.value==='date'?day.value:'',weekday:scope.value==='weekly'?weekday():null,
   rule_id:override,start:start.value,end:end.value,skipped};
 }
 form.onsubmit=run(save,feedback,async()=>{
  if(!day.value||start.value>=end.value)throw Error('请选择日期和有效的起止时间。');
  await put({...editing,kind:'routine',title:title.value.trim(),content:'',data:itemData()});
  reset();await paint();feedback.textContent='已保存。';
 });
 async function paint(){
  if(!day.value)return;
  const ticket=++request;
  const when=day.value;
  let scheduled=[],recurring=[];
  try{
   if(relay().enabled){
    const [daily,weekly]=await Promise.all([
     relay().request(reminderPath+'?day='+encodeURIComponent(when)),relay().request(weeklyReminderPath)]);
    scheduled=daily.items;recurring=weekly.items;
   }
  }
  catch(error){if(ticket===request)feedback.textContent=error.message}
  if(!host.isConnected||ticket!==request)return;
  list.replaceChildren();
  reminders=new Map(scheduled.map(row=>[row.routine_id,row]));
  weeklyReminders=new Map(recurring.map(row=>[row.routine_id,row]));
  const all=records('routine');
  const displayed=routineForDay(all,when);
  const clock=new Date(),hour=localTime.format(clock);
  for(const row of displayed){
   const weekly=row.data.weekday!==null;
   const card=el('article','ep-space-card ep-home-row'),label=el('div');
   const root=row.data.rule_id||row.id,current=reminders.get(root);
   const active=when===localDay.format(clock)&&row.data.start<=hour&&hour<row.data.end;
   card.classList.toggle('ep-routine-active',active);
   label.append(el('strong','',row.title),el('small','',row.data.start+'–'+row.data.end+' · '+(weekly?weekdays[row.data.weekday]:day.value)));
   if(active)label.append(el('small','','进行中'));
   if(current)label.append(el('small','',reminderStates[current.state]));
   const weeklyReminder=weeklyReminders.get(root);
   if(weeklyReminder?.enabled)label.append(el('small','','每周提醒已开启'));
   const tools=el('div','ep-native-actions');
   tools.append(button('编辑',()=>{reset(row,row.data.rule_id);host.scrollTop=0;title.focus()}));
   if(weekly){
    tools.append(button('只改这一天',()=>{reset(row,row.id);editing=null;host.scrollTop=0;title.focus()}));
    const skip=button('跳过当天',null);
    skip.onclick=run(skip,feedback,async()=>{
     await put({kind:'routine',title:row.title,content:'',data:{...row.data,date:day.value,weekday:null,rule_id:row.id,skipped:true}});
     await paint();
    });tools.append(skip);
   }
   const remove=button(row.data.rule_id?'恢复每周安排':'移除',null);
   remove.onclick=run(remove,feedback,async()=>{await window.EmoiApp.deleteWorkspaceRecord(row);reset();await paint()});
   if(relay().enabled&&(weekly||row.data.rule_id))
    tools.append(button(weeklyReminder?.enabled?'编辑每周提醒':'设置每周提醒',()=>openReminder(row,true)));
   if(relay().enabled&&current?.state!=='delivered')tools.append(button(current?.state==='pending'?'编辑提醒':'提醒这一天',()=>openReminder(row)));
   tools.append(remove);card.append(label,tools);list.append(card);
   if(root===focusRoutine){
    focusRoutine='';
    requestAnimationFrame(()=>{if(card.isConnected)card.scrollIntoView({block:'center'})});
   }
  }
  for(const row of all.filter(row=>row.data.date===day.value&&row.data.skipped)){
   const card=el('article','ep-space-card ep-home-row');card.append(el('strong','',row.title+' · 当天已跳过'));
   const restore=button('恢复当天',null);
   restore.onclick=run(restore,feedback,async()=>{await window.EmoiApp.deleteWorkspaceRecord(row);await paint()});
   card.append(restore);list.append(card);
  }
  if(!list.childElementCount)list.append(el('p','ep-space-status','这一天没有例行安排。'));
 }
 day.onchange=()=>{reset();focusRoutine='';selectedReminder=null;reminderPanel.hidden=true;paintWeekdays();void paint()};
 paintWeekdays();refreshWhileOpen(host,paint,feedback);
}

function tripsForDay(rows,day){
 return rows.filter(row=>row.kind==='trip'&&row.scope==='shared'&&row.data?.start<=day&&row.data?.end>=day);
}

function tripStopsOn(rows,day){
 return tripsForDay(rows,day).flatMap(trip=>trip.data.stops.map((stop,index)=>({trip,stop,index})).filter(entry=>entry.stop.day===day));
}

function tripStopRow({trip,stop,index},{el,button},paint,report){
 const row=el('div','ep-routine-preview');
 const date=el('time','',stop.time||'全天');
 const label=el('span','',[stop.title,stop.place].filter(Boolean).join(' · '));
 row.append(date,label);
 if(relay().enabled){
  const toggle=button(stop.done?'撤销完成':'完成');
  toggle.setAttribute('aria-label',(stop.done?'撤销完成：':'完成：')+stop.title);
  toggle.onclick=async()=>{
   toggle.disabled=true;
   try{await window.EmoiApp.setTripStop(trip,index,!stop.done);if(row.isConnected)paint()}
   catch(error){
    if(error.status===409){
     try{await window.EmoiApp.loadWorkspaceRecords();if(row.isConnected)paint()}
     catch(refreshError){report(refreshError.message);return}
    }
    report(error.message);
   }finally{toggle.disabled=false}
  };
  row.append(toggle);
 }else if(stop.done)row.append(el('small','','已完成'));
 return row;
}

function shiftDay(day,offset){
 const value=new Date(day+'T00:00:00Z');
 if(!Number.isFinite(value.getTime()))return '';
 value.setUTCDate(value.getUTCDate()+offset);
 return /^\d{4}-\d{2}-\d{2}/.exec(value.toISOString())?.[0]||'';
}

function tripCalendar(trip,now=new Date()){
 const escape=text=>String(text||'').replace(/\\/g,'\\\\').replace(/\r\n?|\n/g,'\\n').replace(/[;,]/g,'\\$&');
 const compact=day=>day.replace(/-/g,'');
 const stamp=now.toISOString().replace(/[-:]/g,'').replace(/\.\d+Z$/,'Z');
 const lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Emoi//Travel Planner//EN','CALSCALE:GREGORIAN'];
 function event({uid,when,clock='',end='',title,place,note}){
  lines.push('BEGIN:VEVENT','UID:'+uid+'@emoi.local','DTSTAMP:'+stamp,
   clock?'DTSTART:'+compact(when)+'T'+clock.replace(':','')+'00':'DTSTART;VALUE=DATE:'+compact(when),
   'SUMMARY:'+escape(title));
  if(end)lines.push('DTEND;VALUE=DATE:'+compact(end));
  if(place)lines.push('LOCATION:'+escape(place));
  if(note)lines.push('DESCRIPTION:'+escape(note));
  lines.push('END:VEVENT');
 }
 const data=trip.data;
 event({uid:trip.id,when:data.start,end:shiftDay(data.end,1),title:trip.title,place:data.destination,note:trip.content});
 data.stops.forEach((item,index)=>event({uid:trip.id+'-'+index,when:item.day,clock:item.time,title:item.title,place:item.place,note:item.note}));
 lines.push('END:VCALENDAR');
 const encoder=new TextEncoder();
 return lines.map(line=>{
  let folded='',bytes=0;
  for(const char of line){
   const size=encoder.encode(char).length;
   if(bytes+size>75){folded+='\r\n ';bytes=1}
   folded+=char;bytes+=size;
  }
  return folded;
 }).join('\r\n')+'\r\n';
}

function downloadTrip(trip){
 const file=new Blob([tripCalendar(trip)],{type:'text/calendar;charset=utf-8'});
 const url=URL.createObjectURL(file),link=document.createElement('a');link.href=url;
 link.download=trip.title.replace(/[\\/:*?"<>|]/g,'_')+'.ics';
 document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}

function trips(host,u,ui,initial){
 const {el,button,field,status,refreshWhileOpen}=ui;
 const editor=el('section','ep-space-card'),form=el('form','ep-space-form');
 editor.append(el('h2','','旅行行程'),form);
 const title=field(form,'旅行名称',el('input'));title.required=true;title.maxLength=160;
 const destination=field(form,'目的地',el('input'));destination.required=true;destination.maxLength=100;
 const start=field(form,'出发日期',el('input'));start.type='date';start.required=true;
 const end=field(form,'结束日期',el('input'));end.type='date';end.required=true;
 const state=field(form,'状态',el('select'));
 state.append(new Option('计划中','planned'),new Option('已完成','complete'));
 const overview=field(form,'旅行备注',el('textarea'));overview.maxLength=1000;overview.rows=3;
 const stops=el('div','ep-native-list');
 editor.append(stops);
 const actions=el('div','ep-native-actions');
 const add=button('添加行程项目',()=>addStop({day:start.value}));
 const save=el('button','ep-space-action','保存行程');save.type='button';
 actions.append(add,save,button('新建旅行',()=>select(null)));
 editor.append(actions);
 save.onclick=()=>form.requestSubmit();
 const feedback=status(editor),list=el('section','ep-native-list');
 const shares=el('section','ep-space-card');shares.hidden=true;
 host.append(editor,shares);
 const memories=window.EmoiTripMemories?.mount(host,u,ui);
 host.append(list);
 let editing=null,entries=[],opened=false,template=null;
 function addStop(values={}){
  if(entries.length>=16){feedback.textContent='一趟旅行最多安排 16 个项目。';return}
  const row=el('section','ep-guest-note ep-space-form');
  const inputs={};
  for(const [key,label,type,limit] of [
   ['day','日期','date'],['time','时间','time'],['title','要做什么','text',100],
   ['place','地点','text',80],['note','备注','text',120],
  ]){
   const input=field(row,label,el('input'));input.type=type;input.value=values[key]||'';
   if(limit)input.maxLength=limit;
   inputs[key]=input;
  }
  inputs.done=field(row,'已完成',el('input'));inputs.done.type='checkbox';inputs.done.checked=values.done===true;
  const entry={row,inputs};
  entries.push(entry);
  row.append(button('移除此项目',()=>{entries=entries.filter(item=>item!==entry);row.remove()}));
  stops.append(row);
 }
 function select(row){
  template=null;shares.hidden=true;editing=row;title.value=row?.title||'';destination.value=row?.data.destination||'';
  start.value=row?.data.start||today();end.value=row?.data.end||start.value;
  overview.value=row?.content||'';state.value=row?.data.status||'planned';
  stops.replaceChildren();entries=[];for(const item of row?.data.stops||[])addStop(item);
  feedback.textContent='';
 }
 function copy(row){
  select(null);template=row;title.value=[...row.title+'（副本）'].slice(0,160).join('');destination.value=row.data.destination;
  start.value=row.data.start;end.value=row.data.end;overview.value=row.content;
  for(const stop of row.data.stops)addStop({...stop,done:false});
  feedback.textContent='可改出发日期，行程项目会一起平移。';host.scrollTop=0;start.focus();
 }
 function share(row){
  shareInMessage(shares,u,'把「'+row.title+'」带到聊天',{kind:'trip',trip_id:row.id,title:row.title},{el,button});
 }
 function paint(){
  const rows=records('trip').sort((left,right)=>left.data.start.localeCompare(right.data.start));
  if(!opened&&initial){
   const selected=rows.find(row=>row.id===(initial.tripId||initial));
   if(selected){
    opened=true;
    if(initial.tripId&&memories)memories.open(selected,initial.memoryId,initial.photo);
    else select(selected);
   }
  }
  list.replaceChildren();
  for(const row of rows){
   const card=el('article','ep-space-card'),trip=row.data;
   const controls=el('div','ep-native-actions');controls.append(button('打开行程',()=>{opened=true;select(row);host.scrollTop=0}),
    button('复制为新行程',()=>{opened=true;copy(row)}),button('分享到聊天',()=>share(row)),button('导出日历',()=>downloadTrip(row)));
   if(relay().enabled&&memories)controls.append(button('旅行回忆',()=>memories.open(row)));
   const progress=trip.stops.length?' · '+trip.stops.filter(item=>item.done).length+'/'+trip.stops.length+' 项完成':'';
   card.append(el('h2','',row.title),el('p','',trip.destination+' · '+trip.start+' 至 '+trip.end),
    el('small','',(trip.status==='complete'?'旅行已完成':'旅行计划中')+progress),controls);
   list.append(card);
  }
  if(!rows.length)list.append(el('p','ep-space-status','还没有旅行行程。'));
 }
 let priorStart=start.value;
 start.onfocus=()=>{priorStart=start.value};
 start.onchange=()=>{
  const delta=(Date.parse(start.value)-Date.parse(priorStart))/86400000;
  if(template&&Number.isInteger(delta)){
   end.value=shiftDay(end.value,delta)||start.value;
   for(const item of entries)if(item.inputs.day.value)item.inputs.day.value=shiftDay(item.inputs.day.value,delta);
  }
  if(!end.value||end.value<start.value)end.value=start.value;
  priorStart=start.value;
 };
 form.onsubmit=run(save,feedback,async()=>{
  connected();
  const items=entries.map(item=>Object.fromEntries(Object.entries(item.inputs).map(([key,input])=>[key,key==='done'?input.checked:input.value.trim()])));
  const row=await put({...editing,kind:'trip',title:title.value.trim(),content:overview.value,
   data:{destination:destination.value.trim(),start:start.value,end:end.value,status:state.value,stops:items}});
  opened=true;select(row);paint();feedback.textContent='行程已保存';
 });
 select(null);paint();refreshWhileOpen(host,()=>{paint();return memories?.refresh()},feedback);
}

function family(host,u,ui,options={}){
 const {el,button,status,refreshWhileOpen}=ui;
 const briefing=el('section','ep-space-card');
 const dayPicker=el('input');dayPicker.type='date';dayPicker.value=options?.day||today();dayPicker.setAttribute('aria-label','查看某日家庭安排');
 const calendar=button('打开日历',()=>{
  window.EmoiApp.setCalendarDay(dayPicker.value||today());
  u.openApp('calendar');
 });
 const entries=el('section','ep-native-list'),menu=el('section','ep-native-list');
 briefing.append(el('h2','','家庭日程'),dayPicker,calendar,entries,menu);
 const progress=status(briefing);
 host.append(briefing);
 const timeline=window.EmoiFamily.mount(host,u,ui,options);
 function paintBriefing(){
  const day=dayPicker.value||today();
  const tasks=records('todo').filter(item=>window.EmoiChecklist.matchesDay(item,day))
   .sort((a,b)=>Number(Boolean(a.data.done))-Number(Boolean(b.data.done)));
  const events=records('event').filter(item=>window.EmoiApp.matchesCalendarEvent(item,day))
   .map(item=>({time:item.data.time||'全天',title:item.title}));
  const habits=routineForDay(records('routine'),day)
   .map(item=>({time:item.data.start+'–'+item.data.end,title:item.title,routineId:item.data.rule_id||item.id}));
  const stops=tripStopsOn(records('trip'),day).sort((a,b)=>(a.stop.time||'24:00').localeCompare(b.stop.time||'24:00'));
  entries.replaceChildren();
  if(tasks.length){
   const complete=tasks.filter(item=>item.data.done).length;
   entries.append(el('h3','','共享待办 · '+complete+'/'+tasks.length+' 完成'));
   for(const task of tasks.slice(0,8)){
    const row=el('div','ep-routine-preview');
    const label=el('span','',task.title);
    const toggle=button(task.data.done?'撤销完成':'完成');
    toggle.setAttribute('aria-label',(task.data.done?'撤销完成：':'完成：')+task.title);
    toggle.onclick=run(toggle,progress,async()=>{
     await put({...task,data:{...task.data,done:!task.data.done}});
     progress.textContent=task.data.done?'已撤销完成':'已完成';
     paintBriefing();
    });
    row.append(toggle,label);entries.append(row);
   }
   if(tasks.length>8)entries.append(el('small','','其余 '+(tasks.length-8)+' 项可以在日历查看。'));
  }
  for(const [label,items] of [['日程',events],['例行',habits]]){
   if(!items.length)continue;
   entries.append(el('h3','',label));
   items.sort((a,b)=>a.time.localeCompare(b.time));
   for(const item of items.slice(0,8)){
    const row=el('div','ep-routine-preview');
    const name=item.routineId?button(item.title,()=>u.openApp('routine',{day,routineId:item.routineId})):el('span','',item.title);
    row.append(el('time','',item.time),name);entries.append(row);
   }
   if(items.length>8)entries.append(el('small','','其余 '+(items.length-8)+' 项可以在日历查看。'));
  }
  if(stops.length){
   entries.append(el('h3','','旅行 · '+stops.filter(entry=>entry.stop.done).length+'/'+stops.length+' 项完成'));
   for(const entry of stops.slice(0,8))entries.append(tripStopRow(entry,{el,button},paintBriefing,text=>{progress.textContent=text}));
   if(stops.length>8)entries.append(el('small','','其余 '+(stops.length-8)+' 项可以在日历查看。'));
  }
  if(!entries.childElementCount)entries.append(el('p','ep-space-status','这一天没有共享安排。'));
 }
 let menuRevision=0;
 async function paintMenu(){
  const turn=++menuRevision,day=dayPicker.value||today();menu.replaceChildren();
  if(!relay().enabled)return;
  try{
   const result=await relay().request('/emoi/workspace/kitchen/meals?day='+encodeURIComponent(day));
   if(!host.isConnected||turn!==menuRevision)return;
   const chosen=(result.meals||[]).filter(meal=>meal.choice);
   if(!chosen.length)return;
   menu.append(el('h3','','三餐安排'));
   for(const meal of chosen){
    const row=el('div','ep-routine-preview');
    row.append(el('span','',mealLabels[meal.slot]),el('span','',meal.choice.title+(meal.choice.cooked_at?' · 已做完':'')),
     button('打开餐次',()=>u.openApp('ingredient',{day,slot:meal.slot})));
    menu.append(row);
   }
  }catch(error){if(host.isConnected&&turn===menuRevision)menu.append(el('p','ep-space-status',error.message))}
 }
 dayPicker.onchange=()=>{progress.textContent='';paintBriefing();void paintMenu()};
 const paint=()=>{paintBriefing();void paintMenu();return timeline.refresh()};
 paintBriefing();refreshWhileOpen(host,paint,progress);
}

function moods(host,u,{el,button,field,status,refreshWhileOpen}){
 const labels={good:'开心',calm:'平静',tired:'疲惫',blue:'低落',anxious:'紧张',mixed:'说不清'};
 const panel=el('section','ep-space-card'),form=el('form','ep-space-form');
 panel.append(el('h2','','记下心情'));
 const mood=field(form,'此刻的感受',el('select'));mood.required=true;
 mood.append(new Option('选一种感受',''),...Object.entries(labels).map(([id,label])=>new Option(label,id)));
 const date=field(form,'日期',el('input'));date.type='date';date.required=true;date.value=today();
 const note=field(form,'留一句话（可选）',el('textarea'));note.rows=3;note.maxLength=1000;
 const save=el('button','ep-space-action','保存心情');save.type='submit';form.append(save);
 const feedback=status(panel),list=el('section','ep-native-list');panel.append(form);host.append(panel,list);
 function paint(){
  list.replaceChildren();
  const records=window.EmoiApp.workspaceRecords().filter(row=>row.kind==='mood'&&row.scope==='private')
   .sort((a,b)=>b.data.date.localeCompare(a.data.date)||b.created_at.localeCompare(a.created_at));
  for(const row of records.slice(0,100)){
   const occurrence=el('article','ep-space-card');
   occurrence.append(el('h2','',row.title),el('small','',row.data.date),el('p','ep-native-text',row.content));
   occurrence.append(button('移除',async()=>{
    try{if(await window.EmoiApp.deleteWorkspaceRecord(row))paint()}
    catch(error){feedback.textContent=error.message}
   }));
   list.append(occurrence);
  }
  if(!records.length)list.append(el('p','ep-space-status','还没有心情记录。'));
 }
 form.onsubmit=run(save,feedback,async()=>{
  await put({kind:'mood',scope:'private',title:labels[mood.value],content:note.value.trim(),data:{mood:mood.value,date:date.value}});
  mood.value='';note.value='';feedback.textContent='心情已保存。';paint();
 });
 paint();refreshWhileOpen(host,paint,feedback);
}

function memos(host,u,{el,button,field,status,refreshWhileOpen}){
 const app=()=>window.EmoiApp;
 const card=el('section','ep-space-card'), form=el('form','ep-space-form');
 const title=field(form,'标题',el('input'));title.required=true;title.maxLength=160;
 const text=field(form,'备忘',el('textarea'));text.required=true;text.maxLength=6000;text.rows=4;
 const save=el('button','ep-space-action','保存备忘');save.type='submit';
 const reset=button('取消编辑',()=>edit(null));reset.hidden=true;form.append(save,reset);
 const mode=field(card,'显示',el('select'));
 mode.append(new Option('未完成','active'),new Option('已完成','done'),new Option('全部','all'));
 const search=field(card,'搜索备忘',el('input'));search.type='search';search.maxLength=160;
 card.prepend(form);host.append(card);
 const feedback=status(card), list=el('section','ep-native-list');host.append(list);
 let editing=null;
 function edit(row){
  editing=row;title.value=row?.title||'';text.value=row?.content||'';reset.hidden=!row;
  if(row)title.focus();
 }
 async function write(row){
  if(save.disabled)return;
  save.disabled=true;feedback.textContent='';
  try{
   const result=await app().putWorkspaceRecord(row);
   if(editing?.id===result.id)edit(null);
   paint();feedback.textContent='已保存。';return result;
  }catch(error){feedback.textContent=error.message}
  finally{save.disabled=false}
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  if(await write({...editing,kind:'memo',scope:'private',title:title.value.trim(),content:text.value,
   data:{done:!!editing?.data?.done}}))edit(null);
 };
 function paint(){
  list.replaceChildren();
  const query=search.value.trim().toLocaleLowerCase();
  const rows=app().workspaceRecords().filter(row=>row.kind==='memo'&&row.scope==='private'
    &&(mode.value==='all'||!!row.data?.done===(mode.value==='done'))
    &&(row.title+'\n'+row.content).toLocaleLowerCase().includes(query))
   .sort((a,b)=>String(b.updated_at||'').localeCompare(a.updated_at||''));
  if(!rows.length)list.append(el('p','ep-space-status','这里还没有符合的备忘。'));
  for(const row of rows){
   const item=el('article','ep-space-card'), actions=el('div','ep-native-actions');
   item.append(el('h2','',row.title),el('p','ep-native-text',row.content));
   actions.append(button(row.data.done?'恢复未完成':'标为完成',()=>void write({...row,data:{done:!row.data.done}})),
    button('编辑',()=>edit(row)),button('删除',async()=>{
     try{if(await app().deleteWorkspaceRecord(row)){if(editing?.id===row.id)edit(null);paint()}}
     catch(error){feedback.textContent=error.message}
    }));
   item.append(actions);list.append(item);
  }
 }
 search.oninput=mode.onchange=paint;
 paint();refreshWhileOpen(host,paint,feedback);
}
const views={ingredient:kitchen,english_pack:english,date_scene:(host,u,ui,id)=>dates(host,u,ui,false,id),theater:(host,u,ui,id)=>dates(host,u,ui,true,id),routine:routines,family,memo:memos,mood:moods,trip:trips};
window.EmoiHomeActivities={titles,sections,views,routineForDay,reminderStates,mealLabels,tripsForDay,tripStopsOn,tripStopRow,shareInMessage};
})();
