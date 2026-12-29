const {parseHTML,HTMLSelectElement,Event}=await import(process.env.EMOI_LINKEDOM||'linkedom/worker')
import fs from 'node:fs'
import vm from 'node:vm'
import assert from 'node:assert/strict'
const delay=ms=>new Promise(r=>setTimeout(r,ms))
const original=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value')
Object.defineProperty(HTMLSelectElement.prototype,'value',{get(){return original.get.call(this)??this.options[0]?.value},set(v){for(const o of this.options)o.selected=o.value===v}})
function init(html,extra={}){
 const {document}=parseHTML(html)
 const storage=new Map()
 const ctx={document,localStorage:{getItem:key=>storage.get(key)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},console,atob,btoa,TextDecoder,TextEncoder,Event,crypto,performance,fetch,setTimeout,clearTimeout,addEventListener(){},setInterval(){},navigator:{},...extra}
 ctx.window=ctx
 vm.createContext(ctx)
 return ctx
}
const run=(ctx,path)=>vm.runInContext(fs.readFileSync('web/'+path,'utf8'),ctx,{filename:path})
const host=init('<html><body></body></html>',{location:{origin:'http://localhost'}})
const doc=host.document
run(host,'emoi-whisper-device.js')
const api=host.EmoiWhisperDevice
const room='test'
api.event(room,{device_stream:'x'})
for(const id of ['sosexy','svakom','ankni']){
 const writes=[]
 let connected=false
 const fake={getAnkniControlVersion:()=>3,getProfile:()=>id,isConnected:()=>connected,selectProfile(){},configureAnkni:()=>true,getAnkniWriteTargets:()=>'["test"]',executeAnkniCommand(cmd){writes.push(cmd);return true},connect(){connected=true;host.toyNativeBle.onConnected(id,'ANKNI')},disconnect(){connected=false;host.toyNativeBle.onDisconnected()}}
 const device={name:id==='sosexy'?'SOSEXY 9':'SL278H',addEventListener(){},gatt:{
   get connected(){return connected},disconnect(){connected=false},async connect(){connected=true;return this},
   async getPrimaryService(){return this},async getCharacteristic(){return this},async startNotifications(){},
   properties:{write:true},async writeValueWithResponse(packet){writes.push(Buffer.from(packet).toString('hex'))}}}
 const ctx=init(fs.readFileSync('web/aionshome/toy-'+id+'.html','utf8'),{parent:host,navigator:{bluetooth:{requestDevice:async()=>device}},location:{origin:'http://localhost',pathname:'/aionshome/toy-'+id+'.html'}})
 if(id==='ankni')ctx.AionBle=fake
 const el=doc.createElement.bind(doc)
 doc.createElement=(tag)=>{const e=el(tag);if(tag==='dialog'){e.showModal=()=>e.open=true;e.close=()=>e.open=false}if(tag==='iframe')Object.defineProperty(e,'contentWindow',{value:vm.runInContext('window',ctx)});return e}
 api.open(room)
 const choice=[...doc.querySelectorAll('button')].find(b=>b.textContent.toLowerCase().startsWith(id))
 choice.click()
 doc.createElement=el
 const d=ctx.document
 for(const script of d.querySelectorAll('script'))run(ctx,'aionshome/'+script.getAttribute('src').split('?')[0])
 d.dispatchEvent(new Event('DOMContentLoaded'));await delay(20)
 const btn=d.querySelector('#toyConnectButton,#ankniConnect')
 btn.click();await delay(25)
 assert(ctx.EmoiControl.ready(),id+' '+d.querySelector('#toyLog').textContent)
 assert(!api.prepare(room))
 const ai=d.querySelector('#sosexyAi,#toyAiEnabled,#ankniAi')
 ai.checked=true;ai.dispatchEvent(new Event('change'));await delay(10)
 assert(!api.prepare('other'))
 const token=api.prepare(room);assert(token?.epoch,id)
 const command={sosexy:'1',svakom:'LOOP:2,1,1,1,0',ankni:'LOOP:2000,1'}[id]
 const event={device:{...token,command,event_id:'1'}}
 const before=writes.length
 api.minimize();api.event(room,event)
 assert.equal(writes.length,before)
 doc.querySelector('.em-device-proposal button').click()
 await delay(35); assert(writes.length>before,id+' no writes')
 api.event(room,event);assert(!doc.querySelector('.em-device-proposal'))
 if(id==='sosexy'){
   ai.checked=false;ai.dispatchEvent(new Event('change'));await delay(30)
   assert(!api.prepare(room));assert(writes.at(-1).endsWith(ctx.SosexyProtocol.buildStopCmd()))
   ai.checked=true;ai.dispatchEvent(new Event('change'));await delay(10)
   api.event(room,{device:{...api.prepare(room),command,event_id:'2'}})
   doc.querySelector('.em-device-proposal button').click();await delay(30)
 }
 api.minimize();doc.querySelector('.em-device-dock button:last-child').click();await delay(45)
 const n=writes.length;await delay(200);assert.equal(writes.length,n)
 assert(!api.prepare(room));assert.equal(ai.checked,false)
 if(id==='sosexy')assert(writes.at(-1).endsWith(ctx.SosexyProtocol.buildStopCmd()))
 if(id==='ankni')assert.equal(writes.at(-1),'STOP')
 doc.querySelector('.em-device-dock button').click()
 doc.querySelector('.em-device-bar button:last-child').click();await delay(25)
 assert(!connected);assert(!doc.querySelector('iframe'))
 console.log('PASS',id,n)
}
host.Option=function(label,value){const opt=doc.createElement('option');opt.value=String(value);opt.textContent=label;return opt}
const create=doc.createElement.bind(doc)
doc.createElement=tag=>{const e=create(tag);if(tag==='dialog'){e.showModal=()=>e.open=true;e.close=()=>{e.open=false;e.onclose?.()}}return e}
let shared=false
host.EmoiRelay={enabled:true,async request(url){
 if(url.endsWith('daily-context'))return {contact:'a',reality:shared?['电量 44%']:[],family:[],schedule:null}
 if(url.endsWith('family-context'))return {enabled:false}
 if(url.endsWith('capabilities'))return {entries:[{feature:'reality',operation:'presence',action:'电量',effect:shared?'allow':'inherit',revision:0}]}
 throw Error(url)
},async json(url,method,body){assert.equal(method,'PUT');assert(url.endsWith('reality/presence'));shared=body.effect==='allow'}}
run(host,'emoi-reality.js')
host.EmoiReality.daily('room','好友')
await delay(10)
assert(!doc.body.textContent.includes('44%'))
doc.querySelector('.em-permission button').click()
await delay(10)
assert(doc.body.textContent.includes('44%'))
doc.querySelector('.em-permission button').click()
await delay(10)
assert(!doc.body.textContent.includes('44%'))
console.log('PASS daily permissions preview, grant and revoke')
run(host,'aionshome/vendor/markdown-it-15.0.1.min.js')
run(host,'aionshome/chatroom-markdown.js')
assert(host.ChatroomMarkdown.render('**标题**<img src=x>').includes('<strong>标题</strong>'))
assert(!host.ChatroomMarkdown.render('![照片](https://example.invalid) [x](javascript:noop) <img src=x>').includes('<img'))
console.log('PASS chatroom markdown')
