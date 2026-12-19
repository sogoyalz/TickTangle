'use strict';
globalThis.TTShiftView=({$,num,grid,text,count,note,metric,signed,tone,effect,download,retain,inspect})=>{
  let calendar,inputs,result,version=0;
  const status=message=>$('shiftStatus').textContent=message;
  function reset(report,rows){
    version++;calendar=report;inputs=rows;result=null;
    $('shiftBody').replaceChildren();
    $('shiftPanel').hidden=!report?.summary;
    $('shiftSave').hidden=true;
    $('shiftVerify').disabled=$('shiftRun').disabled=false;
    status('');
  }
  function render(){
    const {days,summary:s,lock}=result;
    $('shiftSave').hidden=false;
    if(!s){
      $('shiftBody').innerHTML=grid(['Date','Status'],[...result.failures,...days].map(d=>'<tr>'+text(d.date)+text(d.reason||d.status)+'</tr>'));
      return;
    }
    const {cpu,maps,rows}=lock.config;
    const label=n=>n?'Shift '+n:'Aligned';
    const shifted=rows.slice(1),total=shifted.length;
    const max=Math.max(...rows.map(r=>r.sharedBuckets),1);
    const bar=row=>'<div class="shiftBar">'+label(row.trial)+'<span><i style="width:'+100*row.sharedBuckets/max+'%"></i></span><strong>'+num(row.sharedBuckets)+'</strong></div>';
    const dist=s.distribution.map(d=>'<tr>'+effect(d.gain)+count(d.count)+'</tr>');
    const omit=s.omissions.map(o=>'<tr>'+text(o.date)+effect(o.aligned)+effect(o.p95)+text(o.above?'Yes':'No')+'</tr>');
    const impact=days.map(d=>{
      const p=d.results[0];
      return '<tr><td><button data-aligned-date="'+d.date+'">'+d.date+'</button></td>'+[d.eligible,p.rescues,p.harms,p.net].map(count).join('')+effect(10000*p.net/d.eligible)+'</tr>';
    });
    const trials=rows.map(r=>'<tr><td><button data-trial="'+r.trial+'">'+label(r.trial)+'</button></td>'+
      count(r.sharedBuckets)+text(r.discriminated?'Yes':'No')+count(BigInt(r.objective))+count(r.map+1)+effect(s.gains[r.trial])+'</tr>');
    $('shiftBody').innerHTML='<div class="labMetrics">'+
      metric('Aligned / 10k',signed(s.aligned),'Net rescues vs CPU',tone(s.aligned))+
      metric('Shift p95 / 10k',signed(s.p95),'Rank '+s.rank+' of '+total,tone(s.p95))+
      metric('Distinct maps',num(s.distinct),'Across '+total+' shifts')+
      metric('Tied gains',num(s.ties),'Equal to aligned')+'</div>'+
      note('Aligned gain '+(s.above?'exceeds':'does not exceed')+' the shifted 95th percentile. '+s.below+' shifts scored lower. '+
        s.sameMap+' used the aligned assignment. '+(s.distinct===1?'All shifts gave the same assignment. ':'')+
        'Each date has equal weight. Replaying the same dates adds no independent evidence.')+
      '<details id="shiftImpact"><summary>How much does each date matter?</summary>'+
        note('Aligned co-burst vs CPU. Choose a date to inspect the aligned queues.')+
        grid(['Date','_Eligible','_Rescues','_Harms','_Net','_Net / 10k'],impact)+
        (omit.length?note('Leave out one replay date at a time. Keep all assignments fixed and recalculate both gains per 10,000 on the remaining dates.')+
          grid(['Omitted date','_Aligned','_Shift p95','Above p95'],omit):note('One replay date. No date can be omitted.'))+'</details>'+
      '<details><summary>Gain distribution · '+dist.length+' distinct '+(dist.length===1?'gain':'gains')+'</summary>'+
        grid(['_Net rescues / 10k','_Shifts'],dist)+note('Gains are grouped before rounding. A positive gain means fewer recoverable misses than CPU.')+'</details>'+
      '<div class="ev-options"><label>Inspect<select id="shiftChoice">'+rows.map(r=>'<option value="'+r.trial+'">'+label(r.trial)+'</option>').join('')+
      '</select></label><button id="shiftPrev">Previous</button><button id="shiftNext">Next</button></div>'+
      '<div id="shiftPreview"></div><details id="shiftTrials"><summary>All training fits · aligned and 99 shifts</summary>'+
      grid(['Fit','_Shared bins','Distinct costs','_Overload (ns²)','_Map','_Gain / 10k'],trials)+
      note('Distinct costs means the training penalty distinguished workers for at least one symbol. Map numbers follow first appearance.')+
      '<p class="note pin">Shift lock · '+lock.pin+'</p></details>';
    for(const b of $('shiftImpact').querySelectorAll('[data-aligned-date]'))b.onclick=()=>{
      choose(0);inspect(b.dataset.alignedDate,result,0);
    };
    const select=$('shiftChoice');
    function choose(i){
      const row=rows[i],owners=maps[row.map];
      select.value=String(i);$('shiftPrev').disabled=i===0;$('shiftNext').disabled=i===total;
      const assignments=cpu.map(([symbol,w],j)=>'<tr>'+text(symbol)+text('W'+w)+text('W'+maps[0][j][1])+text('W'+owners[j][1])+'</tr>');
      const ledger=days.map(d=>{
        const p=d.results[row.map];
        return '<tr><td><button data-shift-date="'+d.date+'">'+d.date+'</button></td>'+[d.eligible,d.cpu,p.recoverable,p.rescues,p.harms].map(count).join('')+
          effect(10000*p.net/d.eligible)+'</tr>';
      });
      $('shiftPreview').innerHTML=note('Training bins with multiple symbols · 100 µs each. Each rotation keeps the same jobs and peak demand per symbol within five-minute blocks.')+
        bar(rows[0])+(i?bar(row):'')+grid(['Symbol','CPU','Aligned','Selected · map '+(row.map+1)],assignments)+
        note(label(i)+' vs CPU · '+signed(s.gains[i])+' net rescues per 10,000 eligible quotes. Select a date to inspect its queue. Miss counts exclude intrinsic expirations.')+
        grid(['Date','_Eligible','_CPU misses','_Selected misses','_Rescues','_Harms','_Net / 10k'],ledger);
      for(const b of $('shiftPreview').querySelectorAll('[data-shift-date]'))b.onclick=()=>inspect(b.dataset.shiftDate,result,i);
    }
    select.onchange=()=>choose(Number(select.value));
    $('shiftPrev').onclick=()=>choose(Number(select.value)-1);
    $('shiftNext').onclick=()=>choose(Number(select.value)+1);
    for(const b of $('shiftTrials').querySelectorAll('[data-trial]'))b.onclick=()=>{
      choose(Number(b.dataset.trial));select.focus();select.scrollIntoView({block:'center'});
    };
    choose(1);
  }
  async function run(file){
    const token=++version;
    const pause=async message=>{
      if(token!==version)throw Error('Calendar changed.');
      status(message);await new Promise(resolve=>setTimeout(resolve,0));
    };
    $('shiftRun').disabled=$('shiftVerify').disabled=true;
    const args=[calendar,inputs,pause];
    try{
      if(file?.size>32*1024*1024)throw Error('Shift export exceeds 32 MiB.');
      const fresh=file?await TTShifts.verify(new Uint8Array(await file.arrayBuffer()),...args):await TTShifts.run(...args);
      if(token!==version)return;
      result=fresh;
      if(!fresh.summary)retain(fresh);
      render();
      status(!fresh.summary?'Incomplete shifts. Effects withheld.':(file?'Verified every byte. ':'')+
        'Development only · '+fresh.days.length+' replay dates · '+fresh.lock.config.workers+' workers · '+num(fresh.lock.config.cost)+' ns per job');
    }catch(e){
      if(token===version)status((file?'Verification failed. ':'')+e.message);
    }finally{
      if(token===version)$('shiftRun').disabled=$('shiftVerify').disabled=false;
    }
  }
  $('shiftRun').onclick=()=>run();
  $('shiftSave').onclick=()=>download('calendar-shifts.json',JSON.stringify(result),'application/json');
  $('shiftVerify').onclick=()=>$('shiftFile').click();
  $('shiftFile').onchange=e=>{const f=e.target.files[0];e.target.value='';if(f)run(f)};
  return {reset};
};
