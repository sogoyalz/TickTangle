'use strict';
// Only the private build provides the day and checkpoint payloads.
globalThis.TTMarket=({$,go,money,num,time,download,show})=>{
  const day=globalThis.TT_DAY, names=Object.keys(day.series);
  const anchor=34200e9,minute=60e9;
  let index=0,pending;
  function cancel(){
    pending?.abort();
    pending=null;
    $('mdStatus').textContent='';
    $('mdClips').setAttribute('aria-busy','false');
  }
  const panel=document.createElement('div');
  panel.id='market';
  panel.className='page';
  panel.hidden=true;
  panel.innerHTML=`
  <div class="md-line"><div><b>Nasdaq · ${day.date.slice(-2)} Dec 2025</b><p>Regular hours · 09:30 – 16:00 ET · Historical ITCH 5.0</p></div>
  <button id="mdExport">Save minute data</button></div>
  <div id="mdSymbols" aria-label="Select instrument"></div>
  <section class="panel md-box">
    <div class="md-line"><h2 id="mdTitle">Intraday price</h2>
    <label class="choice"><select id="mdMetric" aria-label="Activity series">
    <option value="2">Printed shares</option><option value="0">Book updates</option>
    <option value="1">Trade prints</option><option value="market">All-market updates</option></select></label></div>
    <div id="mdReadout" aria-live="polite"></div>
    <div id="mdGraph"><svg viewBox="0 0 1000 260" preserveAspectRatio="none" role="img" aria-label="Closing price by minute above selected activity"></svg></div>
    <div class="md-line md-axis"><span>09:30</span><span>11:00</span><span>12:45</span><span>14:30</span><span>16:00</span></div>
    <input id="mdSeek" aria-label="Select minute" type="range" min="0" max="389" value="0">
    <div class="md-line md-note"><span id="mdScale"></span><button id="mdMax">Find busiest minute</button></div>
  </section>
  <h2>Replay a recorded window</h2>
  <div id="mdClips"></div><div id="mdStatus" role="status"></div>
  <p class="md-note">Each window contains up to 30 seconds or 30,000 selected messages, whichever comes first. The book starts from resting orders reconstructed from the start of the archive. The queue model starts empty and includes only the three instruments. Timings are simulated.</p>
  <p class="md-note">Minute bars use regular-hours executions and printable trades, excluding crosses and later corrections. Market activity counts displayed book updates across the feed. Keep this file and its exports private.</p>`;
  $('dashboard').before(panel);
  $('mdStatus').setAttribute('aria-live','polite');
  const banner=document.createElement('div');
  banner.id='mdBanner';
  banner.innerHTML='<button>Market day</button><span></span>';
  document.querySelector('.titlebar').after(banner);
  banner.querySelector('button').onclick=()=>go('market');
  let current=names[0];
  const format=i=>time(anchor+i*minute).slice(0,5);
  const price=n=>n?'$'+money(n):'—';
  const metric=()=>$('mdMetric').value;
  function series(){
    return metric()==='market'?day.market:day.series[current].map(r=>r[Number(metric())]);
  }
  function select(i){
    index=i;
    const r=day.series[current][i];
    const value=metric()==='market'?day.market[i]:r[Number(metric())];
    $('mdReadout').innerHTML='<b>'+format(i)+' ET</b>'+
      ['Open','High','Low','Close'].map((s,k)=>'<span>'+s+' <strong>'+price(r[k+3])+'</strong></span>').join('')+
      '<span>'+$('mdMetric').selectedOptions[0].text+' <strong>'+num(value)+'</strong></span>';
    $('mdSeek').value=i;
    $('mdSeek').setAttribute('aria-valuetext',format(i)+' ET');
    $('mdCursor').setAttribute('transform','translate('+((i+.5)*1000/390)+' 0)');
  }
  function chart(){
    const rows=day.series[current],activity=series(),peak=Math.max(...activity);
    const traded=rows.filter(r=>r[1]);
    const low=traded.length?Math.min(...traded.map(r=>r[5])):0;
    const high=traded.length?Math.max(...traded.map(r=>r[4])):0;
    $('mdTitle').textContent=current+' · Minute close';
    $('mdScale').textContent='Day range '+price(low)+' – '+price(high)+' · Peak activity '+num(peak);
    const x=i=>(i+.5)*1000/390;
    let path='',bars='',draw=false;
    for(let i=0;i<390;i++){
      const close=rows[i][6];
      if(close)path+=(draw?'L':'M')+x(i)+' '+(167-156*(close-low)/Math.max(1,high-low));
      draw=!!close;
      bars+='M'+x(i)+' 260v-'+(70*activity[i]/Math.max(1,peak));
    }
    $('mdGraph').firstElementChild.innerHTML='<path stroke="#303647" d="M0 10H1000M0 87H1000M0 167H1000M0 260H1000"/>'+
      '<path fill="none" stroke="#47daba" stroke-width="2" vector-effect="non-scaling-stroke" d="'+path+'"/>'+
      '<path stroke="#9882ed" stroke-width="1.8" d="'+bars+'"/><path id="mdCursor" stroke="#f3efff" stroke-dasharray="5 3" vector-effect="non-scaling-stroke" d="M0 0V260"/>';
    select(index);
  }
  for(const name of names){
    const rows=day.series[name],trades=rows.filter(r=>r[1]);
    const open=trades[0]?.[3],close=trades.at(-1)?.[6];
    const button=document.createElement('button');
    button.dataset.stock=name;
    button.innerHTML='<b></b><strong>'+price(close)+'</strong><span class="'+(close>=open?'up':'down')+'">'+
      (open?(close>=open?'+':'')+((close/open-1)*100).toFixed(2)+'%':'—')+'</span><small>'+
      num(rows.reduce((s,r)=>s+r[2],0))+' shares printed</small>';
    button.querySelector('b').textContent=name;
    button.title='Last print and change from first print';
    button.onclick=()=>{
      cancel();
      current=name;
      for(const b of $('mdSymbols').children)b.setAttribute('aria-pressed',String(b===button));
      chart();
    };
    $('mdSymbols').append(button);
  }
  $('mdSeek').oninput=e=>select(Number(e.target.value));
  $('mdMetric').onchange=chart;
  $('mdMax').onclick=()=>{const values=series();select(values.indexOf(Math.max(...values)))};
  function point(e){
    const box=$('mdGraph').getBoundingClientRect();
    select(Math.max(0,Math.min(389,Math.floor((e.clientX-box.left)*390/box.width))));
  }
  $('mdGraph').onpointerdown=point;
  $('mdGraph').onpointermove=e=>{if(e.pointerType==='mouse'||e.buttons)point(e)};
  $('mdExport').onclick=()=>{
    const lines=['minute_et,symbol,market_updates,updates,prints,shares,open_ticks,high_ticks,low_ticks,close_ticks'];
    for(let i=0;i<390;i++)lines.push([format(i),current,day.market[i],...day.series[current][i]].join(','));
    download(day.date+'-'+current+'.csv',lines.join('\n')+'\n','text/csv');
  };
  for(const clip of day.clips){
    const button=document.createElement('button');
    button.innerHTML='<b>'+time(clip.begin)+' – '+time(clip.last,3)+' ET</b><span>'+num(clip.count)+
      ' messages · '+num(clip.carried)+' resting orders</span><strong>Open replay →</strong>';
    button.onclick=async()=>{
      cancel();
      const request=pending=new AbortController(),stock=current;
      $('mdClips').setAttribute('aria-busy','true');
      $('mdStatus').textContent='Restoring the order book and checking every final order…';
      try{
        if(typeof clip.payload!=='string'||clip.payload.length>32*1024*1024)
          throw Error('Unexpected compressed window size.');
        const bytes=Uint8Array.from(atob(clip.payload),c=>c.charCodeAt(0));
        const inflated=await TT.inflate(new Blob([bytes]),64*1024*1024,request.signal);
        if(request!==pending)return;
        const windowData=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(inflated));
        if(typeof windowData.raw!=='string'||windowData.raw.length>4*TT.maxBytes/3||
           windowData.begin!==clip.begin||windowData.end!==clip.begin+30e9||
           windowData.ordinals?.length!==clip.count||clip.count>30000)
          throw Error('Window metadata does not match the selected recording.');
        const raw=Uint8Array.from(atob(windowData.raw),c=>c.charCodeAt(0));
        const result=TT.decodeWindow(raw,windowData);
        if(result.events.at(-1).t!==clip.last||result.symbols.length!==names.length||
           !names.every(s=>result.checkpoint.has(s))||
           result.symbols.reduce((n,s)=>n+result.checkpoint.get(s).size,0)!==clip.carried)
          throw Error('Window inventory does not match the selected recording.');
        result.window.date=day.date;
        result.window.last=result.events.at(-1).t;
        result.window.symbols=result.symbols;
        $('mdStatus').textContent='';
        show(raw, 'Dec '+day.date.slice(-2)+' · '+time(clip.begin),result,stock);
      }catch(error){
        if(request===pending)$('mdStatus').textContent='Cannot open window. '+error.message+' Previous session retained.';
      }finally{
        if(request===pending){pending=null;$('mdClips').setAttribute('aria-busy','false')}
      }
    };
    $('mdClips').append(button);
  }
  $('mdSymbols').firstElementChild.click();
  return {update(route,clip){
    if(route!=='market')cancel();
    banner.hidden=route==='market';
    banner.querySelector('span').textContent=clip?
      'Private · '+clip.date+' · '+time(clip.begin)+' – '+time(clip.last,3)+' ET · Three symbols · Simulated queues start empty':
      'Private archive available · '+day.date;
  }};
};
