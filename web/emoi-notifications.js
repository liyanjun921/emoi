(() => {
 'use strict';
 const path='/emoi/workspace/notifications';
 const labels={guest_note_received:'会客室收到留言',wish_fulfilled:'心愿已完成',gift_opened:'礼物已拆开',routine_delivered:'日程提醒已送达'};
 function open(root,u){
  root.className='ep-view ep-list-screen ep-settings';
  root.append(u.header('通知中心',u.openSettings));
  const body=u.create('section','ep-list-scroll ep-settings-panel');
  root.append(body);
  const relay=window.EmoiRelay;
  const status=u.create('p','ep-page-note');status.setAttribute('role','status');
  const list=u.create('div');
  const filter=u.create('select');filter.setAttribute('aria-label','通知范围');
  for(const [name,value] of [['全部','all'],['仅未读','unread']])filter.add(new Option(name,value));
  const more=u.create('button','ep-primary-button','加载更早');more.type='button';more.hidden=true;
  body.append(filter,status,list,more);
  let cursor=null, generation=0;
  async function load(append=false){
   const token=++generation;
   if(!append)list.replaceChildren();
   more.disabled=true;status.textContent='';
   try{
    const query=new URLSearchParams({unread:String(filter.value==='unread')});
    if(append&&cursor)query.set('before',cursor);
    const data=await relay.request(path+'?'+query);
    if(token!==generation)return;
    for(const item of data.items){
     const row=u.listItem('notification-'+item.event_id,labels[item.event_type]||'家庭动态',
      (item.read_at?'已读':'未读')+' · '+item.created_at+' UTC','calendar',async()=>{
       if(item.read_at)return;
       try{await relay.json(path+'/'+item.event_id+'/read','PUT',{});await load()}
       catch(error){status.textContent=error.message}
      });
     list.append(row);
    }
    cursor=data.older;more.hidden=!cursor;
    if(!list.childElementCount)status.textContent='暂无通知';
   }catch(error){if(token===generation)status.textContent=error.message}
   finally{if(token===generation)more.disabled=false}
  }
  filter.onchange=()=>load();more.onclick=()=>load(true);
  load();
 }
 window.EmoiNotifications={open};
})();
