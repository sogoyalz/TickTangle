'use strict';
const assert=require('node:assert/strict');
require('./engine.js');
const session=TT.decode(require('./limit_fixture.cjs')(2,100));
const data=session.jobs.slice(4,-1);
const raw=session.raw.subarray(data[0].offset,data.at(-1).offset+2+data.at(-1).length);
const cursor=TT.cursor(session);
function snapshot(n){
  cursor.seek(n);
  return session.symbols.map((name,i)=>({name,loc:i+1,state:'T',halt:'T',
    orders:cursor.orders(name).map(o=>[o.id,o.side,o.qty,o.price])}));
}
const clip={begin:data[0].t,end:data.at(-1).t+1,ordinals:data.map(e=>e.i),
  initial:snapshot(data[0].i-1),terminal:snapshot(data.at(-1).i)};
assert.throws(()=>TT.decode(raw));
const decoded=TT.decodeWindow(raw,clip);
const view=TT.cursor(decoded);
for(const i of [0,1,12,data.length,15,0]){
  cursor.seek(data[0].i-1+i);
  view.seek(i);
  for(const symbol of session.symbols)assert.deepEqual(view.depth(symbol),cursor.depth(symbol));
}
assert.deepEqual(decoded.events.map(e=>e.sourceOrdinal),clip.ordinals);
for(const change of [
  c=>c.initial[0].orders[0].push(999),c=>c.terminal[0].orders[0].push('junk'),
  c=>c.initial[0].orders[0].pop(),c=>c.terminal[0].extra='unexpected',
  c=>c.initial[0].orders[0][2]=0,c=>c.terminal[0].orders[0][3]=Infinity,
  c=>c.ordinals.pop(), c=>c.ordinals[1]=c.ordinals[0], c=>c.begin++, c=>c.end--,
  c=>c.initial[0].orders.push(c.initial[0].orders[0]), c=>c.terminal[0].orders[0][2]++,
  c=>c.terminal[1].state='H',c=>c.initial[1].orders[0][0]='18446744073709551616'
]){
  const bad=structuredClone(clip);
  change(bad);
  assert.throws(()=>TT.decodeWindow(raw,bad));
}
console.log('Checkpoint replay, reverse seek, source ordinals and fourteen rejection cases passed');
