// Private, generated development profiles only. Reconcile the trial inventory
// and recompute summaries before the view can use any imported measurements.
'use strict';
globalThis.TTReplayCost=(()=>{
  const sizes=[65536,524288], strides=[0,16,1];
  const phases=['setup_ns','lead_ns','run_and_join_ns','collect_ns','audit_ns'];
  const buffers=['lookup_bytes','index_bytes','worker_bytes','output_bytes'];
  const metrics=[...phases,'wall_ns','drain_ns','peak_bytes',...buffers];
  const fields=['jobs','stride','null','variant'];
  const trialFields=[...fields,'block','probes',...metrics];
  const key=r=>[r.jobs,r.stride,r.null].join('/');
  const uint=n=>Number.isSafeInteger(n)&&n>=0;
  const pin=p=>typeof p==='string'&&/^[a-f0-9]{64}$/.test(p);
  const sum=(r,names)=>names.reduce((total,k)=>total+r[k],0);
  const require=(ok,msg)=>{if(!ok)throw Error('Replay cost · '+msg)};
  const shape=(r,keys)=>r&&Object.keys(r).length===keys.length&&keys.every(k=>Object.hasOwn(r,k));
  function validate(report,receipt){
    require(report?.schema===1&&report.scope==='synthetic_unpaced'&&report.transfer_qualified===false&&
      shape(report.programs,['current'])&&pin(report.programs.current)&&pin(receipt),'Invalid source or scope.');
    require(Array.isArray(report.trials)&&report.trials.length===72&&
      Array.isArray(report.medians)&&report.medians.length===12,'Incomplete trial inventory.');
    const groups=new Map();
    for(const t of report.trials){
      require(shape(t,trialFields)&&t.variant==='current'&&sizes.includes(t.jobs)&&strides.includes(t.stride)&&
        [0,1].includes(t.null)&&uint(t.block)&&t.block<=5,'Unknown trial.');
      require(metrics.every(k=>k==='peak_bytes'&&t[k]===null||uint(t[k]))&&
        t.peak_bytes!==0&&t.lead_ns===1e6&&t.drain_ns>0&&t.drain_ns<=t.run_and_join_ns&&
        sum(t,phases)<=t.wall_ns,'Impossible clock or memory reading.');
      const count=t.stride===0?0:t.stride===1?t.jobs:Math.floor(t.jobs/31)+Number(t.jobs%31>=16);
      require(t.probes===count&&t.worker_bytes===16*count&&t.output_bytes>=40*count&&
        (t.stride===0?t.output_bytes===0:true)&&
        (t.stride===16?t.lookup_bytes===16*Math.ceil(t.jobs/64)&&t.index_bytes>=4*count:
          t.lookup_bytes===0&&t.index_bytes===0),'Probe allocation disagrees with workload.');
      const id=key(t);
      if(!groups.has(id))groups.set(id,new Map());
      const group=groups.get(id);
      require(!group.has(t.block),'Repeated trial.');
      group.set(t.block,t);
    }
    for(const row of report.medians){
      require(shape(row,[...fields,...metrics])&&row.variant==='current'&&
        ['jobs','stride','null'].every(k=>uint(row[k])),'Invalid summary identity.');
      const group=groups.get(key(row));
      require(group?.size===6,'Duplicate or missing summary.');
      const measured=[1,2,3,4,5].map(i=>group.get(i));
      for(const k of metrics){
        const v=measured.map(t=>t[k]);
        if(buffers.includes(k))require([...group.values()].every(t=>t[k]===row[k]),'Buffer capacity changed.');
        require(row[k]===(v.includes(null)?null:v.sort((a,b)=>a-b)[2]),'Summary differs from measured trials.');
      }
      groups.delete(key(row));
    }
    require(groups.size===0,'Incomplete summary inventory.');
  }
  function csv(data){
    validate(data.cost,data.cost_receipt_sha256);
    const lines=[['receipt_sha256','executable_sha256',...trialFields].join(',')];
    for(const r of data.cost.trials){
      lines.push([data.cost_receipt_sha256,data.cost.programs.current,...trialFields.map(k=>r[k])].join(','));
    }
    return lines.join('\n')+'\n';
  }
  function view(data,state,{card,note,integer,choose,grid,row,text}){
    const report=data.cost;
    if(!report)return '';
    const matches=t=>t.jobs===Number(state.costJobs)&&t.null===Number(state.costNull);
    const selected=report.trials.filter(t=>matches(t)&&t.stride===Number(state.costStride));
    const measured=selected.filter(t=>t.block).sort((a,b)=>a.wall_ns-b.wall_ns||a.block-b.block);
    const t=state.costTrial==='median'?measured[2]:selected.find(t=>t.block===Number(state.costTrial));
    const ms=n=>(n/1e6).toFixed(3)+' ms';
    const mib=n=>n===null?'Unavailable':(n/1048576).toFixed(2)+' MiB';
    const names=['Setup','Start lead','Run and join','Merge','Audit','Other'];
    const values=[...phases.map(k=>t[k]),t.wall_ns-sum(t,phases)];
    const leg=values.map((v,i)=>'<div><i class="cost-'+i+'"></i>'+names[i]+'<strong>'+ms(v)+'</strong></div>').join('');
    const bars=values.map((v,i)=>'<i class="cost-'+i+'" style="width:'+v/t.wall_ns*100+'%"></i>').join('');
    const summary=report.medians.filter(matches).map(r=>row([
      text(r.stride===1?'Full':r.stride===16?'Sampled':'Off'),text(ms(r.wall_ns)),text(ms(r.collect_ns)),
      text(mib(r.lookup_bytes)),text(mib(r.index_bytes)),text(mib(r.worker_bytes)),text(mib(r.output_bytes)),
      text(mib(r.peak_bytes))]));
    return card('Replay cost',
      '<div class="ev-options cost-options">'+
      choose('costJobs','Jobs',sizes.map(n=>[String(n),integer(n)]),state.costJobs)+
      choose('costNull','Consumer',[['0','Book updates'],['1','Null consumer']],state.costNull)+
      choose('costStride','Probes',[['0','Off'],['16','Every 16th ordinal'],['1','Full']],state.costStride)+
      choose('costTrial','Run',[['median','Median wall time'],['0','Warmup'],...[1,2,3,4,5].map(i=>[String(i),'Trial '+i])],state.costTrial)+
      '<button id="costExport">Export 72 trials</button></div>'+
      '<div class="cost-detail" aria-live="polite"><div class="cost-title"><strong id="costTime">'+ms(t.wall_ns)+
      '</strong><span>'+(t.block?'Trial '+t.block:'Warmup')+' · '+integer(t.probes)+' probes · '+mib(sum(t,buffers))+
      ' timing buffers</span></div><div class="cost-bar" aria-hidden="true">'+bars+'</div><div class="cost-legend">'+leg+'</div></div>'+
      note('Run and join includes '+ms(t.drain_ns)+' through worker drain. Other covers the rest of the call, including cleanup. The median view selects a single measured trial.')+
      grid(['Probes','_Wall','_Merge','_Lookup','_Indexes','_Workers','_Output','_Peak RSS'],summary)+
      note('Each column shows its own median from five fresh processes, excluding warmup. Peak RSS includes the entire process. The four timing buffers are already part of its memory footprint.')+
      note('This separate unpaced fixture uses two workers. Source ordinal gaps affect sampling. These trials cannot qualify hardware transfer.'),
      'Synthetic · unpaced');
  }
  return {validate,csv,view};
})();
