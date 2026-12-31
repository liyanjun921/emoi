/* Historical records are copied into the normal Émoi workspace on request. */
(() => {
'use strict';
const base='/emoi/aionshome';
const kinds={journal:['journal','日记'],reading:['book','书籍正文'],memo:['memo','私密备忘']};
const {groups={},icons={}}=window.EmoiAionsCatalog||{};
const labels=Object.assign({},...Object.values(groups));
const routes={
 journal:'diary',reading:'reading',memo:'memory',memory:'memory memory-compression',moments:'moments',
 wish:'wishes',gift:'gift',ingredient:'kitchen',track:'music-station music-box',scene:'theater',theater:'theater',
 english_pack:'english-corner',date_scene:'date-theater',doodle:'doodle-board',routine:'schedule',schedule:'schedule',
 family:'family-dynamics',pet:'pet',guestbook:'lounge-board lounge-friends',wallet:'fund',mood:'heart-whispers',
 worldbooks:'worldbook',contacts:'user-profile qq-social',albums:'album',health:'health',fund:'fund',
 taobao:'taobao',xiaohongshu:'xhs-lite xhs-lite-logs','qq-groups':'qq-social','guest-visits':'lounge-friends',
 'image-studio':'image-studio',study:'reading theater english-corner',world:'family-dynamics kitchen',
 room:'toys toys/ankni toys/sosexy toys/svakom hug',settings:'settings capabilities usage repair wallpaper tts-test',
 devices:'location camera activity-logs monitor-logs app-supervision',story:'theater',play:'playground music-station music-box playground/explore',
 tabletop:'undercover ghost-forest doudizhu liars-dice texas-holdem seeky billiards',
 messages:'chat chatroom heart-whispers'
};
const feeds={family:'family',moments:'moments',journal:'journal',reading:'reading',memo:'memo',wish:'wish',
 gift:'gift',ingredient:'ingredient',routine:'routine',schedule:'routine',track:'track',albums:'albums',mood:'heart',
 play:'composition',messages:'heart'};
const hints={family:'近 30 天的朋友圈、日记与礼物',routine:'今天的安排',track:'原版曲库',composition:'原版作品',heart:'原版心语'};
function artwork(path){
 if(!icons[path])return null;
 const img=node('img');img.src='data:image/webp;base64,'+icons[path][1];img.alt='';img.width=img.height=28;return img;
}
function keywords(path){return [labels[path],icons[path]?.[0],path,path==='/toys'?'蓝牙 BLE 密语时刻':''].join(' ').toLowerCase()}
function livePanel(source){
 const panel=node('details'),summary=node('summary','原版记录'),list=node('div'),info=node('small');
 let turn=0;
 const update=async()=>{
  if(!panel.open||!panel.isConnected)return;
  const id=++turn;info.textContent='正在同步…';refresh.disabled=true;list.replaceChildren();
  try{
   const data=await window.EmoiRelay.request(base+'/live/'+source,{cache:'no-store'});
   if(id!==turn||!panel.isConnected)return;
   info.textContent=data.items.length?(hints[source]||'原版记录')+' · 显示 '+data.items.length+' 条':'暂无可显示的原版记录';
   for(const row of data.items){
    const entry=node('div'),stamp=row.time?new Date(row.time*1000).toLocaleString('zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'';
    entry.append(node('span',row.text),node('small',[stamp,row.detail].filter(Boolean).join(' · ')));list.append(entry);
   }
  }catch(e){if(id===turn)info.textContent=e.message||'同步失败，请重试'}
  finally{if(id===turn)refresh.disabled=false}
 };
 const refresh=button('刷新',update);
 panel.append(summary,refresh,info,list);panel.refresh=update;
 panel.ontoggle=()=>{if(panel.open)void update();else{turn++;list.replaceChildren();info.textContent=''}};
 return panel;
}
window.addEventListener('emoi-disconnected',()=>document.querySelectorAll('.ep-aions-panel').forEach(n=>n.remove()));
function refreshVisible(){document.querySelectorAll('.ep-aions-panel details[open]').forEach(n=>n.refresh?.())}
window.addEventListener('focus',refreshVisible);
const syncKinds={
 journal:['日记','共享日记的标题和正文。原版心情和 Émoi 日期各自保留。'],
 memo:['私密备忘','只同步正文和完成状态。两边都保存在私密备忘，标题留在 Émoi。'],
 wish:['许愿池','只同步自己未绑定联系人的共享心愿和状态。原版会合并多余空格，进度和日期留在 Émoi。'],
 ingredient:['厨房库存','同步名称、数量、单位和存放位置。写入原版算作手动盘点，会处理同名食材的待确认项。']
};
const states={native:'仅原版',local:'仅 Émoi',link:'内容相同',conflict:'两边不同',pull:'原版有更新',push:'Émoi 有更新'};
const syncPreview=(f,kind)=>{
 if(!f)return '';
 const label={active:kind==='wish'?'待实现':'未完成',completed:'已完成',fulfilled:'已实现',released:'已放下',
  fridge:'冷藏',freezer:'冷冻',pantry:'常温'};
 return f.name?[f.name,f.amount+f.unit,label[f.storage]].join(' · '):
  [f.title,f.content,label[f.status]].filter(Boolean).join('\n');
};
function openSync(initial){
 const dlg=node('dialog'),header=node('header'),tabs=node('div'),hint=node('p'),report=node('p'),
  body=node('section'),search=node('input'),foot=node('footer'),message=node('span');
 dlg.className='ep-aions-sync';
 const close=button('完成',()=>dlg.close()),reload=button('重新核对',()=>void load(kind));
 header.append(node('strong','与原版同步'),close);
 for(const [key,[name]] of Object.entries(syncKinds)){
  const b=button(name,()=>void load(key));b.dataset.source=key;tabs.append(b);
 }
 tabs.className='ep-sync-tabs';tabs.setAttribute('aria-label','同步分类');
 search.type='search';search.placeholder='查找标题或正文';search.setAttribute('aria-label','筛选同步记录');
 report.setAttribute('role','status');message.setAttribute('aria-live','polite');foot.append(message,reload);
 dlg.append(header,tabs,hint,search,report,body,foot);
 let kind=initial,rows=[],serial=0,busy=false,changed=false;
 function lock(flag){
  busy=flag;
  for(const b of dlg.querySelectorAll('button,input'))b.disabled=flag;
 }
 function render(){
  const key=search.value.trim().toLowerCase();
  body.replaceChildren();
  const selected=rows.filter(r=>[r.title,syncPreview(r.local,kind),syncPreview(r.native,kind)].join(' ').toLowerCase().includes(key));
  if(!selected.length){body.append(node('p',key?'没有匹配的记录':'没有待处理的记录'));return}
  let shown=0;
  const more=button('查看更多',draw);
  function draw(){
   more.remove();
   for(const row of selected.slice(shown,shown+24)){
    const card=node('article'),top=node('div'),actions=node('div');
    top.append(node('strong',row.title),node('small',states[row.state]));
    card.append(top);
    for(const [key,title] of [['local','Émoi'],['native','AionsHome']]){
     if(!row[key]||(key==='native'&&row.state==='link'))continue;
     const part=node('details'),text=syncPreview(row[key],kind);
     const bar=node('summary',title+' · '+text.replace(/\s+/g,' ').slice(0,58)+(text.length>58?'…':''));
     part.append(bar,node('p',text));part.open=row.state==='conflict';card.append(part);
    }
    const act=(name,op)=>actions.append(button(name,()=>void commit(row,op,actions)));
    if(row.state==='link')act('关联这两条','link');
    if(['native','pull','conflict'].includes(row.state))act(row.local?'采用原版':'导入 Émoi','pull');
    if(['local','push','conflict'].includes(row.state))act(row.native?'采用 Émoi':'写入原版','push');
    card.append(actions);body.append(card);
   }
   shown+=24;if(shown<selected.length)body.append(more);
  }
  draw();
 }
 async function load(next){
  if(busy)return;
  const ticket=++serial;
  if(kind!==next)search.value='';
  kind=next;rows=[];body.replaceChildren();message.textContent='';
  for(const b of tabs.children)b.setAttribute('aria-pressed',String(b.dataset.source===kind));
  hint.textContent=syncKinds[kind][1]+' 不同步删除。';
  report.textContent='正在对照两边的记录…';search.disabled=true;
  try{
   const data=await window.EmoiRelay.request(base+'/sync/'+kind,{cache:'no-store'});
   if(ticket!==serial||!dlg.open)return;
   rows=data.items;
   report.textContent=rows.length+' 条待核对 · '+data.matched+' 条已同步'+(data.skipped?' · '+data.skipped+' 条不适用或来源缺失':'');
   search.disabled=false;render();
  }catch(e){if(ticket===serial)report.textContent=e.message||'暂时无法核对，请重试'}
 }
 async function commit(row,op,actions){
  if(busy)return;
  const dest=op==='push'?'AionsHome':'Émoi';
  const question=op==='link'?'只关联这两条相同记录，不改动正文。':
   ((row.local&&row.native)?'用所选内容更新 '+dest+' 中的记录。':'将这条记录保存到 '+dest+'。')+
   (kind==='memo'?'仅本人可见。':'保存在对方应用的共享区域。');
  if(!window.confirm(question+'\n\n'+row.title))return;
  lock(true);message.textContent='正在保存…';
  const pos=body.scrollTop;
  try{
   await window.EmoiRelay.json(base+'/sync/'+kind,'POST',{token:row.token,action:op});
   changed=true;
   if(!dlg.open)return;
   lock(false);await load(kind);body.scrollTop=pos;
   message.textContent=op==='link'?'已关联':('已保存到 '+dest);
  }catch(e){message.textContent=e.message||'未确认保存结果，请重新核对';actions.setAttribute('data-error','')}
  finally{lock(false)}
 }
 search.oninput=render;
 const disconnect=()=>dlg.close();
 dlg.oncancel=e=>{if(busy)e.preventDefault()};
 dlg.onclose=()=>{
  serial++;window.removeEventListener('emoi-disconnected',disconnect);dlg.remove();
  if(changed&&window.EmoiRelay?.enabled){window.dispatchEvent(new CustomEvent('emoi-workspace'));refreshVisible()}
 };
 window.addEventListener('emoi-disconnected',disconnect);
 document.body.append(dlg);dlg.showModal();void load(initial);
}
function mount(parent, page){
 if(!parent||!window.EmoiRelay?.enabled||!routes[page]||parent.querySelector('.ep-aions-panel'))return;
 const host=node('div'),links=node('div');host.className='ep-aions-panel';links.className='ep-aions-links';

 for(const item of routes[page].split(' ')){
  const path='/'+item;
  if(!labels[path])continue;
  const label=icons[path]?.[0]||labels[path],b=button('原版 · '+label,()=>directory(path)),img=artwork(path);b.setAttribute('aria-label','原版 · '+label);
  b.dataset.path=path;if(img)b.prepend(img);links.append(b);
 }
 host.append(links);
 if(syncKinds[page]){const sync=button('双向同步',()=>openSync(page));sync.className='ep-sync-open';host.append(sync)}
 if(feeds[page])host.append(livePanel(feeds[page]));
 if(page==='devices')parent.append(host);else parent.prepend(host);
 collect(host,page);
}
function collect(parent,page){
 const source=kinds[page];
 if(!source||!parent||!window.EmoiRelay?.enabled||parent.querySelector('[data-emoi-collect]'))return;
 const button=document.createElement('button');
 button.type='button';
 button.className='soft-button';
 button.dataset.emoiCollect=source[0];
 button.textContent='导入旧'+source[1];
 parent.append(button);
 button.onclick=async()=>{
  button.disabled=true;
  try{
   const result=await window.EmoiRelay.json(base+'/collect/'+source[0],'POST',{});
   await window.EmoiApp.loadWorkspaceRecords();
   window.dispatchEvent(new CustomEvent('emoi-notice',{detail:
    '已导入 '+(result.imported[source[0]]||0)+' 条，已有 '+result.duplicates+' 条，略过 '+result.skipped+' 条。'}));
  }catch(error){window.dispatchEvent(new CustomEvent('emoi-notice',{detail:error.message}))}
  finally{button.disabled=false}
 };
}
async function openImport(){
 const dialog=document.querySelector('#aionsImportDialog');
 if(!dialog.open)dialog.showModal();
 const notice=dialog.querySelector('[data-aions-notice]');
 const input=dialog.querySelector('input');
 const report=dialog.querySelector('[data-aions-report]');
 input.onchange=async()=>{
  const file=input.files[0];if(!file)return;
  report.textContent='';
  if(file.size>8*1024*1024){report.textContent='请选择 8 MB 以内的 AionsHome 资料包。';input.value='';return}
  input.disabled=true;
  try{
   const result=await window.EmoiRelay.request(base+'/import',{method:'POST',body:file});
   const labels={book:'书籍',journal:'日记',memo:'备忘'};
   const copied=Object.entries(result.imported).map(([key,count])=>labels[key]+' '+count+' 条').join('、')||'0 条';
   report.textContent='已导入 '+copied+'，略过重复 '+result.duplicates+' 条。';
   await window.EmoiApp?.loadWorkspaceRecords();
  }catch(error){report.textContent=error.message}
  finally{input.disabled=false;input.value=''}
 };
 input.disabled=!window.EmoiRelay?.enabled;
 notice.textContent=input.disabled?'请先连接私人服务器。':'';
}
document.querySelectorAll('[data-aions-import]').forEach(node=>node.onclick=()=>void openImport());
const node=(tag,text)=>{const n=document.createElement(tag);if(text)n.textContent=text;return n};
const button=(label,fn)=>{const b=node('button',label);b.type='button';b.onclick=fn;return b};
function directory(initialPath){
 const dlg=node('dialog'),head=node('header'),list=node('div'),title=node('strong','AionsHome 原版应用');
 dlg.className='ep-native';list.className='ep-native-list';
 let frame=null,expected='',timer,serial=0;
 const close=()=>dlg.close();
 const leave=()=>frame&&!initialPath?reset():close();
 const back=button('返回',leave);
 const separate=button('独立打开',()=>{});separate.hidden=true;
 head.append(back,title,separate,button('关闭',close));dlg.append(head,list);
 const notice=node('p','正在连接原版服务…');list.append(notice);
 function reset(){
  serial++;clearTimeout(timer);frame?.remove();frame=null;expected='';list.hidden=false;
  separate.hidden=true;title.textContent='AionsHome 原版应用';
 }
 const message=e=>{
  if(!frame||e.source!==frame.contentWindow||e.origin!==expected)return;
  if(e.data?.type==='emoi-aion-close')leave();
  if(e.data?.type==='emoi-aion-ready'){
   clearTimeout(timer);e.source.postMessage({type:'emoi-aion-theme',dark:document.body.dataset.dark==='true'},expected);
  }
 };
 async function launch(path,label,embedded=true){
  const i=++serial;
  const target='aion'+crypto.randomUUID().replaceAll('-','');
  const win=embedded?null:window.open('about:blank',target);
  if(!embedded&&!win){notice.textContent='浏览器阻止了打开新窗口，请允许弹出窗口。';return}
  if(win)win.opener=null;
  try{
   const ticket=await window.EmoiRelay.json(base+'/launch','POST',{path,embedded});
   if(i!==serial||!dlg.open){win?.close();return}
   const url=new URL(ticket.url);
   if(url.protocol!=='https:'||url.pathname!=='/__emoi/session')throw Error('原版服务地址无效');
   if(embedded){
    expected=url.origin;title.textContent=label;list.hidden=true;
    frame=node('iframe');frame.name=target;frame.title=label;frame.allow='fullscreen; autoplay'+(path==='/camera'?'; camera; microphone':'');
    dlg.append(frame);separate.hidden=false;separate.onclick=()=>launch(path,label,false);
    timer=setTimeout(()=>{if(frame)title.textContent='加载较慢，可独立打开'},12000);
   }
   const f=node('form'),hidden=node('input');f.method='POST';f.action=url.href;f.target=win?'_self':target;
   hidden.type='hidden';hidden.name='ticket';hidden.value=ticket.ticket;f.append(hidden);(win?win.document.body:dlg).append(f);f.submit();f.remove();
  }catch(e){win?.close();reset();notice.textContent=e.message;list.scrollTop=0}
 }
 window.addEventListener('message',message);
 window.addEventListener('emoi-disconnected',close);
 dlg.onclose=()=>{refreshVisible();reset();window.removeEventListener('message',message);window.removeEventListener('emoi-disconnected',close);dlg.remove()};
 document.body.append(dlg);dlg.showModal();
 if(!window.EmoiRelay?.enabled){notice.textContent='先在设置里连接私人服务器，再打开原版应用。';return}
 window.EmoiRelay.request(base).then(s=>{
  if(!s.installed)throw Error('当前服务器尚未安装 AionsHome。');
  const q=node('input');q.type='search';q.placeholder='搜索原版功能，如厨房、位置、设备';q.setAttribute('aria-label','搜索原版应用');
  notice.textContent='原版使用独立的角色、记录和设置。日常私聊、群聊和 OB 记忆请从 Émoi 的会话进入。';
  list.prepend(q);list.append(button('打开 AionsHome 原版桌面',()=>launch('/','原版桌面')));
  const sync=button('双向同步 · 日记、备忘、心愿、库存',()=>openSync('journal'));sync.className='ep-sync-open';list.append(sync);
  const empty=node('p','没有匹配的功能');empty.hidden=true;list.append(empty);
  for(const [group,items] of Object.entries(s.groups)){
   const section=node('section');section.append(node('h3',group));
   for(const [path,label] of Object.entries(items)){
    const b=button(label,()=>launch(path,label));b.dataset.path=path;const img=artwork(path);if(img)b.prepend(img);section.append(b);
   }
   list.append(section);
  }
  if(initialPath){
   const record=Object.values(s.groups).find(group=>Object.hasOwn(group,initialPath));
   if(record)void launch(initialPath,record[initialPath]);else notice.textContent='当前原版服务没有这个功能。';
  }
  q.oninput=()=>{const key=q.value.trim().toLowerCase();let hits=0;
   for(const part of list.querySelectorAll('section')){
    let any=false;
    for(const b of part.querySelectorAll('button')){
     b.hidden=!(part.firstChild.textContent+b.textContent+keywords(b.dataset.path)).toLowerCase().includes(key);
     if(!b.hidden){hits++;any=true}
    }part.hidden=!any;
   }empty.hidden=hits>0;
  };
 }).catch(e=>notice.textContent=e.message);
}

window.EmoiAionsHome={mount,openImport,directory,groups,artwork,keywords};
})();
