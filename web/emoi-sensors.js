(() => {
'use strict';

const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
const Audio=window.AudioContext||window.webkitAudioContext;
const relay=()=>window.EmoiRelay;
const normalized=text=>text.toLocaleLowerCase().replace(/[\p{P}\p{Z}\s]/gu,'');
const WAKE_KEY='emoi-chat-wake-word';

function monitorSpeech(stream,onSilence){
 if(!Audio)return ()=>{};
 let context,source,meter,timer;
 try{
  context=new Audio();
  source=context.createMediaStreamSource(stream);meter=context.createAnalyser();meter.fftSize=1024;source.connect(meter);
 }catch{
  void context?.close().catch(()=>{});return ()=>{};
 }
 const samples=new Float32Array(meter.fftSize);
 let floor=.006,loud=0,lastVoice=0;
 const started=performance.now();
 timer=setInterval(()=>{
  if(context.state!=='running')return;
  meter.getFloatTimeDomainData(samples);
  let energy=0;for(const value of samples)energy+=value*value;
  const rms=Math.sqrt(energy/samples.length),now=performance.now();
  if(rms>=Math.max(.013,floor*3.2)){
   loud++;
   if(loud>=2||lastVoice)lastVoice=now;
  }else{
   loud=0;
   if(!lastVoice)floor=.93*floor+.07*Math.min(rms,.025);
   if(lastVoice&&now-started>1000&&now-lastVoice>=1500){
    clearInterval(timer);onSilence();
   }
  }
 },70);
 void context.resume().catch(()=>{});
 return ()=>{
  clearInterval(timer);source.disconnect();meter.disconnect();
  if(context.state!=='closed')void context.close().catch(()=>{});
 };
}

function wakeDialog(dialog,close,onDraft){
 const label=document.createElement('label');label.textContent='唤醒词';
 const phrase=document.createElement('input');phrase.maxLength=20;phrase.value='你好 Émoi';
 try{phrase.value=localStorage.getItem(WAKE_KEY)||phrase.value}catch{}
 label.append(phrase);
 const tip=document.createElement('p');tip.textContent='打开监听后，先说唤醒词，再说要输入的话。识别结果放进输入框，由你发送。浏览器的语音服务可能在线处理音频。';
 const status=document.createElement('p');status.setAttribute('role','status');
 const start=document.createElement('button');start.type='button';start.textContent='开始监听';
 const controls=document.createElement('div');controls.className='ep-native-actions';controls.append(start,close);
 dialog.append(label,tip,status,controls);
 let listener=null,phase='',restart,expiry,spoken='';
 function stop(message){
  clearTimeout(restart);clearTimeout(expiry);
  const active=listener;listener=null;phase='';spoken='';
  if(active){active.onend=null;active.onresult=null;active.onerror=null;try{active.abort()}catch{}}
  start.textContent='开始监听';phrase.disabled=false;
  if(message)status.textContent=message;
 }
 function hidden(){if(document.hidden&&dialog.open)dialog.close()}
 document.addEventListener('visibilitychange',hidden);
 dialog.addEventListener('close',()=>{stop();document.removeEventListener('visibilitychange',hidden)},{once:true});
 function deliver(text){
  dialog.close();onDraft(text);
 }
 if(!Recognition){start.disabled=true;status.textContent='此浏览器暂不支持语音识别，可用普通录音。';return}
 start.onclick=()=>{
  if(listener){stop('监听已停止。');return}
  const word=normalized(phrase.value);
  if(word.length<2){status.textContent='唤醒词至少需要两个字。';return}
  if(document.hidden||!dialog.open)return;
  try{localStorage.setItem(WAKE_KEY,phrase.value.trim())}catch{}
  const active=new Recognition();listener=active;phase='wake';spoken='';
  active.lang='zh-CN';active.continuous=false;active.interimResults=false;
  const listen=()=>{
   if(listener!==active||!dialog.open||document.hidden)return;
   try{active.start()}catch{stop('语音识别服务未就绪，请再试一次。')}
  };
  active.onresult=event=>{
   if(listener!==active)return;
   const text=Array.from(event.results).slice(event.resultIndex).map(result=>result[0]?.transcript||'').join(' ').trim();
   if(!text)return;
   if(phase==='draft'){spoken=text;return}
   if(!normalized(text).startsWith(word))return;
   const index=Array.from(text).findIndex((_,i,array)=>normalized(array.slice(0,i+1).join('')).length>=word.length);
   spoken=Array.from(text).slice(index+1).join('').replace(/^[\p{P}\s]+/u,'').trim();
   phase='draft';status.textContent='已唤醒，请说要输入的内容。';
  };
  active.onend=()=>{
   if(listener!==active||document.hidden||!dialog.open)return;
   if(spoken){const text=spoken;stop();deliver(text);return}
   if(phase==='draft'&&status.dataset.draftStarted==='true'){stop('没有听清内容，可以重新开始。');return}
   if(phase==='draft')status.dataset.draftStarted='true';
   restart=setTimeout(listen,370);
  };
  active.onerror=event=>{
   if(listener!==active||['no-speech','aborted'].includes(event.error))return;
   stop('语音识别不可用，请检查麦克风权限和浏览器语音服务。');
  };
  delete status.dataset.draftStarted;
  phrase.disabled=true;start.textContent='停止监听';status.textContent='等待唤醒词…';
  expiry=setTimeout(()=>stop('监听已到时，可再次开启。'),120000);
  listen();
 };
}

function changedEnough(previous,next){
 if(!previous)return false;
 let moved=0;
 for(let i=0;i<next.length;i+=4){
  const before=(previous[i]*3+previous[i+1]*6+previous[i+2])/10;
  const after=(next[i]*3+next[i+1]*6+next[i+2])/10;
  if(Math.abs(after-before)>26)moved++;
 }
 return moved*4/next.length>.23;
}

function mountCamera(u,host){
 const make=u.create;
 const card=make('section','ep-space-card ep-reality');
 const heading=make('h2','','摄像头');
 const launch=make('button','ep-space-action','打开摄像头查看');launch.type='button';
 launch.disabled=!navigator.mediaDevices?.getUserMedia||window.EMOI_PREVIEW===true;
 card.append(heading,launch);host.append(card);
 launch.onclick=()=>{
  const dialog=make('dialog','ep-edit-dialog ep-snapshot');
  const title=make('h2','','摄像头与哨兵');
  const form=make('div','ep-space-form');
  const video=make('video');video.muted=true;video.autoplay=true;video.playsInline=true;
  const select=make('select');select.append(new Option('选择要看画面的联系人',''));
  const mode=make('select');mode.append(new Option('手动查看','manual'),new Option('画面变化时请联系人查看','sentinel'));
  const notice=make('p','ep-reality-hint','摄像头仅在本窗口前台开启。哨兵会先在本机比较画面，触发时才把一张快照交给所选联系人的模型。');
  const status=make('p','ep-space-status');status.setAttribute('role','status');
  const result=make('div','ep-native-list');
  const controls=make('div','ep-recipients-actions');
  const button=(title,fn)=>{const b=make('button','ep-space-action',title);b.type='button';b.onclick=fn;return b};
  const enable=button('开启预览',()=>void openCamera());
  const look=button('请联系人看一眼',()=>void observe('手动'));
  const stop=button('停止并关闭',()=>dialog.close());
  controls.append(enable,look,stop);
  form.append(video,select,mode,notice,status,controls,result);
  dialog.append(title,form);document.body.append(dialog);dialog.showModal();

  let stream,opening=false,request,active=true,sampler,expires,previous,changes=0;
  let quota=6,lastAttempt=-60000;
  const sample=make('canvas');sample.width=32;sample.height=24;
  const sampleCtx=sample.getContext('2d',{willReadFrequently:true});
  if(!sampleCtx)mode.options[1].disabled=true;
  const capture=make('canvas');
  function controlsState(){
   enable.disabled=opening||!!stream;
   look.disabled=!stream||!select.value||!!request||!relay()?.enabled;
   select.disabled=!!stream||opening;
   mode.disabled=!!stream||opening;
  }
  controlsState();select.onchange=controlsState;
  const adopt=contacts=>{
   if(!active||stream||opening)return;
   const before=select.value;
   select.replaceChildren(new Option('选择要看画面的联系人',''),...contacts.filter(person=>person.id).map(person=>new Option(person.name,person.id)));
   select.value=contacts.some(person=>person.id===before)?before:'';
   controlsState();
  };
  adopt(u.contacts());void u.refreshContacts().then(adopt).catch(()=>{});
  function close(){if(dialog.open)dialog.close()}
  function visibility(){if(document.hidden)close()}
  document.addEventListener('visibilitychange',visibility);
  window.addEventListener('emoi-disconnected',close);
  const removed=new MutationObserver(()=>{if(!host.isConnected)close()});
  removed.observe(document.body,{childList:true,subtree:true});
  dialog.addEventListener('close',()=>{
   active=false;
   clearInterval(sampler);clearTimeout(expires);
   request?.abort();stream?.getTracks().forEach(track=>track.stop());video.srcObject=null;
   previous=null;sample.width=0;capture.width=0;
   document.removeEventListener('visibilitychange',visibility);window.removeEventListener('emoi-disconnected',close);
   removed.disconnect();dialog.remove();
  },{once:true});
  async function openCamera(){
   if(opening||stream||!active||!dialog.open||document.hidden)return;
   if(!relay()?.enabled||!select.value){status.textContent='请先连接 Émoi 并选择联系人。';return}
   const sentinel=mode.value==='sentinel';
   if(sentinel&&!confirm('允许在这次预览期间，检测到画面变化时向所选联系人的模型发送快照？最多 6 次。'))return;
   opening=true;controlsState();
   try{
    const feed=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:640}},audio:false});
    if(!active||!dialog.open||document.hidden){feed.getTracks().forEach(track=>track.stop());return}
    stream=feed;video.srcObject=feed;
    for(const track of feed.getVideoTracks())track.addEventListener('ended',close,{once:true});
    await video.play();
    if(!active||!dialog.open)return;
    if(sentinel)sampler=setInterval(tick,1000);
    expires=setTimeout(close,10*60*1000);
    status.textContent=sentinel?'哨兵已开启，预览将在 10 分钟后结束。':'预览已开启，点击「请联系人看一眼」可分享一张快照。';
   }catch{
    stream?.getTracks().forEach(track=>track.stop());stream=null;video.srcObject=null;
    if(active)status.textContent='未能打开摄像头，请检查权限。';
   }finally{opening=false;controlsState()}
  }
  function tick(){
   if(!active||!dialog.open||document.hidden||!video.videoWidth||!sampleCtx)return;
   sampleCtx.drawImage(video,0,0,sample.width,sample.height);
   const next=sampleCtx.getImageData(0,0,sample.width,sample.height).data;
   changes=changedEnough(previous,next)?changes+1:Math.max(0,changes-1);
   previous=next;
   if(changes<2||request||quota<=0||performance.now()-lastAttempt<60000)return;
   quota--;changes=0;void observe('哨兵');
  }
  async function observe(reason){
   if(request||!active||!dialog.open||document.hidden||!stream||!select.value||!relay()?.enabled)return;
   if(!video.videoWidth){status.textContent='画面还在准备，请稍后试。';return}
   const controller=new AbortController();request=controller;lastAttempt=performance.now();controlsState();
   status.textContent='正在请联系人查看一张快照…';
   try{
    const scale=Math.min(1,640/Math.max(video.videoWidth,video.videoHeight));
    capture.width=Math.max(1,Math.round(video.videoWidth*scale));capture.height=Math.max(1,Math.round(video.videoHeight*scale));
    capture.getContext('2d').drawImage(video,0,0,capture.width,capture.height);
    const jpeg=await new Promise(resolve=>capture.toBlob(resolve,'image/jpeg',.76));
    capture.width=0;
    if(!active||!dialog.open||document.hidden||controller.signal.aborted)return;
    if(!jpeg)throw Error('快照生成失败');
    const detail=await relay().request('/emoi/v2/contacts/'+encodeURIComponent(select.value)+'/camera-look',{
     method:'POST',body:jpeg,headers:{'Content-Type':'image/jpeg'},signal:controller.signal,timeout:42000
    });
    if(!active||!dialog.open||document.hidden)return;
    const entry=make('article','ep-guest-note');
    entry.append(make('strong','',detail.contact+' · '+reason+' · '+new Date().toLocaleTimeString('zh-CN')),
     make('p','',detail.text));
    result.prepend(entry);while(result.childElementCount>8)result.lastElementChild.remove();
    status.textContent=mode.value==='sentinel'?'哨兵在本机观察中 · 还可自动查看 '+quota+' 次':'已收到本次查看结果。';
   }catch(error){if(active&&dialog.open)status.textContent=error.message}
   finally{request=null;controlsState()}
  }
 };
}

window.EmoiSensors={monitorSpeech,wakeDialog,mountCamera};
})();
