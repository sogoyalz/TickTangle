;(()=>{
const $=id=>document.getElementById(id),ns=1e9;
const fmt=t=>new Date(Math.floor(t/ns)*1000).toISOString().slice(11,19)+'.'+String(t%ns).padStart(9,'0');
const price=n=>n==null?'—':(n/10000).toFixed(4);
const number=n=>n.toLocaleString('en-US');
const signed=n=>n==null?'—':(n>0?'+':'')+n.toFixed(2);
let pair,begin,end,times,now,frame,request,view;
async function api(name,data,signal){
 const r=await fetch(name,{method:'POST',body:JSON.stringify(data),headers:{'Content-Type':'application/json'},signal,cache:'no-store'});
 const answer=await r.json();
 if(!r.ok)throw Error(answer.error||'Local request failed');
 return answer;
}
function selection(k){return {day:$('day'+k).value,symbol:$('sym'+k).value.trim().toUpperCase()}}
for(const k of ['A','B']){
 const day=$('day'+k);
 for(const d of ['08','09','10','11','12','16','17','18'])day.add(new Option(d+' Dec'+(d==='17'?' *':''),d));
 day.value='12';
 let lookup;
 async function suggest(){
  lookup?.abort();lookup=new AbortController();
  try{
   const data=await api('lookup',selection(k),lookup.signal);
   $('list'+k).replaceChildren(...data.matches.map(s=>new Option(s,s)));
  }catch{}
 }
 day.onchange=$('sym'+k).oninput=suggest;
}
async function side(spec,start,length,signal){
 const {symbol,day}=spec;
 const reply=await api('window',{day,symbols:[symbol],begin:start,length},signal);
 const c=reply.clip;
 if(reply.day!==day||c.begin<start*ns||c.end>Math.min(57600,start+length)*ns||c.ordinals.length>30000||c.raw.length>4*TT.maxBytes/3)throw Error('Window mismatch');
 const data=TT.decodeWindow(Uint8Array.from(atob(c.raw),x=>x.charCodeAt(0)),c);
 if(data.symbols.length!==1||data.symbols[0]!==symbol)throw Error('Instrument mismatch');
 const events=data.events;
 const capped=events.length===30000;
 return {symbol,day,events,book:TT.cursor(data),begin:c.begin,end:capped?events.at(-1).t-1:c.end-1,capped};
}
function pause(){cancelAnimationFrame(frame);frame=0;$('play').textContent='Play'}
function stop(){
 if(request){request.abort();request=null;$('status').textContent='Canceled. Previous comparison retained.'}
 $('cancel').hidden=true;$('load').disabled=false;
}
$('cancel').onclick=stop;
$('pair').oninput=()=>{stop();pause();$('status').textContent='Select Compare to apply changes. Loaded books retain their original labels.'};
$('pair').onsubmit=async e=>{
 e.preventDefault();stop();pause();
 const [h,m,s=0]=$('time').value.split(':').map(Number),start=h*3600+m*60+s,length=+$('length').value;
 const a=selection('A'),b=selection('B');
 if(a.day===b.day&&a.symbol===b.symbol){$('status').textContent='Choose different symbols or dates.';return}
 const ctl=request=new AbortController();
 $('load').disabled=true;$('cancel').hidden=false;$('status').textContent='Reconstructing and verifying both order books…';
 try{
  const loaded=await Promise.all([a,b].map(v=>side(v,start,length,ctl.signal)));
  if(request!==ctl)return;
  const lo=Math.max(...loaded.map(v=>v.begin)),hi=Math.min(...loaded.map(v=>v.end));
  if(hi<=lo)throw Error('No complete common interval. Try a shorter window');
  const ticks=[...new Set(loaded.flatMap(x=>x.events.map(e=>e.t)).filter(t=>t>=lo&&t<=hi))].sort((a,b)=>a-b);
  pair=loaded;begin=lo;end=hi;times=ticks;
  $('workspace').hidden=false;
  $('range').textContent=fmt(begin)+' – '+fmt(end)+' ET'+(loaded.some(x=>x.capped)?' · Limited to complete timestamps before the 30,000-message cutoff':'');
  $('warning').textContent=loaded.some(x=>x.day==='17')?'December 17 · Amended replay only. Two pre-open tier corrections.':'';
  $('status').textContent='Both books verified · '+number(times.length)+' distinct message times';
  render(begin);
 }catch(err){if(request===ctl)$('status').textContent=err.message+' Previous comparison retained.'}
 finally{if(request===ctl){ctl.abort();request=null;stop()}}
};
function upper(arr,time,read){
 let l=0,r=arr.length;
 while(l<r){const m=(l+r)>>1;if(read(arr[m])<=time)l=m+1;else r=m}
 return l;
}
function snapshot(x,t){
 const n=upper(x.events,t,e=>e.t);
 x.book.seek(n);
 const depth=x.book.depth(x.symbol),b=depth.bids.slice(0,10),a=depth.asks.slice(0,10);
 const sum=arr=>arr.reduce((s,r)=>s+r[1],0),buy=sum(b),sell=sum(a);
 const bid=b[0]?.[0],ask=a[0]?.[0];
 return {...x,n,b,a,buy,sell,spread:ask>bid&&bid>0?20000*(ask-bid)/(ask+bid):null,imb:buy+sell?100*(buy-sell)/(buy+sell):null};
}
function render(t){
 now=Math.min(end,Math.max(begin,t));view=pair.map(x=>snapshot(x,now));
 const max=Math.max(1,...view.flatMap(x=>x.b.concat(x.a).map(r=>r[1])));
 $('clock').textContent=fmt(now)+' ET';
 $('seek').value=Math.round((now-begin)*100000/(end-begin));
 $('seek').setAttribute('aria-valuetext',fmt(now));
 $('prev').disabled=now===begin;$('next').disabled=now===end;
 const qty=(r,bid)=>r?'<td style="background:linear-gradient(to '+(bid?'left,#206454':'right,#73394b')+' '+100*r[1]/max+'%,transparent 0)">'+number(r[1])+'</td>':'<td>—</td>';
 view.forEach((x,i)=>{
  const key=i?'B':'A';
  const last=x.events[x.n-1];
  const body=Array.from({length:10},(_,j)=>'<tr>'+qty(x.b[j],true)+'<td>'+price(x.b[j]?.[0])+'</td><td>'+price(x.a[j]?.[0])+'</td>'+qty(x.a[j],false)+'</tr>').join('');
  $('book'+key).innerHTML='<div class="row"><h2></h2><small>'+number(x.n)+' messages</small></div><p>Spread <strong>'+signed(x.spread)+'</strong> bp · Imbalance <strong>'+signed(x.imb)+'</strong>%</p><table><thead><tr><th>Bid qty</th><th>Bid $</th><th>Ask $</th><th>Ask qty</th></tr></thead><tbody>'+body+'</tbody></table><p>'+number(x.buy)+' bid shares · '+number(x.sell)+' ask shares</p><small>'+(last?'Last message '+fmt(last.t)+' · #'+last.sourceOrdinal:'Resting book at window start')+'</small>';
  $('book'+key).querySelector('h2').textContent=key+' · '+x.symbol+' · '+x.day+' Dec';
 });
 const delta=k=>view.some(x=>x[k]==null)?'—':signed(view[1][k]-view[0][k]);
 $('diff').textContent='B minus A · Spread '+delta('spread')+' bp · Imbalance '+delta('imb')+' percentage points';
}
$('prev').onclick=()=>{pause();render(times[upper(times,now-1,x=>x)-1]??begin)};
$('next').onclick=()=>{pause();render(times[upper(times,now,x=>x)]??end)};
$('start').onclick=()=>{pause();render(begin)};
$('seek').oninput=e=>{pause();render(begin+Math.round((end-begin)*e.target.value/100000))};
$('swap').onclick=()=>{
 pause();pair.reverse();
 for(const p of ['day','sym']){const a=$(p+'A'),b=$(p+'B');[a.value,b.value]=[b.value,a.value]}
 render(now);
};
$('play').onclick=()=>{
 if(frame)return pause();
 if(now===end)render(begin);
 $('play').textContent='Pause';
 let last=performance.now();
 function tick(t){
  if(t-last>=50){render(now+Math.round((t-last)*1e6*parseFloat($('speed').value)));last=t}
  if(now===end)return pause();
  frame=requestAnimationFrame(tick);
 }
 frame=requestAnimationFrame(tick);
};
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause()});
$('save').onclick=()=>{
 pause();
 const lines=['side,date,status,symbol,time_et,source_ordinal,level,bid_ticks,bid_shares,ask_ticks,ask_shares'];
 view.forEach((x,i)=>{for(let j=0;j<10;j++)lines.push([i?'B':'A','2025-12-'+x.day,x.day==='17'?'amended':'regular',x.symbol,fmt(now),x.events[x.n-1]?.sourceOrdinal,j+1,x.b[j]?.[0],x.b[j]?.[1],x.a[j]?.[0],x.a[j]?.[1]].join(','))});
 const a=document.createElement('a');a.download='depth-'+now+'.csv';a.href=URL.createObjectURL(new Blob([lines.join('\n')+'\n'],{type:'text/csv'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
};
})();
