/* Émoi's own reading interface. Books and annotations stay in the existing workspace. */
(()=>{'use strict';
const $=(s,r=document)=>r.querySelector(s);
const node=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
const action=(text,fn,cls='reading-action')=>{const b=node('button',cls,text);b.type='button';b.onclick=fn;return b};
const paragraphs=book=>book.content.split(/\n\s*\n/);
const clamp=(v,n)=>Math.min(Math.max(Number.isInteger(v)?v:0,0),Math.max(n-1,0));
const chapters=(book,ps)=>book.data?.epub?.chapters||ps.map((s,i)=>({title:s.trim().slice(0,70).replace(/^#{1,6}\s+/,''),index:i,heading:s.length<70&&/^(?:第.{1,18}[章节卷篇部]|#{1,6}\s|Chapter\s+\S+)/i.test(s.trim())})).filter(x=>x.heading);
const stamp=s=>s?new Date(s).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'';
let active=null,view='shelf',tab='reading',detailTab='toc',search='',selected=null,readerPosition=null;
let collection='';
const noteFilters=new Map();
const noteSetEdits=new Map();
let focusedNoteSet='',focusReview='';
const states={planned:'想读',reading:'在读',finished:'读完'};
const readingState=book=>Object.hasOwn(states,book.data?.status)?book.data.status:'reading';
let player=null,musicTrack='',musicChoice='',musicEpoch=0,narrator=null;
let pref;try{pref=JSON.parse(localStorage.getItem('emoi-reading-preferences')||'{}')}catch{pref={}}
pref={size:Math.min(23,Math.max(14,Number(pref?.size)||17)),tone:['paper','mist','night'].includes(pref?.tone)?pref.tone:'paper'};
function keepPrefs(){try{localStorage.setItem('emoi-reading-preferences',JSON.stringify(pref))}catch{}}
function stopMusic(){musicEpoch++;player?.pause();narrator?.pause()}
function reset(){stopMusic();active=null;view='shelf';selected=null;readerPosition=null;focusedNoteSet='';focusReview='';detailTab='toc'}
function savedIndex(book,ps){return clamp(book.data?.progress,ps.length)}
function readPercent(book,ps){return book.data?.status==='finished'?100:book.data?.last_read_at||book.data?.progress>0?Math.round((savedIndex(book,ps)+1)/Math.max(ps.length,1)*100):0}
function announce(ctx,text){ctx.toast(text)}
function collectionName(book){return typeof book.data?.collection==='string'?book.data.collection:''}
function collectionNames(books){return [...new Set(books.map(collectionName).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'zh-CN'))}
function bookmarks(book,ps){return (Array.isArray(book.data?.bookmarks)?book.data.bookmarks:[]).filter(i=>Number.isInteger(i)&&i>=0&&i<ps.length)}
function placeLabel(data){return '第 '+(data.para+1)+(data.end_para>data.para?'–'+(data.end_para+1):'')+' 段'}
function shelf(ctx){
 const {host,toolbar,records,scopes}=ctx;
 $('#pageTitle').textContent='共读';$('#pageAdd').hidden=false;
 for(const [id,label]of [...Object.entries(states),['all','全部']])toolbar.append(action(label,()=>{tab=id;ctx.renderPage()},'filter'+(tab===id?' active':'')));
 const intro=node('div','reading-intro');intro.append(node('span','reading-kicker','THE READING NOOK'),node('h3','','今天想读到哪里？'),node('p','','书页可以慢慢翻。划出想留下的句子，和同一房间的人一起聊。'));host.append(intro);
 const searchRow=node('div','reading-search'),input=node('input');input.type='search';input.placeholder='找一本书';input.setAttribute('aria-label','搜索书架');input.value=search;input.oninput=()=>{search=input.value;paintBooks()};searchRow.append(input,action('导入书籍',()=>$('#bookInput').click()));host.append(searchRow);
 window.EmoiAionsHome?.mount(host,'reading');
 const scopesRow=node('div','reading-scopes');for(const [id,label]of [['all','所有房间'],...Object.entries(scopes)])scopesRow.append(action(label,()=>{ctx.setFilter(id);ctx.renderPage()},'reading-chip'+(ctx.filter===id?' active':'')));host.append(scopesRow);
 const roomBooks=records.filter(row=>row.kind==='book'&&(ctx.filter==='all'||row.scope===ctx.filter));
 const names=collectionNames(roomBooks);
 if(collection&&!names.includes(collection))collection='';
 if(names.length){
  const folder=node('label','reading-fields','分书架'),select=node('select');
  select.append(new Option('所有书架',''),...names.map(name=>new Option(name,name)));
  select.value=collection;select.onchange=()=>{collection=select.value;paintBooks()};
  folder.append(select);host.append(folder);
 }
 const resume=node('div','reading-resume'),grid=node('div','reading-grid');host.append(resume,grid);
 function paintBooks(){
  resume.replaceChildren();grid.replaceChildren();
  const rows=roomBooks.filter(r=>(!collection||collectionName(r)===collection)
   &&(tab==='all'||readingState(r)===tab)
   &&r.title.toLocaleLowerCase().includes(search.toLocaleLowerCase())).sort((a,b)=>(b.updated_at||'').localeCompare(a.updated_at||''));
  const latest=tab==='reading'&&search===''?rows.find(b=>b.data?.last_read_at||b.data?.progress>0):null;
  if(latest){const ps=paragraphs(latest),box=node('section','reading-continue');box.append(node('span','reading-kicker','接着读'),node('strong','',latest.title),node('small','',`${readPercent(latest,ps)}% · ${scopes[latest.scope]}`),action('回到这一页 →',()=>openReader(latest.id,ctx)));resume.append(box)}
  for(const book of rows){const ps=paragraphs(book),card=action('',()=>{active=book.id;view='detail';detailTab='toc';ctx.renderPage()},'reading-book'),cover=node('span','reading-cover'),copy=node('span','reading-book-copy');cover.append(node('span','reading-cover-line'),node('strong','',book.title.slice(0,34)),node('small','','Émoi · 共读'));localBookArtwork(cover,ctx,book.data?.epub?.cover,'',true);copy.append(node('small','',[scopes[book.scope],collectionName(book),states[readingState(book)]].filter(Boolean).join(' · ')),node('strong','',book.title),node('span','',`${ps.length} 段 · ${readPercent(book,ps)}%`));card.append(cover,copy);grid.append(card)}
  if(!rows.length){const empty=node('div','reading-empty');empty.append(node('strong','',roomBooks.length?'这里还没有符合的书':'给书架放进第一本书'));if(!roomBooks.length)empty.append(node('p','','支持 TXT、Markdown 和 EPUB。连接服务器后即可导入 EPUB。'));grid.append(empty)}
 }
 paintBooks();$('#pageFoot').textContent=(ctx.relayEnabled?'同步到自己的服务器':'保存在本机')+' · 共读内容按房间范围保存';
}
function openReader(id,ctx,at){
 if(active!==id)stopMusic();
 const book=ctx.records.find(x=>x.id===id);
 active=id;view='reader';selected=null;readerPosition=at??book?.data?.progress??0;
 ctx.renderPage();
 scrollToParagraph(ctx,readerPosition);
}
function scrollToParagraph(ctx,index){
 requestAnimationFrame(()=>$('#workspaceDialog').open&&$('[data-reading-para="'+index+'"]',ctx.host)?.scrollIntoView({block:'start'}));
}
function localBookArtwork(host,ctx,file,alt='',cover=false){
 if(!ctx.relayEnabled||!/^att-[A-Za-z0-9_-]{14}\.(?:png|jpg|gif|webp)$/.test(file||''))return;
 const image=node('img',cover?'reading-cover-art':'reading-illustration');image.alt=alt;image.loading='lazy';
 image.decoding='async';image.hidden=true;host.append(image);
 void ctx.relay.media({url:'/uploads/'+file}).then(url=>{
  if(image.isConnected){image.src=url;image.hidden=false}
 }).catch(()=>{});
}
function bookNotes(ctx,book){return ctx.records.filter(x=>x.kind==='annotation'&&x.data?.book_id===book.id).sort((a,b)=>(a.data?.para||0)-(b.data?.para||0)||(a.created_at||'').localeCompare(b.created_at||''))}
function tocList(ps,ctx,book){const list=node('div','reading-toc'),heads=chapters(book,ps);if(!heads.length)list.append(node('p','reading-muted','这本书没有识别到章节标题，可以直接继续阅读。'));for(const c of heads)list.append(action(c.title,()=>openReader(book.id,ctx,c.index),'reading-toc-item'));return list}
function authorName(a,name){if(name)return name;return a==='user'||a==='me'?'我':a==='gpt'?'GPT':a==='claude'?'Claude':'共读者'}
function readAloud(ctx,book,{start=0,note=null}={}){
 const panel=node('details','reading-music');
 panel.append(node('summary','',note?'批注朗读':'本章朗读'));
 const voices=node('select'),parts=node('select'),out=node('p','reading-muted');
 voices.setAttribute('aria-label','朗读音色');parts.setAttribute('aria-label','朗读片段');out.setAttribute('role','status');
 const audio=node('audio','reading-audio');audio.controls=true;audio.preload='none';audio.hidden=true;
 const go=action('播放片段',play);
 const controls=node('div','reading-note-tools');controls.append(voices,parts,go);
 panel.append(controls,out,audio);
 const url='/emoi/workspace/read-aloud/'+encodeURIComponent(book.id),annotation_id=note?.id||'';
 let data=null,fetching=false,loaded=false,working=false;
 function sync(){
  voices.disabled=!loaded||working;
  parts.disabled=go.disabled=working||!data?.segments?.length;
  if(!go.disabled)go.textContent=data.segments[+parts.value]?.url?'回听片段':'生成并播放';
 }
 function paint(result,index=0){
  data=result;parts.replaceChildren(...result.segments.map((clip,i)=>new Option(
   '第 '+(i+1)+' 段'+(clip.url?' · 已生成':'')+' · '+clip.preview,String(i))));
  parts.value=String(index);sync();
 }
 async function load(){
  data=null;sync();audio.pause();audio.hidden=true;
  if(!voices.value)return;
  const contact=voices.value;
  try{
   const query=new URLSearchParams({contact_id:contact,start,annotation_id});
   const result=await ctx.relay.request(url+'?'+query);
   if(voices.value===contact&&panel.isConnected){paint(result);out.textContent='每次生成所选片段，生成后可再次回听。'}
  }catch(error){if(voices.value===contact)out.textContent=error.message}
 }
 panel.addEventListener('toggle',async()=>{
  if(!panel.open){audio.pause();return}
  if(loaded||fetching)return;
  fetching=true;out.textContent='正在读取联系人音色…';
  try{
   const {contacts}=await ctx.relay.request('/emoi/v2/contacts');
   if(!panel.isConnected)return;
   const valid=contacts.filter(person=>person.profile?.voice_connection);
   voices.replaceChildren(new Option('选择联系人音色',''),...valid.map(person=>new Option(person.name,person.id)));
   voices.value=valid.some(person=>person.id===note?.author)?note.author:valid.length===1?valid[0].id:'';
   loaded=true;sync();
   out.textContent=valid.length?'选一位联系人朗读。':'请先在联系人档案里绑定音色。';
   if(voices.value)await load();
  }catch(error){out.textContent=error.message}
  finally{fetching=false}
 });
 voices.onchange=()=>void load();
 parts.onchange=()=>{audio.pause();audio.hidden=true;sync()};
 async function startPlayback(clip){
  const source=await ctx.relay.media({url:clip.url});
  if(!panel.isConnected||!panel.open)return;
  narrator?.pause();narrator=audio;
  audio.src=source;audio.hidden=false;
  await audio.play().catch(()=>{out.textContent='片段已加载，点播放器继续。'});
 }
 async function play(){
  if(working)return;
  const segment=+parts.value;if(!data?.segments?.[segment])return;
  working=true;sync();out.textContent='正在载入片段…';
  try{
   if(!data.segments[segment].url){
    const fresh=await ctx.relay.request(url,{method:'POST',timeout:65000,body:JSON.stringify({
     contact_id:voices.value,start,annotation_id,segment,revision:data.revision,
    })});
    if(!panel.isConnected)return;
    paint(fresh,segment);
   }
   out.textContent='';
   await startPlayback(data.segments[segment]);
  }catch(error){out.textContent=error.message;if(error.status===409)await load()}
  finally{working=false;sync()}
 }
 audio.onended=()=>{
  const next=+parts.value+1;
  if(!data?.segments[next]?.url)return;
  parts.value=String(next);sync();
  void startPlayback(data.segments[next]).catch(error=>{out.textContent=error.message});
 };
 sync();return panel;
}
function discuss(ctx,book,quote,annotation,para,selection){
 if(ctx.relayEnabled&&book.scope==='shared'){
  const target=para??annotation?.data?.para??0;
  const location=selection||annotation?.data;
  const anchored=Number.isInteger(location?.start)&&Number.isInteger(location?.end);
  const excerpt=anchored?quote:[...quote].slice(0,1200).join('');
  const state=window.EmoiReadingTogether.session(book.id);
  state.target={para:target,excerpt,...(anchored?{start:location.start,end:location.end}:{}),
   ...(anchored&&Number.isInteger(location.end_para)?{end_para:location.end_para}:{})};
  state.open=true;
  openReader(book.id,ctx,target);
  requestAnimationFrame(()=>$('.reading-together',ctx.host)?.scrollIntoView({block:'nearest'}));
  return;
 }
const room=book.scope==='shared'?ctx.selectedChat:book.scope;ctx.openChat(room);const excerpt=[...quote].slice(0,2000).join(''),ref=annotation?`批注 ID：${annotation.id}，版本：${annotation.version}。你可以回应我的批注；如果要更新它，请先用 emoi_workspace 列出 annotation，保留原 data 与已有留言，仅追加你自己署名的回复。`:`书籍 ID：${book.id}；可见范围：${book.scope}。如果想在书页留下你的想法，可以用 emoi_workspace 创建 annotation，data 填 book_id、quote、para（从 0 起）与原句。`;const location={...(selection||annotation?.data),para:para??annotation?.data?.para??0};const text=`和我一起读《${book.title}》${placeLabel(location)}。\n\n“${excerpt}”\n\n${ref}\n\n你读到这里有什么想法？`;const input=$('#messageInput');input.value=text;input.dispatchEvent(new Event('input',{bubbles:true}));input.focus()}
function noteCard(ctx,book,a){
 const box=node('article','reading-note'),head=node('div','reading-note-head');head.append(node('strong','',authorName(a.author,a.data?.author_name)),node('small','',placeLabel({...a.data,para:a.data?.para||0})+' · '+stamp(a.updated_at)));box.append(head,node('blockquote','',a.data.quote));if(a.content)box.append(node('p','',a.content));
 const replies=Array.isArray(a.data?.replies)?a.data.replies:[];for(const r of replies){const row=node('div','reading-reply');row.append(node('strong','',authorName(r.author)),node('span','',r.text),node('small','',stamp(r.at)));box.append(row)}
 const tools=node('div','reading-note-tools');tools.append(action('读这一段',()=>openReader(book.id,ctx,a.data?.para||0)),action('问问 TA',()=>discuss(ctx,book,a.data.quote,a)));if(a.author==='user')tools.append(action('编辑',()=>ctx.openRecord('annotation',a)));
 const kept=a.data.reading_favorite===true;
 const favorite=action(kept?'取消收藏':'收藏批注',async()=>{
  favorite.disabled=true;
  try{
   const fresh=ctx.records.find(row=>row.id===a.id)||a;
   await ctx.putRecord({...fresh,data:{...fresh.data,reading_favorite:!kept}});
   ctx.renderPage();if(view==='reader')scrollToParagraph(ctx,readerPosition);
  }catch(error){announce(ctx,error.message)}
  finally{favorite.disabled=false}
 });
 favorite.setAttribute('aria-pressed',String(kept));tools.append(favorite);box.append(tools);
 if(ctx.relayEnabled)box.append(readAloud(ctx,book,{note:a}));
 const form=node('form','reading-reply-form'),input=node('input');input.required=true;input.maxLength=280;input.placeholder='在这条批注后留句话';input.setAttribute('aria-label','回复批注');const send=node('button','reading-action','回复');send.type='submit';form.append(input,send);form.onsubmit=async e=>{e.preventDefault();const text=input.value.trim();if(!text)return;send.disabled=true;try{await ctx.putRecord({...a,data:{...a.data,replies:[...replies,{author:'user',text,at:new Date().toISOString()}]}});ctx.renderPage();announce(ctx,'回复已留在书页')}catch(err){send.disabled=false;announce(ctx,err.message);if(ctx.relayEnabled)window.dispatchEvent(new Event('emoi-workspace'))}};box.append(form);return box;
}
function assignCollection(ctx,book){
 const panel=node('details','reading-music'),form=node('form','reading-fields');
 const input=node('input'),options=node('datalist'),save=node('button','reading-action','保存');
 input.maxLength=40;input.placeholder='新建或选择分书架';input.value=collectionName(book);
 input.setAttribute('aria-label','分书架名称');options.id='reading-collection-names';input.setAttribute('list',options.id);
 for(const name of collectionNames(ctx.records.filter(row=>row.kind==='book'&&row.scope===book.scope)))options.append(new Option(name));
 form.append(input,options,save);panel.append(node('summary','',collectionName(book)||'分配分书架'),form);
 form.onsubmit=async event=>{
  event.preventDefault();save.disabled=true;
  try{
   const fresh=ctx.records.find(row=>row.id===book.id)||book;
   await ctx.putRecord({...fresh,data:{...fresh.data,collection:input.value.trim()}});
   ctx.renderPage();announce(ctx,input.value.trim()?'已移动到分书架':'已移出分书架');
  }catch(error){announce(ctx,error.message);save.disabled=false}
 };
 return panel;
}
function exportNotes(book,notes,label='批注'){
 const parts=notes.map(note=>[
  authorName(note.author,note.data?.author_name)+' · '+placeLabel({...note.data,para:note.data?.para||0}),
  note.data.quote,note.content,...(note.data.replies||[]).map(reply=>authorName(reply.author)+'：'+reply.text)
 ].filter(Boolean).join('\n'));
 const url=URL.createObjectURL(new Blob([book.title+' · '+label+'\n\n'+parts.join('\n\n')],{type:'text/plain;charset=utf-8'}));
 const link=node('a');link.href=url;link.download=(book.title+'-'+label).replace(/[\\/:*?"<>|]/g,'_').slice(0,110)+'.txt';
 document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),3000);
}

function notebook(ctx,book,notes){
 const panel=node('section','reading-notebook'),controls=node('div','reading-fields'),list=node('div','reading-notes');
 const input=node('input'),author=node('select');
 input.type='search';input.placeholder='搜索引文、批注或回复';input.setAttribute('aria-label','搜索批注');
 author.setAttribute('aria-label','按作者筛选');
 const names=new Map(notes.map(note=>[note.author,authorName(note.author,note.data?.author_name)]));
 author.append(new Option('所有作者',''),...[...names].map(([id,name])=>new Option(name,id)));
 const previous=noteFilters.get(book.id);
 input.value=previous?.query||'';author.value=names.has(previous?.author)?previous.author:'';
 let savedOnly=previous?.savedOnly===true;
 const saved=action('只看收藏',()=>{savedOnly=!savedOnly;saveFilters()});
 const download=action('导出当前批注',()=>exportNotes(book,matches()));
 const draft=noteSetEdits.get(book.id)||{id:'',title:'',ids:new Set()};
 noteSetEdits.set(book.id,draft);
 const pickedBar=node('form','reading-fields reading-pick-bar'),title=node('input');
 title.value=draft.title;title.placeholder='给这组摘记起个名字';title.maxLength=80;title.required=true;
 title.setAttribute('aria-label','摘记合集名称');title.oninput=()=>{draft.title=title.value};
 const count=node('span','reading-muted');count.setAttribute('role','status');
 const store=node('button','reading-action','保存摘记合集');store.type='submit';
 let writing=false;
 const clear=action('清空选择',()=>{
  draft.id='';draft.title='';draft.original=null;draft.newId='';title.value='';draft.ids.clear();paint();
 });
 function syncPickBar(){
  count.textContent='已选 '+draft.ids.size+' / 8 条';
  store.disabled=writing||!draft.ids.size;clear.disabled=writing||!(draft.ids.size||draft.id);
  store.textContent=draft.id?'更新摘记合集':'保存摘记合集';
 }
 pickedBar.append(count,title,store,clear);
 pickedBar.onsubmit=async event=>{
  event.preventDefault();
  if(writing||!draft.ids.size||!title.value.trim())return;
  writing=true;syncPickBar();
  try{
   const fresh=ctx.records.find(row=>row.id===book.id)||book;
   const existing=fresh.data.note_sets||[];
   const prior=draft.id?existing.find(item=>item.id===draft.id):null;
   if(draft.id&&!prior)throw Error('这组摘记已删除，可清空选择后另存一组。');
   if(prior&&JSON.stringify(prior)!==JSON.stringify(draft.original))throw Error('这组摘记已更新，请重新打开后再编辑。');
   const noteIds=notes.filter(note=>draft.ids.has(note.id)).map(note=>note.id);
   if(noteIds.length!==draft.ids.size)throw Error('有批注已经移除，请重新选择。');
   const item={id:draft.id||(draft.newId||=crypto.randomUUID()),title:title.value.trim(),note_ids:noteIds};
   const sets=existing.some(row=>row.id===item.id)?existing.map(row=>row.id===item.id?item:row):[...existing,item];
   await ctx.putRecord({...fresh,data:{...fresh.data,note_sets:sets}});
   noteSetEdits.delete(book.id);focusedNoteSet=item.id;detailTab='sets';ctx.renderPage();announce(ctx,'摘记合集已保存。');
  }catch(error){announce(ctx,error.message)}
  finally{writing=false;syncPickBar()}
 };
 function matches(){
  const query=input.value.trim().toLocaleLowerCase();
  return notes.filter(note=>(!savedOnly||note.data.reading_favorite===true)&&(!author.value||author.value===note.author)&&[note.data.quote,note.content,
   ...(note.data.replies||[]).map(reply=>reply.text)].some(value=>value?.toLocaleLowerCase().includes(query)));
 }
 function paint(){
  const rows=matches();download.disabled=!rows.length;
  saved.setAttribute('aria-pressed',String(savedOnly));
  list.replaceChildren(...rows.map(note=>{
   const card=noteCard(ctx,book,note),pick=node('label','reading-note-pick'),check=node('input');
   check.type='checkbox';check.checked=draft.ids.has(note.id);
   check.setAttribute('aria-label','选入摘记 · '+note.data.quote.slice(0,40));
   check.onchange=()=>{
    if(check.checked&&draft.ids.size===8){check.checked=false;announce(ctx,'一组最多选 8 条批注。');return}
    if(check.checked)draft.ids.add(note.id);else draft.ids.delete(note.id);
    syncPickBar();
   };
   pick.append(check,document.createTextNode('选入摘记'));card.prepend(pick);return card;
  }));
  if(!rows.length)list.append(node('p','reading-muted',notes.length?'没有匹配的批注。':'选中文字后可留下批注。'));
  syncPickBar();
 }
 function saveFilters(){noteFilters.set(book.id,{query:input.value,author:author.value,savedOnly});paint()}
 input.oninput=author.onchange=saveFilters;
 controls.append(input,author,saved,download);panel.append(controls,pickedBar,list);paint();
 return panel;
}

function noteSets(ctx,book,notes){
 const panel=node('section','reading-notebook reading-note-sets');
 const byId=new Map(notes.map(note=>[note.id,note]));
 const sets=book.data?.note_sets||[];
 panel.append(action('从页边留言选批注',()=>{detailTab='notes';ctx.renderPage()}));
 if(!sets.length)panel.append(node('p','reading-muted','还没有摘记合集。'));
 let focused=null;
 for(const set of sets){
  const card=node('details','reading-note-set'),summary=node('summary','',set.title+' · '+set.note_ids.length+' 条');
  const picked=set.note_ids.map(id=>byId.get(id)).filter(Boolean);
  const missing=picked.length!==set.note_ids.length;
  const list=node('ol'),tools=node('div','reading-note-tools'),shares=node('div','reading-note-tools');
  shares.hidden=true;
  card.open=set.id===focusedNoteSet;
  if(card.open)focused=card;
  for(const note of picked){
   const row=node('li');
   row.append(action(authorName(note.author,note.data.author_name)+' · '+placeLabel({...note.data,para:note.data.para||0}),
    ()=>openReader(book.id,ctx,note.data.para||0)),node('blockquote','',note.data.quote));
   if(note.content)row.append(node('p','',note.content));
   list.append(row);
  }
  tools.append(action('编辑选入的批注',()=>{
   noteSetEdits.set(book.id,{id:set.id,original:set,title:set.title,ids:new Set(picked.map(note=>note.id))});
   noteFilters.delete(book.id);detailTab='notes';ctx.renderPage();
  }));
  if(picked.length)tools.append(action('导出 TXT',()=>exportNotes(book,picked,set.title)));
  if(!missing&&ctx.relayEnabled&&book.scope==='shared'){
   tools.append(action('分享到聊天',()=>window.EmoiUiMode.shareWorkspaceAttachment(shares,{
    kind:'reading_notes',title:set.title,book_id:book.id,set_id:set.id,
   })));
   const story=action('用摘记建番外',async()=>{
    story.disabled=true;
    try{await window.EmoiSpaces.storyFromActivity('reading_notes',book.id,set.id)}
    catch(error){announce(ctx,error.message)}
    finally{story.disabled=false}
   });
   tools.append(story);
  }
  const remove=action('删除合集',async()=>{
   if(!confirm('删除「'+set.title+'」这组摘记？'))return;
   remove.disabled=true;
   try{
    const fresh=ctx.records.find(row=>row.id===book.id)||book;
    await ctx.putRecord({...fresh,data:{...fresh.data,note_sets:fresh.data.note_sets.filter(row=>row.id!==set.id)}});
    if(noteSetEdits.get(book.id)?.id===set.id)noteSetEdits.delete(book.id);
    focusedNoteSet='';ctx.renderPage();announce(ctx,'摘记合集已删除。');
   }catch(error){announce(ctx,error.message)}
   finally{remove.disabled=false}
  });
  tools.append(remove);card.append(summary,list,tools,shares);
  if(missing)card.append(node('p','reading-muted','有批注已移除。编辑这组摘记即可重新选择。'));
  panel.append(card);
 }
 if(focusedNoteSet){
  const target=focused;focusedNoteSet='';
  if(target)requestAnimationFrame(()=>{if(target.isConnected)target.scrollIntoView({block:'nearest'})});
 }
 return panel;
}
function bookmarkList(ctx,book,ps){
 const list=node('div','reading-toc');
 const marks=bookmarks(book,ps).sort((a,b)=>a-b);
 for(const index of marks)list.append(action('第 '+(index+1)+' 段 · '+[...ps[index].trim()].slice(0,45).join(''),
  ()=>openReader(book.id,ctx,index),'reading-toc-item'));
 if(!marks.length)list.append(node('p','reading-muted','阅读时可以给当前段落加书签。'));
 return list;
}
function readingReviews(ctx,book){
 const pane=node('section','reading-notebook'),status=node('p','reading-muted','正在读取读后感…');
 status.setAttribute('role','status');
 if(!ctx.relayEnabled){pane.append(node('p','reading-muted','连接服务器后可以保存读后感。'));return pane}
 const list=node('div','reading-notes'),form=node('form','reading-compose');
 const input=node('textarea');input.required=true;input.maxLength=6000;input.rows=3;
 input.setAttribute('aria-label','书写读后感');input.placeholder='读完这章，你想记住什么？';
 const save=node('button','reading-action','保存读后感');save.type='submit';save.disabled=true;
 let reviews=[],nonce=null,busy=false;
 const url='/emoi/workspace/reading/books/'+encodeURIComponent(book.id)+'/reviews';
 const report=text=>{status.textContent=text};
 input.oninput=()=>{nonce=null};
 form.append(input,save);pane.append(form,status,list);
 async function mutate(button,operation){
  if(busy)return;
  busy=true;button.disabled=true;report('');
  try{
   const result=await operation();
   if(!pane.isConnected)return;
   if(result.journal)ctx.acceptRecord(result.journal);
   const index=reviews.findIndex(item=>item.id===result.review.id);
   if(index<0)reviews.unshift(result.review);else reviews[index]=result.review;
   paint();
   return result;
  }catch(error){if(pane.isConnected)report(error.message)}
  finally{busy=false;button.disabled=false}
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  const content=input.value.trim();
  if(!content||busy)return;
  nonce??=crypto.randomUUID();
  const result=await mutate(save,()=>ctx.relay.json(url,'POST',{id:nonce,content}));
  if(result){
   if(input.value.trim()===content){input.value='';nonce=null}
   report('已保存到本书读后感。');
  }
 };
 function paint(){
  const cards=[];
  for(const review of reviews){
   const card=node('article','reading-note'),id=review.id;
   card.dataset.reviewId=id;
   const head=node('div','reading-note-head');
   head.append(node('strong','',review.author_name),node('small','',stamp(review.created_at)));
   const text=node('p','',review.content),actions=node('div','reading-note-tools');
   const apply=(button,changes)=>mutate(button,()=>ctx.relay.json(url+'/'+encodeURIComponent(id),'PATCH',{
    ...changes,version:review.version,
   }));
   if(review.author==='user'){
    const editor=node('form','reading-compose');editor.hidden=true;
    const draft=node('textarea');draft.value=review.content;draft.required=true;draft.maxLength=6000;
    draft.setAttribute('aria-label','修改读后感');
    const submit=node('button','reading-action','保存修改');submit.type='submit';
    editor.onsubmit=event=>{event.preventDefault();if(draft.value.trim())void apply(submit,{content:draft.value})};
    editor.append(draft,submit,action('取消',()=>{editor.hidden=true;text.hidden=false}));
    card.append(head,text,editor);
    actions.append(action('编辑',()=>{editor.hidden=false;text.hidden=true;draft.focus()}));
   }else card.append(head,text);
   if(book.scope==='shared'){
    const family=action(review.family_at?'从家庭动态移除':'记入家庭动态',async()=>{
     if(await apply(family,{family:!review.family_at}))report(review.family_at?'已从家庭动态移除。':'已记入家庭动态。');
    });
    family.setAttribute('aria-pressed',String(Boolean(review.family_at)));actions.append(family);
   }
   const journal=action(review.journal_id?'打开日记副本':'另存为日记',async()=>{
    const result=await apply(journal,{journal:true});
    if(result?.journal)window.EmoiApp.openPage('journal',{recordId:result.journal.id});
   });
   actions.append(journal);
   if(book.scope==='shared'){
   const share=node('div','reading-note-tools');share.hidden=true;
   actions.append(action('发到聊天',()=>window.EmoiUiMode.shareWorkspaceAttachment(share,{
    kind:'reading_review',title:book.title+' · '+review.author_name+'的读后感',book_id:book.id,review_id:id,
   })));
   card.append(actions,share);
  }else card.append(actions);
  cards.push(card);
  }
  list.replaceChildren(...cards);
  if(!cards.length)list.append(node('p','reading-muted','这里还没有读后感。共读讨论里的 AI 回复也可以收进来。'));
 }
 const query=focusReview?('?'+new URLSearchParams({review_id:focusReview})):'';
 void ctx.relay.request(url+query,{cache:'no-store'}).then(data=>{
  if(!pane.isConnected)return;
  reviews=data.reviews;paint();save.disabled=false;report('');
  if(focusReview){
   const focused=Array.from(list.children).find(item=>item.dataset.reviewId===focusReview);
   focusReview='';
   if(focused){focused.classList.add('reading-review-focus');requestAnimationFrame(()=>focused.scrollIntoView({block:'center'}))}
   else report('这条读后感已不可用。');
  }
 }).catch(error=>{if(pane.isConnected)report(error.message)});
 return pane;
}
function inviteChapter(book,panel,chapter){
 window.EmoiUiMode.shareWorkspaceAttachment(panel,{
  kind:'reading_invite',title:book.title+' · '+chapter.title,book_id:book.id,para:chapter.index,
 });
}
function detail(ctx,book){
 const {host,toolbar}=ctx,ps=paragraphs(book),notes=bookNotes(ctx,book);
 $('#pageTitle').textContent=book.title;$('#pageAdd').hidden=true;toolbar.append(action('‹ 书架',()=>{reset();ctx.renderPage()},'filter'));
 const hero=node('section','reading-detail'),cover=node('div','reading-cover reading-detail-cover');cover.append(node('span','reading-cover-line'),node('strong','',book.title.slice(0,34)),node('small','','Émoi · 共读'));localBookArtwork(cover,ctx,book.data?.epub?.cover,'',true);const info=node('div','reading-detail-info');info.append(node('span','reading-kicker',ctx.scopes[book.scope]),node('h3','',book.title),node('p','',`${ps.length} 段文字 · ${notes.length} 条批注 · ${states[readingState(book)]}`),action(readingState(book)==='planned'?'翻开这本书 →':'继续阅读 →',()=>openReader(book.id,ctx)));hero.append(cover,info);host.append(hero);
 const bar=node('div','reading-detail-bar');bar.append(readingStatus(ctx,book),action('书名与范围',()=>ctx.openRecord('book',book)));host.append(bar);
 const source=ctx.records.find(row=>row.id===book.data?.source_story_id&&row.data?.emoi_story);
 if(source)bar.append(action('回到番外草稿',()=>{
  const dialog=document.querySelector('#workspaceDialog');if(dialog?.open)dialog.close();
  window.EmoiUiMode.openSpace('story',source.id);
 }));
 host.append(assignCollection(ctx,book));
 if(ctx.relayEnabled&&book.scope==='shared'){
  const share=node('div','reading-note-tools');share.hidden=true;
  const first=chapters(book,ps)[0];
  bar.append(action('邀请从开头共读',()=>inviteChapter(book,share,first?.index===0?first:{index:0,title:'正文'})));
  host.append(share);
 }
 const tabs=node('div','reading-tabs');for(const [id,label]of [['toc','目录'],['notes',`页边留言 ${notes.length}`],['sets','摘记合集'],['marks',`书签 ${bookmarks(book,ps).length}`],['reviews','读后感']])tabs.append(action(label,()=>{detailTab=id;ctx.renderPage()},'reading-chip'+(detailTab===id?' active':'')));host.append(tabs);
 if(detailTab==='toc')host.append(tocList(ps,ctx,book));
 else if(detailTab==='marks')host.append(bookmarkList(ctx,book,ps));
 else if(detailTab==='sets')host.append(noteSets(ctx,book,notes));
 else if(detailTab==='reviews')host.append(readingReviews(ctx,book));
 else host.append(notebook(ctx,book,notes));
 $('#pageFoot').textContent='书籍与批注保留在 '+ctx.scopes[book.scope]+' · 切换范围会一起移动';
}
function readingStatus(ctx,book){
 const panel=node('form','reading-fields'),label=node('label','','阅读状态'),select=node('select');
 select.append(...Object.entries(states).map(([id,name])=>new Option(name,id)));
 select.value=readingState(book);label.append(select);panel.append(label);
 const dateLabel=node('label','','记入家庭动态的读完日期'),date=node('input');date.type='date';date.value=book.data?.reading_finished_on||'';
 dateLabel.append(date);panel.append(dateLabel);
 const syncDate=()=>{dateLabel.hidden=select.value!=='finished'||book.scope!=='shared'||!ctx.relayEnabled};
 select.onchange=syncDate;syncDate();
 const save=node('button','reading-action','保存状态');save.type='submit';panel.append(save);
 panel.onsubmit=async event=>{
  event.preventDefault();save.disabled=true;
  try{
   const fresh=ctx.records.find(row=>row.id===book.id)||book;
   const data={...fresh.data,status:select.value};
   if(!dateLabel.hidden&&date.value)data.reading_finished_on=date.value;
   else delete data.reading_finished_on;
   await ctx.putRecord({...fresh,data});ctx.renderPage();
  }catch(error){announce(ctx,error.message)}
  finally{save.disabled=false}
 };
 return panel;
}
function selectionIn(root,ps){
 const sel=window.getSelection();
 if(!sel||sel.isCollapsed||!sel.rangeCount)return null;
 const range=sel.getRangeAt(0);
 const parent=element=>(element.nodeType===1?element:element.parentElement)?.closest('[data-reading-para]');
 const first=parent(range.startContainer),last=parent(range.endContainer);
 if(!first||!last||!root.contains(first)||!root.contains(last))return null;
 function offset(paragraph,container,end){
  const prefix=document.createRange();prefix.selectNodeContents(paragraph);prefix.setEnd(container,end);
  return [...prefix.toString()].length;
 }
 let para=+first.dataset.readingPara,endPara=+last.dataset.readingPara;
 let start=offset(first,range.startContainer,range.startOffset),end=offset(last,range.endContainer,range.endOffset);
 if(endPara>para&&end===0){endPara--;end=[...ps[endPara]].length}
 if(endPara>para&&start===[...ps[para]].length){para++;start=0}
 if(endPara-para>=24)return null;
 const data={para,start,end,...(endPara>para?{end_para:endPara}:{})};
 const quote=rangeParts(ps,data)?.map(part=>part.text).join('\n\n');
 return quote?.trim()&&[...quote].length<=2000?{...data,quote}:null;
}
function rangeParts(ps,data){
 const first=data.para,last=data.end_para??first;
 if(!Number.isInteger(first)||!Number.isInteger(last)||first<0||last<first||last-first>=24||last>=ps.length)return null;
 const source=ps[first];
 const found=typeof data.quote==='string'?source.indexOf(data.quote):-1;
 const start=data.start??(found<0?-1:[...source.slice(0,found)].length);
 const end=data.end??start+[...(data.quote||'')].length;
 if(!Number.isInteger(start)||!Number.isInteger(end)||start<0||end<=0)return null;
 const parts=[];
 for(let para=first;para<=last;para++){
  const chars=[...ps[para]],begin=para===first?start:0,stop=para===last?end:chars.length;
  if(begin>=stop||stop>chars.length)return null;
  parts.push({para,start:begin,end:stop,text:chars.slice(begin,stop).join('')});
 }
 if(data.quote!==undefined&&parts.map(part=>part.text).join('\n\n')!==data.quote)return null;
 return parts;
}
function paintParagraph(p,text,spans){
 if(!spans?.length){p.textContent=text;return}
 const chars=[...text],events=new Map();
 for(const span of spans){
  for(const point of [span.start,span.end])if(!events.has(point))events.set(point,{start:[],end:[]});
  events.get(span.start).start.push(span.note);events.get(span.end).end.push(span.note);
 }
 const open=new Set();
 let pos=0;
 for(const [index,event] of [...events.entries()].sort(([a],[b])=>a-b)){
  const content=chars.slice(pos,index).join('');
  if(content&&open.size){
   const notes=[...open],note=notes.at(-1),mark=node('mark','reading-highlight',content);
   mark.dataset.color=['blue','gold','rose'].includes(note.data.color)?note.data.color:'blue';
   mark.title=notes.map(a=>authorName(a.author,a.data?.author_name)+' · '+(a.content||'批注')).join('\n');
   p.append(mark);
  }else if(content)p.append(document.createTextNode(content));
  for(const note of event.end)open.delete(note);
  for(const note of event.start)open.add(note);
  pos=index;
 }
 p.append(document.createTextNode(chars.slice(pos).join('')));
}

function readingMusic(ctx,book){
 const panel=node('details','reading-music'),summary=node('summary','','伴读音乐');
 const label=node('label','','曲目或歌单'),selector=node('select');
 const tracks=new Map(ctx.records.filter(row=>row.kind==='track'&&row.scope==='shared').map(row=>[row.id,row]));
 const lists=new Map(ctx.records.filter(row=>row.kind==='playlist'&&row.scope==='shared').map(row=>[row.id,row]));
 const initial=book.data?.reading_playlist?'list:'+book.data.reading_playlist:book.data?.reading_track||'';
 const queue=choice=>{
  if(!choice.startsWith('list:'))return tracks.has(choice)?[tracks.get(choice)]:[];
  return (lists.get(choice.slice(5))?.data?.track_ids||[]).map(id=>tracks.get(id)).filter(Boolean);
 };
 selector.append(new Option('无伴读音乐',''),
  ...[...tracks.values()].map(track=>new Option(track.title,track.id)),
  ...[...lists.values()].map(list=>new Option('歌单 · '+list.title,'list:'+list.id)));
 if(initial&&!queue(initial).length&&![...selector.options].some(option=>option.value===initial))
  selector.append(new Option('已保存的曲目或歌单暂不可用',initial));
 selector.value=initial;
 label.append(selector);
 const feedback=node('p','reading-muted');feedback.setAttribute('role','status');
 if(!player){player=node('audio','reading-audio');player.controls=true;player.preload='none';player.volume=0.35}
 const audio=player;
 const key=()=>book.id+'/'+selector.value;
 audio.hidden=musicChoice!==key()||!musicTrack;
 if(audio.hidden)audio.pause();
 panel.open=!audio.hidden&&!audio.paused;
 const volumeLabel=node('label','','伴读音量'),volume=node('input');volume.type='range';volume.min=0;volume.max=1;volume.step=0.05;
 volume.value=audio.volume;volume.oninput=()=>{audio.volume=+volume.value};volumeLabel.append(volume);
 let saving=false,loading=0;
 async function playQueue(order,position){
  const token=++musicEpoch;
  loading=token;updateControls();
  audio.pause();audio.hidden=true;musicChoice='';musicTrack='';
  for(const track of order.slice(Math.max(0,position))){
   let result;
   try{result=await window.EmoiHomeFeatures.resolveTrack(track)}
   catch(error){
    if(token!==musicEpoch||!panel.isConnected)break;
    feedback.textContent=error.message;continue;
   }
   if(token!==musicEpoch||!panel.isConnected)break;
   if(!result.url){feedback.textContent='暂时没有可播放的音频 · '+track.title;continue}
   musicChoice=key();musicTrack=track.id;
   audio.src=result.url;audio.hidden=false;audio.loop=!selector.value.startsWith('list:');
   feedback.textContent='正在播放 · '+track.title;
   try{await audio.play()}catch{if(token===musicEpoch)feedback.textContent='点播放器开始 · '+track.title}
   break;
  }
  if(loading===token)loading=0;
  updateControls();
 }
 const play=action('播放伴读音乐',()=>playQueue(queue(selector.value),0));
 audio.onended=()=>{
  if(!selector.value.startsWith('list:')||musicChoice!==key())return;
  const tracks=queue(selector.value);
  const next=tracks.findIndex(track=>track.id===musicTrack)+1;
  if(next<tracks.length)void playQueue(tracks,next);
  else feedback.textContent='伴读歌单已播放完。';
 };
 const roomPlay=action('在网易云一起听播放',async()=>{
  const track=tracks.get(selector.value);
  if(track?.data.provider!=='netease')return;
  roomPlay.disabled=true;
  try{await window.EmoiNetease.playSaved(track.data.item_id);feedback.textContent='网易云一起听已切歌。'}
  catch(error){feedback.textContent=error.message}
  finally{roomPlay.disabled=false}
 });
 function updateControls(){
  const available=queue(selector.value);
  play.disabled=saving||!!loading||!available.length;
  roomPlay.hidden=tracks.get(selector.value)?.data.provider!=='netease';
  if(!saving&&!loading&&selector.value&&!available.length)feedback.textContent='这项伴读没有可播放的共享曲目。';
 }
 selector.onchange=async()=>{
  if(saving)return;
  musicEpoch++;loading=0;audio.pause();audio.hidden=true;musicChoice='';musicTrack='';
  const choice=selector.value;
  saving=true;selector.disabled=true;updateControls();
  try{
   const fresh=ctx.records.find(item=>item.id===book.id)||book;
   const isList=choice.startsWith('list:');
   book=await ctx.putRecord({...fresh,data:{...fresh.data,reading_track:isList?'':choice,reading_playlist:isList?choice.slice(5):''}});
   feedback.textContent='';
  }catch(error){
   selector.value=book.data?.reading_playlist?'list:'+book.data.reading_playlist:book.data?.reading_track||'';
   feedback.textContent=error.message;
  }finally{saving=false;selector.disabled=false;updateControls()}
 };
 if(!tracks.size)feedback.textContent='可以先在音乐站收藏曲目。';
 updateControls();panel.append(summary,label,play,roomPlay,volumeLabel,audio,feedback);
 return panel;
}

function reader(ctx,book){
 narrator?.pause();
 const {host,toolbar}=ctx,ps=paragraphs(book),notes=bookNotes(ctx,book);
 $('#pageTitle').textContent=book.title;$('#pageAdd').hidden=true;
 toolbar.append(action('‹ 书籍',()=>{stopMusic();view='detail';ctx.renderPage()},'filter'));
 const settings=node('div','reading-settings');
 function resize(delta){pref.size=Math.min(23,Math.max(14,pref.size+delta));keepPrefs();body.style.setProperty('--reading-size',pref.size+'px')}
 settings.append(action('A−',()=>resize(-1),'reading-compact'),action('A+',()=>resize(1),'reading-compact'));
 for(const [id,label]of [['paper','纸'],['mist','雾'],['night','夜']])settings.append(action(label,()=>{pref.tone=id;keepPrefs();body.dataset.tone=id},'reading-compact'+(pref.tone===id?' active':'')));
 toolbar.append(settings);
 const body=node('div','reading-pages');body.dataset.tone=pref.tone;body.style.setProperty('--reading-size',pref.size+'px');
 const allChapters=chapters(book,ps);
 const heads=allChapters[0]?.index===0?allChapters:[{title:'正文',index:0},...allChapters];
 const cursor=clamp(readerPosition??savedIndex(book,ps),ps.length);
 const chapter=Math.max(0,heads.findLastIndex(row=>row.index<=cursor));
 const first=heads[chapter].index,last=heads[chapter+1]?.index??ps.length;
 body.append(node('h3','',allChapters.length?heads[chapter].title:book.title));
 const nav=node('div','reading-reader-nav'),toc=node('div','reading-inline-toc');toc.hidden=true;toc.append(tocList(ps,ctx,book));
 const progress=node('div','reading-progress','第 '+(chapter+1)+' / '+heads.length+' 节 · 已读到第 '+(savedIndex(book,ps)+1)+' / '+ps.length+' 段');
 const markList=node('details','reading-music');
 const markButton=action('',async()=>{
  const index=clamp(readerPosition??cursor,ps.length),fresh=ctx.records.find(row=>row.id===book.id)||book;
  const marks=bookmarks(fresh,ps),remove=marks.includes(index);
  if(!remove&&marks.length>=100){announce(ctx,'这本书已经有 100 枚书签');return}
  markButton.disabled=true;
  try{
   book=await ctx.putRecord({...fresh,data:{...fresh.data,bookmarks:remove?marks.filter(mark=>mark!==index):[...marks,index]}});
   paintMarks();announce(ctx,remove?'已移除书签':'已加书签');
  }catch(error){announce(ctx,error.message)}
  finally{markButton.disabled=false}
 });
 function paintMarkButton(){
  const index=clamp(readerPosition??cursor,ps.length);
  const kept=bookmarks(book,ps).includes(index);
  markButton.textContent=(kept?'移除':'添加')+'第 '+(index+1)+' 段书签';
 }
 function paintMarks(){
  markList.replaceChildren(node('summary','','书签 '+bookmarks(book,ps).length),bookmarkList(ctx,book,ps));
  paintMarkButton();
 }
 paintMarks();
 let saving=false;
 async function savePlace(index){
  readerPosition=index;
  paintMarkButton();
  if(saving)return;
  const source=ctx.records.find(row=>row.id===book.id)||book;
  if(source.data?.progress===index&&source.data?.last_read_at&&readingState(source)!=='planned')return;
  saving=true;
  try{book=await ctx.putRecord({...source,data:{...source.data,progress:index,last_read_at:new Date().toISOString(),
   ...(readingState(source)==='planned'?{status:'reading'}:{})}});
   progress.textContent='第 '+(chapter+1)+' / '+heads.length+' 节 · 已读到第 '+(index+1)+' / '+ps.length+' 段';
  }catch(error){announce(ctx,error.message)}
  finally{saving=false}
 }
 function changeChapter(index){
  const target=heads[index].index;
  openReader(book.id,ctx,target);void savePlace(target);
 }
 nav.append(action('目录',()=>{toc.hidden=!toc.hidden}),action('给选句写批注',()=>showComposer(ctx,book,body,ps)),
  action('一起聊',()=>{const s=selectionIn(content,ps)||selected,index=s?.para??clamp(readerPosition??first,ps.length);
   discuss(ctx,book,s?.quote||ps[index]||book.title,null,index,s)}),markButton);
 if(notes.length)nav.append(action('整理批注',()=>{view='detail';detailTab='notes';stopMusic();ctx.renderPage()}));
 if(chapter)nav.append(action('上一章',()=>changeChapter(chapter-1)));
 if(chapter+1<heads.length)nav.append(action('下一章',()=>changeChapter(chapter+1)));
 const share=node('div','reading-note-tools');share.hidden=true;
 if(ctx.relayEnabled&&book.scope==='shared')nav.append(action('邀请读本章',()=>inviteChapter(book,share,heads[chapter])));
 if(ctx.relayEnabled)nav.append(action('读后感',()=>{stopMusic();view='detail';detailTab='reviews';ctx.renderPage()}));
 body.append(nav,share,toc,markList,readingMusic(ctx,book));
 if(ctx.relayEnabled)body.append(readAloud(ctx,book,{start:first}));
 host.append(body);
 window.EmoiReadingTogether.mount(body,ctx,book);
 const content=node('div','reading-content');
 content.onmouseup=content.ontouchend=()=>{selected=selectionIn(content,ps)};
 const highlights=new Map();
 for(const note of notes)for(const part of rangeParts(ps,note.data)||[]){
  if(!highlights.has(part.para))highlights.set(part.para,[]);
  highlights.get(part.para).push({...part,note});
 }
 const images=new Map();
 for(const img of book.data?.epub?.images||[]){
  if(!images.has(img.after))images.set(img.after,[]);
  images.get(img.after).push(img);
 }
 if(first===0)for(const img of images.get(-1)||[])localBookArtwork(content,ctx,img.file,img.alt);
 for(let i=first;i<last;i++){
  const text=ps[i],p=node('p','reading-paragraph');p.dataset.readingPara=i;
  paintParagraph(p,text,highlights.get(i));
  p.onclick=()=>{if(!window.getSelection()?.toString().trim())void savePlace(i)};
  content.append(p);
  for(const img of images.get(i)||[])localBookArtwork(content,ctx,img.file,img.alt);
 }
 body.append(content,progress);
 const chapterNotes=notes.filter(a=>a.data?.para<last&&(a.data?.end_para??a.data?.para)>=first);
 if(chapterNotes.length){const sheet=node('section','reading-margin');sheet.append(node('h4','','本章批注'));for(const a of chapterNotes)sheet.append(noteCard(ctx,book,a));body.append(sheet)}
 $('#pageFoot').textContent='点段落存进度 · 选中文字后写批注 · '+ctx.scopes[book.scope];
}
function showComposer(ctx,book,body,ps){const picked=selectionIn($('.reading-content',body),ps)||selected;if(!picked){announce(ctx,'先选中想留下的句子，最多 2000 字');return}if(book.content.length===0)return;$('.reading-compose',body)?.remove();const form=node('form','reading-compose'),quote=node('blockquote','',picked.quote),input=node('textarea');input.placeholder='写下你想到的事（可以留空，只标亮）';input.maxLength=24000;input.setAttribute('aria-label','批注内容');const colors=node('div','reading-colors');let color='blue';for(const c of ['blue','gold','rose']){const b=action(c==='blue'?'水蓝':c==='gold'?'暖金':'浅粉',()=>{color=c;for(const x of colors.children)x.classList.toggle('active',x===b)},'reading-color '+c+(c==='blue'?' active':''));colors.append(b)}const save=node('button','reading-action','留在书页');save.type='submit';form.append(quote,input,colors,save);form.onsubmit=async e=>{e.preventDefault();save.disabled=true;try{await ctx.putRecord({kind:'annotation',scope:book.scope,title:[...picked.quote.trim()].slice(0,60).join(''),content:input.value.trim(),data:{book_id:book.id,...picked,color,replies:[]}});selected=null;readerPosition=picked.para;ctx.renderPage();scrollToParagraph(ctx,picked.para);announce(ctx,'已经留在这一页')}catch(err){save.disabled=false;announce(ctx,err.message)}};body.insertBefore(form,$('.reading-content',body));input.focus()}
function render(ctx){const book=ctx.records.find(x=>x.kind==='book'&&x.id===active);if(!book){reset();shelf(ctx)}else if(view==='reader')reader(ctx,book);else detail(ctx,book)}
window.EmoiReading={render,reset,stopMusic,
 selectBook(id,para,noteSetId,reviewId){
  active=id;view=Number.isInteger(para)?'reader':'detail';selected=null;readerPosition=para??null;
  if(noteSetId){detailTab='sets';focusedNoteSet=noteSetId}
  if(reviewId){detailTab='reviews';focusReview=reviewId}
 },
 openNoteOrigin(book,note){
  if(!book||book.scope!=='shared')throw Error('原书已移出共享书架。');
  const first=note.quote.split(/\n\s*\n/,1)[0],paragraph=paragraphs(book)[note.para];
  const matches=paragraph&&(Number.isInteger(note.start)?[...paragraph].slice(note.start).join('').startsWith(first):paragraph.includes(first));
  if(!first||!matches)throw Error('原书已经更新，可在卡片里阅读保存的引文。');
  window.EmoiApp.openPage('reading',{bookId:book.id,para:note.para});
 },
 openExcerpt(book,excerpt,room){
  if(!book||book.scope!=='shared')throw Error('原书已移出共享书架。');
  if(!excerpt.excerpt||!rangeParts(paragraphs(book),{...excerpt,quote:excerpt.excerpt}))throw Error('原文有更新，这段引文仍可在聊天里阅读。');
  if(room){
   const state=window.EmoiReadingTogether.session(book.id);
   const {para,start,end,end_para}=excerpt;
   state.room=room;state.target={para,excerpt:excerpt.excerpt,
    ...(Number.isInteger(start)&&Number.isInteger(end)?{start,end}:{}),
    ...(Number.isInteger(end_para)?{end_para}:{})};
   state.open=true;state.ticket=null;
  }
  window.EmoiApp.openPage('reading',{bookId:book.id,para:excerpt.para});
 },
 jumpTo(para){requestAnimationFrame(()=>{
  if($('#workspaceDialog').open&&view==='reader')$('[data-reading-para="'+para+'"]',$('#workspaceBody'))?.scrollIntoView({block:'start'});
 })},
};
})();
