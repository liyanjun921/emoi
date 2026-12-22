/* Émoi V0.5. Echo relay and room engine; independently implemented fang-claude
   drawer, layered pages, two-row composer and shared-room feature patterns. */
(()=>{'use strict';
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const relay=window.EmoiRelay,rich=window.EmoiRich;
const DATA_KEY='emoi-v05-data',PREF_KEY='emoi-v05-preferences',DRAFT_KEY='emoi-v05-drafts';
const roomNames={gpt:'GPT',claude:'Claude',group:'我们仨'};
const scopes={shared:'共享',gpt:'GPT 私有',claude:'Claude 私有',group:'群聊共同'};
const pages={memory:['记忆','THE THINGS WE KEEP'],todo:['待办','THINGS TO DO'],calendar:['日历','DAYS, TOGETHER'],journal:['日记','SMALL DAYS, KEPT'],whisper:['悄悄话','WORDS LEFT QUIETLY'],reading:['共读','ON THE SAME PAGE'],cinema:['一起看电影','OPEN WATCH CINEMA'],report:['日报','THE DAILY EDITION'],health:['健康','A LITTLE CARE'],repo:['仓库','BEHIND OUR SPACE'],appearance:['外观','WATER LIGHT'],search:['搜索','FIND A MOMENT'],capacity:['上下文与用量','CONTEXT & USAGE']};
const paths={film:'M3 4h18v16H3ZM7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4',menu:'M4 7h16M4 12h16M4 17h16',more:'M5 12h.01M12 12h.01M19 12h.01',close:'m6 6 12 12M18 6 6 18',back:'m14 5-7 7 7 7',right:'m9 5 7 7-7 7',down:'m7 10 5 5 5-5',up:'M12 19V5m-6 6 6-6 6 6',plus:'M12 5v14M5 12h14',chat:'M20 11.5a8 8 0 0 1-11.5 7.2L4 20l1.3-4.5A8 8 0 1 1 20 11.5Z',spark:'m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z',check:'M20 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h9m-7 7 4 4L21 4',calendar:'M5 5h14v15H5ZM8 3v4m8-4v4M5 10h14',pen:'m5 15-1 5 5-1L20 8l-4-4Zm9-9 4 4',heart:'M20 5a5 5 0 0 0-8 1 5 5 0 0 0-8-1C0 10 8 17 12 20c4-3 12-10 8-15Z',book:'M12 6C9 4 5 4 3 5v14c3-1 6-1 9 1m0-14c3-2 7-2 9-1v14c-3-1-6-1-9 1V6Z',paper:'M6 3h8l5 5v13H6Zm8 0v6h5M9 13h7m-7 4h7',activity:'M2 12h5l3-8 4 16 3-8h5',code:'m8 5-6 7 6 7m8-14 6 7-6 7m-3-16-2 18',sun:'M12 3v2m0 14v2M3 12h2m14 0h2M5.6 5.6 7 7m10 10 1.4 1.4M5.6 18.4 7 17m10-10 1.4-1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',settings:'M4 7h16M4 17h16M8 4v6m8 4v6',search:'M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Zm-1 5 5 5',mic:'M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0Zm-3 6a6 6 0 0 0 12 0M12 17v4m-3 0h6',image:'M3 4h18v16H3Zm0 13 6-6 5 5 3-3 4 4M8 8h.01',camera:'M3 7h4l2-3h6l2 3h4v14H3Zm13 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',copy:'M9 8h12v13H9ZM5 16H3V3h12v2'};
const icon=n=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+(paths[n]||paths.spark)+'"/></svg>';
function fillIcons(root=document){$$('[data-icon]',root).forEach(e=>e.innerHTML=icon(e.dataset.icon))}
function el(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n}
function button(text,fn,cls='soft-button'){const b=el('button',cls,text);b.type='button';b.onclick=fn;return b}
function read(key,fallback){try{const d=JSON.parse(localStorage.getItem(key));return d&&typeof d==='object'?d:structuredClone(fallback)}catch{return structuredClone(fallback)}}
const empty={messages:{gpt:[],claude:[],group:[]},memories:[],workspace:[],imports:[]};
let data=read(DATA_KEY,read('emoi-v03-data',empty));if(!data.messages||typeof data.messages!=='object')data.messages={};
for(const room of Object.keys(roomNames)){if(!Array.isArray(data.messages[room]))data.messages[room]=[];data.messages[room].forEach((m,i)=>m.id=m.id||'legacy-'+room+'-'+i)}
for(const key of ['memories','workspace','imports'])if(!Array.isArray(data[key]))data[key]=[];
const prefs=read(PREF_KEY,read('emoi-v03-preferences',{theme:'water',glass:23,dark:false})),drafts=read(DRAFT_KEY,{});
let selectedChat='',page='',filter='all',journalView='timeline',selectedDate=today(),month=new Date().getMonth(),year=new Date().getFullYear(),bookId=null,editingMemory=null,editingRecord=null,recordKind='',files=[],uploads=0,toastTimer,renderFrame=0,customWallpaperUrl=null;
const runs={},moreState={};let modelNames={};
function uid(){if(crypto.randomUUID)return crypto.randomUUID();return Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')}
function today(){const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')}
function stamp(m){if(m.time)return m.time;if(!m.ts)return '旧版记录 · 日期未知';return new Date(m.ts).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})}
function save(){if(relay.enabled)return;try{localStorage.setItem(DATA_KEY,JSON.stringify(data))}catch{toast('本机空间不足，请先导出资料')}}
function savePrefs(){localStorage.setItem(PREF_KEY,JSON.stringify(prefs))}
function toast(text){if($('#connectionDialog').open)$('#settingsStatus').textContent=text;const n=$('#toast');($$('dialog[open]').at(-1)||document.body).append(n);n.hidden=false;n.textContent=text;n.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>{n.classList.remove('show');n.hidden=true;n.textContent=''},3300)}
function show(id){const n=$('#'+id);if(!n.open)n.showModal()}
function close(id){$('#'+id).close()}
function closeDrawer(){const wasOpen=!$('#drawerWrap').hidden;$('#drawerWrap').hidden=true;$('#app').inert=false;$('#menuButton').setAttribute('aria-expanded','false');if(wasOpen)$('#menuButton').focus()}
function closeMore(){$('#moreMenu').hidden=true;$('#moreButton').setAttribute('aria-expanded','false')}
function openDrawer(){closeMore();$('#drawerWrap').hidden=false;$('#app').inert=true;$('#menuButton').setAttribute('aria-expanded','true');$('#closeDrawer').focus()}
function roomButtons(){
 for(const container of [$('#roomList'),$('#roomChoices')]){container.replaceChildren();for(const [id,name]of Object.entries(roomNames)){const b=button('',()=>openChat(id),'nav-row'+(id===selectedChat?' active':''));const dot=el('span','role-dot '+id,name[0]);const copy=el('span');copy.append(el('span','',name),el('small','room-desc',id==='group'?'共同会话 · @指定成员':'独立会话 · 独立记忆'));b.append(dot,copy,el('small','',modelNames[id]||''));container.append(b)}}
}
function openChat(id){if(!roomNames[id])return;window.EmoiWallpapers?.activate('chat:'+id);if(selectedChat)drafts[selectedChat]=$('#messageInput').value;selectedChat=id;closeDrawer();closeMore();if($('#roomDialog').open)close('roomDialog');if($('#workspaceDialog').open)close('workspaceDialog');window.EmoiCinema?.leave();$('#headerName').textContent=roomNames[id];$('#headerDetail').textContent=id==='group'?'共同聊天室 · GPT + Claude':'独立会话 · 独立记忆';$('#modelTag').textContent=id==='group'?'GPT + Claude':(modelNames[id]||roomNames[id]);$('#messageInput').value=drafts[id]||'';$('#messageInput').placeholder=id==='group'?'发消息，或 @指定成员…':'说点什么…';paintFiles();roomButtons();renderMessages(true);paintRun();relay.select(id)}
function emptyState(host,title,text){const box=el('div','empty-state');box.append(el('h3','',title),el('p','',text));host.append(box)}
function renderMessages(force=false,anchor=false){
 cancelAnimationFrame(renderFrame);const area=$('#chatArea'),top=area.scrollTop,height=area.scrollHeight,stick=force||height-top-area.clientHeight<130;
 const root=$('#chatStream');root.replaceChildren();const rows=data.messages[selectedChat];
 if(!rows.length)emptyState(root,'从一句话开始。',relay.enabled?'这里保存着这个房间自己的对话与记忆。':'打开侧边栏中的设置，连接自己的服务器；本机生活页可以先使用。');
 for(const m of rows){
  const user=m.role==='user',row=el('article','message '+(user?'user':'ai'));row.dataset.messageId=String(m.id);
  if(!user){const label=el('div','message-label');label.append(el('span','role-dot '+m.role,(roomNames[m.role]||'AI')[0]),el('span','',roomNames[m.role]||'AI'));row.append(label)}
  if(m.kind==='act'){const details=el('details','tool-card'),summary=el('summary');const mark=el('span');mark.innerHTML=icon('activity');summary.append(mark,el('span','',m.text||'工具执行记录'));details.append(summary,el('pre','',JSON.stringify(m.meta?.steps||[],null,2)));row.append(details)}
  else{const bubble=el('div','message-bubble');rich.render(bubble,rich.withoutEmoji(m.text),m.kind==='stream');row.append(bubble)}
  for(const att of m.meta?.attachments||[]){const box=el('div','message-attachment');const b=button(att.name||'附件',async()=>{try{const url=await relay.media(att),a=document.createElement('a');a.href=url;a.download=att.name||'attachment';a.click()}catch(e){toast(e.message)}},'');box.append(b);if(String(att.mime||'').startsWith('image/')){const img=el('img');img.alt=att.name||'上传图片';img.loading='lazy';box.prepend(img);relay.media(att).then(url=>img.src=url).catch(()=>img.alt='图片暂不可用')}row.append(box)}
  const meta=el('div','message-meta');meta.append(el('span','',m.kind==='stream'?'正在回复…':stamp(m)));
  if(!user&&m.meta?.api?.memory){const trace=m.meta.api.memory,p=trace.passive;meta.append(el('span','',trace.engine==='unavailable'?'记忆召回未完成':p?.status==='disabled'?'Latent · 自动浮现已关闭':p?.native?(p.injected?'Latent · 原版浮现 '+p.fact_count+' 条':'Latent · 本轮浮现留空'):trace.engine==='latent'?'Latent · 自动浮现已关闭':'基础记忆'))}
  if(m.kind!=='stream'&&m.kind!=='act'){meta.append(button('复制',()=>navigator.clipboard.writeText(m.text||'').then(()=>toast('已复制')).catch(()=>toast('请长按选择文字')),''));if(user)meta.append(button('记住这句',()=>openMemory(m),''));else meta.append(button('朗读',()=>{if(!relay.enabled){toast('朗读需要连接已配置 MiniMax 或 ElevenLabs 的服务器');return}relay.tts(m.text).catch(e=>toast(e.message))},''))}
  if(m.status==='failed')meta.append(button('核对并重试发送',()=>submitRemote(m),''));
  row.append(meta);root.append(row);
 }
 $('#olderMessages').hidden=!moreState[selectedChat];
 renderFrame=requestAnimationFrame(()=>area.scrollTop=anchor?top+area.scrollHeight-height:stick?area.scrollHeight:top);
}
function merge(room,m,paint=true){if(!data.messages[room])return;if(m.meta?.nonce){relay.clearPending(m.meta.nonce);data.messages[room]=data.messages[room].filter(x=>x.nonce!==m.meta.nonce)}const list=data.messages[room],i=list.findIndex(x=>String(x.id)===String(m.id));if(i<0)list.push(m);else list[i]=m;list.sort((a,b)=>{const an=Number(a.id),bn=Number(b.id);if(!Number.isFinite(an)&&!Number.isFinite(bn))return 0;return !Number.isFinite(an)?1:!Number.isFinite(bn)?-1:an-bn});if(paint&&room===selectedChat)renderMessages()}
function paintRun(){const host=$('#runStatus');host.replaceChildren();const run=runs[selectedChat];if(!run)return;const labels={pending:'消息已保存 · 正在排队',running:'正在回复…',failed:run.error||'发送未完成，请核对设置',interrupted:run.error||'连接中断，请核对已保存的消息',cancelled:'已停止等待 · 已执行操作不会撤销'};host.append(el('span','',labels[run.state]||''));if(run.id&&['running','pending'].includes(run.state)){const room=selectedChat;host.append(button('停止等待',()=>relay.stop(run.id).then(r=>{runs[room]=r.run;paintRun()}).catch(e=>toast(e.message)),''))}}
async function submitRemote(m){const room=m.room||selectedChat;try{relay.keepPending(m);const r=await relay.send(room,m.text,m.meta?.attachments||[],m.nonce);relay.clearPending(m.nonce);data.messages[room]=data.messages[room].filter(x=>x.id!==m.id);runs[room]=r.run;await relay.load(room,{quiet:true});paintRun()}catch(e){m.status='failed';if(!runs[room]?.id)runs[room]={state:'failed',error:'发送未确认，请核对并重试'};toast(e.message);if(room===selectedChat){renderMessages();paintRun()}}}
async function sendMessage(){const input=$('#messageInput'),text=rich.withoutEmoji(input.value).trim();if(!text&&!files.length)return;if(!relay.enabled){toast('连接服务器后才能开始真实 AI 对话');relay.settings();return}if(uploads){toast('附件正在上传，请稍候');return}if(['pending','running'].includes(runs[selectedChat]?.state)){toast('这个房间仍在回复，可以先停止等待');return}const room=selectedChat,nonce=uid(),m={id:'pending-'+nonce,nonce,room,role:'user',text,meta:{attachments:files.slice()},status:'sending',time:'正在发送…'};runs[room]={state:'pending'};data.messages[room].push(m);input.value='';input.style.height='auto';drafts[room]='';localStorage.setItem(DRAFT_KEY,JSON.stringify(drafts));files=[];paintFiles();paintRun();renderMessages(true);await submitRemote(m)}
function paintFiles(){const root=$('#pendingFiles');root.replaceChildren();files.forEach((f,i)=>root.append(button((f.name||'附件')+' ×',()=>{files.splice(i,1);paintFiles()},'')));if(uploads)root.append(el('span','form-help','正在上传…'))}
async function uploadFiles(selected){if(!relay.enabled){toast('请先连接自己的服务器再上传附件');relay.settings();return}for(const file of selected){if(files.length+uploads>=8){toast('一条消息最多 8 个附件');break}uploads++;paintFiles();try{const r=await relay.upload(file);files.push(r.attachment||r.upload||r)}catch(e){toast(e.message)}finally{uploads--;paintFiles()}}}
async function refreshWorkspace(quiet=false){if(!relay.enabled)return;try{data.workspace=await relay.workspace();if($('#workspaceDialog').open){if(page==='cinema')window.EmoiCinema?.refreshDiary();else renderPage()}}catch(e){if(!quiet)toast(e.message)}}
async function putRecord(item){if(relay.enabled){const r=await relay.json('/emoi/workspace'+(item.id?'/'+encodeURIComponent(item.id):''),item.id?'PATCH':'POST',item);const i=data.workspace.findIndex(x=>x.id===r.item.id);if(i<0)data.workspace.unshift(r.item);else data.workspace[i]=r.item;return r.item}const old=data.workspace.find(x=>x.id===item.id);if(old?.kind==='book'&&old.scope!==item.scope)for(const a of data.workspace)if(a.kind==='annotation'&&a.data?.book_id===old.id)a.scope=item.scope;const saved={...item,id:item.id||uid(),author:old?.author||'user',version:(old?.version||0)+1,created_at:old?.created_at||new Date().toISOString(),updated_at:new Date().toISOString()};const i=data.workspace.findIndex(x=>x.id===saved.id);if(i<0)data.workspace.unshift(saved);else data.workspace[i]=saved;save();return saved}
async function deleteRecord(item){if(!confirm('删除这条记录？'))return false;if(relay.enabled)await relay.request('/emoi/workspace/'+encodeURIComponent(item.id)+'?version='+item.version,{method:'DELETE'});data.workspace=data.workspace.filter(x=>x.id!==item.id&&!(item.kind==='book'&&x.kind==='annotation'&&x.data?.book_id===item.id)&&!(item.kind==='journal'&&x.kind==='story_chapter'&&x.data?.story_id===item.id));save();if($('#recordEditor').open)close('recordEditor');if(page==='cinema'&&item.kind==='cinema_entry')window.EmoiCinema?.refreshDiary();else renderPage();workspaceChanged();toast('记录已删除');return true}
function items(kind){return data.workspace.filter(x=>x.kind===kind&&(filter==='all'||x.scope===filter)).sort((a,b)=>(b.updated_at||'').localeCompare(a.updated_at||''))}
function card(item,click,excerpt=true){const box=el('article','entry-card'),main=button('',click,'card-edit');main.append(el('span','scope-badge',scopes[item.scope]||'共享'),el('h3','',item.title));if(item.content)main.append(el('p',excerpt?'excerpt':'',item.content));box.append(main);const foot=el('div','entry-footer');foot.append(el('span','',(item.data?.date||item.data?.due||item.updated_at?.slice(0,10)||'')+(item.demo?' · 示例':'')),el('span','',item.author==='gpt'?'GPT 写下':item.author==='claude'?'Claude 写下':'编辑 ↗'));box.append(foot);return box}
function addFilters(options,handler,selected=filter){const host=$('#workspaceToolbar');for(const [id,label]of options)host.append(button(label,()=>handler(id),'filter'+(id===selected?' active':'')))}
function scopeFilters(){addFilters([['all','全部'],...Object.entries(scopes)],v=>{filter=v;renderPage()})}
function openPage(name,options){const showAll=name==='todo';if(showAll)name='calendar';calendarAllTodos=showAll;window.EmoiWallpapers?.activate('page:'+name);$('#workspaceDialog').dataset.page=name;closeDrawer();closeMore();if(name!=='cinema')window.EmoiCinema?.leave();page=name;filter=name==='whisper'?selectedChat:'all';bookId=null;if(name==='reading'){window.EmoiReading?.reset();if(options?.bookId)window.EmoiReading?.selectBook(options.bookId,options.para,options.noteSetId,options.reviewId)}$('#pageTitle').textContent=pages[name][0];$('#pageSubtitle').textContent=pages[name][1];renderPage();show('workspaceDialog');if(name==='reading'&&Number.isInteger(options?.para))window.EmoiReading?.jumpTo(options.para);if(name==='cinema'&&options?.recordId)window.EmoiCinema?.openRecord(options.recordId);if(name==='cinema'&&options?.mark)window.EmoiCinema?.openMark(options.mark);if(name==='journal'&&options?.recordId){const entry=data.workspace.find(row=>row.kind==='journal'&&row.id===options.recordId);if(entry)openRecord('journal',entry);else toast('找不到这篇日记。')}if(relay.enabled&&name!=='cinema')refreshWorkspace(true)}
function renderPage(){
 if(!page)return;const host=$('#workspaceBody'),toolbar=$('#workspaceToolbar');host.replaceChildren();toolbar.replaceChildren();$('#pageFoot').textContent=relay.enabled?'保存在自己的服务器 · 模型按房间范围读取':'保存在本机浏览器 · 连接后可用 JSON 迁移';$('#pageAdd').hidden=['repo','appearance','search','capacity'].includes(page);$('#pageAdd').onclick=()=>page==='memory'?openMemory():page==='reading'?$('#bookInput').click():openRecord(page==='calendar'?'event':page);
 const title=pages[page];$('#pageTitle').textContent=title[0];$('#pageSubtitle').textContent=title[1];
 if(['journal','memory','calendar','health'].includes(page))window.EmoiAionsHome?.mount(host,page==='calendar'?'schedule':page);
 if(page==='memory'){scopeFilters();host.append(button('检索、未完事项与引擎设置',()=>window.EmoiMemory.open(),'soft-button'));const rows=data.memories.filter(m=>filter==='all'||m.scope===filter);host.append(el('p','section-intro','把值得留下的话收在这里。共享、两间私聊与群聊各自有范围；原文仍然保留。'));const grid=el('div','memory-grid');for(const m of rows)grid.append(card({kind:'memory',...m},()=>openMemory(null,m)));host.append(grid);if(!rows.length)emptyState(host,'留住一句话。','可以手动记下来，也可以从聊天里的“记住这句”保留出处。');return}
 if(page==='appearance'){renderAppearance(host);return}
 if(page==='search'){renderSearch(host,toolbar);return}
 if(page==='capacity'){renderCapacity(host);return}
 if(page==='repo'){renderRepo(host);return}
 if(page==='calendar'){renderCalendar(host,toolbar);return}
 if(page==='cinema'){window.EmoiCinema.render({host,toolbar,relay,toast});return}
 if(page==='reading'){renderReading(host,toolbar);return}
 if(page==='journal'){addFilters([['timeline','时间线'],['wall','便签墙'],['mine','我的本子'],['ai','AI 日记']],v=>{journalView=v;renderPage()},journalView);const rows=items('journal').filter(x=>!x.data?.emoi_story).filter(x=>journalView==='mine'?x.author==='user':journalView==='ai'?['gpt','claude'].includes(x.author):true);const grid=el('div',journalView==='wall'?'journal-wall':'entry-list');
  const search=el('input');search.type='search';search.placeholder='搜索日记正文、标题或日期';search.setAttribute('aria-label',search.placeholder);
  const count=el('p','form-help');count.setAttribute('role','status');
  if(rows.length)host.append(search,count);
  search.oninput=()=>{
   const query=search.value.trim().toLocaleLowerCase();
   let matches=0;
   rows.forEach((row,index)=>{
    const visible=[row.title,row.content,row.data?.date,row.updated_at?.slice(0,10)].some(value=>String(value||'').toLocaleLowerCase().includes(query));
    grid.children[index].hidden=!visible;
    if(visible)matches++;
   });
   count.textContent=query?'找到 '+matches+' 篇日记':'';
  };
  for(const item of rows){
   const entry=card(item,()=>openRecord('journal',item));
   if(item.data?.family_recap&&item.scope==='shared')entry.append(button('打开家庭回顾',()=>{
    close('workspaceDialog');window.EmoiUiMode.openApp('family',{recordId:item.id});
   },'soft-button'));
   grid.append(entry);
  }host.append(grid);if(!rows.length)emptyState(host,'把日子攒起来。','你可以写自己的日记，也可以在聊天中请模型把一段经历记下来。');return}
 scopeFilters();const rows=items(page);const copy={whisper:'写给指定房间的话，不会单独触发回复；下一次对话会作为资料载入，群聊看不到私聊里的悄悄话。',report:'手动保存一份简报，或在聊天里请模型通过工具写到这里。自动抓取与定时日报尚未启用。',health:'自己记录睡眠、运动或状态。当前没有连接 Apple Health，也不会自动读取设备数据。'};host.append(el('p','section-intro',copy[page]||''));const list=el('div','entry-list');for(const item of rows)list.append(card(item,()=>openRecord(page,item),page!=='whisper'));host.append(list);if(!rows.length)emptyState(host,page==='whisper'?'轻轻放在这里。':'这里还没有记录。',page==='whisper'?'有些话只想让对方知道，不必马上回复。':'点右上角的加号，留下第一条。');
}
function openMemory(message=null,item=null){editingMemory=item;const f=$('#memoryForm');f.reset();$('#memoryTitle').textContent=item?'编辑记忆':'保存记忆';f.elements.title.value=item?.title||message?.text?.slice(0,40)||'';f.elements.content.value=item?.content||message?.text||'';f.elements.scope.value=item?.scope||selectedChat;f.elements.current_state.value=item?.current_state||'';f.elements.change_type.value='edit';$('#memoryChangeOptions').hidden=!item||!relay.enabled;const source=item?.source_message_id||(message?.role==='user'&&/^\d+$/.test(String(message.id))?Number(message.id):null);f.elements.source_message_id.value=source||'';$('#deleteMemoryButton').hidden=!item;show('memoryEditor')}
function openRecord(kind,item=null,defaults={}){recordKind=kind;editingRecord=item;const f=$('#recordForm');f.reset();$('#recordTitle').textContent=(item?'编辑':'新建')+({journal:'日记',todo:'待办',event:'日程',whisper:'悄悄话',report:'日报',health:'健康记录',annotation:'批注'}[kind]||'记录');f.elements.title.value=item?.title||'';f.elements.content.value=item?.content||'';f.elements.content.readOnly=Boolean(kind==='book'&&item?.data?.epub);f.elements.scope.value=item?.scope||defaults.scope||(scopes[filter]?filter:selectedChat);f.elements.scope.disabled=kind==='annotation';f.elements.content.maxLength=kind==='book'?1000000:24000;f.elements.owner.value=item?.data?.owner||(['user','gpt','claude'].includes(filter)?filter:'user');f.elements.date.value=item?.data?.date||item?.data?.due||(kind==='event'?selectedDate:kind==='journal'||kind==='health'?today():'');f.elements.time.value=item?.data?.time||'';f.elements.mood.value=item?.data?.mood||'';f.elements.yearly.checked=!!(item?.data?.yearly??defaults.yearly);f.elements.special.checked=!!(item?.data?.special??defaults.special);for(const [field,kinds]of Object.entries({owner:['todo'],date:['todo','journal','event','health','report'],time:['todo','event'],mood:['journal','event','health'],yearly:['event']}))$('[data-field='+field+']',f).hidden=!kinds.includes(kind);f.elements.date.required=kind==='event';$('#deleteRecordButton').hidden=!item;$('#recordHelp').textContent=kind==='whisper'?'只对选定范围可见。保存不会立即发起模型请求。':kind==='todo'?'我的清单与模型的清单分开；记录时间用于排序，不会自动设置系统闹钟。':'';show('recordEditor')}
let calendarAllTodos=false;
function calendarChecklist(host,toolbar,render){
 const ctx={host,toolbar,records:data.workspace,filter,setFilter:v=>{filter=v},selectedChat,scopes,
  putRecord,deleteRecord,renderPage:render,toast,relay,save};
 return ctx;
}
function matchingEvent(x,ds){if(x.data?.emoi_start)return false;if(x.data?.yearly){let md=x.data.date?.slice(5);if(md==='02-29'&&ds.endsWith('02-28')&&new Date(Number(ds.slice(0,4)),1,29).getMonth()!==1)md='02-28';return md===ds.slice(5)}return x.data?.date===ds}
function renderCalendar(host,toolbar,render=renderPage,art=false){
 const monthCard=el('section','calendar-month-card');
 const header=el('div','calendar-head');
 const label=el('strong','',art?year+'年'+(month+1)+'月':year+' / '+String(month+1).padStart(2,'0'));
 const shifts=el('div','month-shift');
 for(const [delta,name] of [[-1,'上一月'],[1,'下一月']]){
  const b=button('',()=>{
   const d=new Date(year,month+delta,1);year=d.getFullYear();month=d.getMonth();render();
  },'icon-button');
  b.setAttribute('aria-label',name);b.innerHTML=icon(delta<0?'back':'right');shifts.append(b);
 }
 if(art)header.append(shifts.firstChild,label,shifts.lastChild);else header.append(label,shifts);
 host.append(monthCard);monthCard.append(header);
 const grid=el('div','calendar-grid');
 for(const d of (art?['日','一','二','三','四','五','六']:['一','二','三','四','五','六','日']))grid.append(el('div','calendar-week',d));
 const first=new Date(year,month,1).getDay(),start=art?first:(first+6)%7;
 const days=new Date(year,month+1,0).getDate(),events=data.workspace.filter(x=>x.kind==='event');
 const routines=data.workspace.filter(row=>row.kind==='routine'&&row.scope==='shared');
 const projected=day=>window.EmoiHomeActivities?.routineForDay(routines,day)||[];
 const trips=data.workspace.filter(row=>row.kind==='trip');
 const travel=day=>window.EmoiHomeActivities?.tripsForDay(trips,day)||[];
 for(let i=0;i<start;i++)grid.append(el('span'));
 for(let d=1;d<=days;d++){
  const ds=year+'-'+String(month+1).padStart(2,'0')+'-'+String(d).padStart(2,'0');
  const list=events.filter(x=>matchingEvent(x,ds));
  const scheduled=art&&data.workspace.some(row=>row.kind==='todo'&&window.EmoiChecklist.matchesDay(row,ds));
  const b=button('',()=>{selectedDate=ds;calendarAllTodos=false;render()},'calendar-day'+(ds===today()?' today':'')+(ds===selectedDate?' selected':''));
  b.setAttribute('aria-label',ds);
  b.setAttribute('aria-pressed',String(ds===selectedDate));
  b.append(el('span','',d));
  const dots=el('span','dots');if(list.length||scheduled||projected(ds).length||travel(ds).length)dots.append(el('i'));
  if(list.some(x=>x.data.special))dots.append(el('i','special'));
  b.append(dots);grid.append(b);
 }
 monthCard.append(grid);
 const checklist=calendarChecklist(host,toolbar,render);
 window.EmoiChecklist.renderCalendar(checklist,selectedDate,calendarAllTodos,()=>{calendarAllTodos=!calendarAllTodos;render()},art);
 const detail=el('section','calendar-detail');
 detail.append(el('h3','','日程 · '+selectedDate));
 const calendarDate=selectedDate;
 detail.append(button('每周例行',()=>{
  if($('#workspaceDialog').open)close('workspaceDialog');
  window.EmoiUiMode.openApp('routine',calendarDate);
 },'soft-button'));
 detail.append(button('查看当天动态',()=>{
  if($('#workspaceDialog').open)close('workspaceDialog');
  window.EmoiUiMode.openApp('family',{day:calendarDate});
 },'soft-button'));

 const list=events.filter(x=>matchingEvent(x,selectedDate)).sort((a,b)=>(a.data.time||'').localeCompare(b.data.time||''));
 for(const item of list){const c=card(item,()=>openRecord('event',item));if(item.data.mood)c.append(el('span','mood-chip',item.data.mood));detail.append(c)}
 const habits=projected(selectedDate);
 const reminderLabels=new Map();
 for(const item of habits){
  const row=el('div','ep-routine-preview');
  const routineId=item.data.rule_id||item.id,status=el('small','');
  const edit=button(item.title,()=>{
   if($('#workspaceDialog').open)close('workspaceDialog');
   window.EmoiUiMode.openApp('routine',{day:calendarDate,routineId});
  },'soft-button');
  status.hidden=true;reminderLabels.set(routineId,status);
  row.append(el('time','',item.data.start+'–'+item.data.end),edit,status);detail.append(row);
 }
 if(relay.enabled&&reminderLabels.size)void relay.request('/emoi/workspace/schedule/reminders?day='+encodeURIComponent(calendarDate))
  .then(({items})=>{
   if(!detail.isConnected)return;
   for(const reminder of items){
    const status=reminderLabels.get(reminder.routine_id);
    if(status){status.textContent=window.EmoiHomeActivities.reminderStates[reminder.state];status.hidden=false}
   }
  }).catch(()=>{});
 const journeys=travel(selectedDate);
 for(const trip of journeys){
  detail.append(button('旅行 · '+trip.title,()=>{
   if($('#workspaceDialog').open)close('workspaceDialog');
   window.EmoiUiMode.openApp('trip',trip.id);
  },'soft-button'));
  const stops=window.EmoiHomeActivities.tripStopsOn([trip],calendarDate);
  for(const entry of stops)detail.append(window.EmoiHomeActivities.tripStopRow(entry,{el,button},render,toast));
 }
 if(!list.length&&!habits.length&&!journeys.length)detail.append(el('p','form-help','这一天还没有日程。'));
 host.append(detail);
 if(relay.enabled&&window.EmoiHomeActivities?.mealLabels){
  const menu=el('section','calendar-detail');
  const chosen=el('div');
  menu.append(el('h3','','这一天的三餐'),button('到厨房安排',()=>{
   if($('#workspaceDialog').open)close('workspaceDialog');
   window.EmoiUiMode.openApp('ingredient',calendarDate);
  },'soft-button'),chosen);
  host.append(menu);
  void relay.request('/emoi/workspace/kitchen/meals?day='+encodeURIComponent(calendarDate)).then(({meals})=>{
   if(!chosen.isConnected)return;
   for(const meal of meals){
    const row=el('div','ep-routine-preview');
    row.append(el('span','',window.EmoiHomeActivities.mealLabels[meal.slot]),
      el('span','',(meal.choice?.title||'待选')+(meal.choice?.cooked_at?' · 已做完':'')),button('查看',()=>{
       if($('#workspaceDialog').open)close('workspaceDialog');
       window.EmoiUiMode.openApp('ingredient',{day:calendarDate,slot:meal.slot});
      },'soft-button'));
    chosen.append(row);
   }
  }).catch(error=>{if(chosen.isConnected)chosen.append(el('p','form-help',error.message))});
 }
 if(!art)$('#pageFoot').textContent='设备本地日期 · 日程、重要日子与心情；没有接入外部日历或系统提醒';
}
function mountArtCalendar(host,toolbar){
 const paint=()=>{if(host.isConnected){host.replaceChildren();renderCalendar(host,toolbar,paint,true)}};
 const refresh=()=>{void window.EmoiApp.loadWorkspaceRecords().then(paint).catch(error=>toast(error.message))};
 host.addEventListener('emoi-workspace-update',paint);
 const remote=()=>{if(host.isConnected)refresh();else window.removeEventListener('emoi-workspace',remote)};
 window.addEventListener('emoi-workspace',remote);
 const ctx=calendarChecklist(host,toolbar,paint);
 paint();if(relay.enabled)refresh();
 return {
  addEvent:()=>openRecord('event',null,{scope:'shared'}),
  addTodo:()=>window.EmoiChecklist.open(ctx),
  search(query){
   return data.workspace.filter(row=>['event','todo'].includes(row.kind)&&!row.data?.emoi_start&&
    (row.title+' '+row.content).toLocaleLowerCase().includes(query.toLocaleLowerCase()));
  },
  open(row){if(row.kind==='todo')window.EmoiChecklist.open(ctx,row);else openRecord('event',row)},
 };
}
function renderReading(host,toolbar){window.EmoiReading.render({host,toolbar,records:data.workspace,filter,setFilter:v=>{filter=v},scopes,selectedChat,putRecord,deleteRecord,openRecord,openChat,renderPage,toast,relay,relayEnabled:relay.enabled,
 acceptRecord(item){data.workspace=[item,...data.workspace.filter(row=>row.id!==item.id)]}})}
function renderAppearance(host){
 const dark=el('div','appearance-row');dark.append(el('span','','深蓝夜间模式'),button(prefs.dark?'已开启':'开启',()=>{prefs.dark=!prefs.dark;applyTheme();renderPage()},'soft-button'));host.append(dark);
 host.append(button('上传全局默认壁纸',()=>$('#wallpaperInput').click(),'soft-button'));
 host.append(button('恢复白百合壁纸',()=>{prefs.theme='water';applyTheme();window.EmoiWallpapers?.activate('page:appearance');renderPage()},'soft-button'));
 host.append(button('打开美化设置',()=>window.EmoiUiMode?.openBeauty(),'soft-button'));
}
function applyTheme(){document.body.dataset.theme=prefs.theme||'water';document.body.dataset.dark=String(!!prefs.dark);const img=prefs.theme==='custom'&&customWallpaperUrl?'url("'+customWallpaperUrl+'")':"url('assets/emoi-white-lilies.webp')";document.documentElement.style.setProperty('--wallpaper',img);document.documentElement.style.setProperty('--glass-alpha',Number(prefs.glass||23)/100);savePrefs()}
function wallpaperStore(value){return new Promise((resolve,reject)=>{const r=indexedDB.open('emoi-ui-assets',1);r.onupgradeneeded=()=>r.result.createObjectStore('files');r.onerror=()=>reject(r.error);r.onsuccess=()=>{const db=r.result,tx=db.transaction('files',value?'readwrite':'readonly'),q=value?tx.objectStore('files').put(value,'custom-wallpaper'):tx.objectStore('files').get('custom-wallpaper');q.onsuccess=()=>resolve(value||q.result);q.onerror=()=>reject(q.error);tx.oncomplete=()=>db.close()}})}
function renderSearch(host,toolbar){const f=el('form','search-form'),input=el('input');input.type='search';input.placeholder='在 '+roomNames[selectedChat]+' 的记录中搜索';input.setAttribute('aria-label','搜索当前会话');const send=el('button','soft-button','搜索');send.type='submit';f.append(input,send);toolbar.append(f);host.append(el('p','section-intro',relay.enabled?'搜索服务器保存的当前房间原文，最多显示 50 条。':'搜索本机当前房间的记录。'));const results=el('div');host.append(results);f.onsubmit=async e=>{e.preventDefault();const q=input.value.trim();if(!q)return;results.replaceChildren();try{const rows=relay.enabled?(await relay.request('/emoi/rooms/'+selectedChat+'/search?q='+encodeURIComponent(q))).messages.map(m=>({id:String(m.id),text:m.text,role:m.from==='human'?'user':m.meta?.agent_id||selectedChat,ts:m.ts,meta:m.meta})):data.messages[selectedChat].filter(m=>(m.text||'').toLowerCase().includes(q.toLowerCase()));for(const m of rows){const b=button('',()=>{merge(selectedChat,m,false);close('workspaceDialog');renderMessages();requestAnimationFrame(()=>$$('[data-message-id]').find(n=>n.dataset.messageId===String(m.id))?.scrollIntoView({block:'center'}))},'result-row');b.append(el('small','',(m.role==='user'?'我':roomNames[m.role]||'AI')+' · '+stamp(m)),el('p','',rich.withoutEmoji(m.text)));results.append(b)}if(!rows.length)emptyState(results,'没有找到这句话。','试着换一个关键词。')}catch(err){toast(err.message)}}}
function renderCapacity(host){const messages=data.messages[selectedChat].filter(m=>!String(m.id).startsWith('stream-')),chars=messages.reduce((sum,m)=>sum+(m.text||'').length,0),memory=data.memories.filter(m=>['shared',selectedChat].includes(m.scope)),grid=el('div','metric-grid');for(const [v,label]of [[messages.length,'本机已加载消息'],[chars.toLocaleString(),'已加载文字字符'],[memory.length,'此房间可用记忆']]){const box=el('div','metric');box.append(el('strong','',v),el('span','',label));grid.append(box)}host.append(grid,el('p','section-intro','这些是当前已加载的实际数据。历史预算会限制送入模型的投影，不会删除原文；字符数不等同于 token，也不等同于供应商账单。'));const records=data.messages[selectedChat].filter(m=>m.meta?.api?.usage);if(records.length){const list=el('div','entry-list');for(const m of records.slice(-10).reverse()){const c=el('article','entry-card');c.append(el('span','scope-badge',stamp(m)),el('h3','',m.meta.api.model||'模型'),el('pre','',JSON.stringify(m.meta.api.usage,null,2)));list.append(c)}host.append(list)}else host.append(el('p','form-help','当前没有供应商返回的用量记录。'));$('#pageFoot').textContent='用量由模型接口实际返回；不估算余额或费用'}
function renderRepo(host){host.append(el('p','section-intro','这个空间由两个项目的不同部分启发：Echo 提供 relay / API loop 与聊天主屏；fang-claude 提供抽屉、弹层和生活页的组织方式。这里显示真实来源，不模拟模型的代码活动。'));for(const [title,url,desc]of [['Émoi 整合源码','https://github.com/liyanjun921/Tidal_Echo','聊天、服务端记忆、模型接口、生活页和数据工具。'],['Tidal Echo','https://github.com/liyanjun921/Tidal_Echo','AGPL-3.0 · HTTP / SSE / SQLite、PWA、附件、MCP。'],['fang-claude / dwell','https://github.com/liyanjun921/fang-claude','参考其 UI 与功能文档；页面与适配器独立实现，未复制其前端源码。']]){const a=el('a','repo-row');a.href=url;a.target='_blank';a.rel='noopener noreferrer';a.append(el('strong','',title+' ↗'),el('span','',desc));host.append(a)}$('#pageFoot').textContent='来源版本与功能对应关系见 docs/EMOI_V05.md'}
function startVoice(){if(window.EMOI_PREVIEW){toast('语音输入请在正式应用中使用；此处仅预览界面');return}const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;if(!Speech){toast('当前浏览器未提供语音转文字，请使用键盘听写');return}const s=new Speech();s.lang='zh-CN';s.interimResults=false;s.onresult=e=>{$('#messageInput').value=rich.withoutEmoji(e.results[0][0].transcript);toast('已转成文字，请确认后发送')};s.onerror=()=>toast('听写未完成，请检查麦克风权限');s.start();toast('正在听，请说话…')}
function wire(){
 $('#workspaceDialog').addEventListener('close',()=>window.EmoiReading?.stopMusic());
 fillIcons();$('#menuButton').onclick=openDrawer;$('#drawerShade').onclick=closeDrawer;$('#closeDrawer').onclick=closeDrawer;$('#roomButton').onclick=$('#modelPill').onclick=()=>{roomButtons();show('roomDialog')};$('#moreButton').onclick=()=>{const n=$('#moreMenu');n.hidden=!n.hidden;$('#moreButton').setAttribute('aria-expanded',String(!n.hidden))};$$('[data-close]').forEach(b=>b.onclick=()=>close(b.dataset.close));$$('[data-page]').forEach(b=>b.onclick=()=>openPage(b.dataset.page));$$('[data-room]').forEach(b=>b.onclick=()=>openChat(b.dataset.room));document.addEventListener('click',e=>{if(!$('#moreMenu').contains(e.target)&&!$('#moreButton').contains(e.target))closeMore()});document.addEventListener('keydown',e=>{if(e.key==='Escape'){closeDrawer();closeMore()}if(e.key==='Tab'&&!$('#drawerWrap').hidden&&!$('dialog[open]')){const nodes=$$('button:not([disabled]),a[href]', $('.drawer')).filter(n=>n.getClientRects().length);const first=nodes[0],last=nodes.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}}});
 $('#chatForm').onsubmit=e=>{e.preventDefault();sendMessage()};$('#messageInput').addEventListener('compositionend',e=>rich.filterEmojiInput(e.target));$('#messageInput').oninput=e=>{if(!e.isComposing)rich.filterEmojiInput(e.target);e.target.style.height='auto';e.target.style.height=Math.min(e.target.scrollHeight,150)+'px';drafts[selectedChat]=e.target.value;localStorage.setItem(DRAFT_KEY,JSON.stringify(drafts))};$('#messageInput').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&!matchMedia('(pointer:coarse)').matches){e.preventDefault();$('#chatForm').requestSubmit()}};
 $('#composerPlus').onclick=()=>show('attachDialog');for(const [id,input]of [['cameraButton','cameraInput'],['photoButton','photoInput'],['fileButton','attachmentInput']])$('#'+id).onclick=()=>{close('attachDialog');$('#'+input).click()};for(const id of ['attachmentInput','cameraInput','photoInput'])$('#'+id).onchange=e=>{uploadFiles([...e.target.files]);e.target.value=''};$('#micButton').onclick=startVoice;
 $('#olderMessages').onclick=async()=>{const ids=data.messages[selectedChat].map(m=>Number(m.id)).filter(Number.isFinite);if(ids.length)try{await relay.load(selectedChat,{before:Math.min(...ids),quiet:true})}catch(e){toast(e.message)}};
 $('#memoryForm').onsubmit=async e=>{e.preventDefault();const f=e.target,source=f.elements.source_message_id.value,body={scope:f.elements.scope.value,title:f.elements.title.value.trim(),content:f.elements.content.value.trim(),source_message_id:source?Number(source):null,current_state:f.elements.current_state.value.trim(),change_type:f.elements.change_type.value,reason:f.elements.reason.value.trim()};try{if(relay.enabled){await relay.json('/emoi/memories'+(editingMemory?'/'+editingMemory.id:''),editingMemory?'PATCH':'POST',{...body,...(editingMemory?{version:editingMemory.version}:{})});await relay.memories()}else{const item={...body,id:editingMemory?.id||uid(),date:today(),updated_at:new Date().toISOString()};const i=data.memories.findIndex(x=>x.id===item.id);if(i<0)data.memories.unshift(item);else data.memories[i]=item;save()}close('memoryEditor');if(page==='memory')renderPage();toast('记忆已保存')}catch(err){toast(err.message)}};
 $('#deleteMemoryButton').onclick=async()=>{if(!editingMemory||!confirm('删除这条记忆及关联的变迁记录？它们将退出召回，私人审计版本仍保留。'))return;try{if(relay.enabled)await relay.request('/emoi/memories/'+editingMemory.id+'?version='+editingMemory.version,{method:'DELETE'});if(relay.enabled)await relay.memories();data.memories=data.memories.filter(x=>x.id!==editingMemory.id);save();close('memoryEditor');renderPage()}catch(e){toast(e.message)}};
 $('#recordForm').onsubmit=async e=>{e.preventDefault();const f=e.target,extra={...(editingRecord?.data||{})};if(['journal','event','report','health'].includes(recordKind))extra.date=f.elements.date.value||today();if(recordKind==='todo'){extra.due=f.elements.date.value;extra.owner=f.elements.owner.value;extra.done=!!extra.done}if(['todo','event'].includes(recordKind))extra.time=f.elements.time.value;if(['journal','event','health'].includes(recordKind))extra.mood=f.elements.mood.value;if(recordKind==='event'){extra.yearly=f.elements.yearly.checked;extra.special=f.elements.special.checked}try{await putRecord({...(editingRecord||{}),kind:recordKind,scope:f.elements.scope.value,title:f.elements.title.value.trim(),content:f.elements.content.value,data:extra});close('recordEditor');if(recordKind==='book'&&relay.enabled)await refreshWorkspace(true);renderPage();workspaceChanged();toast('已保存')}catch(err){toast(err.message)}};
 $('#deleteRecordButton').onclick=()=>editingRecord&&deleteRecord(editingRecord).catch(e=>toast(e.message));
 $('#bookInput').onchange=async event=>{
  const input=event.target,file=input.files[0];input.value='';if(!file)return;
  const epub=/\.epub$/i.test(file.name);
  if(file.size>(epub?16*1024*1024:1000000)){toast(epub?'EPUB 文件须小于 16 MB':'TXT / Markdown 文件须小于 1 MB');return}
  const scope=filter==='all'?'shared':filter;
  input.disabled=true;
  try{
   const title=file.name.replace(/\.(txt|md|epub)$/i,'').slice(0,160);
   if(epub){
    if(!relay.enabled)throw Error('连接 Émoi 服务器后可以导入 EPUB');
    const query=new URLSearchParams({scope,title});
    const {item}=await relay.request('/emoi/workspace/reading/import?'+query,{method:'POST',body:file,
     headers:{'Content-Type':'application/epub+zip'},timeout:80000});
    data.workspace=[item,...data.workspace.filter(book=>book.id!==item.id)];
   }else{
    const content=await file.text();
    if(!content.trim())throw Error('文件没有可读取的文字');
    await putRecord({kind:'book',scope,title,content,data:{progress:0}});
   }
   renderPage();workspaceChanged();toast('书籍已导入到'+scopes[scope]);
  }catch(error){toast(error.message)}
  finally{input.disabled=false}
 };
 $('#wallpaperInput').onchange=async e=>{const file=e.target.files[0];e.target.value='';if(!file)return;if(!file.type.startsWith('image/')||file.size>16*1024*1024){toast('请选择 16 MB 内的图片');return}try{await wallpaperStore(file);if(customWallpaperUrl)URL.revokeObjectURL(customWallpaperUrl);customWallpaperUrl=URL.createObjectURL(file);setTheme('custom');toast('壁纸已保存到本机')}catch{toast('壁纸保存失败，请检查本机空间')}};
 $('#contextForm').onsubmit=async e=>{e.preventDefault();if(!relay.enabled){toast('连接服务器后再保存预算');return}const f=e.target;try{await relay.json('/app/loop/config','POST',{history_n:Number(f.elements.history_n.value),history_images:Number(f.elements.history_images.value),max_tool_steps:Number(f.elements.max_tool_steps.value),vision:f.elements.vision.value});toast('历史与工具预算已保存')}catch(err){toast(err.message)}};
}
function workspaceChanged(){document.querySelectorAll('.ep-space-body,.ep-art-calendar-grid').forEach(node=>node.dispatchEvent(new Event('emoi-workspace-update')))}
function remapReadingLinks(data,ids){
 const linked={};
 for(const field of ['reading_track','reading_playlist'])if(ids.has(data[field]))linked[field]=ids.get(data[field]);
 if(Array.isArray(data.note_sets))linked.note_sets=data.note_sets.filter(set=>Array.isArray(set?.note_ids))
  .map(set=>({...set,note_ids:set.note_ids.map(id=>ids.get(id)||id)}));
 return linked;
}
window.EmoiApp={
 workspaceRecords:()=>data.workspace.slice(),
 async loadWorkspaceRecords(){if(relay.enabled)data.workspace=await relay.workspace();return data.workspace.slice()},
 async setTripStop(trip,index,done){
  const {item}=await relay.json('/emoi/workspace/trips/'+encodeURIComponent(trip.id)+'/stops/'+index,'PATCH',{done,version:trip.version});
  const current=data.workspace.findIndex(row=>row.id===item.id);
  if(current!==-1&&data.workspace[current].version<=item.version)data.workspace.splice(current,1,item);
  return item;
 },
 putWorkspaceRecord:putRecord,deleteWorkspaceRecord:deleteRecord,
 mountArtCalendar,
 matchesCalendarEvent:matchingEvent,
 setCalendarDay(day){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(day))return;
  const date=new Date(day+'T12:00:00');
  if(!Number.isFinite(date.getTime()))return;
  selectedDate=day;year=date.getFullYear();month=date.getMonth();calendarAllTodos=false;
 },
 toggleDark(){prefs.dark=!prefs.dark;applyTheme();return prefs.dark},
 editEvent:(item,defaults)=>openRecord('event',item,{scope:'shared',...defaults}),
 snapshot:()=>structuredClone(data),openChat,openPage,async importData(body){const src=body.data||body;if(!['emoi-v03','emoi-local-v04','lune-v03','lune-local-v04'].includes(body.format)||!src.messages||!Array.isArray(src.memories))throw Error('不是可识别的本机备份');const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(body))),digest=Array.from(new Uint8Array(bytes)).join('-');if(data.imports.includes(digest)){toast('这份备份已导入');return}for(const room of Object.keys(roomNames)){const rows=src.messages[room]||[];if(!Array.isArray(rows)||rows.some(m=>!m||!['user','gpt','claude'].includes(m.role)||typeof m.text!=='string'||m.text.length>100000))throw Error('消息格式不正确')}if(src.workspace!==undefined&&!Array.isArray(src.workspace))throw Error('生活页格式不正确');const mem=src.memories.filter(m=>m&&!m.demo),work=(src.workspace||[]).filter(x=>x&&!x.demo);if(mem.some(m=>!scopes[m.scope]||typeof m.content!=='string'||typeof m.title!=='string')||work.some(x=>!['journal','todo','event','whisper','book','annotation','report','health','wish','gift','track','scene','theater_card','doodle','ingredient','meal_plan','english_pack','date_scene','routine','memo','mood','trip','story_chapter','playlist','cinema_entry'].includes(x.kind)||(['memo','mood'].includes(x.kind)?x.scope!=='private':!scopes[x.scope])||typeof x.content!=='string'||typeof x.title!=='string'||!x.data||typeof x.data!=='object'||Array.isArray(x.data)||x.kind==='annotation'&&(typeof x.data.book_id!=='string'||typeof x.data.quote!=='string')))throw Error('记忆或生活页格式不正确');for(const room of Object.keys(roomNames))data.messages[room].push(...(src.messages[room]||[]).map(m=>({...m,id:uid()})));data.memories.push(...mem.map(m=>({...m,id:uid()})));const workMap=new Map(work.filter(x=>x.id).map(x=>[x.id,uid()]));data.workspace.push(...work.map(x=>({...x,id:workMap.get(x.id)||uid(),data:{...x.data,...(x.kind==='book'?remapReadingLinks(x.data,workMap):{}),...(x.kind==='gift'&&workMap.has(x.data.wish_id)?{wish_id:workMap.get(x.data.wish_id)}:{}),...(x.kind==='journal'&&x.data.emoi_story&&['theater','cinema','reading_notes','family_recap'].includes(x.data.activity_source?.kind)&&workMap.has(x.data.activity_source.id)?{activity_source:{...x.data.activity_source,id:workMap.get(x.data.activity_source.id)}}:{}),...(x.kind==='annotation'?{book_id:workMap.get(x.data.book_id)||x.data.book_id}:{}),...(x.kind==='playlist'?{track_ids:Array.isArray(x.data.track_ids)?x.data.track_ids.map(id=>workMap.get(id)||id):[]}:{}),...(x.kind==='story_chapter'&&workMap.has(x.data.story_id)?{story_id:workMap.get(x.data.story_id)}:{}),...(x.kind==='book'&&workMap.has(x.data.source_story_id)?{source_story_id:workMap.get(x.data.source_story_id)}:{}),...(x.kind==='book'&&workMap.has(x.data.source_chapter_id)?{source_chapter_id:workMap.get(x.data.source_chapter_id)}:{})}})));data.imports.push(digest);save();renderMessages();if($('#workspaceDialog').open)renderPage();toast('本机资料已导入')}};
