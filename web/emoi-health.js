(() => {
'use strict';

const relay = window.EmoiRelay;
const path = '/emoi/workspace/health';
const localDay = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short'});
const sources = {manual:'手动记录',mi_band_7:'小米手环 7 日汇总'};

function open(root,u){
 const el=u.create;
 root.className='ep-view ep-list-screen ep-space ep-native-home';
 root.append(u.header('健康',()=>u.openApp('world')));
 const scroll=el('div','ep-list-scroll ep-space-body');
 root.append(scroll);
 const editor=el('form','ep-space-card form-stack');
 const chart=el('section','ep-space-card');
 const assistant=el('form','ep-space-card form-stack');
 const feedback=el('p','ep-space-status');
 feedback.setAttribute('role','status');
 scroll.append(editor,chart,assistant,feedback);
 editor.append(el('h2','','记录健康数据'));
 chart.append(el('h2','','历史记录'));
 assistant.append(el('h2','','生成记录摘要'));
 const field=(parent,label,input)=>{
  const wrapper=el('label','',label);input.setAttribute('aria-label',label);
  wrapper.append(input);parent.append(wrapper);return input;
 };
 const button=(label,type='button')=>{const b=el('button','soft-button',label);b.type=type;return b};
 const day=field(editor,'记录日期',el('input'));day.type='date';day.required=true;day.value=localDay.format(new Date());
 const metric=field(editor,'健康指标',el('select'));
 const value=field(editor,'测量值',el('input'));value.type='number';value.required=true;
 const units=el('p','ep-help');
 const save=button('保存记录','submit'),remove=button('删除手动记录');remove.hidden=true;
 editor.append(units,save,remove);
 const period=field(chart,'历史指标',el('select'));
 const cards=el('div','ep-native-list');
 const sync=el('p','ep-help');chart.append(cards,sync);
 const user=field(assistant,'摘要联系人',el('select'));user.required=true;
 const summaryBtn=button('生成当天所选指标摘要','submit');
 const answer=el('p','ep-native-text');
 assistant.append(el('p','ep-help','联系人需要已授权的摘要和对应指标权限。'),summaryBtn,answer);
 let data=null, current=null, ticket=0;
 const guard=(control,task)=>async event=>{
  event?.preventDefault();
  if(control.disabled)return;
  control.disabled=true;
  try{await task()}catch(error){feedback.textContent=error.message}
  finally{control.disabled=false}
 };
 function configureEditor(){
  if(!data)return;
  const [label,unit,min,max]=data.metrics[metric.value];
  current=data.items.find(row=>row.day===day.value&&row.metric===metric.value&&row.source==='manual');
  value.step=metric.value==='weight'?'0.1':'1';
  value.min=min;value.max=max;value.value=current?.value??'';
  units.textContent=metric.value==='cycle'?'来潮填 1，未记录到来潮填 0。':label+(unit?' · '+unit:'');
  remove.hidden=!current;
 }
 function showHistory(){
  if(!data)return;
  cards.replaceChildren();
  const rows=data.items.filter(row=>row.metric===period.value);
  for(const row of rows){
   const card=el('article','ep-native-row');
   const result=el('strong','',row.day+' · '+row.value+' '+data.metrics[row.metric][1]);
   card.append(result,el('small','',sources[row.source]||row.source));cards.append(card);
  }
  if(!rows.length)cards.append(el('p','ep-help','这个日期范围内还没有该指标。'));
 }
 async function refresh(){
  if(!relay.enabled){feedback.textContent='请先连接 Émoi 服务器。';save.disabled=summaryBtn.disabled=true;return}
  if(!day.value)return;
  const turn=++ticket;
  feedback.textContent='正在读取健康记录…';
  const end=day.value;
  const list=await relay.request(path+'?end='+encodeURIComponent(end));
  if(!root.isConnected||turn!==ticket)return;
  data=list;
  for(const select of [metric,period]){
   const previous=select.value;
   select.replaceChildren(...Object.entries(data.metrics).map(([id,[label]])=>new Option(label,id)));
   if(previous in data.metrics)select.value=previous;
  }
  sync.textContent=list.device.last_sync?'设备上次上传 '+new Date(list.device.last_sync*1000).toLocaleString('zh-CN'):
   list.device.adapter_configured?'设备上传端已配置，尚无收到的数据。':'尚未配置小米手环上传端。';
  configureEditor();showHistory();feedback.textContent='';
 }
 day.onchange=()=>{ansClear();void refresh().catch(error=>{feedback.textContent=error.message})};
 function ansClear(){answer.textContent=''}
 metric.onchange=()=>{ansClear();configureEditor()};
 period.onchange=showHistory;
 editor.onsubmit=guard(save,async()=>{
  await relay.json(path+'/manual/'+day.value+'/'+metric.value,'PUT',{value:Number(value.value),revision:current?.revision||0});
  await refresh();feedback.textContent='记录已保存。';
 });
 remove.onclick=guard(remove,async()=>{
  if(!current||!confirm('删除这条手动记录？'))return;
  await relay.request(path+'/manual/'+current.day+'/'+current.metric+'?revision='+current.revision,{method:'DELETE'});
  await refresh();feedback.textContent='记录已删除。';
 });
 function populateContacts(){
  user.replaceChildren(new Option('选择联系人',''),...u.contacts().filter(row=>row.model_route)
   .map(row=>new Option(row.name,row.id)));
 }
 populateContacts();
 if(relay.enabled)void u.refreshContacts().then(populateContacts).catch(()=>{});
 assistant.onsubmit=guard(summaryBtn,async()=>{
  if(!metric.value||!user.value)return;
  answer.textContent='正在生成摘要…';
  try{
   const result=await relay.json(path+'/summary','POST',{contact_id:user.value,day:day.value,metrics:[metric.value]});
   answer.textContent=result.text;
  }catch(error){answer.textContent='';throw error}
 });
 void refresh().catch(error=>{feedback.textContent=error.message});
}
window.EmoiHealth={open};
})();
