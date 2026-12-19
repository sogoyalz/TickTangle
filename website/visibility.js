/* Synthetic X11 comparison. All three labels use one unchanged FIFO run. */
'use strict';
globalThis.TTVisibility=(()=>{
  const check=(ok,message)=>{if(!ok)throw Error(message)};
  const keys=['price','stable','size'];
  const scenarios={ties:'Tied updates',f16:'F16 · Size only',...Object.fromEntries(TICK_SAMPLES.map(x=>[x.id,x.name]))};
  function fixture(id){
    check(Object.hasOwn(scenarios,id),'Unknown generated session.');
    const sample=TICK_SAMPLES.find(s=>s.id===id);
    if(sample)return Uint8Array.from(atob(sample.data),c=>c.charCodeAt(0));
    // Use the generated directory and open marker. Prices are in 1/10000 dollars.
    const template=TT.decode(TTCalendar.examples()[0].read());
    const prefix=template.raw.subarray(0,template.jobs[0].offset);
    const raw=new Uint8Array(prefix.length+2048),view=new DataView(raw.buffer);
    raw.set(prefix);
    let offset=prefix.length,order=0n;
    const write=(p,str)=>raw.set(new TextEncoder().encode(str),p);
    function frame(type,loc,us){
      const t=34200e9+us*1000,length=TT.layouts[type][0],p=offset+2;
      view.setUint16(offset,length);write(p,type);view.setUint16(p+1,loc);
      view.setUint16(p+5,Math.floor(t/2**32));view.setUint32(p+7,t%2**32);
      offset+=2+length;
      return p+11;
    }
    function add(t,side,cents,loc=1){
      const p=frame('A',loc,t);
      view.setBigUint64(p,++order);write(p+8,side);view.setUint32(p+9,10);
      write(p+13,template.symbols[loc-1].padEnd(8));view.setUint32(p+21,100*cents);
      return order;
    }
    const bid=add(10,'B',10000);
    add(10,'S',11000);
    if(id==='f16'){
      const p=frame('X',1,20);
      view.setBigUint64(p,bid);view.setUint32(p+8,3);
      add(30,'S',11000);
    }else{
      // AAPL and NVDA share a worker at W=2. Price settles on the
      // first add. Four rival jobs precede the trailing depth update.
      add(20,'B',10100);
      for(let n=0;n<4;n++)add(20,'B',9000+n,3);
      add(20,'B',9100);
      add(24,'B',10200);
      add(30,'B',10200); // New quantity, same bid.
      const temporary=add(40,'B',10300);
      view.setBigUint64(frame('D',1,40),temporary);
      // First attainment of 104 is unstable. Only the final run counts.
      add(50,'B',10400);
      const higher=add(50,'B',10500);
      view.setBigUint64(frame('D',1,50),higher);
      add(50,'B',9500);
      add(54,'B',10600);
      add(60,'B',10700);
      write(frame('H',1,60),'AAPL    H     '); // Discard this unsettled group.
      write(frame('H',1,70),'AAPL    T     ');
      add(80,'B',9400); // First post-halt observation is a baseline.
      add(90,'B',10800);
    }
    for(const [i,type] of [...'MEC'].entries())write(frame('S',0,100+i),type);
    return raw.slice(0,offset);
  }

  const priceDiff=(a,b)=>a.bid!==b.bid||a.ask!==b.ask;
  const sizeDiff=(a,b)=>priceDiff(a,b)||a.bidQty!==b.bidQty||a.askQty!==b.askQty;
  function collect(){
    const states=new Map(),groups=[];
    function visit(symbol,i,t,bid,ask,bidQty,askQty){
      if(!states.has(symbol))states.set(symbol,{jobs:[],pending:{}});
      const s=states.get(symbol);
      check(!s.jobs.length||s.jobs[0].t===t,'Unsettled earlier group.');
      s.jobs.push({i,t,bid,ask,bidQty,askQty});
    }
    function commit(symbol,discarded){
      const s=states.get(symbol);
      if(!s?.jobs.length)return;
      const jobs=s.jobs,last=jobs.at(-1);
      let prior=s.last,rawPrice=0,rawSize=0,stable=jobs[0].i;
      for(const job of jobs){
        if(prior&&priceDiff(prior,job)){rawPrice++;stable=job.i}
        if(prior&&sizeDiff(prior,job))rawSize++;
        prior=job;
      }
      const price=!!s.last&&priceDiff(s.last,last);
      const size=!!s.last&&sizeDiff(s.last,last);
      const kind=discarded?'discarded':!s.last?'baseline':price?'price':size?'size':rawPrice?'return':'unchanged';
      const row={symbol,t:last.t,first:jobs[0].i,last:last.i,jobs:jobs.length,kind,discarded,
        bid:last.bid,ask:last.ask,bidQty:last.bidQty,askQty:last.askQty,rawPrice,rawSize};
      groups.push(row);
      if(!discarded){
        for(const key of keys){
          if(!(key==='size'?size:price))continue;
          const barrier=key==='stable'?stable:last.i;
          const previous=s.pending[key];
          if(previous){
            check(previous.arrival<last.t,'Nonpositive quote lifetime.');
            previous.next=barrier;
          }
          row[key]=s.pending[key]={barrier,arrival:last.t};
        }
        s.last=last;
      }
      s.jobs=[];
    }
    function end(symbol,reason){
      const s=states.get(symbol);
      if(!s)return;
      commit(symbol,reason);
      for(const slot of Object.values(s.pending))slot.reason=reason;
      states.delete(symbol);
    }
    return {visit,settle:symbol=>commit(symbol,null),end,groups};
  }

  function score(data,run,slot){
    const clock=run.timing.get(slot.barrier);
    check(clock&&data.events[slot.barrier-1].t===slot.arrival,'Missing barrier timing.');
    const next=slot.next?data.events[slot.next-1]:null;
    check(Boolean(next)!==Boolean(slot.reason),'Incomplete version.');
    slot.lifetime=next?next.t-slot.arrival:null;
    slot.shared=clock.finish-slot.arrival;
    slot.isolated=clock.own-slot.arrival;
    slot.outcome=!next?'censored':clock.finish<next.t?'on_time':clock.own>=next.t?'intrinsic':'isolation_recoverable';
  }
  // Compare by symbol and settled timestamp group, never by the chosen
  // barrier job. Size can create both new groups and a successor for a
  // previously censored price version.
  function transitions(groups,totals){
    const result=[];
    for(const rule of ['stable','size']){
      const cells=new Map();
      for(const g of groups){
        if(!g[rule])continue;
        const from=g.price?.outcome??'absent',to=g[rule].outcome;
        const key=from+'/'+to;
        if(!cells.has(key))cells.set(key,{rule,from,to,count:0});
        cells.get(key).count++;
      }
      const rows=[...cells.values()];
      const sum=(key,value)=>rows.reduce((n,r)=>n+(r[key]===value?r.count:0),0);
      for(const value of ['on_time','intrinsic','isolation_recoverable','censored']){
        check(sum('from',value)===totals.price[value]&&sum('to',value)===totals[rule][value],
          'Unreconciled transition counts.');
      }
      check(rule==='size'||!sum('from','absent'),'Unmatched price groups.');
      result.push(...rows);
    }
    return result;
  }
  function analyze(raw,workers,cost){
    const observer=collect(),data=TT.decode(raw,observer);
    const run=TT.simulate(data,workers,cost),groups=observer.groups.sort((a,b)=>a.last-b.last);
    const totals=Object.fromEntries(keys.map(k=>[k,{eligible:0,on_time:0,censored:0,intrinsic:0,isolation_recoverable:0}]));
    const counts={rawPrice:0,rawSize:0,discarded:0,returns:0,sizeOnly:0,earlier:0,changed:0,shortened:0};
    let index=0;
    for(const row of groups){
      counts.rawPrice+=row.rawPrice;counts.rawSize+=row.rawSize;
      if(row.discarded)counts.discarded++;
      if(!row.discarded&&row.kind!=='baseline'&&row.rawPrice&&!row.price)counts.returns++;
      for(const key of keys){
        const slot=row[key];
        if(!slot)continue;
        score(data,run,slot);
        totals[key][slot.outcome]++;
        if(slot.next)totals[key].eligible++;
      }
      const {price:p,stable:b,size:q}=row;
      if(q&&!p)counts.sizeOnly++;
      if(!p)continue;
      const primary=run.scores[index++];
      check(primary&&primary.event.i===p.barrier&&primary.next?.i===p.next&&primary.reason===p.reason&&
        primary.bid===row.bid&&primary.ask===row.ask&&primary.outcome===p.outcome,'Primary version mismatch.');
      check(p.lifetime===b.lifetime&&b.shared<=p.shared&&b.isolated<=p.isolated&&
        q.barrier===p.barrier&&(!p.next||(q.next&&q.lifetime<=p.lifetime)),'Label ordering mismatch.');
      if(p.barrier!==b.barrier)counts.earlier++;
      if(p.outcome!==b.outcome)counts.changed++;
      if(p.next&&q.lifetime<p.lifetime)counts.shortened++;
    }
    check(index===run.scores.length,'Missing primary quote.');
    for(const v of Object.values(totals)){
      check(v.eligible===v.on_time+v.intrinsic+v.isolation_recoverable,'Unreconciled exposure.');
      v.per10k=v.eligible?10000*v.isolation_recoverable/v.eligible:null;
    }
    return {data,run,groups,counts,totals,changes:transitions(groups,totals)};
  }
  async function example(id,workers,cost){
    const raw=fixture(id),session=analyze(raw,workers,cost);
    const {groups,counts,totals,changes}=session;
    const report={schema:'viewer-visibility-v1',scope:'generated',id,stream:await TTLab.digest(raw),
      workers,cost,placement:'locate_modulo',counts,totals,changes,groups};
    return {...session,report};
  }
  async function verify(raw,...args){
    const fresh=await example(...args),expected=new TextEncoder().encode(JSON.stringify(fresh.report));
    check(raw.length===expected.length&&raw.every((x,i)=>x===expected[i]),'Comparison differs. Check the example, workers and cost.');
    return fresh;
  }
  return {scenarios,keys,fixture,analyze,example,verify};
})();
