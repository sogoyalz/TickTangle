'use strict';
globalThis.TTDashboard=(()=>{
  const outcomes=[
    ['on_time','On time','var(--up)'],
    ['isolation_recoverable','Recoverable','var(--accent)'],
    ['intrinsic','Intrinsic','var(--down)']
  ];
  function summarize(data,sim) {
    const start=data.events[0].t,end=data.events.at(-1).t;
    const width=Math.ceil((end-start+1)/48);
    const bins=Array.from({length:Math.ceil((end-start+1)/width)},(_,i)=>({
      start:start+i*width,end:Math.min(end,start+(i+1)*width-1),
      jobs:0,recoverable:0,intrinsic:0,first:{}
    }));
    function count(e,key){
      const bin=bins[Math.floor((e.t-start)/width)];
      bin[key]++;
      bin.first[key]??=e.i;
    }
    const rows=new Map(data.symbols.map(symbol=>[symbol,{symbol,jobs:0,eligible:0,
      recoverable:0,intrinsic:0,censored:0,delay:0,first:null,miss:null,worker:null}]));
    const workers=Array(sim.workers).fill(0);
    for(const e of data.jobs) {
      const row=rows.get(e.symbol),clock=sim.timing.get(e.i);
      row.jobs++;
      row.first??=e.i;
      row.worker=clock.worker;
      row.delay=Math.max(row.delay,clock.delay);
      workers[clock.worker]++;
      count(e,'jobs');
    }
    const counts={censored:0,on_time:0,isolation_recoverable:0,intrinsic:0};
    for(const {event,outcome} of sim.scores) {
      const row=rows.get(event.symbol);
      counts[outcome]++;
      if(outcome==='censored'){ row.censored++; continue; }
      row.eligible++;
      if(outcome==='on_time') continue;
      const key=outcome==='intrinsic'?'intrinsic':'recoverable';
      row[key]++;
      row.miss??=event.i;
      count(event,key);
    }
    return {schema:'session-dashboard-v1',window:data.window,mode:'modeled FIFO',worker_rule:'locate_modulo',
      cost_ns:sim.cost,worker_count:sim.workers,start,end,events:data.events.length,
      jobs:data.jobs.length,eligible:sim.scores.length-counts.censored,
      counts,workers,bins,instruments:[...rows.values()]};
  }

  function view({$,esc,num,time,table,pager,pageSize,download,jump,settings}) {
    let report,events,selected=0,visible=[];
    const rate=(v,n)=>n?(100*v/n).toFixed(2)+'%':'—';
    function reset(){
      report=events=null;
      visible=[];
      for(const key of ['dbRows','dbPlot','dbMetrics','dbOutcomes','dbWorkers','dbPager','dbSelection','dbContext','dbCount','dbPeak','dbRange','dbStart','dbEnd','dbEligibility'])
        $(key).replaceChildren();
      $('dbMode').value='jobs';
      $('dbSearch').value='';
      $('dbSort').value='jobs';
    }
    function select(index,focus=false){
      selected=index;
      const key=$('dbMode').value,b=report.bins[index];
      const buttons=$('dbPlot').children;
      for(let i=0;i<buttons.length;i++){
        buttons[i].tabIndex=i===index?0:-1;
        buttons[i].setAttribute('aria-pressed',String(i===index));
      }
      if(focus) buttons[index].focus({preventScroll:true});
      $('dbSelection').innerHTML='<strong>'+num(b[key])+' '+esc($('dbMode').selectedOptions[0].text.toLowerCase())+
        '</strong><small>'+time(b.start,9)+' – '+time(b.end,9)+' ET</small>';
      $('dbScrub').value=index;
      $('dbScrub').setAttribute('aria-valuetext',buttons[index].title);
      $('dbJump').disabled=!b[key];
      $('dbJump').textContent=key==='jobs'?'Replay interval':'Replay first miss';
    }
    function draw(){
      const key=$('dbMode').value;
      const values=report.bins.map(b=>b[key]),peak=Math.max(...values);
      $('dbPeak').textContent='Peak '+num(peak);
      $('dbRange').textContent=peak?'Select a bar to inspect':'No matching events';
      $('dbPlot').dataset.mode=key;
      $('dbPlot').innerHTML=values.map((v,i)=>{
        const text=time(report.bins[i].start,9)+' ET · '+num(v)+' '+$('dbMode').selectedOptions[0].text.toLowerCase();
        return '<button title="'+text+'" aria-label="'+text+'"><span style="height:'+(peak?100*v/peak:0)+'%;min-height:'+(v?3:0)+'px"></span></button>';
      }).join('');
      $('dbScrub').max=values.length-1;
      $('dbScrub').disabled=values.length===1;
      select(values.indexOf(peak));
    }
    $('dbPlot').onclick=e=>{
      const button=e.target.closest('button');
      if(button)select([...$('dbPlot').children].indexOf(button));
    };
    $('dbPlot').onkeydown=e=>{
      const end=report.bins.length-1;
      const actions={ArrowRight:Math.min(end,selected+1),ArrowLeft:Math.max(0,selected-1),Home:0,End:end};
      if(Object.hasOwn(actions,e.key)){e.preventDefault();select(actions[e.key],true)}
    };
    $('dbMode').onchange=draw;
    $('dbScrub').oninput=e=>select(Number(e.target.value));
    $('dbJump').onclick=()=>jump(events[report.bins[selected].first[$('dbMode').value]-1]);
    function renderRows(page=0){
      const term=$('dbSearch').value.toUpperCase().trim(),sort=$('dbSort').value;
      const list=report.instruments.filter(r=>r.symbol.toUpperCase().includes(term));
      list.sort((a,b)=>(sort==='symbol'?0:b[sort]-a[sort])||a.symbol.localeCompare(b.symbol));
      visible=list.slice(page*pageSize,(page+1)*pageSize);
      $('dbCount').textContent=num(list.length);
      const cell=n=>'<td class="num">'+num(n)+'</td>';
      $('dbRows').innerHTML=table(['Symbol','Worker','_Updates','_Eligible','_Recoverable','_Intrinsic','_Max added ns','Replay'],
        visible.map((r,i)=>'<tr><td class="symbol">'+esc(r.symbol)+'</td><td>'+(r.worker==null?'—':'W'+r.worker)+'</td>'+
        cell(r.jobs)+cell(r.eligible)+cell(r.recoverable)+cell(r.intrinsic)+cell(r.delay)+
        '<td><button data-db-row="'+i+'" '+(r.first?'':'disabled')+'>'+ (r.miss?'First miss':'First update')+'</button></td></tr>'),'No matching instruments');
      pager($('dbPager'),page,list.length,renderRows);
    }
    $('dbSearch').oninput=$('dbSort').onchange=()=>renderRows();
    $('dbRows').onclick=e=>{
      const button=e.target.closest('[data-db-row]');
      if(!button)return;
      const row=visible[Number(button.dataset.dbRow)];
      jump(events[(row.miss??row.first)-1]);
    };
    $('dbSettings').onclick=()=>settings();
    $('dbSave').onclick=()=>download('dashboard.json',JSON.stringify({...report,source:$('sourceLabel').textContent},null,2),'application/json');
    $('dbOutcomes').onclick=e=>{
      const button=e.target.closest('[data-outcome]');
      if(button)settings(button.dataset.outcome);
    };
    function open(data,sim){
      // A replay seek never changes the full-session model. Preserve the
      // selected bin, search and table page when returning from inspection.
      if(events===data.events && report?.worker_count===sim.workers && report.cost_ns===sim.cost) return;
      events=data.events;
      report=summarize(data,sim);
      const {counts,eligible,jobs,workers}=report;
      $('dbContext').textContent=(data.window?'Filtered clip · ':'Full session · ')+num(report.events)+' messages · '+workers.length+
        (workers.length===1?' worker':' workers')+' · '+num(sim.cost)+' ns per update';
      $('dbStart').textContent=time(report.start,3)+' ET';
      $('dbEnd').textContent=time(report.end,3)+' ET';
      $('dbEligibility').textContent=num(counts.censored)+' censored';
      $('dbMetrics').innerHTML=[
        ['Book updates',num(jobs),num(report.instruments.length)+' instruments'],
        ['Eligible quotes',num(eligible),num(sim.scores.length)+' total versions'],
        ['On time',rate(counts.on_time,eligible),num(counts.on_time)+' versions'],
        ['Recoverable misses',num(counts.isolation_recoverable),eligible?
          (counts.isolation_recoverable*10000/eligible).toFixed(1)+' per 10,000':'No eligible quotes']
      ].map(([title,value,detail])=>'<div class="panel"><span>'+title+'</span><strong>'+value+'</strong><small>'+detail+'</small></div>').join('');
      $('dbOutcomes').innerHTML='<div class="db-stack">'+outcomes.map(([key,,color])=>
        '<span style="background:'+color+';width:'+(eligible?100*counts[key]/eligible:0)+'%"></span>').join('')+'</div>'+
        outcomes.map(([key,name,color])=>'<button data-outcome="'+key+'"><i style="background:'+color+'"></i>'+name+
        '<b>'+num(counts[key])+'</b><span>'+rate(counts[key],eligible)+'</span></button>').join('');
      $('dbWorkers').innerHTML=workers.map((n,i)=>'<div>W'+i+'<span><i style="width:'+(jobs?100*n/jobs:0)+'%"></i></span><b>'+num(n)+'</b>'+rate(n,jobs)+'</div>').join('');
      const note=$('dashboard').querySelector('.db-note');
      note.textContent=note.textContent.replace(/^(Full session|Filtered clip)/,data.window?'Filtered clip':'Full session');
      draw();
      renderRows();
    }
    return {open,reset};
  }
  return {summarize,view};
})();
