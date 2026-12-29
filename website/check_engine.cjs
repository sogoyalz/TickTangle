// Run with Node.js after building replay_rows and order_book_trace.
'use strict';
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {join}=require('node:path');
const {gzipSync}=require('node:zlib');
global.window=global;
require('./samples.js');
require('./engine.js');
const build=process.argv[2]||'build/release';
function native(name,args,input) {
  return execFileSync(join(build,name),args,{input,encoding:'ascii',maxBuffer:32*1024*1024}).trimEnd().split('\n');
}
function testDepth(data) {
  const lines=native('order_book_trace',['--prefix'],data.raw);
  assert.equal(lines.pop(),'end '+data.events.length+' '+data.jobs.length+' '+data.symbols.length);
  const cursor=TT.cursor(data);
  assert.equal(lines.length,data.jobs.length);
  const compare=(event,n)=>{
    cursor.seek(event.i);
    const {bids,asks}=cursor.depth(event.symbol);
    const live=cursor.orders(event.symbol).sort((a,b)=>BigInt(a.id)<BigInt(b.id)?-1:1);
    let row=[event.i,event.loc,event.type,event.t,event.symbol.padEnd(8),'ok'].join(' ');
    for (const o of live) row+=' '+[o.id,o.side,o.price,o.qty].join(':');
    for(const levels of [bids,asks]){
      row+=' |';
      for(const l of levels) row+=' '+l.join(':');
    }
    assert.equal(row,lines[n]);
  };
  data.jobs.forEach(compare);
  for(let i=data.jobs.length-1;i>=0;i--) compare(data.jobs[i],i);
  cursor.seek(0);
  for (const symbol of data.symbols) assert.deepEqual(cursor.depth(symbol),{bids:[],asks:[]});
}
function testClocks(data,workers,cost) {
  const result=TT.simulate(data,workers,cost);
  const lines=native('replay_rows',[String(cost),String(workers)],gzipSync(data.raw));
  const rows=key=>lines.filter(row=>row.startsWith(key+'\t')).map(row=>row.split('\t').slice(1).join(' '));
  const ahead=[],removed=[];
  for(const entry of rows('busy')) {
    const ordinal=Number(entry.split(' ')[0]);
    const score=result.scores.find(s=>s.event.i===ordinal);
    const period=TT.busyPeriod(data,result,score);
    assert.equal(entry,[ordinal,score.worker,period.begin,score.event.t,score.start,score.finish,score.own].join(' '));
    for(const a of period.ahead)
      ahead.push([ordinal,a.e.i,a.e.loc,a.job.start,a.job.finish,a.role,a.remaining].join(' '));
    for(const loc of period.rivals.keys()){
      const r=period.without(loc);
      removed.push([ordinal,loc,r.finish,r.advance,Number(r.rescued)].join(' '));
    }
  }
  assert.deepEqual(ahead,rows('ahead'));
  assert.deepEqual(removed.sort(),rows('remove').sort());
  const jobs=data.jobs.map(e=>{
    const r=result.timing.get(e.i);
    return [e.i,e.loc,e.type,r.worker,e.t,r.start,r.finish,r.ownStart,r.own].join(' ');
  });
  const versions=result.scores.map(s=>[s.event.loc,s.event.i,s.event.t,s.bid,s.ask,s.next?.i??'-',s.next?.t??'-',s.reason||'-'].join(' '));
  const scores=result.scores.filter(s=>s.next).map(s=>[s.event.loc,s.event.i,s.next.i,s.next.t-s.event.t,s.finish,Number(s.outcome!=='on_time'),s.own,s.delay,s.outcome].join(' '));
  for(const [key,actual] of [['job',jobs],['version',versions.sort()],['score',scores.sort()]]){
    const expected=rows(key);
    if(key!=='job') expected.sort();
    assert.equal(actual.length,expected.length,key);
    actual.forEach((row,i)=>assert.equal(row,expected[i]));
  }
}
let oddTrades=0;
for(const sample of TICK_SAMPLES) {
  const raw=Buffer.from(sample.data,'base64');
  const data=TT.decode(raw);
  testDepth(data);
  for(const [workers,cost] of [[1,300],[2,300],[4,300],[8,300],[2,50],[2,1000]]) testClocks(data,workers,cost);
  assert.throws(()=>TT.decode(raw.subarray(0,-1)),/Incomplete/);
  assert.throws(()=>TT.decode(raw.subarray(0,-14)),/market close/);
  const marker=Buffer.alloc(2);
  const ended=TT.decode(Buffer.concat([raw,marker]));
  assert.deepEqual(ended.events,data.events);
  testDepth(ended);
  testClocks(ended,2,300);
  assert.throws(()=>TT.decode(Buffer.concat([raw,marker,marker])),/after the end marker/);
  // A Nasdaq direct listing price discovery message must not reject the session.
  const last=raw.subarray(data.events.at(-1).offset), listing=Buffer.alloc(50);
  listing.writeUInt16BE(48,0);
  listing[2]='O'.charCodeAt(0);
  last.copy(listing,7,7,13);
  const listed=TT.decode(Buffer.concat([raw.subarray(0,-last.length),listing,last]));
  assert.equal(listed.events.length,data.events.length+1);
  assert.deepEqual(listed.versions.length,data.versions.length);
  testDepth(listed);
  // Non-displayed trades never touch the book. An unusual one must not reject
  // the session, and must not reach the chart.
  const print=data.events.find(e=>e.type==='P');
  if (print) for (const [at,bytes] of [[1,[255,255]],[19,[88]],[20,[0,0,0,0]],[24,[63]]]) {
    const odd=Buffer.from(raw);
    odd.set(bytes,print.offset+2+at);
    const parsed=TT.decode(odd), record=parsed.events[print.i-1];
    assert.equal(record.trade,undefined);
    assert.equal(record.qty,undefined);
    assert.equal(parsed.jobs.length,data.jobs.length);
    assert.equal(parsed.versions.length,data.versions.length);
    testDepth(parsed);
    testClocks(parsed,2,300);
    checkChart(parsed.events,parsed.symbols);
    oddTrades++;
  }
  const bad=Buffer.from(raw);
  bad[data.jobs[0].offset+26]=0;
  assert.throws(()=>TT.decode(bad),/Invalid or duplicate add/);
  console.log(sample.name,data.jobs.length,'book mutations forward and backward,',data.versions.length,'versions across six settings passed');
}

