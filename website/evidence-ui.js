'use strict';

globalThis.TTEvidence = ({$,esc,num,table,download}) => {
  const reports = new Map();
  const options = new Map();
  const summaries = {
    boundary: 'Inspect the jobs around measurement start. Full instrumentation, synthetic inputs and local clocks.',
    hardware: 'Repeatability, probe gates and host preflight for the synthetic native run.',
    portfolio: 'Walk through the queue model and check the private reproduction records.',
    native: 'Synthetic native runs measure pacing, probe overhead and completion on the launch host.',
    study: 'Synthetic sessions follow the frozen CPU versus stable hash protocol. Dates identify fixtures.'
  };
  const limits = 24 * 1024 * 1024;
  const status = label => '<span class="ev-status '+(['valid','qualified','ok'].includes(label)?'up':'')+'">'+esc(label.replaceAll('_',' '))+'</span>';
  const integer = value => Number.isFinite(value) ? num(value) : '—';
  const rate = value => Number.isFinite(value) ? value.toFixed(2) : '—';
  const count = value => '<td class="num">'+integer(value)+'</td>';
  const decimal = value => '<td class="num">'+rate(value)+'</td>';
  const range = value => value ? value.map(rate).join(' to ') : '—';
  const text = value => '<td>'+esc(value ?? '—')+'</td>';
  const row = cells => '<tr>'+cells.join('')+'</tr>';
  const card = (title,body,detail='') => '<section class="panel"><div class="panelHead"><h2>'+title+'</h2>'+
    (detail?'<small>'+detail+'</small>':'')+'</div>'+body+'</section>';
  const grid = (headers,rows,noRows) => '<div class="scroll ev-table" role="group" aria-label="Table" tabindex="0">'+table(headers,rows,noRows)+'</div>';
  const metric = (key,value,detail='') => '<div><small>'+key+'</small><strong>'+value+'</strong><small>'+detail+'</small></div>';
  const metrics = cells => '<div class="labMetrics">'+cells.join('')+'</div>';
  const note = value => '<p class="note">'+value+'</p>';
  const choose = (id,label,entries,value) => '<label>'+label+' <select id="'+id+'">'+
    entries.map(([k,n])=>'<option value="'+esc(k)+'" '+(k===value?'selected':'')+'>'+esc(n)+'</option>').join('')+'</select></label>';
  const probes = value => value===0?'Off':value===1?'Full':'1 / '+integer(value);
  const workerLabel = value => value===0?'A · packed':'B · split';

  function assert(check,message) {
    if(!check) throw Error(message);
  }
  async function parse(record,kind,pin) {
    assert(record && typeof record.payload==='string' && record.payload.length<=limits,
      'Expected a TickTangle evidence export.');
    assert(/^[a-f0-9]{64}$/.test(pin) && record.sha256===pin,'Use the SHA-256 printed by the evidence exporter.');
    assert(globalThis.crypto?.subtle,'SHA-256 requires a modern browser with Web Crypto.');
    const hash = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(record.payload));
    const actual = Array.from(new Uint8Array(hash),v=>v.toString(16).padStart(2,'0')).join('');
    assert(actual===pin,'Evidence payload differs from its pin.');
    const data = JSON.parse(record.payload);
    assert(data.kind===kind && data.schema===1, 'Evidence belongs to a different workspace or version.');
    if(kind==='native') {
      assert(data.scope==='synthetic_development' && Array.isArray(data.schedules) &&
        data.schedules.map(s=>s.schedule).join(',')==='aligned,staggered', 'Unknown native report.');
    } else if(kind==='boundary') {
      TTBoundary.validate(data);
    } else if(kind==='hardware') {
      TTProbes.validate(data);
    } else if(kind==='portfolio') {
      assert(data.scope==='private_synthetic_handoff' && data.release_authorized===false &&
        data.rerun && data.files, 'Unknown handoff report.');
      if(data.builds!==undefined) {
        const valid=n=>Number.isSafeInteger(n)&&n>0;
        assert(Array.isArray(data.builds)&&data.builds.length>=2&&Array.isArray(data.review_sha256)&&
          data.builds.length===data.review_sha256.length&&new Set(data.review_sha256).size===data.builds.length&&
          data.builds.every((b,i)=>b.review_sha256===data.review_sha256[i]&&/^[a-f0-9]{64}$/.test(b.review_sha256)&&
            [b.system,b.compiler,b.python].every(x=>typeof x==='string'&&x.length>0)&&
            valid(b.ctest)&&valid(b.python_tests)), 'Incomplete build comparison.');
      }
    } else {
      assert(data.scope==='synthetic' && typeof data.verified==='boolean' && Array.isArray(data.settings) &&
        Array.isArray(data.dates) && Array.isArray(data.training) && data.report,'Unknown paired study.');
    }
    return data;
  }
  function header(kind,record,data) {
    return '<section class="panel ev-controls"><div><h2>'+ ({boundary:'Warm-up evidence',native:'Native evidence',study:'Study evidence',hardware:'Hardware evidence',portfolio:'Reproduction evidence'}[kind])+'</h2>'+
      '<p>'+summaries[kind]+'</p></div><div class="row filters"><button id="'+kind+'Open">Open verified export</button>'+
      (data?'<button id="'+kind+'Save">Save a copy</button>':'')+
      '<input id="'+kind+'File" hidden type="file" accept=".json"></div><div class="ev-pin" id="'+kind+'Import" hidden>'+
      '<label>Evidence SHA-256<input id="'+kind+'Pin" autocomplete="off" spellcheck="false" placeholder="Paste the exporter’s 64-character pin"></label><button id="'+kind+'Choose">Choose JSON</button>'+
      '</div><p role="status" class="ev-status-text" id="'+kind+'Status"></p>'+
      (record?'<small class="pin">Payload SHA-256 · '+esc(record.sha256)+'</small>':'')+'</section>';
  }
  function native(data,state) {
    const schedule = data.schedules.find(item=>item.schedule===state.schedule) || data.schedules[0];
    const base = '<div class="panel ev-options">'+choose('evSchedule','Schedule',data.schedules.map(s=>[s.schedule,s.schedule]),schedule.schedule)+
      status(schedule.status)+'</div>';
    if(!schedule.trials) return base+card('Launch failed',note(esc(schedule.reason)));
    const {trials,clock,gates,plan,outcomes,bounds} = schedule;
    const complete = trials.filter(t=>t.status==='ok').length;
    const clockStep = integer(clock.min_positive_step_ns)+' ns';
    const caps = Object.entries(gates).map(([key,g])=>{
      const [arm,consumer]=key.split('/').map(Number);
      const change = stride => Number.isFinite(g.change_vs_off?.[stride]) ? rate(100*g.change_vs_off[stride])+'%' : '—';
      const reasons=[];
      if(g.reason) reasons.push(g.reason);
      if(g.worst_lag_ns>=g.lag_budget_ns) reasons.push('Lag budget');
      if(Object.values(g.change_vs_off||{}).some(value=>Math.abs(value)>plan.max_bias)) reasons.push('Probe overhead');
      return row([text(workerLabel(arm)),text(consumer?'Null':'Book'),count(Math.round(g.median_capacity?.[0])),
        text(change(16)),text(change(1)),count(g.worst_lag_ns),text(g.qualified?'Pass':reasons.join(' · '))]);
    });
    const pairs = outcomes.map(p=>{
      const b=bounds.find(q=>q.pair===p.pair);
      return row([count(p.pair),text(p.invalid?.join(' / ') ?? 'paired'),count(p.exposure),count(p.rescues),
        count(p.harms),count(p.net),count(p.model_net),text(b?.net?.map(integer).join(' / '))]);
    });
    const filtered = trials.filter(t=> (state.pace==='all'||String(t.paced)===state.pace) &&
      (state.consumer==='all'||String(t.null)===state.consumer) && (state.probes==='all'||String(t.stride)===state.probes) &&
      (!state.failed || t.status!=='ok'));
    const roster = filtered.map(t=>row([text(t.pair || 'Warmup'),text(t.position+1),text(workerLabel(t.arm)),
      text(t.paced?'Paced':'Unpaced'),text(t.null?'Null':'Book'),text(probes(t.stride)),'<td>'+status(t.status)+'</td>',
      count(t.planned),count(t.attempted),count(t.published),count(t.completed),count(t.probes),
      count(t.exploratory_lag_p99_ns),count(t.failed_index==null?null:Number(t.failed_index))]));
    return base+metrics([
      metric('Trial records',integer(trials.length),'Warmups and measured trials'),
      metric('Completed',integer(complete),integer(trials.length-complete)+' failed'),
      metric('Clock step',clockStep,integer(clock.samples)+' samples'),
      metric('Deadline band','±'+integer(schedule.epsilon_ns)+' ns','Diagnostic clock uncertainty')
    ])+ card('Probe overhead & producer lag',grid(['Placement','Consumer','_Off jobs/s','Sampled change','Full change','_Worst p99 lag (ns)','Gate'],caps)+
      note('Capacity is measured unpaced. The paced-lag budget is '+integer(plan.lag_budget_ns)+' ns. Capacity change must be within ±'+
           rate(100*plan.max_bias)+'% of probes off. Failed trials withhold their cell.'),esc(plan.platform))+
      card('Paired deadline diagnostics',grid(['_Pair','Status','_Exposure','_Rescues','_Harms','_Net','_Modeled net','Band min / observed / max'],pairs)+
        note('Book consumer, paced, full probes. Each row compares the split placement with the packed placement on the same quote barriers.'),
        schedule.status==='qualified'?'Synthetic gates passed':'Qualification withheld')+
      card('Trial ledger','<div class="ev-options">'+choose('evPace','Pacing',[['all','All'],['1','Paced'],['0','Unpaced']],state.pace)+
        choose('evConsumer','Consumer',[['all','All'],['0','Book'],['1','Null']],state.consumer)+
        choose('evProbes','Probes',[['all','All'],['0','Off'],['16','Sampled'],['1','Full']],state.probes)+
        '<label><input type="checkbox" id="evFailed" '+(state.failed?'checked':'')+'> Failures only</label> <small>'+
        integer(filtered.length)+' trials</small></div>'+
        grid(['Pair','Order','Placement','Pacing','Consumer','Probes','Status','_Planned','_Attempted','_Published','_Completed','_Samples','_p99 lag (ns)','_Failed index'],roster,'No trials match the filters.'),
        integer(plan.capacity)+' ring slots');
  }
  function countRows(days, labels) {
    return labels.map(label=>{
      const day=days[label], total=day.total;
      return row([text(label),'<td>'+status(day.status)+'</td>',count(total?.eligible),count(total?.censored),
        count(total?.intrinsic),count(total?.hash_p),count(total?.cpu_p),count(total?.rescues),
        count(total?.harms),decimal(total?.net_per_10000)]);
    });
  }
  function study(data,state) {
    const settings=data.settings.map(([w,c])=>[w+'/'+c,w+' workers · '+c+' ns']);
    const selected=state.setting || '2/300';
    const cell=data.report[selected];
    const day=data.dates.includes(state.day)?state.day:data.dates[0];
    const top='<div class="panel ev-options">'+choose('evSetting','Replay setting',settings,selected)+
      (data.verified?choose('evDay','Detail date',data.dates.map(d=>[d,d]),day):'')+
      status(data.verified?'valid':'incomplete')+'</div>';
    const daily=card('Daily paired ledger',grid(['Date','Status','_Eligible','_Censored','_Intrinsic','_Hash recoverable','_CPU recoverable',
      '_Rescues','_Harms','_Net / 10k'],countRows(cell.days,data.dates))+
      data.dates.filter(date=>cell.days[date].reason).map(date=>note(esc(date+' · '+cell.days[date].reason))).join(''));
    if (!data.verified || !cell.summary) return top+daily+note('The equal-day estimate is withheld for an incomplete run. Each attempt has a status or error reason.');
    const s=cell.summary, pooled=s.exposure_weighted, primary=data.report['2/300'];
    const decision=primary.summary?.practical_pass;
    const criteria=primary.summary;
    const positiveDays=data.dates.filter(date=>primary.days[date].total.net_per_10000>0).length;
    const rule=(name,result)=>'<li><span>'+name+'</span><strong>'+result+'</strong></li>';
    const checks='<ul class="ev-checks">'+rule('Mean at least 1 per 10,000',rate(criteria.equal_day_per_10000))+
      rule('Positive on at least two dates',integer(positiveDays)+' of '+data.dates.length)+
      rule('No date worse than −1 per 10,000',rate(criteria.daily_range[0]))+
      rule('No eligible instrument worse than −5 per 10,000',criteria.fairness===null?'Unresolved':criteria.fairness?'Met':'Unmet')+'</ul>';
    const signedValues=data.dates.map(date=>cell.days[date].total.net_per_10000);
    const limit=Math.max(1,...signedValues.map(Math.abs));
    const chart='<div class="ev-chart" role="group" aria-label="Daily CPU improvements in recoverable misses per 10,000">'+
      signedValues.map((value,i)=>{
        const fraction = 50*Math.abs(value)/limit;
        return '<div><span>'+esc(data.dates[i])+'</span><div class="ev-axis"><b class="'+(value>=0?'better':'worse')+
          '" style="left:'+(value>=0?50:50-fraction)+'%;width:'+fraction+'%"></b></div><strong>'+rate(value)+'</strong></div>';
      }).join('')+'</div>';
    const variants=settings.map(([key,label])=>{
      const totals=data.report[key].summary?.exposure_weighted;
      return row([text(label),text(['2/600','2/1000'].includes(key)?'Overload':key==='2/300'?'Primary':'Sensitivity'),
        count(totals?.intrinsic),count(totals?.hash_p),count(totals?.cpu_p),count(totals?.rescues),count(totals?.harms),
        decimal(data.report[key].summary?.equal_day_per_10000)]);
    });
    const q=cell.days[day], original=primary.days[day];
    const timingRows = [];
    for(const arm of ['hash','cpu']) for(const pop of ['jobs','barriers']) for(const quantity of ['wait_ns','latency_ns']){
      const t=q.timings[arm][pop][quantity];
      timingRows.push(row([text(arm==='cpu'?'CPU':'Hash'),text(pop),text(quantity==='wait_ns'?'Queue wait':'Latency'),
        count(t.n),count(t.episodes),...['p50','p95','p99','p99.9','p99.99'].map(percentile=>count(t[percentile]))]));
    }
    const universeRows=[];
    for(const arm of ['hash','cpu']) for (const key of ['targets','training_top_plus_targets','full']){
      const u=original.universe[arm][key];
      universeRows.push(row([text(arm==='cpu'?'CPU':'Hash'),text({
        targets:'Targets only',training_top_plus_targets:'Training top 100 + targets',full:'All symbols'}[key]),
        count(u.jobs),count(u.eligible),count(u.intrinsic),count(u.recoverable)]));
    }
    const symbolSource=state.symbols==='date'?q.symbols:s.symbols;
    const symbolRows=Object.entries(symbolSource).sort(([a,x],[b,y])=>y.eligible-x.eligible || a.localeCompare(b)).map(([symbol,o])=>
      row([text(symbol),count(o.eligible),count(o.hash_p),count(o.cpu_p),count(o.rescues),count(o.harms),decimal(o.net_per_10000)]));
    const blockWidth=state.block || '5';
    const blocks=Object.entries(q.blocks).filter(([key])=>key.startsWith(blockWidth+'/')).sort(([a],[b])=>Number(a.split('/')[1])-Number(b.split('/')[1]));
    const blockRows=blocks.map(([key,r])=>row([count(Number(key.split('/')[1])*Number(blockWidth)),count(r.eligible),count(r.censored),
      count(r.rescues),count(r.harms),decimal(r.net_per_10000)]));
    return top+metrics([
      metric('Equal-day improvement',rate(s.equal_day_per_10000),'Recoverable misses per 10,000'),
      metric('Exposure-weighted',rate(pooled.net_per_10000),integer(pooled.eligible)+' eligible quotes'),
      metric('Rescues / harms',integer(pooled.rescues)+' / '+integer(pooled.harms),'CPU relative to stable hash'),
      metric('Primary criteria',decision===null?'Unresolved':decision?'Met':'Unmet','Generated sessions')
    ])+card('Daily improvement',chart+note('Positive values favor CPU. Daily range '+range(s.daily_range)+'. Each session has equal weight in the primary estimate.'))+
      daily+card('Primary decision checks',checks+note('The fairness threshold requires 10,000 pooled eligible versions for an instrument. The results describe three generated sessions.'))+
      card('Cost & worker sensitivities',grid(['Setting','Role','_Intrinsic','_Hash recoverable','_CPU recoverable','_Rescues','_Harms','_Equal-day / 10k'],variants),
      'Fixed owner maps for cost changes')+
      card('Block stability','<div class="ev-options">'+choose('evBlock','Block size',[['1','1 minute'],['5','5 minutes'],['15','15 minutes']],state.block)+
        '<small>Omit-one-block range across all dates · '+range(s.omit_one_block_range[blockWidth])+'</small></div>'+
        grid(['_Minutes from open','_Eligible','_Censored','_Rescues','_Harms','_Net / 10k'],blockRows,'No nonempty blocks.'),esc(day))+
      card('Workload sensitivity',grid(['Arm','Service population','_Jobs','_Target eligible','_Intrinsic','_Recoverable'],universeRows)+
        note('Fixed target deadlines · Primary setting · Absent targets: '+esc(original.universe.absent_targets.join(', ')||'none')),esc(day))+
      card('Timing distributions',grid(['Arm','Population','Metric','_n','_Groups','_p50','_p95','_p99','_p99.9','_p99.99'],timingRows)+
        note('Times are modeled nanoseconds. Empty tails have insufficient observations beyond the requested rank or too few contributing groups.'),esc(day))+
      card('Instrument exposure','<div class="ev-options">'+choose('evSymbols','Population',[['all','Pooled'],['date','Selected date']],state.symbols)+'</div>'+
        grid(['Symbol','_Eligible','_Hash recoverable','_CPU recoverable','_Rescues','_Harms','_Net / 10k'],symbolRows)+
        note('The primary fairness rule applies to symbols with at least 10,000 pooled eligible quotes.'),state.symbols==='date'?esc(day):'All dates')+
      card('Study provenance',note('Training fixture labels · '+esc(data.training.join(', ')))+
        ['protocol','config','freeze','evaluation'].map(k=>'<p class="note pin">'+k+' SHA-256 · '+esc(data[k+'_sha256'])+'</p>').join(''));
  }
  const addition=TTHandoff({$,esc,text,row,count,rate,integer,grid,card,note,choose,metrics,metric});
  const warsaw=TTWarsawView({$,esc,text,row,count,rate,integer,grid,card,note,choose,metrics,metric,download});
  const timelineUI={$,card,choose,note,integer,grid,row,text,count,download};
  const defaults = {
    boundary:{work:'aligned',map:'0',pair:'1',worker:'all',filter:'pending'},
    hardware:{warmCase:'aligned',warmPair:'1',warmArm:'0',costJobs:'524288',costNull:'0',costStride:'1',costTrial:'median',launch:'repeat',schedule:'aligned',arm:'0',consumer:'0'},
    portfolio:{example:'Audit',removed:[]},
    native:{schedule:'aligned',pace:'all',consumer:'all',probes:'all',failed:false},
    study:{setting:'2/300',day:'',block:'5',symbols:'all'}
  };
  function render(kind) {
    const current=reports.get(kind);
    const state=options.get(kind)||{...defaults[kind]};
    options.set(kind,state);
    const root=$(kind);
    const views={native,study,boundary:(d,s)=>TTBoundary.view(d,s,timelineUI),hardware:addition.hardware,portfolio:addition.portfolio};
    root.innerHTML=header(kind,current?.record,current?.data)+(current||kind==='portfolio'?
      views[kind](current?.data,state):
      '<section class="panel">'+note('Load a locally generated evidence file and its SHA-256 to inspect a run.')+'</section>');
    $(kind+'Open').onclick=()=>{
      const panel=$(kind+'Import');
      panel.hidden=!panel.hidden;
      if(!panel.hidden) $(kind+'Pin').focus();
    };
    if(current) $(kind+'Save').onclick=()=>download(kind+'-evidence.json',JSON.stringify(current.record),'application/json');
    $(kind+'Choose').onclick=()=>{
      if(!/^[a-f0-9]{64}$/.test($(kind+'Pin').value.trim())){
        $(kind+'Status').textContent='Enter the SHA-256 printed by the exporter.';
        return;
      }
      $(kind+'File').click();
    };
    $(kind+'File').onchange=async event=>{
      const file=event.target.files[0], pin=$(kind+'Pin').value.trim(), old=reports.get(kind);
      if(!file) return;
      event.target.value='';
      $(kind+'Choose').disabled=true;
      try{
        assert(file.size<=limits,'Evidence export exceeds the viewer limit.');
        const record=JSON.parse(await file.text());
        const data=await parse(record,kind,pin);
        reports.set(kind,{record,data});
        options.delete(kind);
        render(kind);
      }catch(error){
        if(old) reports.set(kind,old); else reports.delete(kind);
        render(kind);
        $(kind+'Import').hidden=false;
        $(kind+'Pin').value=pin;
        $(kind+'Status').textContent='Import rejected · '+error.message;
      }
    };
    if(kind==='boundary'&&current) TTBoundary.bind(current.data,state,timelineUI);
    const controls=kind==='boundary'?{btWork:'work',btMap:'map',btPair:'pair'}:
      kind==='native'?{evSchedule:'schedule',evPace:'pace',evConsumer:'consumer',evProbes:'probes',evFailed:'failed'}:
      kind==='hardware'?{warmCase:'warmCase',warmPair:'warmPair',warmArm:'warmArm',costJobs:'costJobs',costNull:'costNull',costStride:'costStride',costTrial:'costTrial',hwLaunch:'launch',hwSchedule:'schedule',hwArm:'arm',hwConsumer:'consumer'}:
      kind==='portfolio'?{handoffExample:'example'}:{evSetting:'setting',evDay:'day',evBlock:'block',evSymbols:'symbols'};
    if(kind==='hardware'&&current?.data.warmup){
      $('warmExport').onclick=()=>download('warmup.csv',TTWarmup.csv(current.data),'text/csv');
      document.querySelectorAll('[data-warm]').forEach(button=>button.onclick=()=>{
        state.warmPair=button.dataset.warm;
        const label=button.getAttribute('aria-label');
        render(kind);
        document.querySelector('[data-warm][aria-label="'+label+'"]')?.focus({preventScroll:true});
      });
    }
    if(kind==='hardware'&&current?.data.cost) $('costExport').onclick=()=>download('replay-cost.csv',
      TTReplayCost.csv(current.data),'text/csv');
    if(kind==='hardware'&&current) $('hwExport').onclick=()=>download('probe-capacity.csv',
      TTProbes.csv(current.data,current.record.sha256),'text/csv');
    if(kind==='portfolio') addition.bindWalkthrough(state,()=>render(kind));
    for(const [id,key] of Object.entries(controls)){
      if(!$(id)) continue;
      $(id).onchange=event=>{
        state[key]=id==='evFailed'?event.target.checked:event.target.value;
        if(id==='handoffExample') state.removed=[];
        render(kind);
        $(id)?.focus({preventScroll:true});
      };
    }
  }
  function open(kind) {
    if(kind==='warsaw') return warsaw.open();
    if(!Object.hasOwn(defaults,kind)) return;
    if(!$(kind).children.length) render(kind);
  }
  for(const [kind,record] of Object.entries(globalThis.TT_EVIDENCE||{})){
    if(!Object.hasOwn(defaults,kind)) continue;
    parse(record,kind,record.sha256).then(data=>{
      if(reports.has(kind)) return;
      reports.set(kind,{record,data});
      if($(kind).children.length) render(kind);
    }).catch(error=>{
      if(!$(kind).children.length) render(kind);
      $(kind+'Status').textContent='Bundled evidence rejected · '+error.message;
    });
  }
  return {open};
};
