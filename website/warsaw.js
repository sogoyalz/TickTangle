// The generated fixture has three setup jobs per symbol and a closing deletion.
// Times are integer ns relative to the window. All jobs consume service.
'use strict';
globalThis.TTWarsaw = (() => {
  const sample=WARSAW_FIXTURE;
  const methods=['hash','cpu','interference'];
  const cases=['study','training-copy','evaluation-copy','zero-exposure'];
  const dates=Object.keys(sample.evaluation);
  const training=Object.keys(sample.training);
  const check=(ok,message)=>{if(!ok) throw Error(message)};
  const sum=(rows,key)=>rows.reduce((total,r)=>total+r[key],0);
  const identity=rows=>JSON.stringify(sample.symbols.map(s=>rows[s]));
  function simulate(input,workers,cost,tie) {
    const maps=sample.maps[workers];
    const jobs=[],own={},clocks={},quotes=[];
    for(const method of methods) clocks[method]=Array(workers).fill(-Infinity);
    sample.symbols.forEach((symbol,rank)=>{
      own[symbol]=-Infinity;
      const times=input[symbol];
      times.forEach((t,index)=>{
        check(Number.isSafeInteger(t)&&(!index||times[index-1]<t),'Invalid generated time');
        const due=index>=3&&index<times.length-2 ? times[index+1] : null;
        jobs.push({symbol,rank,index,t,due});
      });
    });
    const direction=tie==='symbol_ascending'?1:-1;
    jobs.sort((a,b)=>a.t-b.t||direction*(a.rank-b.rank)||a.index-b.index);
    for(const job of jobs) {
      const {symbol,t,due}=job;
      own[symbol]=Math.max(own[symbol],t)+cost;
      const finishes={};
      for(const m of methods){
        const w=maps[m][symbol];
        check(Number.isInteger(w)&&w>=0&&w<workers,'Missing frozen owner');
        finishes[m]=clocks[m][w]=Math.max(t,clocks[m][w])+cost;
        check(finishes[m]>=own[symbol]&&Number.isSafeInteger(finishes[m]),'Impossible FIFO finish');
      }
      if(due!==null) quotes.push({...job,own:own[symbol],finishes});
    }
    return quotes;
  }
  function paired(quotes,a,b){
    let rescues=0,harms=0,intrinsic=0,reference=0,candidate=0;
    for(const {own,due,finishes} of quotes){
      if(own>=due){intrinsic++; continue}
      const missedA=finishes[a]>=due,missedB=finishes[b]>=due;
      candidate+=Number(missedA);
      reference+=Number(missedB);
      rescues+=Number(missedB&&!missedA);
      harms+=Number(missedA&&!missedB);
    }
    const eligible=quotes.length,net=rescues-harms;
    check(net===reference-candidate,'Unmatched transitions');
    return {eligible,intrinsic,reference,candidate,rescues,harms,net,rate:eligible?10000*net/eligible:null};
  }
  function run({scenario='study',workers=2,cost=300,tie=sample.ties[0],pair='interference/hash'}={}){
    check(sample.scope==='generated_warsaw_fixture'&&cases.includes(scenario)&&sample.workers.includes(workers)&&
          sample.costs.includes(cost)&&sample.ties.includes(tie)&&sample.pairs.some(p=>p.join('/')===pair),
          'Unsupported synthetic comparison');
    const [a,b]=pair.split('/');
    const seen=new Map(training.map(day=>[identity(sample.training[day]),day]));
    const days=dates.map((day,i)=>{
      let input=sample.evaluation[day];
      if(i===2) {
        if(scenario==='training-copy') input=sample.training[training[0]];
        if(scenario==='evaluation-copy') input=sample.evaluation[dates[0]];
        if(scenario==='zero-exposure') input=sample.empty;
      }
      const key=identity(input);
      if(seen.has(key)) return {day,status:'invalid',reason:'Repeated workload from '+seen.get(key)};
      seen.set(key,day);
      const quotes=simulate(input,workers,cost,tie);
      if(!quotes.length) return {day,status:'zero_exposure',reason:'No eligible quote versions'};
      return {day,status:'valid',quotes,...paired(quotes,a,b)};
    });
    const valid=days.every(d=>d.status==='valid');
    const result={schema:1,scope:sample.scope,scenario,training,workers,cost_ns:cost,tie,pair,
      owners:sample.maps[workers],days:days.map(({day,status,reason})=>({day,status,reason})),summary:null};
    if(valid){
      result.days=days;
      const eligible=sum(days,'eligible'),net=sum(days,'net');
      result.summary={eligible,net,rescues:sum(days,'rescues'),harms:sum(days,'harms'),
        equalDay:sum(days,'rate')/days.length,pooled:10000*net/eligible};
    }
    return result;
  }
  function verify(raw){
    const {scenario,workers,cost_ns:cost,tie,pair}=JSON.parse(raw);
    const settings={scenario,workers,cost,tie,pair};
    check(raw===JSON.stringify(run(settings)),'Replay bytes differ from the generated study');
    return settings;
  }
  return {methods,dates,training,run,paired,verify};
})();
