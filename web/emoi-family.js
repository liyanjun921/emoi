(() => {
'use strict';
const zone='Asia/Shanghai';
const localDate=new Intl.DateTimeFormat('sv-SE',{timeZone:zone,dateStyle:'short'});
const localTime=new Intl.DateTimeFormat('zh-CN',{timeZone:zone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
const categories={
 kitchen:['厨房',['meal_chosen','meal_cooked']],reading:['共读与创作',['book_finished','story_published','reading_review']],
 cinema:['观影',['cinema_watched']],trips:['旅行与约会',['trip_complete','trip_memory','date_complete']],
 play:['剧场与冒险',['theater_complete','adventure_complete']],life:['日常',['wish_fulfilled','pet_care','user_event','daily_note']],photos:['家庭相册',['family_album']],
};
const destinations={
 trip_complete:['查看行程','trip',id=>id],cinema_watched:['查看观影记录','cinema',id=>({recordId:id})],
 book_finished:['打开书籍','reading',id=>({bookId:id})],story_published:['打开阅读版','reading',id=>({bookId:id})],
 theater_complete:['回看剧场','theater',id=>id],date_complete:['回看约会','date_scene',id=>id],
 wish_fulfilled:['查看心愿','wish',id=>({recordId:id})],adventure_complete:['回看冒险','tabletop',id=>({gameId:id})],
};
const app=()=>window.EmoiApp;
const relay=()=>window.EmoiRelay;
const today=()=>localDate.format(new Date());
function daysBefore(day,n){
 const date=new Date(day+'T12:00:00Z');date.setUTCDate(date.getUTCDate()-n);return date.toISOString().slice(0,10);
}
function linkTo(u,item,button){
 const id=item.source_id;
 if(item.kind==='meal_chosen'||item.kind==='meal_cooked'){
  const [day,slot]=id.split(':');return button('查看这一餐',()=>u.openApp('ingredient',{day,slot}));
 }
 if(item.kind==='trip_memory'){
  const [tripId,memoryId]=id.split(':');
  return button('查看旅行回忆',()=>u.openApp('trip',{tripId,memoryId}));
 }
 if(item.kind==='reading_review'){
  const [bookId,reviewId]=id.split(':');return button('打开读后感',()=>u.openApp('reading',{bookId,reviewId}));
 }
 if(item.kind==='family_album')return button('打开家庭相册',()=>u.openApp('albums',{family:true}));
 const target=destinations[item.kind];
 if(target)return button(target[0],()=>u.openApp(target[1],target[2](id)));
 return null;
}

function downloadRecap(row,el){
 const url=URL.createObjectURL(new Blob([row.title+'\n\n'+row.content],{type:'text/plain;charset=utf-8'}));
 const link=el('a');link.href=url;link.download=row.title.replace(/[\\/:*?"<>|]/g,'_').slice(0,100)+'.txt';
 document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),3000);
}

function mount(host,u,{el,button,field,status},options={}){
 const panel=el('section','ep-space-card ep-family-timeline');
 const form=el('form','ep-space-form'),shortcuts=el('div','ep-native-actions');
 const start=field(form,'开始日期',el('input')),end=field(form,'结束日期',el('input'));
 start.type=end.type='date';start.required=end.required=true;
 const initialDay=options?.day||today();
 start.value=options?.day||daysBefore(initialDay,29);end.value=initialDay;
 const apply=el('button','ep-space-action','查看动态');apply.type='submit';form.append(apply);
 const filters=el('div','ep-space-form');
 const category=field(filters,'动态类型',el('select')),search=field(filters,'搜索动态',el('input'));search.type='search';
 const visibility=field(filters,'动态归属',el('select'));
 category.append(new Option('全部类型',''),...Object.entries(categories).map(([key,[label]])=>new Option(label,key)));
 const timelineStatus=status(panel),list=el('div','ep-native-list');
 const more=button('查看更多',()=>{cap+=40;paint()});
 const compose=el('form','ep-space-form ep-family-compose');
 const count=el('span','ep-space-status');count.setAttribute('role','status');
 const label=field(compose,'回顾标题',el('input'));label.maxLength=160;
 const note=field(compose,'写一句话（选填）',el('textarea'));note.maxLength=1600;note.rows=2;
 const save=el('button','ep-space-action','存入共享日记');save.type='submit';
 compose.append(count,save,button('清空已选',()=>{if(!saving){picked.clear();paint()}}));
 const saveStatus=status(panel);
 const archive=el('section','ep-space-card ep-family-archive'),shelf=el('div','ep-native-list');
 archive.append(el('h2','','已保存的家庭回顾'),shelf);
 const picked=new Set(),opened=new Set();
 let records=[],range=null,requestId=0,loading=false,saving=false,cap=40,requested=options?.recordId||'',requestedEvent=options?.eventKey||'';

 function preset(first,last){
  if(saving)return;
  start.value=first;end.value=last;applyRange();
 }
 shortcuts.append(button('今天',()=>preset(today(),today())),button('本月',()=>preset(today().slice(0,7)+'-01',today())),
  button('近 30 天',()=>preset(daysBefore(today(),29),today())));
 panel.prepend(el('h2','','生活动态'));
 if(relay()?.enabled){
  const checkin=el('form','ep-space-form');
  const title=field(checkin,'记下此刻',el('input')),detail=field(checkin,'补充（选填）',el('textarea'));
  title.required=true;title.maxLength=80;title.placeholder='例如，刚到家，准备做饭';
  detail.rows=2;detail.maxLength=240;
  const post=el('button','ep-space-action','加入家庭动态');post.type='submit';
  const statusLine=el('small');statusLine.setAttribute('role','status');
  checkin.append(el('small','','属于共享记录。开启家庭动态参考的会话及获授权的生活工具可读取。'),post,statusLine);
  let pending;
  checkin.onsubmit=async event=>{
   event.preventDefault();if(post.disabled||!title.value.trim())return;
   if(!pending||pending.title!==title.value||pending.detail!==detail.value)
    pending={id:crypto.randomUUID(),title:title.value,detail:detail.value};
   post.disabled=title.disabled=detail.disabled=true;
   try{
    await relay().json('/emoi/workspace/family/notes','POST',pending);
    pending=null;checkin.reset();statusLine.textContent='已记入今天的家庭动态。';
    category.value=visibility.value=search.value='';preset(today(),today());
   }catch(error){statusLine.textContent=error.message}
   finally{post.disabled=title.disabled=detail.disabled=false}
  };
  panel.append(checkin);
 }
 panel.append(shortcuts,form,filters,compose,saveStatus,more,list);host.append(panel,archive);

 function renderArchive(){
  shelf.replaceChildren();
  const rows=app().workspaceRecords().filter(row=>row.kind==='journal'&&row.scope==='shared'&&row.data?.family_recap);
  for(const row of rows){
   const recap=row.data.family_recap;
   const detail=el('details','ep-family-saved');
   detail.open=opened.has(row.id)||row.id===requested;
   detail.ontoggle=()=>{if(detail.open)opened.add(row.id);else opened.delete(row.id)};
   const summary=el('summary','',row.title);
   const facts=el('ul'),actions=el('div','ep-native-actions'),shares=el('div','ep-native-actions');
   shares.hidden=true;
   for(const entry of recap.items){
    const line=el('li');
    line.append(el('span','',entry.date+' · '+entry.title));
    const link=linkTo(u,entry,button);if(link)line.append(link);
    facts.append(line);
   }
   actions.append(button('在日记里打开',()=>u.openApp('journal',{recordId:row.id})),
    button('下载 TXT',()=>downloadRecap(row,el)));
   if(relay().enabled){
    actions.append(button('分享到聊天',()=>window.EmoiHomeActivities.shareInMessage(shares,u,'分享「'+row.title+'」',
     {kind:'family_recap',recap_id:row.id,title:row.title},{el,button})));
    const story=button('写成番外',async()=>{
     story.disabled=true;
     try{await window.EmoiSpaces.storyFromActivity('family_recap',row.id)}
     catch(error){saveStatus.textContent=error.message}
     finally{story.disabled=false}
    });
    actions.append(story);
   }
   detail.append(summary,el('small','',recap.start+' 至 '+recap.end+' · '+recap.items.length+' 条'),
    facts,actions,shares);shelf.append(detail);
   if(row.id===requested){
    opened.add(row.id);requested='';
    requestAnimationFrame(()=>{if(detail.isConnected)detail.scrollIntoView({block:'start'})});
   }
  }
  if(!rows.length)shelf.append(el('p','ep-space-status','还没有保存过家庭回顾。'));
 }
 function sync(){
  count.textContent='已选 '+picked.size+' / 16 条';
  save.disabled=!range||!picked.size||loading||saving;
  apply.disabled=saving;
  compose.hidden=!relay().enabled;
 }
 function paint(){
  const previous=visibility.value;
  const scoped=[...new Set(records.map(item=>item.contact_id).filter(Boolean))];
  const names=new Map(u.contacts().map(person=>[person.id,person.name]));
  visibility.replaceChildren(new Option('所有记录',''),new Option('可共享','shared'),
   ...scoped.map(id=>new Option(names.get(id)||'联系人专属',id)));
  visibility.value=[...visibility.options].some(option=>option.value===previous)?previous:'';
  const word=search.value.trim().toLowerCase(),type=categories[category.value]?.[1],owner=visibility.value;
  const shown=records.filter(item=>(!type||type.includes(item.kind))&&
   (!owner||(owner==='shared'?!item.contact_id:item.contact_id===owner))&&
   (item.title+' '+(item.detail||'')+' '+localDate.format(item.timestamp*1000)).toLowerCase().includes(word));
  more.hidden=shown.length<=cap;
  list.replaceChildren();
  if(!shown.length)list.append(el('p','ep-space-status',loading?'正在载入动态…':'没有符合条件的动态。'));
  let lastDay='';
  for(const item of shown.slice(0,cap)){
   const day=localDate.format(item.timestamp*1000);
   if(day!==lastDay){list.append(el('h3','ep-family-day',day));lastDay=day}
   const row=el('article','ep-family-event'),head=el('div','ep-native-actions');
   if(requestedEvent&&item.key===requestedEvent){
    row.classList.add('ep-family-source-focus');requestedEvent='';
    requestAnimationFrame(()=>{if(row.isConnected)row.scrollIntoView({block:'center'})});
   }
   if(relay().enabled&&!item.contact_id){
    const pick=el('label','ep-family-pick'),box=el('input');box.type='checkbox';box.checked=picked.has(item.key);
    box.setAttribute('aria-label','选入回顾 · '+item.title);
    box.onchange=()=>{
     if(saving||loading){box.checked=picked.has(item.key);return}
     if(box.checked&&picked.size===16){box.checked=false;saveStatus.textContent='一份回顾最多选 16 条动态。';return}
     if(box.checked)picked.add(item.key);else picked.delete(item.key);
     saveStatus.textContent='';sync();
    };
    pick.append(box);head.append(pick);
   }
   head.append(el('time','',localTime.format(item.timestamp*1000)),el('strong','',item.title));row.append(head);
   if(item.contact_id)row.append(el('small','',(names.get(item.contact_id)||'联系人')+'专属'));
   if(item.detail)row.append(el('p','ep-native-text',item.detail));
   const link=linkTo(u,item,button);if(link)row.append(link);
   if(item.kind==='daily_note')row.append(button('移除这条动态',async()=>{
    if(!confirm('从家庭动态中移除？已保存的回顾和已发出的聊天消息仍会保留。'))return;
    try{await relay().request('/emoi/workspace/family/notes/'+encodeURIComponent(item.source_id),{method:'DELETE'});await refresh()}
    catch(error){timelineStatus.textContent=error.message}
   }));
   list.append(row);
  }
  sync();
 }
 function offlineItems(first,last){
  return app().workspaceRecords().filter(row=>row.scope==='shared'&&row.kind==='date_scene'&&row.data?.stage==='finished')
   .map(row=>({timestamp:Date.parse(row.updated_at)/1000,title:row.title,source_id:row.id,
    kind:row.data.theater?'theater_complete':'date_complete'}))
   .filter(item=>Number.isFinite(item.timestamp)&&localDate.format(item.timestamp*1000)>=first&&localDate.format(item.timestamp*1000)<=last)
   .sort((a,b)=>b.timestamp-a.timestamp);
 }
 async function refresh(){
  renderArchive();
  const wanted=range||{start:start.value,end:end.value,zone};
  const ticket=++requestId;
  loading=true;timelineStatus.textContent='';sync();
  try{
   const data=relay().enabled?await relay().request('/emoi/workspace/family?'+new URLSearchParams(wanted)):
    {...wanted,items:offlineItems(wanted.start,wanted.end)};
   if(!host.isConnected||ticket!==requestId)return;
   range={start:data.start,end:data.end,zone:data.zone};records=data.items;
   const available=new Set(records.filter(item=>!item.contact_id).map(item=>item.key));
   for(const key of picked)if(!available.has(key))picked.delete(key);
   timelineStatus.textContent=data.start+' 至 '+data.end+' · '+records.length+' 条动态';
   if(requestedEvent){
    const index=records.findIndex(item=>item.key===requestedEvent);
    if(index>=0)cap=Math.max(cap,index+1);
    else{timelineStatus.textContent='这条动态已更新或移除。这里仍可查看当天的其他记录。';requestedEvent=''}
   }
  }catch(error){if(host.isConnected&&ticket===requestId)timelineStatus.textContent=error.message}
  finally{if(ticket===requestId){loading=false;if(host.isConnected)paint()}}
 }
 function applyRange(){
  if(saving)return;
  if(!start.value||!end.value||end.value<start.value){timelineStatus.textContent='请选择有效的起止日期。';return}
  range={start:start.value,end:end.value,zone};cap=40;picked.clear();records=[];saveStatus.textContent='';
  paint();void refresh();
 }
 form.onsubmit=event=>{event.preventDefault();applyRange()};
 category.onchange=visibility.onchange=search.oninput=()=>{cap=40;paint()};
 compose.onsubmit=async event=>{
  event.preventDefault();
  if(saving||loading||!range||!picked.size)return;
  saving=true;sync();saveStatus.textContent='正在保存回顾…';
  try{
   const result=await relay().json('/emoi/workspace/family/recaps','POST',{...range,keys:[...picked],
    title:label.value.trim()||(range.start===range.end?range.start:range.start+' 至 '+range.end)+' 的家庭回顾',note:note.value});
   await app().loadWorkspaceRecords();
   if(!host.isConnected)return;
   picked.clear();note.value='';label.value='';requested=result.item.id;renderArchive();paint();
   saveStatus.textContent=result.created?'已保存到共享日记。':'已打开保存过的回顾。';
  }catch(error){if(host.isConnected)saveStatus.textContent=error.message}
  finally{saving=false;sync()}
 };
 paint();renderArchive();
 return {refresh};
}

window.EmoiFamily={mount};
})();
