'use strict';

globalThis.TTHandoff = ({$,esc,text,row,count,rate,integer,grid,card,note,choose,metrics,metric}) => {
  function capacity(gated,state){
    const selected=gated.filter(c=>c.arm===Number(state.arm)&&c.null===Number(state.consumer));
    const peak=Math.max(1,...selected.flatMap(c=>Object.values(c.gate.median_capacity||{})));
    function chart(launch){
      const cell=selected.find(c=>c.launch===launch);
      const rates=TTProbes.assess(cell);
      const title='<h3>'+(launch==='baseline'?'Baseline':'Repeat')+'</h3>';
      if(!rates)return '<div>'+title+note('Capacity withheld · '+cell.failed_trials.length+' failed trials')+'</div>';
      const bars=[[0,'Off'],[16,'1 in 16'],[1,'Full']].map(([k,label])=>{
        const delta=cell.gate.change_vs_off[k];
        const labelDelta=k?(delta>0?'+':'')+rate(delta*100)+'%':'Reference';
        const stateClass=k===0?'ref':(Math.abs(delta)>.05?'fail':'ok');
        return '<div class="probe-line '+stateClass+'" data-stride="'+k+'">'+
          '<span>'+label+'</span><span class="probe-track" aria-hidden="true"><i style="width:'+
          (rates[k]/peak*100)+'%"></i></span><strong title="'+integer(Math.round(rates[k]))+' jobs/s">'+
          rate(rates[k]/1e6)+' M</strong><span>'+labelDelta+'</span></div>';
      }).join('');
      const lag=cell.gate.worst_lag_ns;
      return '<div>'+title+bars+'<p>Worst paced p99 issue lag · <strong class="'+(lag>=25000?'down':'up')+
        '">'+integer(lag)+' ns</strong></p><p>'+esc(cell.reasons.length?'Failed checks · '+cell.reasons.join(', '):'All checks passed for this cell')+'</p></div>';
    }
    return card('Probe cost by launch','<div class="ev-options probe-options">'+
      choose('hwArm','Placement',[['0','A · packed'],['1','B · split']],state.arm)+
      choose('hwConsumer','Consumer',[['0','Book updates'],['1','Null consumer']],state.consumer)+
      '<button id="hwExport">Export all 16 cells</button></div>'+
      '<div class="probe-charts" aria-live="polite">'+chart('baseline')+chart('repeat')+'</div>'+
      note('Bars show median unpaced throughput in millions of jobs per second on one scale. Changes use each launch’s probes-off rate. The null consumer skips book updates to isolate queue and timing work.')+
      note('A change beyond ±5% fails the capacity check. Paced issue lag must stay below 25,000 ns. Decisions use unrounded values.'),esc(state.schedule));
  }
  function hardware(data,state){
    const host=data.host, launch=state.launch, schedule=state.schedule;
    const gated=data.gates.filter(g=>g.schedule===schedule);
    const current=data.diagnostics[launch].find(d=>d.schedule===schedule);
    const failures=data.gates.filter(cell=>cell.reasons.length);
    const gates=gated.map(cell=>{
      const percentage=stride=>Number.isFinite(cell.gate.change_vs_off?.[stride])?
        rate(100*cell.gate.change_vs_off[stride])+'%':'—';
      return row([text(cell.launch),text(cell.arm===0?'A · packed':'B · split'),text(cell.null?'Null':'Book'),
        count(cell.trials),count(cell.failed_trials.length),count(cell.gate.worst_lag_ns),text(percentage(16)),
        text(percentage(1)),text(cell.reasons.join(', ')||'Pass')]);
    });
    const pairs=current.pairs.map(p=>row([count(p.pair),count(p.exposure),count(p.rescues),count(p.harms),
      count(p.net),count(p.model_net),count(p.lag_change_ns),text(p.band?.join(' / ')||p.invalid?.join(' / '))]));
    const residual=current.residuals.map(r=>row([text(r.arm?'B · split':'A · packed'),count(r.runs),count(r.median_ns),
      text(r.range_ns?.map(integer).join(' to '))]));
    const dropped=gated.flatMap(cell=>cell.failed_trials.map(trial=>row([text(cell.launch),
      text(cell.arm?'B · split':'A · packed'),text(cell.null?'Null':'Book'),text(trial.pair||'Warmup'),
      text(trial.paced?'Paced':'Unpaced'),count(trial.stride),text(trial.status)])));
    return metrics([metric('Host',esc(host.system)+' '+esc(host.machine),integer(host.logical_cpus)+' logical CPUs'),
      metric('Elapsed wait',rate(data.elapsed_ns/1e9)+' s','Before repeat launch'),
      metric('Failed gate cells',integer(failures.length)+' / '+integer(data.gates.length),'Both schedules and launches'),
      metric('Transfer decision','Withheld','Controlled research host required')])+
      '<div class="panel ev-options bt-filters"><a href="#boundary">Inspect queue timeline →</a><span>Follow warm-up jobs through dispatch, handoff and service.</span></div>'+
      TTReplayCost.view(data,state,{card,note,integer,choose,grid,row,text})+
      TTWarmup.view(data,state,{card,choose,grid,row,text,count,note,integer})+
      card('Host preflight',note(esc(host.reasons.join('. '))+'.')+
        grid(['Requirement','State'],[row([text('Exclusive cores'),text('Unverified')]),
          row([text('Counter access'),text('Unverified')]),row([text('Host classification'),text('Development only')])]))+
      '<div class="panel ev-options">'+choose('hwSchedule','Schedule',[['aligned','Aligned'],['staggered','Staggered']],schedule)+
        choose('hwLaunch','Pair details',[['baseline','Baseline'],['repeat','Repeat']],launch)+'</div>'+
      capacity(gated,state)+
      card('Baseline and repeat gates',grid(['Launch','Placement','Consumer','_Trials','_Failed trials','_Worst p99 lag (ns)','Sampled change','Full change','Gate failures'],gates)+
        note('Each cell compares the sampled and full probe capacity with probes off. The gates require absolute changes of at most 5% and worst paced p99 lag below 25,000 ns.'))+
      card('Failed trial inventory', grid(['Launch','Placement','Consumer','Pair','Pacing','_Probe stride','Status'],dropped,'No failed trials for this schedule.'))+
      card('Machine and model outcomes',grid(['_Pair','_Eligible','_Rescues','_Harms','_Measured net','_Modeled net','_p99 lag change (ns)','Band min / observed / max'],pairs)+
        note('Net compares split with packed. The same synthetic exposure recurs across both launches. The measurements are exploratory when a gate fails.'),esc(launch))+
      card('Finish residuals',grid(['Placement','_Usable pairs','_Median (ns)','Range (ns)'],residual)+
        note('Each observation is one trial’s median measured finish minus its modeled finish. Both clocks are relative to the window origin.'),esc(schedule))+
      card('Provenance',note('Host SHA-256 · '+esc(data.host_sha256))+note('Repeat attempt SHA-256 · '+esc(data.attempt_sha256))+
        note('Reconstructed review SHA-256 · '+esc(data.review_sha256)));
  }

  const {fixtures}=TTRivals;
  function clocks(jobs,removed) {
    let worker=0;
    const isolated=new Map();
    const result=[];
    for(const [symbol,arrival,cost] of jobs){
      if(removed.has(symbol)) continue;
      const start=Math.max(worker,arrival);
      const own=Math.max(isolated.get(symbol)||0,arrival)+cost;
      worker=start+cost;
      isolated.set(symbol,own);
      result.push({symbol,arrival,cost,start,worker,own});
    }
    return result;
  }
  function examples(state){
    const fixture=fixtures[state.example], removed=new Set(state.removed);
    const rows=clocks(fixture.jobs,removed), original=clocks(fixture.jobs,new Set()).at(-1);
    const target=rows.at(-1), deadline=fixture.deadline, unit=fixture.unit;
    const rivals=[...new Set(fixture.jobs.map(([symbol])=>symbol).filter(s=>s!=='A'))];
    const classification=target.worker<deadline?'On time':target.own>=deadline?'Intrinsic':'Recoverable';
    return card('Check the FIFO arithmetic','<div class="ev-options">'+choose('handoffExample','Example',
      Object.entries(fixtures).map(([id,f])=>[id,id+' · '+f.title]),state.example)+
      '<button id="editFixture">Open FIFO editor</button>'+rivals.map(r=>'<label><input type="checkbox" data-handoff-rival="'+r+'" '+(removed.has(r)?'checked':'')+'> Remove '+r+'</label>').join('')+'</div>'+
      metrics([metric('Shared finish',integer(target.worker)+' '+unit,'Originally '+original.worker+' '+unit),
        metric('Isolated finish',integer(target.own)+' '+unit,'Only A’s own work'),metric('Deadline',integer(deadline)+' '+unit,'Equality expires'),
        metric('Outcome',classification,'Effect of selected removals')])+
      grid(['Instrument','_Arrival','_Service','_Start','_Shared finish','_Isolated finish'],rows.map(r=>
        row([text(r.symbol),count(r.arrival),count(r.cost),count(r.start),count(r.worker),count(r.own)])))+
      note('For each row, start at the later of arrival or previous finish. Add service to get finish. In isolation, use the previous finish for that symbol. A’s last update is the target.'),esc(unit));
  }
  function portfolio(data,state){
    const walkthrough=examples(state);
    if(!data) return walkthrough;
    const fileRows=Object.entries(data.files).map(([name,hash])=>row([text(name),text(hash)]));
    const builds=data.builds||[];
    const comparison=builds.length?card('Clean build comparison',
      grid(['System','C++ compiler','Python','_CTest passed','_Unit tests passed','Review SHA-256'],builds.map(b=>
        row([text(b.system),text(b.compiler),text(b.python),count(b.ctest),count(b.python_tests),text(b.review_sha256)])))+
      note('Each build used the same source manifest. The comparison covers the deterministic files. Machine timings and storage observations vary by run.')):'';
    const reviewRows=[
      row([text('Generated-input study'),text('Reconstructed manuscript and figures')]),
      row([text('Source audit'),text(Object.entries(data.source_counts).map(([key,n])=>integer(n)+' '+key.replaceAll('_',' ')).join(' · '))]),
      row([text('Build environments'),text(data.rerun.same_environment?'Same environment':'Different environments')]),
      row([text('Executable hashes'),text(data.rerun.same_programs?'Identical':'Different')]),
      row([text('Independent review'),text('Pending')]),
      row([text('Distribution clearance'),text('Pending')])
    ];
    return metrics([metric('Matching outputs',integer(data.rerun.matching_files),integer(builds.length||2)+' clean synthetic builds'),
      metric('Manuscript files',integer(fileRows.length),'Reconstructed from receipts'),
      metric('Primary criteria',data.summary.practical_pass===null?'Unresolved':data.summary.practical_pass?'Met':'Unmet','Generated study'),
      metric('Review status','Private','Owner records and self-review')])+
      card('Evidence and limitations',grid(['Item','Recorded result'],reviewRows)+
        note('Generated fixtures cover the published examples and frozen analysis workflow. Market validation, controlled-host transfer and distribution rights require separate evidence.'))+
      comparison+walkthrough+
      card('Manuscript inventory',grid(['File','SHA-256'],fileRows)+
        note('Paper SHA-256 · '+esc(data.paper_sha256))+note('Source SHA-256 · '+esc(data.source_sha256)));
  }
  function bindWalkthrough(state,update){
    for(const item of $('portfolio').querySelectorAll('[data-handoff-rival]')){
      item.onchange=()=>{
        const rival=item.dataset.handoffRival;
        state.removed=item.checked?[...state.removed,rival]:state.removed.filter(key=>key!==rival);
        update();
        $('portfolio').querySelector('[data-handoff-rival="'+rival+'"]').focus({preventScroll:true});
      };
    }
  }
  return {hardware,portfolio,bindWalkthrough};
};
