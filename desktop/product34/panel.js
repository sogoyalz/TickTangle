{
 const panel=el('perf'),button=el('purge'),feedback=el('feedback');
 let pending=false;
 async function update(op='read'){
  if(pending)return;
  pending=true;
  if(op==='clear')button.disabled=true;
  try{
   const res=await fetch('performance',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op})});
   if(!res.ok)throw Error();
   const m=await res.json(),ms=x=>x===null?'—':x+' ms';
   const metrics=[
    ['Active requests',m.active],['Failed requests',m.failed],
    ['Reconstructed',m.miss],['Cache hits',m.hit],
    ['Median reconstruction',ms(m.medians.miss)],['Median cache hit',ms(m.medians.hit)],
    ['Compressed cache',(m.packed/1048576).toFixed(2)+' / 16 MiB'],['Cached pages',m.pages+' / 12'],
    ['Server peak',m.server+' MiB'],['Largest finished reader',m.reader?m.reader+' MiB':'—']];
   el('metrics').replaceChildren(...metrics.map(([label,value])=>{
    const box=document.createElement('div'),title=document.createElement('small');
    title.textContent=label;box.append(title,String(value));return box
   }));
   if(op==='clear')feedback.textContent='Cache cleared';
   else if(feedback.dataset.error)feedback.textContent='';
   delete feedback.dataset.error;
  }catch{feedback.dataset.error='1';feedback.textContent='Update failed. Check the local launcher.'}
  finally{pending=false;button.disabled=false}
 }
 button.onclick=async()=>{if(pending){feedback.textContent='Refresh in progress. Try again.';return}await update('clear')};
 const poll=()=>{if(panel.open&&!document.hidden)update()};
 panel.ontoggle=poll;document.addEventListener('visibilitychange',poll);setInterval(poll,3000);
}
