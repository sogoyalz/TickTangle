{
 const day=el('session'),ticker=el('ticker'),clock=el('clockEntry'),go=el('jump'),problem=el('problem');
 let revision=0;
 const hint=el('notice').textContent;
 function changed(){
  revision++;problem.textContent='';
  el('notice').textContent=day.value==='17'?'December 17 uses amended counts. The original failed check remains separate.':hint;
 }
 for(const field of [day,ticker,clock]){
  field.oninput=changed;
  field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();go.click()}};
 }
 go.onclick=async()=>{
  const symbol=ticker.value.trim().toUpperCase(),minute=clock.valueAsNumber/60000-570,version=revision;
  if(!/^[A-Z0-9][A-Z0-9.=^+/$#*-]{0,7}$/.test(symbol)){problem.textContent='Enter one ticker, for example TSLA.';ticker.focus();return}
  if(!clock.validity.valid||!Number.isInteger(minute)||minute<0||minute>=390){problem.textContent='Choose a minute from 09:30 through 15:59 ET.';clock.focus();return}
  go.disabled=true;problem.textContent='Checking instrument…';
  try{
   const res=await fetch('lookup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({day:day.value,symbol})});
   if(!res.ok)throw Error();
   const info=await res.json();
   if(version!==revision)return;
   if(!info.total){problem.textContent='No updates for that ticker on this date.'+(info.matches.length?' Try '+info.matches.slice(0,4).join(', ')+'.':'');return}
   location.href='replay.html?'+new URLSearchParams({day:day.value,symbol,minute,load:1});
  }catch{if(version===revision)problem.textContent='Could not verify the ticker. Check the launcher and retry.'}
  finally{go.disabled=false}
 };
}