assert(oddTrades>0);
console.log(oddTrades,'unusual trade records matched native replay');

// Existing independently authored histories also include halts, auction
// boundaries, tied timestamps and randomly interleaved reductions.
const histories=execFileSync('python3',['-B','-c',[
  'import sys, base64, json',
  'sys.path.insert(0, "tests/integration")',
  'from check_archive_oracle import history, invalid_cases',
  'for seed in range(100):',
  '    s,t = history(seed)',
  '    def encode(b): return base64.b64encode(b).decode()',
  '    print(json.dumps([encode(b"".join(s.frames)),[encode(x[1]) for x in invalid_cases(s,t)]]))'
].join('\n')],{encoding:'utf8',maxBuffer:4*1024*1024}).trim().split('\n');
assert.equal(histories.length,100);
for(const history of histories) {
  const [base64,edits]=JSON.parse(history);
  const raw=Buffer.from(base64,'base64');
  const data=TT.decode(raw);
  testDepth(data);
  testClocks(data,2,7);
  const cut=data.events.at(-2).offset;
  for(const edit of edits) {
    const corrupted=Buffer.concat([raw.subarray(0,cut),Buffer.from(edit,'base64'),raw.subarray(cut)]);
    assert.throws(()=>TT.decode(corrupted),/Message 157 ·/);
  }
}
console.log('100 generated histories and 1,000 invalid edits passed');

// The largest supported session exercises both limits simultaneously.
const limitSession=require('./limit_fixture.cjs');
const full=TT.decode(limitSession());
assert.equal(full.events.length,50000);
assert.equal(full.symbols.length,1024);
assert.equal(full.jobs.length,47948);
testDepth(full);
testClocks(full,2,300);
assert.throws(()=>TT.decode(limitSession(1024,50001)),/50,000 messages/);
assert.throws(()=>TT.decode(limitSession(1025,5000)),/1,024 instruments/);
assert.throws(()=>TT.decode(Buffer.alloc(TT.maxBytes+1)),/3 MiB/);
console.log('50,000 frames and 1,024 symbols matched native replay, excess inputs rejected');

// Compare the incremental chart with a fresh prefix aggregation after each
// direction, symbol and interval change. No future trade may enter a candle.
function checkChart(events,symbols) {
  const chart=TT.chartCursor(events);
  for (const n of [1,73,1,400]) {
    const {bins,peak}=chart.activity(n);
    const counts=new Uint32Array(n);
    const start=events[0].t,span=Math.max(1,events.at(-1).t-start);
    for(const e of events) counts[Math.min(n-1,Math.floor((e.t-start)*n/span))]++;
    assert.deepEqual(bins,counts);
    assert.equal(peak,Math.max(...counts));
  }
  for(const symbol of symbols.slice(0,2)) for(const width of [1e9,5e9,60e9]) {
    const n=events.length;
    for(const end of [0,1,n>>1,n,n-1,n>>2,n>>2,0,n]) {
      const grouped=new Map();
      for(const e of events.slice(0,end)) {
        if(e.symbol!==symbol || e.trade==null) continue;
        const t=e.t-e.t%width;
        if(!grouped.has(t)) grouped.set(t,{t,o:e.trade,h:e.trade,l:e.trade,c:e.trade,v:0});
        const bar=grouped.get(t);
        bar.h=Math.max(bar.h,e.trade);
        bar.l=Math.min(bar.l,e.trade);
        bar.c=e.trade;
        bar.v+=e.qty;
      }
      assert.deepEqual(chart.candles(end,symbol,width),[...grouped.values()]);
    }
  }
  assert.throws(()=>chart.candles(events.length+1,symbols[0],1e9));
  assert.throws(()=>chart.candles(1,symbols[0],0));
  assert.throws(()=>chart.activity(0));
}
for(const sample of TICK_SAMPLES) {
  const data=TT.decode(Buffer.from(sample.data,'base64'));
  checkChart(data.events,data.symbols);
}
checkChart([100,110,90,115].map(trade=>({t:42,symbol:'X',qty:1,trade})),['X']);
console.log('Chart seek, tied timestamps, interval changes and histogram resize passed');
