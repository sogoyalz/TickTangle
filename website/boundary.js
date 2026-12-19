// Warm-up clocks are relative to the start of measurement. No clock in one
// trial is subtracted from a clock in another trial.
'use strict';
globalThis.TTBoundary=(()=>{
  const cases=['aligned','staggered','edge'];
  const labels=['Not due','Awaiting dispatch','Preparing','Handoff','In service','Finished'];
  const owners=[[0,0,1,1],[0,1,0,1]];
  const name=i=>i?'Reference':'Workspace';
  const seq=n=>Array.from({length:n},(_,k)=>k);
  const zero=()=>Array(6).fill(0);
  const pin=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
  const check=(ok,reason)=>{if(!ok)throw Error('Queue timeline · '+reason)};
  function snapshot(history,trial,trace,cursor){
    if(!trace)return null;
    const lanes=[zero(),zero()],all=zero(),rows=[];
    const first=history.length-trace.clocks.length;
    trace.clocks.forEach((stamps,i)=>{
      const [ordinal,loc,due]=history[first+i], worker=owners[trial.arm][loc-1];
      const times=[due,...stamps];
      let stage=0;
      while(stage<5&&times[stage]<=cursor)stage++;
      lanes[worker][stage]++;
      all[stage]++;
      rows.push({ordinal,loc,worker,times,stage});
    });
    return {lanes,all,rows};
  }
  function validate(data){
    check(data?.kind==='boundary'&&data.schema===1&&data.scope==='synthetic_boundary'&&
      data.transfer_qualified===false&&data.release_authorized===false&&pin(data.binary)&&
      Array.isArray(data.runs)&&[1,2].includes(data.runs.length),'Unknown run or scope.');
    const seen=new Set();
    for(const key of cases){
      const history=data.history?.[key];
      check(Array.isArray(history)&&history.length===1344,'Incomplete history.');
      history.forEach((job,i)=>{
        const offset=i%84,loc=offset<33?1:offset<66?2:offset<75?3:4;
        let due=(Math.floor(i/84)-16)*250000;
        if(key==='staggered')due+=(loc-1)*50000;
        if(key==='edge'&&i>=1260)due=-1;
        check(Array.isArray(job)&&job.length===3&&job[0]===1279+i&&job[1]===loc&&job[2]===due,
          'Workload changed.');
      });
      for(const run of data.runs){
        if(key===cases[0]){
          TTWarmup.validate({warmup:run.report,warmup_receipt_sha256:run.pin});
          check(!seen.has(run.pin),'Repeated receipt.');seen.add(run.pin);
        }
        const digest=run.streams?.[key];
        check(pin(digest)&&!seen.has(digest),'Missing or repeated stream.');seen.add(digest);
        const g=run.report.cases[key], traces=run.traces?.[key];
        check(Array.isArray(traces)&&traces.length===44,'Missing trial.');
        traces.forEach((trace,i)=>{
          const trial=g.trials[i];
          if(trial.status!=='ok'){check(trace===null,'Invalid trial has clocks.');return}
          check(Array.isArray(trace?.clocks)&&trace.clocks.length===trial.prefix_ms*336&&
            Array.isArray(trace.at)&&trace.at.length===2,'Invalid trace length.');
          const offset=1344-trace.clocks.length;
          let producer=-Infinity;
          const end=[-Infinity,-Infinity],counts=[zero(),zero()],bands=[[0,0,0],[0,0,0]];
          trace.clocks.forEach((r,j)=>{
            const [,loc,due]=history[offset+j],worker=owners[trial.arm][loc-1];
            check(Array.isArray(r)&&r.length===4&&r.every(Number.isSafeInteger),'Invalid timestamp.');
            const [a,p,s,f]=r;
            check(Math.max(producer,due)<=a&&a<=p&&Math.max(p,end[worker])<=s&&s<=f,
              'Dispatch order or worker FIFO changed.');
            producer=p;end[worker]=f;
            const bucket=a>0?1:p>0?2:s>0?3:f>0?4:5;
            counts[worker][bucket]++;
            if(f>g.epsilon_ns)bands[worker][0]++;
            if(f>0)bands[worker][1]++;
            if(f> -g.epsilon_ns)bands[worker][2]++;
          });
          trial.workers.forEach((w,k)=>{
            check(w.margin_ns===-end[k]&&w.unissued===counts[k][1]&&
              w.unfinished.every((n,j)=>n===bands[k][j])&&Array.isArray(trace.at[k])&&
              trace.at[k].length===6&&counts[k].every((n,j)=>trace.at[k][j]===n),
              'Worker totals disagree with clocks.');
          });
        });
      }
    }
  }
  function matches(data,key,arm,pair){
    return data.runs.flatMap((run,r)=>{
      const group=run.report.cases[key];
      const matches=[];
      group.trials.forEach((t,i)=>{
        if(t.pair===pair&&t.arm===arm)matches.push({r,t,trace:run.traces[key][i],eps:group.epsilon_ns});
      });
      return matches.sort((a,b)=>a.t.prefix_ms-b.t.prefix_ms);
    });
  }
  function classify(pair){
    if(pair.some(item=>!item.trace))return 'Invalid';
    const states=pair.map(x=>TTWarmup.state(x.t));
    if(states.includes('Near'))return 'Near';
    if(states.every(v=>v==='Clear'))return 'Clear';
    return states.every(v=>v==='Busy')?'Busy':'Mixed';
  }
  function csv(data,key,arm,pair,cursor){
    const lines=['receipt_sha256,workload,placement,pair,position,prefix_ms,status,cursor_ns,ordinal,locate,worker,due_ns,attempt_ns,before_publish_ns,start_ns,finish_ns,stage'];
    for(const {r,t,trace} of matches(data,key,arm,pair)){
      const base=[data.runs[r].pin,key,arm,pair,t.position,t.prefix_ms,t.status,cursor];
      const result=snapshot(data.history[key],t,trace,cursor);
      if(!result){lines.push(base.concat(Array(9).fill('')).join(','));continue}
      for(const row of result.rows)
        lines.push([...base,row.ordinal,row.loc,row.worker,...row.times,labels[row.stage]].join(','));
    }
    return lines.join('\n')+'\n';
  }
  function view(data,state,h){
    const {card,choose,note}=h;
    const choices=[['aligned','Aligned'],['staggered','Staggered'],['edge','Last burst at −1 ns']];
    return '<div class="panel ev-options bt-filters"><a href="#hardware">← Hardware</a>'+
      choose('btWork','Workload',choices,state.work)+
      choose('btMap','Placement',[['0','A · packed'],['1','B · split']],state.map)+
      choose('btPair','Pair',seq(11).map(i=>[String(i),i?String(i):'Unscored']),state.pair)+
      '<button id="btExport">Export pair</button></div>'+
      card('Warm-up outcomes','<div class="bt-body" id="btOverview"></div>'+
        note('At measurement start, Clear and Busy apply to both histories. Mixed means only one cleared. Near marks clock uncertainty. Choose a pair to inspect the jobs.'),'Ten measured pairs')+
      card('Where was the work?',
        '<div class="bt-body"><div class="bt-cursor"><output id="btTime" for="btSlider"></output>'+
        '<div><button id="btPrev" aria-label="Previous event time">←</button><button id="btZero">Measurement start</button>'+
        '<button id="btNext" aria-label="Next event time">→</button></div></div>'+
        '<input id="btSlider" aria-label="Nanoseconds from measurement start" type="range" step="1">'+
        '<div class="bt-axis"><span id="btMin"></span><span id="btMax"></span></div>'+
        '<div id="btBars"></div><div class="bt-key">'+labels.map((l,i)=>'<span><i class="bt-c'+i+'"></i>'+l+'</span>').join('')+'</div>'+
        '<div id="btStats"></div></div>'+note('Select a bar to inspect that trial. Handoff runs from the pre-publication stamp to worker start. It includes publishing and scheduling time. Actual ring occupancy is unknown.'),'Warm-up jobs only')+
      card('Dispatch and service clocks','<div class="ev-options bt-filters">'+
        choose('btStage','Stage',[['pending','Due and unfinished'],['all','All jobs'],...labels.map((v,i)=>[String(i),v])],state.filter)+
        choose('btWorker','Worker',[['all','Both'],['0','W0'],['1','W1']],state.worker)+
        '<button id="btBack">Previous</button><span id="btRange"></span><button id="btMore">Next</button></div>'+
        '<div id="btTable"></div>'+note('All clocks are in ns relative to measurement start. A transition at the cursor has already occurred. Each run has its own clock origin. Pair numbers identify repeat order, not independent sessions.'),'Source order')+
      card('Run identities',data.runs.map((r,i)=>note(name(i)+' receipt · '+r.pin)).join('')+
        note('Native program · '+data.binary)+note('Full timestamps affect performance. No hardware transfer or historical outcome is established.'));
  }
  function bind(data,state,h){
    const {$,integer,grid,row,text,count,download}=h;
    const key=state.work, arm=Number(state.map), pair=Number(state.pair);
    const chosen=matches(data,key,arm,pair);
    const times=new Set([0]);
    for(const {trace,eps,t} of chosen){
      times.add(-eps);times.add(eps);
      if(!trace)continue;
      for(const item of snapshot(data.history[key],t,trace,0).rows)for(const stamp of item.times)times.add(stamp);
    }
    const ticks=[...times].sort((a,b)=>a-b);
    const fmt=n=>(n>0?'+':'')+integer(n)+' ns';
    const slider=$('btSlider');
    slider.min=ticks[0];slider.max=ticks.at(-1);
    $('btMin').textContent=fmt(ticks[0]);$('btMax').textContent=fmt(ticks.at(-1));
    $('btOverview').innerHTML=data.runs.map((r,k)=>{
      const results=seq(10).map(i=>classify(matches(data,key,arm,i+1).filter(m=>m.r===k)));
      return '<div class="bt-group"><div><b>'+name(k)+'</b><small>'+results.filter(v=>v==='Clear').length+
        ' / 10 clear · ±'+integer(r.report.cases[key].epsilon_ns)+' ns</small></div><div class="bt-pairs">'+
        results.map((result,i)=>'<button class="warm-'+result+'" aria-pressed="'+(pair===i+1)+'" data-run="'+k+'" data-pair="'+(i+1)+'">'+
          (i+1)+'<strong>'+result+'</strong></button>').join('')+'</div></div>';
    }).join('');
    $('btOverview').querySelectorAll('button').forEach(b=>b.onclick=()=>{
      state.run=Number(b.dataset.run);
      $('btPair').value=b.dataset.pair;
      $('btPair').dispatchEvent(new Event('change'));
    });
    // Prioritize unfinished work for the run the reader selected.
    const start=state.run===1&&data.runs.length===2?2:0;
    const selected=chosen.slice(start,start+2);
    let cursor=0, lane=start+Math.max(0,selected.findIndex(item=>TTWarmup.state(item.t)!=='Clear')), page=0;
    const size=12;
    function draw(){
      slider.value=cursor;
      $('btTime').textContent=fmt(cursor);
      $('btPrev').disabled=cursor===ticks[0];$('btNext').disabled=cursor===ticks.at(-1);
      const samples=chosen.map(({t,trace})=>snapshot(data.history[key],t,trace,cursor));
      $('btBars').innerHTML=chosen.map(({r,t},i)=>{
        const result=samples[i];
        const title=name(r)+' · '+t.prefix_ms+' ms';
        const bar=result?result.all.map((n,k)=>'<i class="bt-c'+k+'" style="width:'+100*n/result.rows.length+'%" title="'+
          labels[k]+' · '+n+'"></i>').join(''):'';
        const pending=result?result.all.slice(1,5).reduce((a,b)=>a+b):null;
        return '<button class="bt-bar" data-lane="'+i+'" aria-pressed="'+(lane===i)+'"><span>'+title+'</span>'+
          '<span class="bt-track">'+bar+'</span><b>'+(result?integer(pending)+' pending':t.status)+'</b></button>';
      }).join('');
      $('btBars').querySelectorAll('button').forEach(b=>b.onclick=()=>{
        lane=Number(b.dataset.lane);page=0;draw();$('btBars').children[lane].focus({preventScroll:true});
      });
      const item=samples[lane],t=chosen[lane].t;
      $('btStats').innerHTML=item?'<div class="bt-totals">'+labels.map((label,i)=>'<div><small>'+label+'</small><b>'+
        integer(item.all[i])+'</b><small>W0 '+integer(item.lanes[0][i])+' · W1 '+integer(item.lanes[1][i])+'</small></div>').join('')+
        '</div>':'<p>Trial failed · '+t.status+'. No clock estimates.</p>';
      const rows=(item?.rows||[]).filter(x=>(state.worker==='all'||x.worker===Number(state.worker))&&
        (state.filter==='all'||(state.filter==='pending'?x.stage>0&&x.stage<5:x.stage===Number(state.filter))));
      const start=page*size,end=Math.min(start+size,rows.length);
      $('btBack').disabled=!page;$('btMore').disabled=end===rows.length;
      $('btRange').textContent=rows.length?(start+1)+'–'+end+' of '+rows.length:'0 jobs';
      const columns=['Ordinal','Symbol','Worker','Stage','Due','Attempt','Pre-publish','Start','Finish'];
      $('btTable').innerHTML=grid(columns,rows.slice(start,end).map(x=>row([
        count(x.ordinal),text('SYN'+x.loc),text('W'+x.worker),text(labels[x.stage]),...x.times.map(count)])),
        item?'No jobs match at this instant. Try All jobs or move the cursor.':'Failed trial. Clocks withheld.');
      $('btTable').querySelectorAll('tr td:not([colspan])').forEach(td=>td.dataset.field=columns[td.cellIndex]);
    }
    function seek(t){cursor=t;page=0;draw()}
    slider.oninput=()=>seek(Number(slider.value));
    $('btZero').onclick=()=>seek(0);
    $('btPrev').onclick=()=>seek(ticks.findLast(v=>v<cursor)??cursor);
    $('btNext').onclick=()=>seek(ticks.find(v=>v>cursor)??cursor);
    $('btBack').onclick=()=>{page--;draw()};
    $('btMore').onclick=()=>{page++;draw()};
    $('btStage').onchange=e=>{state.filter=e.target.value;page=0;draw()};
    $('btWorker').onchange=e=>{state.worker=e.target.value;page=0;draw()};
    $('btExport').onclick=()=>download('boundary-pair.csv',csv(data,key,arm,pair,cursor),'text/csv');
    draw();
  }
  return {validate,snapshot,matches,classify,csv,view,bind,labels};
})();
