/* Descriptive timing for a frozen calendar. Ranks are taken within a date.
   Stable tie order identifies a reproducible example, not a unique cause. */
'use strict';
globalThis.TTTiming=(()=>{
  const ranks={p50:5000,p95:9500,p99:9900,'p99.9':9990,'p99.99':9999};
  const quantities=['wait_ns','latency_ns','delay_ns'];
  const roles=['candidate','reference'];
  const populations=['jobs','barriers'];
  const check=(ok,reason)=>{if(!ok)throw Error(reason)};
  const bytes=x=>new TextEncoder().encode(JSON.stringify(x));
  const same=(x,y)=>JSON.stringify(x)===JSON.stringify(y);

  // Three small two-sided books. The opening directory and system events
  // come from a generated sample. All orders below are new synthetic jobs.
  function bursts(day){
    const template=TT.decode(TTCalendar.examples()[0].read());
    const first=template.jobs[0].offset,names=template.symbols;
    const buffer=new Uint8Array(600000),v=new DataView(buffer.buffer);
    buffer.set(template.raw.subarray(0,first));
    let pos=first,id=0n,t=34200e9+1000;
    const live=[],prices=[0,2280000,4150000,1350000],steps=[0,0,0,0];
    function frame(type,loc){
      const size=TT.layouts[type][0],p=pos+2;
      v.setUint16(pos,size);
      v.setUint8(p,type.charCodeAt(0));v.setUint16(p+1,loc);
      v.setUint16(p+5,Math.floor(t/2**32));v.setUint32(p+7,t%2**32);
      pos+=size+2;
      return p+11;
    }
    function write(at,str){buffer.set(new TextEncoder().encode(str),at)}
    for(let loc=1;loc<=3;loc++)for(const side of ['B','S']){
      const p=frame('A',loc);
      v.setBigUint64(p,++id);
      if(side==='B')live[loc]=id;
      write(p+8,side);v.setUint32(p+9,100);
      write(p+13,names[loc-1].padEnd(8));
      v.setUint32(p+21,prices[loc]+(side==='S'?300:0));
      t+=1000;
    }
    // Gaps clear the queues. Interleaved replacements preserve the live book.
    for(let burst=0;burst<192;burst++){
      t=34200e9+(burst+1)*700000000;
      const spacing=[90,135,200][day]+(burst%7)*13;
      for(let j=0;j<64;j++){
        const loc=1+(j+burst+day)%3,p=frame('U',loc);
        v.setBigUint64(p,live[loc]);live[loc]=++id;v.setBigUint64(p+8,id);
        v.setUint32(p+16,100);
        v.setUint32(p+20,prices[loc]+100*(++steps[loc]%2));
        t+=spacing;
      }
      if(burst===95){
        for(const state of ['H','T']){
          t+=1000;
          write(frame('H',1),'AAPL    '+state+'     ');
        }
      }
    }
    for(const marker of 'MEC'){t+=100000;write(frame('S',0),marker)}
    return buffer.slice(0,pos);
  }
  function examples(){
    const inputs=TTCalendar.examples();
    for(let i=0;i<3;i++)inputs[2+i]={id:'timing-'+i,name:'Burst series '+(i+1),
      date:inputs[2+i].date,read:()=>bursts(i)};
    return inputs;
  }

  function ranked(rows,metric,groups){
    const sorted=[...rows].sort((a,b)=>a[metric]-b[metric]||a.ordinal-b.ordinal);
    const n=sorted.length;
    return Object.fromEntries(Object.entries(ranks).map(([name,q])=>{
      const rank=Math.ceil(n*q/10000);
      const reason=!n?'empty':q===5000?null:groups<2?'groups':n-rank<100?'sample':null;
      const item=reason?null:sorted[rank-1];
      return [name,{rank,value:item?.[metric]??null,ordinal:item?.ordinal??null,reason}];
    }));
  }
  function distribution(rows,groups){
    const result={n:rows.length,groups};
    for(const metric of quantities)result[metric]=ranked(rows,metric,groups);
    return result;
  }
  function measure(data,run){
    let busy=0,episodes=0;
    const jobs=[],barriers=[],successors=new Set(),eligible=new Set();
    for(const q of run.scores){
      if(!q.next)continue;
      check(q.next.loc===q.event.loc&&q.next.i>q.event.i&&q.next.t>q.event.t&&!successors.has(q.next.i),
        'Broken successor chain.');
      if(!successors.has(q.event.i))episodes++;
      successors.add(q.next.i);
      eligible.add(q.event.i);
    }
    for(const e of data.jobs){
      const c=run.timing.get(e.i);
      check(c&&c.start>=e.t&&c.finish-c.start===run.cost&&c.finish>=c.own,'Invalid timing.');
      if(c.start===e.t)busy++;
      const row={ordinal:e.i,wait_ns:c.start-e.t,latency_ns:c.finish-e.t,delay_ns:c.finish-c.own};
      jobs.push(row);
      if(eligible.has(e.i))barriers.push(row);
    }
    check(jobs.length===run.timing.size&&barriers.length===eligible.size,'Timing population mismatch.');
    return {jobs:distribution(jobs,busy),barriers:distribution(barriers,episodes)};
  }
  function ranges(days){
    const result={};
    for(const role of roles){
      result[role]={};
      for(const pop of populations){
        const item=result[role][pop]={};
        for(const metric of quantities){
          item[metric]={};
          for(const q of Object.keys(ranks)){
            const values=days.map(d=>d[role][pop][metric][q].value);
            item[metric][q]=values.includes(null)?null:[Math.min(...values),Math.max(...values)];
          }
        }
      }
    }
    return result;
  }
  async function replay(settings,input,expected){
    const {config}=settings.lock;
    const session=settings.calendar.find(d=>d.date===input.date);
    check(session?.role==='evaluation','Unknown evaluation date.');
    const raw=await input.read();
    check(await TTLab.digest(raw)===session.stream,'Session changed after freeze.');
    const data=TT.decode(raw),fallback=await TTLab.hashOwners([...data.symbols].sort(),config.workers);
    const runs={},owners={};
    for(const role of roles){
      const table=new Map(config.maps[settings[role]]);
      owners[role]=[...fallback].map(([s,w])=>[s,table.get(s)??w]);
      runs[role]=TT.simulate(data,config.workers,config.cost,new Map(owners[role]));
    }
    const paired=TTLab.paired(runs.reference,runs.candidate);
    for(const k of ['eligible','censored','intrinsic','recoverable','rescues','harms','net'])
      check(paired[k]===expected[k],'Timing and calendar counts differ.');
    return {data,runs,owners,changes:paired.changed};
  }
  async function analyze(report,inputs,candidate,reference){
    check(report?.summary&&Object.hasOwn(TTLab.methods,candidate)&&['hash','cpu'].includes(reference),'Complete comparison required.');
    const {plan,pin}=report.prepared;
    check(await TTLab.digest(bytes(plan))===pin&&await TTLab.digest(bytes(plan.lock.config))===plan.lock.pin,'Changed calendar lock.');
    check(inputs.length===plan.calendar.length&&inputs.every((s,i)=>s.date===plan.calendar[i].date),'Schedule changed.');
    const settings={...plan,candidate,reference},days=[],failures=[];
    for(const [i,input] of inputs.entries()){
      const {date}=input,entry=plan.calendar[i];
      try{
        if(entry.role==='training'){
          check(await TTLab.digest(await input.read())===entry.stream,'Training input changed.');
          continue;
        }
        check(!failures.length,'Training validation failed.');
        const expected=report.days[days.length];
        check(expected?.date===date,'Calendar dates differ.');
        const {data,runs}=await replay(settings,input,expected[reference][candidate]);
        days.push({date,status:'valid',candidate:measure(data,runs.candidate),reference:measure(data,runs.reference)});
      }catch(error){
        const failure={date,status:'invalid',reason:error.message};
        if(entry.role==='training')failures.push(failure);else days.push(failure);
      }
    }
    const complete=days.length>0&&days.every(d=>d.status==='valid');
    return {schema:'viewer-timing-v1',scope:plan.scope,calendar:pin,training:plan.lock.pin,
      candidate,reference,workers:plan.settings.workers,cost:plan.settings.cost,failures,days,
      ranges:complete?ranges(days):null};
  }
  async function verify(raw,...args){
    const result=await analyze(...args),fresh=bytes(result);
    check(raw.length===fresh.length&&raw.every((v,i)=>v===fresh[i]),'Timing export differs from a fresh run.');
    return result;
  }
  async function inspect(result,report,input,role,pop,metric,q){
    const {candidate,reference}=result;
    check(result.ranges&&result.calendar===report.prepared.pin&&roles.includes(role)&&populations.includes(pop)&&
      quantities.includes(metric)&&Object.hasOwn(ranks,q),'Invalid timing selection.');
    const day=result.days.find(d=>d.date===input.date);
    const slot=day?.[role][pop][metric][q];
    check(slot?.ordinal,'Unqualified rank.');
    const expected=report.days.find(d=>d.date===day.date)[reference][candidate];
    const pair=await replay({...report.prepared.plan,candidate,reference},input,expected);
    const {data,runs,owners,changes}=pair,run=runs[role];
    check(same(measure(data,run),day[role]),'Rank changed during replay.');
    const event=data.events[slot.ordinal-1],clock=run.timing.get(event.i);
    const score=run.scores.find(s=>s.event===event);
    const period=TT.busyPeriod(data,run,{event,...clock});
    const comparison=roles.map(side=>{
      const c=runs[side].timing.get(event.i);
      check(c.own===clock.own,'Isolated finish changed.');
      return {side,worker:c.worker,wait:c.start-event.t,latency:c.finish-event.t,delay:c.finish-c.own,
        outcome:!score?.next?'No deadline':c.finish<score.next.t?'On time':c.own>=score.next.t?'Intrinsic':'Recoverable'};
    });
    const placement={pin:result.training,calendarPin:result.calendar,date:day.date,
      key:result[role],reference:role==='candidate'?reference:candidate,owners:owners[role],
      rank:{role,pop,metric,q,...slot}};
    return {event,clock,score,period,comparison,detail:{data,run,placement,
      changes:role==='candidate'?changes:TTLab.paired(runs.candidate,runs.reference).changed}};
  }
  // Export numeric diagnostics and fixed labels only. Do not include free text,
  // local filenames or symbols from imported directories in spreadsheet cells.
  function csv(result){
    check(result?.ranges,'Complete timing report required.');
    const rows=['schema,scope,calendar_sha256,training_sha256,date,workers,service_ns,role,placement,population,metric,observations,groups,percentile,rank,value_ns,ordinal,withheld_reason'];
    for(const day of result.days)for(const role of roles)for(const pop of populations){
      const group=day[role][pop];
      for(const metric of quantities)for(const q of Object.keys(ranks)){
        const slot=group[metric][q];
        const row=[result.schema,result.scope,result.calendar,result.training,day.date,result.workers,result.cost,
          role,result[role],pop,metric,group.n,group.groups,q,slot.rank,slot.value,slot.ordinal,slot.reason];
        check(row.every(x=>x===null||/^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/.test(String(x))),'Unexpected timing table field.');
        rows.push(row.join(','));
      }
    }
    return rows.join('\r\n')+'\r\n';
  }
  return {examples,analyze,verify,inspect,measure,ranked,csv};
})();
