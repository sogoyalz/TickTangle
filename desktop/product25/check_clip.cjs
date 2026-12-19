'use strict';
const assert=require('node:assert/strict');
require('../../website/engine.js');
const clip=JSON.parse(require('fs').readFileSync(0,'utf8'));
const raw=Buffer.from(clip.raw,'base64');
assert.throws(()=>TT.decode(raw));
const data=TT.decodeWindow(raw,clip);
const cursor=TT.cursor(data);
function verify(stocks){
  for(const s of stocks){
    const expected=new Map(s.orders.map(([id,side,qty,price])=>[id,{side,qty,price}]));
    for(const {id,side,qty,price} of cursor.orders(s.name)){
      const order=expected.get(id);
      assert.ok(order && order.side===side && order.qty===qty && order.price===price);
      expected.delete(id);
    }
    assert.equal(expected.size,0);
  }
}
cursor.seek(data.events.length);
verify(clip.terminal);
cursor.seek(0);
verify(clip.initial);
for(const workers of [1,2,4,8]){
  const sim=TT.simulate(data,workers,300);
  assert.equal(sim.timing.size,data.jobs.length);
  assert.equal(sim.scores.length,data.versions.length);
}
console.log(clip.begin,data.events.length,data.jobs.length,data.versions.length,'terminal and rewind agree');
