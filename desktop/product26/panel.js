{
 const dates=INDEX_DATES;
 const params=new URLSearchParams(location.search);
 const options=$('ixDay'),ticker=$('ixName'),clock=$('ixTime'),duration=$('ixLength');
 let request=null,lookup=null,continuation=null;
 const seconds=()=>clock.value.split(':').reduce((v,x,i)=>v+Number(x)*[3600,60,1][i],0);
 const setClock=n=>clock.value=time(n*SEC);
 const chosen=()=>ticker.value.trim().toUpperCase();
 for(const day of dates)options.add(new Option(day+' Dec'+(day==='17'?' *':''),day));
 options.value=dates.includes(params.get('day'))?params.get('day'):dates[0];
 ticker.value=(params.get('symbol')||'AAPL').slice(0,8).toUpperCase();
 const mi=Number(params.get('minute')||1);
 setClock(Number.isInteger(mi)&&mi>=0&&mi<390?34200+mi*60:34260);
 for(const o of duration.options){o.value=o.textContent;o.textContent+=' s'}
 function status(message,bad=false){
   $('ixStatus').dataset.error=String(bad);
   $('ixStatus').textContent=message;
 }
 function cancel(){
   if(request){request.abort();request=null;status('Canceled. Previous session retained.')}
   $('ixStop').hidden=true;
   $('ixLoad').disabled=false;
 }
 function describe(){
   const w=data.window;
   $('ixContinue').hidden=continuation?.id!==data;
   $('ixActive').textContent=w?.date?'Loaded · '+w.date+' · '+w.symbols.join(', ')+' · '+time(w.begin,3)+' – '+time(w.last,9)+' ET · '+num(events.length)+' messages'+(events.length===30000?' · Message limit reached':'')+(w.date.endsWith('-17')?' · Amended':''):'';
 }
 async function api(path,body,signal){
   const res=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal,cache:'no-store',redirect:'error'});
   const reply=await res.json();
   if(!res.ok)throw Error(reply.error||'Window request failed');
   reply.cached=res.headers.get("X-Replay-Cache")==="hit";
   return reply;
 }
 function update(){
   $('ixAmended').hidden=options.value!=='17';
   const n=seconds();
   $('ixEarlier').disabled=!clock.value||n<=34200;
   $('ixLater').disabled=!clock.value||n+Number(duration.value)>=57600;
   $('ixBack').href='index.html?'+new URLSearchParams({day:options.value,symbol:chosen(),minute:Math.floor((n-34200)/60)});
 }
 async function suggest(){
   lookup?.abort();
   const ctl=lookup=new AbortController();
   $('ixPeak').disabled=true;
   $('ixActivity').textContent='';
   try{
     const answer=await api('lookup',{day:options.value,symbol:chosen()},ctl.signal);
     if(ctl!==lookup)return;
     $('ixNames').replaceChildren(...answer.matches.map(s=>new Option(s,s)));
     $('ixActivity').textContent=answer.total==null?'Select a listed symbol':num(answer.total)+' updates during regular hours';
     if(answer.total){
       $('ixPeak').disabled=false;
       $('ixPeak').onclick=()=>{clearContinuation();cancel();setClock(34200+60*answer.peak);duration.value='60';update()};
     }
   }catch(e){if(ctl===lookup)$('ixActivity').textContent='Local directory unavailable'}
 }
 async function replay(after=0){
   if(!$('ixForm').reportValidity())return;
   cancel();pause();
   const day=options.value,first=chosen();
   const names=[first,...$('ixOthers').value.toUpperCase().split(',').map(s=>s.trim()).filter(Boolean)];
   const begin=seconds(),length=Number(duration.value);
   const ctl=request=new AbortController();
   $('ixStop').hidden=false;
   $('ixLoad').disabled=true;
   status('Restoring resting orders and checking the selected messages…');
   try{
     const ticket=await api('window',{day,symbols:names,begin,length,after},ctl.signal);
     if(request!==ctl)return;
     if(ticket.day!==day||JSON.stringify(ticket.symbols)!==JSON.stringify(names))throw Error('Selection mismatch');
     const clip=ticket.clip;
     if(clip.begin<begin*SEC||clip.end>Math.min(57600,begin+length)*SEC||clip.ordinals.length>30000||clip.raw.length>4*TT.maxBytes/3)throw Error('Range mismatch');
     const bytes=Uint8Array.from(atob(clip.raw),c=>c.charCodeAt(0));
     const result=TT.decodeWindow(bytes,clip);
     if(result.symbols.length!==names.length||!names.every(s=>result.checkpoint.has(s)))throw Error('Instrument mismatch');
     Object.assign(result.window,{date:'2025-12-'+day,last:result.events.at(-1).t,symbols:names});
     load(bytes,'Dec '+day+' · '+time(clip.begin),null,result);
     symbol=first;
     $('instrument').value=symbol;
     go('replay');
     seek(events[0].t,1);
     continuation=events.length===30000?{id:data,ordinal:events.at(-1).sourceOrdinal}:null;
     describe();
     status('Verified · '+num(result.jobs.length)+' displayed updates · '+num(clip.initial.reduce((n,s)=>n+s.orders.length,0))+' initial orders · '+(ticket.cached?'Local memory cache':ticket.ms+' ms local extraction'));
   }catch(e){if(request===ctl)status(e.message+'. Previous session retained.',true)}
   finally{if(request===ctl)request=null;if(!request)cancel()}
 }
 $('ixForm').onsubmit=e=>{e.preventDefault();replay()};
 function clearContinuation(){continuation=null;$('ixContinue').hidden=true}
 $('ixContinue').onclick=()=>{if(continuation?.id===data)replay(continuation.ordinal)};
 $('ixForm').oninput=e=>{clearContinuation();cancel();update();if([ticker,options].includes(e.target))suggest()};
 $('ixStop').onclick=cancel;
 for(const [id,dir] of [['ixEarlier',-1],['ixLater',1]]){
   $(id).onclick=()=>{clearContinuation();setClock(Math.max(34200,seconds()+dir*Number(duration.value)));update();replay()};
 }
 $('session').addEventListener('click',cancel);
 $('import').addEventListener('click',cancel);
 window.addEventListener('hashchange',cancel);
 document.querySelector('nav').addEventListener('click',cancel);
 new MutationObserver(()=>{if(continuation?.id!==data)clearContinuation();describe()}).observe($('sessionName'),{childList:true});
 update();suggest();describe();
 if(params.get('load')==='1')replay();
}
