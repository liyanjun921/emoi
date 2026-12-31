/* Owner controls for group transcript migration and source-backed reviews. */
(() => {
'use strict';
const route='/emoi/v2/conversations';
const relay=()=>window.EmoiRelay;
function field(make,form,title,control){
 const label=make('label','',title);label.append(control);form.append(label);return control;
}
function submit(make,label){const button=make('button','ep-space-action',label);button.type='submit';return button}
function createStatus(make){const result=make('p','ep-space-status');result.setAttribute('role','status');return result}
function shortDate(value){return new Date(value).toLocaleString('zh-CN')}
function choose(make,form,label,people){
 const select=field(make,form,label,make('select'));
 select.required=true;
 select.append(new Option('选择联系人',''),...people.map(person=>new Option(person.name,person.id)));
 return select;
}
function review(make,host,group,people){
 const card=make('details','ep-space-card ep-group-history');card.append(make('summary','','跨场景回顾'));
 const form=make('form','ep-space-form');
 const model=choose(make,form,'整理回顾的群成员',people.filter(person=>group.members.includes(person.id)&&person.model_route));
 const focus=field(make,form,'原话关键词（选填）',make('input'));focus.maxLength=180;
 const include=make('input');include.type='checkbox';
 field(make,form,'同时纳入你与所选成员的私聊',include);
 const start=submit(make,'生成回顾');form.append(start);
 const note=make('p','ep-reality-hint','最多整理 32 条文字消息。留空整理近期消息，填关键词则回顾匹配的原话。');
 const status=createStatus(make),result=make('div','ep-native-list');
 card.append(note,form,status,result);host.append(card);
 form.onsubmit=async event=>{
  event.preventDefault();
  if(!relay()?.enabled||!group.remote){status.textContent='连接 Émoi 服务器后可以生成回顾。';return}
  start.disabled=true;status.textContent='正在整理…';result.replaceChildren();
  try{
   const data=await relay().request(route+'/'+encodeURIComponent(group.id)+'/group-review',{
    method:'POST',timeout:100000,body:JSON.stringify({contact_id:model.value,focus:focus.value,include_private:include.checked})});
   if(!card.isConnected)return;
   for(const item of data.items){
    const summary=make('article','ep-guest-note');summary.append(make('p','ep-native-text',item.text));
    for(const source of item.sources){
     const quote=make('details','ep-summary-source');
     quote.append(make('summary','',[source.scope,source.speaker,shortDate(source.created_at)].join(' · ')),make('p','ep-native-text',source.text));
     summary.append(quote);
    }
    result.append(summary);
   }
   status.textContent='已整理 '+data.source_count+' 条来源消息。';
  }catch(error){status.textContent=error.message}
  finally{start.disabled=false}
 };
}
function autoDigest(make,host,group,people){
 const card=make('details','ep-space-card ep-group-history');
 card.append(make('summary','','自动总结到 OB'));
 card.append(make('p','ep-reality-hint','可以为多位成员分别开启。每位成员的总结会引用你们在本群的发言，并写入该成员的独立 OB。'));
 const form=make('form','ep-space-form');
 const eligible=people.filter(person=>group.members.includes(person.id)&&person.model_route&&person.profile?.ob_server);
 const member=choose(make,form,'管理群成员',eligible);
 const include=make('input');include.type='checkbox';
 field(make,form,'同时纳入我和这位成员的私聊',include);
 const start=submit(make,'开启自动总结');
 const stop=make('button','ep-space-action','关闭自动总结');stop.type='button';stop.disabled=true;
 const refresh=make('button','ep-space-action','刷新状态');refresh.type='button';
 const result=createStatus(make),list=make('div','ep-native-list');form.append(start,stop,refresh);
 card.append(form,result,list);host.append(card);
 const labels={off:'已关闭',waiting:'等待新原话',generating:'正在整理',writing:'正在写入 OB',saved:'已写入 OB',
  nothing_new:'这批没有需要长期保存的新内容',model_error:'模型整理失败，稍后再试',offline:'OB 暂时离线',
  blocked:'当前空间已与其他会话共用，或成员绑定已变更',unsupported:'这个 OB 不支持带原话证据的写入',
  uncertain:'OB 回执未确认。核对之后可以关闭'};
 const connected=()=>group.remote&&relay()?.enabled;
 const url=route+'/'+encodeURIComponent(group.id)+'/ob-digest';
 const jobs=new Map();
 let busy=false,loaded=false;
 const stateOf=value=>labels[value?.status]||'已关闭';
 function render(){
  const current=jobs.get(member.value);
  const running=current&&current.status!=='off';
  if(running)include.checked=current.include_private;
  include.disabled=busy||!loaded||!member.value||!!running;
  refresh.disabled=busy;
  stop.disabled=busy||!loaded||!running||current.status==='writing';
  start.disabled=busy||!loaded||!eligible.some(person=>person.id===member.value)||
    ['writing','uncertain'].includes(current?.status);
  start.textContent=['blocked','unsupported'].includes(current?.status)?'重新检查连接':'开启自动总结';
  if(running&&!['blocked','unsupported'].includes(current.status))start.disabled=true;
  list.replaceChildren(...[...jobs.values()].filter(job=>job.status!=='off').map(job=>{
   const title=people.find(person=>person.id===job.contact_id)?.name||'已移除成员';
   const text=[title,job.include_private?'本群＋私聊':'仅本群',stateOf(job),job.bucket?'上次写入 '+job.bucket:'',
    job.source_count?'引用 '+job.source_count+' 条原话':''].filter(Boolean).join(' · ');
   return make('p','ep-reality-hint',text);
  }));
 }
 async function update(body){
  if(busy)return;
  busy=true;result.textContent='';render();
  try{
   if(!connected())throw new Error('请连接 Émoi 服务器。');
   if(body)await relay().json(url,'PUT',body);
   const value=await relay().request(url);
   if(!card.isConnected)return;
   jobs.clear();
   for(const job of value.jobs||[])jobs.set(job.contact_id,job);
   const prior=member.value;
   const options=[...eligible];
   for(const job of jobs.values()){
    if(job.status==='off'||options.some(person=>person.id===job.contact_id))continue;
    options.push({id:job.contact_id,name:people.find(person=>person.id===job.contact_id)?.name||'已移除成员'});
   }
   member.replaceChildren(new Option('选择联系人',''),...options.map(person=>new Option(person.name,person.id)));
   member.value=options.some(person=>person.id===prior)?prior:value.jobs?.find(job=>job.status!=='off')?.contact_id||'';
   result.textContent=stateOf(jobs.get(member.value));
   loaded=true;
  }catch(error){result.textContent=error.message}
  finally{busy=false;render()}
 }
 member.onchange=()=>{include.checked=!!jobs.get(member.value)?.include_private;result.textContent=stateOf(jobs.get(member.value));render()};
 form.onsubmit=event=>{
  event.preventDefault();
  if(member.value&&!start.disabled)void update({enabled:true,contact_id:member.value,include_private:include.checked});
 };
 stop.onclick=()=>{if(member.value&&!stop.disabled)void update({enabled:false,contact_id:member.value})};
 refresh.onclick=()=>void update();
 card.addEventListener('toggle',()=>{if(card.open)void update()});
 render();
}
function periodReview(make,host,cid,person,openSource){
 const card=make('details','ep-space-card ep-group-history');
 card.append(make('summary','','私聊时段回顾'),
  make('p','ep-reality-hint','按日、周或月回顾这段私聊。每批最多 32 条原话。核对后可保存到此联系人的独立 OB。'));
 const form=make('form','ep-space-form');
 const period=field(make,form,'周期',make('select'));
 period.append(new Option('日','day'),new Option('周（周一开始）','week'),new Option('月','month'));
 const date=field(make,form,'日期',make('input'));date.type='date';date.required=true;
 const now=new Date();
 date.value=new Date(now.getTime()-now.getTimezoneOffset()*60000).toISOString().slice(0,10);
 const zone=field(make,form,'时区',make('input'));zone.required=true;zone.maxLength=80;
 zone.value=Intl.DateTimeFormat().resolvedOptions().timeZone||'Asia/Shanghai';
 const preview=submit(make,'生成回顾');
 const refresh=make('button','ep-space-action','查看已生成的回顾');refresh.type='button';
 form.append(preview,refresh);
 const status=createStatus(make),result=make('div','ep-native-list');
 const url=route+'/'+encodeURIComponent(cid)+'/ob-periods';
 card.append(form,status,result);
 const refreshSchedule=periodSchedule(make,card,url+'/schedule');
 host.append(card);
 card.addEventListener('toggle',()=>{if(card.open)void refreshSchedule()});
 const labels={day:'日',week:'周',month:'月'};
 const states={draft:'待确认',saved:'已保存到 OB',writing:'正在写入 OB',
  uncertain:'OB 回执未确认，请到对应空间核对',offline:'OB 暂不可用，可重试',
  unsupported:'此 OB 暂不支持保留原话证据',blocked:'此 OB 与其他联系人或群聊共用，请检查绑定'};
 let busy=false;
 function button(label,action){
  const control=make('button','ep-space-action',label);
  control.type='button';control.onclick=action;return control;
 }
 async function run(message,fetch,paint){
  if(busy)return;
  busy=true;preview.disabled=refresh.disabled=true;status.textContent=message;
  try{
   const data=await fetch();
   if(!card.isConnected)return;
   paint(data);status.textContent='';
  }catch(error){status.textContent=error.message}
  finally{busy=false;preview.disabled=refresh.disabled=false}
 }
 function displayReview(row,open=false){
  const entry=make('details','ep-guest-note');entry.open=open;
  const info=[labels[row.period]+'回顾',row.starts,row.zone,states[row.status]].join(' · ');
  entry.append(make('summary','',info),make('p','ep-reality-hint','本批整理了 '+row.source_count+' 条原话'));
  if(row.bucket)entry.append(make('p','ep-reality-hint','OB 回执 '+row.bucket));
  for(const item of row.items){
   entry.append(make('p','ep-native-text',item.text));
   for(const source of item.sources){
    const sourceCard=make('details','ep-summary-source');
    sourceCard.append(make('summary','',[source.speaker,shortDate(source.created_at)].join(' · ')),
     make('p','ep-native-text',source.text),button('在私聊中查看原话',()=>openSource(source.id)));
    entry.append(sourceCard);
   }
  }
  if(!row.items.length)entry.append(make('p','ep-native-text','这批没有需要保存的新内容。'));
  if(row.items.length&&!['saved','writing','uncertain'].includes(row.status)){
   entry.append(button('确认保存到 '+person.name+' 的 OB',()=>{
    void run('正在保存到 OB…',()=>relay().request(url+'/'+encodeURIComponent(row.id)+'/save',{method:'POST',timeout:42000}),
     data=>entry.replaceWith(displayReview(data,true)));
   }));
  }
  if(row.next_before)entry.append(button('整理这个时段更早的一批',()=>{
   const input={period:row.period,date:row.starts,zone:row.zone,before:row.next_before};
   void generate(input);
  }));
  return entry;
 }
 function generate(input){
  return run('正在生成回顾…',()=>relay().request(url,{method:'POST',timeout:100000,body:JSON.stringify(input)}),
   row=>result.replaceChildren(displayReview(row,true)));
 }
 form.onsubmit=event=>{
  event.preventDefault();
  void generate({period:period.value,date:date.value,zone:zone.value.trim()});
 };
 function loadHistory(before='',previousButton){
  const path=before?url+'?before='+encodeURIComponent(before):url;
  return run('正在读取回顾…',()=>relay().request(path),data=>{
   const entries=data.reviews.map(row=>displayReview(row));
   if(data.next_before){
    const more=button('加载更早的回顾',()=>void loadHistory(data.next_before,more));
    entries.push(more);
   }
   if(previousButton)previousButton.replaceWith(...entries);
   else result.replaceChildren(...(entries.length?entries:[make('p','ep-native-text','这段私聊还没有生成过时段回顾。')]));
  });
 }
 refresh.onclick=()=>{
  void refreshSchedule();
  void loadHistory();
 };
}
function periodSchedule(make,card,url){
 const heading=make('h4','','定时生成回顾');
 const note=make('p','ep-reality-hint','每天整理昨天，每周一整理上周，每月 1 日整理上月。生成后到「查看已生成的回顾」核对，再决定是否写入 OB。');
 const form=make('form','ep-space-form');
 const cadence=field(make,form,'生成频率',make('select'));
 cadence.append(new Option('关闭','off'),new Option('每天','day'),new Option('每周','week'),new Option('每月','month'));
 const clock=field(make,form,'当地时间',make('input'));clock.type='time';clock.required=true;
 const zone=field(make,form,'时区',make('input'));zone.required=true;zone.maxLength=80;
 const browserZone=Intl.DateTimeFormat().resolvedOptions().timeZone||'Asia/Shanghai';
 const save=submit(make,'保存定时设置');
 const state=createStatus(make),message=createStatus(make);
 form.append(save);card.append(heading,note,form,state,message);
 const controls=[cadence,clock,zone,save];
 let working=false,loaded=false,edited=false;
 for(const control of [cadence,clock,zone])control.addEventListener('input',()=>{edited=true;sync()});
 function sync(){
  for(const control of controls)control.disabled=!loaded||working;
  clock.disabled=zone.disabled=!loaded||working||cadence.value==='off';
 }
 function render(row){
  if(!edited){
   cadence.value=row.period;clock.value=row.clock;zone.value=row.zone||browserZone;
  }
  if(row.period==='off'){state.textContent='定时生成已关闭';return}
  const outcomes={ready:'已生成 '+row.last_batches+' 批，等你核对',empty:'没有可整理的文字消息',failed:'生成未完成，可手动重试'};
  const next=new Date(row.next_at*1000).toLocaleString('zh-CN',{timeZone:row.zone});
  const current=row.status==='generating'?'正在分批生成':
   row.status==='retry'?'生成遇到问题，将在 '+next+' 重试':'下次生成 '+next+'（'+row.zone+'）';
  state.textContent=[current,row.last_status&&'上次回顾截至 '+row.last_date+' · '+outcomes[row.last_status]].filter(Boolean).join('。');
 }
 async function request(options){
  if(working||(!options&&edited))return;
  working=true;sync();message.textContent='';
  try{
   const data=await relay().request(url,options);
   if(options)edited=false;
   loaded=true;render(data);
   if(options)message.textContent='已保存';
  }catch(error){message.textContent=error.message}
  finally{working=false;sync()}
 }
 form.onsubmit=event=>{
  event.preventDefault();
  void request({method:'PUT',body:JSON.stringify({period:cadence.value,clock:clock.value,zone:zone.value.trim()})});
 };
 sync();
 return ()=>request();
}
function openImport(make,people,onImport,previous=null){
 const dialog=make('dialog','ep-edit-dialog');
 const form=make('form','ep-space-form');
 const title=make('header');title.append(make('strong','','导入 AionsHome 群聊'));
 const close=make('button','ep-space-action','关闭');close.type='button';close.onclick=()=>dialog.close();title.append(close);
 const info=make('p','ep-reality-hint','选择 AionsHome 群聊消息的 JSON。同一来源可分批补导，打包的图片、语音和视频会随原话导入。旧群也可以补附件。');
 const online=make('button','ep-space-action','从原版选群');online.type='button';
 const picker=make('select');picker.hidden=true;picker.setAttribute('aria-label','选择原版群聊');
 form.append(online,picker);
 const file=field(make,form,'群聊原话 JSON',make('input'));file.type='file';file.accept='.json,application/json';file.required=true;
 const preview=make('button','ep-space-action','检查文件');preview.type='button';form.append(preview);
 const settings=make('div','ep-group-import-settings');settings.hidden=true;
 const name=field(make,settings,'新群名称',make('input'));name.required=true;name.maxLength=80;
 const mapping=make('div','ep-group-import-settings');settings.append(mapping);
 const apply=submit(make,'确认导入');apply.disabled=true;
 const status=createStatus(make);
 form.prepend(title,info);form.append(settings,apply,status);dialog.append(form);document.body.append(dialog);
 if(previous){
  title.querySelector('strong').textContent='同步「'+previous.name+'」';
  info.textContent='只补入原版普通群的新消息，沿用已绑定的联系人。不会发言，也不会把本群消息传回原版。';
  file.required=false;file.parentNode.hidden=true;online.hidden=true;preview.textContent='重新检查';
  apply.textContent='确认补入';
 }
 let archive,selectors=[],ticket=0;
 function reset(){++ticket;archive=null;settings.hidden=true;apply.disabled=true;status.textContent=''}
 file.onchange=()=>{reset();file.required=true;picker.value=''};
 online.onclick=async()=>{
  reset();const turn=ticket;online.disabled=true;picker.hidden=true;status.textContent='正在读取原版普通群聊…';
  try{
   const {rooms}=await relay().request('/emoi/aionshome/groups',{cache:'no-store'});
   if(turn!==ticket||!dialog.open)return;
   picker.replaceChildren(new Option('选择原版普通群聊',''));
   for(const room of rooms)picker.append(new Option(room.title+' · '+room.count+' 条',room.id));
   picker.hidden=!rooms.length;
   status.textContent=rooms.length?'选择后预览原话和可读取的附件。未打包的附件可用 JSON 补导。':'原版暂无普通群聊。';
  }catch(error){if(turn===ticket)status.textContent=error.message}
  finally{online.disabled=false}
 };
 picker.onchange=()=>{reset();file.value='';file.required=!picker.value;if(picker.value)void inspect(picker.value)};
 async function post(body){
  if(!relay()?.enabled)throw Error('请先连接 Émoi 服务器。');
  return relay().request(route+'/import-aionshome',{method:'POST',body:JSON.stringify(body),timeout:40000});
 }
 preview.onclick=()=>inspect(picker.value);
 async function inspect(room){
  const picked=file.files[0];if(!previous&&!room&&!picked){status.textContent='请先选择 JSON 文件。';return}
  if(picked?.size>8*1024*1024-4096){status.textContent='请选择小于 8 MiB 的导出文件。';return}
  const turn=++ticket;picker.disabled=online.disabled=preview.disabled=apply.disabled=true;file.disabled=true;settings.hidden=true;
  try{
   status.textContent='正在检查原话…';
   const data=previous?await relay().request('/emoi/aionshome/updates/'+encodeURIComponent(previous.id),{cache:'no-store',timeout:40000}):
    room?await relay().request('/emoi/aionshome/groups/'+encodeURIComponent(room),{cache:'no-store',timeout:40000}):JSON.parse(await picked.text());
   if(turn!==ticket||!dialog.open)return;
   if(previous&&!data.messages.length){status.textContent=data.recent_only?'近期没有新增原话。':'已是最新，没有新增原话。';return}
   const check=await post({preview:true,archive:data});
   if(previous&&(!check.existing||check.source_room!==data.room.id))throw Error('原版群来源已变化，请重新核对。');
   if(turn!==ticket||!dialog.open)return;
   archive=data;const originalTitle=typeof data.room?.title==='string'?data.room.title:'';
   name.disabled=!!check.existing;
   name.value=check.existing?.title||(originalTitle||picked?.name.replace(/\.json$/i,'')).slice(0,80)||'AionsHome 旧群';
   mapping.replaceChildren();
   const legacy=check.existing&&check.existing.mapping===null;
   const roles=legacy?['aion','connor']:check.roles.length?check.roles:check.existing?[]:['aion'];
   selectors=roles.map(role=>{
    const title=role==='aion'?(check.roles.length||legacy?'Aion':'邀请一位 Émoi 联系人'):'Connor';
    const select=choose(make,mapping,title,people),bound=check.existing?.mapping?.[role];
    if(bound){select.value=bound;select.disabled=true}
    if(legacy&&!check.roles.includes(role))select.required=false;
    return [role,select];
   });
   status.textContent=[data.recent_only?'仅检查近期新增，较早缺口请分批导入':'',check.new+' 条待导入',check.duplicates?check.duplicates+' 条已存在':'',
    shortDate(check.first)+' 至 '+shortDate(check.last),check.existing?'补入「'+check.existing.title+'」':'',
    legacy?'请沿用首次导入时的角色对应关系':'',check.skipped?check.skipped+' 条跳过':'',
    check.media_available?check.media_available+' 份已打包附件':'',
    check.media_unavailable_rows?check.media_unavailable_rows+' 条还有附件未打包':''].filter(Boolean).join(' · ');
   settings.hidden=false;apply.disabled=false;
  }catch(error){status.textContent='无法预览。'+error.message}
  finally{picker.disabled=online.disabled=preview.disabled=file.disabled=false}
 };
 form.onsubmit=async event=>{
  event.preventDefault();if(!archive||apply.disabled)return;
  picker.disabled=online.disabled=apply.disabled=preview.disabled=file.disabled=close.disabled=true;status.textContent='正在导入…';
  try{
   const result=await post({title:name.value,mapping:Object.fromEntries(selectors.filter(([,select])=>select.value).map(([role,select])=>[role,select.value])),archive});
   dialog.close();onImport(result.conversation);
   window.dispatchEvent(new CustomEvent('emoi-notice',{detail:'已导入 '+result.imported+' 条原话、'+(result.media_imported||0)+' 份附件。'}));
  }catch(error){status.textContent=error.message}
  finally{picker.disabled=online.disabled=apply.disabled=preview.disabled=file.disabled=close.disabled=false}
 };
 dialog.addEventListener('cancel',event=>{if(close.disabled)event.preventDefault()});
 dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
 if(previous)void inspect('');
}
window.EmoiGroupMemory={review,autoDigest,periodReview,openImport};
})();
