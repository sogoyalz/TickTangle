;(()=>{
'use strict';
const $=id=>document.getElementById(id);
const days=Object.keys(archive.dates).sort(),names=Object.keys(archive.lookup);
const query=new URLSearchParams(location.search);
const num=n=>n.toLocaleString('en-US');
const total=a=>a.reduce((sum,n)=>sum+n,0);
const clock=i=>String(Math.floor((570+i)/60)).padStart(2,'0')+':'+String((570+i)%60).padStart(2,'0');
const label=d=>d+' Dec'+(d==='17'?' *':'');
const full=['AAPL','MSFT','NVDA'];
let active=days.includes(query.get('day'))?query.get('day'):'12';
let minute=Number(query.get('minute'));
if(!Number.isInteger(minute)||minute<0||minute>=390)minute=0;
let chosen='',values={},request=0;
const create=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e};
for(const d of days)$('date').add(new Option(label(d)+' 2025',d));
function changeDay(d){
 active=d;
 draw();
}
function link(){
 const supported=full.includes(chosen);
 $('open').href='day-'+active+'.html?symbol='+(supported?chosen:'AAPL')+'&minute='+minute;
 $('open').textContent='Open '+label(active)+' →';
 $('scope').textContent=(supported?'Opens '+chosen:'Opens AAPL')+' at '+clock(minute)+' ET on the minute chart. Prices and replay cover AAPL, MSFT and NVDA only.';
}
function readout(){
 const row=values[active];
 $('clock').value=clock(minute);
 $('seek').value=minute;
 $('seek').setAttribute('aria-valuetext',clock(minute)+' ET');
 $('value').textContent=clock(minute)+' ET · '+(row?num(row[minute])+' updates':'Not listed');
 $('cursor').setAttribute('x',minute*3);
 $('legend').textContent='Daily updates and activity at '+clock(minute)+' ET · '+(chosen||'All instruments');
 for(const button of $('compare').children){
   const a=values[button.dataset.day];
   button.lastChild.textContent=a?num(a[minute])+' at '+clock(minute):'—';
 }
 link();
}
function draw(){
 $('date').value=active;
 const sums=days.map(d=>values[d]?total(values[d]):null),max=Math.max(1,...sums);
 const leaders=archive.dates[active].leaders;
 $('leadersTitle').textContent='Most active · '+label(active);
 $('leaders').replaceChildren();
 for(const [name,n] of leaders){
   const button=create('button',''),bar=create('i','');
   bar.className='bar';
   bar.style.width=(n*100/leaders[0][1])+'%';
   button.append(create('b',name),create('span',num(n)),bar,create('small',(100*n/total(archive.dates[active].market)).toFixed(2)+'% of updates'));
   button.setAttribute('aria-pressed',String(name===chosen));
   button.onclick=()=>{$('results').replaceChildren();load(name);$('search').focus()};
   $('leaders').append(button);
 }
 $('sessions').replaceChildren();
 $('compare').replaceChildren();
 days.forEach((d,i)=>{
   const val=sums[i],short=val==null?'—':Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:1}).format(val);
   for(const id of ['sessions','compare']){
     const b=create('button','');
     b.dataset.day=d;
     b.setAttribute('aria-pressed',String(d===active));
     b.onclick=()=>{changeDay(d);$(id).children[i].focus({preventScroll:true})};
     b.append(create('b',label(d)));
     if(id==='sessions'){
       b.append(create('strong',short),create('small',val==null?'Not listed':'updates'));
     }else{
       const bar=create('i','');
       bar.style.width=(100*(val||0)/max)+'%';
       b.append(bar,create('strong',val==null?'Not listed':num(val)),create('span',''));
     }
     $(id).append(b);
   }
 });
 const row=values[active],peak=row?Math.max(...row):0;
 $('title').textContent=(chosen||'All instruments')+' · '+label(active);
 $('summary').textContent=(row?num(total(row))+' updates · Peak '+num(peak)+' per minute':'No listing in this session')+' · '+num(archive.dates[active].count)+' symbols in directory';
 const bars=row?row.map((n,i)=>'M'+(i*3+1)+' 184v-'+(180*n/Math.max(1,peak))).join(''):'';
 $('chart').innerHTML='<path stroke="#303847" d="M0 4H1170M0 94H1170M0 184H1170"/><path stroke="#ab96ff" stroke-width="2" d="'+bars+'"/><rect id="cursor" width="3" height="185" fill="#5ef0c0"/>';
 $('peak').disabled=!peak;
 readout();
}
async function load(name){
 const ticket=++request;
 $('save').disabled=true;
 $('status').textContent='Loading activity…';
 try{
   const next={};
   if(name){
     const [listed,payload]=archive.lookup[name];
     const bytes=Uint8Array.from(atob(payload),c=>c.charCodeAt(0));
     const size=days.length*390*4;
     const raw=await TT.inflate(new Blob([bytes]),size);
     if(ticket!==request)return;
     if(raw.length!==size)throw Error('Incomplete minute series');
     const v=new DataView(raw.buffer,raw.byteOffset,raw.byteLength);
     days.forEach((d,i)=>{
       if(listed.includes(d))next[d]=Array.from({length:390},(_,m)=>v.getUint32(4*(390*i+m),true));
     });
   }else for(const d of days)next[d]=archive.dates[d].market;
   chosen=name;
   values=next;
   if($('search').value.toUpperCase()!==name)$('search').value=name;
   $('status').textContent='';$('save').disabled=false;
   draw();
 }catch(error){
   if(ticket===request)$('status').textContent='Unable to load this symbol. Previous selection retained. '+error.message;
 }
}
function suggest(){
 const query=$('search').value.trim().toUpperCase();
 const options=query?names.filter(s=>s.startsWith(query)).slice(0,8):full;
 $('results').replaceChildren();
 for(const s of ['',...options]){
   const b=create('button',s||'All instruments');
   b.onclick=()=>{load(s);$('results').replaceChildren()};
   $('results').append(b);
 }
 if(query&&!Object.hasOwn(archive.lookup,query)){
   request++;
   $('save').disabled=true;
   $('status').textContent=(options.length?'Select an instrument.':'No matching instrument.')+' Displaying '+(chosen||'all instruments')+'.';
 }else load(query);
}
$('search').oninput=suggest;
$('search').onkeydown=e=>{
 if(e.key==='Escape'){e.preventDefault();$('results').replaceChildren();load(chosen)}
 if(e.key==='Enter'&&$('results').children[1])$('results').children[1].click();
};
$('date').onchange=e=>changeDay(e.target.value);
$('peak').onclick=()=>{const a=values[active];minute=a.indexOf(Math.max(...a));readout()};
$('seek').oninput=e=>{minute=Number(e.target.value);readout()};
$('clock').onchange=e=>{
 const [h,m]=e.target.value.split(':').map(Number),i=h*60+m-570;
 if(Number.isInteger(i)&&i>=0&&i<390)minute=i;
 readout();
};
$('chart').onpointerdown=e=>{
 const rect=e.currentTarget.getBoundingClientRect();
 minute=Math.max(0,Math.min(389,Math.floor((e.clientX-rect.left)*390/rect.width)));
 readout();
};
$('save').onclick=()=>{
 const csv=['date,status,symbol,minute_et,updates'];
 for(const d of days){
   const status=d==='17'?'amended':'regular';
   for(let i=0;i<390;i++)csv.push(['2025-12-'+d,status,chosen||'ALL_INSTRUMENTS',clock(i),values[d]?.[i]??''].join(','));
 }
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([csv.join('\n')+'\n'],{type:'text/csv'}));
 a.download='December-2025-'+(chosen||'all-instruments')+'.csv';
 a.click();
 setTimeout(()=>URL.revokeObjectURL(a.href),30000);
};
$('search').placeholder=num(names.length)+' symbols';
load('');
if(Object.hasOwn(archive.lookup,query.get('symbol')))load(query.get('symbol'));
})();
