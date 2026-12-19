const el=id=>document.getElementById(id);
let data;
async function refresh(body={op:'list'}){
 try{data=await workspace(body);el('msg').textContent='';draw()}
 catch(e){el('msg').textContent=e.message;if(data)draw()}
}
function draw(){
 el('remember').checked=data.enabled;
 for(const id of ['saved','history'])el(id).replaceChildren();
 for(const item of data.items){
  const v=item.value,area=el(item.name?'saved':'history');
  const detail=v.kind==='placement'?'Placement · '+(v.search||'All symbols'):v.kind+' · '+v.symbols.join(' / ')+' · Dec '+v.days.join(' / ')+' · '+new Date(v.start*1000).toISOString().slice(11,19)+' ET · '+v.length+' s';
  if(item.name&&!(item.name+' '+detail).toLowerCase().includes(el('find').value.toLowerCase()))continue;
  const row=document.createElement('article'),link=document.createElement('a'),note=document.createElement('small');
  link.href=v.kind+'.html?view='+item.id;
  link.textContent=item.name||detail;
  note.textContent=(item.name?detail+' · ':'')+new Date(item.created*1000).toLocaleString();
  link.append(note);row.append(link);
  function button(label,action){const b=document.createElement('button');b.textContent=label;b.onclick=action;row.append(b)}
  if(item.name)button('Rename',()=>{const name=prompt('New name',item.name);if(name&&name!==item.name)refresh({op:'rename',id:item.id,name})});
  button('Remove',()=>{if(confirm('Remove this view?'))refresh({op:'delete',id:item.id})});
  area.append(row);
 }
 if(!el('saved').children.length)el('saved').textContent=el('find').value?'No matches':'Use Save view in replay, comparison or placement review.';
 if(!el('history').children.length)el('history').textContent='No recent sessions';
}
el('find').oninput=()=>{if(data)draw()};
el('remember').onchange=e=>refresh({op:'history',on:e.target.checked});
el('clear').onclick=()=>{if(confirm('Clear recent sessions only?'))refresh({op:'clear'})};
refresh();
