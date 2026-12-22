(() => {
'use strict';
const relay=window.EmoiRelay,base='/emoi/workspace/funds';
function open(root,u){
 const el=u.create;
 root.className='ep-view ep-list-screen ep-space ep-native-home';
 root.append(u.header('奥罗丝财团',()=>u.openApp('world')));
 const scroll=el('div','ep-list-scroll ep-space-body');root.append(scroll);
 const positions=el('section','ep-space-card');
 const holding=el('form','ep-space-card form-stack');
 const quote=el('form','ep-space-card form-stack');
 const history=el('section','ep-space-card');
 const reports=el('form','ep-space-card form-stack');
 const note=el('p','ep-space-status');note.setAttribute('role','status');
 scroll.append(note,positions,holding,quote,history,reports);
 holding.append(el('h2','','录入持仓'));quote.append(el('h2','','录入净值'));reports.append(el('h2','','持仓摘要'));
 const field=(parent,label,input)=>{
  const row=el('label','',label);input.setAttribute('aria-label',label);row.append(input);parent.append(row);return input;
 };
 const button=(label,type='button')=>{const b=el('button','soft-button',label);b.type=type;return b};
 const code=field(holding,'基金代码',el('input'));code.required=true;code.pattern='[0-9]{6}';code.inputMode='numeric';
 const name=field(holding,'基金名称',el('input'));name.required=true;name.maxLength=80;
 const shares=field(holding,'持有份额',el('input'));const cost=field(holding,'持有成本总额（元）',el('input'));
 const dividends=field(holding,'持有份额累计现金分红（元）',el('input'));dividends.value='0';
 const target=field(quote,'净值对应基金',el('select'));
 const day=field(quote,'净值日期',el('input'));day.type='date';day.required=true;
 const localDay=new Intl.DateTimeFormat('sv-SE',{dateStyle:'short',timeZone:'Asia/Shanghai'});
 day.value=localDay.format(new Date());day.max=day.value;
 const nav=field(quote,'每份净值（元）',el('input'));
 for(const input of [shares,cost,dividends,nav]){
  input.inputMode='decimal';input.required=true;input.pattern='[0-9]{1,12}([.][0-9]{1,8})?';
 }
 const source=field(quote,'净值来源',el('input'));source.required=true;source.maxLength=160;
 const saveHolding=button('保存持仓','submit'),saveQuote=button('保存净值','submit');
 const reset=button('新建持仓');holding.append(saveHolding,reset);quote.append(saveQuote);
 const person=field(reports,'摘要联系人',el('select'));person.required=true;
 const generate=button('生成摘要','submit'),reportList=el('div','ep-native-list');
 reports.append(generate,reportList);
 let rows=[],version=0,historyTicket=0;
 const run=(control,task)=>async event=>{
  event?.preventDefault();
  if(control.disabled)return;
  control.disabled=true;note.textContent='处理中…';
  try{await task();note.textContent=''}
  catch(error){note.textContent=error.message}
  finally{control.disabled=false}
 };
 function edit(row){
  code.value=row?.code||'';code.readOnly=Boolean(row);name.value=row?.name||'';
  shares.value=row?.shares||'';cost.value=row?.cost||'';dividends.value=row?.dividends||'0';
  version=row?.revision||0;
 }
 reset.onclick=()=>edit(null);
 async function showHistory(){
  const ticket=++historyTicket;
  history.replaceChildren(el('h2','','净值记录'));
  if(!target.value)return;
  const data=await relay.request(base+'/nav/'+target.value);
  if(ticket!==historyTicket||!history.isConnected)return;
  if(!data.items.length)history.append(el('p','ep-help','这只基金还没有录入净值。'));
  for(const item of data.items){
   history.append(el('p','ep-native-text',item.day+' · '+item.value+' 元 · '+item.source));
  }
 }
 async function refresh(){
  if(!relay.enabled){note.textContent='请先连接 Émoi 服务器。';saveHolding.disabled=saveQuote.disabled=generate.disabled=true;return}
  const data=await relay.request(base);
  if(!scroll.isConnected)return;
  rows=data.positions;
  positions.replaceChildren(el('h2','','持仓'));
  positions.append(el('p','ep-help','市值为持有份额乘以最近一次手动录入的净值。含分红盈亏为市值加现金分红减持有成本。'));
  if(!rows.length)positions.append(el('p','ep-help','还没有记录持仓。'));
  for(const row of rows){
   const card=el('article','ep-space-card');
   card.append(el('h3','',row.name+' · '+row.code),el('p','ep-help',row.shares+' 份 · 成本 '+row.cost+' 元'));
   if(row.nav){
    card.append(el('p','ep-native-text','市值 '+row.market_value+' 元 · 盈亏 '+row.profit+' 元'+(row.percent===null?'':' · '+row.percent+'%')),
     el('p','ep-help',row.nav_day+' · '+row.nav_source+' · 录入于 '+new Date(row.nav_updated_at*1000).toLocaleString('zh-CN')));
   }else card.append(el('p','ep-native-text','缺少净值，暂无法估值。'));
   const action=button('编辑持仓');action.onclick=()=>{edit(row);name.focus()};card.append(action);positions.append(card);
  }
  const prev=target.value;
  target.replaceChildren(...rows.map(row=>new Option(row.name+' · '+row.code,row.code)));
  if(rows.some(row=>row.code===prev))target.value=prev;
  reportList.replaceChildren(...data.reports.map(row=>{
   const card=el('article','ep-space-card');
   card.append(el('time','',new Date(row.created_at*1000).toLocaleString('zh-CN')),el('p','ep-native-text',row.text));
   return card;
  }));
  await showHistory();
 }
 holding.onsubmit=run(saveHolding,async()=>{
  const data=await relay.json(base+'/positions/'+code.value,'PUT',{name:name.value,shares:shares.value,cost:cost.value,
   dividends:dividends.value,revision:version});
  edit(data.positions.find(row=>row.code===code.value));
  await refresh();
 });
 quote.onsubmit=run(saveQuote,async()=>{
  if(!target.value)throw Error('先录入持仓。');
  await relay.json(base+'/nav/'+target.value+'/'+day.value,'PUT',{value:nav.value,source:source.value});await refresh();
 });
 target.onchange=()=>void showHistory().catch(error=>{note.textContent=error.message});
 function contacts(){person.replaceChildren(new Option('选择联系人',''),...u.contacts().filter(row=>row.model_route).map(row=>new Option(row.name,row.id)))}
 contacts();
 if(relay.enabled)void u.refreshContacts().then(contacts).catch(()=>{});
 reports.onsubmit=run(generate,async()=>{
  await relay.json(base+'/reports','POST',{contact_id:person.value});await refresh();
 });
 void refresh().catch(error=>{note.textContent=error.message});
}
window.EmoiFunds={open};
})();
