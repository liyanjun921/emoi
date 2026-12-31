/* Émoi UI modes · independent original phone shell.
   Float was inspected for high-level UX only; no code/assets are reused.
   A phone-mode contact is a local design-stage profile, never a connected agent.
*/
(()=>{
'use strict';
const MODE_KEY='emoi-ui-mode-v1';
const CONTACTS_KEY='emoi-ui-contacts-v1';
const GROUPS_KEY='emoi-ui-groups-v1';
const phone=document.getElementById('emoiPhone');
if(!phone)return;
const $=(s,r=document)=>r.querySelector(s);
const icoPaths={
 phone:'<path d="M6.8 3.5 9.4 7l-1.8 2.4c1.2 2.6 3.1 4.5 5.7 5.7l2.4-1.8 3.5 2.6c.6.4.7 1.2.4 1.8l-1.1 1.9c-.3.5-.9.8-1.5.7C9.5 19.4 4.1 14 3.2 6.5c-.1-.6.2-1.2.7-1.5l1.1-1.1c.5-.5 1.4-.6 1.8-.4Z"/>',
 camera:'<rect x="3" y="6.5" width="12" height="11" rx="2"/><path d="m15 10 5-3v10l-5-3"/>',
 mute:'<path d="M5 9v6h4l5 4V5L9 9Zm12 1 4 4m0-4-4 4"/>',
 heart:'<path d="M20.8 8.6c0 4.3-8.8 9.6-8.8 9.6S3.2 12.9 3.2 8.6A4.5 4.5 0 0 1 12 7.1a4.5 4.5 0 0 1 8.8 1.5Z"/>',
 apps:'<path d="M4 4h6v6H4zm10 0h6v6h-6zM4 14h6v6H4zm10 0h6v6h-6z"/>',
  compose:'<path d="M12 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-7M10 14l1-4 7-7 3 3-7 7-4 1Z"/>',
  chat:'<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5 9 9 0 0 1-4-.95L3 21l1.95-5a9 9 0 1 1 16.05-4.5Z"/>',
  contacts:'<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  memory:'<path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 3v6h6M7.5 14a5 5 0 0 0 9 2"/><path d="M12 11v4"/>',
  reading:'<path d="M12 6C9 4 5 4 3 5v14c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1Zm0 0v14"/>',
  journal:'<path d="M6 3h12v18H6zM9 7h6M9 11h6M9 15h3"/><path d="M4 7v2M4 12v2"/>',
  calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18m-13 4h3m4 0h2m-9 4h3"/>',
  cinema:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 9h18M8 5l3 4m4-4 3 4M9 13v5l5-2.5z"/>',
  checklist:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m6 10 2 2 3-4m3 2h4m-12 6 2 2 3-4m3 2h4"/>',
  room:'<path d="m3 11 9-8 9 8v10H3zM9 21v-7h6v7"/>',
  settings:'<path d="M12 2.5v3m0 13v3M2.5 12h3m13 0h3m-16-6 2.2 2.2m10.6 10.6 2.2 2.2m0-15-2.2 2.2M8.7 15.3l-2.2 2.2"/><circle cx="12" cy="12" r="4"/>',
  menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
  more:'<circle cx="6" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="18" cy="12" r="1.6"/>',
  photo:'<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.2" cy="8.5" r="1.4"/><path d="m3.5 17 5.4-5 3.4 3.2 3-3 5.2 5.2"/>',
  search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
  back:'<path d="m15 18-6-6 6-6"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  right:'<path d="m9 5 7 7-7 7"/>',
  x:'<path d="M5 5l14 14M19 5 5 19"/>',
  moon:'<path d="M20 16a8 8 0 0 1-12-11A8 8 0 1 0 20 16Z"/>',
  sparkle:'<path d="m12 2 2.7 7.3L22 12l-7.3 2.7L12 22l-2.7-7.3L2 12l7.3-2.7Z"/>',
  bookcase:'<path d="M4 3v18m0-18h4v18H4zm7 2h4v16h-4zm7-2h3v18h-3z"/>',
  connect:'<path d="M8 16 5 19a4 4 0 0 1-6-6l6-6a4 4 0 0 1 6 0m2 1 3-3a4 4 0 0 1 6 6l-6 6a4 4 0 0 1-6 0"/>',
  shield:'<path d="M12 2 4 5v6c0 5 3.2 8.4 8 11 4.8-2.6 8-6 8-11V5z"/><path d="m9 12 2 2 4-4"/>',
  switch:'<rect x="3" y="7" width="18" height="11" rx="5.5"/><circle cx="8.5" cy="12.5" r="3"/>'
};
const icon=name=>'<svg viewBox="0 0 24 24" role="presentation" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'+(icoPaths[name]||icoPaths.more)+'</svg>';
const launcherGlyphs={
 apps:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
 chat:'<path d="M12 3.5c-5.1 0-9.2 3.4-9.2 7.9 0 2.4 1.2 4.5 3.3 5.9l-.7 3.1 3.9-1.8c.9.3 1.8.4 2.7.4 5.1 0 9.2-3.4 9.2-7.6 0-4.5-4.1-7.9-9.2-7.9Z"/>',
 contacts:'<circle cx="12" cy="7.4" r="4"/><path d="M4.1 19.5c0-4 3.4-6.8 7.9-6.8s7.9 2.8 7.9 6.8c0 .8-.5 1.2-1.4 1.2h-13c-.9 0-1.4-.4-1.4-1.2Z"/>',
 reading:'<path d="M2.8 5.4c3.3-1 6.4-.5 8.4 1v13.3c-2.5-1.6-5.4-2-8.4-1.1Zm18.4 0c-3.3-1-6.4-.5-8.4 1v13.3c2.5-1.6 5.4-2 8.4-1.1Z"/>',
 more:'<circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/>',
 room:'<path d="m2 11 9.2-8a1.2 1.2 0 0 1 1.6 0l9.2 8-1.8 2-1.2-1v7.5a1 1 0 0 1-1 1h-3.5v-6h-5v6H6a1 1 0 0 1-1-1V12l-1.2 1Z"/>'
};
function homeIcon(name){
 const glyph=launcherGlyphs[name];
 return glyph?'<svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor">'+glyph+'</svg>':icon(name);
}
const apps=[
 {id:'chat',label:'信息',icon:'chat',tone:'sky'},
 {id:'contacts',label:'通讯录',icon:'contacts',tone:'stone'},
 {id:'memory',label:'记忆',icon:'memory',tone:'lilac'},
 {id:'study',label:'书房',icon:'bookcase',tone:'mint'},
 {id:'world',label:'My World',icon:'activity',tone:'mint'},
 {id:'play',label:'娱乐室',icon:'apps',tone:'lilac'},
 {id:'reading',label:'共读',icon:'reading',tone:'mint'},
 {id:'journal',label:'日记',icon:'journal',tone:'cream'},
 {id:'calendar',label:'日历',icon:'calendar',tone:'rose'},
 {id:'cinema',label:'影院',icon:'cinema',tone:'night'},
 {id:'room',label:'Room',icon:'room',tone:'ocean'},
 {id:'checklist',label:'清单',icon:'checklist',tone:'warm'},
 {id:'image-studio',label:'画图室',icon:'photo',tone:'lilac'},
 {id:'guest-visits',label:'好友串门',icon:'chat',tone:'mint'},
 {id:'qq-groups',label:'QQ 群聊',icon:'chat',tone:'sky'},
 {id:'albums',label:'相册',icon:'photo',tone:'mint'},
 {id:'more',label:'应用',icon:'apps',tone:'silver'},
 {id:'settings',label:'设置',icon:'settings',tone:'blue'}
];
const dockIds=['chat','room','calendar','settings'];
function safeRead(key){
 try{const value=JSON.parse(localStorage.getItem(key));return Array.isArray(value)?value:[];}catch{return [];}
}
let contacts=safeRead(CONTACTS_KEY).filter(x=>x&&typeof x.id==='string'&&typeof x.name==='string');
let groups=safeRead(GROUPS_KEY).filter(x=>x&&typeof x.id==='string'&&typeof x.name==='string');
const remote={direct:new Map(),latest:new Map()};
const builtinModelRoutes=[
 ['', '不绑定'],['chatgpt-plan','GPT Work 订阅直连'],
 ['claude-code','Claude Code 直连'],['default','默认 API 模型（原有）'],['gpt','GPT（原有房间）'],['claude','Claude API（原有房间）']
];
let modelConnections=new Map();
function modelRouteLabel(route){
 return modelConnections.get(route)?.name||builtinModelRoutes.find(([id])=>id===route)?.[1]||'连接不可用';
}
window.addEventListener('emoi-model-connections',event=>{
 modelConnections=new Map(event.detail.map(connection=>[connection.id,connection]));
 if(contactDialog?.open)paintContactRoutes(contactDialog.querySelector('[name="model_route"]'));
 if(screen==='contacts')openContacts();
 if(screen==='contact-detail')openContactDetail(detail);
});

async function remoteSaveContact(person,isNew,profile=person.pendingProfile){
 if(!window.EmoiRelay?.enabled)return;
 const path=isNew?'/emoi/v2/contacts':'/emoi/v2/contacts/'+encodeURIComponent(person.id);
 const payload={id:person.id,name:person.name,notes:person.notes||'',model_route:person.model_route||'',profile};
 const data=await window.EmoiRelay.json(path,isNew?'POST':'PATCH',payload);
 if(data.contact)Object.assign(person,{memory_namespace:data.contact.memory_namespace,desire_namespace:data.contact.desire_namespace,profile:data.contact.profile});
 if(data.conversation_id)remote.direct.set(person.id,data.conversation_id);
}
async function remoteSaveGroup(group,isNew,profile){
 if(!window.EmoiRelay?.enabled)return;
 try{
   const path=isNew?'/emoi/v2/conversations':'/emoi/v2/conversations/'+encodeURIComponent(group.id);
   const result=await window.EmoiRelay.json(path,isNew?'POST':'PATCH',{id:group.id,title:group.name,kind:'group',members:group.members,profile});
   group.profile=result.conversation.profile;
   group.remote=true;return true;
 }catch(e){console.warn('Émoi 群聊同步未完成：',e.message);return false}
}
let syncingRegistry=false;
async function syncRemote({render=true}={}){
 if(!window.EmoiRelay?.enabled||syncingRegistry)return;
 syncingRegistry=true;
 try{
  const [people,rooms]=await Promise.all([
    window.EmoiRelay.request('/emoi/v2/contacts'),window.EmoiRelay.request('/emoi/v2/conversations')
  ]);
  const onServer=new Map((people.contacts||[]).map(x=>[x.id,x]));
  const pushed=new Set();
  // Keep any local work, including unsynced files. Never replace by name.
  for(const c of contacts){
   if(!onServer.has(c.id)||c.pendingSync){
    try{await remoteSaveContact(c,!onServer.has(c.id));c.pendingSync=false;delete c.pendingProfile;pushed.add(c.id)}
    catch(error){console.warn('Émoi 联系人同步未完成：',error.message)}
   }
  }
  for(const item of (people.contacts||[])){
   const local=contacts.find(c=>c.id===item.id);
   const profile={id:item.id,name:item.name,notes:item.notes||'',model_route:item.model_route||'',memory_namespace:item.memory_namespace,desire_namespace:item.desire_namespace,profile:item.profile};
   if(!local)contacts.push(profile);
   else if(!local.pendingSync&&!pushed.has(local.id))Object.assign(local,{
    model_route:profile.model_route,memory_namespace:profile.memory_namespace,desire_namespace:profile.desire_namespace,profile:profile.profile
   });
  }
  save(CONTACTS_KEY,contacts,false);
  for(const conv of rooms.conversations||[]){
    if(conv.latest)remote.latest.set(conv.id,conv.latest);
    if(conv.kind==='direct')for(const id of conv.members||[])remote.direct.set(id,conv.id);
    if(conv.kind==='group'){
     const local=groups.find(g=>g.id===conv.id);
     if(local)Object.assign(local,{name:conv.title,members:conv.members||[],profile:conv.profile,remote:true});
     else groups.push({id:conv.id,name:conv.title,members:conv.members||[],profile:conv.profile,remote:true});
    }
  }
  for(const g of groups){
   if((rooms.conversations||[]).some(c=>c.id===g.id))continue;
   const profile=Object.fromEntries(['group_idle_minutes','ob_server','group_reply_mode','group_priority_contact','group_rounds','group_whisper','group_pat','group_ob_manual','group_ob_read_members']
    .filter(key=>Object.hasOwn(g.profile||{},key)).map(key=>[key,g.profile[key]]));
   await remoteSaveGroup(g,true,profile);
  }
  save(GROUPS_KEY,groups,false);
  if(render&&screen==='home')phone.querySelector('.ep-fast')?.refresh();
  if(render&&screen==='messages')openMessages();
  if(render&&screen==='contacts')openContacts();
 }catch(e){console.warn('Émoi v2 名册尚未同步：',e.message)}
 finally{syncingRegistry=false}
}
let mode=(()=>{try{return localStorage.getItem(MODE_KEY)==='art'?'art':'phone'}catch{return 'phone'}})();
let screen='home';
let detail=null;
function save(key,data,notify=true){try{localStorage.setItem(key,JSON.stringify(data));return true}catch{if(notify)alert('本机存储空间不足，请清理浏览器空间后重试。');return false}}
function create(tag,className,text){
 const el=document.createElement(tag);if(className)el.className=className;if(text!==undefined)el.textContent=text;return el;
}
function actionButton(label,iconName,callback,className='ep-round'){
 const b=create('button',className);b.type='button';b.setAttribute('aria-label',label);b.innerHTML=icon(iconName);b.addEventListener('click',callback);return b;
}
function timeText(){return new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false})}
function updateClock(){
 const now=new Date();
 for(const n of document.querySelectorAll('[data-ep-clock]'))n.textContent=timeText();
 for(const n of document.querySelectorAll('[data-ep-date]'))n.textContent=now.toLocaleDateString('zh-CN',{month:'long',year:'numeric'});
 for(const n of document.querySelectorAll('[data-ep-day]'))n.textContent=now.getDate();
 for(const n of document.querySelectorAll('[data-ep-weekday]'))n.textContent=now.toLocaleDateString('zh-CN',{weekday:'long'});
}
function syncHomeViewport(){
 document.documentElement.toggleAttribute('data-emoi-phone',mode==='phone');
 document.documentElement.toggleAttribute('data-emoi-home',mode==='phone'&&screen==='home');
}
function setMode(next){
 if(next!=='phone'&&next!=='art')return;
 const first=!document.body.dataset.uiMode;
 mode=next;document.body.dataset.uiMode=next;syncHomeViewport();
 try{localStorage.setItem(MODE_KEY,next)}catch{}
 if(first||screen==='home')openHome();
 else if(screen==='settings')openSettings();
 else if(screen==='calendar'&&mode==='phone')openHome();
 else if(screen==='moments')void window.EmoiWallpapers?.activate('page:moments');
 document.querySelector('#emoiStartup').hidden=true;
}
function setScreen(next){
 if(next!=='home'){homeEditing=false;homeSelection=null}
 screen=next;
 document.body.dataset.phoneScreen=next;syncHomeViewport();
 phone.hidden=next==='legacy';
 const app=document.getElementById('app');
 app.inert=next!=='legacy';
 if(app.inert)app.setAttribute('aria-hidden','true');else app.removeAttribute('aria-hidden');
 if(next==='message-settings')window.EmoiWallpapers?.activate('page:messages');
 else if(next==='home')window.EmoiWallpapers?.activate('page:home');
 else if(next!=='imessage'&&next!=='legacy')window.EmoiWallpapers?.activate('page:'+next.replace(/-detail$/, ''));
 updateClock();
}
function header(title,onBack){
 const el=create('header','ep-page-header');
 el.append(actionButton('返回', 'back',onBack,'ep-header-button'));
 el.append(create('strong','',title));
 el.append(create('span','ep-header-spacer'));
 return el;
}
function view(){const v=$('#emoiPhoneView');v.replaceChildren();return v}
const HOME_LAYOUT_KEY='emoi-home-layout-v1';
const homeWidgets={
 calendar:{label:'日历', icon:'calendar', markup:'<span class="ep-widget-month" data-ep-date></span><strong class="ep-widget-day" data-ep-day></strong><span data-ep-weekday></span>'},
 reading:{label:'共读', icon:'reading', markup:'<strong>书房</strong><span>继续共读</span>'},
 room:{label:'Room', icon:'room', markup:'<strong>自主空间</strong><span>打开 Room</span>'}
};
const widgetId=id=>'widget:'+id;
const homeApps=apps.filter(app=>!['settings','contacts','checklist'].includes(app.id));
const initialHomeLayout=[
 {id:widgetId('calendar'),wide:false},{id:widgetId('reading'),wide:false},
 ...homeApps.map(({id})=>({id,wide:false}))
];
let homeLayout=readHomeLayout();
let homeEditing=false, homeSelection=null;



