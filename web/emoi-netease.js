/* Existing, owner-configured NetEase MCP, independent of the Émoi audio catalog. */
(() => {
'use strict';
const route='/app/loop/netease';
const currentServerKey='emoi-netease-server';
async function playSaved(id){
 const relay=window.EmoiRelay;
 const {servers}=await relay.request(route+'/capabilities');
 const name=localStorage.getItem(currentServerKey)||'';
 const candidates=servers.filter(item=>item.actions.includes('now')&&item.actions.includes('play'));
 const server=candidates.find(item=>item.name===name)||(candidates.length===1?candidates[0]:null);
 if(!server)throw Error('先在音乐站选择网易云一起听连接。');
 const call=(action,fields={})=>relay.json(route+'/action','POST',{server:server.name,action,...fields});
 const {inRoom,roomId}=await call('now');
 if(!inRoom||!roomId)throw Error('先在网易云 App 开启或加入一起听。');
 await call('play',{song_id:id,room_id:roomId});
}

function mount(host,{el,button,field,status}){
 const panel=el('section','ep-space-card ep-netease');
 panel.append(el('h2','','网易云音乐 · 一起听'));
 const selection=field(panel,'网易云 MCP',el('select'));
 const notice=status(panel);
 const room=el('div','ep-netease-room');
 const library=el('div','ep-netease-library');
 const reload=button('刷新连接',()=>void discover());
 panel.append(reload,room,library);host.append(panel);
 let services=[], current=null, busy=false, tick=0, roomRead=0, libraryRead=0, timer=0;
 const supported=action=>services.find(server=>server.name===selection.value)?.actions.includes(action);
 const invoke=(action,fields={})=>window.EmoiRelay.json(route+'/action','POST',{server:selection.value,action,...fields});
 const settingsLink=el('a','ep-space-action','网易云音乐');
 settingsLink.href='https://music.163.com/';settingsLink.target='_blank';settingsLink.rel='noopener noreferrer';
 const live=el('div','ep-native-list');
 const liveStatus=status(live);
 const liveTrack=el('div','ep-native-text');
 const liveActions=el('div','ep-native-actions');
 const chat=el('form','ep-space-form');
 const chatField=field(chat,'网易云聊天室消息',el('input'));
 chatField.required=true;chatField.maxLength=500;
 const chatSend=el('button','ep-space-action','发送到网易云');chatSend.type='submit';chat.append(chatSend);
 const latest=el('p','ep-native-text');latest.hidden=true;
 live.append(liveStatus,liveTrack,liveActions,latest,chat);
 room.append(settingsLink,live);
 chat.onsubmit=event=>{
  event.preventDefault();
  void changeRoom('message',{text:chatField.value},()=>{chatField.value=''});
 };
 async function discover(){
  const turn=++tick;
  notice.textContent='正在查找音乐连接…';
  try{
   if(!window.EmoiRelay.enabled)throw Error('请先连接 Émoi 服务器。');
   const result=await window.EmoiRelay.request(route+'/capabilities');
   if(turn!==tick||!panel.isConnected)return;
   services=result.servers;
   let preferred='';try{preferred=localStorage.getItem(currentServerKey)||''}catch{}
   selection.replaceChildren(...services.map(server=>new Option(server.name,server.name)));
   if(services.some(x=>x.name===preferred))selection.value=preferred;
   notice.textContent=services.length?'':'在仓库的 MCP 接口中连接支持网易云音乐的服务，然后刷新。';
   configure();
  }catch(error){if(turn===tick)notice.textContent=error.message}
 }
 function configure(){
  current=null;++roomRead;++libraryRead;latest.textContent='';latest.hidden=true;library.replaceChildren();
  clearInterval(timer);
  if(!selection.value){room.hidden=true;return}
  room.hidden=false;
  try{localStorage.setItem(currentServerKey,selection.value)}catch{}
  paintRoom();
  if(supported('now')){
   void refreshRoom(true);
   timer=setInterval(()=>{if(!document.hidden&&!busy)void refreshRoom(false)},8000);
  }
  paintLibrary();
 }
 selection.onchange=configure;
 async function refreshRoom(showError){
  const turn=++roomRead;
  try{
   const state=await invoke('now');
   if(turn!==roomRead||!panel.isConnected)return;
   current=state.inRoom&&state.roomId?state:null;
   paintRoom();
   if(current&&supported('connection')){
    const {lastChatMessage,roomId}=await invoke('connection');
    if(turn!==roomRead||!panel.isConnected)return;
    const message=roomId===current?.roomId&&lastChatMessage?.category==='text'&&lastChatMessage.text;
    latest.hidden=!message;
    latest.textContent=message?'聊天室 · '+(lastChatMessage.senderNick||'')+' '+String(message).slice(0,500):'';
   }
  }catch(error){
   if(turn!==roomRead||!panel.isConnected)return;
   if(showError||!current){current=null;paintRoom();liveStatus.textContent=error.message}
  }
 }
 const clock=ms=>{const s=Math.max(0,Math.floor((Number(ms)||0)/1000));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
 function addRoomAction(parent,label,action,fields){
  if(supported(action))parent.append(button(label,()=>void changeRoom(action,fields)));
 }
 function paintRoom(){
  const state=current;
  liveStatus.textContent=!supported('now')?'此连接只提供曲库。':state?(state.playStatus==='PLAY'?'一起听 · 播放中':state.playStatus==='PAUSE'?'一起听 · 已暂停':'一起听 · 已连接'):'请在网易云 App 开启或加入一起听，再刷新。';
  liveTrack.textContent=state?.song?[state.song.name,state.song.artist,clock(state.progressMs)+' / '+clock(state.durationMs),state.lyric?.current].filter(Boolean).join('\n'):'';
  liveActions.replaceChildren();
  if(supported('now'))liveActions.append(button('刷新房间',()=>void refreshRoom(true)));
  if(state){
   addRoomAction(liveActions,'暂停','pause');
   addRoomAction(liveActions,'继续','resume');
   addRoomAction(liveActions,'下一首','next');
   if(supported('leave'))liveActions.append(button('离开一起听',()=>{
    if(confirm('确定离开当前网易云一起听房间？'))void changeRoom('leave');
   }));
  }
  chat.hidden=!state||!supported('message');
  if(!state)latest.hidden=true;
 }
 async function changeRoom(action,fields={},after){
  if(busy)return;
  if(!current){liveStatus.textContent='请先连接一起听房间。';return}
  busy=true;const roomId=current.roomId, server=selection.value;++roomRead;
  try{
   await invoke(action,{room_id:roomId,...fields});
   if(selection.value!==server)return;
   after?.();await refreshRoom(true);
  }catch(error){if(selection.value===server)liveStatus.textContent=error.message}
  finally{busy=false}
 }
 function paintLibrary(){
  const results=el('div','ep-native-list'),tools=el('div','ep-native-actions');
  const lists=field(library,'添加到歌单',el('select'));
  lists.append(new Option('选择自己的歌单',''));
  const shelf=el('div','ep-native-list');
  if(supported('search')){
   const form=el('form','ep-space-form');
   const query=field(form,'搜索网易云音乐',el('input'));query.required=true;query.maxLength=120;
   const submit=el('button','ep-space-action','搜索');submit.type='submit';form.append(submit);library.prepend(form);
   form.onsubmit=event=>{event.preventDefault();void songs('search',{query:query.value})};
  }
  if(supported('recommend'))tools.append(button('每日推荐',()=>void songs('recommend')));
  if(supported('history'))tools.append(button('播放记录',()=>void songs('history')));
  if(supported('playlists'))tools.append(button('我的歌单',()=>void listPlaylists()));
  library.append(tools);
  if(supported('create')){
   const create=el('form','ep-space-form');
   const title=field(create,'新建私人歌单',el('input'));title.required=true;title.maxLength=80;
   const submit=el('button','ep-space-action','创建');submit.type='submit';create.append(submit);library.append(create);
   create.onsubmit=async event=>{
    event.preventDefault();if(submit.disabled)return;submit.disabled=true;
    try{await invoke('create',{title:title.value});title.value='';await listPlaylists()}
    catch(error){notice.textContent=error.message}
    finally{submit.disabled=false}
   };
  }
  library.append(shelf,results);
  lists.closest('label').hidden=!supported('add');
  async function listPlaylists(){
   if(!supported('playlists'))return;
   const server=selection.value;
   try{
    const {playlists=[]}=await invoke('playlists');
    if(!shelf.isConnected||selection.value!==server)return;
    const before=lists.value;
    lists.replaceChildren(new Option('选择自己的歌单',''),...playlists.filter(list=>list.owned)
     .map(list=>new Option(list.name,list.id)));
    if([...lists.options].some(option=>option.value===before))lists.value=before;
    shelf.replaceChildren(...(supported('playlist')?playlists.map(list=>button(list.name+' · '+list.trackCount+' 首',()=>{
     void songs('playlist',{playlist_id:list.id},list.owned);
    })):[]));
   }catch(error){notice.textContent=error.message}
  }
  async function songs(action,fields={},owned=false){
   const turn=++libraryRead;
   try{
    const result=await invoke(action,fields);
    if(turn!==libraryRead||!results.isConnected)return;
    const rows=(result.songs||result.records?.map(row=>row.song)||[]).filter(row=>row&&/^[1-9][0-9]{0,23}$/.test(row.id));
    results.replaceChildren();
    if(!rows.length)results.append(el('p','','没有曲目。'));
    for(const song of rows){
     const item=el('article','ep-home-row'),label=el('div'),controls=el('div','ep-native-actions');
     const songId=String(song.id);
     const link=el('a','ep-space-action','打开歌曲');
     link.href='https://music.163.com/song?id='+songId;link.target='_blank';link.rel='noopener noreferrer';
     label.append(el('strong','',song.name),el('small','',song.artist||''));controls.append(link);
     addRoomAction(controls,'在一起听播放','play',{song_id:songId});
     addRoomAction(controls,'排到下一首','enqueue',{song_id:songId});
     const update=(title,op,extra,then)=>controls.append(button(title,async event=>{
      const control=event.currentTarget;if(control.disabled)return;control.disabled=true;
      try{await invoke(op,{song_id:songId,...extra()});notice.textContent='网易云已确认'+title;then?.()}
      catch(error){notice.textContent=error.message}finally{control.disabled=false}
     }));
     const saveHere=button('收藏到 Émoi',async()=>{
      saveHere.disabled=true;
      try{
       await window.EmoiRelay.json('/emoi/workspace/music/netease/'+songId+'/save','POST',
        {title:String(song.name||songId).slice(0,160),artist:song.artist||''});
       await window.EmoiApp.loadWorkspaceRecords();
       notice.textContent='已放进 Émoi 曲目库，可选作伴读音乐。';
      }catch(error){notice.textContent=error.message}
      finally{saveHere.disabled=false}
     });
     controls.append(saveHere);
     if(supported('like'))update('喜欢','like',()=>({}));
     if(supported('add'))update('加入歌单','add',()=>{
      if(!lists.value)throw Error('请先选择自己的歌单。');
      return {playlist_id:lists.value};
     });
     if(owned&&supported('remove'))update('移出歌单','remove',()=>({playlist_id:fields.playlist_id}),()=>item.remove());
     item.append(label,controls);results.append(item);
    }
   }catch(error){if(turn===libraryRead)notice.textContent=error.message}
  }
 }
 const observer=new MutationObserver(()=>{
  if(panel.isConnected)return;
  observer.disconnect();clearInterval(timer);
 });
 observer.observe(document.body,{childList:true,subtree:true});
 void discover();
}

window.EmoiNetease={mount,playSaved};
})();
