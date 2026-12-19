// One small two-sided book per symbol, alternating bid replacements. No archive input.
'use strict';
module.exports = function session(symbols=1024, count=50000) {
  const frames=[];
  function add(type,loc,t,body) {
    const frame=Buffer.alloc(13+body.length);
    frame.writeUInt16BE(frame.length-2);
    frame.write(type,2);
    frame.writeUInt16BE(loc,3);
    frame.writeUIntBE(t,7,6);
    body.copy(frame,13);
    frames.push(frame);
  }
  const name=loc=>('T'+loc).padEnd(8);
  add('S',0,0,Buffer.from('O'));
  for(let loc=1;loc<=symbols;loc++){
    add('R',loc,1,Buffer.concat([Buffer.from(name(loc)),Buffer.alloc(20)]));
    add('H',loc,1,Buffer.from(name(loc)+'T     '));
  }
  let t=34200e9,id=0n;
  add('S',0,t,Buffer.from('Q'));
  const live=[];
  for(let loc=1;loc<=symbols;loc++){
    for(const side of ['B','S']){
      const b=Buffer.alloc(25);
      b.writeBigUInt64BE(++id);
      b.write(side,8);
      b.writeUInt32BE(10,9);
      b.write(name(loc),13);
      b.writeUInt32BE(side==='B'?100:103,21);
      add('A',loc,t+=1000,b);
      if(side==='B') live[loc]=id;
    }
  }
  for(let i=0;frames.length<count-2;i++){
    const loc=1+i%symbols;
    const b=Buffer.alloc(24);
    b.writeBigUInt64BE(live[loc]);
    b.writeBigUInt64BE(++id,8);
    b.writeUInt32BE(10,16);
    b.writeUInt32BE(101-Math.floor(i/symbols)%2,20);
    add('U',loc,t+=1000,b);
    live[loc]=id;
  }
  add('S',0,t+1000,Buffer.from('M'));
  add('S',0,t+2000,Buffer.from('C'));
  return Buffer.concat(frames);
};