function readHomeLayout(){
 try{
  const stored=JSON.parse(localStorage.getItem(HOME_LAYOUT_KEY));
  if(!Array.isArray(stored))return initialHomeLayout.slice();
  const allowed=new Set([...homeApps.map(({id})=>id),...Object.keys(homeWidgets).map(widgetId)]);
  const items=[];
  for(const item of stored){
   if(!allowed.delete(item?.id))continue;
   items.push({id:item.id,wide:item.wide===true && item.id.startsWith('widget:')});
  }
  for(const {id} of homeApps)if(allowed.has(id))items.push({id,wide:false});
  return items;
 }catch{return initialHomeLayout.slice()}
}

function homeTextButton(label,handler){
 const button=create('button','ep-home-control',label);
 button.type='button';button.onclick=handler;
 return button;
}

function editHome(enabled,selection=null){
 homeEditing=enabled;homeSelection=selection;
 openHome();
 (selection?phone.querySelector('[data-home-id="'+selection+'"]'):null)?.focus({preventScroll:true});
}

function commitHomeLayout(items,selection){
 if(!save(HOME_LAYOUT_KEY,items))return;
 homeLayout=items;
 editHome(true,selection);
}

function moveHomeItem(id,index){
 const items=homeLayout.slice();
 const current=items.findIndex(item=>item.id===id);
 if(current<0||current===index||index<0||index>=items.length)return;
 const [item]=items.splice(current,1);
 items.splice(index,0,item);
 commitHomeLayout(items,id);
}

function openWidgetPicker(){
 const picker=create('dialog','ep-home-picker');
 picker.setAttribute('aria-label','添加小组件');
 picker.append(create('h2','','添加小组件'));
 for(const [id,{label}] of Object.entries(homeWidgets)){
  const button=homeTextButton(label,()=>{
   const key=widgetId(id);
   picker.close();
   commitHomeLayout([{id:key,wide:false},...homeLayout],key);
  });
  button.disabled=homeLayout.some(item=>item.id===widgetId(id));
  picker.append(button);
 }
 picker.append(homeTextButton('关闭',()=>picker.close()));
 picker.addEventListener('close',()=>picker.remove(),{once:true});
 document.body.append(picker);picker.showModal();
}

function bindHomeGesture(button,id){
 let press,ignoreClick=false;
 const clear=()=>{if(press)clearTimeout(press.timer);press=null};
 button.addEventListener('pointerdown',event=>{
  if(!event.isPrimary||event.button!==0)return;
  ignoreClick=false;
  press={x:event.clientX,y:event.clientY,id:event.pointerId,dragging:false};
  if(!homeEditing)press.timer=setTimeout(()=>{
   clear();editHome(true,id);
  },500);
  else button.setPointerCapture(event.pointerId);
 });
 button.addEventListener('pointermove',event=>{
  if(!press||press.id!==event.pointerId||Math.hypot(event.clientX-press.x,event.clientY-press.y)<9&&!press.dragging)return;
  if(!homeEditing){clear();return}
  press.dragging=true;
  button.classList.add('ep-home-dragging');
  const target=document.elementFromPoint(event.clientX,event.clientY)?.closest('[data-home-id]');
  const grid=button.parentElement;
  grid.querySelector('.ep-home-drop')?.classList.remove('ep-home-drop');
  press.target=target?.parentElement===grid&&target!==button?target:null;
  press.target?.classList.add('ep-home-drop');
 });
 function finish(event){
  if(!press||press.id!==event.pointerId)return;
  const {dragging,target}=press;
  clear();
  button.classList.remove('ep-home-dragging');
  target?.classList.remove('ep-home-drop');
  if(!dragging)return;
  ignoreClick=true;
  if(event.type==='pointerup'&&target)moveHomeItem(id,homeLayout.findIndex(item=>item.id===target.dataset.homeId));
 }
 button.addEventListener('pointerup',finish);
 button.addEventListener('pointercancel',finish);
 button.addEventListener('lostpointercapture',finish);
 button.addEventListener('pointerleave',()=>{if(!homeEditing)clear()});
 button.addEventListener('contextmenu',event=>event.preventDefault());
 button.addEventListener('click',event=>{
  if(ignoreClick&&event.detail){ignoreClick=false;return}
  if(homeEditing)editHome(true,id);
  else openApp(id.replace(/^widget:/,''));
 });
}

