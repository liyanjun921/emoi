/* Same-origin adapter for the AionsHome control pages. No shared permissions or replay. */
(() => {
 'use strict';
 const profile = ['sosexy','svakom','ankni'].find(name=>document.body.classList.contains('toy-'+name+'-page'));
 const host = parent !== window ? parent.EmoiWhisperDevice : null;
 const selection = {active:profile, profile};
 let permission={enabled:false,epoch:crypto.randomUUID()}, binding, strength=null, lastState=0;
 const ready=()=>!!binding?.connected();
 function toggle(enabled){
   if(enabled && (!ready() || !host?.available(window))){
     const check=document.querySelector('#sosexyAi,#toyAiEnabled,#ankniAi');
     if(check)check.checked=false;
     throw Error('请从已联网的会话中打开，连接设备后再开启。');
   }
   permission={enabled,epoch:crypto.randomUUID()};
   strength=null;
   host?.invalidate(window);
   const input=document.querySelector('#sosexyAi');
   if(input)input.checked=enabled;
 }
 function revoke(){
   if(!permission.enabled)return;
   toggle(false);
   binding?.ai?.refresh().catch(report);
 }
 function report(error){host?.warn(error.message)}
 async function request(url,options={}){
   const body=options.body?JSON.parse(options.body):{};
   let value;
   if(url==='/api/toys/selection')value={...selection,epoch:permission.epoch};
   else if(url==='/api/toys/ankni/phases'){
     const key='emoi-ankni-phases';
     if(options.method==='PUT')localStorage.setItem(key,body.phases);
     value={phases:localStorage.getItem(key)};
   }else if(url==='/api/svakom-ai/state'){
     strength=body.connected?Math.max(Math.round(body.flap*10/7),body.vibrate_level):null;
     lastState=Date.now();value={};
   }else if(url==='/api/capabilities/'+profile){
     toggle(body.enabled===true);value=permission;
   }else if(url==='/api/'+profile+'-ai/takeover'){
     toggle(false);value=permission;
   }else if(url==='/api/'+profile+'-ai')value=permission;
   else throw Error('未知设备操作');
   return {ok:true,json:async()=>value};
 }
 async function stop(){
   // Cancel in-flight AI delivery before refreshing permissions. Issue the stop once here.
   binding?.ai?.disconnected();
   revoke();
   if(ready())await binding.stop();
 }
 function grant(){
   if(!ready()||!permission.enabled)return;
   return {profile,epoch:permission.epoch,strength:Date.now()-lastState<15000?strength:null};
 }
 async function receive(data){
   if(!ready()||!permission.enabled||data.epoch!==permission.epoch||profile!==data.profile)return;
   if(data.command==='STOP')return stop();
   if(profile==='sosexy'){
     if(/^[1-9]$/.test(data.command))await binding.preset(Number(data.command)-1);
   }else await binding.ai.receive({type:profile+'_command',data});
 }
 window.EmoiControl={request,grant,receive,stop,revoke,toggle,ready,bind:value=>{binding=value},
   connecting:()=>!!binding?.connecting()};
 document.addEventListener('DOMContentLoaded',()=>{
   const input=document.querySelector('#sosexyAi,#toyAiEnabled,#ankniAi');
   input?.addEventListener('change',event=>{
     if(input.checked&&(!ready()||!host?.available(window))){
       event.stopImmediatePropagation();input.checked=false;
       host?.warn('请先从在线会话打开并连接设备，再开启 AI 编排。');
     }
   },true);
   document.querySelector('.toy-connection-card')?.insertAdjacentHTML('afterend',
     '<p class="toy-control-note">AI 控制仅限本次会话。新编排需点按确认，停止指令直接生效。手动接管后需重新授权。</p>');
 });
})();
