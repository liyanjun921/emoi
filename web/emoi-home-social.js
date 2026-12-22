/* Émoi entertainment, household care, and owner-side guest book. */
(() => {
'use strict';

const titles={tabletop:'游戏桌',pet:'家里小宠',guestbook:'会客室',wallet:'虚拟钱包'};
const sections={tabletop:'play',pet:'play',guestbook:'world',wallet:'world'};

function request(path, opts){
 return window.EmoiRelay.request(path,opts);
}
function post(path, body={}){
 return request(path,{method:'POST',body:JSON.stringify(body),timeout:100000});
}
function usable(){
 if(!window.EmoiRelay.enabled)throw Error('请先连接 Émoi 服务器。');
}
function guarded(control, output, work){
 return async event=>{
  event?.preventDefault();
  if(control.disabled)return;
  control.disabled=true;output.textContent='';
  try{await work()}
  catch(error){output.textContent=error.message}
  finally{control.disabled=false}
 };
}
function watch(host, refresh, output){
 let active=true;
 const update=()=>{if(active)void refresh().catch(error=>{if(active)output.textContent=error.message})};
 const observer=new MutationObserver(()=>{
  if(host.isConnected)return;
  active=false;observer.disconnect();window.removeEventListener('emoi-workspace',update);
 });
 observer.observe(host.parentNode,{childList:true});
 window.addEventListener('emoi-workspace',update);
 update();
}
function formButton(form, label, el){
 const submit=el('button','ep-space-action',label);
 submit.type='submit';form.append(submit);
 return submit;
}
function contactField(form,u,field,el,initialContact){
 const contacts=field(form,'一起玩的人',el('select'));
 contacts.required=true;
 const render=people=>{
  const selection=contacts.value||initialContact;
  contacts.replaceChildren(new Option('选择联系人',''),...people.map(person=>new Option(person.name,person.id)));
  contacts.value=people.some(person=>person.id===selection)?selection:people.length===1?people[0].id:'';
 };
 render(u.contacts());
 void u.refreshContacts().then(render).catch(()=>{});
 return contacts;
}
function rollLabel(turn){
 return '掷出 '+turn.face+(turn.bonus?' + '+turn.bonus:'')+(turn.target?' / '+turn.target:'')+' · '+(turn.success?'成功':'受挫')+(turn.item?' · 使用了'+turn.item:'');
}
function wallet(host,u,{el,button,field,status}){
 const panel=el('section','ep-space-card ep-wallet');
 const balance=el('strong','ep-wallet-balance');
 const account=field(panel,'选择账本',el('select'));
 const ledger=el('div','ep-native-list');
 const feedback=status(panel);
 const more=button('载入更早的记录',null);more.hidden=true;
 panel.append(balance,ledger,more,button('去娱乐室牌桌',()=>u.openApp('tabletop',{kind:'poker'})));
 host.append(panel);
 let cursor=null, sequence=0;
 const kinds={opening:'初始点数',transfer:'虚拟转账',table_buy_in:'牌桌带入',table_payout:'牌桌结算',table_refund:'收桌退回'};
 async function load(append=false){
  usable();
  const id=account.value||'owner', turn=++sequence;
  const query=new URLSearchParams({account:id});
  if(append&&cursor)query.set('before',String(cursor));
  const result=await request('/emoi/workspace/wallet?'+query);
  if(!host.isConnected||turn!==sequence)return;
  const selected=result.accounts.find(row=>row.id===id);
  account.replaceChildren(...result.accounts.map(row=>new Option(row.name+' · '+row.balance+' 点',row.id)));
  account.value=id;balance.textContent=selected.balance+' 点';
  if(!append)ledger.replaceChildren();
  for(const entry of result.entries){
   const line=el('article','ep-wallet-line');
   const title=[kinds[entry.kind],entry.counterparty_name].filter(Boolean).join(' · ');
   const details=el('div');details.append(el('strong','',title),el('small','',new Date(entry.created_at).toLocaleString()));
   if(entry.note)details.append(el('p','',entry.note));
   line.append(details,el('span','',(entry.delta>0?'+':'')+entry.delta+' 点'));ledger.append(line);
  }
  if(!append&&!result.entries.length)ledger.append(el('p','ep-play-rules','初始余额已可使用，第一笔交易会写入账本。'));
  cursor=result.next_before;more.hidden=!cursor;feedback.textContent='';
 }
 account.onchange=()=>void load().catch(error=>{feedback.textContent=error.message});
 more.onclick=guarded(more,feedback,()=>load(true));
 watch(host,load,feedback);
}

function pokerTable(card,play,state,move,el,button,u){
 const labels={preflop:'翻牌前',flop:'翻牌',turn:'转牌',river:'河牌'};
 const amounts={small_blind:'小盲',big_blind:'大盲',fold:'弃牌',check:'过牌',call:'跟注',raise:'加注'};
 const suit={S:'♠',H:'♥',D:'♦',C:'♣'}, ranks={11:'J',12:'Q',13:'K',14:'A'};
 const cards=(values,hidden=false)=>{
  const hand=el('span','ep-poker-cards');
  if(hidden)hand.append(el('span','ep-poker-back','？'),el('span','ep-poker-back','？'));
  else for(const [rank,key] of values){
   const chip=el('span',key==='H'||key==='D'?'ep-poker-red':'',(ranks[rank]||rank)+suit[key]);
   hand.append(chip);
  }
  return hand;
 };
 card.append(el('p','','公共牌 · '+labels[state.street]+' · 彩池 '+state.pot+' 点'));
 if(state.board.length)card.append(cards(state.board));
 const seats=el('div','ep-poker-seats');
 state.players.forEach((person,index)=>{
  const row=el('article','ep-wallet-line');
  const description=el('div');description.append(
   el('strong','',person.name+(state.dealer===index?' · 庄家':'')+(person.folded?' · 已弃牌':'')),
   el('small','',person.stack+' 点'+(state.result?.hands[index]?' · '+state.result.hands[index]:'')));
  row.append(description,cards(person.cards,!person.cards.length));seats.append(row);
 });
 card.append(seats);
 const log=el('details','ep-play-log');
 log.append(el('summary','','行动记录'),...state.log.map(row=>el('p','',
  labels[row.street]+' · '+state.players[row.seat].name+' · '+amounts[row.action]+(row.points?' '+row.points+' 点':''))));
 card.append(log);
 if(!state.result){
  move(state.call?'跟注 '+state.call+' 点':'过牌',{poker_action:'call'});
  if(state.raise_by)move('加注 '+state.raise_by+' 点',{poker_action:'raise'});
  move('弃牌',{poker_action:'fold'});
  move('收桌退回点数',{poker_action:'cancel'});
 }
 card.append(button('查看虚拟钱包',()=>u.openApp('wallet')));
}

function tabletop(host,u,{el,button,field,status},options){
 const route='/emoi/workspace/play/games';
 const start=el('section','ep-space-card');
 const form=el('form','ep-space-form');
 const who=contactField(form,u,field,el,options?.contactId);
 const kind=field(form,'玩法',el('select'));
 kind.append(new Option('石头剪刀布','round'),new Option('井字棋','grid'),new Option('TRPG 文字冒险','adventure'),new Option('吹牛骰子','liar_dice'),new Option('德州扑克','poker'));
 if(options?.kind==='poker')kind.value='poker';
 const second=field(form,'第三个座位（可选）',el('select'));
 function fillSecond(people){
  const prior=second.value;
  second.replaceChildren(new Option('两人桌',''),...people.map(person=>new Option(person.name,person.id)));
  if(people.some(person=>person.id===prior))second.value=prior;
 }
 fillSecond(u.contacts());void u.refreshContacts().then(fillSecond).catch(()=>{});
 const chips=field(form,'每人带入点数',el('input'));
 chips.type='number';chips.min='30';chips.max='500';chips.step='1';chips.value='50';
 const rules=el('p','ep-play-rules','一手牌，两至三座。小盲 1 点、大盲 2 点，每轮最多加注一次。');
 form.append(rules);
 const approaches={observe:'观察',improvise:'应变',connect:'交涉'};
 const topic=field(form,'本局约定',el('input'));topic.maxLength=200;
 const focus=field(form,'擅长的行动',el('select'));
 focus.append(...Object.entries(approaches).map(([value,label])=>new Option(label,value)));
 const character=field(form,'玩家角色名',el('input'));character.maxLength=48;
 const biography=field(form,'玩家背景（可选）',el('textarea'));biography.rows=2;biography.maxLength=450;
 const hint=el('p','ep-play-rules','掷二十面骰，专长加 3。每章通过两次检定即可进入下一章。');
 form.append(hint);
 function showAdventureOptions(){
  focus.closest('label').hidden=hint.hidden=character.closest('label').hidden=biography.closest('label').hidden=kind.value!=='adventure';
  character.required=kind.value==='adventure';
  second.closest('label').hidden=!['poker','liar_dice'].includes(kind.value);
  chips.closest('label').hidden=rules.hidden=kind.value!=='poker';
 }
 kind.onchange=showAdventureOptions;showAdventureOptions();
 const open=formButton(form,'开新局',el);
 start.append(el('h2','','开一桌'),form);const output=status(start);
 const table=el('section','ep-native-list'), history=el('section','ep-native-list');
 host.append(start,table,history);
 let games=[], selected='', pending=false, refreshTicket=0, opening=null;
 const names={round:'石头剪刀布',grid:'井字棋',adventure:'TRPG 文字冒险',liar_dice:'吹牛骰子',poker:'德州扑克'};
 const winner={owner:'你赢了',contact:'对手赢了',draw:'平局'};
 async function refresh(){
  usable();
  const turn=++refreshTicket;
  const result=await request(route);
  if(options?.gameId&&!result.games.some(game=>game.id===options.gameId)){
   const {game}=await request(route+'/'+encodeURIComponent(options.gameId));result.games.unshift(game);
  }
  if(!host.isConnected||pending||turn!==refreshTicket)return;
  games=result.games;selected||=options?.gameId||(options?.kind==='poker'?games.find(game=>game.kind==='poker')?.id:games[0]?.id)||'';paint();
 }
 function remember(game){
  games=[game,...games.filter(row=>row.id!==game.id)];
  selected=game.id;paint();
 }
 async function mutate(work){
  pending=true;++refreshTicket;
  try{return await work()}
  finally{pending=false}
 }
 form.onsubmit=guarded(open,output,async()=>{
  usable();
  if(pending)throw Error('请等当前行动完成。');
  output.textContent='正在准备牌桌…';
  const data={kind:kind.value,contact_id:who.value,topic:topic.value,focus:focus.value,
   second_contact_id:['poker','liar_dice'].includes(kind.value)?second.value:''};
  if(kind.value==='adventure'){
   data.character_name=character.value.trim();
   if(!data.character_name)throw Error('请输入玩家角色名。');
   data.character_background=biography.value.trim();
  }
  if(kind.value==='poker'){
   if(!chips.reportValidity())return;
   data.buy_in=chips.valueAsNumber;
   const key=JSON.stringify(data);
   if(opening?.key!==key)opening={key,id:crypto.randomUUID()};
   data.request_id=opening.id;
  }
  const {game}=await mutate(()=>post(route,data));
  opening=null;remember(game);output.textContent='';
 });
 function paint(){
  table.replaceChildren();history.replaceChildren();
  const game=games.find(row=>row.id===selected);
  if(game){
   const card=el('section','ep-space-card');
   const isAdventure=game.kind==='adventure',isDice=game.kind==='liar_dice',isPoker=game.kind==='poker';
   const subtitle=isAdventure?'你擅长'+approaches[game.data.focus]:game.data.selection==='rules'?'规则陪练':game.data.selection==='model'?'联系人出拳':'随机陪练';
   card.append(el('h2','',names[game.kind]+' · '+game.contact_name),el('p','',game.topic),el('small','',subtitle));
   const play=el('div',game.kind==='grid'?'ep-tic-board':'ep-native-actions');
   play.setAttribute('aria-label',names[game.kind]);
   const result=isAdventure
    ?(game.winner==='owner'?'目标达成':game.winner?'冒险结束':'成功 '+game.data.successes+' 次 · 已走 '+game.data.turns.length+' 步')
    :isPoker&&game.data.result?(game.data.result.cancelled?'已收桌，点数已退回':game.data.result.winners.map(seat=>game.data.players[seat].name).join('、')+' 分得彩池')
    :isDice&&game.winner?game.data.players[game.data.reveal.winner].name+' 本轮胜出':winner[game.winner]||'轮到你';
   const feedback=status(card);feedback.textContent=result;
   function move(label,fields,isDisabled=false,aria=''){
    const item=button(label,null);
    if(aria)item.setAttribute('aria-label',aria);
    item.disabled=isDisabled;
    item.onclick=async()=>{
     if(pending||item.disabled)return;
     const buttons=[...play.querySelectorAll('button')], original=buttons.map(b=>b.disabled);
     buttons.forEach(b=>{b.disabled=true});
     try{
      output.textContent='';
      if(isAdventure)feedback.textContent='主持人正在续写…';
      const next=await mutate(()=>post(route+'/'+game.id+'/move',{version:game.version,...(typeof fields==='function'?fields():fields)}));
      remember(next.game);
     }catch(error){
      feedback.textContent=result;
      output.textContent=error.message;
      if(error.status===409)void refresh().catch(()=>{});
     }finally{buttons.forEach((b,i)=>{b.disabled=original[i]})}
    };
    play.append(item);
   }
   if(game.kind==='round'&&!game.winner)for(const hand of ['石头','剪刀','布'])move(hand,{hand});
   if(game.kind==='round'&&game.winner)play.append(el('p','','你出'+game.data.owner_hand+'，对手出'+game.data.contact_hand+'。'));
   if(game.kind==='grid')game.data.board.forEach((mark,index)=>move(mark||'　',{cell:index},!!mark||!!game.winner,
    '第 '+(index+1)+' 格'+(mark?' '+mark:'')));
   if(isPoker)pokerTable(card,play,game.data,move,el,button,u);
   if(isDice){
    const state=game.data;
    const names=state.players.map(player=>player.name);
    card.append(el('p','','牌桌 · '+names.join('、')));
    const dice=state.dice.map((face,seat)=>names[seat]+'的骰子 '+face.join('、'));
    card.append(el('p','ep-native-text',dice.join('\n')));
    if(state.log.length){
     const log=el('details','ep-play-log');log.open=!game.winner;
     log.append(el('summary','','叫数记录'),...state.log.map(bid=>el('p','',names[bid.seat]+' · '+bid.quantity+' 个 '+bid.face+' 点')));
     card.append(log);
    }
    if(game.winner){
     card.append(el('p','',names[state.reveal.challenger]+'质疑，桌上共有 '+state.reveal.actual+' 个 '+state.bid.face+' 点。'));
    }else{
     const fields=el('div','ep-space-form');
     const quantity=field(fields,'个数',el('select')),face=field(fields,'点数',el('select'));
     const total=names.length*5,bid=state.bid;
     for(let i=bid?.quantity||1;i<=total;i++){
      if(i!==bid?.quantity||bid.face<6)quantity.add(new Option(String(i),String(i)));
     }
     function setFaces(){
      face.replaceChildren();
      for(let i=Number(quantity.value)===bid?.quantity?bid.face+1:1;i<=6;i++)face.add(new Option(i+' 点',String(i)));
     }
     quantity.onchange=setFaces;setFaces();
     card.append(el('p','ep-play-rules','每人五枚骰子。叫数按个数、点数递增。质疑后一起开骰，1 点按原点数计算。'),fields);
     if(quantity.options.length)move('叫数',()=>({bid_quantity:Number(quantity.value),bid_face:Number(face.value)}));
     if(bid)move('质疑上家',{challenge:true});
    }
   }
   if(isAdventure){
    const state=game.data;
    if(state.turns.length){
     const journal=el('details','ep-play-log');
     journal.append(el('summary','','前情回顾'),el('p','ep-native-text',state.opening));
     for(const turn of state.turns.slice(0,-1)){
      journal.append(el('strong','',turn.action),el('small','',' · '+rollLabel(turn)),el('p','ep-native-text',turn.story));
     }
     card.append(journal);
     const last=state.turns.at(-1);
     card.append(el('small','ep-play-roll',last.action+' · '+rollLabel(last)));
    }
    card.append(el('p','ep-native-text ep-play-story',state.story));
    const campaign=state.campaign;
    let item;
    if(campaign){
     const chapters=['抵达','深入','归途'];
     card.append(el('p','ep-play-rules',campaign.name+' · '+(chapters[campaign.chapter]||'已通关')+
      ' · 本章进度 '+campaign.step+'/2 · 疲劳 '+campaign.strain+'/5'));
     if(campaign.background)card.append(el('small','',campaign.background));
     const pack=el('div','ep-space-form');
     item=field(pack,'本次使用道具',el('select'));
     item.append(new Option('不使用道具',''));
     if(campaign.items.notebook)item.append(new Option('笔记本 × '+campaign.items.notebook+' · 检定加 3','notebook'));
     if(campaign.items.tea)item.append(new Option('随身茶 × '+campaign.items.tea+' · 减 2 点疲劳','tea'));
     if(!game.winner)card.append(pack);
    }
    if(!game.winner)state.choices.forEach((option,index)=>move(approaches[option.approach]+' · '+option.text,
     ()=>({choice:index,item:item?.value||''})));
    if(campaign&&!game.winner){
     const custom=el('div','ep-space-form');
     const free=field(custom,'自定行动',el('input'));free.maxLength=220;
     const approach=field(custom,'检定方式',el('select'));
     approach.append(...Object.entries(approaches).map(([value,name])=>new Option(name,value)));
     play.append(custom);
     move('检定自定行动',()=>{
      if(!free.value.trim())throw Error('请先填写自定行动。');
      return {action_text:free.value,approach:approach.value,item:item.value};
     });
    }
    if(game.winner){
     const save=button('保存为番外',null);
     save.onclick=guarded(save,output,()=>window.EmoiSpaces.storyFromActivity('adventure',game.id));card.append(save);
    }
   }
   card.append(play);
   if(game.winner&&!game.data.result?.cancelled)card.append(button('把战报带回 Message',()=>{
    if(!u.contacts().some(person=>person.id===game.contact_id)){output.textContent='联系人已不可用。';return}
    const score=game.kind==='round'?'我出'+game.data.owner_hand+'，你那边出'+game.data.contact_hand+'。':'';
    const recap=isAdventure?'\n'+game.topic+'\n'+game.data.story:isDice?'桌上实际有 '+game.data.reveal.actual+' 个 '+game.data.bid.face+' 点。':isPoker?'彩池 '+game.data.pot+' 点。':score+' 本局约定：'+game.topic;
    u.openContactConversation(game.contact_id,'【'+names[game.kind]+'】'+result+'。'+recap);
   }));
   table.append(card);
  }
  for(const row of games){
   if(row.id===selected)continue;
   const state=row.kind==='adventure'?(row.winner?'已结束':'进行中'):(row.data.result?.cancelled?'已收桌':winner[row.winner]||'进行中');
   history.append(button(names[row.kind]+' · '+row.contact_name+' · '+state,()=>{
    if(!pending){selected=row.id;paint()}
   }));
  }
 }
 watch(host,refresh,output);
}

function pet(host,u,{el,button,field,status}){
 const route='/emoi/workspace/play/pet';
 const panel=el('section','ep-space-card ep-pet-room');
 const content=el('div','ep-native-list');
 const output=status(panel);panel.prepend(content);host.append(panel);
 const chat=el('section','ep-space-card');chat.hidden=true;
 const transcript=el('div','ep-native-list');
 const form=el('form','ep-space-form');
 const contact=field(form,'借用联系人的模型',el('select'));contact.required=true;
 const input=field(form,'对小宠说',el('textarea'));input.required=true;input.maxLength=500;
 const send=formButton(form,'和小宠聊天',el);
 chat.append(el('h2','','小宠聊天'),transcript,form);const chatOutput=status(chat);host.append(chat);
 let nonce='',historyTicket=0;
 function contacts(){
  const selected=contact.value;
  const people=u.contacts().filter(person=>person.model_route);
  contact.replaceChildren(new Option('选择模型',''),...people.map(person=>new Option(person.name,person.id)));
  contact.value=people.some(person=>person.id===selected)?selected:people.length===1?people[0].id:'';
 }
 async function loadChat(){
  const ticket=++historyTicket;
  if(!contact.value){transcript.replaceChildren();return}
  const data=await request(route+'/chat?contact_id='+encodeURIComponent(contact.value));
  if(ticket!==historyTicket||!host.isConnected)return;
  transcript.replaceChildren();
  for(const turn of data.turns){
   const line=el('article','ep-guest-note');
   line.append(el('small','','我'),el('p','ep-native-text',turn.text));
   if(turn.reply)line.append(el('small','',animal?.name||'小宠'),el('p','ep-native-text',turn.reply));
   else line.append(el('small','',turn.status==='pending'?'回复中…':'暂未收到回复'));
   transcript.append(line);
  }
 }
 contact.onchange=()=>{nonce='';void loadChat().catch(error=>{chatOutput.textContent=error.message})};
 input.oninput=()=>{nonce=''};
 form.onsubmit=guarded(send,chatOutput,async()=>{
  nonce||=crypto.randomUUID();contact.disabled=true;input.readOnly=true;
  chatOutput.textContent='小宠正在回复…';
  try{
   const data=await post(route+'/chat',{contact_id:contact.value,text:input.value,request_id:nonce});
   input.value='';nonce='';await loadChat();
   chatOutput.textContent=data.status==='failed'?'消息已保存，小宠暂未作答。':'';
  }finally{contact.disabled=false;input.readOnly=false}
 });
 contacts();void u.refreshContacts().then(()=>{contacts();if(animal)void loadChat().catch(()=>{})}).catch(()=>{});

 let animal, pending=false;
 async function refresh(){
  usable();
  const response=await request(route);
  if(!host.isConnected||pending)return;
  animal=response.pet;paint();await loadChat();
 }
 async function update(path,data){
  pending=true;
  try{
   const {pet}=await post(path,data);
   if(host.isConnected){animal=pet;paint()}
  }finally{pending=false}
 }
 function paint(){
  chat.hidden=!animal;
  content.replaceChildren(el('div','ep-pet-mark','• ᴗ •'));
  if(animal){
   content.append(el('h2','',animal.name));
   for(const [label,key] of [['饱腹','fullness'],['整洁','cleanliness'],['亲密','affection']]){
    const item=el('div','ep-pet-meter');
    const bar=el('meter');bar.min=0;bar.max=100;bar.value=animal[key];bar.setAttribute('aria-label',label);
    item.append(el('span','',label),bar,el('small','',String(animal[key])));content.append(item);
   }
   const actions=el('div','ep-native-actions');
   for(const [label,action] of [['喂食','feed'],['收拾住处','clean'],['摸摸','pet']]){
    const care=button(label,null);
    care.onclick=guarded(care,output,async()=>{
     if(pending)return;
     try{await update(route+'/care',{version:animal.version,action})}
     catch(error){if(error.status===409)await refresh();throw error}
    });
    actions.append(care);
   }
   content.append(actions);
  }
  const form=el('form','ep-space-form');
  const name=field(form,animal?'改名':'起个名字',el('input'));name.maxLength=32;name.required=true;
  const save=formButton(form,animal?'保存名字':'领养',el);
  form.onsubmit=guarded(save,output,async()=>{
   if(!pending)await update(route+(animal?'/care':''),{version:animal?.version||1,action:animal?'rename':'adopt',name:name.value});
  });
  content.append(form);
 }
 watch(host,refresh,output);
}

function guestbook(host,u,{el,button,field,status}){
 const route='/emoi/guestbook/invites';
 const editor=el('section','ep-space-card');
 const form=el('form','ep-space-form');
 const alias=field(form,'访客称呼',el('input'));alias.required=true;alias.maxLength=60;
 const hours=field(form,'有效时间',el('select'));
 hours.append(new Option('24 小时','24'),new Option('1 小时','1'),new Option('7 天','168'));
 const ai=field(form,'接待 AI（选填）',el('select'));ai.append(new Option('仅留言',''));
 const quota=field(form,'AI 回复额度',el('input'));quota.type='number';quota.min=1;quota.max=100;quota.value=20;quota.disabled=true;
 ai.onchange=()=>{quota.disabled=!ai.value};
 function hosts(){
  const selected=ai.value, people=u.contacts().filter(person=>person.model_route);
  ai.replaceChildren(new Option('仅留言',''),...people.map(person=>new Option(person.name,person.id)));
  ai.value=people.some(person=>person.id===selected)?selected:'';
  quota.disabled=!ai.value;
 }
 hosts();void u.refreshContacts().then(hosts).catch(()=>{});
 const create=formButton(form,'生成邀请链接',el);
 editor.append(el('h2','','邀请朋友'),form);
 const linkArea=el('div','ep-native-actions');editor.append(linkArea);
 const output=status(editor);
 const list=el('section','ep-native-list'), thread=el('section','ep-space-card');thread.hidden=true;
 host.append(editor,list,thread);
 let ticket=0, replyDraft='', postNonce='';
 async function refresh(){
  usable();
  const {invites}=await request(route);
  if(!host.isConnected)return;
  list.replaceChildren();
  for(const item of invites)list.append(button(item.alias+' · '+(closed(item)?'已结束':'有效'),()=>{
   replyDraft='';postNonce='';void show(item.id).catch(error=>{output.textContent=error.message});
  }));
 }
 function closed(item){return item.closed_at||item.expires_at*1000<=Date.now()}
 function showLink(data,api){
  const link=new URL('guestbook.html',location.href);
  if(api.pathname.replace(/\/$/,'')!=='/relay')link.searchParams.set('relay',api.pathname);
  link.hash=data.secret;
  const box=el('input');box.type='text';box.readOnly=true;box.value=link.href;
  box.setAttribute('aria-label','访客邀请链接');
  const copy=button('复制邀请',async()=>{
   try{await navigator.clipboard.writeText(box.value);output.textContent='邀请链接已复制。'}
   catch{box.focus();box.select();output.textContent='请复制已选中的链接。'}
  });
  const info=el('details');info.append(el('summary','','MCP 连接信息'));
  const mcp=new URL(api.href);mcp.pathname=api.pathname.replace(/\/$/,'')+'/emoi/guestbook/mcp';mcp.search='';mcp.hash='';
  const endpoint=el('input');endpoint.value=mcp.href;endpoint.readOnly=true;field(info,'MCP 地址',endpoint);
  const secret=el('input');secret.value=data.secret;secret.readOnly=true;field(info,'Bearer 邀请码',secret);
  linkArea.replaceChildren(box,copy,info);
  output.textContent='仅这次显示邀请链接。访客页面将提示留言会保存给主人。';
 }
 form.onsubmit=guarded(create,output,async()=>{
  usable();
  const api=new URL(window.EmoiRelay.base,location.href);
  if(api.origin!==location.origin)throw Error('请从服务器上的 Émoi 页面创建访客链接。');
  const data=await post(route,{alias:alias.value,hours:Number(hours.value),ai_contact:ai.value,ai_limit:Number(quota.value)||20});
  showLink(data,api);alias.value='';
  await refresh();await show(data.id);
 });
 async function show(ident,before=null,previous=[]){
  const turn=++ticket;
  const {invite,notes,older}=await request(route+'/'+ident+(before?'?before='+before:''));
  if(turn!==ticket||!host.isConnected)return;
  thread.hidden=false;thread.replaceChildren(el('h2','',invite.alias));
  if(invite.ai_enabled)thread.append(el('small','','接待 AI · '+invite.ai_name+' · 剩余 '+invite.ai_remaining+' 次'));
  const full=notes.concat(previous);
  if(older)thread.append(button('更早的留言',()=>void show(ident,older,full).catch(error=>{output.textContent=error.message})));
  const wall=el('div','ep-native-list');
  for(const note of full){
   const bubble=el('article','ep-guest-note');
   bubble.append(el('small','',note.author==='owner'?'我':note.author==='ai'?invite.ai_name:invite.alias),el('p','ep-native-text',note.text));
   wall.append(bubble);
  }
  thread.append(wall);
  if(!closed(invite)){
   const form=el('form','ep-space-form');
   const message=field(form,'给访客留言',el('textarea'));message.maxLength=500;message.required=true;message.value=replyDraft;
   message.oninput=()=>{replyDraft=message.value;postNonce=''};
   const send=formButton(form,'发送留言',el);
   const drafting=el('div','ep-space-form');
   const whom=field(drafting,'请联系人拟回复',el('select'));
   whom.append(new Option('选择联系人',''),...u.contacts().filter(person=>person.model_route).map(person=>new Option(person.name,person.id)));
   const suggest=button('生成回复草稿',null);
   suggest.onclick=guarded(suggest,output,async()=>{
    if(!whom.value)throw Error('请先选择已绑定模型的联系人。');
    const before=message.value;
    const result=await post(route+'/'+ident+'/draft',{contact_id:whom.value});
    if(!message.isConnected||message.value!==before)return;
    message.value=result.text;replyDraft=result.text;postNonce='';
    output.textContent='草稿已填入留言框，可先编辑。';
   });
   drafting.append(suggest);
   form.onsubmit=guarded(send,output,async()=>{
    postNonce||=crypto.randomUUID();
    await post(route+'/'+ident+'/notes',{text:message.value,request_id:postNonce});
    replyDraft='';postNonce='';await show(ident);
   });
   const rotate=button('轮换访客链接',null);
   rotate.onclick=guarded(rotate,output,async()=>{
    if(!confirm('轮换后，原链接立即失效。已有留言和到期时间会保留。'))return;
    const api=new URL(window.EmoiRelay.base,location.href);
    if(api.origin!==location.origin)throw Error('请从服务器上的 Émoi 页面轮换访客链接。');
    const data=await post(route+'/'+ident+'/rotate');
    showLink(data,api);await show(ident);
   });
   thread.append(form,drafting,rotate,button('撤销邀请',async()=>{
    if(!confirm('撤销后访问链接立即失效，已有留言保留。'))return;
    try{await post(route+'/'+ident+'/close');linkArea.replaceChildren();await show(ident);await refresh()}
    catch(error){output.textContent=error.message}
   }));
  }
  const download=button('导出会客记录',null);
  download.onclick=guarded(download,output,async()=>{
   const data=await request(route+'/'+ident+'/export');
   const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
   const file=el('a');file.href=url;file.download='emoi-guestbook-'+ident.slice(0,8)+'.json';
   document.body.append(file);file.click();file.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
  });
  thread.append(button('刷新留言',()=>void show(ident).catch(error=>{output.textContent=error.message})),download);
 }
 void u.refreshContacts().catch(()=>{});
 void refresh().catch(error=>{output.textContent=error.message});
}

window.EmoiHomeSocial={titles,sections,views:{tabletop,pet,guestbook,wallet}};
})();
