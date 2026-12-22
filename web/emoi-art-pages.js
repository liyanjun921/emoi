/* Art surfaces over the shared workspace, settings and MCP configuration. */
(()=>{
'use strict';
const app=()=>window.EmoiApp;
const relay=()=>window.EmoiRelay;
const storedLinks='emoi-repository-links-v1';
const categories=[
 ['mcp','MCP 接口','connect'],['project','GitHub 收藏','apps'],['theme','美化 / 主题','photo'],
 ['plugin','插件 / 扩展','sparkle'],['other','其他资源','bookcase'],
];
function press(u,label,fn,cls='ep-glass-button'){
 const button=u.create('button',cls,label);button.type='button';button.onclick=fn;return button;
}
function glyph(u,name){const node=u.create('span','ep-art-glyph');node.innerHTML=u.icon(name);return node}
function title(u,heading,back,...actions){
 const header=u.create('header','ep-editorial-head');
 const labels=u.create('div','ep-editorial-title');labels.append(u.create('h1','',heading));
 if(back)header.append(u.actionButton('返回','back',back,'ep-art-round'));
 header.append(labels,...actions);return header;
}
function nav(u,active){
 const bar=u.create('nav','ep-art-dock ep-art-only');bar.setAttribute('aria-label','主要页面');
 for(const [key,label,icon] of [['home','首页','room'],['chat','消息','chat'],['room','Room','heart'],['calendar','日历','calendar'],['settings','设置','settings']]){
  const button=u.actionButton(label,icon,()=>u.openApp(key),'ep-dock-tab');
  button.append(u.create('span','',label));
  if(active===key)button.setAttribute('aria-current','page');
  bar.append(button);
 }
 return bar;
}
function searchInput(u,label){
 const field=u.create('input','ep-art-search');field.type='search';field.placeholder=label;field.setAttribute('aria-label',label);return field;
}
function calendar(root,u){
 root.className='ep-view ep-editorial-page ep-art-calendar';
 const bar=u.create('div','ep-art-utilities');bar.hidden=true;
 const results=u.create('div','ep-art-calendar-results');results.hidden=true;
 const search=searchInput(u,'搜索日程和提醒');
 const searchButton=u.actionButton('搜索','search',()=>{
  bar.hidden=!bar.hidden;if(!bar.hidden)search.focus();else results.hidden=true;
 },'ep-art-round');
 const add=u.actionButton('新建','plus',()=>picker.showModal(),'ep-art-round');
 root.append(title(u,'日历',null,searchButton,add));
 bar.append(search);root.append(bar);
 const scroll=u.create('div','ep-editorial-scroll');
 const calendarHost=u.create('div','ep-art-calendar-grid');
 scroll.append(results);window.EmoiAionsHome?.mount(scroll,'schedule');
 scroll.append(calendarHost);root.append(scroll,nav(u,'calendar'));
 const calendar=app().mountArtCalendar(calendarHost,bar);
 search.oninput=()=>{
  const query=search.value.trim();results.hidden=!query;results.replaceChildren();
  if(!query)return;
  const rows=calendar.search(query);
  for(const row of rows)results.append(u.listItem(row.id,row.title,row.data?.date||row.data?.due||'',row.kind==='todo'?'checklist':'calendar',()=>calendar.open(row)));
  if(!rows.length)results.append(u.create('p','ep-art-empty','没有匹配的日程或提醒。'));
 };
 const picker=u.create('dialog','ep-art-choice');
 picker.setAttribute('aria-label','日历新建');
 for(const [label,edit] of [['新建日程',calendar.addEvent],['新建提醒',calendar.addTodo],['取消',()=>{}]]){
  picker.append(press(u,label,()=>{picker.close();edit()}));
 }
 root.append(picker);
}
function settings(root,u){
 root.className='ep-view ep-editorial-page ep-art-settings';
 const search=searchInput(u,'搜索设置');search.hidden=true;
 root.append(title(u,'设置',u.openHome,u.actionButton('搜索设置','search',()=>{
  search.hidden=!search.hidden;
  if(!search.hidden)search.focus();else{search.value='';search.dispatchEvent(new Event('input'))}
 },'ep-art-round')));
 const scroll=u.create('div','ep-editorial-scroll');scroll.append(search);
 const hero=u.create('section','ep-settings-brand');
 const cover=u.create('div','ep-settings-cover');cover.setAttribute('aria-hidden','true');
 const identity=u.create('div');identity.append(u.create('strong','','Émoi'));
 const mode=u.create('div','ep-art-segment');
 const art=press(u,'艺术模式',()=>{},'');art.setAttribute('aria-pressed','true');
 mode.append(art,press(u,'小手机',u.toggleMode,''));identity.append(mode);
 hero.append(cover,identity);scroll.append(hero);
 const open=id=>()=>u.openConnection(id);
 const groups=[
  ['模型与接口','connect',[
   ['api','API 接口','连接私人服务器','connect',open('#connectionForm')],
   ['models','模型设置','OpenAI / Claude / 自定义','apps',open('#modelConnections')],
   ['budget','请求参数','历史、图片与工具预算','settings',open('#contextForm')]]],
  ['AI 与角色','contacts',[
   ['characters','角色管理','联系人与独立档案','contacts',u.openContacts],
   ['owner-profile','我的资料','称呼、交流偏好与共享范围','contacts',u.openOwnerProfile],
   ['memory','记忆与长期记忆','OB 共享记忆','memory',()=>u.openOb()],
   ['capabilities','工具与能力','联系人权限与执行记录','settings',u.openCapabilities],
   ['worldbooks','世界书','全局与联系人条目','reading',u.openWorldbooks]]],
  ['个性化','sparkle',[
   ['appearance','主题与外观','壁纸和玻璃效果','photo',u.openBeauty],
   ['inbox','通知中心','家庭提醒','calendar',()=>u.openApp('inbox')],
   ['notifications','通知与提醒','离线推送与追发','calendar',u.openMessageSettings],
   ['voice','声音','MiniMax / ElevenLabs','activity',open('#speechForm')]]],
  ['数据与连接','bookcase',[
   ['backup','数据备份与同步','本地导出 / 导入','bookcase',open('#exportDeviceButton')],
   ['repository','仓库','MCP 和插件资源','apps',()=>u.openApp('repo')]]],
 ];
 const sections=[];
 for(const [label,icon,items] of groups){
  const section=u.create('section','ep-art-settings-group');
  const heading=u.create('h2');heading.append(glyph(u,icon),u.create('span','',label));
  const rows=u.create('div','ep-art-settings-rows');section.append(heading,rows);
  for(const data of items)rows.append(u.listItem(...data));
  sections.push(section);scroll.append(section);
 }
 search.oninput=()=>{
  const query=search.value.trim().toLocaleLowerCase();hero.hidden=Boolean(query);
  for(const section of sections){
   const rows=[...section.querySelectorAll('.ep-list-row')];
   for(const row of rows)row.hidden=Boolean(query)&&!(section.querySelector('h2').textContent+' '+row.textContent).toLocaleLowerCase().includes(query);
   section.hidden=rows.every(row=>row.hidden);
  }
 };
 window.EmoiAionsHome?.mount(scroll,'settings');
 root.append(scroll,nav(u,'settings'));
}
function readLinks(){
 try{
  const rows=JSON.parse(localStorage.getItem(storedLinks)||'[]');
  return Array.isArray(rows)?rows.filter(row=>row&&typeof row.title==='string'&&safeLink(row.url)&&categories.some(([id])=>id===row.kind&&id!=='mcp')):[];
 }catch{return []}
}
function safeLink(value){
 try{const url=new URL(value);return ['http:','https:'].includes(url.protocol)&&!url.username&&!url.password?url.href:''}catch{return ''}
}
function repository(root,u){
 root.className='ep-view ep-editorial-page ep-art-repository';
 const search=searchInput(u,'搜索仓库');
 const add=u.actionButton('添加到仓库','plus',()=>edit(), 'ep-repo-add ep-art-round');
 root.append(title(u,'仓库',u.openHome,
  u.actionButton('搜索仓库','search',()=>{search.hidden=!search.hidden;if(!search.hidden)search.focus();else{search.value='';paint()}},'ep-art-round'),
  u.actionButton('备份与导入','bookcase',()=>u.openConnection('#exportDeviceButton'),'ep-art-round')));
 const scroll=u.create('div','ep-editorial-scroll');
 const folders=u.create('div','ep-repo-folders');
 const tools=u.create('div','ep-repo-tools');
 const filters=u.create('div','ep-repo-filters');
 const list=u.create('div','ep-repo-list');
 const status=u.create('p','ep-art-empty');status.setAttribute('role','status');
 search.hidden=true;search.oninput=()=>paint();
 scroll.append(search,folders,tools,filters,status,list);root.append(scroll,add);
 let links=readLinks(),servers=[],filter='all',favorites=false,grid=false,ascending=false,editing=null;
 const connected=Boolean(relay()?.enabled);
 const sync=press(u,'刷新',refresh);
 const saved=press(u,'我的收藏',()=>{favorites=!favorites;paint()});
 const layout=u.actionButton('切换资源布局','apps',()=>{grid=!grid;paint()},'ep-glass-button');
 const sort=press(u,'最近添加',()=>{ascending=!ascending;paint()});
 tools.append(saved,sync,press(u,'备份与导入',()=>u.openConnection('#exportDeviceButton')));
 const dialog=u.create('dialog','ep-art-choice ep-repo-editor');
 dialog.setAttribute('aria-label','仓库资源');
 const form=u.create('form');
 const editTitle=u.create('h2','','添加资源');form.append(editTitle);
 function input(label,field,kind){
  const row=u.create('label','',label);const node=u.create(kind==='select'?'select':'input');
  if(kind!=='select')node.type=kind;
  node.name=field;row.append(node);form.append(row);return [row,node];
 }
 const [,type]=input('分类','kind','select');for(const [id,label] of categories)type.add(new Option(label,id));
 const [,name]=input('名称','title','text');name.required=true;name.maxLength=100;
 const [,url]=input('地址','url','url');url.required=true;url.maxLength=1000;
 const [authRow,auth]=input('Authorization（可留空）','auth','password');auth.autocomplete='off';
 const [about,description]=input('说明','description','text');description.maxLength=220;
 const message=u.create('p','ep-art-empty');message.setAttribute('role','status');form.append(message);
 const buttons=u.create('div','ep-repo-form-actions');
 const save=u.create('button','ep-glass-button','保存');save.type='submit';
 buttons.append(press(u,'取消',()=>dialog.close()),save);form.append(buttons);dialog.append(form);root.append(dialog);
 function setFields(){
  const isMcp=type.value==='mcp';authRow.hidden=!isMcp;about.hidden=isMcp;
  if(isMcp)name.pattern='[A-Za-z0-9_\\-]+';else name.removeAttribute('pattern');
  save.textContent=isMcp?'连接 MCP':'保存资源';
 }
 type.onchange=setFields;
 function edit(row=null){
  form.reset();editing=row;message.textContent='';editTitle.textContent=row?'编辑资源':'添加资源';
  type.value=row?.kind||(filter==='all'?'plugin':filter);type.options[0].disabled=Boolean(row);
  name.value=row?.title||'';url.value=row?.url||'';description.value=row?.description||'';setFields();dialog.showModal();
 }
 function write(next){localStorage.setItem(storedLinks,JSON.stringify(next));links=next;paint()}
 form.onsubmit=async event=>{
  event.preventDefault();message.textContent='';save.disabled=true;
  try{
   const address=safeLink(url.value);if(!address)throw new Error('请输入有效的 HTTP 或 HTTPS 地址。');
   const label=name.value.trim();if(!label)throw new Error('请输入名称。');
   if(type.value==='mcp'){
    if(!connected)throw new Error('请先在设置里连接 Émoi 私人服务器。');
    await relay().json('/app/loop/mcp','POST',{name:label,transport:'http',url:address,headers:auth.value.trim()?{Authorization:auth.value.trim()}:{},enabled:true});
    auth.value='';filter='mcp';favorites=false;void refresh();
   }else{
    const item={...editing,id:editing?.id||crypto.randomUUID(),title:label,kind:type.value,url:address,description:description.value.trim(),at:editing?.at||new Date().toISOString()};
    filter=item.kind;favorites=false;write([item,...links.filter(row=>row.id!==item.id)]);
   }
   dialog.close();
  }catch(error){message.textContent=error.message}
  finally{save.disabled=false}
 };
 async function refresh(){
  if(!connected){status.textContent='连接私人服务器后可管理 MCP。';return}
  sync.disabled=true;
  try{
   const result=await relay().request('/app/loop/mcp');servers=result.servers||[];
   status.textContent=result.available?'':'服务器未安装 MCP 客户端';paint();
  }catch(error){status.textContent=error.message}
  finally{sync.disabled=false}
 }
 async function serverAction(button,row,remove){
  if(remove&&!confirm('移除 MCP「'+row.name+'」？'))return;
  button.disabled=true;
  try{
   const path='/app/loop/mcp/'+encodeURIComponent(row.name);
   if(remove)await relay().request(path,{method:'DELETE'});else await relay().json(path+'/reconnect','POST',{});
   await refresh();
  }catch(error){status.textContent=error.message}
  finally{button.disabled=false}
 }
 function paint(){
  folders.replaceChildren();filters.replaceChildren();list.replaceChildren();
  const all=[...servers.map(row=>({...row,kind:'mcp',title:row.name})),...links];
  for(const [id,label,icon] of categories){
   const button=press(u,'',()=>{filter=filter===id?'all':id;favorites=false;paint()},'ep-repo-folder');
   button.setAttribute('aria-pressed',String(filter===id));const art=u.create('span','ep-folder-glass');art.append(glyph(u,icon));
   button.append(art,u.create('strong','',label),u.create('small','',String(all.filter(row=>row.kind===id).length)));folders.append(button);
  }
  saved.setAttribute('aria-pressed',String(favorites));layout.setAttribute('aria-pressed',String(grid));
  sort.textContent=ascending?'最早添加':'最近添加';
  for(const [id,label] of [['all','全部'],['mcp','MCP'],['project','项目'],['theme','主题'],['plugin','插件'],['other','其他']]){
   const button=press(u,label,()=>{filter=id;paint()});button.setAttribute('aria-pressed',String(filter===id));filters.append(button);
  }
  filters.append(sort,layout);
  list.classList.toggle('is-grid',grid);
  const query=search.value.trim().toLocaleLowerCase();
  const shown=all.filter(row=>(filter==='all'||filter===row.kind)&&(!favorites||row.favorite)&&
   (row.title+' '+(row.description||'')).toLocaleLowerCase().includes(query))
   .sort((a,b)=>(ascending?1:-1)*String(a.at||'').localeCompare(String(b.at||'')));
  for(const row of shown){
   const card=u.create('article','ep-repo-card');
   const [,,icon]=categories.find(([kind])=>kind===row.kind);
   const cover=u.create('div','ep-repo-cover');cover.append(glyph(u,icon));
   const copy=u.create('div','ep-repo-copy');
   const label=row.kind==='mcp'?u.create('strong','',row.title):u.create('a','',row.title);
   if(row.kind!=='mcp'){label.href=safeLink(row.url);label.target='_blank';label.rel='noopener noreferrer';}
   copy.append(label);
   copy.append(u.create('small','',row.kind==='mcp'?(row.status||'未连接')+' · '+(row.tools?.length||0)+' 个工具':row.description||new URL(row.url).hostname));
   const actions=u.create('div','ep-repo-row-actions');
   if(row.kind==='mcp'){
    for(const [label,remove] of [['重连',false],['移除',true]]){
     const button=press(u,label,()=>void serverAction(button,row,remove));actions.append(button);
    }
   }else{
    const star=u.actionButton(row.favorite?'取消收藏':'收藏','sparkle',()=>write(links.map(item=>item.id===row.id?{...item,favorite:!item.favorite}:item)),'ep-glass-button');
    star.setAttribute('aria-pressed',String(Boolean(row.favorite)));
    actions.append(star,u.actionButton('编辑','more',()=>edit(row),'ep-glass-button'),
     u.actionButton('移除','x',()=>{if(confirm('移除「'+row.title+'」？'))write(links.filter(item=>item.id!==row.id))},'ep-glass-button'));
   }
   card.append(cover,copy,actions);list.append(card);
  }
  if(!shown.length)list.append(u.create('p','ep-art-empty',query?'没有匹配的资源。':favorites?'还没有收藏。':'这一栏还没有资源。'));
 }
 paint();if(connected)void refresh();else status.textContent='连接私人服务器后可管理 MCP。';
}
function finishHome(root,u){
 const clock=root.querySelector('.ep-art-clock');
 if(clock?.children.length>1)clock.prepend(clock.lastElementChild);
 for(const grid of root.querySelectorAll('.ep-art-launcher,.ep-flat-quick,.ep-flat-grid'))grid.classList.add('ep-aion-desktop-grid');
 if(!root.querySelector('.ep-art-dock'))root.append(nav(u,'home'));
 root.classList.add('ep-aion-desktop');
}
window.EmoiArtPages={title,nav,calendar,settings,repository,finishHome};
})();
