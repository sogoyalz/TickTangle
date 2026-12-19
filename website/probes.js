// Development-only hardware review. Recompute all decisions from the supplied
// capacities before displaying or exporting them. Raw timing verification stays offline.
'use strict';
globalThis.TTProbes=(()=>{
  const schedules=['aligned','staggered'], launches=['baseline','repeat'], strides=[0,16,1];
  const check=(ok,issue)=>{if(!ok)throw Error('Hardware review · '+issue)};
  const positive=n=>Number.isSafeInteger(n)&&n>0;
  const same=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((v,i)=>v===b[i]);
  const isPin=p=>typeof p==='string'&&/^[a-f0-9]{64}$/.test(p);
  function assess(cell){
    const g=cell.gate;
    check(cell.trials===66&&Array.isArray(cell.failed_trials)&&positive(cell.epsilon_ns),
      'Invalid trial counts or clock resolution.');
    if(cell.failed_trials.length){
      const seen=new Set();
      for(const t of cell.failed_trials){
        const key=[t.pair,t.paced,t.stride].join('/');
        check(Number.isInteger(t.pair)&&t.pair>=0&&t.pair<=10&&[0,1].includes(t.paced)&&
          strides.includes(t.stride)&&typeof t.status==='string'&&t.status.length&&t.status!=='ok'&&
          !seen.has(key),'Invalid or repeated failed trial.');
        seen.add(key);
      }
      check(g.reason==='incomplete trial'&&g.qualified===false&&same(cell.reasons,[g.reason])&&
        !('median_capacity' in g)&&!('change_vs_off' in g)&&!('worst_lag_ns' in g),
        'Failed trials cannot have capacity estimates.');
      return null;
    }
    check(!('reason' in g)&&g.lag_budget_ns===25000&&Number.isSafeInteger(g.worst_lag_ns)&&
      g.worst_lag_ns>=0,'Invalid producer lag or budget.');
    const rates=g.median_capacity, delta=g.change_vs_off;
    check(rates&&delta&&same(Object.keys(rates),['0','1','16'])&&same(Object.keys(delta),['1','16'])&&
      strides.every(k=>Number.isFinite(rates[k])&&rates[k]>0),'Missing or invalid probe capacities.');
    const reasons=[];
    if(g.worst_lag_ns>=25000)reasons.push('producer lag');
    for(const k of [16,1]){
      const change=rates[k]/rates[0]-1;
      check(Number.isFinite(delta[k])&&change===delta[k],'Capacity change disagrees with measured rates.');
      if(Math.abs(change)>.05)reasons.push(k===1?'full overhead':'sampled overhead');
    }
    check(same(cell.reasons,reasons)&&g.qualified===(reasons.length===0),'Gate decision disagrees with measurements.');
    return rates;
  }
  function validate(data){
    check(data.kind==='hardware'&&data.schema===1&&data.scope==='synthetic_repeat'&&
      data.transfer_qualified===false&&data.host?.decision==='development_only'&&
      ['controlled','exclusive_cores_verified','counters_verified'].every(key=>data.host[key]===false),
      'Expected a development host with transfer withheld.');
    check(positive(data.elapsed_ns)&&data.elapsed_ns>=60e9&&
      ['host_sha256','review_sha256','attempt_sha256'].every(k=>isPin(data[k])),
      'Incomplete repeat interval or provenance.');
    check(Array.isArray(data.gates)&&data.gates.length===16,'Expected all 16 gate cells.');
    if(Object.hasOwn(data,'cost')||Object.hasOwn(data,'cost_receipt_sha256')){
      TTReplayCost.validate(data.cost,data.cost_receipt_sha256);
    }
    if(Object.hasOwn(data,'warmup')||Object.hasOwn(data,'warmup_receipt_sha256')){
      TTWarmup.validate(data);
    }
    const seen=new Set(), bands=new Map();
    for(const c of data.gates){
      const run=[c.schedule,c.launch].join('/'), key=[run,c.arm,c.null].join('/');
      check(schedules.includes(c.schedule)&&launches.includes(c.launch)&&[0,1].includes(c.arm)&&
        [0,1].includes(c.null)&&!seen.has(key),'Invalid or duplicate comparison.');
      seen.add(key);
      check(!bands.has(run)||bands.get(run)===c.epsilon_ns,'Inconsistent clock resolution.');
      bands.set(run,c.epsilon_ns);
      assess(c);
    }
    for(const name of launches){
      const runs=data.diagnostics?.[name];
      check(Array.isArray(runs)&&runs.length===2&&schedules.every(s=>runs.some(r=>r.schedule===s)),
        'Missing schedule diagnostics.');
      for(const run of runs){
        check(Array.isArray(run.pairs)&&run.pairs.length===10&&run.pairs.every((p,i)=>p.pair===i+1)&&
          Array.isArray(run.residuals)&&run.residuals.length===2,'Incomplete paired diagnostics.');
      }
    }
  }
  function csv(data,pin){
    validate(data);
    check(isPin(pin),'Missing evidence pin.');
    const lines=['payload_sha256,schedule,launch,arm,consumer,trials,failed_trials,off_jobs_s,sampled_jobs_s,full_jobs_s,sampled_change,full_change,worst_p99_lag_ns,lag_budget_ns,gate_failures,transfer_qualified'];
    for(const c of data.gates){
      const rates=assess(c),g=c.gate;
      lines.push([pin,c.schedule,c.launch,c.arm?'B':'A',c.null?'null':'book',c.trials,c.failed_trials.length,
        ...strides.map(k=>rates?.[k]),g.change_vs_off?.[16],g.change_vs_off?.[1],g.worst_lag_ns,
        25000,c.reasons.join(' | ')||'pass',false].join(','));
    }
    return lines.join('\n')+'\n';
  }
  return {validate,assess,csv};
})();
