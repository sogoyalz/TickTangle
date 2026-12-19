// Synthetic native diagnostic. The offline verifier also reconstructs each
// worker summary from the original producer and service timestamps.
'use strict';
globalThis.TTWarmup=(()=>{
  const cases=[['aligned','Aligned'],['staggered','Staggered'],['edge','Last burst at −1 ns']];
  const statuses=['ok','ring_full','worker_error','invalid_timestamp','state_mismatch','missing_completion','incomplete','timestamp_capacity'];
  const uint=n=>Number.isSafeInteger(n)&&n>=0;
  const pin=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
  function check(ok,msg){if(!ok)throw Error('Warm-up check · '+msg)}
  function validate(data){
    const r=data.warmup;
    check(pin(data.warmup_receipt_sha256)&&r?.scope==='synthetic_prefix'&&r.schema===1&&
      r.transfer_qualified===false&&r.order==='0010111100'&&Object.keys(r.cases||{}).length===3,
      'Unexpected scope, order or receipt.');
    for(const [name] of cases){
      const group=r.cases[name],eps=group?.epsilon_ns;
      check(uint(eps)&&eps>0&&Array.isArray(group.trials)&&group.trials.length===44,'Missing runs.');
      group.trials.forEach((t,i)=>{
        const pair=Math.floor(i/4),arm=(pair%2)^Math.floor(i%4/2),position=i%2;
        const length=position^arm^(pair?Number(r.order[pair-1]):0);
        check(t.pair===pair&&t.arm===arm&&t.position===position&&t.prefix_ms===2+2*length&&
          statuses.includes(t.status)&&t.planned===5376+672*(length+1)&&uint(t.published)&&
          uint(t.completed)&&t.completed<=t.published&&t.published<=t.planned&&
          (t.failed_index===null||uint(t.failed_index)&&t.failed_index<t.planned),'Invalid pair or counts.');
        const lane=arm?[42,42]:[66,18];
        check(Array.isArray(t.modeled_ns)&&t.modeled_ns.length===2&&
          lane.every((n,k)=>t.modeled_ns[k]===(name==='edge'?300*n-1:0)),'Model disagrees with burst.');
        if(t.status!=='ok'){
          check(t.workers===null,'Failed trial with measurements.');
          if(t.status==='ring_full')check(t.published===t.failed_index&&t.completed===t.published,'Rejected prefix changed.');
          return;
        }
        check(t.failed_index===null&&t.completed===t.planned&&Array.isArray(t.workers)&&t.workers.length===2,
          'Incomplete successful trial.');
        t.workers.forEach((w,k)=>{
          const m=w.margin_ns;
          check(w.jobs===lane[k]*8*(length+1)&&Number.isSafeInteger(m)&&m<=t.prefix_ms*1e6&&
            Array.isArray(w.unfinished)&&w.unfinished.length===3&&w.unfinished.every(uint),'Invalid worker.');
          const [lo,n,hi]=w.unfinished;
          check(lo<=n&&n<=hi&&hi<=w.jobs&&uint(w.unissued)&&w.unissued<=n&&
            (lo>0)===(m< -eps)&&(n>0)===(m<0)&&(hi>0)===(m<eps),'Inconsistent completion band.');
        });
      });
    }
  }
  function state(t){
    if(!t.workers)return 'Invalid';
    if(t.workers.some(w=>w.unfinished[0]))return 'Busy';
    return t.workers.some(w=>w.unfinished[2])?'Near':'Clear';
  }
  function view(data,s,{card,choose,grid,row,text,count,note,integer}){
    if(!data.warmup)return '';
    const g=data.warmup.cases[s.warmCase],pair=Number(s.warmPair);
    const selected=g.trials.filter(t=>t.arm===Number(s.warmArm));
    const measured=selected.filter(t=>t.pair);
    const paired=Array.from({length:10},(_,i)=>measured.filter(t=>t.pair===i+1));
    const clear=paired.filter(p=>p.every(t=>state(t)==='Clear')).length;
    const invalid=paired.filter(p=>p.some(t=>state(t)==='Invalid')).length;
    const controls=choose('warmCase','Workload',cases,s.warmCase)+
      choose('warmArm','Placement',[['0','A · packed'],['1','B · split']],s.warmArm)+
      choose('warmPair','Pair',Array.from({length:11},(_,i)=>[String(i),i?String(i):'Unscored']),s.warmPair);
    const rows=[2,4].map(ms=>'<div class="warm-line"><b>'+ms+' ms</b>'+paired.map((p,i)=>{
      const result=state(p.find(t=>t.prefix_ms===ms));
      return '<button type="button" data-warm="'+(i+1)+'" class="warm-'+result+'" aria-pressed="'+
        (pair===i+1)+'" aria-label="Pair '+(i+1)+', '+ms+' ms, '+result+'"><span>'+(i+1)+
        '</span><strong>'+result+'</strong></button>';
    }).join('')+'</div>').join('');
    const detail=selected.filter(t=>t.pair===pair).flatMap(t=>[0,1].map(k=>{
      const w=t.workers?.[k];
      return row([text(t.prefix_ms+' ms · '+(t.position?'second':'first')),text('W'+k),
        text(w?(w.margin_ns>=0?'Clear by ':'Late by ')+integer(Math.abs(w.margin_ns))+' ns':t.status),
        text(w?w.unfinished.join(' / '):'—'), count(w?.unissued), count(t.modeled_ns[k])]);
    }));
    const intro=s.warmCase==='edge'?'The last 84 jobs arrive 1 ns before measurement. ':
      s.warmCase==='aligned'?'All four books receive the last burst 250 μs before measurement. ':
      'The final four bursts arrive 250, 200, 150 and 100 μs before measurement. ';
    return card('Was the queue clear when measurement began?',
      '<div class="ev-options cost-options">'+controls+'<button id="warmExport">Export 132 trials</button></div>'+
      note(intro+'Each pair replays the same 5,376 measured updates after two warm-up lengths. Full timestamps can slow these runs.')+
      '<div class="warm-chart"><div class="warm-summary"><strong id="warmTotal">'+clear+
      ' / 10 pairs clear at both lengths</strong><span>'+invalid+' invalid pairs · ±'+integer(g.epsilon_ns)+' ns clock band</span></div>'+
      rows+'</div>'+note('Select a pair to inspect both lengths. Clear means both workers finished all prior jobs by the start of the clock band. Busy means at least one job finished after it. Near marks uncertain cases.')+
      '<div class="warm-detail">'+grid(['History · order','Worker','Last prior finish','Unfinished min / observed / max','_Unissued','_Model carry (ns)'],detail)+'</div>'+
      note('Unfinished counts include jobs the producer had yet to attempt at the boundary. The range shifts the boundary by the clock band in each direction. Completion exactly at the boundary counts as finished. Model carry uses 300 ns per update. This check alone cannot qualify a replay.'),'Synthetic · 1×');
  }
  function csv(data){
    validate(data);
    const lines=['receipt_sha256,case,pair,placement,position,prefix_ms,status,planned,published,completed,failed_index,epsilon_ns,worker,modeled_ns,jobs,margin_ns,unfinished_min,unfinished,unfinished_max,unissued'];
    for(const [name] of cases){
      const group=data.warmup.cases[name];
      for(const t of group.trials)for(const k of [0,1]){
        const w=t.workers?.[k];
        lines.push([data.warmup_receipt_sha256,name,t.pair,t.arm?'B':'A',t.position,t.prefix_ms,t.status,
          t.planned,t.published,t.completed,t.failed_index,group.epsilon_ns,k,t.modeled_ns[k],w?.jobs,w?.margin_ns,
          ...(w?.unfinished||[null,null,null]),w?.unissued].join(','));
      }
    }
    return lines.join('\n')+'\n';
  }
  return {validate,view,csv,state};
})();
