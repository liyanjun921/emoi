(() => {
'use strict';
const path='/emoi/v2/owner-profile';
const fields=[
 ['name','希望被怎样称呼',80],
 ['background','自我介绍',1200],
 ['preferences','交流偏好',1200],
 ['boundaries','聊天边界',1200],
];

function open(root,u){
 root.className='ep-view ep-list-screen ep-space';
 root.append(u.header('我的资料',u.openSettings));
 const scroll=u.create('div','ep-list-scroll');
 const body=u.create('div','ep-space-body');
 scroll.append(body);root.append(scroll);
 const relay=window.EmoiRelay;
 if(!relay?.enabled){
  body.append(u.create('p','ep-reality-hint','连接 Émoi 服务器后可编辑资料。'));
  return;
 }
 const card=u.create('section','ep-space-card');
 const status=u.create('p','ep-space-status');status.setAttribute('role','status');
 body.append(card,status);
 const form=u.create('form','ep-space-form ep-owner-form');
 const inputs=new Map();
 for(const [key,label,limit] of fields){
  const field=u.create('label','',label);
  const input=u.create(key==='name'?'input':'textarea');
  input.maxLength=limit;
  if(key!=='name')input.rows=3;
  field.append(input);
  form.append(field);
  inputs.set(key,input);
 }
 const footer=u.create('footer','ep-space-form');
 const save=u.create('button','ep-space-action','保存资料和共享范围');save.type='submit';
 const reload=u.create('button','ep-space-action','重新读取');reload.type='button';
 footer.append(save,reload);
 const contactSection=u.create('div','ep-space-form');
 const groupSection=u.create('div','ep-space-form');
 const privateShares=u.create('section'),groupShares=u.create('section');
 privateShares.append(u.create('h3','','共享到私聊'),contactSection);
 groupShares.append(u.create('h3','','共享到群聊'),groupSection);
 form.append(privateShares,groupShares,footer);
 card.append(u.create('p','ep-reality-hint','勾选会话后，回复时会参考这份资料。群成员与核对名单不一致时会暂停共享。'),form);
 let profile,working=false,dirty=false;
 function sync(){
  for(const input of form.querySelectorAll('input,textarea,button'))input.disabled=working||(!profile&&input!==reload);
 }
 function checkbox(text,ident,checked){
  const box=u.create('input');box.type='checkbox';box.value=ident;box.checked=checked;
  const label=u.create('label','ep-worldbook-check');
  label.append(box,u.create('span','',text));
  return label;
 }
 function paint(row){
  profile=row;dirty=false;
  for(const [key,input] of inputs)input.value=row.fields[key]||'';
  const names=new Map(row.contacts.map(person=>[person.id,person.name]));
  const contacts=row.contacts.map(person=>checkbox(person.name,person.id,row.contact_ids.includes(person.id)));
  const groups=row.groups.filter(group=>group.member_ids.length).map(group=>{
   const members=group.member_ids.map(ident=>names.get(ident)).join('、');
   const note=group.needs_review?' · 成员变动，请重新确认':'';
   return checkbox(group.title+'（'+members+'）'+note,group.id,group.shared);
  });
  contactSection.replaceChildren(...(contacts.length?contacts:[u.create('p','ep-reality-hint','还没有联系人')]));
  groupSection.replaceChildren(...(groups.length?groups:[u.create('p','ep-reality-hint','还没有可共享的群聊')]));
 }
 async function request(payload){
  if(working)return;
  working=true;sync();
  status.textContent=payload?'正在保存…':'正在读取…';
  try{
   const row=payload?await relay.json(path,'PUT',payload):await relay.request(path);
   if(!body.isConnected)return;
   paint(row);
   status.textContent=payload?'资料和共享范围已保存':'';
  }catch(error){status.textContent=error.message}
  finally{working=false;sync()}
 }
 form.addEventListener('input',()=>{dirty=true});
 reload.onclick=()=>{if(!dirty||confirm('重新读取服务器资料会清除未保存的编辑。继续吗？'))void request()};
 form.onsubmit=event=>{
  event.preventDefault();
  if(!profile||working)return;
  const selected=section=>[...section.querySelectorAll('input:checked')].map(box=>box.value);
  const groupIds=selected(groupSection);
  void request({revision:profile.revision,fields:Object.fromEntries([...inputs].map(([key,input])=>[key,input.value])),
   contact_ids:selected(contactSection),group_ids:groupIds,group_members:Object.fromEntries(
    profile.groups.filter(group=>groupIds.includes(group.id)).map(group=>[group.id,group.member_ids]))});
 };
 void request();
}
window.EmoiOwnerProfile={open};
})();
