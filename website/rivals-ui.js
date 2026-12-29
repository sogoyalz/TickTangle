'use strict';
globalThis.TTRivalView=({$,esc,num,go,table,download})=>{
  const engine=TTRivals;
  let trace=null,input,model,mask=0,revision=0,original='F3';
  const status=message=>$('rvStatus').textContent=message;
  const cells=values=>'<tr>'+values.map(value=>'<td>'+esc(value)+'</td>').join('')+'</tr>';
  const grid=(headers,rows)=>'<div class="scroll ev-table" role="group" aria-label="Table" tabindex="0">'+table(headers,rows)+'</div>';
  const ids=()=>model.report.rivals;
  const label=bits=>ids().filter((_,i)=>bits&(1<<i)).join(' + ')||'None';
  const fmt=x=>num(x)+' '+input.unit;
  const metric=(head,value,caption,cls='')=>'<div><small>'+head+'</small><strong class="'+cls+'">'+value+'</strong><small>'+caption+'</small></div>';
  function editor(){
    $('rvEdit').hidden=!!trace;
    $('rvApply').hidden=!trace;
    $('rvDeadline').value=input.deadline;
    $('rvUnit').value=input.unit;
    $('rvJobs').replaceChildren();
    if(trace)return;
    function field(i,k,value){
      const title=['Symbol','Arrival','Service'][k]+' for job '+(i+1);
      const attrs=k===0?'type="text" maxlength="8"':'type="number" step="1" min="'+(k===1?0:1)+'"';
      return '<input required aria-label="'+title+'" '+attrs+' value="'+esc(value)+'">';
    }
    $('rvJobs').innerHTML=input.jobs.map((job,i)=>{
      const last=i===input.jobs.length-1;
      return '<div class="rvJob"><span>'+(last?'T':i+1)+'</span>'+job.map((v,k)=>field(i,k,v)).join('')+
        '<button type="button" aria-label="Remove job '+(i+1)+'" data-delete="'+i+'" '+(last?'disabled':'')+'>×</button></div>';
    }).join('');
    $('rvAdd').disabled=input.jobs.length>=24;
    for(const b of $('rvJobs').querySelectorAll('button'))b.onclick=()=>{
      if(!read())return;
      input.jobs.splice(Number(b.dataset.delete),1);
      $('rvCase').value='custom';
      editor();compute();
    };
  }
  function read(){
    const form=$('rvEdit');
    if(!form.reportValidity())return false;
    const jobs=[...$('rvJobs').children].map(job=>{
      const [symbol,arrival,service]=job.querySelectorAll('input');
      return [symbol.value.trim().toUpperCase(),arrival.valueAsNumber,service.valueAsNumber];
    });
    input={unit:$('rvUnit').value,deadline:$('rvDeadline').valueAsNumber,jobs};
    return true;
  }
  function clear(){
    revision++;model=null;mask=0;
    $('rvResults').replaceChildren();
    $('rvSave').disabled=true;
    status('');
  }
  function compute(){
    clear();
    try{model=engine.analyze(input);display()}
    catch(error){status(error.message)}
  }
  function exercise(id='F3',removed=[]){
    trace=null;original=id;
    input=engine.scenario(id);
    $('rvCase').value=id;
    editor();compute();
    mask=ids().reduce((m,s,i)=>removed.includes(s)?m|(1<<i):m,0);
    select(mask);
  }
  function timeline(){
    const {full,target,groups}=model.report,all=groups.length-1;
    const range=Math.max(full,input.deadline);
    const percent=n=>100*n/range+'%';
    const compact=input.jobs.length>96;
    function lane(name,bits){
      const rows=model.rows(bits);
      const segments=(compact?rows.slice(-1):rows).map(({i,symbol,start,finish,cost})=>{
        const type=i===input.jobs.length-1?'target':symbol===target?'own':'other';
        const title=esc(symbol+' · '+num(start)+'–'+fmt(finish));
        return '<span title="'+title+'" class="'+type+'" style="left:'+percent(start)+';width:'+percent(cost)+'">'+
          (cost/range>.065?esc(symbol):'')+'</span>';
      }).join('');
      const finish=groups[bits].finish;
      return '<div class="rvLane"><span>'+name+'</span><div>'+segments+
        '<i style="left:'+percent(input.deadline)+'"></i></div><b class="'+(finish<input.deadline?'up':'down')+'">'+fmt(finish)+'</b></div>';
    }
    return '<div class="rvTimeline">'+lane('Shared',0)+lane('Selected',mask)+lane('Isolated',all)+
      '<p><span>Target '+esc(target)+'</span><span>Earlier own work</span><span>Rivals</span><span>Deadline '+fmt(input.deadline)+'</span></p></div>'+
      (compact?'<p class="note">Only the target block is drawn for long traces. Every preceding job enters the replay.</p>':'');
  }
  function select(bits){
    revision++;mask=bits;
    const {groups,full,own,delay,classification}=model.report,row=groups[mask];
    const after=row.finish<input.deadline?'On time':classification;
    $('rvTotals').innerHTML=metric('Shared finish',fmt(full),classification)+metric('Isolated finish',fmt(own),'Extra delay · '+fmt(delay))+
      metric('Selected finish',fmt(row.finish),fmt(row.advance)+' saved')+
      metric('Selected outcome',after,row.rescued?'One quote rescued':row.finish===input.deadline?'Exactly at deadline':'Deadline · '+fmt(input.deadline),after==='On time'?'up':'down');
    $('rvBars').innerHTML=timeline();
    for(const b of $('rvResults').querySelectorAll('[data-rival]'))b.setAttribute('aria-pressed',String(!!(bits&(1<<Number(b.dataset.rival)))));
    for(const b of $('rvResults').querySelectorAll('[data-set]'))b.setAttribute('aria-pressed',String(Number(b.dataset.set)===bits));
    $('rvChosen').textContent='Removed · '+label(mask);
    const rows=model.rows(bits);
    $('rvLedger').innerHTML=grid(['Job','Symbol','Arrival','Start','Wait','Service','Finish'],
      rows.slice(-96).map(r=>cells([r.i+1,r.symbol,r.t,r.start,r.start-r.t,r.cost,r.finish].map(String))));
    status('');
  }
  function display(){
    const {groups,contributions,delay,permutations,classification,target}=model.report;
    const minimal=groups.filter(g=>g.minimal);
    const origin=trace?'Replay #'+num(trace.binding.ordinal)+' · Worker '+trace.binding.worker+' · Times from busy period start':'Synthetic exercise · Single worker · Feed order breaks ties';
    const message=classification==='Intrinsic'?'Even isolation misses the deadline. Removing competitors cannot rescue this quote.':
      classification==='On time'?'The shared worker already finishes in time. Removing work can still reduce delay.':
      minimal.length===1?'Only one minimal removal set rescues this quote.':'There are '+num(minimal.length)+' minimal removal sets for the same missed quote. Count one rescue.';
    const buttons=ids().map((s,i)=>'<button data-rival="'+i+'">'+esc(s)+'</button>').join('');
    const rows=groups.map(g=>'<tr><td><button data-set="'+g.mask+'">'+esc(label(g.mask))+'</button></td><td>'+fmt(g.finish)+
      '</td><td>'+fmt(g.advance)+'</td><td>'+(g.minimal?'Minimal rescue':g.rescued?'Rescue':g.finish<input.deadline?'On time':'Expired')+'</td></tr>');
    const amounts=contributions.map(({symbol,forward,reverse,numerator},i)=>{
      const g=groups[1<<i],solo=g.rescued?'Yes':'No';
      const value=Number(numerator)/Number(permutations);
      const average=BigInt(numerator)%BigInt(permutations)===0n?num(Number(BigInt(numerator)/BigInt(permutations))):
        '≈ '+value.toLocaleString('en-US',{maximumFractionDigits:4});
      return cells([symbol,fmt(g.advance),solo,fmt(forward),fmt(reverse),average+' '+input.unit]);
    });
    $('rvResults').innerHTML='<div id="rvTotals" class="labMetrics"></div>'+
      '<section class="panel"><div class="panelHead"><h2>Target · '+esc(target)+'</h2><small>'+origin+'</small></div><div id="rvBars"></div>'+
      '<div class="ev-options"><b>Remove rivals</b>'+buttons+'<button data-set="0">Reset</button><button data-set="'+(groups.length-1)+'">Remove all</button></div>'+
      '<p class="note" id="rvChosen"></p><p class="note" id="rvExplanation">'+message+'</p></section>'+
      '<section class="panel"><div class="panelHead"><h2>Removal combinations</h2><small>'+num(groups.length)+' tested · '+num(minimal.length)+' minimal rescues</small></div>'+
      '<div class="rvSets">'+grid(['Remove','Finish','Time saved','Outcome'],rows)+'</div>'+
      '<p class="note">Choose any set to replay it. A minimal rescue fails if you put back any one removed rival. Finishing at the deadline is late.</p></section>'+
      (amounts.length?'<section class="panel"><div class="panelHead"><h2>Who contributed to the delay?</h2><small>'+fmt(delay)+' total · '+num(Number(permutations))+(permutations==='1'?' order':' orders')+'</small></div>'+
      grid(['Rival','Solo saving','Rescues alone','Add A–Z','Add Z–A','All-order mean'],amounts)+
      '<p class="note">Solo savings can overlap. Start with the target alone, then restore rivals in the stated order. Each add column sums to the delay. The mean averages over every order and can be rounded here. This allocates modeled delay, not physical fault.</p></section>':'')+
      '<details class="panel"><summary>Selected FIFO ledger · '+input.unit+'</summary><div id="rvLedger"></div><p class="note">Each job starts at the later of arrival and previous finish. The ledger shows up to the last 96 retained jobs.</p></details>';
    for(const b of $('rvResults').querySelectorAll('[data-set]'))b.onclick=()=>select(Number(b.dataset.set));
    for(const b of $('rvResults').querySelectorAll('[data-rival]'))b.onclick=()=>select(mask^(1<<Number(b.dataset.rival)));
    $('rvSave').disabled=false;
    select(mask);
  }
  function live(data,run,q,period,placement,selected,apply){
    const result=engine.fromTrace(data,run,q,period,placement);
    result.apply=apply;
    clear();trace=result;input=result.input;model=result.model;
    $('rvCase').value='trace';
    mask=ids().reduce((m,s,i)=>[...selected].some(k=>period.rivals.get(k)===s)?m|(1<<i):m,0);
    editor();display();go('rivals');
  }
  for(const [id,fixture] of Object.entries(engine.fixtures))$('rvCase').add(new Option(id+' · '+fixture.title,id));
  $('rvCase').onchange=()=>exercise($('rvCase').value);
  $('rvEdit').oninput=()=>{
    clear();$('rvCase').value='custom';status('Run the edited queue to update the comparison.');
  };
  $('rvEdit').onsubmit=e=>{
    e.preventDefault();if(read()){editor();compute()}
  };
  $('rvAdd').onclick=()=>{
    if(!read())return;
    const taken=new Set(input.jobs.map(j=>j[0]));
    const symbol=[...'BCDEFGHIJKL'].find(s=>!taken.has(s))||'B';
    input.jobs.splice(-1,0,[symbol,input.jobs.at(-1)[1],1]);
    $('rvCase').value='custom';
    editor();compute();
  };
  $('rvReset').onclick=()=>exercise(original);
  $('rvApply').onclick=()=>{
    if(!trace)return;
    const removed=ids().filter((s,i)=>mask&(1<<i));
    if(!trace.apply(removed,model.report.groups[mask]))status('The profiled quote changed. Reopen the current quote to compare it.');
  };
  $('rvBack').onclick=()=>go('interference');
  $('openRivals').onclick=()=>{exercise();go('rivals')};
  $('portfolio').addEventListener('click',event=>{
    if(event.target.id!=='editFixture')return;
    const removed=[...$('portfolio').querySelectorAll('[data-handoff-rival]:checked')].map(b=>b.dataset.handoffRival);
    exercise($('handoffExample').value,removed);go('rivals');
  });
  $('rvSave').onclick=async()=>{
    const token=revision;
    try{
      const value=await engine.record(input,model,mask,trace);
      if(token===revision)download('rival-comparison.json',value,'application/json');
    }catch(error){if(token===revision)status(error.message)}
  };
  $('rvVerify').onclick=()=>$('rvFile').click();
  $('rvFile').onchange=async e=>{
    const file=e.target.files[0];e.target.value='';
    if(!file)return;
    const token=++revision;
    try{
      if(file.size>8*1024*1024)throw Error('File exceeds 8 MiB.');
      const result=await engine.verify(new Uint8Array(await file.arrayBuffer()),trace);
      if(token!==revision)return;
      input=result.input;model=result.model;mask=result.mask;
      if(!trace)$('rvCase').value='custom';
      editor();display();status('Recomputed every combination and restored the saved selection.');
    }catch(error){if(token===revision)status('Verification failed. '+error.message)}
  };
  exercise();
  return {live,forget(){if(trace)exercise()}};
};
