/* In-memory diagnostics for small development sessions. No results enter the
   training functions. All maps use stable XNAS symbols, never daily locates. */
'use strict';
globalThis.TTLab=(()=>{
  const seed=1729;
  const methods={hash:'Stable hash',random:'Random',volume:'Volume',cpu:'CPU',peak:'Individual peak',
    co_burst:'Co-burst',squared_load:'Squared load'};
  const bytes=value=>new TextEncoder().encode(JSON.stringify(value));
  async function digest(buffer) {
    if(!globalThis.crypto?.subtle) throw Error('SHA-256 unavailable. Open the offline bundle in a modern browser.');
    const raw=await crypto.subtle.digest('SHA-256',buffer);
    return [...new Uint8Array(raw)].map(v=>v.toString(16).padStart(2,'0')).join('');
  }
  async function hashOwners(symbols,w) {
    return new Map(await Promise.all(symbols.map(async s=>{
      const hex=await digest(new TextEncoder().encode(seed+':XNAS:'+s));
      return [s,Number(BigInt('0x'+hex.slice(0,16))%BigInt(w))];
    })));
  }
  // Initial PCG64(1729) state from the project's Python baseline. The
  // supported worker counts all divide 2^64, so no draw requires rejection.
  function generator(){
    let state=260275080868705179941444768562716442507n;
    return ()=>{
      state=BigInt.asUintN(128,state*47026247687942121848144207491837523525n+79125515514428683154904239957670779583n);
      const value=BigInt.asUintN(64,state^(state>>64n)),rot=state>>122n;
      return BigInt.asUintN(64,(value>>rot)|(value<<(64n-rot)));
    };
  }
  function pack(features,w,metric){
    const load=Array(w).fill(0), count=Array(w).fill(0);
    const ordered=[...features].sort((a,b)=>b[metric]-a[metric] ||
      (metric==='peak'?b.work-a.work:0)); // input already sorted by symbol
    return new Map(ordered.map(f=>{
      let best=0;
      for(let j=1;j<w;j++) if(load[j]<load[best] ||
          (load[j]===load[best] && count[j]<count[best])) best=j;
      load[best]+=f[metric];count[best]++;
      return [f.symbol,best];
    }));
  }
  const penalty=(value,h)=>BigInt(Math.max(0,value-h))**2n;
  function greedy(features,w,h){
    const workers=Array.from({length:w},()=>({bins:new Map(),work:0,size:0}));
    const owners=new Map();
    let discriminated=false,objective=0n;
    for(const f of [...features].sort((a,b)=>b.work-a.work)){
      const increments=workers.map(({bins})=>{
        let added=0n;
        for(const [b,x] of f.bins) {
          const prev=bins.get(b)||0;
          added+=penalty(prev+x,h)-penalty(prev,h);
        }
        return added;
      });
      let best=0;
      for(let j=1;j<w;j++){
        const a=workers[j],b=workers[best];
        if(increments[j]<increments[best] || (increments[j]===increments[best] &&
          (a.work<b.work || (a.work===b.work && a.size<b.size)))) best=j;
      }
      discriminated ||= increments.some(v=>v!==increments[best]);
      const dst=workers[best];
      for(const [b,x] of f.bins) dst.bins.set(b,(dst.bins.get(b)||0)+x);
      dst.work+=f.work;dst.size++;
      owners.set(f.symbol,best);
      objective+=increments[best];
    }
    return {owners,objective:String(objective),discriminated};
  }
  function objective(features,owners,h){
    const loads=new Map();
    for(const f of features) {
      const w=owners.get(f.symbol);
      if(!loads.has(w)) loads.set(w,new Map());
      const bins=loads.get(w);
      for(const [b,x] of f.bins) bins.set(b,(bins.get(b)||0)+x);
    }
    let total=0n;
    for(const bins of loads.values()) for(const x of bins.values()) total+=penalty(x,h);
    return String(total);
  }
  function featuresFor(training,cost,h,offset) {
    if(Array.isArray(training)){
      const combined=new Map();
      // Space each session by three days of bins, a multiple of five minutes.
      // Even pre-open jobs and end-of-day clocks cannot collide across dates.
      training.forEach(({data},index)=>{
        const start=index*(3*86400e9/h);
        for(const feature of featuresFor(data,cost,h,offset)){
          const symbol=feature.symbol;
          if(!combined.has(symbol)) combined.set(symbol,{symbol,count:0,work:0,peak:0,bins:new Map()});
          const f=combined.get(symbol);
          f.count+=feature.count;
          f.work+=feature.work;
          f.peak=Math.max(f.peak,feature.peak);
          for(const [bin,value] of feature.bins) f.bins.set(start+bin,value);
        }
      });
      return [...combined.keys()].sort().map(symbol=>combined.get(symbol));
    }
    const open=training.events.find(e=>e.type==='S'&&e.detail==='Market open').t;
    const features=new Map([...training.symbols].sort().map(symbol=>[symbol,{symbol,count:0,work:0,peak:0,bins:new Map()}]));
    for(const job of training.jobs){
      const f=features.get(job.symbol),b=Math.floor((job.t-open-offset)/h);
      const work=(f.bins.get(b)||0)+cost;
      f.bins.set(b,work);
      f.peak=Math.max(f.peak,work);
      f.count++;f.work+=cost;
    }
    return [...features.values()];
  }
  function shifted(features,h,draw=generator()){
    const width=300000000000/h;
    const bound=BigInt(width),limit=(1n<<64n)/bound*bound;
    return features.map(f=>{
      const rotations=new Map(),bins=new Map();
      for(const [b,x] of f.bins){
        const block=Math.floor(b/width);
        if(!rotations.has(block)){
          let value=draw();
          while(value>=limit)value=draw();
          rotations.set(block,Number(value%bound));
        }
        bins.set(block*width+(b-block*width+rotations.get(block))%width,x);
      }
      return {...f,bins};
    });
  }
  async function identity(data) {
    // Relative modeled arrivals catch recompression, a constant clock
    // translation and changed directory ordering of the same workload.
    const t=data.jobs[0].t;
    return {stream:await digest(data.raw),workload:await digest(bytes(data.jobs.map(e=>[e.symbol,e.type,e.t-t])))};
  }
  const validDate=d=>typeof d==='string' && /^\d{4}-\d{2}-\d{2}$/.test(d) && d.slice(0,4)!=='0000' &&
    Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0,10)===d;
  const snapshot=owners=>[...owners].sort(([a],[b])=>a<b?-1:a>b?1:0);
  function freeze(x){
    if(x && typeof x==='object') {Object.values(x).forEach(freeze); Object.freeze(x)}
    return x;
  }
  async function fit(training,workers,cost,h=100000,offset=0,trainingDate=null) {
    if(![1,2,4,8].includes(workers)||!Number.isInteger(cost)||cost<1||cost>1000000||
        ![10000,100000,1000000].includes(h)||![0,h/2].includes(offset)) throw Error('Invalid fit settings');
    let source;
    const multi=Array.isArray(training);
    if(multi){
      if(!training.length||training.length>5) throw Error('Choose one to five training dates.');
      source=[];
      for(const {date,data} of training){
        if(!validDate(date)||date<=source.at(-1)?.date) throw Error('Training dates must increase.');
        const id=await identity(data);
        if(source.some(s=>s.stream===id.stream||s.workload===id.workload)) throw Error('Repeated training workload.');
        source.push({date,...id});
      }
      trainingDate=source.at(-1).date;
    }else source=await identity(training);
    const features=featuresFor(training,cost,h,offset);
    const draw=generator();
    const maps={hash:await hashOwners(features.map(f=>f.symbol),workers),
      random:new Map(features.map(f=>[f.symbol,Number(draw()%BigInt(workers))])),
      volume:pack(features,workers,'count'),cpu:pack(features,workers,'work'),peak:pack(features,workers,'peak'),
      co_burst:greedy(features,workers,h).owners,squared_load:greedy(features,workers,0).owners};
    const headroom=Array(workers).fill(h);
    for(const f of features) headroom[maps.peak.get(f.symbol)]-=f.peak;
    const controls=[];
    for(const width of [10000,100000,1000000]) for(const shift of [0,width/2]){
      const demand=width===h&&offset===shift?features:featuresFor(training,cost,width,shift);
      const {owners,objective,discriminated}=greedy(demand,workers,width);
      controls.push({width,offset:shift,objective,discriminated,owners:snapshot(owners)});
    }
    const rotated=greedy(shifted(features,h),workers,h);
    controls.push({width:h,offset,rotated:true,objective:rotated.objective,
      discriminated:rotated.discriminated,owners:snapshot(rotated.owners)});
    const config={schema:multi?'viewer-multiday-v1':'viewer-placement-v1',source,trainingDate,seed,venue:'XNAS',workers,cost,h,offset,
      comparators:['hash','cpu'],cpuObjective:objective(features,maps.cpu,h),
      features:features.map(({symbol,count,work,peak})=>({symbol,count,work,peak})),headroom,
      maps:Object.fromEntries(Object.entries(maps).map(([key,val])=>[key,snapshot(val)])),controls};
    return freeze({config,pin:await digest(bytes(config))});
  }
  function paired(reference,run){
    if(reference.scores.length!==run.scores.length||run.timing.size!==reference.timing.size) throw Error('Unmatched populations');
    const counts={eligible:0,censored:0,intrinsic:0,recoverable:0,rescues:0,harms:0};
    const changed=[];
    for(const [i,q] of run.scores.entries()){
      const base=reference.scores[i];
      if(q.event!==base.event||q.next!==base.next||q.own!==base.own||q.reason!==base.reason)
        throw Error('Unmatched quote or isolated timing');
      if(!q.next){ counts.censored++;continue }
      counts.eligible++;
      counts.intrinsic+=Number(q.outcome==='intrinsic');
      counts.recoverable+=Number(q.outcome==='isolation_recoverable');
      const late=clock=>clock.finish>=q.next.t;
      if(late(q)!==late(base)){
        const effect=late(q)?'harms':'rescues';
        counts[effect]++;changed.push({ordinal:q.event.i,symbol:q.event.symbol,effect,delta:base.finish-q.finish});
      }
    }
    counts.rate=counts.eligible?10000*counts.recoverable/counts.eligible:null;
    counts.net=counts.rescues-counts.harms;
    return {...counts,changed};
  }
  async function evaluate(lock,data,replayDate=null) {
    const c=lock.config;
    if(await digest(bytes(c))!==lock.pin) throw Error('Changed placement lock');
    if(c.trainingDate!==null || replayDate!==null){
      if(!validDate(c.trainingDate)||!validDate(replayDate)||replayDate<=c.trainingDate)
        throw Error('Replay date must follow training date.');
    }
    const source=await identity(data);
    const sources=Array.isArray(c.source)?c.source:[c.source];
    if(sources.some(item=>source.stream===item.stream||source.workload===item.workload))
      throw Error('Training and replay have the same stream or workload. Choose a different session.');
    const fallback=await hashOwners([...data.symbols].sort(),c.workers);
    const train=new Map(c.maps.hash);
    const unseen=[...fallback.keys()].filter(s=>!train.has(s));
    function resolve(map){
      const owners=new Map(map);
      return [...fallback].map(([s,w])=>[s,owners.get(s)??w]);
    }
    const cache=new Map();
    const replay=owners=>TT.simulate(data,c.workers,c.cost,new Map(owners));
    function compareTo(reference){
      cache.clear();
      const base=replay(resolve(c.maps[reference])),benchmark=paired(base,base);
      function score(map){
        const owners=resolve(map),key=JSON.stringify(owners);
        if(!cache.has(key)){
          const result=paired(base,replay(owners));
          if(result.net!==benchmark.recoverable-result.recoverable||result.intrinsic!==benchmark.intrinsic)
            throw Error('Paired outcomes failed reconciliation');
          cache.set(key,{owners,...result});
        }
        return cache.get(key);
      }
      const results=Object.fromEntries(Object.keys(methods).map(k=>[k,score(c.maps[k])]));
      const controls=reference==='hash'?c.controls.map(o=>score(o.owners).recoverable):null;
      return {results,controls};
    }
    const {results,controls}=compareTo('hash');
    const againstCpu=compareTo('cpu').results;
    return {source,lock,unseen,results,againstCpu,controls};
  }
  function summarize(scores,band){
    if(!Number.isSafeInteger(band)||band<0) throw Error('Invalid timing band');
    const summary={intrinsic:0,recoverable:0,expired:0,eligible:0,censored:0,near:0};
    for(const q of scores){
      if(q.finish<q.own||q.delay!==q.finish-q.own) throw Error('Inconsistent delay');
      if(!q.next){summary.censored++;continue}
      const deadline=q.next.t;
      summary.eligible++;
      summary.intrinsic+=Number(q.own>=deadline);
      summary.expired+=Number(q.finish>=deadline);
      summary.recoverable+=Number(q.own<deadline && q.finish>=deadline);
      summary.near+=Number(Math.min(Math.abs(q.finish-deadline),Math.abs(q.own-deadline))<=band);
    }
    if(summary.intrinsic+summary.recoverable!==summary.expired) throw Error('Inconsistent expiration counts');
    return summary;
  }
  return {methods,pack,hashOwners,fit,evaluate,identity,validDate,digest,summarize,paired,featuresFor,greedy,shifted,generator};
})();