function chatShortcuts(root){
 const bar=create('nav','ep-fast');bar.setAttribute('aria-label','快速进入');
 const recent=()=>{
  const options=[...contacts.map(c=>['contact',c,remote.direct.get(c.id)||c.conversation_id]),...groups.map(g=>['group',g,g.id])];
  let last;try{last=JSON.parse(localStorage.getItem('ep-last-thread'))}catch{}
  const saved=options.find(([kind,item])=>last?.kind===kind&&item.id===last.id);
  if(saved)return saved;
  const stamp=([kind,item,key])=>Math.max(...[remote.latest.get(key),window.EmoiMessageApp?.latest(kind,item.id)].map(m=>Date.parse(m?.created_at)||0));
  return options.sort((a,b)=>stamp(b)-stamp(a))[0];
 };
 function render(){
  const current=recent();
  const next=create('button','ep-resume');next.type='button';
  next.innerHTML=icon('chat');next.append(create('span','',current?'和'+current[1].name+'聊天':'打开聊天'));
  next.onclick=()=>{const r=recent();if(!r)return openMessages();r[0]==='contact'?openContactConversation(r[1].id):openGroupConversation(r[1].id)};
  bar.replaceChildren(next);
  for(const [text,fn] of [['会话',openMessages],['朋友圈',()=>openMoments()],['原版应用',()=>window.EmoiAionsHome.directory()]]){
   const b=create('button','',text);b.type='button';b.onclick=fn;bar.append(b);
  }
 }
 bar.refresh=render;render();root.append(bar);
}
function rememberThread(kind,id){try{localStorage.setItem('ep-last-thread',JSON.stringify({kind,id}))}catch{}}
function openHome(){
 setScreen('home');
 if(mode==='art'){
  const root=view(),u=spaceActions();window.EmoiSpaces.home(root,u);window.EmoiArtPages.finishHome(root,u);const panel=root.querySelector('.ep-art-home-scroll');chatShortcuts(panel);panel.querySelector('.ep-art-home-top').after(panel.lastChild);return;
 }
 const previousScroll=phone.querySelector('.ep-home-scroll')?.scrollTop||0;
 const root=view();root.className='ep-view ep-home';
 root.toggleAttribute('data-home-editing',homeEditing);
 const top=create('header','ep-home-top');
 const clock=create('time','ep-desktop-clock');clock.setAttribute('data-ep-clock','');
 const actions=create('div','ep-home-actions');
 const wallpaper=actionButton('更换桌面壁纸','photo',()=>window.EmoiWallpapers?.open(),'ep-home-control ep-home-square');
 wallpaper.setAttribute('data-ep-optics','');
 const inkKey='emoi-home-ink-v1';
 let blackInk=false;
 try{blackInk=localStorage.getItem(inkKey)==='black'}catch{}
 const ink=homeTextButton('',()=>{
  blackInk=!blackInk;
  try{localStorage.setItem(inkKey,blackInk?'black':'white')}catch{}
  updateInkControl();
 });
 function updateInkControl(){
  root.dataset.homeInk=blackInk?'black':'white';
  ink.setAttribute('aria-label',blackInk?'切换首页白字':'切换首页黑字');
  ink.setAttribute('aria-pressed',String(blackInk));
 }
 ink.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8" /></svg>';
 updateInkControl();
 ink.classList.add('ep-home-ink-toggle','ep-home-square');
 ink.setAttribute('data-ep-optics','');
 actions.append(wallpaper,ink);
 if(homeEditing)actions.append(homeTextButton('添加小组件',openWidgetPicker));
 const edit=homeTextButton(homeEditing?'完成':'编辑',()=>{
  editHome(!homeEditing);
  phone.querySelector('.ep-home-edit').focus({preventScroll:true});
 });
 edit.classList.add('ep-home-edit');edit.setAttribute('aria-pressed',String(homeEditing));
 actions.append(edit);top.append(clock,actions);root.append(top);
 if(homeEditing){
  const bar=create('div','ep-home-editbar');
  const index=homeLayout.findIndex(item=>item.id===homeSelection);
  if(index<0)bar.append(create('span','','拖动图标或小组件，也可点选后移动'));
  else{
   const selected=homeLayout[index];
   const widget=homeWidgets[selected.id.split(':')[1]];
   for(const [label,offset] of [['前移',-1],['后移',1]]){
    const control=homeTextButton(label,()=>moveHomeItem(selected.id,index+offset));
    control.disabled=!homeLayout[index+offset];bar.append(control);
   }
   if(widget){
    bar.append(homeTextButton(selected.wide?'缩小':'放大',()=>commitHomeLayout(
     homeLayout.map(item=>item===selected?{...item,wide:!item.wide}:item),selected.id)));
    bar.append(homeTextButton('移除',()=>commitHomeLayout(homeLayout.filter(item=>item!==selected),null)));
   }
  }
  root.append(bar);
 }
 const scroll=create('div','ep-home-scroll');
 const grid=create('div','ep-home-grid');
 for(const {id,wide} of homeLayout){
  const widget=homeWidgets[id.split(':')[1]];
  const button=create('button',widget?'ep-home-widget':'ep-app');
  button.type='button';button.dataset.homeId=id;
  if(homeEditing)button.setAttribute('aria-pressed',String(homeSelection===id));
  if(widget){
   button.dataset.widget=id.split(':')[1];
   button.toggleAttribute('data-wide',wide);
   button.setAttribute('data-ep-optics','');
   button.setAttribute('aria-label',id===widgetId('reading')?'打开共读书房':'打开'+widget.label);
   button.innerHTML='<span class="ep-widget-copy">'+widget.markup+'</span><span class="ep-widget-glyph">'+icon(widget.icon)+'</span>';
  }else{
   const app=homeApps.find(item=>item.id===id);
   button.dataset.epApp=id;
   const lens=create('span','ep-app-icon');lens.setAttribute('data-ep-optics','');lens.innerHTML=homeIcon(app.icon);
   button.append(lens,create('span','ep-app-label',app.label));
  }
  bindHomeGesture(button,id);grid.append(button);
 }
 scroll.append(window.EmoiSpaces.moodButton(spaceActions()),grid);root.append(scroll);
 scroll.scrollTop=previousScroll;
 const bottom=create('div','ep-home-bottom');
 const dock=create('nav','ep-dock');dock.setAttribute('aria-label','常用应用');
 for(const id of dockIds){
  const app=apps.find(item=>item.id===id);
  const button=actionButton(app.label,app.icon,()=>openApp(id),'ep-dock-app');
  button.innerHTML='<span class="ep-dock-icon" data-ep-optics>'+homeIcon(app.icon)+'</span>';
  dock.append(button);
 }
 dock.setAttribute('data-ep-optics','');
 chatShortcuts(bottom);bottom.append(dock);root.append(bottom);
 updateClock();
}
function listItem(id,title,subtitle,iconName,handler){
 const b=create('button','ep-list-row');b.type='button';b.dataset.entry=id;
 const ava=create('span','ep-list-avatar');ava.innerHTML=icon(iconName);const person=contacts.find(p=>p.id===id);if(person)queueMicrotask(()=>window.EmoiAvatars?.paint(ava,id,person.profile?.avatar));
 const content=create('span','ep-list-copy');content.append(create('strong','',title),create('small','',subtitle));
 b.append(ava,content);const arrow=create('span','ep-row-chevron');arrow.innerHTML=icon('right');b.append(arrow);b.addEventListener('click',handler);return b;
}
function messageNavigation(active){
 const nav=create('nav','ep-message-nav');nav.setAttribute('aria-label','信息导航');
 for(const [id,label,glyph,action] of [
  ['messages','信息','chat',openMessages],['contacts','联系人','contacts',openContacts],
  ['moments','朋友圈','photo',openMoments],['settings','设置','settings',openMessageSettings]
 ]){
  const tab=actionButton(label,glyph,action,'ep-message-tab'+(id==='settings'&&active!=='settings'?' ep-message-settings-tab':''));
  tab.append(create('span','',label));if(id==='messages')tab.append(create('span','ep-art-label','Message'));if(active===id)tab.setAttribute('aria-current','page');
  nav.append(tab);
 }
 return nav;
}
function openMessageSettings(){
 setScreen('message-settings');
 const root=view();root.className='ep-view ep-messages';
 const top=create('header','ep-messages-top');
 top.append(actionButton('返回桌面','back',openHome,'ep-messages-action'));
 const list=create('div','ep-messages-list ep-message-settings');
 list.append(create('h1','','信息设置'));
 const makeButton=(label,handler)=>{
  const button=create('button','ep-action-primary',label);button.type='button';button.onclick=handler;return button;
 };
 const section=(label,parent)=>{
  const panel=create('section','ep-message-settings-panel');
  panel.append(create('h2','',label));parent.append(panel);return panel;
 };
 const appearance=section('外观与气泡',list);
 appearance.append(makeButton('聊天美化与气泡样式',()=>openBeauty(openMessageSettings)),
   makeButton('表情包管理与 AI 同步',()=>window.EmoiMessageApp.manageStickers()));
 const notifications=section('通知',list);
 const notice=create('p','ep-thread-empty');notice.setAttribute('role','status');
 notifications.append(makeButton('开启此设备的推送',async()=>{
  try{await window.EmoiRelay.notify();notice.textContent='已订阅此设备的通知'}catch(e){notice.textContent=e.message}
 }),makeButton('发送测试通知',async()=>{
  try{
   const result=await window.EmoiRelay.json('/app/push_test','POST',{});
   notice.textContent=result.skipped==='not_configured'?'服务器尚未配置推送密钥':result.sent
    ?'推送服务已接收，请检查设备通知':'没有可用的推送订阅，请先在此设备开启通知';
  }catch(e){notice.textContent=e.message}
 }),notice);
 const enter=create('input');enter.type='checkbox';enter.checked=localStorage.getItem('emoi-message-enter')!=='off';
 enter.onchange=()=>localStorage.setItem('emoi-message-enter',enter.checked?'on':'off');
 const enterRow=create('label','ep-message-rule-check','回车发送');enterRow.prepend(enter);appearance.append(enterRow);
 const replyDelay=create('input');replyDelay.type='checkbox';replyDelay.checked=localStorage.getItem('emoi-message-reply-delay')!=='off';
 replyDelay.onchange=()=>localStorage.setItem('emoi-message-reply-delay',replyDelay.checked?'on':'off');
 const replyDelayRow=create('label','ep-message-rule-check','收起键盘后回复（电脑停输 5 秒）');replyDelayRow.prepend(replyDelay);appearance.append(replyDelayRow);
 const panel=section('角色主动联系',list);
 const status=create('p','ep-thread-empty');status.setAttribute('role','status');
 const picker=create('select');picker.setAttribute('aria-label','选择联系人');
 const placeholder=create('option','','选择联系人…');placeholder.value='';picker.append(placeholder);
 const editor=create('form');editor.hidden=true;
 panel.append(picker,status,editor);
 root.append(top,list,messageNavigation('settings'));
 const relay=window.EmoiRelay;
 if(!relay?.enabled){picker.disabled=true;status.textContent='连接私人服务器后可管理角色的定时消息和朋友圈。';return}
 function paintOptions(){
  picker.replaceChildren(placeholder);
  for(const person of contacts.filter(item=>remote.direct.has(item.id))){
   const option=create('option','',person.name);option.value=person.id;picker.append(option);
  }
  if(picker.options.length===1)status.textContent='先添加一个联系人，再设置主动联系规则。';
 }
 paintOptions();void syncRemote().then(()=>{if(picker.isConnected&&!picker.value)paintOptions()});
 const groups=[
  ['离线推送与定时消息',[
   ['idle','长时间没消息时主动联系','checkbox'],['idle_minutes','沉默分钟数','number',1,1440],
   ['checkin','允许主动问候近况','checkbox'],['calls','允许主动发起语音和视频来电','checkbox'],
   ['push','此角色的主动消息和来电发推送','checkbox'],['quiet','启用安静时段','checkbox'],
   ['quiet_start','开始','time'],['quiet_end','结束','time'],['zone','时区','text']]],
  ['追发规则与延迟控制',[
   ['followup','按角色焦虑值追发','checkbox'],['threshold','最低焦虑值（%）','number',0,100],
   ['min_wait','最短等待（秒）','number',15,3600],['max_wait','最长等待（秒）','number',15,3600]]],
  ['朋友圈',[
   ['moments','允许角色自动发帖','checkbox'],['moment_photo','角色发帖配图','photo-mode'],['min_hours','最短发帖间隔（小时）','number',1,168],
   ['max_hours','最长发帖间隔（小时）','number',1,168],
   ['reactions','允许角色点赞和评论我的动态','checkbox'],
   ['like_chance','点赞概率（%）','number',0,100],['comment_chance','评论概率（%）','number',0,100],
   ['comment_delay','互动延迟（秒）','number',0,3600],['comment_interval','后续互动间隔（秒）','number',0,3600]]]
 ];
 let load=0;
 picker.onchange=async()=>{
  const version=++load;
  editor.hidden=true;editor.replaceChildren();status.textContent='';
  if(!picker.value)return;
  const path='/emoi/v2/contacts/'+encodeURIComponent(picker.value)+'/message-rules';
  try{
   const {settings,count,next_moment}=await relay.request(path);
   if(version!==load||!editor.isConnected)return;
   const scheduled=next_moment?' · 下次发帖 '+new Date(next_moment*1000).toLocaleString('zh-CN'):'';
   status.textContent='本轮主动联系 '+count+'/3'+scheduled+
    ' · 自主来电'+(settings.calls?'已允许':'未开启')+'；定时主动联系可单独开启。';
   const fields={};
   for(const [title,items] of groups){
    const group=create('fieldset');group.append(create('legend','',title));editor.append(group);
    for(const [key,label,type,min,max] of items){
     const row=create('label',type==='checkbox'?'ep-message-rule-check':'',label);
     const input=create(type==='photo-mode'?'select':'input');
     if(type==='photo-mode'){
      for(const [value,label] of [['auto','角色自己决定'],['text','只发文字'],['image','每条配图']]){
       const option=create('option','',label);option.value=value;input.append(option);
      }
     }else input.type=type;
     input.required=type!=='checkbox';
     if(type==='checkbox'){input.checked=settings[key];row.prepend(input)}
     else{
      input.value=settings[key];if(min!==undefined){input.min=min;input.max=max}
      if(type==='text')input.autocapitalize='off';
      row.append(input);
     }
     fields[key]=input;group.append(row);
    }
   }
   const actions=create('div','ep-message-settings-actions');
   const saveButton=create('button','ep-action-primary','保存规则');saveButton.type='submit';
   actions.append(saveButton);
   for(const [kind,label] of [['voice','测试语音来电'],['video','测试视频来电'],['moment','让角色立即发帖']]){
    const run=makeButton(label,async()=>{
     run.disabled=true;status.textContent='正在处理…';
     try{
      await relay.request(path+'/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode:kind,...(kind==='moment'?{photo:fields.moment_photo.value}:{})}),timeout:kind==='moment'?180000:15000});
      if(version===load)status.textContent=kind==='moment'?'已发到朋友圈':'来电已发出';
      if(kind!=='moment')void checkIncomingCalls();
     }catch(e){if(version===load)status.textContent=e.message}
     finally{run.disabled=false}
    });
    actions.append(run);
   }
   editor.onsubmit=async event=>{
    event.preventDefault();saveButton.disabled=true;
    const values=Object.fromEntries(Object.entries(fields).map(([name,input])=>[
     name,input.type==='checkbox'?input.checked:input.type==='number'?input.valueAsNumber:input.value.trim()
    ]));
    try{await relay.json(path,'PUT',values);if(version===load)status.textContent='已保存到服务器'}
    catch(e){if(version===load)status.textContent=e.message}
    finally{saveButton.disabled=false}
   };
   editor.append(actions);editor.hidden=false;
  }catch(e){if(version===load)status.textContent=e.message}
 };
}
const MOMENTS_KEY='emoi-moments-v1';
function openMoments(initialPhotos){
 setScreen('moments');const root=view();root.className='ep-view ep-messages ep-moments';
 const top=create('header','ep-messages-top');
 const list=create('div','ep-messages-list');
 const feed=create('section','ep-moments-feed');
 const searchForm=create('form','ep-moment-tools');
 const queryInput=create('input');queryInput.type='search';queryInput.maxLength=180;
 queryInput.placeholder='搜索动态正文或作者';queryInput.setAttribute('aria-label','搜索朋友圈');
 const searchButton=create('button','ep-moment-feedback-button','搜索');searchButton.type='submit';
 searchForm.append(queryInput,searchButton);
 const more=create('button','ep-moment-feedback-button','查看更早动态');more.type='button';more.hidden=true;
 let query='',older=null,loadedMore=false,loadTicket=0;
 window.EmoiAionsHome?.mount(list,'moments');
 const connected=Boolean(window.EmoiRelay?.enabled);
 const status=create('p','ep-thread-empty',connected?'正在读取动态…':'动态保存在当前设备');
 status.setAttribute('role','status');
 const form=create('form','ep-moment-form');form.hidden=true;
 const text=create('textarea');text.placeholder='说点什么…';text.maxLength=1000;
 text.setAttribute('aria-label','朋友圈正文');
 const publish=create('button','ep-action-primary','发布');publish.type='submit';
 const photo=create('input');photo.type='file';photo.multiple=true;photo.accept='image/jpeg,image/png,image/webp,image/gif,image/avif';photo.hidden=true;
 const mediaPreview=create('div','ep-moment-preview');mediaPreview.hidden=true;
 const removePhoto=actionButton('移除配图','x',()=>setPhoto(),'ep-moment-photo-remove');
 const albumPreview=create('div','ep-moment-album-grid');albumPreview.hidden=true;
 mediaPreview.append(albumPreview,removePhoto);
 const tools=create('div','ep-moment-tools');
 const addPhoto=actionButton('添加配图','photo',()=>photo.click(),'ep-moment-photo-add');
 addPhoto.append(create('span','','添加配图'));
 const addAlbum=actionButton('从相册选图','photo',async()=>{
  const picked=await window.EmoiAlbums.choose({selected:albumPhotos});
  if(form.isConnected&&picked.length){setAlbum(picked);status.textContent=''}
 },'ep-moment-photo-add');
 addAlbum.append(create('span','','从相册选图'));addAlbum.hidden=!connected;
 tools.append(addPhoto,addAlbum,publish);
 const audience=audiencePicker(null,()=>{pendingId=null});
 audience.node.hidden=!connected;
 form.append(text,photo,mediaPreview,audience.node,tools);
 const toggle=actionButton('发朋友圈','compose',()=>{
  form.hidden=!form.hidden;toggle.setAttribute('aria-expanded',String(!form.hidden));
  if(!form.hidden)text.focus();
 },'ep-messages-action');toggle.setAttribute('aria-expanded','false');
 top.append(actionButton('返回桌面','back',openHome,'ep-messages-action'),create('strong','ep-art-only ep-message-title','朋友圈'),toggle);
 let posts=safeRead(MOMENTS_KEY), pendingId=null, localPhotos=[];
 const previewURLs=new Set();
 let albumPhotos=[];
 let publishing=false,changingFeedback=0;
 const localImageURLs=new Set();
 const cleanup=new MutationObserver(()=>{
  if(form.isConnected)return;
  cleanup.disconnect();for(const url of previewURLs)URL.revokeObjectURL(url);
  for(const url of localImageURLs)URL.revokeObjectURL(url);
 });
 cleanup.observe(root,{childList:true});
 function audiencePicker(current,onChange){
  const node=create('details','ep-moment-visibility');
  node.append(create('summary','','可见范围'));
  const label=create('label','','允许哪些联系人看见及互动');
  const reader=create('select');reader.setAttribute('aria-label','允许哪些联系人看见及互动');reader.append(new Option('全部联系人','all'),new Option('仅选定联系人','select'),new Option('仅自己','owner'));
  reader.value=current===null?'all':current.length?'select':'owner';
  label.append(reader);node.append(label);
  const members=create('div','ep-member-list');node.append(members);
  const items=new Map();
  function paint(){
   for(const person of contacts){
    if(items.has(person.id))continue;
    const control=create('input');control.type='checkbox';control.value=person.id;
    control.checked=Boolean(current?.includes(person.id));
    const row=create('label','ep-member');row.append(control,person.name);members.append(row);
    control.onchange=onChange;items.set(person.id,control);
   }
   members.hidden=reader.value!=='select';
  }
  node.addEventListener('toggle',paint);
  reader.onchange=()=>{paint();onChange()};
  paint();
  return {node,value:()=>reader.value==='all'?null:reader.value==='owner'?[]:
   [...items.values()].filter(item=>item.checked).map(item=>item.value),valid:()=>reader.value!=='select'||[...items.values()].some(item=>item.checked)};
 }
 function updatePublish(){publish.disabled=publishing||(!text.value.trim()&&!localPhotos.length&&!albumPhotos.length)}
 function setPhoto(files=[]){
  for(const url of previewURLs)URL.revokeObjectURL(url);previewURLs.clear();
  localPhotos=files.map(file=>({file}));albumPhotos=[];pendingId=null;
  albumPreview.replaceChildren();
  for(const {file} of localPhotos){
   const image=create('img');image.alt='配图预览';
   const url=URL.createObjectURL(file);previewURLs.add(url);image.src=url;albumPreview.append(image);
  }
  albumPreview.hidden=!files.length;mediaPreview.hidden=!files.length;updatePublish();
 }
 function setAlbum(photos){
  setPhoto();albumPhotos=photos;
  albumPreview.hidden=false;mediaPreview.hidden=false;
  for(const photo of photos){
   const image=create('img');image.alt='配图预览';
   void window.EmoiRelay.media(photo.attachment).then(url=>{if(image.isConnected)image.src=url}).catch(()=>{image.alt='图片暂不可用'});
   albumPreview.append(image);
  }
  updatePublish();
 }
 text.addEventListener('input',()=>{pendingId=null;updatePublish()});
 photo.onchange=()=>{
  const files=[...photo.files];photo.value='';
  if(!files.length)return;
  if(files.length>8||files.some(file=>!photo.accept.split(',').includes(file.type)||!file.size||file.size>8*1024*1024)||
    files.reduce((sum,file)=>sum+file.size,0)>24*1024*1024){
   status.textContent='最多 8 张图片，单张 8 MB，合计 24 MB。';return;
  }
  setPhoto(files);status.textContent='';
 };
 updatePublish();
 function addMomentFeedback(card,post){
  const actions=create('div','ep-moment-actions');
  const feedback=create('div','ep-moment-feedback');
  const editor=create('form','ep-moment-comment-form');editor.hidden=true;
  const input=create('textarea');input.maxLength=500;input.rows=2;input.placeholder='写评论…';
  input.setAttribute('aria-label','评论正文');
  const submit=create('button','ep-moment-feedback-button','发送');submit.type='submit';
  const cancel=create('button','ep-moment-feedback-button','取消');cancel.type='button';
  editor.append(input,submit,cancel);
  const like=actionButton('点赞','heart',()=>void react({liked:!post.liked_by_me}),'ep-moment-feedback-button');
  const likeLabel=create('span');like.append(likeLabel);
  const comment=actionButton('评论','chat',()=>toggleEditor(editor.hidden,null),'ep-moment-feedback-button');
  const commentLabel=create('span');comment.append(commentLabel);
  actions.append(like,comment);card.append(actions,feedback,editor);
  let commentId, replyTo=null, busy=false;
  function toggleEditor(open,parent=null){
   if(replyTo?.id!==parent?.id)commentId=null;
   replyTo=parent;input.placeholder=parent?'回复 '+parent.name+'…':'写评论…';
   editor.hidden=!open;comment.setAttribute('aria-expanded',String(open));
   if(open)input.focus();else if(editor.contains(document.activeElement))comment.focus();
  }
  cancel.onclick=()=>toggleEditor(false);
  input.oninput=()=>{commentId=null};
  function paintFeedback(){
   feedback.replaceChildren();
   const reactions=post.reaction_details||post.reactions||[];
   const likes=reactions.filter(item=>item.liked).map(item=>item.name);
   if(post.liked_by_me)likes.unshift('我');
   const comments=[
    ...reactions.filter(item=>item.comment).map(item=>({id:item.id,name:item.name,text:item.comment})),
    ...(post.my_comments||[]).map(item=>({...item,name:'我',own:true})),
   ];
   like.setAttribute('aria-pressed',String(Boolean(post.liked_by_me)));
   like.setAttribute('aria-label',post.liked_by_me?'取消点赞':'点赞');
   likeLabel.textContent=likes.length?'赞 '+likes.length:'赞';
   commentLabel.textContent=comments.length?'评论 '+comments.length:'评论';
   feedback.hidden=!likes.length&&!comments.length;
   if(likes.length){
    const summary=create('p','ep-moment-like-summary',likes.join('、'));
    feedback.append(summary);
   }
   for(const item of comments){
    const line=create('p','ep-moment-reaction');
    const target=comments.find(entry=>entry.id===item.reply_to);
    line.append(create('strong','',item.name+(target?' 回复 '+target.name:'')+'：'),
     document.createTextNode(window.EmoiRich.withoutEmoji(item.text)));
    if(item.id){
     const reply=create('button','ep-moment-feedback-button','回复');reply.type='button';
     reply.setAttribute('aria-label','回复 '+item.name);
     reply.onclick=()=>toggleEditor(true,item);line.append(reply);
     if(item.own){
      const remove=create('button','ep-moment-feedback-button','删除');remove.type='button';
      remove.setAttribute('aria-label','删除我的评论');
      remove.onclick=()=>{if(confirm('删除这条评论？'))void react({remove:item.id})};
      line.append(remove);
     }
    }
    feedback.append(line);
   }
  }
  async function react(change){
   if(busy)return;
   busy=true;changingFeedback++;like.disabled=true;submit.disabled=true;input.disabled=true;
   try{
    const path='/emoi/v2/moments/'+encodeURIComponent(post.id);
    const isLike='liked' in change;
    let updated;
    if(post.remote){
     updated=change.remove?await window.EmoiRelay.request(path+'/comments/'+encodeURIComponent(change.remove),{method:'DELETE'}):
      await window.EmoiRelay.json(path+(isLike?'/like':'/comments'),isLike?'PUT':'POST',change);
    }else{
     const comments=post.my_comments||[];
     updated=isLike?{liked_by_me:change.liked}:{my_comments:change.remove?comments.filter(item=>item.id!==change.remove):[...comments,change]};
     if(!save(MOMENTS_KEY,posts.filter(item=>!item.remote).map(item=>item.id===post.id?{...item,...updated}:item)))return;
    }
    Object.assign(post,updated);paintFeedback();
    if(!isLike){input.value='';commentId=null;toggleEditor(false)}
    status.textContent='';
   }catch(error){status.textContent=error.message}
   finally{busy=false;changingFeedback--;like.disabled=false;submit.disabled=false;input.disabled=false}
  }
  editor.onsubmit=event=>{
   event.preventDefault();
   const value=window.EmoiRich.withoutEmoji(input.value).trim();
   if(!value||busy)return;
   commentId??=crypto.randomUUID();
   void react({id:commentId,text:value,...(replyTo?{reply_to:replyTo.id}:{})});
  };
  comment.setAttribute('aria-expanded','false');
  paintFeedback();
 }
 function render(){
  for(const url of localImageURLs)URL.revokeObjectURL(url);
  localImageURLs.clear();feed.replaceChildren();
  const visible=query?posts.filter(post=>post.remote||[post.text,post.author||'我'].some(value=>
   String(value||'').toLowerCase().includes(query.toLowerCase()))):posts;
  if(!visible.length)feed.append(create('p','ep-thread-empty',query?'没有匹配的动态':'还没有动态'));
  for(const post of visible){
   const card=create('article','ep-moment-card');
   const meta=create('div','ep-moment-meta');
   const date=create('time','',new Date(post.createdAt).toLocaleString('zh-CN'));date.dateTime=post.createdAt;
   const person=contacts.find(item=>item.id===post.contact_id);
   const avatar=create('span','ep-moment-avatar',(post.author||'我').slice(0,1));
   if(person)queueMicrotask(()=>window.EmoiAvatars?.paint(avatar,person.id,person.profile?.avatar));
   const byline=create('div','ep-moment-byline');byline.append(create('strong','',post.author||'我'),date);
   meta.append(avatar,byline);
   card.append(meta);
   const controls=create('details','ep-moment-visibility');
   controls.append(create('summary','','动态选项'));
   if(post.remote){
    const picker=audiencePicker(post.audience??null,()=>{});
    const saveAudience=create('button','ep-moment-feedback-button','保存可见范围');saveAudience.type='button';
    saveAudience.onclick=async()=>{
     if(!picker.valid()){status.textContent='请选择联系人或设为仅自己';return}
     saveAudience.disabled=true;changingFeedback++;
     try{
      const updated=await window.EmoiRelay.json('/emoi/v2/moments/'+encodeURIComponent(post.id)+'/audience','PATCH',{audience:picker.value()});
      Object.assign(post,updated);status.textContent='可见范围已保存';
     }catch(error){status.textContent=error.message}
     finally{saveAudience.disabled=false;changingFeedback--}
    };
    controls.append(picker.node,saveAudience);
   }
   const remove=create('button','ep-moment-feedback-button','删除动态');remove.type='button';
   remove.onclick=async()=>{
    if(!confirm('删除这条动态？'))return;
    remove.disabled=true;changingFeedback++;
    try{
     if(post.remote)await window.EmoiRelay.request('/emoi/v2/moments/'+encodeURIComponent(post.id),{method:'DELETE'});
     else if(!save(MOMENTS_KEY,safeRead(MOMENTS_KEY).filter(row=>row.id!==post.id)))return;
     posts=posts.filter(row=>row.id!==post.id);render();
    }catch(error){status.textContent=error.message}
    finally{remove.disabled=false;changingFeedback--}
   };
   controls.append(remove);card.append(controls);
   if(post.text)card.append(create('p','ep-moment-copy',window.EmoiRich.withoutEmoji(post.text)));
   if(post.receipt&&window.EmoiUsage)card.append(window.EmoiUsage.receipt(post.receipt));
   const pictures=post.attachment?.kind==='collection'?post.attachment.items:
    post.attachment?.kind==='image'?[post.attachment]:[];
   if(pictures.length){
    const images=create('div',pictures.length>1?'ep-moment-album-grid':'');
    pictures.forEach((item,index)=>{
     const image=create('img','ep-moment-image');image.alt='动态图片 '+(index+1);image.loading='lazy';images.append(image);
     const load=item.localId
      ?window.EmoiMessageApp.localMedia(item.localId).then(blob=>{
        if(!blob||!image.isConnected)return '';
        const url=URL.createObjectURL(blob);localImageURLs.add(url);return url;
       })
      :window.EmoiRelay.media(item);
     void load.then(url=>{if(url&&image.isConnected)image.src=url}).catch(()=>{image.alt='图片暂不可用'});
    });
    card.append(images);
   }
   addMomentFeedback(card,post);
   feed.append(card);
  }
 }
 form.onsubmit=async e=>{
  e.preventDefault();
  const value=text.value.trim(), selected=localPhotos;
  if((!value&&!selected.length&&!albumPhotos.length)||publishing)return;
  if(connected&&!audience.valid()){status.textContent='请选择联系人或设为仅自己';return}
  publishing=true;updatePublish();text.disabled=addPhoto.disabled=addAlbum.disabled=removePhoto.disabled=true;
  audience.node.querySelectorAll('input,select').forEach(node=>node.disabled=true);
  try{
   pendingId??=crypto.randomUUID();
   const draft={id:pendingId,createdAt:new Date().toISOString(),text:value};
   if(connected)draft.audience=audience.value();
   if(albumPhotos.length){
    draft.album_photo_ids=albumPhotos.map(photo=>photo.id);
   }else if(selected.length&&connected){
    for(const [index,entry] of selected.entries()){
     if(entry.id)continue;
     status.textContent='上传图片 '+(index+1)+' / '+selected.length;
     entry.id=(await window.EmoiRelay.upload(entry.file)).url.split('/').pop();
    }
    draft.photo_ids=selected.map(entry=>entry.id);
   }else if(selected.length){
    const images=[];
    for(const [index,entry] of selected.entries()){
     const localId='moment:'+draft.id+':'+index;
     await window.EmoiMessageApp.localMedia(localId,entry.file);images.push({kind:'image',localId});
    }
    draft.attachment=images.length===1?images[0]:{kind:'collection',items:images};
   }
   const post=connected?{...(await window.EmoiRelay.json('/emoi/v2/moments','POST',draft)).post,remote:true}:draft;
   const next=[post,...posts.filter(item=>item.id!==post.id)];
   if(!connected&&!save(MOMENTS_KEY,next))return;
   posts=next;text.value='';setPhoto();form.hidden=true;toggle.setAttribute('aria-expanded','false');
   status.textContent=connected?'':'动态保存在当前设备';render();
  }catch(error){status.textContent=error.message}
  finally{
   publishing=false;text.disabled=addPhoto.disabled=addAlbum.disabled=removePhoto.disabled=false;
   audience.node.querySelectorAll('input,select').forEach(node=>node.disabled=false);updatePublish();
  }
 };
 render();list.append(create('h1','','朋友圈'),searchForm,status,form,feed,more);
 let refreshing=false;
 async function refresh(append=false,manual=false){
  if(!connected||screen!=='moments'||!feed.isConnected||(!manual&&(refreshing||publishing||changingFeedback||
    feed.querySelector('.ep-moment-comment-form:not([hidden]), article .ep-moment-visibility[open]'))))return;
  const ticket=++loadTicket;
  refreshing=true;more.disabled=true;
  const params=new URLSearchParams();
  if(query)params.set('q',query);
  if(append&&older)params.set('before',older);
  try{
   const path='/emoi/v2/moments'+(params.size?'?'+params:'');
   const result=await window.EmoiRelay.request(path,{cache:'no-store'});
   if(ticket!==loadTicket||!feed.isConnected)return;
   if(!manual&&(publishing||changingFeedback||feed.querySelector('.ep-moment-comment-form:not([hidden]), article .ep-moment-visibility[open]')))return;
   older=result.older||null;more.hidden=!older;
   const remote=result.posts.map(post=>({...post,remote:true}));
   const all=append?[...posts.filter(post=>post.remote),...remote]:remote;
   const next=[...new Map(all.map(post=>[post.id,post])).values(),...safeRead(MOMENTS_KEY)]
    .sort((a,b)=>b.createdAt.localeCompare(a.createdAt));
   if(manual||JSON.stringify(posts)!==JSON.stringify(next)){posts=next;render()}
   status.textContent='';
  }catch(error){if(ticket===loadTicket)status.textContent=error.message}
  finally{if(ticket===loadTicket){refreshing=false;more.disabled=false}}
 }
 searchForm.onsubmit=event=>{
  event.preventDefault();query=queryInput.value.trim();loadedMore=false;
  if(connected){more.hidden=true;void refresh(false,true)}else render();
 };
 more.onclick=()=>{loadedMore=true;void refresh(true,true)};
 if(connected){
  queueMicrotask(()=>void refresh());
  const poll=setInterval(()=>{if(!feed.isConnected)clearInterval(poll);else if(!document.hidden&&!loadedMore)void refresh()},15000);
 }
 root.append(top,list,messageNavigation('moments'));
 if(connected&&Array.isArray(initialPhotos)&&initialPhotos.length){
  setAlbum(initialPhotos);form.hidden=false;toggle.setAttribute('aria-expanded','true');
 }
}
function openMessages(){
 setScreen('messages');
 const root=view();root.className='ep-view ep-messages';
 const top=create('header','ep-messages-top');
 top.append(actionButton('返回桌面','back',openHome,'ep-messages-action'));
 const compose=actionButton('新信息','compose',openMessageRecipients,'ep-messages-action');
 top.append(create('strong','ep-art-only ep-message-title','Message'),compose);
 const list=create('div','ep-messages-list');
 top.prepend(actionButton('展开导航','menu',()=>openArtRail(),'ep-messages-action ep-art-only'));
 const heading=create('h1','','信息');
 const search=create('input','ep-messages-search');search.type='search';search.placeholder='搜索';search.setAttribute('aria-label','搜索会话');
 const rows=create('div','ep-message-threads');
 const threads=[
  ...contacts.map(p=>({id:p.id,name:p.name,kind:'contact',remoteId:remote.direct.get(p.id),open:()=>openContactConversation(p.id)})),
  ...groups.map(g=>({id:g.id,name:g.name,kind:'group',remoteId:g.id,members:g.members.length,open:()=>openGroupConversation(g.id)}))
 ].map(thread=>{
  const saved=remote.latest.get(thread.remoteId);
  const local=window.EmoiMessageApp?.latest(thread.kind,thread.id);
  return {...thread,last:local && (!saved || local.created_at>=saved.created_at)?local:saved};
 });
 function renderThreads(){
  const query=search.value.trim().toLowerCase();
  const messageApp=window.EmoiMessageApp;
  const isPinned=thread=>Boolean(messageApp?.pinned(thread.kind,thread.id));
  const matches=threads.filter(thread=>[thread.name,window.EmoiRich.withoutEmoji(thread.last?.text)].some(text=>text?.toLowerCase().includes(query)))
   .sort((a,b)=>Number(isPinned(b))-Number(isPinned(a))||String(b.last?.created_at||'').localeCompare(String(a.last?.created_at||'')));
  rows.replaceChildren();
  for(const thread of matches){
   const row=create('button','ep-message-thread');row.type='button';row.dataset.entry=thread.id;
   const avatar=create('span','ep-thread-avatar',thread.kind==='contact'?thread.name.slice(0,1):undefined);
   if(thread.kind==='group')avatar.innerHTML=icon('contacts');
   const item=(thread.kind==='group'?groups:contacts).find(entry=>entry.id===thread.id);
   queueMicrotask(()=>window.EmoiAvatars?.paint(avatar,thread.id,item?.profile?.avatar));
   const copy=create('span','ep-thread-copy');
   const topLine=create('span','ep-thread-topline');
   topLine.append(create('strong','',thread.name));
   if(thread.last?.created_at)topLine.append(create('time','',new Date(thread.last.created_at).toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'})));
   copy.append(topLine,create('span','ep-thread-preview',window.EmoiRich.withoutEmoji(thread.last?.text)||(thread.kind==='group'?thread.members+' 位成员':'新会话')));
   row.append(avatar,copy);row.onclick=thread.open;
   const wrap=create('div','ep-thread-row');
   const pinned=isPinned(thread);
   const pin=create('button','ep-thread-pin',pinned?'取消置顶':'置顶');pin.type='button';pin.dataset.pin=thread.kind+':'+thread.id;
   pin.setAttribute('aria-label',(pinned?'取消置顶 ':'置顶 ')+thread.name);
   pin.setAttribute('aria-pressed',String(pinned));
   pin.onclick=()=>{try{messageApp.togglePin(thread.kind,thread.id);renderThreads();rows.querySelector('[data-pin="'+CSS.escape(thread.kind+':'+thread.id)+'"]')?.focus()}catch{alert('无法保存置顶状态')}};
   wrap.append(row,pin);rows.append(wrap);
  }
  if(!matches.length)rows.append(create('p','ep-thread-empty',query?'没有匹配的会话':'还没有会话。点右上角写新信息。'));
 }
 search.addEventListener('input',renderThreads);renderThreads();
 const recordTools=create('div','ep-recipients-actions');
 if(window.EmoiRelay?.enabled&&window.EmoiChatTools){
  for(const [label,options] of [['搜索聊天记录',()=>({query:search.value})],['星标消息',()=>({starred:true})]]){
   const control=create('button','ep-space-action',label);control.type='button';
   control.onclick=()=>window.EmoiChatTools.search(openMessageResult,options());recordTools.append(control);
  }
 }
 const companions=create('details','ep-space-card');
 companions.append(create('summary','','陪伴与社交'));
 for(const [id,label,glyph] of [['date_scene','去约会','heart'],['gift','爱的印记','photo'],['wish','许愿池','heart'],
     ['toys','密语时刻','heart'],['qq-groups','QQ 群聊','chat'],['moments','朋友圈','photo']]){
  const launch=()=>{if(id==='toys')return window.EmoiWhisperDevice.open();if(id==='moments')return openMoments();openApp(id)};
  companions.append(listItem(id,label,id==='qq-groups'?'外部 QQ 群，与家里的群聊分开':'',glyph,launch));
 }
 search.placeholder='搜索联系人、群聊或消息';
 const start=homeTextButton('发起聊天',openMessageRecipients);start.classList.add('ep-start-chat');
 heading.append(start);list.append(heading,search,rows,recordTools,companions);
 const legacy=homeTextButton('原有会话',openLegacy);legacy.className='ep-messages-legacy';
 const native=create('div','ep-native-messages');window.EmoiAionsHome?.mount(native,'messages');
 list.append(native,legacy);root.append(top,list,messageNavigation('messages'));
}

async function importAionsGroup(previous=null){
 await syncRemote({render:false});
 window.EmoiGroupMemory?.openImport(create,contacts,conversation=>{
  const record={id:conversation.id,name:conversation.title,members:conversation.members,profile:conversation.profile,remote:true};
  const existing=groups.find(group=>group.id===record.id);
  if(existing)Object.assign(existing,record);else groups.push(record);
  if(conversation.latest)remote.latest.set(record.id,conversation.latest);
  save(GROUPS_KEY,groups);openGroupConversation(record.id);
 },previous);
}
function openMessageRecipients(){
 const dialog=create('dialog','ep-edit-dialog ep-message-recipients');
 dialog.setAttribute('aria-label','新信息');
 const title=create('header','ep-recipients-head');title.append(create('strong','','新信息'),actionButton('关闭','x',()=>dialog.close()));
 const group=homeTextButton('创建群聊',()=>{
  dialog.close();
  if(contacts.length<2){openContacts();return}
  openGroupEditor();
 });
 const recipients=create('div','ep-member-list');
 for(const p of contacts)recipients.append(listItem(p.id,p.name,'','contacts',()=>{dialog.close();openContactConversation(p.id)}));
 if(contacts.length<2)recipients.append(create('p','ep-help','创建群聊需要至少两位 AI 联系人。'));
 const actions=create('div','ep-recipients-actions');
 const add=homeTextButton('添加联系人',()=>{dialog.close();openContacts();openContactEditor()});
 const manage=homeTextButton('前往通讯录',()=>{dialog.close();openContacts()});
 actions.append(add,manage,homeTextButton('导入 AionsHome 群聊',()=>{dialog.close();void importAionsGroup()}));
 dialog.append(title,group,recipients,actions);
 dialog.addEventListener('close',()=>dialog.remove(),{once:true});
 document.body.append(dialog);dialog.showModal();
}
function openContacts(){
 setScreen('contacts');const root=view();root.className='ep-view ep-list-screen ep-contact-screen';
 const top=header('联系人',openHome);
 top.lastElementChild.replaceWith(actionButton('添加联系人','plus',()=>openContactEditor(),'ep-art-only ep-header-button'),create('span','ep-header-spacer ep-phone-contact-spacer'));
 root.append(top);
 const content=create('div','ep-list-scroll');
 const intro=create('div','ep-list-intro');intro.append(create('small','','CONTACTS'),create('h2','','我的联系人'));
 const toolbar=create('div','ep-contact-actions');
 const add=create('button','ep-action-primary','添加联系人');add.type='button';add.addEventListener('click',()=>openContactEditor());
 const upload=create('button','ep-outline-action','导入 AI 档案');upload.type='button';
 const file=create('input');file.type='file';file.accept='.json,.txt,application/json,text/plain';file.hidden=true;file.setAttribute('aria-label','选择 AI 角色 JSON 或 TXT');
 upload.onclick=()=>file.click();
 file.onchange=async()=>{
  const picked=file.files?.[0];file.value='';if(!picked)return;
  if(picked.size>1024*1024){alert('角色档案最多 1 MB');return}
  try{
    const txt=await picked.text();
    let json;try{json=JSON.parse(txt)}catch{json={name:picked.name.replace(/\.[^.]*$/,''),description:txt}}
    const data=json.data&&typeof json.data==='object'?json.data:json;
    const name=String(data.name||data.char_name||data.displayName||'').trim().slice(0,50);
    if(!name)throw Error('档案中没有角色名字');
    const notes=[data.description,data.personality,data.scenario,data.persona,data.system_prompt,data.creator_notes,data.first_mes].filter(x=>typeof x==='string').join('\n\n').slice(0,5000);
    openContactEditor(null,{name,notes});
  }catch(e){alert('无法解析角色档案：'+e.message)}
 };
 toolbar.append(add,upload,file);intro.append(toolbar);
 const search=create('input','ep-contact-search ep-messages-search');search.type='search';search.placeholder='搜索联系人';search.setAttribute('aria-label','搜索联系人');intro.append(search);
 content.append(intro);window.EmoiAionsHome?.mount(content,'contacts');
 const management=create('section','ep-art-only ep-contact-management');
 const manage=create('details');const manageLabel=create('summary');manageLabel.append(create('strong','','AI 管理'),create('small','','角色档案 · 世界书 · 记忆'));manage.append(manageLabel);
 manage.append(listItem('new-contact','添加角色','','plus',()=>openContactEditor()),listItem('import-contact','导入角色档案','','bookcase',()=>file.click()),listItem('worldbooks','世界书','','reading',openWorldbooks));
 const groupManager=create('details');const groupLabel=create('summary');groupLabel.append(create('strong','','群聊管理'),create('small','','成员与名称'));groupManager.append(groupLabel);
 for(const group of groups)groupManager.append(listItem(group.id,group.name,group.members.length+' 位成员','chat',()=>openGroupDetail(group.id)));
 groupManager.append(listItem('new-group','创建群聊','','plus',()=>{if(contacts.length>=2)openGroupEditor();else alert('创建群聊需要至少两位联系人。')}));
 management.append(manage);content.append(management);
 const list=create('div','ep-list-panel');
 if(!contacts.length)list.append(create('p','ep-inline-empty','尚未添加联系人。姓名、头像与个人档案都由你决定。'));
 for(const p of contacts){
  const row=listItem(p.id,p.name,p.model_route?'回复连接 · '+modelRouteLabel(p.model_route):'角色档案','contacts',()=>openContactDetail(p.id));
  row.dataset.contactSearch=(p.name+' '+(p.notes||'')).toLocaleLowerCase();
   list.append(row);
 }
 search.oninput=()=>{for(const row of list.querySelectorAll('[data-contact-search]'))row.hidden=!row.dataset.contactSearch.includes(search.value.trim().toLocaleLowerCase());};
 content.append(list);const grouping=create('div','ep-art-only ep-contact-management');grouping.append(groupManager);content.append(grouping);
 content.append(create('p','ep-help','联系人首先保存在本设备；连接私人服务器后同步身份和独立命名空间。模型、OB 与欲望系统运行权限仍要分别接通和验收。'));
 root.append(content,messageNavigation('contacts'));
}
async function openMessageResult(row){
 const group=row.kind==='group';
 const id=group?row.conversation_id:row.peer_id;
 const has=()=>(group?groups:contacts).some(item=>item.id===id);
 if(!has())try{await syncRemote({render:false})}catch{}
 if(!has()){alert('这段会话已不可用。');return}
 if(group)openGroupConversation(id,row.id);
 else openContactConversation(id,'','',row.id);
}
function openContactConversation(id,draft='',storyId='',focusMessage='',pendingAttachment=null){
 const p=contacts.find(x=>x.id===id);if(!p){openMessages();return}
 rememberThread('contact',id);setScreen('imessage');const root=view();
 window.EmoiMessageApp?.open(root,{kind:'contact',item:p,conversationId:remote.direct.get(p.id)||p.conversation_id||'',goBack:openMessages,manage:()=>openContactDetail(id),jump:target=>openContactConversation(id,'','',target),draft,storyId,focusMessage,pendingAttachment,nav:messageNavigation('messages'),openRail:()=>openArtRail(p),changeMode:toggleMode});
}
function openGroupConversation(id,focusMessage='',pendingAttachment=null){
 const g=groups.find(x=>x.id===id);if(!g){openMessages();return}
 rememberThread('group',id);setScreen('imessage');const root=view();
 const members=(g.members||[]).map(id=>contacts.find(x=>x.id===id)).filter(Boolean);
 window.EmoiMessageApp?.open(root,{kind:'group',item:g,members,conversationId:g.remote?g.id:'',goBack:openMessages,manage:()=>openGroupDetail(id),syncOriginal:()=>importAionsGroup(g),jump:target=>openGroupConversation(id,target),focusMessage,pendingAttachment,nav:messageNavigation('messages'),openRail:()=>openArtRail(g),changeMode:toggleMode});
}
function openContactDetail(id){
 const person=contacts.find(x=>x.id===id);if(!person){openContacts();return;}
 detail=id;setScreen('contact-detail');const root=view();root.className='ep-view ep-detail-screen';
 root.append(header('联系人',openContacts));
 const body=create('div','ep-detail-body');
 const avatar=create('div','ep-profile-avatar');avatar.textContent=person.name.slice(0,1).toUpperCase();
 body.append(avatar,create('h2','',person.name),create('p','ep-subtitle',person.notes||'还没有填写人物简介'));
 const status=create('div','ep-status-card');
 status.append(create('span','ep-status-dot'),create('strong','',
  person.model_route?'回复连接 · '+modelRouteLabel(person.model_route):'尚未绑定 AI 服务'));
 body.append(status,actionButton('发信息','chat',()=>openContactConversation(id),'ep-round'));
 const edit=create('button','ep-action-primary','编辑联系人');edit.type='button';edit.onclick=()=>openContactEditor(person.id);body.append(edit);
 if(remote.direct.has(id)&&window.EmoiRelay?.enabled&&window.EmoiChatTools){
  const review=create('button','ep-action-primary','根据点评复盘人设');review.type='button';
  const updateProfile=updated=>{
   const local=contacts.find(entry=>entry.id===id);
   if(local){local.profile=updated.profile;save(CONTACTS_KEY,contacts)}
  };
  review.onclick=()=>window.EmoiChatTools.reviewProfile(person,updateProfile);
  const reviewLog=create('button','ep-action-primary','人设复盘记录');reviewLog.type='button';
  reviewLog.onclick=()=>window.EmoiChatTools.profileReviews(person,updateProfile);
  body.append(review,reviewLog);
 }
 const privateRoom=remote.direct.get(id);
 if(privateRoom&&window.EmoiRelay?.enabled){
  window.EmoiGroupMemory?.periodReview(create,body,privateRoom,person,messageId=>openContactConversation(id,'','',messageId));
  const reconcile=create('details','ep-space-card');
  const results=create('div','ep-native-list');
  reconcile.append(create('summary','','OB 归档对账'),results);body.append(reconcile);
  reconcile.ontoggle=async()=>{
   if(!reconcile.open)return;
   results.replaceChildren(create('p','ep-space-status','正在检查本地归档回执…'));
   try{
    const data=await window.EmoiRelay.request('/emoi/v2/conversations/'+encodeURIComponent(privateRoom)+'/ob-reconcile');
    if(!reconcile.isConnected||!reconcile.open)return;
    const reasons={deleted:'原消息已删除',edited:'归档后原文可能已编辑',binding_changed:'OB 绑定已变化',legacy_receipt:'旧回执缺少归档版本'};
    results.replaceChildren(create('p','ep-help','依据本地回执列出待核对项，远端索引需单独核查。'));
    for(const row of data.items){
     const line=create('p','ep-native-text',new Date(row.created_at).toLocaleString('zh-CN')+' · '+reasons[row.reason]);
     results.append(line);
    }
    if(!data.items.length)results.append(create('p','ep-help','当前没有需要核对的本地回执。'));
    else if(data.truncated)results.append(create('p','ep-help','显示最近 100 条。'));
   }catch(error){if(reconcile.isConnected)results.textContent=error.message}
  };
 }
 const del=create('button','ep-danger-action','删除联系人草稿');del.type='button';del.onclick=()=>{if(!confirm('确认删除这张本机联系人草稿？已有云端数据不会修改。'))return;contacts=contacts.filter(x=>x.id!==id);save(CONTACTS_KEY,contacts);if(window.EmoiRelay?.enabled)void window.EmoiRelay.request('/emoi/v2/contacts/'+encodeURIComponent(id),{method:'DELETE'}).catch(e=>console.warn(e.message));openContacts()};body.append(del);
 root.append(body);
 void window.EmoiAvatars?.paint(avatar,id,person.profile?.avatar);
 if(person.profile?.character){const art=create("img","ep-character-art");art.alt=person.name+"的人设图";body.append(art);void window.EmoiRelay.media(person.profile.character).then(src=>{art.src=src}).catch(()=>art.remove())}
}
function groupHistory(body,g){
 const container=create('details','ep-space-card ep-group-history');
 container.append(create('summary','','群记忆与原话'));
 const info=create('p','',g.profile?.ob_server?'本群已绑定 OB。可以在群里发「回忆『关键词』」来查归档。':'可在编辑群聊时为本群绑定 OB。');
 const form=create('form','ep-space-form');
 const query=create('input');query.type='search';query.maxLength=180;query.placeholder='搜索本群原话';query.setAttribute('aria-label','搜索本群原话');
 const speaker=create('select');speaker.setAttribute('aria-label','按群成员筛选原话');
 speaker.append(new Option('全部发言人',''),new Option('我','owner'));
 for(const person of contacts.filter(person=>g.members.includes(person.id)))speaker.add(new Option(person.name,person.id));
 const submit=create('button','ep-space-action','搜索');submit.type='submit';form.append(query,speaker,submit);
 const result=create('p','ep-space-status');result.setAttribute('role','status');
 const list=create('div','ep-native-list');
 const more=create('button','ep-space-action','更早的原话');more.type='button';more.hidden=true;
 container.append(info,form,result,list,more);body.append(container);
 let cursor='',keyword='',source='',sequence=0;
 const archive={saved:'OB 已归档',pending:'OB 待归档',retry:'OB 归档待重试',unsupported:'此 OB 不支持归档',cancelled:'OB 归档已取消'};
 async function search(older=false){
  const turn=++sequence;
  submit.disabled=more.disabled=true;
  if(!older){keyword=query.value.trim();source=speaker.value;cursor='';more.hidden=true;list.replaceChildren()}
  result.textContent='正在读取…';
  try{
   if(!g.remote||!window.EmoiRelay?.enabled)throw Error('请连接服务器后查看群聊原话。');
   const params=new URLSearchParams({q:keyword,speaker:source,...(older&&cursor?{before:cursor}:{})});
   const data=await window.EmoiRelay.request('/emoi/v2/conversations/'+encodeURIComponent(g.id)+'/group-history?'+params);
   if(turn!==sequence||!container.isConnected)return;
   cursor=data.next||'';more.hidden=!cursor;
   for(const row of data.rows){
    const entry=create('article','ep-guest-note');
    const speaker=row.speaker||(row.author==='human'?'我':'原群成员');
    entry.append(create('small','',[speaker,new Date(row.created_at).toLocaleString('zh-CN'),row.scene_round?'亲密玩法 · 仅本群':archive[row.ob_status.archive]].filter(Boolean).join(' · ')),
     create('p','ep-native-text',row.text));
    const locate=create('button','ep-space-action','定位群聊原话');locate.type='button';
    locate.onclick=()=>openGroupConversation(g.id,row.id);entry.append(locate);
    if(g.profile?.ob_server&&!row.scene_round&&!['saved','pending','retry'].includes(row.ob_status.archive)){
     const keep=create('button','ep-space-action','归档到群聊 OB');keep.type='button';
     keep.onclick=async()=>{
      if(!confirm('把这条群聊原话存入本群绑定的共享 OB？'))return;
      keep.disabled=true;
      try{
       const path='/emoi/v2/conversations/'+encodeURIComponent(g.id)+'/group-history/'+encodeURIComponent(row.id)+'/archive';
       const {status}=await window.EmoiRelay.json(path,'POST',{});
       keep.textContent=archive[status]||'等待 OB 回执';
      }catch(error){result.textContent=error.message;keep.disabled=false}
     };
     entry.append(keep);
    }
    list.append(entry);
   }
   result.textContent=data.rows.length?'':'这次没有找到本群原话。';
  }catch(error){if(turn===sequence)result.textContent=error.message}
  finally{if(turn===sequence)submit.disabled=more.disabled=false}
 }
 form.onsubmit=event=>{event.preventDefault();void search()};
 more.onclick=()=>void search(true);
 container.addEventListener('toggle',()=>{if(container.open&&!sequence)void search()});
}

function openGroupDetail(id){
 const g=groups.find(x=>x.id===id);if(!g){openMessages();return}
 setScreen('group-detail');const root=view();root.className='ep-view ep-detail-screen';root.append(header('群聊',()=>openGroupConversation(id)));
 const body=create('div','ep-detail-body');const av=create('div','ep-profile-avatar');av.innerHTML=icon('chat');body.append(av,create('h2','',g.name));
 queueMicrotask(()=>window.EmoiAvatars?.paint(av,id,g.profile?.avatar));
 const names=g.members.map(id=>contacts.find(x=>x.id===id)?.name).filter(Boolean);
 body.append(create('p','ep-subtitle',names.length?'成员：'+names.join('、'):'尚未添加成员'));

 const edit=create('button','ep-action-primary','编辑群聊');edit.onclick=()=>openGroupEditor(g.id);body.append(edit);
 if(g.profile?.aions_archive_digest){
  const sync=create('button','ep-action-primary','同步原版群聊');sync.type='button';sync.onclick=()=>void importAionsGroup(g);body.append(sync);
 }
 const configurations=create('details','ep-space-card ep-group-history');
 const bindings=[];
 configurations.append(create('summary','','成员模型、音色和记忆'));
 for(const member of contacts.filter(person=>g.members.includes(person.id))){
  const row=create('div','ep-native-list');
  const summary=create('small');
  const showBindings=voiceNames=>{
   const voice=member.profile?.voice_connection, memory=member.profile?.ob_server;
   summary.textContent=[
    '模型 '+modelRouteLabel(member.model_route||''),
    '音色 '+(voiceNames.get(voice)||(voice?'已绑定专用语音':'未绑定专用音色')),
    'OB '+(memory||'未绑定独立空间')
   ].join(' · ');
  };
  bindings.push(showBindings);showBindings(new Map());
  row.append(create('strong','',member.name),summary);
  const settings=create('button','ep-space-action','查看联系人');settings.type='button';
  settings.onclick=()=>openContactDetail(member.id);row.append(settings);configurations.append(row);
 }
 configurations.addEventListener('toggle',()=>{
  if(!configurations.open||!window.EmoiRelay?.enabled)return;
  void window.EmoiRelay.request('/emoi/v2/media-connections').then(({connections})=>{
   if(!configurations.isConnected)return;
   const labels=new Map(connections.map(item=>[item.id,item.name]));
   bindings.forEach(show=>show(labels));
  }).catch(()=>{});
 });
 body.append(configurations);
 groupHistory(body,g);
 window.EmoiGroupMemory?.review(create,body,g,contacts);
 window.EmoiGroupMemory?.autoDigest(create,body,g,contacts);
 const del=create('button','ep-danger-action','归档群聊');del.onclick=async()=>{
  if(!confirm('确认归档这个群聊？'))return;
  if(g.remote && !window.EmoiRelay?.enabled){alert('连接私人服务器后才能归档此群');return}
  try{if(g.remote)await window.EmoiRelay.request('/emoi/v2/conversations/'+encodeURIComponent(id),{method:'DELETE'})}
  catch(e){alert('归档失败：'+e.message);return}
  groups=groups.filter(x=>x.id!==id);save(GROUPS_KEY,groups);openMessages();
 };body.append(del);root.append(body);
}
let contactDialog=null;
function paintContactRoutes(select,value=select.value){
 const add=(parent,id,label)=>{const option=create('option','',label);option.value=id;parent.append(option)};
 select.replaceChildren();
 for(const [id,label] of builtinModelRoutes.slice(0,3))add(select,id,label);
 if(modelConnections.size){
  const named=create('optgroup');named.label='自定义 API';
  for(const connection of modelConnections.values())add(named,connection.id,connection.name+' · '+connection.model);
  select.append(named);
 }
 const legacy=create('optgroup');legacy.label='原有连接';
 for(const [id,label] of builtinModelRoutes.slice(3))add(legacy,id,label);
 select.append(legacy);
 if(value&&![...select.options].some(option=>option.value===value))add(select,value,'当前连接（未读取或已移除）');
 select.value=value;
}

function openContactEditor(id=null,prefill=null){
 const p=contacts.find(x=>x.id===id);
 if(contactDialog?.open)contactDialog.close();
 contactDialog=$('#epContactDialog');const form=$('#epContactForm');
 form.reset();form.elements.name.value=p?.name||prefill?.name||'';form.elements.notes.value=p?.notes||prefill?.notes||'';const route=form.elements.model_route;
 paintContactRoutes(route,p?.model_route||'');
 for(const field of ['instructions','worldbook'])form.elements[field].value=p?.pendingProfile?.[field]??p?.profile?.[field]??'';
 for(const input of form.querySelectorAll('[data-profile-picture]')){
  input.disabled=!window.EmoiRelay?.enabled&&input.name!=='avatar';
  input.title=p?.profile?.[input.name]?'已保存图片':'';
 }
 const profile={...p?.profile,...p?.pendingProfile};
 form.querySelector('#epLegacyWorldbook').hidden=!form.elements.worldbook.value;
 void window.EmoiWorldbooks?.contactSelector(form.querySelector('#epContactWorldbooks'),profile.worldbook_ids||[]);
 for(const field of ['voice_connection','image_connection','ob_server']){
  const select=form.elements[field];
  select.replaceChildren(new Option('不绑定',''));
  if(profile[field])select.add(new Option('当前绑定',profile[field],true,true));
 }
 form.elements.proactive_enabled.checked=profile.proactive_enabled===true;
 for(const key of ['message_emoji_reaction','autonomous_no_reply','group_context_in_direct','gift_art','ai_pat'])form.elements[key].checked=profile[key]===true;
 form.elements.desire_scope.value=profile.desire_scope||'';

 const hint=$('#epContactModelStatus');
 hint.textContent=window.EmoiRelay?.enabled?'':'连接服务器后可读取自定义 API。';
 if(window.EmoiRelay?.enabled)void window.EmoiModelConnections?.load().catch(error=>{hint.textContent='读取模型连接失败：'+error.message});
 $('#epContactHeading').textContent=p?'编辑联系人':'添加联系人';
 contactDialog.dataset.editId=p?.id||'';delete contactDialog.dataset.newId;
 contactDialog.showModal();
 void window.EmoiContactMedia?.bind(form);
}
function openGroupEditor(id=null){
 const g=groups.find(x=>x.id===id);
 const dlg=$('#epGroupDialog'),form=$('#epGroupForm');
 if(dlg.open)dlg.close();
 form.reset();form.elements.name.value=g?.name||'';
 form.elements.group_idle_minutes.value=g?.profile?.group_idle_minutes||0;
 form.elements.group_reply_mode.value=g?.profile?.group_reply_mode||'natural';
 form.elements.group_rounds.value=g?.profile?.group_rounds||1;
 for(const flag of ['group_whisper','group_pat','group_ob_manual'])form.elements[flag].checked=g?.profile?.[flag]===true;
 const memory=form.elements.ob_server, current=g?.profile?.ob_server||'';
 memory.replaceChildren(new Option('不归档到 OB',''));
 if(current)memory.add(new Option(current,current));
 memory.value=current;
 if(window.EmoiRelay?.enabled)void window.EmoiRelay.request('/app/loop/contact-memory-servers',{timeout:6000}).then(({servers})=>{
  if(!dlg.open||dlg.dataset.editId!==(g?.id||''))return;
  const selected=memory.value;
  for(const server of servers){
   if(!server.configured&&server.name!==current)continue;
   const label=server.label+(server.archive?'':'（待确认归档）');
   const existing=[...memory.options].find(option=>option.value===server.name);
   if(existing)existing.textContent=label;
   else memory.add(new Option(label,server.name));
  }
  memory.value=selected;
 }).catch(()=>{});
 dlg.dataset.editId=g?.id||'';
 $('#epGroupHeading').textContent=g?'编辑群聊':'创建群聊';
 $('#epGroupError').textContent='';
 const members=$('#epGroupMembers');members.replaceChildren();
 for(const c of contacts){
  const label=create('label','ep-member');
  const input=create('input');input.type='checkbox';input.name='members';input.value=c.id;input.checked=Boolean(g?.members.includes(c.id));
  const allow=create('input');allow.type='checkbox';allow.name='group_ob_read_members';allow.value=c.id;
  allow.checked=Boolean(g&&(!g.profile?.group_ob_read_members||g.profile.group_ob_read_members.includes(c.id)));
  const access=create('label','ep-member');access.append(allow,create('span','','允许读取群聊 OB 归档'));
  const card=create('div','ep-space-card');label.append(input,create('span','',c.name));card.append(label,access);members.append(card);
  const updateAccess=()=>{allow.disabled=!input.checked;access.hidden=!input.checked};
  input.addEventListener('change',updateAccess);updateAccess();
 }
 if(!contacts.length)members.append(create('p','ep-help','先添加联系人，才能选择群成员。'));
 const priority=form.elements.group_priority_contact;
 const replyMode=form.elements.group_reply_mode;
 function updatePriority(current=priority.value){
  priority.replaceChildren(new Option('选一位群成员',''));
  for(const input of members.querySelectorAll('input[name=members]:checked')){
   const person=contacts.find(contact=>contact.id===input.value);
   if(person)priority.add(new Option(person.name,person.id));
  }
  priority.value=[...priority.options].some(option=>option.value===current)?current:'';
  priority.closest('label').hidden=priority.disabled=!['priority','alternating'].includes(replyMode.value);
  form.elements.group_rounds.closest('label').hidden=replyMode.value!=='alternating';
 }
 updatePriority(g?.profile?.group_priority_contact||'');
 members.onchange=replyMode.onchange=()=>updatePriority();
 dlg.showModal();
}
function openCapabilities(){
 setScreen('capabilities');
 return window.EmoiCapabilities?.open({root:view(),header:header('工具与能力',openSettings),create});
}
function openWorldbooks(){
 setScreen('worldbooks');
 return window.EmoiWorldbooks?.open({root:view(),header:header('世界书',openSettings)});
}
function openOwnerProfile(){
 setScreen('owner-profile');
 return window.EmoiOwnerProfile?.open(view(),spaceActions());
}
function openSettings(){
 setScreen('settings');const root=view();
 if(mode==='art')return window.EmoiArtPages.settings(root,spaceActions());
 root.className='ep-view ep-settings';root.append(header('设置',openHome));
 const body=create('div','ep-list-scroll');
 const lead=create('div','ep-settings-heading');lead.append(create('small','','PERSONALIZE YOUR SPACE'),create('h2','','界面与外观'),create('p','','Émoi 可以拥有两套完全不同的外观，数据和联系人保持同一份。'));
 body.append(lead);
 const modeCard=create('div','ep-settings-panel');
 modeCard.append(create('strong','ep-settings-title','界面模式'));
 const toggle=create('div','ep-mode-toggle');
 const phoneButton=create('button','ep-mode-choice'+(mode==='phone'?' ep-current':''),'小手机');phoneButton.type='button';phoneButton.setAttribute('aria-pressed',String(mode==='phone'));
 const artButton=create('button','ep-mode-choice'+(mode==='art'?' ep-current':''),'艺术模式');artButton.type='button';artButton.setAttribute('aria-pressed',String(mode==='art'));
 phoneButton.onclick=()=>setMode('phone');
 artButton.onclick=()=>setMode('art');
 toggle.append(phoneButton,artButton);modeCard.append(toggle);
 body.append(modeCard);
 const rows=create('div','ep-settings-panel');
 rows.append(listItem('wall','桌面壁纸','为小手机首页更换背景','photo',()=>{
  void window.EmoiWallpapers?.activate('page:home');window.EmoiWallpapers?.open();
 }));
 rows.append(listItem('appearance','美化','玻璃风格与气泡动效','settings',openBeauty));
 rows.append(listItem('connect','API 管理','GPT Work 订阅与自定义 API','connect',()=>openConnection()));
 rows.append(listItem('stickers','表情包','添加图片、导入 ZIP 或管理分组','photo',()=>window.EmoiMessageApp?.manageStickers()));
 rows.append(listItem('capabilities','工具与能力','联系人授权、到期与执行记录','shield',openCapabilities));
 rows.append(listItem('inbox','通知中心','已读与未读的家庭提醒','calendar',()=>openApp('inbox')));
 rows.append(listItem('worldbooks','世界书','管理全局世界书和联系人专用条目','bookcase',openWorldbooks));
 rows.append(listItem('owner-profile','我的资料','称呼、交流偏好与共享范围','contacts',openOwnerProfile));
 rows.append(listItem('shared-memory','OB 共享记忆','打开原有 OB · 空间 1 / 2 / 3','memory',openOb));
 rows.append(listItem('backup','备份与导入','导出本机图片、聊天和设置','bookcase',()=>{
  openConnection();$('#exportDeviceButton').scrollIntoView({block:'center'});
 }));
 body.prepend(listItem('native','AionsHome 原版应用','打开原版服务与设备控制','apps',()=>window.EmoiAionsHome.directory()));body.append(rows);
 const priv=create('div','ep-privacy-note');priv.innerHTML=icon('shield')+'<p>界面模式与联系人草稿保存在当前浏览器，不会清空 Émoi 原有聊天或记忆。切换模式不重建服务。</p>';
 body.append(priv);root.append(body);window.EmoiAionsHome?.mount(body,'settings');
}
function openOb(person=null){
 $('#connectionDialog')?.close();
 setScreen('ob');const root=view();root.className='ep-view ep-list-screen ep-ob-screen';
 root.append(header('OB 共享记忆',person?()=>openSpace('room',person.id):openSettings));
 const body=create('div','ep-list-scroll ep-ob-page');root.append(body);
 window.EmoiContactMedia?.mountOb(body,person?.profile?.ob_server);
}
function toggleMode(){setMode(mode==='art'?'phone':'art')}
function openRuntime(person,tab){
 const scope=$('#wrenScope');
 if(!scope||!person.profile?.desire_scope)return;
 if(scope.value!==person.profile.desire_scope){scope.value=person.profile.desire_scope;scope.dispatchEvent(new Event('change'));}
 $('#openWrenRoom')?.click();
 $('#wrenRoom [data-wren-tab="'+tab+'"]')?.click();
}
async function patchRoom(person,profile){
 if(!window.EmoiRelay?.enabled)throw new Error('连接私人服务器后才能保存 Room。');
 const {contact}=await window.EmoiRelay.json('/emoi/v2/contacts/'+encodeURIComponent(person.id),'PATCH',{profile});
 Object.assign(person,contact);save(CONTACTS_KEY,contacts,false);
 return contact;
}
function spaceActions(){
 return {
  create,icon,actionButton,listItem,header,openHome,openApp,openSpace,openContacts,
  openContactConversation,openGroupConversation,openContactDetail,openRuntime,openOb,patchRoom,toggleMode,openSettings,
  openMoments,openMessages,openMessageSettings,openLegacy,openConnection,openBeauty:()=>openBeauty(),
  openWorldbooks,openOwnerProfile,openCapabilities,isArt:()=>mode==='art',contacts:()=>contacts,groups:()=>groups,updateClock,
  refreshContacts:async()=>{await syncRemote({render:false});return contacts;},
 };
}
function openSpace(name,id){
 setScreen(name==='room'&&id?'room-detail':name);
 const root=view();root.className='ep-view ep-list-screen ep-space';
 const result=window.EmoiSpaces.open(root,name,spaceActions(),id);
 if(['world','play','room','study','story'].includes(name)){
  const host=root.querySelector('.ep-flat-content,.ep-space-body');
  window.EmoiAionsHome?.mount(host,name);
  if(name==='world')window.EmoiAionsHome?.mount(host?.querySelector('.ep-reality'),'devices');
 }
 return result;
}
function openArtRail(person){if(mode==='art')window.EmoiSpaces.rail(spaceActions(),person);}
function openMore(){
 setScreen('more');const root=view();root.className='ep-view ep-list-screen';root.append(header('全部应用',openHome));
 const body=create('div','ep-list-scroll');
 const query=create('input','ep-messages-search');query.type='search';query.placeholder='查找应用';query.setAttribute('aria-label','查找应用');
 body.append(query,listItem('native','AionsHome 原版应用','生活、书房、媒体、游戏、记忆、设备','apps',()=>window.EmoiAionsHome.directory()));
 query.oninput=()=>{for(const section of body.querySelectorAll('section')){let count=0;for(const b of section.querySelectorAll('button')){b.hidden=!(b.textContent+' '+(b.dataset.alias||'')).toLowerCase().includes(query.value.trim().toLowerCase());if(!b.hidden)count++}section.hidden=!count}};
 const groups=[
 ['常用应用',apps.filter(app=>!['more','contacts','checklist'].includes(app.id)).map(app=>[app.id,app.label,app.icon])],
 ['家庭生活',[['routine','日程监督','calendar'],['family','家庭动态','journal'],['wish','许愿池','heart'],
  ['gift','爱的印记','photo'],['ingredient','小厨房','room'],['guestbook','会客室','chat'],
  ['xiaohongshu','小红书','reading'],['taobao','逛淘宝','apps'],['health','健康','activity'],['fund','奥罗丝财团','calendar']]],
 ['私人生活',[['whisper','悄悄话','journal'],['report','日报','reading'],['health-legacy','旧健康笔记','memory'],['todo','待办清单','checklist']]],
 ['系统',[['repo','仓库','bookcase'],['appearance','美化','settings'],['connection','API 管理','connect'],['legacy','旧版聊天','chat']]]
 ];
 for(const [section,items] of groups){
 const s=create('section','ep-app-section');s.append(create('h3','',section));
 for(const [id,label,iconName] of items)s.append(listItem(id,label,'',iconName,()=>id==='connection'?openConnection():id==='legacy'?openLegacy():openApp(id)));
 body.append(s);
 }
 const native=window.EmoiAionsHome;
 for(const [group,items] of Object.entries(native?.groups||{})){
  const section=create('section','ep-app-section'),fold=create('details','ep-original-apps');
  fold.append(create('summary','','AionsHome · '+group+' ('+Object.keys(items).length+')'));section.append(fold);
  for(const [path,label] of Object.entries(items)){
   const b=listItem('native'+path,label,'原版 · '+group,'apps',()=>native.directory(path));
   b.dataset.alias=native.keywords(path);
   const img=native.artwork(path);if(img)b.querySelector('.ep-list-avatar').replaceChildren(img);
   fold.append(b);
  }
  body.append(section);
 }
 const empty=create('p','ep-reality-hint','没有找到应用，试试其他名称');empty.hidden=true;body.append(empty);
 const filter=query.oninput;
 query.oninput=()=>{
  filter();empty.hidden=!!body.querySelector('section:not([hidden])');
  for(const fold of body.querySelectorAll('details.ep-original-apps'))fold.open=!!query.value.trim()&&!fold.parentNode.hidden;
 };
 root.append(body);
}
function openConnection(selector){
 const btn=document.querySelector('#moreMenu [data-settings]')||document.querySelector('.drawer [data-settings]');
 if(btn)btn.click();
 if(typeof selector==='string'){
  const target=document.querySelector(selector);
  const details=target?.closest('details');
  if(details)details.open=true;
  requestAnimationFrame(()=>target?.scrollIntoView({block:'start'}));
 }
}
function openLegacy(){
 setScreen('legacy');
 const app=document.getElementById('app');app.inert=false;
 window.EmoiWallpapers?.activate('chat:gpt');
}
function launchPage(name,options){
 if(name==='appearance')return openBeauty();
 if(name==='room'){
 void window.EmoiWallpapers?.activate('page:room');
 const opener=$('#openWrenRoom');if(opener)opener.click();else alert('Room 当前还未加载。');return;
 }
 window.EmoiApp?.openPage(name,options);
}
function openApp(id,options){
 if(id==='chat')return openMessages();
 if(id==='home')return openHome();
 if(id==='contacts')return openContacts();
 if(id==='settings')return openSettings();
 if(id==='inbox'){setScreen(id);return window.EmoiNotifications.open(view(),spaceActions());}
 const linked={'qq-groups':window.EmoiQQ,'guest-visits':window.EmoiGuestVisits,'image-studio':window.EmoiImageStudio,
  taobao:window.EmoiResearch,xiaohongshu:window.EmoiResearch,fund:window.EmoiFunds,health:window.EmoiHealth};
 if(Object.hasOwn(linked,id)){
  setScreen(id);const root=view(),result=linked[id].open(root,spaceActions(),id);
  window.EmoiAionsHome?.mount(root.querySelector('.ep-list-scroll'),id);
  return result;
 }
 if(id==='health-legacy')return launchPage('health');
 if(id==='albums')return window.EmoiAlbums?.open({root:(setScreen('albums'),view()),header:header('相册',openHome),contacts,
  options,sharePhotos:(panel,attachment)=>shareWorkspaceAttachment(panel,{...attachment,title:'相册照片'}),postPhotos:openMoments});
 if(id==='more')return openMore();
 if(Object.hasOwn(window.EmoiHomeFeatures.titles,id)){
  setScreen(id);return window.EmoiHomeFeatures.open(view(),id,spaceActions(),options);
 }
 if(mode==='art'&&['calendar','checklist','todo'].includes(id)){
  setScreen('calendar');return window.EmoiArtPages.calendar(view(),spaceActions());
 }
 if(id==='repo'){
  setScreen('repo');return window.EmoiArtPages.repository(view(),spaceActions());
 }
 if(id==='checklist')return launchPage('calendar');
 if(id==='room')return openSpace('room');
 if(['study','world','play'].includes(id))return openSpace(id);
 return launchPage(id,options);
}
function installDialogs(){
 const c=document.createElement('dialog');c.id='epContactDialog';c.className='ep-edit-dialog';c.innerHTML='<form id="epContactForm"><header><strong id="epContactHeading">添加联系人</strong><button type="button" data-ep-close="contact" aria-label="关闭" autofocus>'+icon('x')+'</button></header><p>每位 AI 都拥有永久独立身份、记忆及欲望命名空间。请先在设置里配置模型，再为联系人选择回复模型。</p><label>联系人姓名<input name="name" type="text" required maxlength="50" autocomplete="off" placeholder="自定义名字"></label><label>角色档案 / 人物简介<textarea name="notes" maxlength="5000" rows="4" placeholder="可以导入人物档案或手动填写"></textarea></label><label>角色指令<textarea name="instructions" maxlength="12000" rows="3"></textarea></label><strong>绑定世界书</strong><div id="epContactWorldbooks" class="ep-worldbook-bindings"></div><details id="epLegacyWorldbook" hidden><summary>旧版内嵌世界书</summary><label>原有条目<textarea name="worldbook" maxlength="24000" rows="5"></textarea></label><p>首行是触发词，* 表示常驻。条目之间空一行。</p></details><label>回复连接<select name="model_route"><option value="">不绑定</option></select></label><label>生图 API<select name="image_connection"></select></label><label>语音 API<select name="voice_connection"></select></label><label>共享 OB 空间<select name="ob_server"></select></label><p>在设置的 MCP 工具中添加 OB 后可选。绑定后，私聊会检索该空间，支持聊天归档的 OB 也会接收已保存的对话。</p><label class="ep-member"><input name="proactive_enabled" type="checkbox">允许欲望系统投递主动消息</label><label class="ep-member"><input name="gift_art" type="checkbox">允许角色调用已绑定的生图接口为礼物配图</label><label class="ep-member"><input name="message_emoji_reaction" type="checkbox">允许贴表情回应消息</label><label class="ep-member"><input name="autonomous_no_reply" type="checkbox">允许闲聊已读暂不回复</label><label class="ep-member"><input name="group_context_in_direct" type="checkbox">私聊参考你们在群里的发言</label><p>开启后，私聊回复会参考你和这位联系人在她参与过的群聊中的近期文字。</p><label>Room 欲望空间<select name="desire_scope"><option value="">仅外部 Runtime 投递</option><option value="gpt">GPT 私聊空间</option><option value="claude">Claude 私聊空间</option></select></label><p role="status" id="epContactModelStatus"></p><footer><button type="button" data-ep-close="contact">取消</button><button type="submit">保存联系人</button></footer></form>';
 const g=document.createElement('dialog');g.id='epGroupDialog';g.className='ep-edit-dialog';g.innerHTML='<form id="epGroupForm"><header><strong id="epGroupHeading">创建群聊</strong><button type="button" data-ep-close="group" aria-label="关闭" autofocus>'+icon('x')+'</button></header><p>成员按自己的模型接话，可以聊彼此的话题，也可以保持安静。</p><label>安静多久后成员可以主动发言（分钟）<input name="group_idle_minutes" type="number" min="0" max="1440" step="1" value="0"><small>0 关闭，开启时至少 5 分钟。</small></label><label>群聊原话归档<select name="ob_server"></select><small>选中后，群里发出的消息将存入这个空间的聊天档案。</small></label><label>群聊名称<input name="name" required maxlength="50" placeholder="给群聊起个名字"></label><strong>选择联系人</strong><div id="epGroupMembers" class="ep-member-list"></div><p id="epGroupError" role="status"></p><footer><button type="button" data-ep-close="group">取消</button><button type="submit">保存群聊</button></footer></form>';
 const artwork=[
  ['avatar','头像'],['character','人设图'],['voice_background','语音通话背景'],['video_background','视频通话背景'],['face_reference','生图脸部参考']
 ];
 const contactForm=c.querySelector('form'),groupForm=g.querySelector('form');
 function interactionSwitch(form,name,caption){
  const row=create('label','ep-member',caption),input=create('input');
  input.type='checkbox';input.name=name;row.prepend(input);
  form.insertBefore(row,form.querySelector('footer'));
 }
 interactionSwitch(contactForm,'ai_pat','允许这位联系人主动拍拍');
 const replyMode=create('select');replyMode.name='group_reply_mode';
 replyMode.append(new Option('自然接话','natural'),new Option('随机顺序','random'),
  new Option('指定成员优先','priority'),new Option('手动点名回复','manual'),new Option('两位轮流讨论','alternating'));
 const priority=create('select');priority.name='group_priority_contact';
 const rounds=create('select');rounds.name='group_rounds';
 rounds.append(...[1,2,3].map(n=>new Option(n+' 轮（每轮每位最多一次）',String(n))));
 for(const [select,label] of [[replyMode,'群聊回复方式'],[priority,'优先回复的成员'],[rounds,'连续讨论轮数']]){
  const row=create('label','',label);row.append(select);groupForm.insertBefore(row,groupForm.querySelector('footer'));
 }
 interactionSwitch(groupForm,'group_whisper','允许成员把悄悄话发到自己的私聊');
 interactionSwitch(groupForm,'group_pat','允许已开启拍拍的成员在群里拍拍');
 interactionSwitch(groupForm,'group_ob_manual','群聊原话仅在我确认后存入共享 OB');
 for(const [dialog,fields] of [[c,artwork],[g,[['avatar','群聊头像']]]]){
  const form=dialog.querySelector('form');
  for(const [name,title] of fields){
   const label=create('label','',title), input=create('input');
   input.type='file';input.name=name;input.accept='image/jpeg,image/png,image/webp';input.dataset.profilePicture='';
   label.append(input);form.insertBefore(label,form.querySelector('footer'));
  }
 }
 document.body.append(c,g);
 c.querySelectorAll('[data-ep-close]').forEach(b=>b.onclick=()=>c.close());
 g.querySelectorAll('[data-ep-close]').forEach(b=>b.onclick=()=>g.close());
 c.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const form=e.currentTarget,name=form.elements.name.value.trim(),notes=form.elements.notes.value.trim(),model_route=form.elements.model_route.value.trim();if(!name)return;
  const id=c.dataset.editId;
  const old=contacts.find(x=>x.id===id);
  const cid=id||(c.dataset.newId||=crypto.randomUUID());
  const person={memory_namespace:'contact:'+cid,desire_namespace:'desire:contact:'+cid,
   createdAt:new Date().toISOString(),...old,id:cid,name,notes,model_route,pendingSync:true};
  const submit=form.querySelector('[type=submit]');
  const avatarFile=form.elements.avatar.files?.[0];
  submit.disabled=true;
  try{
   const profile=Object.fromEntries(['instructions','worldbook','ob_server','image_connection','voice_connection','desire_scope']
    .map(field=>[field,form.elements[field].value]));
   profile.proactive_enabled=form.elements.proactive_enabled.checked;
   for(const key of ['message_emoji_reaction','autonomous_no_reply','group_context_in_direct','gift_art','ai_pat'])profile[key]=form.elements[key].checked;
   const books=form.querySelector('#epContactWorldbooks');
   if(books.dataset.ready==='true')profile.worldbook_ids=[...books.querySelectorAll('input:checked')].map(node=>node.value);
   else if(old?.pendingProfile?.worldbook_ids)profile.worldbook_ids=old.pendingProfile.worldbook_ids;
   if(window.EmoiRelay?.enabled&&navigator.onLine!==false){
    Object.assign(profile,await window.EmoiAlbums.uploadFields(form));
    try{await remoteSaveContact(person,false,profile)}
    catch(error){if(error.status!==404)throw error;await remoteSaveContact(person,true,profile)}
    person.pendingSync=false;delete person.pendingProfile;
   }else person.pendingProfile=profile;
   if(old)Object.assign(old,person);else contacts.push(person);
   if(!save(CONTACTS_KEY,contacts))return;
   c.close();
   if(avatarFile&&person.pendingSync)void window.EmoiAvatars?.save(person.id,avatarFile).then(()=>{
    if(screen==='contact-detail')openContactDetail(person.id);else if(screen==='contacts')openContacts();
   }).catch(err=>alert('头像处理失败：'+err.message));
   id?openContactDetail(id):openContacts();
  }catch(error){$('#epContactModelStatus').textContent='未保存：'+error.message}
  finally{submit.disabled=false}
 };
 g.querySelector('form').onsubmit=async e=>{
  e.preventDefault();const form=e.currentTarget,name=form.elements.name.value.trim();if(!name)return;
  const members=[...form.querySelectorAll('input[name="members"]:checked')].map(x=>x.value);
  const id=g.dataset.editId;
  if(members.length>20||members.length<(id?1:2)){
   $('#epGroupError').textContent=id?'请选择 1–20 位成员。':'请选择 2–20 位 AI 联系人。';return;
  }
  const existing=groups.find(group=>group.id===id);
  const interval=Number(form.elements.group_idle_minutes.value);
  if(!Number.isInteger(interval)||(interval!==0&&(interval<5||interval>1440))){
   $('#epGroupError').textContent='填 0 关闭，或填 5–1440 分钟。';return;
  }
  const prefs={group_idle_minutes:interval,ob_server:form.elements.ob_server.value,
   group_reply_mode:form.elements.group_reply_mode.value,group_priority_contact:form.elements.group_priority_contact.value,
   group_rounds:Number(form.elements.group_rounds.value),group_whisper:form.elements.group_whisper.checked,group_pat:form.elements.group_pat.checked,
   group_ob_manual:form.elements.group_ob_manual.checked,
   group_ob_read_members:[...form.querySelectorAll('input[name="group_ob_read_members"]:checked')]
    .map(box=>box.value).filter(id=>members.includes(id))};
  if(prefs.group_reply_mode==='priority'&&!members.includes(prefs.group_priority_contact)){
   $('#epGroupError').textContent='请选一位当前群成员优先回复。';return;
  }
  const group={...existing,id:id||crypto.randomUUID(),name,members,profile:{...existing?.profile,...prefs}};
  const submit=form.querySelector('[type=submit]');submit.disabled=true;
  if(window.EmoiRelay?.enabled){
   let synced;
   try{synced=await remoteSaveGroup(group,!existing?.remote,{...prefs,...await window.EmoiAlbums.uploadFields(form)})}
   catch(error){$('#epGroupError').textContent=error.message;return}
   finally{submit.disabled=false}
   if(!synced){$('#epGroupError').textContent='群聊同步失败，请确认私人服务器已连接。';return}
  }else{
   submit.disabled=false;
   const file=form.elements.avatar.files[0];
   if(file)try{await window.EmoiAvatars.save(group.id,file)}
   catch(error){$('#epGroupError').textContent=error.message;return}
   if(existing?.remote){$('#epGroupError').textContent='请连接私人服务器后再编辑此群。';return}
  }
  const next=existing?groups.map(item=>item.id===id?group:item):[...groups,group];
  if(!save(GROUPS_KEY,next)&&!group.remote)return;
  groups=next;
  if(g.open){g.close();openGroupConversation(group.id)}

 };
}
const BEAUTY_KEY='emoi-beauty-v1';
const beautyDefaults={style:'clear',motion:'soft',blur:2,opacity:.16,hue:208,saturation:165,brightness:104};
const beautyControls=[
 ['blur','玻璃模糊',0,60,1,'px'],['opacity','卡片底色不透明度',0,.85,.01,''],
 ['hue','主题色相',0,360,1,'°'],['saturation','主题饱和度',0,220,1,'%'],
 ['brightness','主题明度',55,155,1,'%']
];
const beauty={...beautyDefaults};
try{Object.assign(beauty,JSON.parse(localStorage.getItem(BEAUTY_KEY)))}catch{}
function applyBeauty(){
 const root=document.documentElement;
 root.dataset.glass=beauty.style==='frost'?'frost':'clear';
 root.dataset.bubbleMotion=['soft','spring','fade','off'].includes(beauty.motion)?beauty.motion:'soft';
 for(const [key,,min,max,,unit] of beautyControls){
  const value=Number(beauty[key]??beautyDefaults[key]);
  root.style.setProperty('--beauty-'+key,Math.min(max,Math.max(min,Number.isFinite(value)?value:beautyDefaults[key]))+unit);
 }
 root.style.setProperty('--beauty-accent-light',Math.min(60,Math.max(33,46*(Number.isFinite(beauty.brightness)?beauty.brightness:104)/104))+'%');
 root.style.setProperty('--beauty-accent-sat',Math.min(94,Math.max(0,(Number.isFinite(beauty.saturation)?beauty.saturation:165)*.52))+'%');
}
function openBeauty(onBack=openSettings){
 setScreen('beauty');const root=view();root.className='ep-view ep-settings ep-beauty';
 root.append(header('美化',onBack));
 const body=create('div','ep-list-scroll');
 const sample=create('div','ep-beauty-preview');
 const samples=create('div','ep-beauty-samples');
 const demo=create('div','ep-im-row ep-im-theirs');
 demo.append(create('span','ep-im-bubble','你好呀'));
 const reply=create('div','ep-im-row ep-im-mine');
 const bubble=create('span','ep-im-bubble','今天见');reply.append(bubble);
 samples.append(demo,reply);sample.append(samples);
 const controls=create('section','ep-beauty-settings');controls.append(create('h2','ep-beauty-title','全局美化'));
 const style=create('fieldset','ep-beauty-choices');style.append(create('legend','','玻璃风格'));
 const params=create('div','ep-beauty-params');
 const persist=()=>{applyBeauty();save(BEAUTY_KEY,beauty)};
 for(const [id,label] of [['clear','清透玻璃'],['frost','毛玻璃']]){
  const option=create('label');
  const radio=create('input');radio.type='radio';radio.name='glass-style';radio.value=id;
  radio.checked=document.documentElement.dataset.glass===id;
  radio.onchange=()=>{beauty.style=id;params.hidden=id!=='clear';persist()};
  option.append(radio,create('span','',label));style.append(option);
 }
 controls.append(style);
 params.hidden=document.documentElement.dataset.glass!=='clear';
 for(const [key,label,min,max,step,unit] of beautyControls){
  const row=create('label','ep-beauty-slider'), cap=create('span','ep-beauty-caption',label);
  const value=create('output'), range=create('input');
  range.type='range';range.min=min;range.max=max;range.step=step;range.value=beauty[key]??beautyDefaults[key];
  range.setAttribute('aria-label',label);range.dataset.parameter=key;value.textContent=range.value+unit;
  range.oninput=()=>{beauty[key]=Number(range.value);value.textContent=range.value+unit;persist()};
  cap.append(value);row.append(cap,range);params.append(row);
 }
 controls.append(params);
 const chat=create('section','ep-beauty-settings');
 chat.append(create('h2','ep-beauty-title','聊天气泡美化'),create('p','ep-beauty-material','毛玻璃'),sample);
 const motionRow=create('label','ep-beauty-slider');motionRow.append(create('span','ep-beauty-caption','气泡动效'));
 const motion=create('select');
 for(const [id,label] of [['soft','轻柔浮现'],['spring','果冻弹入'],['fade','淡入'],['off','关闭']]){
  const option=create('option','',label);option.value=id;motion.append(option);
 }
 motion.value=document.documentElement.dataset.bubbleMotion;
 motion.onchange=()=>{beauty.motion=motion.value;persist();reply.classList.remove('ep-im-arriving');requestAnimationFrame(()=>requestAnimationFrame(()=>reply.classList.add('ep-im-arriving')))};
 motionRow.append(motion);chat.append(motionRow);body.append(controls,chat);root.append(body);
}
function trackPhoneViewport(){
 const root=document.documentElement, viewport=window.visualViewport;
 const standalone=navigator.standalone===true||matchMedia('(display-mode: standalone)').matches;
 root.toggleAttribute('data-ep-standalone',standalone);
 if(!viewport)return;
 let frame=0, restingHeight=0, width=0, keyboard=false;
 function update(){
  frame=0;
  if(Math.abs(viewport.scale-1)>.03)return;
  const height=viewport.height;
  const editing=document.activeElement?.matches('textarea,input:not([type]),input:is([type=text],[type=search],[type=email],[type=url],[type=password],[type=number],[type=tel]),[contenteditable=true]');
  if(Math.abs(width-viewport.width)>2){width=viewport.width;restingHeight=height;keyboard=false}
  const layoutHeight=Math.max(restingHeight,root.clientHeight);
  keyboard=(editing||keyboard)&&layoutHeight-height>100;
  if(!editing&&!keyboard)restingHeight=height;
  root.toggleAttribute('data-ep-keyboard',keyboard);
  const top=Math.max(0,viewport.offsetTop);
  root.style.setProperty('--ep-visual-height',height+'px');
  root.style.setProperty('--ep-dialog-bottom',Math.max(0,window.innerHeight-height-top)+'px');
  root.style.setProperty('--ep-visual-top',(keyboard?Math.max(0,viewport.offsetTop):0)+'px');
 }
 function schedule(){if(!frame)frame=requestAnimationFrame(update)}
 viewport.addEventListener('resize',schedule,{passive:true});
 viewport.addEventListener('scroll',schedule,{passive:true});
 for(const event of ['pageshow','resize','orientationchange'])window.addEventListener(event,schedule);
 document.addEventListener('focusin',schedule);
 document.addEventListener('focusout',schedule);
 update();
}
let incomingDialog=null,checkingCalls=false,callAudio=null;
function unlockCallAudio(){
 const Audio=window.AudioContext||window.webkitAudioContext;
 if(!Audio||callAudio?.state==='running')return;
 try{
  callAudio??=new Audio();
  void callAudio.resume().catch(()=>{});
 }catch{}
}
function ringIncomingCall(){
 if(callAudio?.state!=='running')return;
 try{
  for(const delay of [0,.28]){
   const tone=callAudio.createOscillator(), volume=callAudio.createGain();
   const start=callAudio.currentTime+delay;
   tone.frequency.value=520;tone.connect(volume);volume.connect(callAudio.destination);
   volume.gain.setValueAtTime(.001,start);
   volume.gain.exponentialRampToValueAtTime(.12,start+.025);
   volume.gain.exponentialRampToValueAtTime(.001,start+.2);
   tone.onended=()=>{tone.disconnect();volume.disconnect()};
   tone.start(start);tone.stop(start+.21);
  }
 }catch{}
}
async function checkIncomingCalls(){
 const relay=window.EmoiRelay,messageApp=window.EmoiMessageApp;
 if(!relay?.enabled||document.hidden||incomingDialog||checkingCalls||messageApp?.isInCall())return;
 checkingCalls=true;
 try{
  const {invite}=await relay.request('/emoi/v2/call-inbox',{timeout:4000,cache:'no-store'});
  if(!invite||document.hidden||incomingDialog||messageApp?.isInCall())return;
  if(!contacts.some(contact=>contact.id===invite.contact_id))await syncRemote();
  const person=contacts.find(contact=>contact.id===invite.contact_id);
  if(!person||document.hidden||messageApp?.isInCall())return;
  const banner=create('aside','ep-call-banner');incomingDialog=banner;
  banner.setAttribute('aria-label','应用内来电');
  const head=create('div','ep-call-banner-info');
  const avatar=create('span','ep-call-banner-avatar',invite.name.slice(0,1));
  const caller=create('div','ep-call-banner-caller');caller.setAttribute('role','status');
  const heading=create('strong','',invite.name);
  const label=invite.mode==='video'?'视频来电':'语音来电';
  const copy=create('p','',invite.trigger==='owner_request'?label+' · 应你的请求':label);
  caller.append(heading,copy);head.append(avatar,caller);
  const controls=create('div','ep-call-banner-controls');
  const compact=actionButton('展开来电','phone',()=>collapse(false),'ep-call-banner-compact');
  compact.append(create('span','',invite.name+' · '+label));compact.hidden=true;
  let expiry,ringing;
  function closeBanner(){
   clearTimeout(expiry);clearInterval(ringing);
   if(banner.hasAttribute('popover'))banner.hidePopover();
   banner.remove();
   if(incomingDialog===banner)incomingDialog=null;
  }
  function collapse(hidden){
   clearInterval(ringing);
   head.hidden=hidden;controls.hidden=hidden;compact.hidden=!hidden;
   banner.toggleAttribute('data-compact',hidden);
   (hidden?compact:hide).focus({preventScroll:true});
  }
  const answer=async action=>{
   accept.disabled=true;decline.disabled=true;hide.disabled=true;
   clearInterval(ringing);
   try{
    await relay.json('/emoi/v2/call-inbox/'+encodeURIComponent(invite.id),'PATCH',{action});
    closeBanner();
    if(action==='accept'&&!messageApp.isInCall()){
     remote.direct.set(person.id,invite.conversation_id);
     openContactConversation(person.id);
     messageApp.startCall(person,invite.mode,'/emoi/v2/conversations/'+encodeURIComponent(invite.conversation_id)+'/messages');
    }
   }catch(error){
    if(error.status===409){closeBanner();return}
    copy.textContent=error.message;accept.disabled=false;decline.disabled=false;hide.disabled=false;
   }
  };
  const hide=actionButton('隐藏来电','mute',()=>collapse(true),'ep-call-banner-hide');
  hide.append(create('span','','隐藏'));
  const decline=actionButton('拒接','phone',()=>void answer('decline'),'ep-call-banner-answer ep-call-banner-decline');
  const accept=actionButton('接听',invite.mode==='video'?'camera':'phone',()=>void answer('accept'),'ep-call-banner-answer ep-call-banner-accept');
  controls.append(hide,decline,accept);banner.append(head,controls,compact);
  banner.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();collapse(true)}});
  if(typeof banner.showPopover==='function')banner.setAttribute('popover','manual');
  document.body.append(banner);
  if(banner.hasAttribute('popover')){
   try{banner.showPopover()}catch{banner.removeAttribute('popover')}
  }
  void window.EmoiAvatars?.paint(avatar,person.id,person.profile?.avatar);
  expiry=setTimeout(closeBanner,Math.max(0,invite.remaining_seconds!=null?invite.remaining_seconds*1000:Date.parse(invite.created_at)+90000-Date.now()));
  ringIncomingCall();ringing=setInterval(ringIncomingCall,2700);
 }catch(error){console.debug('Émoi 来电暂不可读取：',error.message)}
 finally{checkingCalls=false}
}
function init(){
 const artButton=$('#emoiSwitchToPhone');
 if(artButton)artButton.addEventListener('click',()=>setMode('phone'));
 const back=document.createElement('button');back.id='epLegacyHome';back.type='button';back.setAttribute('aria-label','返回 Émoi 首页');
 back.innerHTML=icon('back');back.addEventListener('click',openHome);
 document.querySelector('#app .topbar')?.prepend(back);
 applyBeauty();trackPhoneViewport();installDialogs();setMode(mode);
 updateClock();setInterval(updateClock,60000);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)updateClock()});
 for(const dlg of ['workspaceDialog','wrenRoom']){
 document.getElementById(dlg)?.addEventListener('close',()=>{if(screen==='home')window.EmoiWallpapers?.activate('page:home')});
 }
 window.addEventListener('emoi-ui-mode',e=>setMode(e.detail?.mode));
 const refreshRegistry=()=>{
  void syncRemote();
  if(window.EmoiRelay?.enabled)void window.EmoiMessageApp?.syncStickers().catch(()=>{});
  void window.EmoiModelConnections?.load().catch(()=>{});
 };
 window.addEventListener('emoi-connected',()=>{refreshRegistry();void checkIncomingCalls()});
 window.addEventListener('online',refreshRegistry);
 window.addEventListener('emoi-ob-binding-changed',()=>void syncRemote());
 if(window.EmoiRelay?.enabled){refreshRegistry();void checkIncomingCalls()}
 window.addEventListener('emoi-call-available',()=>void checkIncomingCalls());
 document.addEventListener('pointerdown',unlockCallAudio,{passive:true});
 setInterval(()=>void checkIncomingCalls(),2500);
 document.addEventListener('visibilitychange',()=>void checkIncomingCalls());
}
function shareWorkspaceAttachment(panel,attachment){
 const u=spaceActions();
 const closeCinema=()=>{const workspace=$('#workspaceDialog');if(workspace.open)workspace.close()};
 window.EmoiHomeActivities.shareInMessage(panel,{
  ...u,
  openContactConversation(...args){closeCinema();u.openContactConversation(...args)},
  openGroupConversation(...args){closeCinema();u.openGroupConversation(...args)},
 },'分享「'+attachment.title+'」',attachment,{el:create,button:(label,action)=>{
  const item=create('button','soft-button',label);item.type='button';item.onclick=action;return item;
 }});
}
window.EmoiUiMode={openSpace,openArtRail,openBeauty(){const workspace=$('#workspaceDialog');if(workspace.open)workspace.close();openBeauty()},setMode,getMode:()=>mode,openHome,openApp,openOb,shareWorkspaceAttachment};
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