window.addEventListener('emoi-settings-open',()=>{closeDrawer();closeMore()});
window.addEventListener('emoi-notice',e=>toast(e.detail));window.addEventListener('emoi-status',e=>{$('#connectionStatus').textContent=e.detail;$('.connection-line').dataset.connected=String(String(e.detail).startsWith('已连接'))});
window.addEventListener('emoi-connected',()=>{for(const room of Object.keys(roomNames)){data.messages[room]=[];delete runs[room]}for(const m of relay.pending())if(data.messages[m.room])data.messages[m.room].push(m);data.memories=[];data.workspace=[];renderMessages();refreshWorkspace(true)});
window.addEventListener('emoi-disconnected',()=>{data=read(DATA_KEY,structuredClone(empty));for(const room of Object.keys(roomNames)){data.messages[room]=data.messages[room]||[];delete runs[room]}data.workspace=data.workspace||[];renderMessages();if($('#workspaceDialog').open)renderPage()});
window.addEventListener('emoi-room',e=>{const {room,messages,hasMore,runs:recent,older}=e.detail;for(const m of messages)merge(room,m,false);if(hasMore!==undefined)moreState[room]=hasMore;if(recent?.length){runs[room]=recent[0];if(!['running','pending'].includes(recent[0].state))data.messages[room]=data.messages[room].filter(m=>m.kind!=='stream')}if(room===selectedChat){renderMessages(false,older);paintRun()}});
window.addEventListener('emoi-message',e=>merge(e.detail.room,e.detail.message));window.addEventListener('emoi-draft',e=>merge(e.detail.room,e.detail.message));window.addEventListener('emoi-draft-remove',e=>{data.messages[e.detail.room]=data.messages[e.detail.room].filter(m=>m.id!==e.detail.id)});
window.addEventListener('emoi-edit-memory',e=>openMemory(null,e.detail));
window.addEventListener('emoi-memories',e=>{data.memories=e.detail;if(page==='memory'&&$('#workspaceDialog').open)renderPage()});window.addEventListener('emoi-workspace',()=>refreshWorkspace(true));
window.addEventListener('emoi-agents',e=>{modelNames=Object.fromEntries(Object.entries(e.detail).map(([k,v])=>[k,v.connection_mode==='chatgpt_plan'?'ChatGPT 订阅'+(v.subscription_model?' · '+v.subscription_model:''):v.connection_mode==='claude_subscription'?'Claude Code · 预留':v.model||roomNames[k]]));$('#modelTag').textContent=selectedChat==='group'?'GPT + Claude':modelNames[selectedChat];roomButtons()});
function init(){wire();relay.wire();const labelDialogs=()=>document.querySelectorAll('dialog').forEach(d=>{const heading=d.querySelector('h2');if(heading&&!d.hasAttribute('aria-labelledby')){heading.id=heading.id||d.id+'Heading';d.setAttribute('aria-labelledby',heading.id)}});labelDialogs();document.addEventListener('DOMContentLoaded',labelDialogs,{once:true});const viewport=()=>document.documentElement.style.setProperty('--viewport',(window.visualViewport?.height||window.innerHeight)+'px');viewport();window.visualViewport?.addEventListener('resize',viewport);applyTheme();Promise.resolve(window.EmoiLegacyStorageReady).then(()=>wallpaperStore()).then(blob=>{if(blob){customWallpaperUrl=URL.createObjectURL(blob);if(prefs.theme==='custom')applyTheme()}}).catch(()=>{});openChat('gpt');relay.connect().catch(e=>toast(e.message));let day=today();setInterval(()=>{const d=today();if(d!==day){day=d;if(['calendar','todo'].includes(page)&&$('#workspaceDialog').open)renderPage()}},60000)}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
