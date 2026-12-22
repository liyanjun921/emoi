/* Shared navigation and living spaces. Mode only changes presentation. */
(() => {
'use strict';
const destinations=[
 ['chat','Message','聊天 · 朋友圈','chat'],
 ['study','书房','共读 · 日记 · 番外','bookcase'],
 ['room','Room','角色的私人空间','room'],
 ['repo','仓库','MCP · 插件','bookcase'],
 ['calendar','日历','日程 · 提醒事项','calendar'],
 ['world','My World','天气 · 设备 · 健康','activity'],
 ['health','健康','记录 · 历史 · 授权摘要','activity'],
 ['taobao','逛淘宝','商品搜索 · 收藏','apps'],
 ['xiaohongshu','小红书','笔记搜索 · 收藏','reading'],
 ['fund','奥罗丝财团','持仓记录 · 历史净值','calendar'],
 ['settings','设置','连接 · 外观','settings'],
 ['image-studio','画图室','生图 · 参考图 · 作品','photo'],
 ['qq-groups','QQ 群聊','外部 QQ 账号与授权群聊','chat'],
 ['guest-visits','好友串门','会客室留言板','chat'],
 ['play','娱乐室','音乐 · 涂鸦 · 论坛','apps'],
];
const styles=[['lilies','白百合'],['rain','雨窗'],['canopy','绿荫'],['cherry','暮樱']];
const app=()=>window.EmoiApp;
const msPerDay=86400000;
function todayNumber(){
 const now=new Date();
 return Date.UTC(now.getFullYear(),now.getMonth(),now.getDate())/msPerDay;
}
function action(u,label,fn){
 const b=u.create('button','ep-space-action',label);b.type='button';b.onclick=fn;return b;
}
function submit(u,label){
 const b=u.create('button','ep-space-action',label);b.type='submit';return b;
}
function field(u,form,label,input){
 const node=u.create('label','',label);node.append(input);form.append(node);return input;
}
function section(u,host,title){
 const node=u.create('section','ep-space-card');node.append(u.create('h2','',title));host.append(node);return node;
}
function status(u,host){
 const p=u.create('p','ep-space-status');p.setAttribute('role','status');host.append(p);return p;
}
function shelter(u,host,items){
 const list=u.create('div','ep-space-links');
 for(const [id,label,hint,icon,handler] of items)list.append(u.listItem(id,label,hint,icon,handler||(()=>u.openApp(id))));
 host.append(list);
}
function external(u,title,url){
 const a=u.create('a','ep-space-action',title);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;
}
function bind(form,button,result,work){
 form.onsubmit=async event=>{
  event.preventDefault();button.disabled=true;result.textContent='';
  try{await work()}catch(error){result.textContent=error.message}
  finally{button.disabled=false}
 };
}
function moodButton(u){
 const link=action(u,'记录心情',()=>u.openApp('mood'));
 link.classList.add('ep-home-mood');
 function update(rows){
  const date=new Date(),today=[date.getFullYear(),date.getMonth()+1,date.getDate()].map((x,i)=>i?String(x).padStart(2,'0'):x).join('-');
  const latest=rows.filter(row=>row.kind==='mood'&&row.scope==='private'&&row.data.date===today)
   .sort((a,b)=>b.created_at.localeCompare(a.created_at))[0];
  if(link.isConnected)link.textContent=latest?'今日心情 · '+latest.title:'记录心情';
 }
 queueMicrotask(()=>update(app().workspaceRecords()));
 void app().loadWorkspaceRecords().then(update).catch(()=>{});
 return link;
}
function home(root,u){
 root.className='ep-view ep-art-home';
 const scene=u.create('div','ep-art-home-scroll');
 const top=u.create('header','ep-art-home-top');
 top.append(u.create('h1','','Émoi'),u.actionButton('首页设置','settings',u.openSettings,'ep-art-round'));
 const clock=u.create('div','ep-art-clock');
 const date=u.create('span','');date.textContent=new Date().toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'});
 const time=u.create('time','');time.setAttribute('data-ep-clock','');
 clock.append(date,time);
 const pair=u.create('div','ep-art-pair');
 const together=action(u,'设置在一起的日期',()=>u.openSpace('anniversary'));
 together.classList.add('ep-art-together');
 const note=u.create('div','ep-art-note');
 pair.append(together,note);
 const grid=u.create('nav','ep-art-launcher');grid.setAttribute('aria-label','Émoi 应用');
 for(const [id,label,hint,glyph] of destinations){
  const btn=u.create('button','ep-art-app');btn.type='button';btn.dataset.artApp=id;btn.onclick=()=>u.openApp(id);
  const icon=u.create('span','ep-art-app-icon');icon.innerHTML=u.icon(glyph);
  const copy=u.create('span','ep-art-app-copy');copy.append(u.create('strong','',label),u.create('small','',hint));btn.append(icon,copy);grid.append(btn);
 }
 scene.append(top,clock,pair,moodButton(u),grid);root.append(scene);u.updateClock();
 function showDate(rows){
  const saved=rows.find(row=>row.kind==='event'&&row.data?.emoi_start);
  const elapsed=todayNumber()-Date.parse(saved?.data.date)/msPerDay;
  if(Number.isFinite(elapsed)&&elapsed>=0)together.textContent='在一起 '+elapsed+' 天';
 }
 function showNote(people){
  note.replaceChildren();
  const ready=people.filter(person=>person.profile?.room_note).sort((a,b)=>(b.profile.room_note_at||'').localeCompare(a.profile.room_note_at||''));
  if(ready.length){
   const person=ready[0];
   note.append(u.create('small','',person.name+' 留下的话'),u.create('p','',person.profile.room_note));
  }else{
   note.append(u.create('small','','留给你的一句话'),action(u,'去 Message',u.openMessages));
  }
 }
 showDate(app().workspaceRecords());showNote(u.contacts());
 void app().loadWorkspaceRecords().then(rows=>{if(scene.isConnected)showDate(rows)}).catch(()=>{});
 void u.refreshContacts().then(people=>{if(scene.isConnected)showNote(people)}).catch(()=>{});
}
function rail(u,person){
 if(document.querySelector('.ep-art-rail[open]'))return;
 const dialog=u.create('dialog','ep-art-rail');
 dialog.setAttribute('aria-label','Message 导航');
 const top=u.create('header','ep-art-rail-top');
 const who=person?.id?person:u.contacts()[0];
 const avatar=u.create('span','ep-rail-avatar',who?.name.slice(0,1));
 if(who)void window.EmoiAvatars?.paint(avatar,who.id,who.profile?.avatar);
 else avatar.innerHTML=u.icon('contacts');
 const identity=u.create('div');identity.append(u.create('h2','',who?.name||'Message'));
 top.append(avatar,identity,u.actionButton('关闭导航','x',()=>dialog.close(),'ep-art-round'));dialog.append(top);
 const rows=[
  [['moments','朋友圈','photo',u.openMoments]],
  [['chat','会话','chat',u.openMessages],['contacts','联系人 · AI 管理','contacts',u.openContacts],['room','Room','heart',()=>u.openSpace('room',person?.id&&u.contacts().some(item=>item.id===person.id)?person.id:undefined)]],
  [['study','书房','reading',()=>u.openSpace('study')],['story','共创小说','journal',()=>u.openSpace('story')],['albums','相册','photo',()=>u.openApp('albums')]],
  [['home','首页','room',u.openHome],['settings','消息设置','settings',u.openMessageSettings]],
 ];
 for(const group of rows){
  const part=u.create('div','ep-art-rail-group');
  for(const [id,label,icon,go] of group)part.append(u.listItem(id,label,'',icon,()=>{dialog.close();go()}));
  dialog.append(part);
 }
 const dark=action(u,'夜间模式',()=>dark.setAttribute('aria-pressed',String(app().toggleDark())));
 dark.className='ep-art-switch';
 dark.setAttribute('aria-pressed',String(document.body.dataset.dark==='true'));
 dialog.append(dark,action(u,'切换到小手机',()=>{dialog.close();u.toggleMode()}));
 dialog.addEventListener('click',event=>{if(event.target===dialog&&event.clientX>dialog.getBoundingClientRect().right)dialog.close()});
 dialog.addEventListener('close',()=>dialog.remove(),{once:true});document.body.append(dialog);dialog.showModal();
}
function study(u,host){
 const entries=[
  ['reading','共读','书架与批注','reading'],['story','共创小说','IF 线番外','journal',()=>u.openSpace('story')],
  ['cinema','观影','共看影院','cinema'],['theater','小剧场','角色卡与独立剧场','chat'],['journal','日记','我的本子和 AI 日记','journal'],
  ['date_scene','约会剧场','大纲、赴约、约会纪念','heart'],['english_pack','英语角','和联系人一起练习','reading'],
  ['duet','双人日记','各自写下再一起打开','journal',()=>document.querySelector('#openDuet')?.click()],
  ['anniversary','纪念日倒计时','与日历共用重要日子','calendar',()=>u.openSpace('anniversary')],
 ];
 if(!u.isArt()){shelter(u,host,entries);return}
 const cover=u.create('button','ep-study-cover');cover.type='button';cover.onclick=()=>u.openApp('reading');
 cover.append(u.create('span','','共读书架'),u.create('small','','打开书架'));
 host.append(cover);const shelves=u.create('div','ep-study-shelves');host.append(shelves);
 shelter(u,shelves,entries);
 function setCount(rows){
  const books=rows.filter(row=>row.kind==='book');
  const stories=rows.filter(row=>row.kind==='journal'&&row.data?.emoi_story);
  for(const [key,count] of [['reading',books.length],['story',stories.length]]){
   const hint=shelves.querySelector('[data-entry='+key+'] small');
   if(hint&&count)hint.textContent=key==='reading'?count+' 本书':count+' 篇番外';
  }
 }
 setCount(app().workspaceRecords());void app().loadWorkspaceRecords().then(rows=>{if(host.isConnected)setCount(rows)}).catch(()=>{});
}
function anniversary(u,host){
 const card=section(u,host,'在一起的第一天');
 const form=u.create('form','ep-space-form');
 const date=field(u,form,'开始日期',u.create('input'));date.type='date';date.required=true;
 const button=submit(u,'保存日期');form.append(button);card.append(form);
 const result=status(u,card);
 const list=section(u,host,'纪念日倒计时');
 const rowsHost=u.create('div','ep-space-links');list.append(rowsHost);
 function paint(records){
  const start=records.find(row=>row.kind==='event'&&row.data?.emoi_start);
  if(!date.value)date.value=start?.data.date||'';
  rowsHost.replaceChildren();
  const current=todayNumber(),year=new Date(current*msPerDay).getUTCFullYear();
  const rows=records.filter(row=>row.kind==='event'&&row.data?.special&&row.data.date&&!row.data.emoi_start);
  for(const row of rows){
   const [y,m,d]=row.data.date.split('-').map(Number);
   const dayOf=Y=>Date.UTC(Y,m-1,Math.min(d,new Date(Date.UTC(Y,m,0)).getUTCDate()))/msPerDay;
   let day=dayOf(row.data.yearly?year:y);
   if(row.data.yearly&&day<current)day=dayOf(year+1);
   const gap=day-current;
   const entry=u.create('div','ep-anniversary-row');
   entry.append(u.listItem(row.id,row.title,gap===0?'就是今天':gap>0?'还有 '+gap+' 天':'已过去 '+(-gap)+' 天','calendar',()=>app().editEvent(row)));
   if(dayOf(y)<=current)entry.append(action(u,'回看那天',()=>u.openApp('family',{day:row.data.date})));
   rowsHost.append(entry);
  }
  if(!rows.length)rowsHost.append(u.create('p','ep-space-status','还没有标记为重要日子的日程。'));
 }
 list.append(action(u,'添加纪念日',()=>app().editEvent(null,{special:true,yearly:true})));
 bind(form,button,result,async()=>{
  const records=await app().loadWorkspaceRecords();
  const prior=records.find(row=>row.kind==='event'&&row.data?.emoi_start);
  await app().putWorkspaceRecord({...prior,kind:'event',scope:'shared',title:'在一起的第一天',content:'',data:{emoi_start:true,date:date.value}});
  result.textContent='已保存';
 });
 const update=()=>{if(host.isConnected)paint(app().workspaceRecords())};
 host.addEventListener('emoi-workspace-update',update);
 paint(app().workspaceRecords());void app().loadWorkspaceRecords().then(rows=>{if(list.isConnected)paint(rows)}).catch(error=>{result.textContent=error.message});
}
async function saveStoryFile(row,format,chapter=null,includeDrafts=false){
 if(!window.EmoiRelay?.enabled)throw Error('请先连接 Émoi 服务器。');
 const query=new URLSearchParams({format});
 if(chapter)query.set('chapter_id',chapter.id);
 if(includeDrafts)query.set('include_drafts','true');
 const file=await window.EmoiRelay.request('/emoi/workspace/stories/'+encodeURIComponent(row.id)+'/export?'+query,{blob:true});
 const url=URL.createObjectURL(file),link=document.createElement('a');
 const title=chapter?row.title+' · '+chapter.title:row.title;
 link.href=url;link.download=(title.replace(/[<>:"/\\|?*]/g,'_').slice(0,90)||'作品')+'.'+format;
 link.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
}
async function storyFromActivity(kind,id,setId){
 if(!window.EmoiRelay?.enabled)throw Error('连接 Émoi 服务器后可以保存番外。');
 const {item}=await window.EmoiRelay.json('/emoi/workspace/stories/from-activity','POST',{kind,id,...(setId?{set_id:setId}:{})});
 const workspace=document.querySelector('#workspaceDialog');if(workspace?.open)workspace.close();
 window.EmoiUiMode.openSpace('story',item.id);
}

function stories(u,host,initialId){
 const initial=initialId&&typeof initialId==='object'?initialId:null;
 const card=section(u,host,'IF 线番外');
 const list=u.create('div','ep-space-links');
 const art=u.isArt();
 const search=u.create('input','ep-art-search');search.type='search';search.placeholder='搜索番外';search.setAttribute('aria-label','搜索番外');
 if(art)card.append(search,action(u,'新建番外',()=>select(null,true)));
 card.append(list);
 const reader=u.create('article','ep-story-page');reader.hidden=true;host.append(reader);
 const editor=section(u,host,'新建番外');
 const title=editor.querySelector('h2');
 const form=u.create('form','ep-space-form');
 const name=field(u,form,'标题',u.create('input'));name.maxLength=160;name.required=true;
 const content=field(u,form,'序言或独立短篇正文',u.create('textarea'));content.rows=6;content.maxLength=24000;
 const outline=field(u,form,'全书大纲',u.create('textarea'));outline.rows=4;outline.maxLength=2500;
 const button=submit(u,'保存番外');
 const fresh=action(u,art?'返回书架':'新建',()=>select(null,!art));
 const remove=action(u,'删除番外',async()=>{
  if(!selected)return;
  try{if(await app().deleteWorkspaceRecord(selected)){select(null);paint(app().workspaceRecords())}}
  catch(error){result.textContent=error.message}
 });
 form.append(button,fresh,remove);editor.append(form);
 const partner=field(u,editor,'共创联系人',u.create('select'));
 partner.add(new Option('选择联系人',''));
 function showPeople(people){
  const value=partner.value||initial?.contactId||'';
  partner.replaceChildren(new Option('选择联系人',''));
  for(const person of people)partner.add(new Option(person.name,person.id));
  partner.value=value;
 }
 showPeople(u.contacts());void u.refreshContacts().then(showPeople);
 const role=field(u,editor,'沿用剧场角色卡（选填）',u.create('select'));
 const writingRequest=field(u,editor,'这次怎么写（选填）',u.create('textarea'));
 writingRequest.rows=2;writingRequest.maxLength=1200;writingRequest.value=initial?.instructions||'';
 function showRoles(rows){
  const value=role.value||initial?.roleCardId||'';
  role.replaceChildren(new Option('不指定角色卡',''),...rows.filter(row=>row.kind==='theater_card'&&row.scope==='shared')
   .map(row=>new Option(row.title,row.id)));
  role.value=value;
 }
 const outlineButton=action(u,'请 AI 拟大纲',()=>chapterAction(()=>suggest('outline'),result));
 const outlinePreview=u.create('section','ep-space-card');outlinePreview.hidden=true;
 editor.append(outlineButton,outlinePreview);
 const send=action(u,'在 Message 里续写',async()=>{
  if(!partner.value){result.textContent='请选择一位联系人。';return}
  if(!name.value.trim()){result.textContent='先填写番外标题。';return}
  send.disabled=true;
  try{
   const saved=await saveStory();
   const text='我们一起写 IF 线番外《'+saved.title+'》。请接着下面的情节续写。'+(saved.content.trim()?'\n\n'+saved.content.slice(-8800):'');
   u.openContactConversation(partner.value,text,saved.id);
  }catch(error){result.textContent=error.message}
  finally{send.disabled=false}
 });
 const publishStory=action(u,'保存并发布到共读',async()=>{
  if(!window.EmoiRelay?.enabled){result.textContent='连接 Émoi 服务器后可以发布。';return}
  if(!name.value.trim()||(!content.value.trim()&&!chapters().length)){result.textContent='请先填写标题和正文或章节。';return}
  publishStory.disabled=button.disabled=true;
  try{
   const saved=await saveStory();
   const data=await publish(saved,chapters().filter(finished));
   const rows=await app().loadWorkspaceRecords();
   select(rows.find(row=>row.id===saved.id)||saved,true);
   paint(rows);
   showEdition(result,data);
  }catch(error){result.textContent=error.message}
  finally{publishStory.disabled=button.disabled=false}
 });
 const exportButtons=u.create('div','ep-native-actions');
 const includeDrafts=field(u,exportButtons,'导出时包含草稿',u.create('input'));includeDrafts.type='checkbox';
 for(const [format,label] of [['txt','导出 TXT'],['docx','导出 Word']]){
  exportButtons.append(action(u,label,()=>void exportStory(format)));
 }
 editor.append(send,publishStory,exportButtons,u.create('p','ep-reality-hint','发布时收录已完成的章节。书架上的旧版和批注可以继续打开。'));
 const result=status(u,editor);
 const sourceTools=u.create('div','ep-native-actions');host.append(sourceTools);
 const editions=section(u,host,'已发布的阅读版');editions.hidden=true;
 const editionList=u.create('div','ep-space-links'),sharePanel=u.create('section','ep-space-card');sharePanel.hidden=true;
 editions.append(editionList,sharePanel);
 const chapterPanel=section(u,host,'章节');
 const chapterList=u.create('div','ep-space-links');
 const chapterForm=u.create('form','ep-space-form');
 const chapterNumber=field(u,chapterForm,'章号',u.create('input'));
 chapterNumber.type='number';chapterNumber.min=1;chapterNumber.max=40;chapterNumber.required=true;
 const chapterTitle=field(u,chapterForm,'章节标题',u.create('input'));chapterTitle.maxLength=160;chapterTitle.required=true;
 const chapterText=field(u,chapterForm,'章节正文',u.create('textarea'));
 chapterText.maxLength=24000;chapterText.required=true;chapterText.rows=9;
 const chapterState=u.create('span','ep-space-status');
 const saveChapterButton=submit(u,'保存为草稿');
 const chapterActions=u.create('div','ep-native-actions');
 const chapterPreview=u.create('section','ep-space-card');chapterPreview.hidden=true;
 const chapterShare=u.create('section','ep-space-card');chapterShare.hidden=true;
 chapterPanel.append(chapterList,chapterForm,chapterActions,chapterPreview,chapterShare);
 const chapterStatus=status(u,chapterPanel);
 const artwork=u.create('details','ep-space-card');artwork.hidden=true;
 const artForm=u.create('form','ep-space-form'),artStatus=status(u,artwork),artView=u.create('figure','ep-story-illustration');
 const artPrompt=field(u,artForm,'画面描述（选填）',u.create('textarea'));artPrompt.rows=2;artPrompt.maxLength=600;
 const artReference=field(u,artForm,'使用共创联系人的人物参考图',u.create('input'));artReference.type='checkbox';
 const artButton=submit(u,'生成章节插画');
 artForm.append(artButton);artwork.prepend(u.create('summary','','章节插画'),artForm,artView);
 chapterPanel.append(artwork);
 let selected=null,chapter=null,chapterBusy=false,requested=initial?null:initialId,artTicket=0;
 const finished=row=>row.data.chapter_status!=='draft';
 const storyPath=story=>'/emoi/workspace/stories/'+encodeURIComponent(story.id);
 const artPath=(story,row)=>storyPath(story)+'/chapters/'+encodeURIComponent(row.id)+'/art';
 function chapters(){
  return app().workspaceRecords().filter(row=>row.kind==='story_chapter'&&row.data.story_id===selected?.id)
   .sort((a,b)=>a.data.number-b.data.number);
 }
 function publish(story,rows,one=null){
  if(!window.EmoiRelay?.enabled)throw Error('连接 Émoi 服务器后可以发布。');
  const chapterVersions=Object.fromEntries(rows.map(row=>[row.id,row.version]));
  return window.EmoiRelay.json(storyPath(story)+'/publish','POST',{
   version:story.version,chapter_versions:chapterVersions,...(one?{chapter_id:one.id}:{}),
  });
 }
 function showEdition(target,{item,created}){
  target.textContent=created?'已发布到共读书架。':'共读书架已有这份阅读版。';
  target.append(action(u,'打开阅读版',()=>u.openApp('reading',{bookId:item.id})));
 }
 function paintEditions(){
  editionList.replaceChildren();sharePanel.hidden=true;
  const books=selected?app().workspaceRecords().filter(row=>row.kind==='book'&&row.scope===selected.scope
   &&row.data?.source_story_id===selected.id).sort((a,b)=>String(b.created_at).localeCompare(a.created_at)):[];
  editions.hidden=!books.length;
  for(const book of books){
   const row=u.create('div','ep-native-actions');
   row.append(u.create('span','',book.title+' · '+String(book.created_at||'').slice(0,10)),
    action(u,'打开阅读版',()=>u.openApp('reading',{bookId:book.id})));
   if(book.scope==='shared'&&window.EmoiRelay?.enabled)row.append(action(u,'分享到聊天',()=>{
    const para=book.content.split(/\n\s*\n/).findIndex(text=>text.trim());
    if(para<0)return;
    window.EmoiHomeActivities.shareInMessage(sharePanel,u,'分享《'+book.title+'》',
     {kind:'reading',book_id:book.id,title:book.title,para,draft:'一起读这份番外吧。'},{el:u.create,button:(text,fn)=>action(u,text,fn)});
   }));
   editionList.append(row);
  }
 }
 function paintChapters(){
  chapterList.replaceChildren();
  for(const row of chapters()){
   chapterList.append(u.listItem(row.id,'第 '+row.data.number+' 章 · '+row.title,
    (finished(row)?'已完成':'草稿')+' · '+row.content.slice(0,52),'reading',()=>selectChapter(row)));
  }
 }
 function unchangedChapter(){
  return chapter&&chapter.content===chapterText.value&&chapter.title===chapterTitle.value.trim()
   &&chapter.data.number===Number(chapterNumber.value);
 }
 function syncChapterState(){
  const confirmed=chapter&&finished(chapter);
  const changed=chapter&&!unchangedChapter();
  chapterState.textContent=!chapter?'未保存':changed?'有未保存的改动':confirmed?'已完成':'草稿';
  saveChapterButton.textContent=confirmed&&!changed?'章节已完成':'保存草稿';
  saveChapterButton.disabled=Boolean(confirmed&&!changed);
  artwork.hidden=!chapter||!window.EmoiRelay?.enabled;
 }
 function selectChapter(row){
  chapter=row;
  const numbers=new Set(chapters().map(row=>row.data.number));
  chapterNumber.value=row?.data.number||Array.from({length:40},(_,i)=>i+1).find(number=>!numbers.has(number))||'';
  chapterTitle.value=row?.title||'';chapterText.value=row?.content||'';deleteChapter.hidden=!row;
  chapterStatus.textContent='';chapterPreview.hidden=true;chapterShare.hidden=true;
  artPrompt.value='';artView.replaceChildren();artStatus.textContent='';artTicket++;
  syncChapterState();paintChapters();if(artwork.open)void loadArt();
 }
 async function saveChapter(state){
  if(!selected||!chapterForm.reportValidity()||!chapterTitle.value.trim()||!chapterText.value.trim())throw Error('请填写章号、标题和正文。');
  if(unchangedChapter()&&finished(chapter)===(state==='complete'))return chapter;
  const row=await app().putWorkspaceRecord({...chapter,kind:'story_chapter',scope:selected.scope,
   title:chapterTitle.value.trim(),content:chapterText.value,
   data:{...chapter?.data,story_id:selected.id,number:Number(chapterNumber.value),chapter_status:state}});
  selectChapter(row);
  return row;
 }
 async function chapterAction(work,target=chapterStatus){
  if(chapterBusy)return;
  chapterBusy=true;chapterPanel.inert=true;editor.inert=true;
  try{await work()}catch(error){target.textContent=error.message}
  finally{chapterBusy=false;chapterPanel.inert=false;editor.inert=false}
 }
 async function loadArt(){
  if(!chapter||artwork.hidden)return;
  const ticket=++artTicket;
  try{
   const {items}=await window.EmoiRelay.request(artPath(selected,chapter));
   if(ticket===artTicket&&artwork.isConnected)await showArt(items,ticket);
  }catch(error){if(ticket===artTicket)artStatus.textContent=error.message}
 }
 async function showArt(items,ticket){
  artView.replaceChildren();
  if(!items.length){artStatus.textContent='这一版还没有插画。';return}
  const {file,caption}=items[0],source=await window.EmoiRelay.media({url:'/uploads/'+file});
  if(ticket!==artTicket||!artwork.isConnected)return;
  const image=u.create('img','reading-illustration');image.src=source;image.alt=caption;
  artView.append(image,u.create('figcaption','',caption));artStatus.textContent='插画已保存，将随这一版章节发布和导出到 Word。';
 }
 artwork.addEventListener('toggle',()=>{if(artwork.open)void loadArt()});
 artForm.onsubmit=event=>{
  event.preventDefault();
  void chapterAction(async()=>{
   if(!partner.value)throw Error('请选择一位共创联系人。');
   const prompt=artPrompt.value,useReference=artReference.checked;
   const row=await saveChapter(unchangedChapter()&&finished(chapter)?'complete':'draft');
   const ticket=++artTicket;
   artStatus.textContent='正在生成插画…';
   const {items}=await window.EmoiRelay.request(artPath(selected,row),{method:'POST',timeout:75000,
    body:JSON.stringify({contact_id:partner.value,version:row.version,prompt,use_reference:useReference})});
   if(ticket===artTicket&&artwork.isConnected)await showArt(items,ticket);
  },artStatus);
 };
 async function suggest(mode){
  if(!window.EmoiRelay?.enabled)throw Error('连接 Émoi 服务器后可以生成建议。');
  if(!partner.value)throw Error('请选择一位共创联系人。');
  if(!name.value.trim())throw Error('请先填写番外标题。');
  const isOutline=mode==='outline',target=isOutline?result:chapterStatus,pane=isOutline?outlinePreview:chapterPreview;
  const number=Number(chapterNumber.value),heading=chapterTitle.value.trim(),original=chapterText.value;
  if(!isOutline&&(!Number.isInteger(number)||number<1||number>40||!heading))throw Error('请先填写章号和章节标题。');
  const story=await saveStory();
  if(!selected){
   requested='';
   selected=story;title.textContent='编辑番外';remove.hidden=false;chapterPanel.hidden=false;
   paint(app().workspaceRecords());selectChapter(null);
  }else selected=story;
  pane.hidden=true;target.textContent='正在准备创作建议…';
  const {text,author}=await window.EmoiRelay.request(storyPath(story)+'/writing',{method:'POST',timeout:100000,
   body:JSON.stringify({version:story.version,mode,number,title:heading,draft:original,
    contact_id:partner.value,card_id:role.value,instructions:writingRequest.value})});
  if(!pane.isConnected)return;
  const next=mode==='continue'?[original.trimEnd(),text].filter(Boolean).join('\n\n'):text;
  const apply=action(u,isOutline?'采用这份大纲':mode==='continue'?'追加到正文':'放入章节编辑器',()=>{
   if(!isOutline&&(chapterText.value!==original||Number(chapterNumber.value)!==number||chapterTitle.value.trim()!==heading)){
    target.textContent='章节已编辑，请重新生成建议。';return;
   }
   if(next.length>(isOutline?2500:24000)){target.textContent='建议超出保存上限，可以复制部分内容。';return}
   if(isOutline)outline.value=next;
   else {chapterText.value=next;syncChapterState()}
   pane.hidden=true;target.textContent=isOutline?'已放入大纲栏，保存番外后生效。':'已放入章节编辑器，保存草稿后生效。';
  });
  pane.replaceChildren(u.create('h3','',author+' 的建议'),u.create('p','ep-native-text ep-story-suggestion',text),apply,
   action(u,'舍弃建议',()=>{pane.hidden=true;target.textContent=''}));
  pane.hidden=false;target.textContent='';
 }
 const deleteChapter=action(u,'删除章节',()=>chapterAction(async()=>{
  if(chapter&&await app().deleteWorkspaceRecord(chapter))selectChapter(null);
 }));
 for(const control of [chapterNumber,chapterTitle,chapterText])control.oninput=syncChapterState;
 chapterForm.append(chapterState,saveChapterButton,
  action(u,'确认本章写完',()=>chapterAction(async()=>{await saveChapter('complete');chapterStatus.textContent='本章已确认，可以发布和邀请共读。'})));
 chapterForm.onsubmit=event=>{event.preventDefault();void chapterAction(async()=>{await saveChapter('draft');chapterStatus.textContent='草稿已保存。'})};
 async function releaseChapter(){
  if(!unchangedChapter()||!finished(chapter))throw Error('请先确认当前正文已写完。');
  const story=await saveStory();selected=story;
  const data=await publish(story,[chapter],chapter);
  await app().loadWorkspaceRecords();paintEditions();showEdition(chapterStatus,data);
  return data.item;
 }
 chapterActions.append(action(u,'新建章节',()=>selectChapter(null)),deleteChapter,
  ...[['draft','AI 写初稿'],['continue','AI 续写'],['revise','AI 改稿']].map(([mode,label])=>
   action(u,label,()=>chapterAction(()=>suggest(mode)))),
  action(u,'去 Message 续写',()=>chapterAction(async()=>{
   if(!partner.value)throw Error('请选择一位联系人。');
   const story=await saveStory();selected=story;
   const saved=await saveChapter(unchangedChapter()&&finished(chapter)?'complete':'draft');
   const text='我们一起续写《'+story.title+'》的第 '+saved.data.number+' 章《'+saved.title+'》。请接着写。\n\n'+saved.content.slice(-8800);
   u.openContactConversation(partner.value,text,saved.id);
  })),
  action(u,'发布本章',()=>chapterAction(releaseChapter)),
  action(u,'邀请共读本章',()=>chapterAction(async()=>{
   if(selected.scope!=='shared')throw Error('只有共享番外可以发起共读。');
   const book=await releaseChapter();
   window.EmoiUiMode.shareWorkspaceAttachment(chapterShare,{kind:'reading_invite',title:book.title,book_id:book.id,para:0});
  })),
  ...[['txt','本章 TXT'],['docx','本章 Word']].map(([format,label])=>action(u,label,()=>chapterAction(async()=>{
   if(!unchangedChapter())throw Error('请先保存当前章节。');
   await saveStoryFile(selected,format,chapter,includeDrafts.checked);
   chapterStatus.textContent='导出已开始。';
  }))));
 async function exportStory(format){
  try{const row=await saveStory();selected=row;await saveStoryFile(row,format,null,includeDrafts.checked);result.textContent='导出已开始。'}
  catch(error){result.textContent=error.message}
 }
 function select(row,editing=!art){
  if(chapterBusy)return;
  selected=row;
  const source=row?.data.activity_source;
  const readingSource=()=>action(u,'回看原摘记',()=>u.openApp('reading',{bookId:source.id,noteSetId:source.set_id}));
  const familySource=()=>action(u,'回看原家庭回顾',()=>u.openApp('family',{recordId:source.id}));
  const tripSource=()=>action(u,'回看旅行回忆',()=>u.openApp('trip',{tripId:source.trip_id,memoryId:source.id}));
  chapterPanel.hidden=!row||!editing;selectChapter(null);
  if(art){
   card.hidden=Boolean(row)||editing;reader.hidden=!row||editing;editor.hidden=!editing;
   if(row&&!editing){
    const tools=u.create('div','ep-story-page-tools');tools.append(action(u,'书架',()=>select(null)),action(u,'编辑与续写',()=>select(row,true)));
    if(source?.kind==='reading_notes')tools.append(readingSource());
    if(source?.kind==='family_recap')tools.append(familySource());
    if(source?.kind==='trip_memory')tools.append(tripSource());
    const body=u.create('div','ep-story-prose');
    for(const paragraph of (row.content||'').split(/\n\s*\n/))body.append(u.create('p','',paragraph));
    for(const chapter of chapters().filter(finished)){
     body.append(u.create('h3','','第 '+chapter.data.number+' 章 · '+chapter.title));
     for(const paragraph of chapter.content.split(/\n\s*\n/))body.append(u.create('p','',paragraph));
    }
    reader.replaceChildren(tools,u.create('h2','',row.title),body);host.scrollTop=0;
   }
  }
  title.textContent=row?'编辑番外':'新建番外';name.value=row?.title||'';content.value=row?.content||'';outline.value=row?.data.story_outline||'';
  remove.hidden=!row;result.textContent='';outlinePreview.hidden=true;
  sourceTools.replaceChildren();
  if(source?.kind==='theater')sourceTools.append(action(u,'回看原剧场',()=>u.openApp('theater',source.id)));
  if(source?.kind==='adventure')sourceTools.append(action(u,'回看原冒险',()=>u.openApp('tabletop',{gameId:source.id})));
  if(source?.kind==='cinema')sourceTools.append(action(u,'回看观影记录',()=>u.openApp('cinema',{recordId:source.id})));
  if(source?.kind==='reading_notes')sourceTools.append(readingSource());
  if(source?.kind==='family_recap')sourceTools.append(familySource());
  if(source?.kind==='trip_memory')sourceTools.append(tripSource());
  sourceTools.hidden=!sourceTools.childElementCount;
  paintEditions();
 }
 function paint(rows){
  list.replaceChildren();
  showRoles(rows);
  const query=art?search.value.trim().toLocaleLowerCase():'';
  const stories=rows.filter(row=>row.kind==='journal'&&row.data?.emoi_story&&row.title.toLocaleLowerCase().includes(query));
  for(const row of stories)list.append(u.listItem(row.id,row.title,row.content.slice(0,65),'bookcase',()=>{requested='';select(row)}));
  if(!stories.length)list.append(u.create('p','ep-space-status','还没有番外。'));
  const requestedStory=requested&&stories.find(row=>row.id===requested);
  if(requestedStory){requested='';select(requestedStory,true)}
  paintChapters();paintEditions();
 }
 function saveStory(){
  if(!name.value.trim())throw Error('请填写番外标题。');
  const storyOutline=outline.value.trim(),storyTitle=name.value.trim();
  if(selected&&selected.title===storyTitle&&selected.content===content.value
   &&(selected.data.story_outline||'')===storyOutline)return selected;
  return app().putWorkspaceRecord({...selected,kind:'journal',scope:selected?.scope||'shared',
   title:storyTitle,content:content.value,data:{...selected?.data,emoi_story:true,story_outline:storyOutline}});
 }
 bind(form,button,result,async()=>{
  select(await saveStory(),true);paint(app().workspaceRecords());result.textContent='番外已保存';
 });
 search.oninput=()=>paint(app().workspaceRecords());
 select(null,Boolean(initial)||!art);paint(app().workspaceRecords());
 void app().loadWorkspaceRecords().then(rows=>{if(list.isConnected)paint(rows)}).catch(error=>{result.textContent=error.message});
}
function room(u,host,id){
 if(!id){
  const list=section(u,host,'选择联系人');
  function paint(people){
   if(!list.isConnected)return;
   list.querySelectorAll('.ep-space-links,.ep-space-status,.ep-space-action').forEach(node=>node.remove());
   if(!people.length){list.append(action(u,'前往联系人管理',u.openContacts));return}
   shelter(u,list,people.map(person=>[person.id,person.name,'打开私人 Room','room',()=>u.openSpace('room',person.id)]));
  }
  paint(u.contacts());void u.refreshContacts().then(paint);
  return;
 }
 const person=u.contacts().find(item=>item.id===id);
 if(!person){host.append(action(u,'返回 Room',()=>u.openSpace('room')));return}
 const feature=section(u,host,person.name+' 的 Room');
 feature.classList.add('ep-room-scene');feature.dataset.roomTheme=person.profile?.room_theme||'lilies';
 const avatar=u.create('span','ep-room-avatar',person.name.slice(0,1));
 feature.prepend(avatar);void window.EmoiAvatars?.paint(avatar,person.id,person.profile?.avatar);
 const quote=u.create('p','ep-room-note',person.profile?.room_note||'');quote.hidden=!quote.textContent;feature.append(quote);
 const runtime=section(u,host,'私人空间');
 const scope=person.profile?.desire_scope;
 const rows=scope?[
  ['desire','欲望','驱动、生物钟与身体状态','activity',()=>u.openRuntime(person,'body')],
  ['xinchao','心潮','此刻与潮汐','heart',()=>u.openRuntime(person,'xinchao')],
  ['decision','自主决策','唤醒记录与行动足迹','calendar',()=>u.openRuntime(person,'ledger')],
 ]:[['bind-runtime','绑定欲望与心潮空间','先在联系人档案选择运行空间','activity',()=>u.openContactDetail(id)]];
 rows.push(['ob','OB 记忆',person.profile?.ob_server?'查看此联系人的记忆空间':'绑定此联系人的 OB 空间','memory',()=>u.openOb(person)]);
 shelter(u,runtime,rows);
 if(window.EmoiRelay?.enabled&&window.EmoiTripMemories){
  const memories=section(u,host,'专属旅行回忆');
  window.EmoiTripMemories.room(memories,u,{el:u.create,button:(label,click)=>action(u,label,click),status:panel=>status(u,panel)},id);
 }
 const decorate=section(u,host,'布置房间');
 const form=u.create('form','ep-space-form');
 const picker=field(u,form,'房间背景',u.create('select'));
 for(const [value,label] of styles)picker.add(new Option(label,value));
 picker.value=person.profile?.room_theme||'lilies';
 const ai=field(u,form,'允许联系人布置自己的 Room 和留言',u.create('input'));ai.type='checkbox';ai.checked=person.profile?.room_self_edit!==false;
 const button=submit(u,'保存布置');form.append(button);decorate.append(form);
 decorate.append(action(u,'请她布置 Room',()=>u.openContactConversation(person.id,'你可以按自己的喜好布置你的 Room，也可以在首页留下一句话。')));
 const result=status(u,decorate);
 bind(form,button,result,async()=>{
  await u.patchRoom(person,{room_theme:picker.value,room_self_edit:ai.checked});
  feature.dataset.roomTheme=picker.value;result.textContent='Room 已保存';
 });
 void u.refreshContacts().then(()=>{
  if(!feature.isConnected||form.contains(document.activeElement))return;
  feature.dataset.roomTheme=person.profile?.room_theme||'lilies';picker.value=feature.dataset.roomTheme;
  ai.checked=person.profile?.room_self_edit!==false;
  quote.textContent=person.profile?.room_note||'';quote.hidden=!quote.textContent;
 });
}
function weatherText(code){
 if(code===0)return '晴';
 if(code<=3)return '多云';
 if(code<=48)return '有雾';
 if(code<=67)return '降雨';
 if(code<=77)return '降雪';
 if(code<=82)return '阵雨';
 return code<=86?'阵雪':'雷雨';
}
async function weatherRequest(origin,params){
 const url=new URL(origin);
 url.search=new URLSearchParams(params);
 const response=await fetch(url,{signal:AbortSignal.timeout(10000)});
 if(!response.ok)throw new Error('天气服务暂时不可用。');
 return response.json();
}
function world(u,host){
 const weather=section(u,host,'天气');
 let forecastTicket=0;
 const cityForm=u.create('form','ep-space-form');
 const city=field(u,cityForm,'城市',u.create('input'));city.placeholder='例如 Shanghai 或 上海';city.required=true;city.maxLength=80;
 const search=submit(u,'查找城市');cityForm.append(search);weather.append(cityForm);
 const matches=u.create('div','ep-space-links');weather.append(matches);const result=status(u,weather);
 weather.append(external(u,'天气数据 · Open-Meteo','https://open-meteo.com/'));
 async function forecast(location){
  const ticket=++forecastTicket;
  result.textContent='正在读取天气…';
  try{
   const value=await weatherRequest('https://api.open-meteo.com/v1/forecast',{latitude:location.latitude,longitude:location.longitude,
    current:'temperature_2m,weather_code',timezone:'auto'});
   if(!Number.isFinite(value.current?.temperature_2m)||!Number.isFinite(value.current.weather_code))throw new Error('天气数据暂未返回。');
   if(ticket===forecastTicket)result.textContent=location.name+' · '+weatherText(value.current.weather_code)+' · '+value.current.temperature_2m+' °C';
  }catch(error){if(ticket===forecastTicket)result.textContent=error.message}
 }
 bind(cityForm,search,result,async()=>{
  ++forecastTicket;matches.replaceChildren();result.textContent='正在搜索…';
  const found=await weatherRequest('https://geocoding-api.open-meteo.com/v1/search',{name:city.value.trim(),count:'5',language:'zh',format:'json'});
  const rows=found.results||[];result.textContent=rows.length?'请选择城市。':'没有找到这个城市。';
  for(const loc of rows)matches.append(action(u,[loc.name,loc.admin1,loc.country].filter(Boolean).join(' · '),()=>void forecast(loc)));
 });
 const locate=action(u,'使用大致位置查天气',()=>{
  if(!navigator.geolocation){result.textContent='当前浏览器不支持定位。';return}
  const ticket=++forecastTicket;
  locate.disabled=true;result.textContent='正在读取一次定位…';
  navigator.geolocation.getCurrentPosition(({coords})=>{
   locate.disabled=false;
   if(ticket!==forecastTicket||!weather.isConnected)return;
   void forecast({name:'附近天气',latitude:Number(coords.latitude.toFixed(2)),longitude:Number(coords.longitude.toFixed(2))});
  },()=>{
   locate.disabled=false;
   if(ticket===forecastTicket)result.textContent='定位未成功，可按城市查询。';
  },{enableHighAccuracy:false,maximumAge:60000,timeout:8000});
 });
 weather.append(locate,u.create('p','ep-reality-hint','点击后向 Open-Meteo 发送约一公里精度的坐标查询天气。'));
 window.EmoiReality?.open(u,host);
 const health=section(u,host,'健康系统');
 health.append(action(u,'健康记录',()=>u.openApp('health')));
 const form=u.create('form','ep-space-form');
 const url=field(u,form,'已有健康看板网址',u.create('input'));url.type='url';url.placeholder='https://';url.maxLength=1000;
 const key='emoi-health-dashboard-v1';
 function safeUrl(value){try{const parsed=new URL(value);return parsed.protocol==='https:'&&!parsed.username&&!parsed.password?parsed.href:''}catch{return ''}}
 try{url.value=safeUrl(localStorage.getItem(key))}catch{}
 const saved=submit(u,'保存网址');form.append(saved);health.append(form);
 const resultHealth=status(u,health);
 let link;
 function show(){link?.remove();const href=safeUrl(url.value);if(href){link=external(u,'打开健康看板',href);health.insertBefore(link,form)}}
 bind(form,saved,resultHealth,async()=>{
  if(url.value&&!safeUrl(url.value))throw new Error('请输入有效的 HTTPS 网址。');
  localStorage.setItem(key,safeUrl(url.value));show();resultHealth.textContent='已保存';
 });
 show();
}
function open(root,name,u,id){
 const titles={study:'书房',room:'Room',world:'My World',play:'娱乐室',story:'共创小说',anniversary:'纪念日倒计时'};
 const back=name==='room'&&id?()=>u.openSpace('room'):['story','anniversary'].includes(name)?()=>u.openSpace('study'):u.openHome;
 const art=u.isArt()&&['study','story'].includes(name);
 if(art)root.classList.add('ep-editorial-page','ep-art-'+name);
 root.append(art?window.EmoiArtPages.title(u,titles[name],back):u.header(titles[name],back));
 const host=u.create('div','ep-list-scroll ep-space-body');root.append(host);
 if(art)root.append(window.EmoiArtPages.nav(u,name));
 if(name==='study')study(u,host);
 if(name==='story')stories(u,host,id);
 if(name==='anniversary')anniversary(u,host);
 if(name==='room')room(u,host,id);
 if(name==='world'){
  shelter(u,host,[['wish','许愿池','记下想做的事','heart'],['gift','爱的印记','保存留给彼此的礼物','photo'],['wallet','虚拟钱包','点数余额与往来','heart'],
   ['ingredient','小厨房','食材库存和菜谱','room'],['trip','旅行','行程与日历','calendar'],
   ['family','家庭动态','共同生活的记录','journal'],['mood','我的心情','记录与回看','heart'],['memo','私密备忘','记事、搜索与完成归档','journal'],['guestbook','会客室','邀请朋友留消息','chat']]);
  world(u,host);
 }
 if(name==='play'){
  shelter(u,host,[['track','音乐站','曲目库与播放器','activity'],['doodle','涂鸦板','绘画与回忆墙','compose'],
   ['tabletop','游戏桌','吹牛骰子、德州扑克与骰子冒险','apps'],['pet','家里小宠','喂食与照顾','heart']]);
  section(u,host,'论坛').append(external(u,'打开 Galatea’s Garden','https://galatea.game/'));
 }
}
window.EmoiSpaces={home,rail,open,moodButton,saveStoryFile,storyFromActivity};
})();
