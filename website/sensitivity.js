/* Development diagnostics only. Reuse the calendar's training prefix and
   original barrier objects. Never restart the queues at a reporting edge. */
'use strict';
globalThis.TTSensitivity=(()=>{
  const open=34200e9,close=57600e9,minute=60e9;
  const targets=['AAPL','MSFT','NVDA','TSLA','AMZN','INTC','CSCO','QQQ','SPY','IBM'];
  const widths=[1,5,15],arms=['hash','cpu'];
  const settings=[50,100,225,300,375,600,1000].map(cost=>({workers:2,cost}))
    .concat([{workers:1,cost:300},{workers:4,cost:300}]);
  function check(ok,reason){if(!ok)throw Error(reason)}
  const digest=x=>TTLab.digest(new TextEncoder().encode(JSON.stringify(x)));
  const key=({workers,cost})=>workers+'/'+cost;
  const fields=['eligible','censored','intrinsic','rescues','harms','lifetime_ns',
    ...arms.flatMap(m=>['_expired','_p','_delay_ns','_lost_ns','_useful_ns'].map(s=>m+s))];
  const zero=()=>Object.fromEntries(fields.map(k=>[k,0]));
  const rate=row=>row.eligible?10000*row.net/row.eligible:null;
  function add(out,row){
    for(const field of fields) out[field]+=row[field];
    return out;
  }
  function finish(row){
    row.net=row.rescues-row.harms;
    check(row.net===row.hash_p-row.cpu_p,'Unpaired transitions.');
    for(const m of arms) check(row[m+'_expired']===row.intrinsic+row[m+'_p'],'Miss identity failed.');
    check(Object.values(row).every(Number.isSafeInteger),'Timing total exceeds exact integer range.');
    return row;
  }
  // Generated examples only. Insert two idle gaps without splitting any tied
  // group. A synthetic non-target rival changes identity on the last day.
  function examples(){
    return TTCalendar.examples().map((source,i)=>({...source,id:'periods-'+source.id,name:source.name+' · three periods',read(){
      const raw=source.read(),view=new DataView(raw.buffer);
      for(const e of TT.decode(raw).events){
        const t=e.t+(e.t>=open+90e9?21600e9:e.t>=open+45e9?10800e9:0);
        view.setUint16(e.offset+7,Math.floor(t/2**32));view.setUint32(e.offset+9,t%2**32);
        const field=({R:11,H:11,A:24,F:24,P:24})[e.type];
        if(e.symbol==='NVDA'&&field) raw.set(new TextEncoder().encode(i===4?'NEWX':'RIVL'),e.offset+2+field);
      }
      return raw;
    }}));
  }
  function immutable(value){
    if(value&&typeof value==='object'&&!Object.isFrozen(value)){
      Object.values(value).forEach(immutable);
      Object.freeze(value);
    }
    return value;
  }
  async function freeze(prepared){
    const {plan}=prepared,c=plan.lock?.config;
    check(c&&prepared.pin===await digest(plan)&&plan.lock.pin===await digest(c),'Calendar identity mismatch.');
    check(c.cost===300&&c.workers===2,'Use two workers and 300 ns for these checks.');
    const symbols=c.features.map(f=>f.symbol);
    const maps={};
    for(const w of [1,2,4]){
      const hash=await TTLab.hashOwners(symbols,w),cpu=TTLab.pack(c.features,w,'work');
      maps[w]={hash:[...hash],cpu:symbols.map(s=>[s,cpu.get(s)])};
      if(w===2) for(const m of arms)
        check(JSON.stringify(maps[w][m])===JSON.stringify(c.maps[m]),'Calendar owners differ.');
    }
    const top=[...c.features].sort((a,b)=>b.work-a.work).slice(0,100).map(f=>f.symbol);
    const config={schema:'viewer-sensitivity-v1',scope:plan.scope,calendar:prepared.pin,
      training:plan.lock.pin,sessions:plan.calendar,maps,top,targets,settings,widths};
    return Object.freeze({config:immutable(config),pin:await digest(config)});
  }
  function ledger(data,runs,detail){
    const total=zero(),strata={early:zero(),middle:zero(),late:zero()},blocks={};
    const symbols=Object.fromEntries(data.symbols.map(s=>[s,zero()]));
    check(runs.cpu.scores.length===runs.hash.scores.length,'Missing score.');
    for(const [i,h] of runs.hash.scores.entries()){
      const c=runs.cpu.scores[i],t=h.event.t,n=h.next?.t;
      check(t>=open&&t<close,'Barrier outside 09:30–16:00 ET.');
      check(c.event===h.event&&c.next===h.next&&c.own===h.own&&c.reason===h.reason,'Unmatched barrier.');
      if(runs.cpu.workers===1)check(h.finish===c.finish,'One-worker finish mismatch.');
      const row=zero();
      if(!h.next)row.censored++;
      else{
        check(n>t,'Nonpositive lifetime.');
        row.eligible=1;row.lifetime_ns=n-t;row.intrinsic=Number(h.own>=n);
        for(const m of arms){
          const q=m==='cpu'?c:h;
          check(q.finish>=q.own&&q.own>=t,'Invalid isolated clock.');
          row[m+'_p']=Number(q.own<n&&n<=q.finish);
          row[m+'_expired']=Number(q.finish>=n);
          row[m+'_delay_ns']=q.finish-q.own;
          row[m+'_lost_ns']=Math.min(n,q.finish)-Math.min(n,q.own);
          row[m+'_useful_ns']=Math.max(0,n-q.finish);
        }
        row.rescues=Number(c.finish<n&&h.finish>=n);
        row.harms=Number(h.finish<n&&c.finish>=n);
      }
      add(total,row);
      if(!detail)continue;
      add(symbols[h.event.symbol],row);
      add(strata[t<open+30*minute?'early':t<close-30*minute?'middle':'late'],row);
      for(const width of widths){
        const name=width+'/'+Math.floor((t-open)/(width*minute));
        add(blocks[name]??=zero(),row);
      }
    }
    finish(total);
    if(!detail)return total;
    for(const group of [symbols,strata,blocks])Object.values(group).forEach(finish);
    return {total,symbols,strata,blocks};
  }
  function nested(data,owners,full,top){
    const included=new Set(top),result={},absent=targets.filter(s=>!data.symbols.includes(s));
    const versions=data.versions.filter(v=>targets.includes(v.event.symbol));
    const previous=new Map();
    for(const level of ['targets','training_top_plus_targets','full']){
      const jobs=data.jobs.filter(e=>level==='full'||targets.includes(e.symbol)||
        (level==='training_top_plus_targets'&&included.has(e.symbol)));
      const runs={};
      for(const m of arms){
        const run=level==='full'?full[m]:TT.simulate({...data,jobs,versions},2,300,owners[m]);
        runs[m]={...run,scores:level==='full'?run.scores.filter(q=>targets.includes(q.event.symbol)):run.scores};
        for(const e of jobs)if(targets.includes(e.symbol)){
          const q=run.timing.get(e.i),own=full[m].timing.get(e.i).own,id=m+'/'+e.i;
          check(q.own===own&&q.finish>=(previous.get(id)??own),'Nested workload changed isolation or improved a target finish.');
          previous.set(id,q.finish);
        }
      }
      result[level]={jobs:jobs.length,...ledger(data,runs,false)};
    }
    return {absent,result};
  }
  async function resolve(data,config,workers){
    const hash=await TTLab.hashOwners([...data.symbols].sort(),workers);
    const trained=new Map(config.maps[workers].cpu);
    return {hash,cpu:new Map([...hash].map(([s,w])=>[s,trained.get(s)??w]))};
  }
  async function details(result,input,setting){
    const {config,pin}=result.lock;
    check(result.summary&&pin===await digest(config),'Missing or changed sensitivity checks.');
    const selected=config.settings.find(s=>key(s)===setting);
    const entry=config.sessions.find(s=>s.date===input.date);
    check(selected&&entry?.role==='evaluation','Unknown setting or date.');
    const raw=await input.read();
    check(await TTLab.digest(raw)===entry.stream,'Changed session input.');
    const {workers,cost}=selected,data=TT.decode(raw),owners=await resolve(data,config,workers);
    const runs={};
    for(const m of arms)runs[m]=TT.simulate(data,workers,cost,owners[m]);
    const expected=result.days.find(d=>d.date===entry.date).totals[setting];
    check(JSON.stringify(ledger(data,runs,false))===JSON.stringify(expected),'Daily replay differs.');
    const placement={pin:config.training,calendarPin:config.calendar,sensitivityPin:pin,setting,
      date:entry.date,owners:[...owners.cpu],key:'cpu',reference:'hash'};
    return {data,rows:TTCalendar.quoteRows(runs.cpu,runs.hash),run:runs.cpu,placement,
      changes:TTLab.paired(runs.hash,runs.cpu).changed};
  }
  async function day(data,config,expected){
    const totals={},maps={},invalid=[];
    let primary,universe;
    for(const {workers,cost} of settings){
      const k=key({workers,cost});
      try{
        maps[workers]??=await resolve(data,config,workers);
        const owners=maps[workers],runs={};
        for(const m of arms)runs[m]=TT.simulate(data,workers,cost,owners[m]);
        if(workers===1)for(const e of data.jobs){
          check(runs.cpu.timing.get(e.i).finish===runs.hash.timing.get(e.i).finish,'One-worker job mismatch.');
        }
        const detailed=k==='2/300';
        const result=ledger(data,runs,detailed);
        const row=detailed?result.total:result;
        check(row.eligible===expected.eligible&&row.censored===expected.censored&&row.eligible>0,'Exposure changed.');
        if(detailed){
          check(row.cpu_p===expected.recoverable&&row.intrinsic===expected.intrinsic&&
            row.rescues===expected.rescues&&row.harms===expected.harms,'Primary calendar mismatch.');
          universe=nested(data,owners,runs,config.top);
          primary=result;
        }
        totals[k]=row;
      }catch(error){invalid.push({setting:k,reason:error.message})}
    }
    if(invalid.length)return {status:'invalid',invalid,reason:invalid.map(v=>v.setting+' · '+v.reason).join(' / '),totals};
    return {status:'valid',totals,primary,universe};
  }
  function pool(rows){
    const total=finish(rows.reduce(add,zero()));
    return {total,pooled:rate(total),equalDay:rows.every(r=>r.eligible)?
      rows.reduce((v,r)=>v+rate(r),0)/rows.length:null};
  }
  function summary(days){
    const scenarios=Object.fromEntries(settings.map(s=>[key(s),pool(days.map(d=>d.totals[key(s)]))]));
    const periods=Object.fromEntries(['early','middle','late'].map(s=>[s,pool(days.map(d=>d.primary.strata[s]))]));
    const universe=Object.fromEntries(Object.keys(days[0].universe.result).map(s=>[s,pool(days.map(d=>d.universe.result[s]))]));
    const names=[...new Set(days.flatMap(d=>Object.keys(d.primary.symbols)))].sort();
    const symbols=names.map(symbol=>{
      const rows=days.map(d=>Object.hasOwn(d.primary.symbols,symbol)?d.primary.symbols[symbol]:finish(zero()));
      const absent=days.filter(d=>!Object.hasOwn(d.primary.symbols,symbol)).map(d=>d.date);
      return {symbol,absent,...pool(rows)};
    });
    const omissions=widths.map(width=>{
      const ranges=[];
      let excluded=0;
      for(const d of days){
        const row=d.primary.total;
        for(const [k,b] of Object.entries(d.primary.blocks)){
          if(!k.startsWith(width+'/')||!b.eligible)continue;
          if(b.eligible===row.eligible){excluded++;continue}
          const revised=10000*(row.net-b.net)/(row.eligible-b.eligible);
          ranges.push(days.reduce((sum,item)=>sum+(item===d?revised:rate(item.primary.total)),0)/days.length);
        }
      }
      return {width,valid:ranges.length,excluded,range:ranges.length?[Math.min(...ranges),Math.max(...ranges)]:null};
    });
    return {scenarios,periods,universe,symbols,omissions};
  }
  async function run(calendar,inputs){
    check(calendar.summary,'Complete calendar required.');
    const lock=await freeze(calendar.prepared),days=[];
    const {sessions}=lock.config;
    check(inputs.length===sessions.length&&inputs.every((s,i)=>s.date===sessions[i].date),'Date order changed.');
    const failures=[];
    for(const [i,entry] of sessions.entries()){
      try{
        const raw=await inputs[i].read();
        check(await TTLab.digest(raw)===entry.stream,'Changed session input.');
        if(entry.role==='training')continue;
        check(!failures.length,'Training input failed validation.');
        const expected=calendar.days[days.length];
        check(expected.date===entry.date,'Unmatched calendar day.');
        days.push({date:entry.date,...await day(TT.decode(raw),lock.config,expected.hash.cpu)});
      }catch(error){
        if(entry.role==='training')failures.push({date:entry.date,reason:error.message});
        else days.push({date:entry.date,status:'invalid',reason:error.message});
      }
    }
    let totals=null;
    if(days.every(d=>d.status==='valid')){
      try{totals=summary(days)}
      catch(error){failures.push({date:'Aggregate',reason:error.message})}
    }
    return {lock,failures,days,summary:totals};
  }
  async function verify(bytes,calendar,inputs){
    const result=await run(calendar,inputs);
    const actual=new TextEncoder().encode(JSON.stringify(result));
    check(bytes.length===actual.length&&bytes.every((n,i)=>n===actual[i]),'Checks differ from a fresh run.');
    return result;
  }
  return {examples,run,verify,details};
})();
