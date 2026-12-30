/* Actual provider receipts and contact status. Never render raw reasoning or tool arguments. */
(()=>{
'use strict';
const relay=window.EmoiRelay,api='/app/loop/usage';
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n};
const button=(label,run)=>{const n=el('button',label,'soft-button');n.type='button';n.onclick=run;return n};
const number=n=>Number.isSafeInteger(n)?n.toLocaleString('zh-CN'):'未返回';
const when=t=>t?new Date(t*1000).toLocaleString('zh-CN',{hour12:false}):'暂无';
const purpose={chat:'私聊',group:'群聊',group_idle:'群聊唤醒',group_manual:'群聊讨论',idle:'主动联系',followup:'追问',wake:'自主唤醒',moment:'朋友圈',reaction:'动态互动'};
const state={ok:'成功',empty:'未返回内容',quota:'额度受限',cooldown:'等待额度恢复',failed:'失败',error:'失败',denied:'未授权',invalid_arguments:'参数无效'};
function limits(v){
 const rows=[];
 for(const [key,name] of [['tokens','Token'],['requests','请求']]){
  if(Number.isSafeInteger(v?.['remaining_'+key]))rows.push(name+' 剩余 '+number(v['remaining_'+key])+(v['limit_'+key]!=null?' / '+number(v['limit_'+key]):''));
 }
 return rows.length?'限流窗口 · '+rows.join('，'):'';
}
function receipt(data){
 const box=el('details',null,'emoi-receipt');
 const calls=data.calls||[],tools=data.tools||[],ok=calls.filter(c=>c.state==='ok');
 const known=ok.filter(c=>Number.isSafeInteger(c.usage?.total));
 const used=known.reduce((v,c)=>v+c.usage.total,0);
 const label=[purpose[data.purpose]||'回复',known.length?number(used)+' Token'+(known.length<ok.length?'（部分）':''):'用量未返回'];
 if(tools.length)label.push(tools.length+' 次工具');
 if(calls.some(c=>['quota','cooldown'].includes(c.state)))label.push('额度切换');
 box.append(el('summary',label.join(' · ')));
 box.addEventListener('click',e=>e.stopPropagation());
 for(const c of calls){
  const u=c.usage||{};
  box.append(el('strong',c.source+' · '+(c.model||'默认模型')),el('span',(state[c.state]||'未完成')+' · '+number(c.ms)+' 毫秒'));
  if(c.state==='ok'){
   box.append(el('span','输入 '+number(u.input)+'　输出 '+number(u.output)));
   if(u.cached!=null||u.reasoning!=null)box.append(el('span','其中缓存 '+number(u.cached)+'　推理 '+number(u.reasoning)));
   if(limits(c.limits))box.append(el('span',limits(c.limits)));
   if(c.not_counted)box.append(el('span','本次用量未能计入今日统计'));
  }
 }
 box.append(el('strong','思考摘要'),el('span',data.summary||'本次模型没有提供公开摘要。'));
 if(tools.length)box.append(el('strong','工具调用'));
 for(const t of tools)box.append(el('span',t.name+' · '+(state[t.state]||'未完成')+' · '+number(t.ms)+' 毫秒'));
 return box;
}
function usageList(host,value){
 host.append(el('h4','今日用量 · 北京时间'));
 let shown=0;
 for(const [id,s] of Object.entries(value.status||{})){
  if(!s.attempts&&!s.retry&&!value.policy?.accounts?.includes(id)&&id!==value.policy?.api)continue;
  const line=el('div',null,'emoi-stat');
  line.append(el('b',value.labels[id]||'连接已移除'),el('span',s.completed+' 次成功 · '+(s.measured?number(s.tokens)+' Token':s.completed?'用量未返回':'暂无消耗')));
  if(s.measured<s.completed)line.append(el('small','有 '+(s.completed-s.measured)+' 次成功调用未返回用量'));
  if(s.retry)line.append(el('small','下次尝试 '+when(s.retry)));
  if(limits(s.limits))line.append(el('small',limits(s.limits)+' · '+when(s.updated)));
  host.append(line);shown++;
 }
 if(!shown)host.append(el('p','今天还没有记录到模型调用。'));
 host.append(el('small','统计此服务器的联系人模型调用。限流窗口与账户余额分开计算，未返回的余额不会估算。'));
 const link=el('a','查看 ChatGPT 账户用量 ↗');link.href='https://chatgpt.com/#settings/Usage';link.target='_blank';link.rel='noopener noreferrer';host.append(link);
}
let version=0;
async function settings(){
 const host=document.getElementById('emoiQuota');
 if(!host)return;
 const request=++version;
 host.replaceChildren();
 if(!relay.enabled)return;
 try{
  const [data,model]=await Promise.all([relay.request(api),relay.request('/app/loop/model-connections')]);
  if(request!==version||!relay.enabled)return;
  const saved=data.policy,accounts=data.accounts.filter(r=>r.sharing);
  const check=(text,checked)=>{const label=el('label'),input=el('input');input.type='checkbox';input.checked=!!checked;label.append(input,document.createTextNode(' '+text));host.append(label);return input};
  const select=(text,items,value,first)=>{const label=el('label',text),input=el('select');input.append(new Option(first,''));for(const item of items)input.append(new Option(item.label||item.name,item.id));input.value=value||'';label.append(input);host.append(label);return input};
  host.append(el('h3','GPT 额度与自动切换'),el('p','适用于绑定 GPT 订阅的聊天、朋友圈和联系人唤醒。只有额度受限且尚未输出时才切换。请先在上方分别授权两个账号。','form-help'));
  const enabled=check('启用额度切换',saved.enabled);
  const primary=select('第一账号',accounts,saved.accounts?.[0]||data.active,'选择已授权账号');
  const second=select('第二账号',accounts,saved.accounts?.[1],'不使用第二账号');
  const backup=select('最后备用 API',model.connections.filter(c=>c.protocol==='openai'&&c.key_set),saved.api,'不使用中转站');
  const confirm=check('允许将当前请求和所含记忆发往所选 API，使用其计费额度',saved.api&&backup.value===saved.api);
  backup.onchange=()=>{confirm.checked=false};
  const summary=check('请求模型公开思考摘要（需订阅模型支持）',saved.summary);
  const status=el('small','');status.role='status';
  const save=button('保存用量设置',async()=>{
   save.disabled=true;
   try{
    if(enabled.checked&&!primary.value)throw Error('请选择第一账号');
    const payload={enabled:enabled.checked,accounts:[primary.value,second.value].filter(Boolean),api:backup.value,allow_api:confirm.checked,summary:summary.checked};
    await relay.json(api,'POST',payload);
    status.textContent='已保存，下次调用生效。';
   }catch(error){status.textContent=error.message}
   finally{save.disabled=false}
  });
  host.append(save,status);usageList(host,data);
 }catch(error){if(request===version)host.append(el('p',error.message))}
}
async function panel(id){
 const modal=el('dialog',null,'emoi-meter'),content=el('div',null,'emoi-meter-content');
 const bar=el('header');bar.append(el('h3','用量与唤醒'),button('关闭',()=>modal.close()));
 modal.append(bar,content);document.body.append(modal);modal.onclose=()=>modal.remove();modal.showModal();
 async function load(){
  content.replaceChildren(el('p','读取中…'));
  try{
   const [data,p,ob]=await Promise.all([relay.request(api),id?relay.request('/emoi/v2/contacts/'+encodeURIComponent(id)+'/activity-panel'):null,id?relay.request('/app/loop/contact-memory-servers').catch(()=>null):null]);
   content.replaceChildren();
   if(p){
    const s=ob?.servers.find(s=>s.name===p.ob);
    content.append(el('h4','联系人状态'),el('p','模型 · '+(data.labels[p.route]||'未绑定')),
     el('p',p.ob?'OB · '+(s?.label||p.ob)+' · '+(s?.online?'在线':'未确认在线')+'　检索'+(p.read?'已允许':'已关闭')+'　归档'+(p.write?'已允许':'已关闭'):'OB 尚未绑定，请在联系人资料选择记忆空间。'),
     el('p','朋友圈自动发布 '+(p.moments?'已开启，下次计划 '+when(p.next_moment):'已关闭')+'　互动 '+(p.reactions?'已开启':'已关闭')));
    if(!p.scope)content.append(el('p','在联系人资料中选择欲望空间并开启主动联系，确认自主执行权限。'));
    else{
     content.append(el('p',p.scope.toUpperCase()+' · 欲望系统'+(p.desire?'已开启':'已关闭')+' · 自主唤醒'+(p.enabled?'已开启':'已关闭')),
       el('p','今日剩余 '+p.remaining+' 次'+(p.quiet?' · 免打扰时段':'')+(p.enabled?' · 下次检查 '+when(p.next_at):'')));
     const wake=button('唤醒一次',async()=>{
      wake.disabled=true;
      try{
       const r=await relay.json('/emoi/wren/'+p.scope+'/wake','POST',{nonce:crypto.randomUUID(),contact_id:id});
       wake.textContent=r.state==='queued'?'已排队，角色可以选择静默':'正在聊天，稍后再试';
      }catch(e){wake.textContent=e.message}
     });
     content.append(wake);
    }
   }
   usageList(content,data);content.append(button('刷新',load));
  }catch(e){content.replaceChildren(el('p',e.message),button('重试',load))}
 }
 await load();
}
window.EmoiUsage={receipt,panel,settings};
window.addEventListener('emoi-disconnected',()=>{version++;document.getElementById('emoiQuota')?.replaceChildren();document.querySelectorAll('dialog.emoi-meter').forEach(el=>el.close())});
document.getElementById('planDialog')?.addEventListener('close',()=>{if(document.getElementById('connectionDialog')?.open)void settings()});
})();
