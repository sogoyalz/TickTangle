'use strict';
(() => {
const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const paths={
  dashboard:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  queue:'M3 5h7v4H3zM13 5h8v4h-8zM3 15h12v4H3zM18 15h3v4h-3z',
  nodes:'M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4m-6 4v-4h12v4',
  folder:'M3 6h7l2 3h9v11H3zM5 12h14',
  cpu:'M6 6h12v12H6zM9 9h6v6H9zM9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4',
  study:'M3 4h18v16H3zM3 9h18M8 13h2m3 0h4m-9 3h2m3 0h4',
  chart:'M3 3v18h18 M6 14l4-5 4 3 7-8',
  list:'M8 5h13M8 12h13M8 19h13M3 5h.2M3 12h.2M3 19h.2',
  pulse:'M2 12h5l3-9 4 18 3-9h5',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2c-2 1-2 2-2 3M12 17h.01',
  layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  down:'M6 9l6 6 6-6',upload:'M12 15V3M7 8l5-5 5 5M4 14v5q0 2 2 2h12q2 0 2-2v-5',
  download:'M12 3v12M7 10l5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  reset:'M3 4v6h6M3 10a9 9 0 1 1 2 8',
  play:'M7 4L20 12 7 20Z',pause:'M6 5h3v14H6zM15 5h3v14h-3z',
  next:'M6 6l9 6-9 6ZM18 6v12',prev:'M18 6l-9 6 9 6ZM6 6v12',
  candles:'M6 2v5m0 10v5M3 7h6v10H3zM17 2v3m0 8v9M14 5h6v8h-6z',
  expand:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  collapse:'M9 4v5H4m11-5v5h5M9 20v-5H4m11 5v-5h5',
  filter:'M3 6h18M6 12h12M9 18h6',right:'M4 12h16m-6-6 6 6-6 6',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',close:'M5 5l14 14M5 19 19 5',
};
function icon(key) {
  const filled=['play','pause','next','prev'].includes(key);
  const bars=['both','bids','asks'].includes(key);
  const body=bars?[3,8,13,18].map((y,i)=>'<path stroke="'+(key==='asks'||(key==='both'&&i<2)?'#ff7187':'#3cd5aa')+'" stroke-width="2.7" d="M4 '+y+'h'+[15,10,15,12][i]+'"/>').join(''):'<path d="'+paths[key]+'"/>';
  return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="'+(filled?'currentColor':'none')+'" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round">'+body+'</svg>';
}
all('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
const esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const num=n=>n.toLocaleString('en-US');
const money=n=>n==null?'—':(n/10000).toFixed(n%100?4:2);
const pad=(n,d=2)=>String(n).padStart(d,'0');
const colors={up:'#35d4aa',down:'#ff6981',sub:'#9199ac',purple:'#a28bff'};
const outcomes={isolation_recoverable:'Recoverable',intrinsic:'Intrinsic',on_time:'On time',censored:'Censored'};
const SEC=1e9;
function time(t,digits=0) {
  const n=Math.floor(t/SEC);
  return pad(Math.floor(n/3600))+':'+pad(Math.floor(n/60)%60)+':'+pad(n%60)+(digits?'.'+pad(Math.floor(t%SEC),9).slice(0,digits):'');
}
function at(t,stream=events) {
  let low=0,high=stream.length;
  while (low<high) {
    const mid=(low+high)>>1;
    if (stream[mid].t<=t) low=mid+1;
    else high=mid;
  }
  return low;
}
function setText(id,value){$(id).textContent=value}
function press(selector,attr,value) {
  all(selector).forEach(b=>b.setAttribute('aria-pressed',b.dataset[attr]===String(value)));
}
let data,events,book,charts,sim,symbol,sessionID,start,end,now,pos,route;
let frame=0,lastTime=0,seconds=1,view='both',trades=false,line=false,mouse=null,feedPage=0,simPage=0;
let feedRows=[],scoreRows=[],comparisonCost=0;
const pageSize=16;
function setRoute() {
  const pages={dashboard:'Session dashboard',visibility:'Quote visibility',rivals:'Rival combinations',feed:'Feed inspector',simulation:'Simulation',interference:'Interference profiler',placement:'Worker placement',calendar:'Placement calendar',native:'Native replay',study:'Paired study',warsaw:'Warsaw replay',boundary:'Queue timeline',hardware:'Hardware review',portfolio:'Project handoff',replay:'Market replay'};
  if(market) pages.market='Market day';
  route=Object.hasOwn(pages,location.hash.slice(1))?location.hash.slice(1):'replay';
  pause();
  if($('chartPanel').classList.contains('full')) expand();
  all('.page').forEach(p=>p.hidden=p.id!==route);
  all('nav a').forEach(a=>{
    if (a.dataset.tab===(route==='boundary'?'hardware':route==='calendar'?'placement':route==='visibility'?'simulation':route==='rivals'?'interference':route)) a.setAttribute('aria-current','page');
    else a.removeAttribute('aria-current');
  });
  if(market) market.update(route, data.window);
  const reviewing=['market','boundary','visibility','rivals','calendar','native','study','warsaw','hardware','portfolio'].includes(route);
  $('transport').hidden=!['feed','replay'].includes(route);
  updateLoop();
  document.querySelector('.tools').hidden=reviewing;
  $('sourceLabel').hidden=reviewing;
  if(reviewing) $('notice').hidden=true;
  setText('title',pages[route]);
  document.title='TickTangle · '+pages[route];
  if (route==='dashboard') dashboard.open(data,sim);
  if (route==='feed') filterFeed(true);
  if (route==='simulation') showScores();
  if(route==='calendar') calendar.open();
  if(route==='visibility') visibility.open();
  lab.open(route);
  evidence.open(route);
  render();
  window.scrollTo(0,0);
}
function go(name) {
  if (route!==name) history.pushState(null,'','#'+name);
  setRoute();
}
all('nav a,.brand[href="#replay"]').forEach(a=>a.onclick=e=>{e.preventDefault();go(a.hash.slice(1))});
window.onpopstate=setRoute;
function load(raw,name,id,result=TT.decode(raw)) {
  pause();
  // Prepare the full next replay before replacing any active controls.
  const first=result.events[0].t,last=result.events.at(-1).t;
  const target=result.window?result.events[Math.floor(result.events.length/2)].t:
    id?Math.min(last,first+100*SEC):last;
  const nextPos=at(target,result.events),nextBook=TT.cursor(result);
  nextBook.seek(nextPos);
  const nextCharts=TT.chartCursor(result.events),nextSim=TT.simulate(result,2,300);
  // Discard the previous session, including hidden grids and filtered records.
  feedRows=[];scoreRows=[];
  for(const id of ['recent','ledger','scores','content','ladder','stats','ohlc','price','change','counter','now']) $(id).replaceChildren();
  for(const id of ['chart','activity']) $(id).width=0;
  bookmarks.length=0;
  loop=null;
  dashboard.reset();
  data=result; events=data.events; sessionID=id;
  // Only the paired demo has a home link. Never serialize imported state.
  const home=document.querySelector('.brand[aria-label="TickTangle home"]');
  if(home) home.href=['open','burst','calm'].includes(id)?'index.html?sample='+id:'index.html';
  lab.reset(data,id,name);
  start=first;end=last;now=target;pos=nextPos;
  book=nextBook;charts=nextCharts;sim=nextSim;
  $('workers').value='2'; $('cost').value='300';
  setText('sessionName',name);
  setText('sourceLabel',result.window?'Historical clip':id?'Synthetic':'Local file');
  $('notice').hidden=true;
  for (const key of ['instrument','filterSymbol','feedSymbol','simSymbol']) {
    const control=$(key);
    control.replaceChildren();
    if(key!=='instrument') control.add(new Option('All symbols',''));
    for(const s of data.symbols) control.add(new Option(s,s));
  }
  $('kind').replaceChildren(new Option('All messages',''),new Option('Printable trades','trades'));
  for(const type of new Set(events.map(e=>e.type))) $('kind').add(new Option(type+' · '+TT.layouts[type][1],type));
  $('outcome').value=''; $('query').value='';
  symbol=data.jobs[0].symbol;
  $('instrument').value=symbol;
  feedPage=simPage=comparisonCost=0;
  $('compare').replaceChildren();
  mouse=null;
  setRoute();
}
function sample(row) {
  load(Uint8Array.from(atob(row.data),c=>c.charCodeAt(0)),row.name,row.id);
}
let loop=null;
function updateLoop(){
  $('loopBar').hidden=!loop||$('transport').hidden;
  if(loop) setText('editLoop','Loop #'+num(loop.first)+' – #'+num(loop.last));
}
function seek(t,n=at(t)) {
  if(loop&&(n<loop.first||n>loop.last)){loop=null;updateLoop()}
  now=t; pos=n; book.seek(n);
  if(route==='feed') alignFeed();
  render();
}
function step(dir) {
  pause();
  let n=pos+dir;
  if(loop) n=n<loop.first?loop.last:n>loop.last?loop.first:n;
  else n=Math.min(events.length,Math.max(1,n));
  seek(events[n-1].t,n);
}
function playLabel(playing) {
  const label=playing?'Pause':'Play';
  $('play').innerHTML=icon(label.toLowerCase());
  $('play').setAttribute('aria-label',label);
  $('play').title=label+' (space)';
}
function pause() {
  cancelAnimationFrame(frame);frame=0;
  playLabel(false);
}
function toggle() {
  if (frame) return pause();
  if (!loop&&pos===events.length) seek(start,1);
  playLabel(true);
  lastTime=performance.now();
  function tick(t) {
    // Review one message per frame at most, including ties and both endpoints.
    if(loop){
      if(t-lastTime>=250/parseFloat($('speed').value)){
        lastTime=t;
        const n=pos===loop.last?loop.first:pos+1;
        seek(events[n-1].t,n);
      }
    } else if (t-lastTime>=40) {
      const target=Math.min(end,now+Math.round((t-lastTime)*1e6*parseFloat($('speed').value)));
      lastTime=t;
      seek(target);
      if(pos===events.length) return pause();
    }
    frame=requestAnimationFrame(tick);
  }
  frame=requestAnimationFrame(tick);
}
$('play').onclick=toggle;
$('prev').onclick=()=>step(-1);
$('next').onclick=()=>step(1);
$('reset').onclick=()=>{pause();const n=loop?.first??1;seek(events[n-1].t,n)};
$('seek').oninput=e=>{pause();seek(start+Math.round((end-start)*(e.target.value/100000)))};
$('instrument').onchange=e=>{symbol=e.target.value;render()};
$('interval').onclick=e=>{
  if(!e.target.dataset.sec) return;
  seconds=Number(e.target.dataset.sec);
  press('#interval button','sec',seconds);
  drawPrice();
};
$('style').onclick=()=>{
  line=!line;
  $('style').innerHTML=icon(line?'chart':'candles');
  $('style').setAttribute('aria-label',line?'Show candlestick chart':'Show line chart');
  drawPrice();
};
function expand(){
  const full=$('chartPanel').classList.toggle('full');
  $('expand').innerHTML=icon(full?'collapse':'expand');
  $('expand').setAttribute('aria-label',full?'Restore chart':'Expand chart');
  drawPrice();
}
$('expand').onclick=expand;
all('[data-view]').forEach(b=>b.onclick=()=>{
  view=b.dataset.view;
  press('[data-view]','view',view);
  render();
});
document.addEventListener('keydown',e=>{
  if($('modal').open || e.altKey || e.ctrlKey || e.metaKey) return;
  if(e.key==='Escape' && $('chartPanel').classList.contains('full')) return expand();
  if(!['feed','replay'].includes(route)||['INPUT','SELECT'].includes(e.target.tagName)) return;
  if(e.key.toLowerCase()==='l'){e.preventDefault();openLoop();return}
  if(e.key.toLowerCase()==='g'){e.preventDefault();openNavigator();return}
  if(e.key===' '&&e.target.tagName==='BUTTON') return;
  if(e.key===' '||e.key==='ArrowRight'||e.key==='ArrowLeft') {
    e.preventDefault();
    if(e.key===' ') toggle();
    else step(e.key==='ArrowRight'?1:-1);
  }
});
document.addEventListener('visibilitychange',()=>{if(document.hidden) pause()});
function canvas(id) {
  const c=$(id),w=c.clientWidth,h=c.clientHeight,dpr=window.devicePixelRatio||1;
  if(c.width!==Math.round(w*dpr)||c.height!==Math.round(h*dpr)) {
    c.width=Math.round(w*dpr);c.height=Math.round(h*dpr);
  }
  const ctx=c.getContext('2d');
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,w,h);
  return {ctx,w,h};
}
function activity() {
  const {ctx,w,h}=canvas('activity');
  const elapsed=end===start?1:(now-start)/(end-start);
  const x=Math.min(w-4,Math.max(4,w*elapsed));
  const count=Math.max(1,Math.floor(w/4));
  const {bins,peak}=charts.activity(count);
  for(let i=0;i<count;i++) {
    const y=3+Math.round((h-8)*Math.sqrt(bins[i]/peak));
    ctx.fillStyle=i*w/count<x?'#9278fa':'#3c4153';
    ctx.fillRect(Math.floor(i*w/count),Math.floor((h-y)/2),2,y);
  }
  if(loop){
    const offset=n=>w*(events[n-1].t-start)/Math.max(1,end-start);
    const left=Math.min(w-3,offset(loop.first));
    ctx.fillStyle=colors.up;
    ctx.fillRect(left,h-3,Math.max(3,offset(loop.last)-left),3);
  }
  ctx.fillStyle='#c5baff';
  ctx.beginPath();ctx.roundRect(x-2.5,0,5,h,2.5);ctx.fill();
  const labels=end-start<SEC*4?2:5;
  $('ticks').innerHTML=Array.from({length:labels},(_,i)=>'<span>'+time(start+Math.round((end-start)*i/(labels-1)),labels===2?3:0)+'</span>').join('');
  $('seek').value=elapsed*100000;
  $('seek').setAttribute('aria-valuetext',time(now,9));
}
function candles(){
  return charts.candles(pos,symbol,SEC*seconds);
}
function drawPrice(series=candles()) {
  const {ctx,w,h}=canvas('chart');
  const final=series.at(-1), origin=series[0]?.o;
  $('empty').hidden=!!final;
  if(!final) {
    setText('empty','No printable trades yet for '+symbol);
    setText('price','—');setText('change','');setText('ohlc','');
    return;
  }
  const delta=final.c-origin, gain=delta>=0;
  setText('price','$'+money(final.c));
  $('change').className=gain?'up':'down';
  setText('change',(gain?'+':'−')+money(Math.abs(delta))+(origin?' ('+(gain?'+':'−')+Math.abs(delta/origin*100).toFixed(2)+'%)':''));
  const arr=series.slice(-Math.max(12,Math.floor((w-64)/5.7)));
  const precision=arr.some(c=>[c.o,c.h,c.l,c.c].some(p=>p%100))?4:2;
  const format=x=>(x/10000).toFixed(precision);
  const right=w-(precision===4?85:66),left=7,base=h-28,top=15,bottom=Math.round(base*.77);
  const hi=Math.max(...arr.map(c=>c.h)),lo=Math.min(...arr.map(c=>c.l));
  const gap=Math.max(hi-lo,precision===4?5:500);
  const approximate=gap/5,power=10**Math.floor(Math.log10(approximate));
  const tick=[1,2,2.5,5,10].find(n=>n*power>=approximate)*power;
  const min=(hi+lo)/2-gap*.59,max=(hi+lo)/2+gap*.59;
  const width=(right-left-10)/arr.length;
  const x=i=>left+(i+.5)*width;
  const y=p=>top+(max-p)/(max-min)*(bottom-top);
  const maxV=Math.max(...arr.map(c=>c.v),1);
  function rule(x0,y0,x1,y1,color,dashed=false) {
    ctx.beginPath();ctx.setLineDash(dashed?[4,4]:[]);ctx.strokeStyle=color;
    ctx.moveTo(Math.floor(x0)+.5,Math.floor(y0)+.5);ctx.lineTo(Math.floor(x1)+.5,Math.floor(y1)+.5);ctx.stroke();
  }
  function label(text,x,y,bg,fg,width) {
    ctx.fillStyle=bg;ctx.beginPath();ctx.roundRect(x,y-10,width,21,3);ctx.fill();
    ctx.textAlign='center';ctx.fillStyle=fg;ctx.fillText(text,x+width/2,y+1);
  }
  ctx.font='11px SFMono-Regular, Menlo, monospace';ctx.textBaseline='middle';ctx.textAlign='left';
  for(let v=Math.ceil(min/tick)*tick;v<=max;v+=tick){
    rule(left,y(v),right,y(v),'#232733');
    ctx.fillStyle=colors.sub;ctx.fillText(format(v),right+11,y(v));
  }
  const spacing=Math.max(1,Math.ceil(83/width));
  const stride=[1,2,5,10,15,20,30,60,120].find(v=>v>=spacing)||spacing;
  ctx.textAlign='center';
  arr.forEach((c,i)=>{
    if((i+series.length-arr.length)%stride!==0 || x(i)>right-28) return;
    rule(x(i),top-7,x(i),base,'#212531');
    ctx.fillStyle=colors.sub;ctx.fillText(time(c.t),Math.max(x(i),30),base+16);
  });
  const body=Math.min(23,Math.max(2,Math.floor(width*.7)));
  arr.forEach((c,i)=>{
    const color=c.c>=c.o?colors.up:colors.down;
    const px=Math.floor(x(i))-Math.floor(body/2);
    if(!line) {
      rule(x(i),y(c.h),x(i),y(c.l),color);
      ctx.fillStyle=color;
      ctx.fillRect(px,Math.round(y(Math.max(c.o,c.c))),body,Math.max(1.5,Math.round(Math.abs(y(c.o)-y(c.c)))));
    }
    const vol=Math.ceil(c.v/maxV*(base-bottom-7));
    ctx.fillStyle=color+'72';ctx.fillRect(px,base-vol,body,vol);
  });
  if(line) {
    ctx.setLineDash([]);ctx.beginPath();
    arr.forEach((c,i)=>ctx.lineTo(x(i),y(c.c)));
    ctx.strokeStyle=colors.purple;ctx.lineWidth=2;ctx.stroke();ctx.lineWidth=1;
    ctx.lineTo(x(arr.length-1),bottom);ctx.lineTo(x(0),bottom);ctx.closePath();
    const gradient=ctx.createLinearGradient(0,0,0,bottom);
    gradient.addColorStop(0,'#9877ff40');gradient.addColorStop(1,'#9877ff02');
    ctx.fillStyle=gradient;ctx.fill();
  }
  const tone=final.c>=final.o?colors.up:colors.down;
  rule(left,y(final.c),right,y(final.c),tone+'ab',true);
  label(format(final.c),right+3,y(final.c),tone,'#0d1a20',w-right-4);
  let active=final;
  if(mouse&&mouse.x>left&&mouse.x<right&&mouse.y<base) {
    const index=Math.max(0,Math.min(arr.length-1,Math.floor((mouse.x-left)/width)));
    active=arr[index];
    rule(x(index),0,x(index),base,'#8f94a5',true);
    rule(left,mouse.y,right,mouse.y,'#8f94a5',true);
    label(time(active.t),Math.min(right-72,Math.max(0,x(index)-36)),base+14,'#44495c','#fff',72);
    if(mouse.y<bottom) label(format(max-(mouse.y-top)*(max-min)/(bottom-top)),right+3,Math.max(mouse.y,11),'#44495c','#fff',w-right-4);
  }
  $('ohlc').innerHTML=['o','h','l','c','v'].map(k=>'<span>'+(k==='v'?'Vol':k.toUpperCase())+'<b class="'+(active.c>=active.o?'up':'down')+'">'+(k==='v'?num(active.v):money(active[k]))+'</b></span>').join('');
  $('chart').setAttribute('aria-label',symbol+' · '+seconds+' second '+(line?'close price':'candlestick')+' chart. Last $'+money(final.c)+', volume '+num(final.v)+'.');
}
$('chart').onpointermove=e=>{mouse={x:e.offsetX,y:e.offsetY};drawPrice()};
$('chart').onpointerleave=()=>{mouse=null;drawPrice()};
function ladder(series){
  const depth=book.depth(symbol),limit=view==='both'?8:16;
  function totals(rows) {
    let n=0;
    return rows.slice(0,limit).map(([price,qty])=>({price,qty,total:n+=qty}));
  }
  const asks=totals(depth.asks),bids=totals(depth.bids);
  const max=Math.max(1,asks.at(-1)?.total||0,bids.at(-1)?.total||0);
  function levels(rows,isAsk){
    const output=rows.map(r=>'<div tabindex="0" role="button" title="Inspect live orders" data-price="'+r.price+'" data-side="'+(isAsk?'S':'B')+'" class="level '+(isAsk?'ask':'bid')+'" style="--depth:'+100*r.total/max+'%"><span class="'+(isAsk?'down':'up')+'">'+money(r.price)+'</span><span>'+num(r.qty)+'</span><span>'+num(r.total)+'</span></div>');
    while(output.length<limit) output.push('<div class="level" style="--depth:0%"></div>');
    return (isAsk?output.reverse():output).join('');
  }
  const last=series.at(-1)?.c,prev=series.at(-2)?.c??last,gain=last>=prev;
  const spread=asks.length&&bids.length?'$'+money(asks[0].price-bids[0].price):'—';
  const middle='<div class="mid"><strong class="'+(gain?'up':'down')+'">'+(last==null?'No trade':money(last)+(gain?' ↑':' ↓'))+'</strong><span>Spread <b>'+spread+'</b></span></div>';
  $('ladder').innerHTML=(view==='bids'?'':levels(asks,true))+middle+(view==='asks'?'':levels(bids,false));
}
$('ladder').onclick=event=>{
  const row=event.target.closest('[data-price]');
  if (!row) return;
  const {side,price}=row.dataset;
  const orders=book.orders(symbol).filter(order=>order.side===side&&order.price===Number(price));
  const total=orders.reduce((sum,order)=>sum+order.qty,0);
  modal(symbol+' · '+(side==='B'?'Bid':'Ask')+' $'+money(Number(price)),
    '<p>'+num(total)+' shares across '+num(orders.length)+' live order'+(orders.length===1?'':'s')+
    ' at ordinal '+num(events[pos-1].sourceOrdinal??pos)+'. Select an ID to trace its messages.</p><div class="orders">'+orders.map(order=>
      '<button data-order="'+order.id+'"><span>#'+order.id+'</span><span>'+num(order.qty)+' shares</span></button>').join('')+'</div>');
  $('content').querySelector('.orders').onclick=e=>{
    const item=e.target.closest('[data-order]');
    if(!item) return;
    $('query').value='#'+item.dataset.order;
    $('feedSymbol').value=symbol;
    $('kind').value='';
    hide();go('feed');
  };
};
$('ladder').onkeydown=e=>{
  if(e.key!=='Enter'&&e.key!==' ') return;
  // Space otherwise starts playback.
  e.preventDefault();e.stopPropagation();
  e.target.click();
};
function render(){
  if(!['feed','replay'].includes(route)) return;
  setText('now',time(now,3));
  setText('counter',num(pos)+' / '+num(events.length)+' events');
  $('prev').disabled=!loop&&pos<=1;
  $('next').disabled=!loop&&pos===events.length;
  activity();
  if(route==='feed') return renderFeed();
  const series=candles();
  drawPrice(series);
  ladder(series);
  recent();
}
window.addEventListener('resize',()=>render());
function table(headers,rows,reason='No matching messages') {
  return '<table><thead><tr>'+headers.map(h=>'<th class="'+(h[0]==='_'?'num':'')+'">'+h.replace(/^_/,'')+'</th>').join('')+'</tr></thead><tbody>'+
    (rows.join('')||'<tr><td colspan="'+headers.length+'" class="nothing">'+reason+'</td></tr>')+'</tbody></table>';
}
function eventRow(e,feed=false){
  const group='AF'.includes(e.type)?'a':'ECQP'.includes(e.type)?'e':'XD'.includes(e.type)?'x':'U'===e.type?'u':'';
  const side=e.side==='B'?'<span class="up">Buy</span>':e.side==='S'?'<span class="down">Sell</span>':'—';
  return '<tr tabindex="0" data-i="'+e.i+'" class="'+(feed&&e.i===pos?'current':'')+'"><td>'+num(e.sourceOrdinal??e.i)+'</td><td>'+time(e.t,feed?9:6)+'</td>'+
    '<td class="symbol">'+esc(e.symbol||'—')+'</td><td class="type"><em class="'+group+'">'+e.type+'</em>'+TT.layouts[e.type][1]+'</td>'+
    '<td class="symbol">'+side+'</td><td class="num">'+money(e.price)+'</td><td class="num">'+(e.qty?num(e.qty):'—')+'</td>'+
    '<td class="num">'+(e.order||'—')+'</td>'+(feed?'<td class="num">'+e.length+'</td>':'')+'</tr>';
}
const eventHeader=['Seq.','Timestamp (ET)','Symbol','Event','Side','_Price (USD)','_Size','_Order ID'];
function recent(){
  const filter=$('filterSymbol').value,rows=[];
  for(let i=pos-1;i>=0&&rows.length<10;i--) {
    const e=events[i];
    if((!filter||e.symbol===filter)&&(!trades||e.trade!=null)) rows.push(eventRow(e));
  }
  $('recent').innerHTML=table(eventHeader,rows,'No matching events at this point in the replay');
}
$('filterSymbol').onchange=recent;
for(const key of ['messages','trades']) $(key).onclick=()=>{
  trades=key==='trades';
  $('messages').setAttribute('aria-pressed',!trades);
  $('trades').setAttribute('aria-pressed',trades);
  recent();
};
$('inspectAll').onclick=()=>{
  $('feedSymbol').value=$('filterSymbol').value;
  $('kind').value=trades?'trades':'';$('query').value='';
  go('feed');
};
function pager(el,page,total,change) {
  const pages=Math.max(1,Math.ceil(total/pageSize));
  el.innerHTML='<span>'+num(total?page*pageSize+1:0)+'–'+num(Math.min(total,(page+1)*pageSize))+' of '+num(total)+'</span><div class="row"><button '+(page?'':'disabled')+'>Previous</button><span>'+num(page+1)+' / '+num(pages)+'</span><button '+(page===pages-1?'disabled':'')+'>Next</button></div>';
  const buttons=el.querySelectorAll('button');
  buttons[0].onclick=()=>change(page-1);
  buttons[1].onclick=()=>change(page+1);
}
function filterFeed(follow=false) {
  const q=$('query').value.trim(), ticker=$('feedSymbol').value,type=$('kind').value;
  feedRows=events.filter(e=>(!ticker||ticker===e.symbol)&&(!type||type===e.type||(type==='trades'&&e.trade!=null))&&
    (!q||(q[0]!=='#'&&String(e.sourceOrdinal??e.i)===q)||e.order===q.replace(/^#/,'')||e.newOrder===q.replace(/^#/,'')));
  feedPage=0;
  if(follow) alignFeed();
  renderFeed();
}
function alignFeed(){
  let low=0,high=feedRows.length;
  while(low<high){
    const mid=(low+high)>>1;
    if(feedRows[mid].i<=pos) low=mid+1;
    else high=mid;
  }
  feedPage=Math.floor(Math.max(0,low-1)/pageSize);
}
function renderFeed(){
  setText('count',num(feedRows.length));
  $('ledger').innerHTML=table([...eventHeader,'_Bytes'],feedRows.slice(feedPage*pageSize,(feedPage+1)*pageSize).map(e=>eventRow(e,true)));
  pager($('feedPager'),feedPage,feedRows.length,n=>{pause();feedPage=n;renderFeed()});
}
for(const id of ['feedSymbol','kind','query']) $(id).oninput=()=>{pause();filterFeed()};
function compareWorkers() {
  if (comparisonCost!==sim.cost) {
    comparisonCost=sim.cost;
    setText('comparisonCost',num(sim.cost)+' ns per update · Select a row to apply');
    $('compare').innerHTML=[1,2,4,8].map(workers=>{
      const run=workers===sim.workers?sim:TT.simulate(data,workers,sim.cost);
      let missed=0,recoverable=0,eligible=0;
      for (const q of run.scores) {
        if(!q.next) continue;
        eligible++;
        if(q.outcome!=='on_time') missed++;
        if(q.outcome==='isolation_recoverable') recoverable++;
      }
      const fraction=eligible?100/eligible:0;
      return '<button data-workers="'+workers+'"><strong>'+workers+' worker'+(workers===1?'':'s')+
        '</strong><div class="bar"><span style="--color:var(--up);--width:'+(eligible-missed)*fraction+
        '%"></span><span style="--color:var(--accent);--width:'+recoverable*fraction+
        '%"></span><span style="--color:var(--down);--width:'+(missed-recoverable)*fraction+
        '%"></span></div><span>'+num(missed)+' late</span><span>'+num(recoverable)+' recoverable</span></button>';
    }).join('');
  }
  press('[data-workers]','workers',sim.workers);
}
$('compare').onclick=event=>{
  const row=event.target.closest('[data-workers]');
  if(!row) return;
  $('cost').value=sim.cost;
  $('workers').value=row.dataset.workers;
  $('run').click();
};
function showScores(){
  compareWorkers();
  const {workers,cost,scores}=sim;
  const counts={on_time:0,intrinsic:0,isolation_recoverable:0,censored:0};
  for(const s of scores) counts[s.outcome]++;
  const eligible=scores.length-counts.censored;
  const percent=n=>eligible?(n/eligible*100).toFixed(1)+'% of eligible':'No eligible quotes';
  function metric(title,n,detail,total,color){
    return '<div class="panel metric">'+title+'<strong>'+num(n)+'</strong><small>'+detail+'</small><div class="bar"><span style="--color:'+color+';--width:'+(total?100*n/total:0)+'%"></span></div></div>';
  }
  $('stats').innerHTML=metric('Eligible quotes',eligible,num(counts.censored)+' censored',scores.length,'#7c9ff8')+
    metric('On time',counts.on_time,percent(counts.on_time),eligible,colors.up)+
    metric('Recoverable',counts.isolation_recoverable,eligible?(counts.isolation_recoverable*10000/eligible).toFixed(1)+' per 10,000':'No eligible quotes',eligible,colors.purple)+
    metric('Intrinsic',counts.intrinsic,percent(counts.intrinsic),eligible,colors.down);
  const sym=$('simSymbol').value,outcome=$('outcome').value;
  scoreRows=scores.filter(s=>(!sym||sym===s.event.symbol)&&(!outcome||s.outcome===outcome));
  $('simulation').querySelector('p').textContent=(data.window?'Filtered clip · ':'Full session · ')+workers+' worker'+(workers===1?'':'s')+' · '+num(cost)+' ns per update · Locate modulo workers';
  simPage=0;renderScores();
}
function renderScores(){
  const ns=n=>'<td class="num">'+num(n)+'</td>';
  $('scores').innerHTML=table(['Seq.','Symbol','Worker','_Lifetime (ns)','_Shared (ns)','_Isolated (ns)','_Added (ns)','Outcome'],
    scoreRows.slice(simPage*pageSize,(simPage+1)*pageSize).map(s=>'<tr tabindex="0" data-q="'+s.event.i+'"><td>'+num(s.event.i)+'</td><td class="symbol">'+esc(s.event.symbol)+'</td><td>W'+s.worker+'</td>'+
      (s.next?ns(s.next.t-s.event.t):'<td class="num">—</td>')+ns(s.finish-s.event.t)+ns(s.own-s.event.t)+ns(s.delay)+
      '<td><span class="badge '+s.outcome+'">'+outcomes[s.outcome]+'</span></td></tr>'),'No matching quote versions');
  pager($('simPager'),simPage,scoreRows.length,n=>{simPage=n;renderScores()});
}
$('simSymbol').onchange=$('outcome').onchange=showScores;
$('run').onclick=()=>{
  if(!$('cost').reportValidity()) return;
  lab.resetTrace();
  sim=TT.simulate(data,Number($('workers').value),Number($('cost').value));
  showScores();
};
$('cost').onkeydown=e=>{if(e.key==='Enter') $('run').click()};
function modal(title,body) {
  pause();setText('modalTitle',title);$('content').innerHTML=body;
  if(!$('modal').open) $('modal').showModal();
  $('modal').scrollTop=0;
}
function hide(){ $('modal').close() }
$('modal').onclose=()=>{if(!$('modal').open) $('content').replaceChildren()};
$('close').onclick=hide;
$('modal').onclick=e=>{
  if(e.target!==$('modal')) return;
  const r=e.target.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom) hide();
};
// Keep positions in memory only. A timestamp alone cannot disambiguate tied messages.
const bookmarks=[];
$('navigateReplay').onclick=openNavigator;
$('editLoop').onclick=openLoop;
$('clearLoop').onclick=()=>{pause();loop=null;updateLoop();render()};
function openLoop(){
  const first=loop?.first??Math.max(1,Math.min(pos,events.length-1));
  const last=loop?.last??Math.min(events.length,first+19);
  const choices=bookmarks.map(b=>`<option value="${b.pos}">#${num(b.pos)} · ${esc(b.symbol)} · ${time(b.now,9)}</option>`).join('');
  const field=(id,label,n)=>`<label for="${id}">${label} message</label>
    <div class="position-line"><input class="search" id="${id}" inputmode="numeric" value="${n}">
    <button type="button" data-current="${id}">Use current</button></div>
    ${choices?`<select aria-label="${label} bookmark" data-pick="${id}"><option value="">Choose bookmark…</option>${choices}</select>`:''}`;
  modal('Loop messages',`<form id="loopForm">
    <p>Review each message in order, including both endpoints. At 1×, playback advances four messages a second regardless of recorded time.</p>
    ${field('loopFirst','First',first)}${field('loopLast','Last',last)}
    <p id="loopError" role="alert"></p>
    <button class="primary" type="submit">Start loop</button></form>`);
  all('[data-current]').forEach(b=>b.onclick=()=>{$(b.dataset.current).value=pos});
  all('[data-pick]').forEach(s=>s.onchange=()=>{if(s.value)$(s.dataset.pick).value=s.value;s.value=''});
  $('loopForm').onsubmit=e=>{
    e.preventDefault();
    const values=['loopFirst','loopLast'].map(id=>$(id).value.trim());
    const [first,last]=values.map(Number);
    if(!values.every(v=>/^[1-9]\d*$/.test(v))||first>=last||last>events.length){
      setText('loopError','Enter two increasing message numbers from 1 to '+num(events.length)+'.');
      return;
    }
    hide();
    loop={first,last};
    updateLoop();
    seek(events[first-1].t,first);
    toggle();
  };
  $('loopFirst').focus();
}
function openNavigator(){
  modal('Go to replay position',`
    <form id="positionForm">
      <label for="positionInput">Message number or session time</label>
      <div class="position-line"><input id="positionInput" class="search" autocomplete="off"
        aria-describedby="positionHint positionError" value="${pos}"><button type="submit">Go</button></div>
      <p id="positionHint">1–${num(events.length)} or HH:MM:SS with up to 9 decimal places.
        Time selects the last message at or before that instant.</p>
      <p id="positionError" role="alert"></p>
    </form>
    <button id="configureLoop">Loop messages… (L)</button>
    <h3>Current position</h3>
    <p>${esc(symbol)} · #${num(pos)} · ${time(now,9)}</p>
    <button id="pinPosition" class="primary"></button>
    <h3>Bookmarks <span id="pinCount"></span></h3>
    <p>Cleared when you change sessions or reload.</p>
    <div id="pins"></div>`);
  $('configureLoop').onclick=openLoop;
  const input=$('positionInput');
  input.focus();
  input.select();
  $('positionForm').onsubmit=e=>{
    e.preventDefault();
    const value=input.value.trim();
    if(/^#?[1-9]\d*$/.test(value)){
      const n=Number(value.replace('#',''));
      if(n<=events.length){hide();seek(events[n-1].t,n);return}
    }
    const match=/^([01]\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\.(\d{1,9}))?$/.exec(value);
    if(match){
      const [,h,m,s,f='']=match;
      const t=(3600*h+60*m+Number(s))*SEC+Number(f.padEnd(9,'0'));
      if(t>=start&&t<=end){hide();seek(t);return}
    }
    setText('positionError',`Use a message from 1 to ${events.length} or a time from ${time(start,9)} to ${time(end,9)}.`);
    input.focus();
  };
  function refresh(){
    const saved=bookmarks.some(b=>b.pos===pos&&b.now===now&&b.symbol===symbol);
    const pin=$('pinPosition');
    pin.disabled=saved||bookmarks.length>=12;
    pin.textContent=saved?'Position saved':pin.disabled?'Remove a bookmark to save another':'Save this position';
    setText('pinCount',bookmarks.length+' / 12');
    $('pins').replaceChildren();
    for(const b of bookmarks){
      const row=document.createElement('div'),restore=document.createElement('button'),remove=document.createElement('button');
      restore.textContent=b.symbol+' · #'+num(b.pos)+' · '+time(b.now,9);
      restore.onclick=()=>{
        hide();
        symbol=b.symbol;
        $('instrument').value=symbol;
        seek(b.now,b.pos);
      };
      remove.textContent='×';
      remove.setAttribute('aria-label','Remove '+restore.textContent);
      remove.onclick=()=>{bookmarks.splice(bookmarks.indexOf(b),1);refresh();input.focus()};
      row.append(restore,remove);
      $('pins').append(row);
    }
  }
  $('pinPosition').onclick=()=>{bookmarks.unshift({now,pos,symbol});refresh();$('pins').querySelector('button').focus()};
  refresh();
}
function details(fields) {
  return '<dl>'+Object.entries(fields).filter(([,v])=>v!=null).map(([k,v])=>'<dt>'+k+'</dt><dd>'+esc(v)+'</dd>').join('')+'</dl>';
}
function jump(e) {
  hide();
  if(e.symbol) {symbol=e.symbol;$('instrument').value=symbol}
  if(loop&&(e.i<loop.first||e.i>loop.last)) loop=null;
  pos=e.i;now=e.t;book.seek(pos);
  go('replay');
}
function inspect(e) {
  const bytes=data.raw.slice(e.offset,e.offset+2+e.length);
  const clock=(route==='interference'?lab.activeRun():sim).timing.get(e.i);
  const info=details({'Source ordinal':num(e.sourceOrdinal??e.i),'Exchange time':time(e.t,9),'Event':e.detail,
    Symbol:e.symbol,'Stock locate':e.loc,'Tracking number':e.tracking,'Order ID':e.order,'New ID':e.newOrder,
    Side:e.side==='B'?'Buy':e.side==='S'?'Sell':null,Size:e.qty,Price:e.price!=null?'$'+money(e.price):null,
    'Remaining shares':e.job?(e.after?.qty??0):null,'Best bid after':e.bid!=null?money(e.bid):null,
    'Best ask after':e.ask!=null?money(e.ask):null,'Shared wait':clock?num(clock.start-e.t)+' ns':null});
  const hex=[...bytes].map(n=>n.toString(16).padStart(2,'0')).join(' ');
  modal(e.type+' · '+TT.layouts[e.type][1],info+'<h3>Wire bytes</h3><p>Offset '+num(e.offset)+' · 2-byte length + '+e.length+'-byte body</p><pre>'+hex+'</pre><button class="primary" id="jump">Replay to this message</button>');
  $('jump').onclick=()=>jump(e);
}
function explain(s) {
  const e=s.event;
  const period=TT.busyPeriod(data,sim,s);
  const summary={on_time:'The shared worker finished before the next price change.',
    isolation_recoverable:'The shared worker missed the deadline. With this symbol alone, the same update would finish in time.',
    intrinsic:'Even a worker dedicated to this symbol missed the deadline.',
    censored:'This episode ended without an observable next price change.'};
  const l=s.next?s.next.t-e.t:0;
  const max=Math.max(l,s.finish-e.t);
  const bar=(label,n,color)=>'<p>'+label+' · '+num(n)+' ns</p><div class="bar"><span style="--color:'+color+';--width:'+(n*100/max)+'%"></span></div>';
  const roles={completed_before_arrival:'Done',in_service:'In service',queued_ahead:'Queued'};
  const last=period.ahead.slice(-40);
  const queue=last.length?'<h3>Worker '+s.worker+' at arrival</h3><p>'+
    (period.ahead.length>last.length?'Last 40 of '+num(period.ahead.length)+' updates. ':'')+
    'Remaining service adds up to '+num(s.start-e.t)+' ns across the full queue. Select a message for details.</p>'+
    '<div class="orders queue">'+last.map(a=>'<button data-prior="'+a.e.i+'"><span>#'+a.e.i+' '+esc(a.e.symbol)+'</span><span>'+roles[a.role]+' · '+num(a.remaining)+' ns</span></button>').join('')+'</div>':
    '<p>The worker was idle when this message arrived.</p>';
  const remove=period.rivals.size?'<h3>Remove one competing symbol</h3><label class="choice"><select id="rival" aria-label="Rival symbol"></select><i>'+icon('down')+'</i></label><p id="impact"></p>':'';
  modal(e.symbol+' · '+outcomes[s.outcome],'<p>'+summary[s.outcome]+'</p>'+details({'Barrier ordinal':num(e.sourceOrdinal??e.i),'Barrier time':time(e.t,9),'Next price change':s.next?time(s.next.t,9):undefined,'Censor reason':s.reason,
    'Bid / ask':money(s.bid)+' / '+money(s.ask),'Added delay':num(s.delay)+' ns','Service cost':num(sim.cost)+' ns'})+
    bar('Shared latency',s.finish-e.t,colors.purple)+bar('Isolated latency',s.own-e.t,colors.up)+(l?bar('Lifetime',l,'#b5bdd5'):'')+
    '<p>Latency includes queue wait and processing. Finishing exactly at the deadline counts as late.</p>'+queue+remove+'<button class="primary" id="jump">Replay to this quote</button>');
  if(s.next){
    $('jump').insertAdjacentHTML('beforebegin','<button id="profileQuote">Open interference profiler</button>');
    $('profileQuote').onclick=()=>{hide();lab.focus(sim,'Locate modulo',s.event.i)};
  }
  if (period.rivals.size) {
    const select=$('rival');
    for(const [loc,name] of period.rivals) select.add(new Option(name,String(loc)));
    select.onchange=()=>{
      const {finish,advance,rescued}=period.without(Number(select.value));
      const outcome=!s.next?'No observed deadline.':rescued?'This rescues the quote.':
        finish<s.next.t?'The quote stays on time.':'The quote still expires.';
      const effect=advance?'Latency drops by '+num(advance)+' ns to ':'Latency stays at ';
      setText('impact',effect+num(finish-e.t)+' ns. '+outcome+' Individual effects may overlap.');
    };
    select.onchange();
  }
  all('[data-prior]').forEach(b=>b.onclick=()=>inspect(events[Number(b.dataset.prior)-1]));
  $('jump').onclick=()=>jump(e);
}
for (const id of ['ledger','recent','scores']){
  $(id).onclick=e=>{
    const row=e.target.closest('tr');
    if(row?.dataset.i) inspect(events[row.dataset.i-1]);
    if(row?.dataset.q) explain(sim.scores.find(s=>s.event.i===Number(row.dataset.q)));
  };
  $(id).onkeydown=e=>{if(e.key==='Enter') e.target.click()};
}
$('help').onclick=()=>modal('Workspace guide',
  '<h3>Explore the dashboard</h3><p>Choose book updates or a miss type. The busiest interval is selected first. Use the left and right arrows on the bars to change intervals. Replay opens the first matching message. Select a quote outcome to inspect its simulation rows. Max added delay is the largest shared finish minus isolated finish across all updates for that instrument. Save summary downloads full-session JSON, including symbols and timings, regardless of search filters.</p>'+
  '<h3>Replay a session</h3><p>Select a sample or import a local file. Press G to jump by message number or time and save temporary bookmarks. Press Space to play or pause and use ← or → to move one message at a time. The purple timeline shows event density. Drag it to seek. The samples open partway through the session.</p>'+
  '<h3>Read the chart and book</h3><p>Bars group reported trades by exchange time. Volume counts executed shares from E, printable C and P messages, without later trade corrections. The change is relative to the first print. Depth shows up to eight aggregated price levels per side. Total accumulates shares from the best price outward.</p>'+
  '<h3>Inspect the feed</h3><p>Select a row to see its ITCH bytes and jump to the book immediately after that message. The inspector covers the full session. Select a price level in the book to inspect live orders and follow an ID into the feed. Some administrative messages have header details only.</p>'+
  '<h3>Quote visibility</h3><p>Under Simulation, choose Compare quote rules to test tied arrivals, size changes and censored observations on generated books. Select a group to inspect its jobs and follow each rule to its next deadline.</p>'+
  '<h3>Compare queue delays</h3><p>Simulation scores the complete session. Each displayed update runs in source order on its assigned worker and in a separate queue for its own symbol. Select a quote to compare both latencies with its lifetime. If other symbols shared its busy period, remove one to replay the same arrivals without its work. Censored quotes have no observed successor. All timings are modeled.</p>'+
  '<h3>Interference</h3><p>Compare shared and isolated finishes against a quote deadline. The optional timing band flags either finish within the chosen distance of the deadline. Select rivals to remove their jobs together, keeping all other arrivals fixed.</p>'+
  '<h3>Rival combinations</h3><p>Open the FIFO editor to change a generated arrival, service cost or deadline. Compare all removals starts from the current quote. Choose a removal set to see how the schedule changes. Fixed service costs and arrival order are preserved.</p>'+
  '<h3>Placement</h3><p>Choose a separate training session. Freeze all seven assignments before comparing on the current replay. Select a method to inspect its outcomes and assignments. Try paired bursts for an example constructed with overlapping traffic.</p>'+
  '<h3>Multi-day placement</h3><p>Open Placement and select Multi-day. Try the five generated sessions or select 2–8 authorized local files together. Check dates and sort them before freezing. Use Edit setup to change the training split. Run all dates compares the later sessions with the same training maps. Save results and Verify export work on the complete calendar.</p>'+
  '<h3>Latency by percentile</h3><p>Try p99 bursts opens a generated calendar with enough quotes to inspect p99. Choose a bar to replay the exact message at that rank. Compare timings works on the selected placements. Each date is ranked separately.</p>'+
  '<h3>Sensitivity checks</h3><p>Choose Try three periods to insert two long idle gaps into generated sessions. Run sensitivity checks compares CPU placement with stable hash at seven costs and three worker counts. Expand Daily counts and choose a date to trace that setting. Save checks and Verify checks use the same calendar.</p>'+
  '<h3>Warsaw</h3><p>Compare three frozen placements on generated clocks. Select a bar for the daily deadlines. Switch to one worker to check that all placements agree. The incomplete calendars withhold estimates for duplicate or empty days. Save replay keeps the whole comparison. Verify replay rebuilds it locally.</p>'+
  '<h3>Privacy</h3><p>This viewer runs locally. Files remain in memory until you switch sessions or close the page. Only export data you have permission to retain.</p>');
$('session').onclick=()=>{
  modal('Choose a synthetic session',TICK_SAMPLES.map(row=>'<button class="option '+(sessionID===row.id?'selected':'')+'" data-id="'+row.id+'"><b>'+esc(row.name)+'</b><p>'+esc(row.description)+'</p></button>').join(''));
  all('[data-id]').forEach(b=>b.onclick=()=>{hide();sample(TICK_SAMPLES.find(r=>r.id===b.dataset.id))});
};
$('import').onclick=()=>{
  modal('Import a local session','<p>Choose an authorized, length-prefixed ITCH 5.0 file or a gzip archive. Include the full session from start to end of messages, with market open and close.</p><h3>Viewer limits</h3><p>Up to 3 MiB compressed and decompressed, 50,000 messages and 1,024 symbols. Use the native tools for larger sessions.</p><p>Your file stays in this browser. The current session will be replaced only after validation.</p><button class="primary" id="choose">Choose file</button>');
  $('choose').onclick=()=>$('file').click();
};
async function readFile(file,signal) {
  if(!file.size) throw Error('Empty file. Choose a nonempty ITCH session.');
  if(file.size>TT.maxBytes) throw Error('File exceeds 3 MiB.');
  const head=new Uint8Array(await file.slice(0,2).arrayBuffer());
  signal?.throwIfAborted();
  if(head[0]===31&&head[1]===139) return TT.inflate(file,TT.maxBytes,signal);
  return new Uint8Array(await file.arrayBuffer());
}
let importing;
$('file').onchange=async e=>{
  const file=e.target.files[0];
  e.target.value='';
  if(!file) return;
  const button=$('choose');
  if(!button || !$('modal').open) return;
  importing?.abort();
  const request=importing=new AbortController();
  const cancel=()=>request.abort();
  $('modal').addEventListener('close',cancel,{once:true});
  button.disabled=true;
  button.textContent='Checking file…';
  try{
    const raw=await readFile(file,request.signal);
    request.signal.throwIfAborted();
    if(!$('modal').open||button!==$('choose')) return;
    load(raw,file.name,null);
    hide();
  }catch(err){
    if(request.signal.aborted||button!==$('choose')||!$('modal').open) return;
    hide();setText('notice','Import failed. '+err.message+' The previous session is still open.');
    $('notice').hidden=false;
  }finally{
    $('modal').removeEventListener('close',cancel);
    if(importing===request){importing=null;button.disabled=false;button.textContent='Choose file'}
  }
};
function download(name,bytes,type) {
  const url=URL.createObjectURL(new Blob([bytes],{type}));
  const a=document.createElement('a');a.href=url;a.download='ticktangle-'+name;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),10000);
}
$('export').onclick=()=>{
  modal('Export current session','<button id="saveData" class="option"><b>ITCH session · .bin</b><p>All '+num(events.length)+' original framed messages, uncompressed.</p></button><button id="saveScores" class="option"><b>Simulation results · .json</b><p>Complete modeled timings and quote outcomes at '+sim.workers+' workers and '+num(sim.cost)+' ns per job.</p></button><button id="saveDepth" class="option"><b>Book snapshot · .csv</b><p>All visible price levels for '+esc(symbol)+' at ordinal '+num(events[pos-1].sourceOrdinal??pos)+'.</p></button>');
  $('saveData').hidden=!!data.window;
  $('saveData').onclick=()=>{download('session.bin',data.raw,'application/octet-stream');hide()};
  $('saveScores').onclick=async()=>{
    const input=data.raw,exported=sim,source=sessionID,clip=data.window;
    hide();
    const sha=globalThis.crypto?.subtle?[...new Uint8Array(await crypto.subtle.digest('SHA-256',input))].map(b=>b.toString(16).padStart(2,'0')).join(''):null;
    download('simulation.json',JSON.stringify({schema:clip?'viewer-window-v1':'viewer-v1',window:clip,mode:'fixed_service_fifo',sample:source,source_sha256:sha,
      worker_rule:'locate_modulo',workers:exported.workers,cost_ns:exported.cost,jobs:[...exported.timing],quotes:exported.scores}),'application/json');
  };
  $('saveDepth').onclick=()=>{
    const d=book.depth(symbol),rows=['ordinal,time_ns,side,price_ticks,shares'];
    for(const side of ['bids','asks']) for(const [price,q] of d[side]) rows.push([events[pos-1].sourceOrdinal??pos,events[pos-1].t,side,price,q].join(','));
    download('book-'+symbol.replace(/[^A-Za-z0-9.-]/g,'_')+'.csv',rows.join('\n')+'\n','text/csv');
    hide();
  };
};
const dashboard=TTDashboard.view({$,esc,num,time,table,pager,pageSize,download,jump,
  settings(outcome='',ticker='') {
    $('workers').value=sim.workers;
    $('cost').value=sim.cost;
    $('simSymbol').value=ticker;
    $('outcome').value=outcome;
    go('simulation');
  }
});
const visibility=TTVisibilityView({$,esc,num,money,time,go,table,pager,pageSize,outcomes,download});
const calendar=TTCalendarView({$,esc,num,go,table,readFile,download,profile(detail,input,index){
  const {run,data,placement,changes}=detail;
  load(data.raw,input.name,input.id??null,data);
  lab.focus(run,TTLab.methods[placement.key]+(placement.trial?' · Shift '+placement.trial:'')+' · '+placement.date,index,placement,changes);
}});
const rivalView=TTRivalView({$,esc,num,go,table,download});
const lab=TTWorkspace({rivalView,$,esc,num,time,go,inspect,jump,sample,download,readFile,table,outcomes,
  simulation:()=>sim});
const evidence=TTEvidence({$,esc,num,table,download});
const market=globalThis.TT_DAY ? TTMarket({$,go,money,num,time,download,show(raw,label,result,ticker){
  load(raw,label,null,result);
  symbol=ticker;
  $('instrument').value=symbol;
  go('replay');
}}) : null;
if(market&&!location.hash) history.replaceState(null,'','#market');
const requestedSample=new URLSearchParams(location.search).get('sample');
const initialSample=['open','burst','calm'].includes(requestedSample)
  ? TICK_SAMPLES.find(row=>row.id===requestedSample) : null;
sample(initialSample || TICK_SAMPLES[0]);
document.querySelector('main').classList.add('ready');
})();
