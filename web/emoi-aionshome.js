/* Historical records are copied into the normal Émoi workspace on request. */
(() => {
'use strict';
const base='/emoi/aionshome';
const kinds={journal:['journal','日记'],reading:['book','书籍正文'],memo:['memo','私密备忘']};
function mount(parent, page){
 const source=kinds[page];
 if(!source||!parent||!window.EmoiRelay?.enabled||parent.querySelector('[data-emoi-collect]'))return;
 const button=document.createElement('button');
 button.type='button';
 button.className='soft-button';
 button.dataset.emoiCollect=source[0];
 button.textContent='导入旧'+source[1];
 parent.append(button);
 button.onclick=async()=>{
  button.disabled=true;
  try{
   const result=await window.EmoiRelay.json(base+'/collect/'+source[0],'POST',{});
   await window.EmoiApp.loadWorkspaceRecords();
   window.dispatchEvent(new CustomEvent('emoi-notice',{detail:
    '已导入 '+(result.imported[source[0]]||0)+' 条，已有 '+result.duplicates+' 条，略过 '+result.skipped+' 条。'}));
  }catch(error){window.dispatchEvent(new CustomEvent('emoi-notice',{detail:error.message}))}
  finally{button.disabled=false}
 };
}
async function openImport(){
 const dialog=document.querySelector('#aionsImportDialog');
 if(!dialog.open)dialog.showModal();
 const notice=dialog.querySelector('[data-aions-notice]');
 const input=dialog.querySelector('input');
 const report=dialog.querySelector('[data-aions-report]');
 input.onchange=async()=>{
  const file=input.files[0];if(!file)return;
  report.textContent='';
  if(file.size>8*1024*1024){report.textContent='请选择 8 MB 以内的 AionsHome 资料包。';input.value='';return}
  input.disabled=true;
  try{
   const result=await window.EmoiRelay.request(base+'/import',{method:'POST',body:file});
   const labels={book:'书籍',journal:'日记',memo:'备忘'};
   const copied=Object.entries(result.imported).map(([key,count])=>labels[key]+' '+count+' 条').join('、')||'0 条';
   report.textContent='已导入 '+copied+'，略过重复 '+result.duplicates+' 条。';
   await window.EmoiApp?.loadWorkspaceRecords();
  }catch(error){report.textContent=error.message}
  finally{input.disabled=false;input.value=''}
 };
 input.disabled=!window.EmoiRelay?.enabled;
 notice.textContent=input.disabled?'请先连接私人服务器。':'';
}
document.querySelectorAll('[data-aions-import]').forEach(node=>node.onclick=()=>void openImport());
window.EmoiAionsHome={mount,openImport};
})();
