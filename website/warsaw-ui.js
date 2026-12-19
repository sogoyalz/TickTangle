'use strict';
globalThis.TTWarsawView=({$,esc,text,row,count,rate,integer,grid,card,note,choose,metrics,metric,download})=>{
  const sample=WARSAW_FIXTURE, model=TTWarsaw;
  const names={hash:'Hash',cpu:'CPU',interference:'Interference'};
  const initial={pair:'interference/hash',scenario:'study',workers:2,cost:300,tie:sample.ties[0],
    day:model.dates.at(-1),filter:'all',symbol:'all'};
  let state={...initial};
  const cases=[['study','Complete calendar'],['training-copy','Training day repeated'],
    ['evaluation-copy','Evaluation day repeated'],['zero-exposure','Zero exposure']];
  const signed=n=>(n>0?'+':'')+rate(n);
  const delta=n=>'<span class="'+(n>0?'up':n<0?'down':'')+'">'+signed(n)+'</span>';
  const options=items=>items.map(s=>[String(s),String(s)]);
  function controls(){
    const primary=state.workers===2&&state.cost===300&&state.tie===sample.ties[0];
    return '<section class="panel"><div class="labHead"><div><h2>Three frozen placements</h2>'+
      '<p>Generated Warsaw sessions · Separate from the Nasdaq study</p></div>'+
      '<div class="row"><button id="wsReset">Reset</button><button id="wsSave">Save replay</button>'+
      '<button id="wsVerify">Verify replay</button><input id="wsFile" type="file" accept=".json" hidden></div></div>'+
      '<p class="ev-status-text" id="wsStatus" role="status"></p>'+
      '<div class="ev-options">'+choose('wsScenario','Calendar',cases,state.scenario)+
      choose('wsPair','Compare',sample.pairs.map(([a,b])=>[a+'/'+b,names[a]+' vs '+names[b]]),state.pair)+
      choose('wsWorkers','Workers',options(sample.workers),String(state.workers))+
      choose('wsCost','Service',sample.costs.map(c=>[String(c),integer(c)+' ns']),String(state.cost))+
      choose('wsTie','Symbol priority',[[sample.ties[0],'A → Z'],[sample.ties[1],'Z → A']],state.tie)+
      '<span class="ev-status">'+(primary?'Primary setting':'Sensitivity')+'</span></div></section>';
  }
  function maps(report){
    const labels=model.methods.map(m=>names[m]);
    return card('Frozen worker assignments',grid(['Instrument',...labels],sample.symbols.map(s=>row([
      text(s),...model.methods.map(m=>{
        const w=report.owners[m][s];
        return '<td><span class="ws-worker w'+w+'">W'+w+'</span></td>';
      })])))+note('Trained on '+esc(model.training[0])+' through '+esc(model.training.at(-1))+
        '. Each instrument stays on one worker. Costs and tie priority change the replay without refitting the maps.'));
  }
  function calendar(report){
    if(!report.summary){
      return card('Effects withheld',note('One scheduled date failed validation. No estimates are calculated from the remaining dates.')+
        grid(['Generated date','Status','Reason'],report.days.map(d=>row([text(d.day),text(d.status.replaceAll('_',' ')),text(d.reason)]))));
    }
    const {days,summary:r}=report;
    const max=Math.max(1,...days.map(d=>Math.abs(d.rate)));
    const bars=days.map(d=>{
      const width=50*Math.abs(d.rate)/max;
      return '<button data-ws-day="'+d.day+'" aria-pressed="'+(state.day===d.day)+'"><span>'+d.day+'</span>'+
        '<span class="ev-axis"><b class="'+(d.rate>=0?'better':'worse')+'" style="width:'+width+'%;left:'+
        (d.rate>=0?50:50-width)+'%"></b></span><strong>'+delta(d.rate)+'</strong></button>';
    }).join('');
    const flip=r.equalDay*r.pooled<0;
    return metrics([metric('Equal day / 10k',delta(r.equalDay),'Five dates, equal weight'),
      metric('Pooled / 10k',delta(r.pooled),integer(r.eligible)+' eligible quotes'),
      metric('Rescues',integer(r.rescues),'Reference misses avoided'),
      metric('Harms',integer(r.harms),'New misses on candidate')])+
      '<div class="ws-split">'+card('Net rescues per 10,000','<div class="ws-bars">'+bars+'</div>'+
        note('Select a date to inspect its quotes. Positive values favor the candidate. Each bar uses that day’s exposure.'))+
        maps(report)+'</div>'+
      card('Daily paired outcomes',grid(['Date','_Eligible','_Intrinsic','_Reference misses¹','_Candidate misses¹','_Rescues','_Harms','_Net'],
        days.map(d=>row([text(d.day),...[d.eligible,d.intrinsic,d.reference,d.candidate,d.rescues,d.harms,d.net].map(count)])))+
        note('¹ Recoverable misses only. Intrinsic misses also expire in isolation. Net equals rescues minus harms. Each day has five additional censored versions.')+
        (flip?'<p class="ws-flip">The estimates have opposite signs. Each date contributes one fifth to the first rate. The busiest date contributes '+
          rate(100*Math.max(...days.map(d=>d.eligible))/r.eligible)+'% of the pooled exposure.</p>':''));
  }
  function detail(report){
    const d=report.days.find(d=>d.day===state.day);
    const [a,b]=report.pair.split('/');
    const change=q=>q.own>=q.due?'Intrinsic':q.finishes[a]<q.due?
      (q.finishes[b]>=q.due?'Rescue':'Both on time'):(q.finishes[b]<q.due?'Harm':'Both late');
    const rows=d.quotes.filter(q=>(state.filter==='all'||state.filter===change(q))&&
      (state.symbol==='all'||q.symbol===state.symbol)).map(q=>{
      const type=change(q);
      return row([text(q.symbol),count(q.index+1),count(q.t),count(q.due-q.t),count(q.own-q.t),
        count(q.finishes[b]-q.t),count(q.finishes[a]-q.t),
        '<td class="'+(type==='Rescue'?'up':type==='Harm'?'down':'')+'">'+type+'</td>']);
    });
    return card('Quote deadlines','<div class="ev-options">'+choose('wsDate','Day',options(model.dates),state.day)+
      choose('wsSymbol','Instrument',[['all','All instruments'],...options(sample.symbols)],state.symbol)+
      choose('wsChange','Outcome',[['all','All outcomes'],...options(['Rescue','Harm','Intrinsic','Both on time','Both late'])],state.filter)+
      '<small>'+rows.length+' of '+d.eligible+' eligible quotes</small></div>'+
      grid(['Instrument','_Job','_Arrival','_Lifetime','_Isolated','_'+names[b]+' latency','_'+names[a]+' latency','Change'],rows,'No quotes match the selected filters.')+
      note('Times in ns. Arrival is relative to window start. Job numbers are local to each instrument. A latency at or above lifetime misses the deadline. Filters leave the full workload in both queues.'));
  }
  function sensitivity(){
    const rows=sample.costs.map(cost=>{
      const r=model.run({...state,cost}).summary;
      return row(['<td><button data-ws-cost="'+cost+'" aria-pressed="'+(state.cost===cost)+'">'+integer(cost)+'</button></td>',
        count(r.rescues),count(r.harms),count(r.net),'<td class="num">'+delta(r.equalDay)+'</td>','<td class="num">'+delta(r.pooled)+'</td>']);
    });
    return card('Service cost sensitivity',grid(['_Cost (ns)','_Rescues','_Harms','_Net','_Equal day / 10k','_Pooled / 10k'],rows)+
      note('Select a modeled cost to replay the same dates. The 12 settings reuse the same five sessions. These are descriptive results on generated inputs.'));
  }
  function render(){
    const report=model.run(state);
    $('warsaw').innerHTML=controls()+calendar(report)+(report.summary?detail(report)+sensitivity():maps(report));
    const fields={wsScenario:'scenario',wsPair:'pair',wsWorkers:'workers',wsCost:'cost',wsTie:'tie',
                  wsDate:'day',wsChange:'filter',wsSymbol:'symbol'};
    for(const [id,key] of Object.entries(fields)){
      if(!$(id)) continue;
      $(id).onchange=e=>{
        state[key]=typeof initial[key]==='number'?Number(e.target.value):e.target.value;
        render();
        $(id).focus({preventScroll:true});
      };
    }
    for(const button of $('warsaw').querySelectorAll('[data-ws-day],[data-ws-cost]')){
      button.onclick=()=>{
        const {wsDay,wsCost}=button.dataset;
        if(wsDay) state.day=wsDay; else state.cost=Number(wsCost);
        render();
        const focus=wsDay?'wsDate':'wsCost';
        $(focus).focus({preventScroll:true});
        $(focus).scrollIntoView({block:'center'});
      };
    }
    $('wsReset').onclick=()=>{state={...initial};render()};
    $('wsVerify').onclick=()=>$('wsFile').click();
    $('wsFile').onchange=async event=>{
      const input=event.target,file=input.files[0];
      if(!file) return;
      input.value='';
      $('wsVerify').disabled=true;
      try{
        if(file.size>1024*1024) throw Error('Oversized replay');
        const bytes=await file.arrayBuffer();
        if(input!==$('wsFile')) return;
        const settings=model.verify(new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes));
        state={...initial,...settings};
        render();
        $('wsStatus').textContent='Verified against a fresh replay of the generated inputs.';
      }catch{
        if(input===$('wsFile')) $('wsStatus').textContent='Verification failed. Select an unchanged Warsaw replay export.';
      }finally{
        if(input===$('wsFile')) $('wsVerify').disabled=false;
      }
    };
    $('wsSave').onclick=()=>download('warsaw-generated.json',JSON.stringify(report),'application/json');
  }
  return {open(){if(!$('warsaw').children.length) render()}};
};
