'use strict';
globalThis.TTCalendarView=({$,esc,num,go,table,readFile,download,profile})=>{
  const model=TTCalendar,methods=TTLab.methods;
  const names=Object.keys(methods);
  const attempts=[];
  const text=v=>'<td>'+esc(v)+'</td>';
  const count=n=>'<td class="num">'+num(n)+'</td>';
  const signed=n=>(n>0?'+':'')+n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
  const tone=n=>n>0?'up':n<0?'down':'';
  const effect=n=>'<td class="num '+tone(n)+'">'+signed(n)+'</td>';
  const grid=(headers,rows)=>'<div class="scroll ev-table" role="group" aria-label="Table" tabindex="0">'+table(headers,rows)+'</div>';
  const card=(title,body,caption='')=>'<section class="panel"><div class="panelHead"><h2>'+title+'</h2><small>'+caption+'</small></div>'+body+'</section>';
  const note=message=>'<p class="note">'+message+'</p>';
  const metric=(key,value,caption,cls='')=>'<div><small>'+key+'</small><strong class="'+cls+'">'+value+'</strong><small>'+caption+'</small></div>';
  let inputs=[],scope,prepared,report,generation=0,detailVersion=0,started=false;
  const shifts=TTShiftView({$,num,grid,text,count,note,metric,signed,tone,effect,download,
    inspect:(date,result,trial)=>inspectDay(date,'co_burst','cpu',null,{result,trial}),
    retain:result=>retainDiagnostic('shifts',result)});
  const timing=TTTimingView({$,esc,num,grid,text,count,note,profile,download,retain:result=>retainDiagnostic('timing',result)});
  function retainDiagnostic(kind,result){
    attempts.push({attempt:attempts.length+1,kind,pin:result.calendar,
      candidate:result.candidate,reference:result.reference,
      dates:[...result.failures,...result.days.map(({date,status,reason})=>({date,status,reason}))]});
    $('calHistory').hidden=false;
    $('calHistory').textContent='Save failed attempts ('+attempts.length+')';
  }
  const settings=()=>({workers:Number($('calWorkers').value),cost:$('calCost').valueAsNumber,h:100000,offset:0});
  const split=()=>Number($('calSplit').value);
  const status=message=>$('calStatus').textContent=message;
  function buttons(busy=false){
    $('calFreeze').hidden=!!prepared;
    $('calFreeze').disabled=busy||!inputs.length;
    $('calRun').hidden=!prepared?.plan.lock||!!report;
    $('calRun').disabled=busy||!prepared?.plan.lock||!!report;
    $('calSave').disabled=busy||!report;
    $('calVerify').disabled=busy||!inputs.length;
    $('calEdit').hidden=!prepared;
    for(const id of ['calLocal','calExample','calTimed','calSpan','calEdit','sweepRun','sweepVerify','sweepSave']) $(id).disabled=busy;
    $('calSetup').disabled=!!prepared||busy;
  }
  function clear(){
    generation++;
    prepared=report=null;
    timing.reset();shifts.reset();
    resetSweep();
    $('calResults').replaceChildren();
    $('calCompare').hidden=true;
    $('calPlan').open=true;
    $('calPin').textContent='';
    status('');
    buttons();
  }
  function renderRows(){
    $('calScope').textContent=scope==='generated'?(inputs[2]?.id==='timing-0'?'Generated burst series · Illustrative dates':inputs[0]?.id?.startsWith('periods-')?'Generated sessions · Two artificial idle gaps · Illustrative dates':'Generated sessions · Illustrative dates'):'Local files · Check dates and permissions';
    $('calRows').innerHTML=inputs.map((item,i)=>{
      const frozen=prepared?.plan.calendar[i];
      const evaluation=report?.days.find(d=>d.date===item.date);
      const reason=evaluation?.reason||frozen?.reason;
      const label=reason||evaluation?.status||(prepared?.plan.lock&&frozen?.status==='ready'?(i<split()?'fitted':'frozen'):frozen?.status)||'waiting';
      const date=scope==='local'?'<input type="date" aria-label="Date for session '+(i+1)+'" data-day="'+i+'" value="'+esc(item.date)+'">':esc(item.date);
      return '<div class="cal-row"><span class="cal-role '+(i<split()?'train':'')+'">'+(i<split()?'Train':'Evaluate')+'</span>'+
        '<span class="cal-file" title="'+esc(item.name)+'">'+esc(item.name)+'</span><span>'+date+'</span>'+
        '<span class="cal-jobs">'+(frozen?.jobs?num(frozen.jobs)+' jobs':'—')+'</span>'+
        '<span class="'+(reason?'down':evaluation?'up':'')+'">'+esc(label)+'</span></div>';
    }).join('');
    for(const input of $('calRows').querySelectorAll('[data-day]')){
      input.oninput=()=>{inputs[Number(input.dataset.day)].date=input.value;clear()};
    }
    $('calOrder').hidden=scope!=='local';
  }
  function configure(rows,type){
    inputs=rows;scope=type;clear();
    const select=$('calSplit');
    select.replaceChildren();
    for(let n=1;n<=Math.min(5,inputs.length-1);n++) select.add(new Option(n+' train · '+(inputs.length-n)+' evaluate',n));
    select.value=String(Math.min(2,inputs.length-1));
    renderRows();
  }
  async function inspectDay(date,arm,ref,setting=null,shift=null){
    const target=$('calQuotes'),input=inputs.find(s=>s.date===date);
    const token=++detailVersion;
    target.innerHTML=note('Checking this date against the frozen inputs…');
    try{
      const detail=shift?await TTShifts.details(shift.result,report,input,shift.trial):
        setting?await TTSensitivity.details(sweep,input,setting):await model.details(report,input,arm,ref);
      if(token!==detailVersion||!target.isConnected) return;
      const {rows}=detail;
      const labels=['All eligible','Rescue','Harm','Intrinsic','Both on time','Both late'];
      const options=labels.map(s=>'<option>'+s+'</option>').join('');
      const caption=shift?(shift.trial?' · Shift '+shift.trial:' · Aligned'):setting?' · '+detail.run.workers+(detail.run.workers===1?' worker · ':' workers · ')+num(detail.run.cost)+' ns':'';
      target.innerHTML=card('Inspect a quote · '+date+caption,
        '<div class="ev-options"><label>Outcome<select id="calOutcome">'+options+'</select></label>'+
        '<button id="calPrev">Previous</button><small id="calPages"></small><button id="calNext">Next</button></div>'+
        '<div id="calQuoteTable"></div>'+note('Latencies and lifetimes in ns. Select a job to open its queue in Interference. This replaces the current replay session and keeps the calendar.'),methods[arm]+' vs '+methods[ref]);
      let page=0;
      const pageSize=12;
      const draw=()=>{
        const kind=$('calOutcome').value;
        const filtered=kind===labels[0]?rows:rows.filter(q=>q.change===kind);
        const start=page*pageSize;
        $('calPages').textContent=filtered.length?num(start+1)+'–'+num(Math.min(filtered.length,start+pageSize))+' of '+num(filtered.length):'0 quotes';
        $('calPrev').disabled=page===0;
        $('calNext').disabled=start+pageSize>=filtered.length;
        $('calQuoteTable').innerHTML=filtered.length?grid(['Job','Symbol','_Lifetime','_Reference','_Candidate','Outcome'],
          filtered.slice(start,start+pageSize).map(q=>'<tr><td><button data-cal-job="'+q.ordinal+'">#'+num(q.ordinal)+'</button></td>'+
            text(q.symbol)+count(q.lifetime)+count(q.reference)+count(q.candidate)+'<td class="'+(q.change==='Rescue'?'up':q.change==='Harm'?'down':'')+'">'+q.change+'</td></tr>')):
          note('No eligible quotes match this outcome.');
        for(const b of target.querySelectorAll('[data-cal-job]')) b.onclick=()=>profile(detail,input,Number(b.dataset.calJob));
      };
      $('calOutcome').onchange=()=>{page=0;draw()};
      $('calNext').onclick=()=>{page++;draw()};
      $('calPrev').onclick=()=>{page--;draw()};
      draw();
      if(location.hash==='#calendar'){
        $('calOutcome').focus();
        target.scrollIntoView({block:'center'});
      }
    }catch(error){
      if(token===detailVersion) target.textContent=error.message;
    }
  }
  function display(){
    timing.reset(report,inputs);
    const root=$('calResults');
    if(!report?.summary){
      root.innerHTML=card('Effects withheld',note('The full calendar did not qualify. Check the scheduled sessions above. The failure is kept in this tab until reload. Save failed attempts for a local copy.'));
      return;
    }
    const {days,summary}=report,ref=$('calRef').value,arm=$('calArm').value;
    const r=summary[ref][arm],rows=days.map(d=>d[ref][arm]);
    const daily=rows.map(d=>10000*d.net/d.eligible);
    const max=Math.max(...daily.map(Math.abs),1);
    const bars=daily.map((v,i)=>{
      const width=50*Math.abs(v)/max;
      return '<div><span>'+days[i].date+'</span><span class="ev-axis"><b class="'+(v<0?'worse':'better')+
        '" style="width:'+width+'%;left:'+(v<0?50-width:50)+'%"></b></span><strong class="'+tone(v)+'">'+signed(v)+'</strong></div>';
    }).join('');
    const totals='<div class="labMetrics">'+metric('Equal day / 10k',signed(r.equalDay),days.length+' evaluation dates',tone(r.equalDay))+
      metric('Pooled / 10k',signed(r.pooled),num(r.eligible)+' eligible quotes',tone(r.pooled))+
      metric('Rescues',num(r.rescues),'Reference misses avoided')+metric('Harms',num(r.harms),'New candidate misses')+'</div>';
    const ledger=grid(['Date','_Eligible','_Censored','_Intrinsic','_Reference¹','_Candidate¹','_Rescues','_Harms','_Net / 10k'],
      rows.map((v,i)=>'<tr><td><button data-cal-day="'+days[i].date+'">'+days[i].date+'</button></td>'+[v.eligible,v.censored,v.intrinsic,days[i][ref][ref].recoverable,v.recoverable,v.rescues,v.harms].map(count).join('')+effect(daily[i])+'</tr>'));
    const comparisons=grid(['Placement','_Recoverable','_Rescues','_Harms','_Equal day / 10k','_Pooled / 10k'],
      names.map(key=>{
        const s=summary[ref][key];
        return '<tr class="'+(key===arm?'current':'')+'"><td><button data-cal-arm="'+key+'">'+methods[key]+'</button></td>'+
          count(s.recoverable)+count(s.rescues)+count(s.harms)+effect(s.equalDay)+effect(s.pooled)+'</tr>';
      }));
    const {features,maps}=prepared.plan.lock.config;
    const fallback=new Set(days.flatMap(d=>d.unseen));
    const owner=Object.fromEntries(names.map(k=>[k,new Map(maps[k])]));
    const training=grid(['Symbol','_Jobs','_Peak (ns)',...names.map(k=>methods[k])],features.map(f=>'<tr>'+
      text(f.symbol)+count(f.count)+count(f.peak)+names.map(k=>text('W'+owner[k].get(f.symbol))).join('')+'</tr>'));
    const changes=rows.flatMap((v,i)=>v.changes.map(([symbol,c])=>'<tr>'+text(days[i].date)+text(symbol)+
       count(c.rescues)+count(c.harms)+count(c.rescues-c.harms)+'</tr>'));
    const controls=prepared.plan.lock.config.controls.map((c,i)=>{
      const nets=days.map(d=>d[ref][ref].recoverable-d.controls[i]);
      const equal=nets.reduce((v,n,j)=>v+10000*n/rows[j].eligible,0)/rows.length;
      const pooled=10000*nets.reduce((v,n)=>v+n,0)/r.eligible;
      return '<tr>'+text(c.rotated?'Rotated':'Aligned')+count(c.width/1000)+count(c.offset/1000)+
        text(c.discriminated?'Yes':'No')+count(days.reduce((total,d)=>total+d.controls[i],0))+effect(equal)+effect(pooled)+'</tr>';
    });
    root.innerHTML=totals+
      card('Daily change per 10,000','<div class="ev-chart">'+bars+'</div>'+
        note('Positive values favor the candidate. Equal day weights dates equally. Pooled weights every eligible quote equally.'),methods[arm]+' vs '+methods[ref])+
      card('Paired outcomes',ledger+note('Select a date to inspect individual quotes. ¹ Recoverable misses. Net rescues equal reference misses minus candidate misses. A finish at the deadline is late.'))+
      '<div id="calQuotes"></div>'+
      card('Compare frozen placements',comparisons+note('Select a placement to see its daily results. All methods replay the same jobs and quote identities.'))+
      card('Changed outcomes by instrument',changes.length?grid(['Date','Symbol','_Rescues','_Harms','_Net'],changes):note('No quote changed outcome.'))+
      card('Co-burst sensitivity',grid(['Training','_Bucket (µs)','_Offset (µs)','Distinct costs','_Recoverable','_Equal day / 10k','_Pooled / 10k'],controls)+
        note('Each row fits on training dates and scores all evaluation dates against '+methods[ref]+'. The rotated control shifts each symbol within five-minute training blocks. These repeated replays add no new dates.'))+
      card('Training features and worker assignments',training+note('Peaks are maxima across all training days. '+
        (fallback.size?'Stable hash handles new symbols on every map · '+esc([...fallback].sort().join(', ')):'All evaluation symbols appeared in training.')));
    for(const button of root.querySelectorAll('[data-cal-day]')) button.onclick=()=>inspectDay(button.dataset.calDay,arm,ref);
    for(const button of root.querySelectorAll('[data-cal-arm]')) button.onclick=()=>{
      $('calArm').value=button.dataset.calArm;display();$('calArm').focus();
    };
  }
  let sweep=null;
  const sweepStatus=message=>$('sweepStatus').textContent=message;
  function resetSweep(){
    sweep=null;
    $('sweepResults').replaceChildren();
    $('sweepPanel').hidden=!report?.summary;
    $('sweepSave').hidden=true;
    sweepStatus('');
    const ready=report?.summary&&prepared.plan.settings.workers===2&&prepared.plan.settings.cost===300;
    $('sweepRun').hidden=$('sweepVerify').hidden=!ready;
    $('sweepHint').textContent=ready?'Test nine cost and worker settings on these dates. This comparison stays fixed when you change the selectors above.':
      'Choose two workers and 300 ns in Edit setup to run the sensitivity checks.';
  }
  function showSweep(){
    const root=$('sweepResults'),{days,summary,lock}=sweep;
    $('sweepSave').hidden=false;
    if(!summary){
      root.innerHTML=grid(['Date','Status'],[...sweep.failures,...days].map(d=>'<tr>'+text(d.date)+text(d.reason||d.status)+'</tr>'));
      return;
    }
    const {scenarios,periods,symbols,omissions,universe}=summary;
    const maybe=n=>n===null?text('—'):effect(n);
    const fields=['eligible','intrinsic','hash_p','cpu_p','rescues','harms'];
    const labels=['_Eligible','_Intrinsic','_Hash¹','_CPU¹','_Rescues','_Harms'];
    const compare=entries=>grid(['Setting',...labels,'_Equal day / 10k','_Pooled / 10k'],
      entries.map(([name,s])=>'<tr>'+text(name)+fields.map(f=>count(s.total[f])).join('')+maybe(s.equalDay)+maybe(s.pooled)+'</tr>'));
    const variants=lock.config.settings.map(({workers,cost})=>{
      const key=workers+'/'+cost;
      return {key,short:workers===2?num(cost)+' ns':workers===1?'1 worker':'4 workers',
        name:workers+' × '+num(cost)+' ns'+(cost>=600?' · overload':key==='2/300'?' · base':''),
        stats:scenarios[key]};
    });
    const max=Math.max(1,...variants.map(v=>Math.abs(v.stats.equalDay)));
    const chart=variants.map(({short,stats})=>{
      const v=stats.equalDay,width=50*Math.abs(v)/max;
      return '<div><span>'+short+'</span><span class="ev-axis"><b class="'+(v<0?'worse':'better')+
        '" style="width:'+width+'%;left:'+(v<0?50-width:50)+'%"></b></span><strong class="'+tone(v)+'">'+signed(v)+'</strong></div>';
    }).join('');
    const group=(label,body)=>'<details><summary>'+label+'</summary>'+body+'</details>';
    const blocks=grid(['Block','_Valid omissions','_Would empty a day','_Low / 10k','_High / 10k'],
      omissions.map(o=>'<tr>'+text(o.width+' min')+count(o.valid)+count(o.excluded)+maybe(o.range?.[0]??null)+maybe(o.range?.[1]??null)+'</tr>'));
    const absent=days.map(d=>'<tr>'+text(d.date)+text(d.universe.absent.join(', ')||'None')+'</tr>');
    const daily=variants.flatMap(v=>days.map(d=>{
      const r=d.totals[v.key];
      const button='<td><button data-sweep="'+v.key+'" data-date="'+d.date+'">'+d.date+'</button></td>';
      return '<tr>'+text(v.name)+button+fields.map(f=>count(r[f])).join('')+effect(10000*r.net/r.eligible)+'</tr>';
    }));
    const base=scenarios['2/300'].total;
    const measures=grid(['Placement','_Expired','_Extra delay (ns)','_Extra time lost (ns)','_Useful time (ns)'],
      ['hash','cpu'].map(m=>'<tr>'+text(methods[m])+['expired','delay_ns','lost_ns','useful_ns'].map(f=>count(base[m+'_'+f])).join('')+'</tr>'));
    const instrument=grid(['Symbol',...labels,'_Pooled / 10k','Absent dates'],symbols.map(s=>
      '<tr>'+text(s.symbol)+fields.map(f=>count(s.total[f])).join('')+maybe(s.pooled)+text(s.absent.join(', ')||'None')+'</tr>'));
    root.innerHTML='<div class="ev-chart">'+chart+'</div>'+
      note('Equal-day net rescues per 10,000 eligible quotes. Right favors CPU. Left favors hash. Cost changes keep both two-worker maps fixed. Worker changes keep service at 300 ns.')+
      compare(variants.map(v=>[v.name,v.stats]))+note('¹ Recoverable misses. Both placements process the same jobs at each setting. One worker must give identical clocks. A zero net change can include misses in both arms. All settings use the same evaluation dates.')+
      group('Daily counts for every setting',note('Select a date to inspect individual quotes for that CPU and hash comparison.')+grid(['Setting','Date',...labels,'_Net / 10k'],daily))+
      group('Time of day and block stability',compare([['09:30–10:00',periods.early],['10:00–15:30',periods.middle],['15:30–16:00',periods.late]])+
        note('Periods use barrier arrival in ET. Queue history carries across boundaries. A dash means insufficient exposure.')+
        blocks+note('Range of the equal-day effect after removing one nonempty block at a time. Omissions that would leave a date empty are counted separately.'))+
      group('Target instruments and competing jobs',compare([['Targets only',universe.targets],['Targets + training top 100',universe.training_top_plus_targets],['All jobs',universe.full]])+
        note('Only target quotes are scored. Competitors add service work while maps and deadlines stay fixed. Targets include '+lock.config.targets.join(', ')+'.')+
        grid(['Date','Absent targets'],absent))+
      group('Instrument exposure and useful lifetime',instrument+measures+
        note('Totals use the two-worker, 300 ns run. Extra delay compares shared and isolated service. Extra time lost caps both finishes at the deadline. Useful time is the remaining lifetime after completion.'))+
      '<p class="note pin">Configuration SHA-256 · '+lock.pin+'</p>';
    for(const b of root.querySelectorAll('[data-sweep]'))b.onclick=()=>{
      $('calRef').value='hash';$('calArm').value='cpu';
      display();
      inspectDay(b.dataset.date,'cpu','hash',b.dataset.sweep);
    };
  }
  async function runSweep(file){
    if(!report?.summary)return;
    const token=++generation;
    buttons(true);
    sweepStatus(file?'Recomputing all settings…':'Checking frozen maps and replaying each date…');
    try{
      if(file&&file.size>32*1024*1024)throw Error('Checks exceed 32 MiB.');
      const result=file?await TTSensitivity.verify(new Uint8Array(await file.arrayBuffer()),report,inputs):
        await TTSensitivity.run(report,inputs);
      if(token!==generation)return;
      sweep=result;
      if(!result.summary){
        attempts.push({attempt:attempts.length+1,kind:'sensitivity',pin:result.lock.pin,
          dates:[...result.failures,...result.days.map(({date,status,reason})=>({date,status,reason}))]});
        $('calHistory').hidden=false;
        $('calHistory').textContent='Save failed attempts ('+attempts.length+')';
      }
      showSweep();
      sweepStatus(!result.summary?'Incomplete checks. Effects withheld.':(file?'Verified every byte. ':'')+
        'Nine settings · '+result.days.length+' evaluation dates · Development simulation');
    }catch(error){
      if(token===generation)sweepStatus((file?'Verification failed. ':'')+error.message);
    }finally{
      if(token===generation)buttons();
    }
  }
  $('sweepRun').onclick=()=>runSweep();
  $('sweepSave').onclick=()=>download('sensitivity.json',JSON.stringify(sweep),'application/json');
  $('sweepVerify').onclick=()=>$('sweepFile').click();
  $('sweepFile').onchange=e=>{const file=e.target.files[0];e.target.value='';if(file)runSweep(file)};
  function retainFailure(){
    const {scope,calendar,settings}=prepared.plan;
    const dates=calendar.map(entry=>{
      const {date,role,stream,workload}=entry;
      const {status,reason}=report.days.find(d=>d.date===date)||entry;
      return {date,role,stream,workload,status,reason};
    });
    attempts.push({attempt:attempts.length+1,pin:prepared.pin,scope,settings,dates});
    $('calHistory').hidden=false;
    $('calHistory').textContent='Save failed attempts ('+attempts.length+')';
  }
  function reflect(){
    resetSweep();shifts.reset(report,inputs);
    renderRows();
    $('calPin').textContent='Calendar SHA-256 · '+prepared.pin;
    $('calCompare').hidden=!report?.summary;
    $('calPlan').open=!report?.summary;
    if(report) display();
  }
  async function action(mode,file){
    const token=++generation;
    if(!$('calCost').reportValidity()) return;
    const rows=inputs.map(r=>({...r})),n=split(),config=settings(),kind=scope;
    buttons(true);
    status(mode==='run'?'Replaying the frozen maps…':mode==='verify'?'Rebuilding the calendar…':'Checking sessions and fitting the training prefix…');
    try{
      if(file){
        if(file.size>16*1024*1024) throw Error('Export exceeds 16 MiB.');
        const verified=await model.verify(new Uint8Array(await file.arrayBuffer()),rows,n,config,kind);
        if(token!==generation) return;
        report=verified;prepared=report.prepared;
        status('Verified every byte against a fresh run.');
      }else{
        if(mode!=='run'){
          const result=await model.prepare(rows,n,config,kind);
          if(token!==generation) return;
          prepared=result;report=null;
          if(!prepared.plan.lock) report={prepared,days:[],summary:null};
        }
        if(prepared.plan.lock&&mode!=='freeze'){
          const result=await model.evaluate(prepared,rows);
          if(token!==generation) return;
          report=result;
        }
        if(report&&!report.summary) retainFailure();
        status(!report?'Frozen. Review the calendar and run all evaluation dates.':
          report.summary?split()+' training · '+report.days.length+' evaluation · '+config.workers+' workers · '+num(config.cost)+' ns per job':'Incomplete calendar. Effects withheld.');
      }
      reflect();
    }catch(error){
      if(token===generation) status((file?'Verification failed. ':'')+error.message);
    }finally{
      if(token===generation) buttons();
    }
  }
  async function demo(span=false,bursts=false){
    $('calWorkers').value='2';$('calCost').value='300';
    $('calRef').value='hash';$('calArm').value=span||bursts?'cpu':'co_burst';
    configure(bursts?TTTiming.examples():span?TTSensitivity.examples():model.examples(),'generated');
    const initial=inputs;
    await action('demo');
    if(bursts&&inputs===initial&&report?.summary)await timing.run();
  }
  for(const [key,label] of Object.entries(methods)) $('calArm').add(new Option(label,key));
  $('calExample').onclick=()=>demo();
  $('calTimed').onclick=()=>demo(false,true);
  $('calSpan').onclick=()=>demo(true);
  $('calLocal').onclick=()=>$('calFiles').click();
  $('calFiles').onchange=e=>{
    const files=[...e.target.files];e.target.value='';
    if(!files.length)return;
    if(files.length<2||files.length>8){status('Choose 2–8 files together. The previous selection is unchanged.');return}
    const rows=files.map(file=>({name:file.name,date:file.name.match(/\d{4}-\d{2}-\d{2}/)?.[0]||'',read:()=>readFile(file)}));
    configure(rows,'local');
    status('Check each date, sort and freeze. Files stay in this browser.');
  };
  $('calOrder').onclick=()=>{inputs.sort((a,b)=>a.date.localeCompare(b.date));clear();renderRows()};
  $('calSplit').onchange=()=>{clear();renderRows()};
  $('calEdit').onclick=()=>{clear();renderRows()};
  $('calFreeze').onclick=()=>action('freeze');
  $('calRun').onclick=()=>action('run');
  $('calSave').onclick=()=>download('calendar.json',JSON.stringify(report),'application/json');
  $('calHistory').onclick=()=>download('failed-calendars.json',JSON.stringify({schema:'viewer-calendar-attempts-v1',attempts}),'application/json');
  $('calVerify').onclick=()=>$('calReport').click();
  $('calReport').onchange=e=>{const f=e.target.files[0];e.target.value='';if(f) action('verify',f)};
  $('calRef').onchange=$('calArm').onchange=display;
  $('calSingle').onclick=()=>go('placement');
  $('calMulti').onclick=()=>go('calendar');
  return {open(){if(!started){started=true;demo()}}};
};
