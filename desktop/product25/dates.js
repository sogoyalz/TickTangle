
document.addEventListener('DOMContentLoaded',()=>{
 const day=globalThis.TT_DAY, d=day.date.slice(-2);
 const bar=document.createElement('div');
 bar.className='md-line';
 const back=document.createElement('a');
 back.href='index.html?day='+d;
 back.textContent='← Session explorer';
 back.style.color='var(--accent)';
 const select=document.createElement('select');
 select.className='choice';
 select.setAttribute('aria-label','Switch trading date');
 for(const value of day.dates)select.add(new Option(value+' Dec 2025'+(value==='17'?' · Amended':''),value,false,value===d));
 const current=()=>document.querySelector('[data-stock][aria-pressed=true]').dataset.stock;
 select.onchange=()=>location.href='day-'+select.value+'.html?symbol='+current()+'&minute='+document.getElementById('mdSeek').value;
 back.onclick=()=>{back.href='index.html?day='+d+'&symbol='+current()+'&minute='+document.getElementById('mdSeek').value};
 bar.append(back,select);
 const panel=document.getElementById('market');
 panel.prepend(bar);
 if(d==='17'){
   const warning=document.createElement('p');
   warning.style.color='#ffc675';
   warning.textContent='Amended replay only · Two pre-open directory tier corrections. Excluded from the original evaluation.';
   bar.after(warning);
 }
 const query=new URLSearchParams(location.search);
 const stock=query.get('symbol');
 if(Object.hasOwn(day.series,stock))document.querySelector('[data-stock="'+stock+'"]').click();
 const minute=Number(query.get('minute'));
 if(Number.isInteger(minute)&&minute>=0&&minute<390){
   const seek=document.getElementById('mdSeek');
   seek.value=minute;
   seek.dispatchEvent(new Event('input'));
 }
});
