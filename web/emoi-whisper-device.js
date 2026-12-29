/* Keep one live controller while chatting. Never run a command from message text or history. */
(()=>{
'use strict';
const profiles={sosexy:['SOSEXY','九档预设 · 三路独立编辑'],svakom:['SVAKOM SL278H','分路调节 · 定时与循环编排'],ankni:['ANKNI MX','双路力度 · 模式时间表 · 需 Android 原生桥']};
let dialog,frame,dock,status,room,stream,streamRoom,grant,proposal,timer,closing=false;
const control=()=>frame?.contentWindow?.EmoiControl;
function el(tag,text,cls){
 const node=document.createElement(tag);
 if(text)node.textContent=text;if(cls)node.className=cls;return node;
}
function action(label,run){
 const button=el('button',label,'ep-space-action');button.type='button';button.onclick=run;return button;
}
function warn(text){
 if(!dialog||!status?.isConnected)return;
 status.hidden=false;status.textContent=text;
 if(!dialog.open)show();
}
function invalidate(source){
 if(source&&source!==frame?.contentWindow)return;
 grant=null;clearTimeout(timer);proposal?.remove();proposal=null;
}
function available(source){return source===frame?.contentWindow&&!!room&&streamRoom===room&&!!stream&&!closing}
function show(){dock.hidden=true;if(!dialog.open)dialog.showModal()}
function minimize(){
 if(!room||!frame)return finish();
 dialog.close();dock.hidden=false;
}
async function stop(){
 invalidate();
 try{await control()?.stop();return true}
 catch{warn('停止指令未确认，请使用设备实体开关，并检查连接。');return false}
}
async function finish(choose=false){
 if(!dialog||closing)return;
 if(control()?.connecting()){warn('请先取消设备选择或等待连接结束。');return}
 closing=true;
 try{
   if(!await stop())return;
   await frame?.contentWindow?.stopAndDisconnectToy?.();
   frame?.remove();frame=null;
   if(choose){chooser();show();return}
   dialog.close();dialog.remove();dock.remove();dialog=null;room=null;
 }catch{warn('未能确认断开，请先用实体开关停止。')}
 finally{closing=false}
}
function chooser(){
 dialog.classList.remove('has-device');
 const hint=el('p',navigator.bluetooth||window.AionBle?'请选择对应的设备型号。':'此浏览器无法扫描 BLE。可查看控制面板，实际连接需要支持蓝牙的浏览器或原生桥。');
 const list=el('div',null,'em-device-list');
 for(const [id,[label,note]] of Object.entries(profiles)){
   const button=action(label,()=>select(id));button.append(el('small',note));list.append(button);
 }
 dialog.replaceChildren(el('h2','密语时刻'),hint,list,action('关闭面板',()=>finish()));
}
function select(id){
 if(!Object.hasOwn(profiles,id)||frame)return;
 dialog.classList.add('has-device');
 status=el('p');status.setAttribute('role','alert');status.hidden=true;
 const bar=el('div',null,'em-device-bar');
 if(room)bar.append(action('收起并聊天',minimize));
 bar.append(action('停止并关闭',()=>finish()));
 frame=el('iframe');frame.title=profiles[id][0]+' 控制面板';
 frame.dataset.profile=id;frame.allow='bluetooth';frame.src='./aionshome/toy-'+id+'.html?v=98';
 dialog.replaceChildren(bar,status,frame);
}
function open(cid=null){
 if(dialog){if(cid!==room){warn('请先停止并关闭上一个会话的设备。');return}show();return}
 room=cid;dialog=el('dialog',null,'ep-edit-dialog ep-im-tool ep-whisper-device');
 dialog.setAttribute('aria-label','密语时刻');
 dialog.oncancel=e=>{e.preventDefault();void finish()};
 dock=el('div',null,'em-device-dock');dock.hidden=true;
 dock.append(action('密语面板',show),action('全部停止',()=>stop()));
 document.body.append(dialog,dock);chooser();show();
}
function prepare(cid){
 if(!cid||cid!==room||cid!==streamRoom||!stream||document.hidden||closing)return;
 invalidate();
 const state=control()?.grant();
 if(!state)return;
 grant={...state,stream,request:crypto.randomUUID()};
 return {...grant};
}
function event(cid,state){
 if(!cid)return;
 if(state.device_stream){stream=state.device_stream;streamRoom=cid}
 const data=state.device;
 if(!data||cid!==room||!grant||data.request!==grant.request||data.epoch!==grant.epoch||
    data.profile!==grant.profile||document.hidden||closing)return;
 grant=null;
 if(data.command==='STOP'){void stop();return}
 const card=proposal=el('section',null,'em-device-proposal');
 const detail=el('code',data.command);
 const intro=data.profile==='sosexy'?'预设 '+data.command:'循环编排 · '+data.command.split(';').length+' 段';
 const expires=performance.now()+30000;
 card.append(el('strong',profiles[data.profile][0]+' · '+intro),detail,
   action('执行本次编排',async()=>{
     if(proposal!==card||document.hidden||performance.now()>expires)return;
     invalidate();
     try{await control()?.receive(data)}catch(error){warn(error.message)}
   }),action('忽略',()=>invalidate()));
 dialog.insertBefore(card,frame);show();timer=setTimeout(()=>invalidate(),30000);
}
function offline(cid){
 if(streamRoom===cid){stream=null;streamRoom=null}
 if(cid&&room===cid){invalidate();if(control()?.grant())void stop()}
}
function leave(cid){if(cid&&room===cid){invalidate();void finish()}else offline(cid);if(streamRoom===cid){stream=null;streamRoom=null}}
window.EmoiWhisperDevice={open,minimize,available,prepare,event,invalidate,offline,leave,warn,
 navigate:()=>finish(true)};
// Android WebViews may target native callbacks at the top document.
window.toyNativeBle=Object.fromEntries(['onConnected','onDisconnected','onError','onLog','onNativeAction']
 .map(name=>[name,(...args)=>{
   if(!frame)return;
   try{
     const target=frame.contentWindow;
     if(target.location.origin!==location.origin||!target.location.pathname.endsWith('/toy-'+frame.dataset.profile+'.html'))return;
     if(name==='onConnected'&&args[0]&&args[0]!==frame.dataset.profile)return;
     target.toyNativeBle?.[name]?.(...args);
   }catch{warn('无法转发原生蓝牙回调，请检查设备状态。')}
 }]));
document.addEventListener('visibilitychange',()=>{if(document.hidden&&frame)void stop()});
window.addEventListener('pagehide',()=>{if(frame)void stop()});
})();
