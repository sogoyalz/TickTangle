async function workspace(body){
 const res=await fetch('workspace',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store'});
 const data=await res.json();
 if(!res.ok)throw Error(data.error||'Could not access local storage');
 return data;
}
async function restoreView(kind){
 const id=Number(new URLSearchParams(location.search).get('view'));
 if(!id)return;
 const item=(await workspace({op:'list'})).items.find(i=>i.id===id&&i.value.kind===kind);
 if(!item)throw Error('Saved view no longer available');
 return item.value;
}
function saveBar(get){
 const msg=document.getElementById('wsMessage');
 document.getElementById('wsSave').onclick=async()=>{
  try{
   const value=get();
   if(!value)throw Error('Load a historical view first');
   const name=prompt('Name this view (up to 64 characters)');
   if(name===null)return;
   await workspace({op:'save',value,name});
   msg.textContent='Saved locally';
  }catch(e){msg.textContent=e.message}
 };
}
function rememberWorkspace(value){
 workspace({op:'record',value}).catch(e=>document.getElementById('wsMessage').textContent=e.message);
}
function wsError(e){document.getElementById('wsMessage').textContent=e.message}
