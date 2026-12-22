/* Device discovery inside Message. Connection state comes directly from GATT. */
(()=>{
'use strict';
const service='0000ee01-0000-1000-8000-00805f9b34fb';
const characteristic='0000ee03-0000-1000-8000-00805f9b34fb';
let device, connecting=false, panel;
const log=[];
function record(message){
 log.push(new Date().toLocaleTimeString()+' · '+message);
 if(log.length>12)log.shift();
 paint();
}
function paint(){
 if(!panel?.open)return;
 const supported=isSecureContext&&!!navigator.bluetooth?.requestDevice;
 const connected=Boolean(device?.gatt?.connected);
 panel.querySelector('[data-device-status]').textContent=!supported?
  '此浏览器无法扫描 BLE。iPhone Safari 和主屏 PWA 需要支持该设备的原生桥接。':
  connecting?'正在连接…':connected?'蓝牙已连接 · '+device.name:'蓝牙未连接';
 panel.querySelector('[data-connect]').disabled=!supported||connecting||connected;
 panel.querySelector('[data-connect]').textContent=device?'重新连接':'选择设备';
 panel.querySelector('[data-disconnect]').disabled=connecting||!device;
 panel.querySelector('[data-disconnect]').textContent=connected?'断开蓝牙':'忘记设备';
 const history=panel.querySelector('ol');history.replaceChildren(...log.map(line=>{
  const item=document.createElement('li');item.textContent=line;return item;
 }));
}
function disconnected(){record('蓝牙连接已断开。')}
async function connect(){
 if(connecting||device?.gatt?.connected||!navigator.bluetooth?.requestDevice)return;
 connecting=true;paint();
 try{
  const next=device||await navigator.bluetooth.requestDevice({
   filters:[{namePrefix:'SOSEXY'}],optionalServices:[service]
  });
  const server=await next.gatt.connect();
  try{
   const target=await server.getPrimaryService(service);
   await target.getCharacteristic(characteristic);
  }catch(error){server.disconnect();throw error}
  device=next;
  device.addEventListener('gattserverdisconnected',disconnected);
  record('已核对设备服务及特征。');
 }catch(error){
  record(error.name==='NotFoundError'?'蓝牙选择已取消或未找到兼容设备。':'无法确认设备连接或服务。');
 }finally{connecting=false;paint()}
}
function disconnect(){
 if(!device)return;
 device.removeEventListener('gattserverdisconnected',disconnected);
 device.gatt.disconnect();device=null;
 record('已手动断开蓝牙。');
}
function open(){
 if(panel?.open)return;
 const dialog=document.createElement('dialog');dialog.className='ep-edit-dialog ep-im-tool ep-whisper-device';
 dialog.setAttribute('aria-label','密语时刻');
 const h=document.createElement('h2');h.textContent='密语时刻';
 const status=document.createElement('p');status.dataset.deviceStatus='';status.setAttribute('role','status');
 const hint=document.createElement('p');hint.textContent='当前可检查设备连接。动作控制需已验证型号和协议参数。';
 const history=document.createElement('ol');history.setAttribute('aria-label','设备连接日志');
 function action(text,run,key){
  const button=document.createElement('button');button.type='button';button.className='ep-space-action';
  button.textContent=text;button.onclick=run;if(key)button.setAttribute(key,'');return button;
 }
 dialog.append(h,status,hint,action(device?'重新连接':'选择设备',connect,'data-connect'),
  action('断开蓝牙',disconnect,'data-disconnect'),history,action('关闭面板',()=>dialog.close()));
 dialog.addEventListener('close',()=>{if(panel===dialog)panel=null;dialog.remove()},{once:true});
 panel=dialog;document.body.append(dialog);dialog.showModal();paint();
}
window.EmoiWhisperDevice={open};
})();
