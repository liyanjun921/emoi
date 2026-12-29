/* Device presence is opt-in and sent only while this browser tab is visible. */
(() => {
'use strict';
const path='/emoi/reality/devices';
const relay=()=>window.EmoiRelay;
let attempt=null,lastBeat=0,reading=null,inFlight=false;
const prefKey=()=> 'emoi-reality-device:'+relay()?.base;
const selected=()=>{try{return localStorage.getItem(prefKey())||''}catch{return ''}};
const changed=()=>window.dispatchEvent(new Event('emoi-reality-device'));
function select(id){
 if(id)localStorage.setItem(prefKey(),id);else localStorage.removeItem(prefKey());
 changed();
}
async function battery(){
 if(typeof navigator.getBattery!=='function')return {};
 reading||=Promise.resolve().then(()=>navigator.getBattery()).catch(()=>null);
 const value=await Promise.race([reading,new Promise(resolve=>setTimeout(()=>resolve(null),1500))]);
 return value&&Number.isFinite(value.level)?{battery:Math.round(value.level*100),charging:!!value.charging}:{};
}
async function beat(){
 const id=selected();
 if(!id||!relay()?.enabled||document.hidden||!navigator.onLine||inFlight||Date.now()-lastBeat<50000)return;
 inFlight=true;lastBeat=Date.now();const key=prefKey();
 try{
  const detail=await battery();
  if(localStorage.getItem(prefKey()+':orientation:'+id)==='yes'&&screen.orientation?.type){
   detail.posture=screen.orientation.type.startsWith('landscape')?'landscape':'portrait';
  }
  if(document.hidden||!relay()?.enabled||key!==prefKey()||selected()!==id)return;
  await relay().json(path+'/'+encodeURIComponent(id),'PATCH',detail);
  changed();
 }catch(error){
  if(error.status===404&&key===prefKey()&&selected()===id){localStorage.removeItem(locationKey(id));select('')}
 }finally{inFlight=false}
}
const locationPath=id=>path+'/'+encodeURIComponent(id)+'/location';
const locationKey=id=>prefKey()+':location:'+id;
function locationConsent(id){try{return localStorage.getItem(locationKey(id))||''}catch{return ''}}
function approximatePosition(){
 return new Promise((resolve,reject)=>{
  if(!navigator.geolocation){reject(Error('当前浏览器不支持定位。'));return}
  navigator.geolocation.getCurrentPosition(({coords})=>resolve({
   latitude:Number(coords.latitude.toFixed(2)),longitude:Number(coords.longitude.toFixed(2)),
  }),()=>reject(Error('这次无法读取位置，请检查系统定位权限。')),
  {enableHighAccuracy:false,maximumAge:30000,timeout:8000});
 });
}
let locationBusy=false,lastLocation=0;
async function syncLocation(){
 const id=selected(),key=locationKey(id),session=locationConsent(id);
 if(!session||!relay()?.enabled||document.hidden||!navigator.onLine||locationBusy||Date.now()-lastLocation<50000)return;
 locationBusy=true;lastLocation=Date.now();
 const active=()=>!document.hidden&&relay()?.enabled&&selected()===id&&key===locationKey(id)&&locationConsent(id)===session;
 try{
  const {location}=await relay().request(locationPath(id),{timeout:6000});
  if(!active())return;
  if(location?.session_id!==session){localStorage.removeItem(key);changed();return}
  const coords=await approximatePosition();
  if(active()){
   await relay().json(locationPath(id),'PATCH',{...coords,session_id:session});
   changed();
  }
 }catch(error){
  if(error.status===409&&active()){localStorage.removeItem(key);changed()}
 }finally{locationBusy=false}
}
function startup(){
 if(!selected()||window.EMOI_PREVIEW)return;
 void beat();void syncLocation();
}
setInterval(startup,60000);
window.addEventListener('emoi-connected',()=>{lastBeat=0;startup()});
window.addEventListener('online',startup);
document.addEventListener('visibilitychange',startup);

function deviceActivity(make,card,refreshDevices){
 const box=make('details','ep-guest-note');box.append(make('summary','','设备活动与配对'));
 const label=make('label','','查看设备');
 const selectDevice=make('select');label.append(selectDevice);
 const status=make('p','ep-space-status');status.setAttribute('role','status');
 const note=make('p','ep-reality-hint','活动记录默认关闭，开启后保留最近 8 小时。Windows 上报活跃或空闲，Android 可另行开启应用包名上报。');
 const controls=make('div','ep-recipients-actions');
 const button=(title,fn)=>{const b=make('button','ep-space-action',title);b.type='button';b.onclick=fn;return b};
 const enable=button('开启活动记录',()=>perform(async device=>{
  await relay().json(deviceUrl(device)+'/activity','PUT',{enabled:!device.activity_enabled});device.activity_enabled=!device.activity_enabled;
 }));
 const apps=button('允许 Android 应用活动',()=>perform(async device=>{
  if(device.app_activity_enabled&&!confirm('关闭后会清除该设备已经保存的 Android 应用活动。继续吗？'))return;
  const {enabled}=await relay().json(deviceUrl(device)+'/app-activity','PUT',{enabled:!device.app_activity_enabled});
  device.app_activity_enabled=enabled;
 }));
 const clear=button('清空活动点',()=>{
  if(confirm('清空所选设备的活动记录？'))void perform(device=>relay().request(deviceUrl(device)+'/activity',{method:'DELETE'}));
 });
 const pair=button('生成设备配对码',()=>perform(async device=>{
  if(device.reporter_expires&&!confirm('生成新凭据后，原有上报连接会失效。继续吗？'))return;
  const receipt=await relay().json(deviceUrl(device)+'/reporter','POST',{});
  device.reporter_expires=receipt.expires_at;
  showCredential(receipt);
 }));
 const revoke=button('撤销上报凭据',()=>perform(async device=>{
  await relay().request(deviceUrl(device)+'/reporter',{method:'DELETE'});device.reporter_expires=null;
 }));
 const samples=make('div','ep-native-list');
 const register=make('form','ep-space-form');
 const name=make('input');name.placeholder='新设备名称，例如我的 Windows 电脑';name.required=true;name.maxLength=40;
 const add=make('button','ep-space-action','登记要配对的设备');add.type='submit';
 register.append(name,add);
 register.onsubmit=async event=>{
  event.preventDefault();
  const deviceLabel=name.value.trim();if(!deviceLabel||add.disabled)return;
  add.disabled=true;
  try{
   const id=crypto.randomUUID();
   await relay().json(path,'POST',{id,label:deviceLabel});name.value='';
   await refreshDevices();selectDevice.value=id;await load();
  }catch(error){status.textContent=error.message}
  finally{add.disabled=false}
 };
 controls.append(pair,apps,enable,clear,revoke);box.append(register,label,note,controls,status,samples);card.append(box);
 let devices=[],ticket=0,busy=false;
 const chosen=()=>devices.find(row=>row.id===selectDevice.value);
 const deviceUrl=device=>path+'/'+encodeURIComponent(device.id);
 const setControls=device=>{
  enable.textContent=device?.activity_enabled?'关闭活动记录':'开启活动记录';
  apps.textContent=device?.app_activity_enabled?'关闭并清除 Android 应用活动':'允许 Android 应用活动';
  for(const control of [enable,clear,pair,apps])control.disabled=!device||busy;
  revoke.disabled=!device?.reporter_expires||busy;
 };
 async function load(){
  const id=++ticket,device=chosen();setControls(device);
  if(!box.open||!device){samples.replaceChildren();status.textContent='';return}
  try{
   const url=deviceUrl(device);
   const [presence,android]=await Promise.all([
    relay().request(url+'/activity'),
    device.app_activity_enabled?relay().request(url+'/app-activity'):Promise.resolve({buckets:[]}),
   ]);
   if(id!==ticket||!box.isConnected)return;
   const rows=[
    ...presence.buckets.map(row=>({...row,title:row.samples+' 个活动点'})),
    ...(presence.pc_buckets||[]).map(row=>({...row,title:'Windows · '+(row.state==='active'?'活跃':'空闲')+' · '+row.samples+' 次'})),
    ...android.buckets.map(row=>({...row,title:(row.app|| (row.screen_on?'亮屏 · 应用未知':'息屏或已锁定'))+' · '+row.samples+' 个 Android 采样'})),
   ].sort((a,b)=>b.at-a.at);
   const stamp=value=>new Date(value*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'});
   samples.replaceChildren(...rows.map(row=>make('p','ep-reality-hint',stamp(row.at)+' · '+row.title)));
   status.textContent=rows.length?'':'最近 8 小时还没有活动点。';
  }catch(error){if(id===ticket)status.textContent=error.message}
 }
 async function perform(action){
  const device=chosen();if(!device||busy)return;
  busy=true;setControls(device);
  try{await action(device);await load()}
  catch(error){status.textContent=error.message}
  finally{busy=false;setControls(chosen())}
 }
 function showCredential(receipt){
  const dialog=make('dialog','ep-edit-dialog');
  const body=make('div','ep-space-form');
  const dismiss=button('完成',()=>dialog.close());
  const root=new URL(relay().base,window.location.href).href.replace(/\/$/,'');
  for(const [title,value] of [['上报网址',root+receipt.path],['Bearer 凭据',receipt.token]]){
   const field=make('label','',title),input=make('input');input.readOnly=true;input.value=value;field.append(input);body.append(field);
  }
  const code=JSON.stringify({endpoint:root+receipt.path,token:receipt.token});
  const feedback=make('p','ep-space-status');feedback.setAttribute('role','status');
  const copy=button('复制设备配对码',async()=>{
   try{await navigator.clipboard.writeText(code);feedback.textContent='已复制，可粘贴到 Émoi Android 或 Windows 上报器。'}
   catch{input.select();feedback.textContent='请手动复制选中的配对码。'}
  });
  const label=make('label','','设备配对码'),input=make('input');input.readOnly=true;input.value=code;label.append(input);
  body.append(label,copy,feedback,make('p','ep-reality-hint','配对码只显示一次，30 天内有效，可随时撤销。Android 应用包名须在手机和 Émoi 两处分别开启。'),dismiss);
  dialog.append(body);document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.showModal();
 }
 selectDevice.onchange=()=>void load();box.addEventListener('toggle',()=>void load());
 return rows=>{
  const prior=selectDevice.value;devices=rows;
  selectDevice.replaceChildren(...devices.map(device=>new Option(device.label,device.id)));
  if(devices.some(device=>device.id===prior))selectDevice.value=prior;
  if(box.open&&!busy)void load();
 };
}

function open(u,host){
 const make=u.create;
 const card=make('section','ep-space-card ep-reality');
 card.append(make('h2','','设备状态'));
 const current=make('p','ep-space-status');card.append(current);
 const form=make('form','ep-space-form');
 const label=make('label','','本设备名称');
 const name=make('input');name.required=true;name.maxLength=40;name.placeholder='例如，我的手机';label.append(name);
 const enroll=make('button','ep-space-action','启用本设备同步');enroll.type='submit';form.append(label,enroll);
 card.append(form,make('p','ep-reality-hint','启用后，Émoi 页面在前台时会同步最后活跃时间，浏览器支持时也会同步电量。'));
 const message=make('p','ep-space-status');message.setAttribute('role','status');
 const list=make('div','ep-native-list');
 const refresh=make('button','ep-space-action','刷新设备列表');refresh.type='button';
 const share=make('form','ep-space-form');share.hidden=true;
 const who=make('label','','分享给联系人');
 const contact=make('select');contact.required=true;who.append(contact);
 const draft=make('button','ep-space-action','写入私聊草稿');draft.type='submit';
 share.append(who,draft);
 const locate=make('form','ep-space-form');locate.hidden=true;
 const span=make('label','','共享多久');
 const minutes=make('select');minutes.append(...[15,30,60].map(value=>new Option(value+' 分钟',String(value))));span.append(minutes);
 const start=make('button','ep-space-action','开启本设备位置共享');start.type='submit';
 const explanation=make('p','ep-reality-hint','共享期间仅在 Émoi 前台更新约一公里精度的最后位置。登录同一 Émoi 账号的设备可以查看或停止。');
 locate.append(explanation,span,start);
 card.append(message,list,refresh,share,locate);host.append(card);
 const orientation=make('label','ep-reality-hint',' 同步横竖屏方向（需开启本设备活动记录）');
 const orientationCheck=make('input');orientationCheck.type='checkbox';orientation.prepend(orientationCheck);
 orientationCheck.onchange=()=>{
  const key=prefKey()+':orientation:'+selected();
  if(orientationCheck.checked)localStorage.setItem(key,'yes');else localStorage.removeItem(key);
  lastBeat=0;void beat();
 };
 orientation.hidden=true;card.append(orientation);
 const updateActivity=deviceActivity(make,card,refreshDevices);
 locate.onsubmit=async event=>{
  event.preventDefault();if(start.disabled)return;
  const id=selected(),key=locationKey(id);if(!id||!relay()?.enabled||document.hidden)return;
  start.disabled=true;message.textContent='正在请求一次定位…';
  try{
   const coords=await approximatePosition();
   if(!card.isConnected||document.hidden||!relay()?.enabled||selected()!==id||key!==locationKey(id))return;
   const {location}=await relay().json(locationPath(id),'POST',{...coords,minutes:Number(minutes.value)});
   if(key!==locationKey(id)||selected()!==id)return;
   localStorage.setItem(key,location.session_id);lastLocation=Date.now();changed();
  }catch(error){message.textContent=error.message}
  finally{start.disabled=false}
 };
 function contacts(people){
  if(!card.isConnected)return;
  const previous=contact.value;
  contact.replaceChildren(new Option('选择联系人',''),...people.map(person=>new Option(person.name,person.id)));
  contact.value=people.some(person=>person.id===previous)?previous:'';
 }
 contacts(u.contacts());void u.refreshContacts().then(contacts).catch(()=>{});
 let currentDevice;
 share.onsubmit=event=>{
  event.preventDefault();
  if(!currentDevice||!contact.value)return;
  const {label,battery,charging,last_seen}=currentDevice;
  const detail=battery===null?'':'，电量 '+battery+'%'+(charging?'，正在充电':'');
  u.openContactConversation(contact.value,'【设备状态】'+label+detail+'。上次活动 '+new Date(last_seen*1000).toLocaleString('zh-CN')+'。');
 };
 let ticket=0;
 async function refreshDevices(){
  const generation=++ticket,id=selected();
  current.textContent=id?'本设备已开启同步':'本设备尚未开启同步';
  form.hidden=!!id;
  if(!relay()?.enabled){message.textContent='连接 Émoi 服务器后可同步设备状态。';list.replaceChildren();updateActivity([]);share.hidden=locate.hidden=true;return}
  try{
   const {devices}=await relay().request(path);
   if(generation!==ticket||!card.isConnected)return;
   updateActivity(devices);
   currentDevice=devices.find(device=>device.id===id);share.hidden=!currentDevice;
   orientation.hidden=!currentDevice?.activity_enabled||!screen.orientation?.type;
   orientationCheck.checked=localStorage.getItem(prefKey()+':orientation:'+id)==='yes';
   locate.hidden=!currentDevice||!!currentDevice.location;
   list.replaceChildren();
   for(const device of devices){
    const row=make('article','ep-guest-note');
    const title=device.label+(id===device.id?' · 本设备':'');
    const recent=device.recent?'最近有活动':'暂未上报';
    const detail=[recent,new Date(device.last_seen*1000).toLocaleString('zh-CN')];
    if(device.battery!==null)detail.push('电量 '+device.battery+'%'+(device.charging?' · 正在充电':''));
    const remove=make('button','ep-space-action',id===device.id?'关闭并移除':'移除设备');remove.type='button';
    remove.onclick=async()=>{
     remove.disabled=true;
     try{
      await relay().request(path+'/'+encodeURIComponent(device.id),{method:'DELETE'});
      if(selected()===device.id){localStorage.removeItem(locationKey(device.id));select('')}else await refreshDevices();
     }catch(error){message.textContent=error.message;remove.disabled=false}
    };
    row.append(make('strong','',title),make('p','',detail.join(' · ')));
    if(device.location){
     const location=device.location;
     const coordinates=location.latitude.toFixed(2)+'°, '+location.longitude.toFixed(2)+'°';
     const update=new Date(location.updated_at*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'});
     const expiry=new Date(location.expires_at*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'});
     const stop=make('button','ep-space-action','停止位置共享');stop.type='button';
     stop.onclick=async()=>{
      stop.disabled=true;
      try{
       await relay().request(locationPath(device.id)+'/'+encodeURIComponent(location.session_id),{method:'DELETE'});
       if(locationConsent(device.id)===location.session_id)localStorage.removeItem(locationKey(device.id));
       await refreshDevices();
      }catch(error){message.textContent=error.message;stop.disabled=false}
     };
     const map=make('a','ep-space-action','在高德地图查看');
     const uri=new URL('https://uri.amap.com/marker');
     uri.search=new URLSearchParams({position:location.longitude+','+location.latitude,name:'Émoi 共享位置',coordinate:'wgs84',src:'emoi',callnative:'1'});
     map.href=uri.href;map.target='_blank';map.rel='noopener noreferrer';
     map.onclick=event=>{
      if(Date.now()>=location.expires_at*1000||!confirm('将这次共享的近似坐标发送给高德地图？'))event.preventDefault();
     };
     row.append(make('p','ep-reality-hint','大致位置 '+coordinates+' · '+update+' 更新 · '+expiry+' 到期'),map,stop);
    }
    row.append(remove);list.append(row);
   }
   message.textContent=devices.length?'':'还没有同步设备。';
  }catch(error){if(generation===ticket&&card.isConnected)message.textContent=error.message}
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  if(!relay()?.enabled){message.textContent='请先连接 Émoi 服务器。';return}
  const label=name.value.trim(),key=prefKey();if(!label)return;
  if(!attempt||attempt.label!==label||attempt.key!==key)attempt={id:crypto.randomUUID(),label,key};
  const {id}=attempt;
  enroll.disabled=name.disabled=true;
  try{
   const detail=await battery();
   if(key!==prefKey()||!relay()?.enabled)return;
   await relay().json(path,'POST',{id,label,...detail});
   if(key!==prefKey())return;
   lastBeat=Date.now();attempt=null;select(id);
  }catch(error){message.textContent=error.message}
  finally{enroll.disabled=name.disabled=false}
 };
 refresh.onclick=()=>void refreshDevices();
 const redraw=()=>void refreshDevices();
 window.addEventListener('emoi-reality-device',redraw);
 window.addEventListener('emoi-connected',redraw);
 window.addEventListener('emoi-disconnected',redraw);
 const timer=setInterval(()=>{if(!document.hidden)redraw()},30000);
 const watcher=new MutationObserver(()=>{
  if(card.isConnected)return;
  clearInterval(timer);watcher.disconnect();
  for(const event of ['emoi-reality-device','emoi-connected','emoi-disconnected'])window.removeEventListener(event,redraw);
 });
 watcher.observe(host.parentNode,{childList:true,subtree:true});
 if(host.parentNode.parentNode)watcher.observe(host.parentNode.parentNode,{childList:true});
 redraw();
 window.EmoiSensors?.mountCamera(u,host);
}
function daily(cid,name){
 const dialog=document.createElement('dialog');dialog.className='ep-edit-dialog ep-im-tool em-daily';
 dialog.setAttribute('aria-label','日常与现实感知');
 const base='/emoi/v2/conversations/'+encodeURIComponent(cid);
 function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}
 function button(text,run){const b=node('button',text);b.type='button';b.className='ep-space-action';b.onclick=run;return b}
 const note=node('p','正在读取…'),body=node('section',''),links=node('div','');
 note.setAttribute('role','status');links.className='em-daily-links';
 for(const [id,text] of [['world','同步设备'],['routine','日程监督'],['family','记下此刻']])
  links.append(button(text,()=>{dialog.close();window.EmoiUiMode.openApp(id)}));
 dialog.append(node('h2',name+' · 日常与现实感知'),node('p','现实感知默认关闭。允许后，普通私聊会把最近同步的设备摘要交给该联系人的模型。群聊、通话和亲密玩法不附带设备摘要。'),links,note,body,button('关闭',()=>dialog.close()));
 document.body.append(dialog);dialog.onclose=()=>dialog.remove();dialog.showModal();
 let busy=false;
 async function refresh(){
  const data=await relay().request(base+'/daily-context');
  const path='/emoi/v2/contacts/'+encodeURIComponent(data.contact)+'/capabilities';
  const {entries}=await relay().request(path);
  const family=await relay().request(base+'/family-context');
  if(!dialog.open)return;
  body.replaceChildren(node('h3','当前可参考的日常'));
  const lines=[...data.reality,...(data.schedule?.active||[]).map(r=>'正在安排 · '+r.title),
   ...(data.schedule?.upcoming||[]).map(r=>r.start+' · '+r.title),...data.family.map(r=>r.date+' · '+r.title+(r.detail?' · '+r.detail:''))];
  body.append(node('p',lines.join('\n')||'暂无可共享资料。可先同步设备，或开启家庭动态和作息共享。'));
  const duration=node('select','');duration.setAttribute('aria-label','感知授权时长');
  for(const [seconds,label] of [[3600,'1 小时'],[86400,'1 天'],[604800,'7 天'],[0,'持续至撤销']])duration.append(new Option(label,seconds));
  body.append(node('h3','现实感知授权'),duration);
  for(const row of entries.filter(r=>r.feature==='reality')){
   const enabled=row.effect==='allow'&&!row.expired;
   const label=enabled?'撤销':'允许';
   const box=node('div','');box.className='em-permission';
   const description=node('span',row.action);
   if(enabled&&row.expires_at)description.append(node('small',new Date(row.expires_at*1000).toLocaleString()+' 到期'));
   box.append(description,button(label,()=>change(path+'/reality/'+row.operation,
    {revision:row.revision,effect:enabled?'deny':'allow',valid_for:enabled?null:(Number(duration.value)||null)})));
   body.append(box);
  }
  body.append(node('p','应用和活动需在设备上另行开启。位置仅取限时共享期间的新鲜坐标，精度约一公里。授权覆盖此账号已同步的设备。'),
    button(family.enabled?'关闭家庭动态参考':'开启家庭动态参考',()=>change(base+'/family-context',{enabled:!family.enabled})),
    button('刷新预览',()=>refresh().catch(failed)));
  note.textContent='';
 }
 function failed(error){note.textContent=error.message}
 async function change(url,payload){
  if(busy)return;busy=true;body.inert=true;
  try{await relay().json(url,'PUT',payload);await refresh()}
  catch(error){failed(error)}
  finally{busy=false;body.inert=false}
 }
 refresh().catch(failed);
}
window.EmoiReality={open,daily};
})();
