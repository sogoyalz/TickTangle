'use strict';
globalThis.TTVisibilityView=({$,esc,num,money,time,go,table,pager,pageSize,outcomes,download})=>{
  const model=TTVisibility,labels={price:'Last update',stable:'First stable price',size:'Price + size'};
  const kinds={price:'New price',size:'Size only',baseline:'Baseline',return:'Price returned',discarded:'Interrupted',unchanged:'No change'};
  const defaultFilters={
    all:['All groups',()=>true],
    changed:['Stable price changed outcome',g=>g.price?.outcome!==g.stable?.outcome],
    earlier:['Earlier stable price',g=>g.price?.barrier!==g.stable?.barrier],
    size:['Size only',g=>g.kind==='size'],
    shorter:['Shorter with size',g=>g.price?.next&&g.size.lifetime<g.price.lifetime],
    returns:['Price returned',g=>g.rawPrice&&!g.price&&!g.discarded&&g.kind!=='baseline'],
    censored:['Censored',g=>g.price?.reason||g.size?.reason],
    discarded:['Interrupted',g=>g.discarded]
  };
  const td=v=>'<td>'+esc(v)+'</td>',n=v=>'<td class="num">'+num(v)+'</td>';
  const grid=(headers,rows)=>'<div class="scroll ev-table" role="group" aria-label="Table" tabindex="0">'+table(headers,rows,'No groups match this filter.')+'</div>';
  const note=v=>'<p class="note">'+v+'</p>';
  const status=v=>$('visStatus').textContent=v;
  const stamp=v=>num(v)+' ns';
  const outcome=q=>q?outcomes[q.outcome]:'—';
  const reason=r=>r.replaceAll('_',' ');
  let filters,result,selected,visible,page,request=0;
  function labelCells(el){
    const names=[...el.querySelectorAll('th')].map(th=>th.textContent);
    for(const row of el.querySelectorAll('tbody tr')){
      for(const cell of row.cells)cell.dataset.field=names[cell.cellIndex];
    }
  }
  function describe(g){
    const p=g.price,b=g.stable,q=g.size;
    if(g.discarded)return 'A '+reason(g.discarded)+' boundary interrupts this timestamp. No rule publishes the unfinished group.';
    if(g.kind==='baseline')return 'This is the first complete observation of a valid episode. It establishes a baseline.';
    if(!p)return (g.rawPrice?'The price moved and returned within this timestamp. ':'')+
      (q?'Only the quantity at the best bid or ask changed. Price + size publishes a new version.':
        'The final price and displayed quantities match the preceding group. No new version starts.');
    const parts=[];
    if(p.barrier!==b.barrier)parts.push('The final price holds from #'+num(b.barrier)+'. Waiting for #'+num(p.barrier)+' adds '+stamp(p.shared-b.shared)+' to shared latency.');
    else parts.push('Both price rules publish at #'+num(p.barrier)+'.');
    if(!p.next)parts.push('The price version ends at a '+reason(p.reason)+' boundary without a successor.');
    if(q.next!==p.next)parts.push('A change in best-level quantity sets a separate deadline for price + size.');
    if(p.shared===p.lifetime||b.shared===b.lifetime||q.shared===q.lifetime)parts.push('Finishing exactly at a deadline counts as late.');
    return parts.join(' ');
  }
  function detail(g){
    const slots=model.keys.map(k=>g[k]).filter(Boolean);
    const scale=Math.max(1,...slots.flatMap(s=>[s.shared,s.lifetime||0]));
    const pct=v=>100*v/scale+'%';
    const lanes=model.keys.map(k=>{
      const q=g[k];
      if(!q)return '<div class="visLane"><b>'+labels[k]+'</b><small>No version starts here</small></div>';
      const end=q.next?'<i style="left:'+pct(q.lifetime)+'"></i>':'';
      const state=q.outcome==='on_time'?'up':!q.next?'':'down';
      return '<div class="visLane"><b>'+labels[k]+'</b><div class="visRail"><span style="width:'+pct(q.shared)+'"></span>'+
        '<em style="width:'+pct(q.isolated)+'"></em>'+end+'</div><strong class="'+state+'">'+outcome(q)+'</strong></div>';
    }).join('');
    const clocks=model.keys.filter(k=>g[k]).map(k=>{
      const q=g[k];
      const target=q.next?'<button data-vis-next="'+q.next+'">#'+num(q.next)+' →</button>':esc(reason(q.reason));
      return '<tr>'+td(labels[k])+td('#'+num(q.barrier))+n(q.shared)+n(q.isolated)+(q.next?n(q.lifetime):td('—'))+'<td>'+target+'</td></tr>';
    });
    const {data,run}=result;
    const book=TT.cursor(data),updates=[];
    for(const e of data.events.slice(g.first-1,g.last)){
      if(!e.job)continue;
      book.seek(e.i);
      const {bids,asks}=book.depth(e.symbol);
      const fmt=level=>level?money(level[0])+' × '+num(level[1]):'—';
      const clock=run.timing.get(e.i);
      const flag=e.symbol!==g.symbol?'Other symbol':g.stable?.barrier===e.i&&g.last!==e.i?'Stable price':
        e.i===g.last?'Group end':'Intermediate';
      updates.push('<tr>'+td('#'+num(e.i))+td(e.symbol)+td('W'+clock.worker)+td(TT.layouts[e.type][1])+
        td(fmt(bids[0]))+td(fmt(asks[0]))+n(clock.finish-g.t)+td(flag)+'</tr>');
    }
    $('visDetail').innerHTML='<div class="panelHead"><h2>'+esc(g.symbol)+' · '+kinds[g.kind]+'</h2><small>'+time(g.t,9)+' · #'+num(g.first)+(g.first!==g.last?'–'+num(g.last):'')+'</small></div>'+
      note(describe(g))+(slots.length?'<div class="visPlot">'+lanes+'</div><div class="visLegend"><span>Shared finish</span><span>Isolated finish</span><span>Deadline</span></div>'+
        grid(['Rule','Barrier','_Shared (ns)','_Isolated (ns)','_Lifetime (ns)','Next change'],clocks):'')+
      '<details id="visWire" open><summary>Updates in wire order · '+num(updates.length)+'</summary>'+
      grid(['Job','Symbol','Worker','Update','Bid × size','Ask × size','_Finish (ns)','Role'],updates)+
      note('Displayed quantities are totals at each best price. Times start at this group’s arrival. Other symbols between the first and last job keep their place in the FIFO.')+'</details>';
    for(const tbl of $('visDetail').querySelectorAll('table'))labelCells(tbl);
    for(const b of $('visDetail').querySelectorAll('[data-vis-next]'))b.onclick=()=>{
      const i=Number(b.dataset.visNext);
      const next=result.groups.find(r=>r.last===i||r.stable?.barrier===i);
      $('visFilter').value='all';selectGroup(next);
    };
  }
  function list(){
    const start=page*pageSize;
    const rows=visible.slice(start,start+pageSize).map(g=>'<tr class="'+(g===selected?'current':'')+'"><td><button data-vis-id="'+g.last+'" aria-pressed="'+(g===selected)+'">#'+num(g.last)+'</button></td>'+
      td(g.symbol)+td(time(g.t,9))+td(kinds[g.kind])+n(g.jobs)+model.keys.map(k=>td(outcome(g[k]))).join('')+'</tr>');
    $('visTable').innerHTML=grid(['Last job','Symbol','Arrival','Group','_Jobs',...Object.values(labels)],rows);
    labelCells($('visTable'));
    pager($('visPager'),page,visible.length,i=>{page=i;list()});
    for(const b of $('visTable').querySelectorAll('[data-vis-id]'))b.onclick=()=>{
      selectGroup(visible.find(g=>g.last===Number(b.dataset.visId)));
      $('visDetail').scrollIntoView({block:'start'});
    };
  }
  function selectGroup(preferred){
    visible=result.groups.filter(filters[$('visFilter').value][1]);
    selected=visible.includes(preferred)?preferred:visible[0];
    const index=visible.indexOf(selected);
    page=Math.max(0,Math.floor(index/pageSize));
    $('visPrev').disabled=index<=0;
    $('visNext').disabled=index<0||index===visible.length-1;
    $('visPosition').textContent=num(index+1)+' of '+num(visible.length);
    if(selected)detail(selected);
    else $('visDetail').innerHTML=note('No groups match. Try a different filter.');
    list();
  }
  function draw(ordinal){
    const {groups,totals,counts:c,changes}=result;
    filters={...defaultFilters};
    const name=value=>value==='absent'?'No version':outcomes[value];
    const transitions=changes.map(({rule,from,to,count},i)=>{
      const key='cell'+i;
      filters[key]=[labels[rule]+' · '+name(from)+' → '+name(to),
        g=>(g.price?.outcome??'absent')===from&&g[rule]?.outcome===to];
      return '<tr>'+td(labels[rule])+td(name(from))+td(name(to))+
        '<td class="num"><button data-vis-cell="'+key+'">'+num(count)+' →</button></td></tr>';
    });
    const rows=model.keys.map(k=>{
      const v=totals[k];
      return '<tr>'+td(labels[k])+[v.eligible,v.censored,v.on_time,v.intrinsic,v.isolation_recoverable].map(n).join('')+
        '<td class="num">'+(v.per10k===null?'—':v.per10k.toFixed(2))+'</td></tr>';
    });
    $('visBody').innerHTML='<section class="panel">'+grid(['Rule','_Eligible','_Censored','_On time','_Intrinsic','_Recoverable','_Recoverable / 10k'],rows)+
      note('Last update uses the final book job for that symbol at each timestamp. First stable price starts at the earliest job after which the final price holds. Price + size uses the last job and counts changes in best-level quantity too. It has its own eligible set.')+
      '<details id="visTransitions"><summary>Which outcomes changed?</summary>'+
      note('Each row matches the same symbol and timestamp. No version means only size changed. Censored means the rule found no later change before a boundary. Select a count to inspect those groups.')+
      grid(['Comparison','Last update','Alternative','_Groups'],transitions)+'</details>'+
      '</section><section class="panel"><div class="ev-options"><label>Show<select id="visFilter"></select></label>'+
      '<button id="visPrev">Previous</button><small id="visPosition"></small><button id="visNext">Next</button></div><div id="visDetail"></div></section>'+
      '<section class="panel"><div class="panelHead"><h2>Timestamp groups</h2><small>'+num(groups.length)+' groups · All symbols</small></div>'+
      note('Across the full example, '+num(c.rawPrice)+' price transitions and '+num(c.rawSize)+' price or size transitions occurred before grouping. '+
        num(c.returns)+' groups returned to the previous price. '+num(c.discarded)+' were interrupted by a boundary. '+
        num(c.earlier)+' prices settled early and '+num(c.changed)+' outcomes changed. '+num(c.sizeOnly)+' versions began on size alone.')+
      '<div id="visTable"></div><div class="pager" id="visPager"></div></section>'+
      note('Synthetic sensitivity check · Worker = stock locate modulo workers. Timing is simulated. The frozen study uses the last update and price only.');
    for(const [k,[label,predicate]] of Object.entries(filters))$('visFilter').add(new Option(label+' ('+num(groups.filter(predicate).length)+')',k));
    for(const tbl of $('visBody').querySelectorAll('table'))labelCells(tbl);
    $('visFilter').onchange=()=>selectGroup();
    for(const b of $('visTransitions').querySelectorAll('[data-vis-cell]'))b.onclick=()=>{
      $('visFilter').value=b.dataset.visCell;
      selectGroup();
      $('visFilter').focus();
      $('visFilter').scrollIntoView({block:'center'});
    };
    $('visPrev').onclick=()=>selectGroup(visible[visible.indexOf(selected)-1]);
    $('visNext').onclick=()=>selectGroup(visible[visible.indexOf(selected)+1]);
    selectGroup(groups.find(g=>g.last===ordinal)||groups.find(g=>g.price?.barrier!==g.stable?.barrier)||groups.find(g=>g.size?.next));
  }
  async function compute(file){
    const token=++request,id=$('visCase').value,workers=Number($('visWorkers').value),cost=Number($('visCost').value);
    const previous=result?.report.id===id?selected?.last:null;
    $('visSave').disabled=$('visVerify').disabled=true;
    if(!file){result=null;$('visBody').replaceChildren()}
    status(file?'Recomputing all groups…':'Replaying generated updates…');
    try{
      if(file?.size>16*1024*1024)throw Error('Comparison exceeds 16 MiB.');
      const next=file?await model.verify(new Uint8Array(await file.arrayBuffer()),id,workers,cost):await model.example(id,workers,cost);
      if(token!==request)return;
      result=next;draw(previous);
      status((file?'Verified every byte. ':'')+num(result.data.jobs.length)+' jobs · '+num(result.counts.changed)+(result.counts.changed===1?' outcome':' outcomes')+' changed by the earlier price rule · '+num(result.counts.shortened)+(result.counts.shortened===1?' deadline':' deadlines')+' shortened by size');
    }catch(e){
      if(token===request)status((file?'Verification failed. ':'')+e.message);
    }finally{
      if(token===request)$('visSave').disabled=$('visVerify').disabled=!result;
    }
  }
  for(const [id,name] of Object.entries(model.scenarios))$('visCase').add(new Option(name,id));
  $('visCase').onchange=()=>{
    $('visCost').value=['ties','f16'].includes($('visCase').value)?'1000':'300';
    compute();
  };
  $('visWorkers').onchange=$('visCost').onchange=()=>compute();
  $('visReset').onclick=()=>{selected=null;$('visCase').value='ties';$('visWorkers').value='2';$('visCase').onchange()};
  $('visOpen').onclick=()=>go('visibility');
  $('visBack').onclick=()=>go('simulation');
  $('visVerify').onclick=()=>$('visFile').click();
  $('visFile').onchange=e=>{const f=e.target.files[0];e.target.value='';if(f)compute(f)};
  $('visSave').onclick=()=>download('visibility.json',JSON.stringify(result.report),'application/json');
  return {open(){if(!result)compute()}};
};
