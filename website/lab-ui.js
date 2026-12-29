'use strict';
globalThis.TTWorkspace=({rivalView,$,esc,num,time,go,inspect,jump,sample,download,readFile,table,outcomes,simulation})=>{
  let data,id,name,run,method,ordinal,report,generation=0,applied=null,calendarChanges=null;
  let pendingRemoval=null;
  const text=(key,value)=>$(key).textContent=value;
  const signed=n=>(n>0?'+':'')+num(n);
  const save=(filename,record)=>download(filename+'.json',JSON.stringify(record),'application/json');
  const activeRun=()=>run||simulation();
  const metric=(label,value,detail,tone='')=>'<div><small>'+label+'</small><strong class="'+tone+'">'+value+'</strong><small>'+detail+'</small></div>';
  const width=p=>Math.max(0,Math.min(100,p))+'%';
  function resetTrace(){
    pendingRemoval=null;
    rivalView.forget();
    calendarChanges=null;$('backCalendar').hidden=true;
    run=null;method='Locate modulo';ordinal=null;applied=null;
    $('traceType').value='isolation_recoverable';
    $('traceSymbol').value='';
    $('traceView').replaceChildren();
  }
  function focus(next,label,index=null,placement=null,changes=null){
    resetTrace();
    calendarChanges=changes;$('backCalendar').hidden=!changes;
    run=next;method=label;ordinal=index;applied=placement;
    const selected=next.scores.find(s=>s.event.i===index);
    $('traceType').value=selected?.outcome||'isolation_recoverable';
    go('interference');
  }
  function reset(session,sessionId,title){
    data=session;id=sessionId;name=title;
    resetTrace();
    $('band').value='0';
    $('traceSymbol').replaceChildren(new Option('All symbols',''));
    for(const s of data.symbols) $('traceSymbol').add(new Option(s,s));
    $('training').replaceChildren();
    $('trainFile').value='';$('trainDate').value='';$('testDate').value='';
    if(id){
      for(const s of TICK_SAMPLES) if(s.id!==id && 'periods-'+s.id!==id && s.id!=='pair_test') $('training').add(new Option(s.name,s.id));
      if(id!=='pair_train'&&id!=='periods-pair_train') $('training').value='pair_train';
    } else $('training').add(new Option('Local file','local'));
    $('localTrain').hidden=!!id;
    $('training').disabled=!id;
    for(const k of ['traceTotals','traceMethod','traceSettings']) $(k).replaceChildren();
    invalidate();
  }
  function open(route){
    if(route==='interference') profile();
    if(route==='placement' && !report && id && $('fitStatus').textContent==='') compare();
  }
  function profile(){
    const current=activeRun(),sym=$('traceSymbol').value,band=$('band').valueAsNumber;
    if(!$('band').reportValidity())return;
    const scores=current.scores.filter(q=>!sym||q.event.symbol===sym);
    const totals=TTLab.summarize(scores,band);
    const kind=$('traceType').value;
    const matches=scores.filter(q=>q.next&&(kind==='all'||kind===q.outcome||
      (kind==='near'&&Math.min(Math.abs(q.finish-q.next.t),Math.abs(q.own-q.next.t))<=band)));
    text('traceMethod',method+' · '+num(totals.eligible)+' eligible');
    const index=Math.max(0,matches.findIndex(q=>q.event.i===ordinal));
    ordinal=matches[index]?.event.i;
    const rank=applied?.rank?.ordinal===ordinal?applied?.rank:null;
    const changes=applied?(calendarChanges??(applied.reference==='cpu'?report.againstCpu:report.results)[applied.key].changed):[];
    const paired=changes.find(r=>r.ordinal===ordinal);
    const comparison=paired?' · '+(paired.effect==='harms'?'Harm':'Rescue')+' vs '+TTLab.methods[applied.reference]:'';
    text('traceSettings',current.workers+(current.workers===1?' worker · ':' workers · ')+num(current.cost)+' ns per job · '+num(totals.censored)+' censored'+comparison+(rank?' · '+rank.q+' '+rank.metric.replace('_ns','').replace('delay','extra delay')+' · '+num(rank.value)+' ns':''));
    $('traceTotals').innerHTML=metric('Expired',num(totals.expired),'Intrinsic + recoverable')+
      metric('Intrinsic',num(totals.intrinsic),'Late even in isolation','down')+
      metric('Recoverable',num(totals.recoverable),'On time in isolation','lavender')+
      metric('Near deadline',num(totals.near),'Either finish within ±'+num(band)+' ns');
    if(!matches.length){
      $('traceView').innerHTML='<div class="panel nothing">No matching deadlines. Select another outcome or symbol.</div>';
      return;
    }
    const q=matches[index],e=q.event,period=TT.busyPeriod(data,current,q);
    const lifetime=q.next.t-e.t;
    const rows=period.ahead;
    const role={completed_before_arrival:'Completed',in_service:'In service',queued_ahead:'Queued'};
    const rivalEntries=[...period.rivals];
    const selected=new Set(pendingRemoval??(rivalEntries.length?[rivalEntries[0][0]]:[]));
    pendingRemoval=null;
    const share=q.finish-e.t;
    const max=Math.min(lifetime,share*2);
    const span=Math.max(share,max)*1.05;
    function lane(label,value,color,key){
      return '<div class="lane"><span>'+label+'</span><div><b '+(key?'id="'+key+'"':'')+' style="width:'+width(100*value/span)+';background:'+color+'"></b>'+
        (lifetime<=span?'<i style="left:'+width(100*lifetime/span)+'"></i>':'')+'</div><strong>'+num(value)+' ns</strong></div>';
    }
    const start=period.begin;
    const ledger=rows.map(a=>'<tr tabindex="0" data-prior="'+a.e.i+'"><td>'+num(a.e.i)+'</td><td class="symbol">'+esc(a.e.symbol)+'</td><td>'+role[a.role]+'</td><td class="num">'+signed(a.job.start-e.t)+'</td><td class="num">'+signed(a.job.finish-e.t)+'</td><td class="num">'+num(a.remaining)+'</td></tr>');
    const badge='<span class="badge '+q.outcome+'">'+outcomes[q.outcome]+'</span>';
    $('traceView').innerHTML='<section class="panel"><div class="panelHead"><div class="row filters"><h2>'+esc(e.symbol)+' · #'+num(e.i)+'</h2>'+badge+'<small>W'+q.worker+' · '+time(e.t,9)+'</small></div>'+
      '<div class="row"><button id="earlier" aria-label="Previous quote">←</button><small>'+num(index+1)+' / '+num(matches.length)+'</small><button id="later" aria-label="Next quote">→</button><button id="worst">Max delay</button></div></div>'+
      '<div class="cause"><div><div class="row"><h2>Time from arrival</h2><small>ns</small></div>'+
      '<p class="deadline">Deadline +'+num(lifetime)+' ns'+(lifetime>span?' · beyond chart':'')+'</p>'+
      lane('Shared',share,'var(--accent)')+lane('Isolated',q.own-e.t,'var(--up)')+lane('After removal',share,'#7caafb','removedBar')+
      '<p>Other symbols added <b>'+num(q.delay)+' ns</b>. The shared finish was '+(q.finish===q.next.t?'exactly at the deadline.':num(Math.abs(q.finish-q.next.t))+' ns '+(q.finish>q.next.t?'late.':'early.'))+'</p></div>'+
      '<div><h2>Remove competing work</h2><p>Replay the busy period with selected symbols removed.</p><div class="row filters rivals">'+
      (rivalEntries.map(([loc,s])=>'<button data-remove="'+loc+'">'+esc(s)+'</button>').join('')||'<small>No competing symbols in this period.</small>')+
      '</div><p id="effect"></p><small>Individual gains can overlap. Test combinations together.</small></div></div>'+
      '<div class="actions"><button id="allRemovals">Compare all removals</button><button id="viewBook">Show in replay</button><button id="saveTrace">Export evidence</button></div></section>'+
      '<section class="panel"><div class="panelHead"><h2>Work ahead · '+num(rows.length)+' jobs</h2><small>Busy since '+time(start,9)+' · '+num(q.start-e.t)+' ns remaining at arrival</small></div>'+
      '<div class="scroll prior" role="group" aria-label="Table" tabindex="0">'+table(['Seq.','Symbol','At arrival','_Start (ns)','_Finish (ns)','_Remaining (ns)'],ledger,'The worker was idle on arrival.')+
      '</div><p class="note">Start and finish are relative to the target arrival. Completed jobs can pass delay through later work. Select a row to inspect its message.</p></section>';
    function showRemoval(){
      const result=period.remove(selected);
      const bar=$('removedBar');
      bar.style.width=width(100*(result.finish-e.t)/span);
      bar.parentElement.nextElementSibling.textContent=num(result.finish-e.t)+' ns';
      for(const b of document.querySelectorAll('[data-remove]')) b.setAttribute('aria-pressed',selected.has(Number(b.dataset.remove)));
      text('effect',num(result.advance)+' ns saved · '+(result.rescued?'Quote rescued':result.finish>=q.next.t?'Still late':'Still on time'));
      $('effect').className=result.finish>=q.next.t?'down':'up';
    }
    for(const b of document.querySelectorAll('[data-remove]')) b.onclick=()=>{
      const k=Number(b.dataset.remove);
      if(selected.has(k)) selected.delete(k);else selected.add(k);
      showRemoval();
    };
    showRemoval();
    const pick=i=>{ordinal=matches[i].event.i;profile()};
    $('earlier').disabled=index===0;$('later').disabled=index===matches.length-1;
    $('earlier').onclick=()=>pick(index-1);$('later').onclick=()=>pick(index+1);
    $('worst').onclick=()=>pick(matches.reduce((best,s,i)=>s.delay>matches[best].delay?i:best,0));
    $('allRemovals').onclick=()=>{
      try{
        rivalView.live(data,current,q,period,applied,selected,(symbols,expected)=>{
          if(activeRun()!==current||ordinal!==e.i)return false;
          const removed=rivalEntries.filter(([,s])=>symbols.includes(s)).map(([loc])=>loc);
          const result=period.remove(new Set(removed));
          if(removed.length!==symbols.length||result.advance!==expected.advance||result.rescued!==expected.rescued)return false;
          pendingRemoval=removed;
          go('interference');
          return true;
        });
      }
      catch(error){text('effect',error.message)}
    };
    $('viewBook').onclick=()=>jump(e);
    const prior=document.querySelector('.prior');
    prior.onclick=event=>{
      const row=event.target.closest('[data-prior]');
      if(row) inspect(data.events[Number(row.dataset.prior)-1]);
    };
    prior.onkeydown=event=>{if(event.key==='Enter')event.target.click()};
    $('saveTrace').onclick=async()=>{
      const record={schema:'viewer-interference-v1',units:'ns',model:'fixed_fifo',method,
        applied:applied?.rank&&!rank?{...applied,rank:undefined}:applied,
        change:paired??null,sample:id,workers:current.workers,cost:current.cost,symbolFilter:sym,band,totals,
        score:q,begin:start,ahead:rows,removed:[...selected],result:period.remove(selected)};
      record.source=await TTLab.identity(data);
      save('interference',record);
    };
  }
  for(const k of ['band','traceType','traceSymbol']) $(k).onchange=()=>{ordinal=null;profile()};
  $('backCalendar').onclick=()=>go('calendar');
  $('defaultTrace').onclick=()=>{resetTrace();go('simulation')};

  function invalidate(){
    if(applied) resetTrace();
    generation++;
    report=null;
    $('placementResults').replaceChildren();
    text('fitStatus','');
    $('fit').disabled=false;
    text('fitInfo','Replay against '+name+' · Seed 1729 · '+(id?'Generated development sessions':'Dates supplied by you, not verified by the viewer'));
  }
  for(const k of ['training','labWorkers','labCost','offset','bucket','trainFile','trainDate','testDate']) $(k).oninput=invalidate;
  $('example').onclick=()=>{
    $('labWorkers').value='2';$('labCost').value='300';$('bucket').value='100000';$('offset').value='0';
    sample(TICK_SAMPLES.find(s=>s.id==='pair_test'));
  };
  async function compare(savedFile=null){
    if(data.window){
      text('fitStatus','Placement comparison requires a full session. Choose a sample or import a complete file.');
      return;
    }
    invalidate();
    const token=generation,workers=Number($('labWorkers').value),cost=$('labCost').valueAsNumber;
    const h=Number($('bucket').value),offset=Number($('offset').value)*h;
    const training=$('training').value,dates=[$('trainDate').value,$('testDate').value];
    if(!$('labCost').reportValidity())return;
    const evaluation=data,session=id;
    $('fit').disabled=true;
    text('fitStatus','Fitting on the training stream…');
    let stage='training',lock;
    try{
      let raw;
      if(session){
        const s=TICK_SAMPLES.find(t=>t.id===training);
        if(!s||s.id===session||'periods-'+s.id===session) throw Error('Choose a separate training session.');
        raw=Uint8Array.from(atob(s.data),c=>c.charCodeAt(0));
      }else{
        const file=$('trainFile').files[0];
        if(!file||!dates.every(Boolean)||dates[0]>=dates[1]) throw Error('Choose a training file and a training date earlier than the replay date.');
        raw=await readFile(file);
      }
      if(token!==generation) return;
      lock=await TTLab.fit(TT.decode(raw),workers,cost,h,offset,session?null:dates[0]);
      if(token!==generation) return;
      stage='replay';
      const result=await TTLab.evaluate(lock,evaluation,session?null:dates[1]);
      if(token!==generation) return;
      if(!result.results.hash.eligible) throw Error('No eligible quote versions to compare.');
      const fresh={...result,training,session,dates:session?null:dates};
      if(savedFile){
        stage='verification';
        const expected=new TextEncoder().encode(JSON.stringify(fresh));
        if(savedFile.size!==expected.length || !new Uint8Array(await savedFile.arrayBuffer()).every((v,i)=>v===expected[i]))
          throw Error('Saved comparison differs from the current inputs, settings or results.');
        if(token!==generation) return;
      }
      report=fresh;
      text('fitStatus',savedFile?'Verified all exported bytes against a fresh comparison.':'');
      placement('co_burst');
    }catch(error){
      if(token!==generation) return;
      report=null;
      $('placementResults').replaceChildren();
      text('fitStatus','Comparison unavailable · '+error.message);
      const failure={status:'invalid',stage,training,session,dates,workers,cost,h,offset,pin:lock?.pin,reason:error.message};
      const button=document.createElement('button');
      button.textContent='Save failed attempt';
      button.onclick=()=>save('attempt',failure);
      $('fitStatus').append(' ',button);
    }finally{
      if(token===generation) $('fit').disabled=false;
    }
  }
  $('fit').onclick=()=>compare();
  $('verifyPlacement').onclick=()=>$('savedComparison').click();
  $('savedComparison').onchange=event=>{
    const file=event.target.files[0];
    event.target.value='';
    if(file) compare(file);
  };
  function placement(selected,reference='hash'){
    const {lock,controls,unseen}=report;
    const results=reference==='hash'?report.results:report.againstCpu;
    const config=lock.config,base=results.hash,arm=results[selected];
    const largest=Math.max(...Object.values(results).map(r=>r.recoverable),1);
    const control=config.controls.find(c=>c.width===config.h&&c.offset===config.offset);
    const featureMap=new Map(config.features.map(f=>[f.symbol,f]));
    const owners=new Map(arm.owners);
    const entries=[...new Set([...featureMap.keys(),...data.symbols])].sort();
    const rows=Object.entries(TTLab.methods).map(([k,title])=>{
      const r=results[k];
      return '<tr tabindex="0" data-method="'+k+'" class="'+(selected===k?'current':'')+'"><td class="symbol">'+title+'</td>'+
        '<td><div class="rateBar"><span style="width:'+width(100*r.recoverable/largest)+'"></span></div></td><td class="num">'+num(r.recoverable)+'</td><td class="num">'+r.rate.toFixed(1)+'</td>'+
        '<td class="num">'+num(r.rescues)+'</td><td class="num">'+num(r.harms)+'</td><td class="num '+(r.net>0?'up':r.net<0?'down':'')+'">'+signed(r.net)+'</td></tr>';
    });
    const trainingRows=entries.map(s=>{
      const f=featureMap.get(s);
      return '<tr><td class="symbol">'+esc(s)+'</td><td class="num">'+(f?num(f.count):'—')+'</td><td class="num">'+(f?num(f.work):'—')+'</td><td class="num">'+(f?num(f.peak):'—')+'</td><td class="num">'+
        (owners.has(s)?'W'+owners.get(s)+(f?'':' · fallback'):'Absent')+'</td></tr>';
    });
    const sensitivity=config.controls.map((o,i)=>'<tr><td>'+o.width/1000+' µs</td><td>'+o.offset/1000+' µs</td><td>'+(o.rotated?'Rotated':'Aligned')+'</td><td class="num">'+(o.discriminated?'Yes':'No')+'</td><td class="num">'+num(BigInt(o.objective))+'</td><td class="num">'+num(controls[i])+'</td></tr>');
    $('placementResults').innerHTML='<section class="panel"><div class="panelHead"><div><h2>Placement comparison</h2><p>'+num(base.eligible)+' matched quotes · '+num(base.intrinsic)+' intrinsic · '+num(base.censored)+' censored · '+unseen.length+' unseen symbols</p></div>'+
      '<div class="row filters"><label>Compare with <select id="reference"><option value="hash">Stable hash</option><option value="cpu">CPU</option></select></label><button id="savePlacement">Export comparison</button></div></div><div class="scroll" id="methods">'+table(['Assignment','Recoverable misses','_Count','_Per 10k','_Rescues','_Harms','_Net'],rows)+'</div>'+
      '<p class="note">Rescues and harms compare the same quotes against '+TTLab.methods[reference]+'. Select a strategy to see worker assignments. With fixed cost, CPU and volume agree.</p></section>'+
      '<section class="panel"><div class="panelHead"><h2>'+TTLab.methods[selected]+' · Worker assignments</h2><div class="row filters"><button id="changes" '+(arm.changed.length?'':'disabled')+'>Changed quotes ('+num(arm.changed.length)+')</button><button class="primary" id="profileMap">Inspect delays →</button></div></div>'+
      '<div class="scroll prior" role="group" aria-label="Table" tabindex="0">'+table(['Symbol','_Training jobs','_Work (ns)','_Peak (ns)','_Replay worker'],trainingRows)+'</div>'+
      '<p class="note">Individual peak headroom · '+config.headroom.map((n,i)=>'W'+i+' '+signed(n)+' ns').join(' · ')+'. Unseen symbols use stable hash.</p><p class="note pin">Training lock · '+lock.pin+'</p></section>'+
      '<section class="panel"><div class="panelHead"><h2>Co-burst sensitivity</h2><small>Development only</small></div><p class="note">'+
      (control.discriminated?'Excess work distinguished at least one training decision.':'No training decision separated workers by excess work. Ties use assigned work, symbol count and worker ID.')+
      ' Training excess at this setting · CPU '+num(BigInt(config.cpuObjective))+' ns² · Co-burst '+num(BigInt(control.objective))+' ns². The objective measures squared excess per bucket. Only replay determines misses.</p>'+
      '<div class="scroll" role="group" aria-label="Table" tabindex="0">'+table(['Bucket','Offset','Training','_Distinct costs','_Objective (ns²)','_Recoverable'],sensitivity)+'</div>'+
      '<p class="note">One independent circular shift per symbol and five-minute training block. This is a diagnostic control. All settings are shown without selecting on replay outcomes.</p></section>';
    $('reference').value=reference;
    $('reference').onchange=()=>placement(selected,$('reference').value);
    $('methods').onclick=event=>{
      const row=event.target.closest('[data-method]');
      if(row) placement(row.dataset.method,reference);
    };
    $('methods').onkeydown=event=>{if(event.key==='Enter')event.target.click()};
    const inspectArm=index=>{
      const replay=TT.simulate(data,config.workers,config.cost,owners);
      const target=index??replay.scores.find(s=>s.outcome==='isolation_recoverable')?.event.i??
        replay.scores.find(s=>s.next).event.i;
      focus(replay,TTLab.methods[selected],target,{pin:lock.pin,owners:arm.owners,reference,key:selected});
    };
    $('profileMap').onclick=()=>inspectArm();
    $('changes').onclick=()=>{
      const box=$('changesTable');
      if(box){box.remove();return}
      const items=arm.changed.map(r=>'<tr tabindex="0" data-impact="'+r.effect+'" data-change="'+r.ordinal+'" ><td>'+num(r.ordinal)+'</td><td>'+esc(r.symbol)+'</td><td class="'+(r.effect==='rescues'?'up':'down')+'">'+(r.effect==='rescues'?'Rescue':'Harm')+'</td><td class="num">'+signed(r.delta)+'</td></tr>');
      $('changes').closest('.panelHead').insertAdjacentHTML('afterend','<div id="changesTable" class="scroll prior" role="group" aria-label="Table" tabindex="0"><label>Show <select id="effectFilter"><option value="">All changes</option><option value="harms">Harms only</option><option value="rescues">Rescues only</option></select></label>'+table(['Seq.','Symbol','Change','_Time saved (ns)'],items)+'</div>');
      $('effectFilter').onchange=event=>{
        for(const row of document.querySelectorAll('[data-impact]'))
          row.hidden=!!event.target.value&&row.dataset.impact!==event.target.value;
      };
      $('changesTable').onclick=event=>{
        const row=event.target.closest('[data-change]');
        if(row) inspectArm(Number(row.dataset.change));
      };
      $('changesTable').onkeydown=event=>{if(event.key==='Enter')event.target.click()};
    };
    $('savePlacement').onclick=()=>save('placement',report);
  }
  return {open,reset,resetTrace,focus,activeRun};
};
