'use strict';
globalThis.TTTimingView=({$,esc,num,grid,text,count,note,profile,download,retain})=>{
  const roles=['candidate','reference'];
  const thresholds=['p50','p95','p99','p99.9','p99.99'];
  const label={wait_ns:'Queue wait',latency_ns:'Latency',delay_ns:'Extra delay'};
  const model=TTTiming;
  let report,inputs,result,selection=0,request=0;
  const status=message=>$('timingStatus').textContent=message;
  const placement=role=>TTLab.methods[result[role]];
  function reset(calendar,rows){
    selection++;request++;
    report=calendar;inputs=rows;result=null;
    $('timingPanel').hidden=!calendar?.summary;
    $('timingBody').replaceChildren();
    $('timingSave').hidden=$('timingCSV').hidden=true;
    $('timingVerify').disabled=$('timingRun').disabled=false;
    status('');
  }
  function draw(){
    const token=++selection;
    const metric=$('timingMetric').value,pop=$('timingPop').value,q=$('timingRank').value;
    const rows=result.days.flatMap(day=>roles.map(role=>{
      const group=day[role][pop],slot=group[metric][q];
      return {day,role,group,slot};
    }));
    const jobs=pop==='jobs',groups=jobs?'worker busy periods':'quote episodes';
    const max=Math.max(1,...rows.map(r=>r.slot.value??0));
    const bars=rows.map(({day,role,group,slot},i)=>{
      const {value,rank,reason}=slot;
      const unavailable=reason==='groups'?'Only one group':reason==='empty'?'No observations':
        num(group.n-rank)+' beyond rank';
      const title=day.date+' · '+placement(role)+' · '+q;
      return '<div class="rankLine '+role+'">'+
        '<span>'+(role==='candidate'?day.date:'')+'</span><span>'+esc(placement(role))+'</span>'+
        (reason?'<span class="rankAbsent">'+unavailable+'</span>':
         '<button data-rank="'+i+'" aria-label="'+esc(title+' · '+num(value)+' ns')+'">'+
         '<span class="rankRail"><i style="width:'+100*value/max+'%"></i></span><b>'+num(value)+' ns</b></button>')+
        '<small>'+num(group.n)+' · '+num(group.groups)+(group.groups===1?' group':' groups')+'</small></div>';
    }).join('');
    const ranges=grid(['Daily range (ns)',...thresholds.map(p=>'_'+p)],roles.map(role=>'<tr>'+text(placement(role))+
      thresholds.map(p=>{
        const pair=result.ranges[role][pop][metric][p];
        return '<td class="num">'+(pair?pair.map(num).join('–'):'—')+'</td>';
      }).join('')+'</tr>'));
    const explain={wait_ns:'Queue wait runs from arrival to service start.',
      latency_ns:'Latency includes queue wait and service.',
      delay_ns:'Extra delay compares the shared finish with the same job’s isolated finish.'};
    $('rankContent').innerHTML='<div class="rankPlot">'+bars+'</div>'+
      note(explain[metric]+' Each row shows the observation count and number of '+groups+'. Choose a bar to compare that exact message on both placements. Ranks can select different messages. Ties use message order.')+
      '<div id="rankReceipt" aria-live="polite"></div>'+ranges+
      note('The median needs one observation. Higher percentiles require two groups and at least 100 observations beyond the selected rank. The range requires a qualified value on every date. The 50,000-message file limit puts p99.9 and p99.99 out of reach.');
    for(const button of $('rankContent').querySelectorAll('[data-rank]')){
      button.onclick=async()=>{
        if(token!==selection)return;
        const {day,role,slot,group}=rows[Number(button.dataset.rank)];
        const target=$('rankReceipt');
        for(const b of $('rankContent').querySelectorAll('[data-rank]'))b.setAttribute('aria-pressed',String(b===button));
        target.replaceChildren();
        const requestNode=document.createElement('div');
        requestNode.textContent='Replaying the selected date…';
        target.append(requestNode);
        const input=inputs.find(row=>row.date===day.date);
        try{
          const picked=await model.inspect(result,report,input,role,pop,metric,q);
          if(!requestNode.isConnected||token!==selection)return;
          const {event:e,clock:c,score,period,comparison,detail}=picked;
          const remaining=period.ahead.reduce((v,item)=>v+item.remaining,0);
          const outcome=score?.next?'Deadline in '+num(score.next.t-e.t)+' ns · '+(c.finish>=score.next.t?'Expired':'On time'):
            score?'Censored quote · No deadline':'Book update · No quote deadline';
          const last=period.ahead.slice(-6);
          const clocks=grid(['Same message','_Worker','_Wait (ns)','_Latency (ns)','_Extra delay (ns)','Outcome'],
            comparison.map(v=>'<tr>'+text(placement(v.side))+[v.worker,v.wait,v.latency,v.delay].map(count).join('')+text(v.outcome)+'</tr>'));
          requestNode.innerHTML='<div class="rankHead"><div><h3>'+esc(placement(role))+' · '+day.date+' · '+esc(e.symbol)+' #'+num(e.i)+'</h3>'+
            '<p>'+q+' '+label[metric].toLowerCase()+' · Rank '+num(slot.rank)+' of '+num(group.n)+' · '+num(slot.value)+' ns</p></div>'+
            (score?.next?'<button id="rankProfile">Inspect interference</button>':'')+'</div>'+
            '<p>Worker '+c.worker+' · '+num(remaining)+' ns wait + '+num(detail.run.cost)+' ns service = '+num(c.finish-e.t)+' ns latency. '+outcome+'.</p>'+
            clocks+'<p>Earlier jobs in this busy period · '+num(period.ahead.length)+' &nbsp; Competing symbols · '+num(period.rivals.size)+'</p>'+
            (last.length?grid(['Last jobs before this update','Symbol','State at arrival','_Remaining (ns)'],last.map(({e,role,remaining})=>
              '<tr>'+text('#'+num(e.i))+text(e.symbol)+text(({queued_ahead:'Queued',in_service:'In service',completed_before_arrival:'Completed'})[role])+count(remaining)+'</tr>')):'');
          if(score?.next)$('rankProfile').onclick=()=>profile(detail,input,e.i);
        }catch(error){if(requestNode.isConnected)requestNode.textContent=error.message}
      };
    }
  }
  function render(){
    const body=$('timingBody');
    $('timingSave').hidden=false;
    $('timingCSV').hidden=!result.ranges;
    if(!result.ranges){
      body.innerHTML=grid(['Date','Status'],[...result.failures,...result.days].map(d=>'<tr>'+text(d.date)+text(d.reason||d.status)+'</tr>'));
      return;
    }
    const options=thresholds.map(p=>'<option>'+p+'</option>').join('');
    body.innerHTML='<div class="ev-options"><label>Population<select id="timingPop"><option value="barriers">Eligible quotes</option><option value="jobs">All jobs</option></select></label>'+
      '<label>Metric<select id="timingMetric"><option value="latency_ns">Latency</option><option value="wait_ns">Queue wait</option><option value="delay_ns">Extra delay</option></select></label>'+
      '<label>Percentile<select id="timingRank">'+options+'</select></label></div><div id="rankContent"></div>';
    $('timingRank').value=roles.every(role=>result.ranges[role].barriers.latency_ns.p99)?'p99':
      roles.every(role=>result.ranges[role].barriers.latency_ns.p95)?'p95':'p50';
    for(const id of ['timingMetric','timingPop','timingRank'])$(id).onchange=draw;
    draw();
  }
  async function run(file){
    const token=++request;
    const args=[report,inputs,$('calArm').value,$('calRef').value];
    $('timingRun').disabled=$('timingVerify').disabled=true;
    status(file?'Checking the saved bytes…':'Replaying each date…');
    try{
      if(file&&file.size>1024*1024)throw Error('Timing export exceeds 1 MiB.');
      const fresh=file?await model.verify(new Uint8Array(await file.arrayBuffer()),...args):await model.analyze(...args);
      if(token!==request)return;
      result=fresh;
      if(!result.ranges)retain(result);
      render();
      status(!result.ranges?'Timing comparison incomplete. Ranges withheld.':
        (file?'Verified every byte. ':'')+placement('candidate')+' vs '+placement('reference')+' · '+num(result.cost)+' ns service · Modeled times');
    }catch(error){
      if(token===request)status((file?'Verification failed. ':'')+error.message);
    }finally{
      if(token===request)$('timingRun').disabled=$('timingVerify').disabled=false;
    }
  }
  $('timingRun').onclick=()=>run();
  $('timingVerify').onclick=()=>$('timingFile').click();
  $('timingFile').onchange=e=>{const f=e.target.files[0];e.target.value='';if(f)run(f)};
  $('timingCSV').onclick=()=>download('calendar-timing.csv',model.csv(result),'text/csv');
  $('timingSave').onclick=()=>download('calendar-timing.json',JSON.stringify(result),'application/json');
  return {reset,run};
};
