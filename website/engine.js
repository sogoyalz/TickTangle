/* TickTangle local replay. Time and price stay in integer ns and ticks.
   Only order identifiers need the full unsigned 64-bit range. */
'use strict';
globalThis.TT = (() => {
  const layouts = {
    S:[12,'System event'], R:[39,'Directory'], H:[25,'Trading action'],
    A:[36,'Add order'], F:[40,'Attributed add'], E:[31,'Execution'], C:[36,'Priced execution'],
    X:[23,'Cancel'], D:[19,'Delete'], U:[35,'Replace'], P:[44,'Trade'], Q:[40,'Cross'],
    h:[21,'Operational halt'], Y:[20,'Short sale restriction'], L:[26,'Participant position'],
    V:[35,'Circuit breaker levels'], W:[12,'Circuit breaker status'], K:[28,'IPO quote'],
    J:[35,'Price band'], N:[20,'Retail interest'], B:[19,'Broken trade'], I:[50,'Imbalance']
  };
  const maxBytes = 3 * 1024 * 1024, maxEvents = 50000;
  function check(condition, reason) {
    if (!condition) throw new Error(reason);
  }
  function levels() {
    return {B:new Map(), S:new Map()};
  }
  function adjust(book, order, sign) {
    if (!order) return;
    const side = book[order.side];
    const q = (side.get(order.price) || 0) + sign * order.qty;
    if (q) side.set(order.price, q);
    else side.delete(order.price);
  }
  // Reversible level deltas make backward stepping exact, including replacements.
  function cursor(session) {
    let index = 0;
    const books = new Map(session.symbols.map(s => [s, levels()]));
    const live = new Map(session.symbols.map(s => [s, new Map()]));
    function move(e, dir) {
      if (!e.job) return;
      const orders = live.get(e.symbol);
      const key = e.newOrder || e.order;
      if (dir === 1) {
        orders.delete(e.order);
        if (e.after) orders.set(key,e.after);
      } else {
        orders.delete(key);
        if (e.before) orders.set(e.order,e.before);
      }
      adjust(books.get(e.symbol), e.before, -dir);
      adjust(books.get(e.symbol), e.after, dir);
    }
    return {
      seek(n) {
        check(Number.isInteger(n) && n >= 0 && n <= session.events.length, 'Invalid cursor');
        while (index < n) move(session.events[index++], 1);
        while (index > n) move(session.events[--index], -1);
      },
      orders(symbol) {
        return Array.from(live.get(symbol), ([id,order])=>({id,...order}));
      },
      depth(symbol) {
        const {B,S} = books.get(symbol);
        return {bids:[...B].sort((a,b)=>b[0]-a[0]), asks:[...S].sort((a,b)=>a[0]-b[0])};
      }
    };
  }
  // Keep price keys in best-first order for quote observations during ingestion.
  function updateLevel(stock, order, sign) {
    if (!order) return;
    const {side,price} = order;
    const keys = stock.keys[side], levels = stock.levels[side];
    const had = levels.has(price);
    adjust(stock.levels, order, sign);
    if (had === levels.has(price)) return;
    let lo=0, hi=keys.length;
    while (lo<hi) {
      const mid = (lo+hi)>>1;
      if (side==='B' ? keys[mid]>price : keys[mid]<price) lo=mid+1;
      else hi=mid;
    }
    if (had) keys.splice(lo,1);
    else keys.splice(lo,0,price);
  }
  // Optional observation hooks expose scalars only. They cannot replace a
  // primary barrier, change the live orders or modify the eligibility mask.
  function decode(raw,observer=null) {
    check(raw instanceof Uint8Array && raw.length && raw.length <= maxBytes,'Expected a nonempty ITCH stream up to 3 MiB');
    const view = new DataView(raw.buffer,raw.byteOffset,raw.byteLength);
    const events=[], stocks=new Map(), names=new Set(), versions=[], jobs=[];
    let offset=0, phase=-1, opened=false, closed=false, previous=0;
    function flush(stock) {
      const group=stock.group;
      if (!group) return;
      observer?.settle(stock.name);
      const old=stock.last;
      if (old && (old.bid!==group.bid || old.ask!==group.ask)) {
        if (stock.pending) versions.push({...stock.pending, next:group.event});
        stock.pending=group;
      }
      stock.last=group;
      stock.group=null;
    }
    function boundary(stock, reason) {
      observer?.end(stock.name,reason);
      if (stock.pending) versions.push({...stock.pending,reason});
      stock.last=stock.group=stock.pending=null;
    }
    function advance(s,t) {
      if (s.group && s.group.event.t!==t) flush(s);
    }
    function eligibility(s,t) {
      advance(s,t);
      const active = phase===2 && s.trading && !s.halt;
      if (s.active && !active) boundary(s,'nontrading');
      s.active=active;
    }
    function parse() {
      const i=events.length+1;
      check(i<=maxEvents,'The local viewer supports up to 50,000 messages');
      check(offset+2<=raw.length,'Truncated length');
      const length=view.getUint16(offset), p=offset+2;
      check(p+length<=raw.length && length>=11,'Incomplete message');
      const u32=n=>view.getUint32(p+n), id=n=>view.getBigUint64(p+n).toString();
      const char=n=>String.fromCharCode(raw[p+n]);
      const stockName=n=>String.fromCharCode(...raw.subarray(p+n,p+n+8));
      const type=char(0),loc=view.getUint16(p+1),t=view.getUint16(p+5)*4294967296+u32(7);
      check(layouts[type]?.[0]===length,'Unsupported type or wrong ITCH 5.0 length');
      check(t>=previous && t<86400000000000,'Timestamp reversed or outside session day');
      check(phase<5 && (phase>=0 || type==='S'),'Expected one session starting at S/O');
      const s=stocks.get(loc);
      const e={i,type,t,loc,offset,length,tracking:view.getUint16(p+3),symbol:s?.name};
      if (type==='S') {
        const next='OSQMEC'.indexOf(char(11));
        check(!loc && next>phase && (phase>=0 || next===0),'Invalid system event sequence');
        e.detail=['Start of messages','System hours','Market open','Market close','After system hours','End of messages'][next];
        phase=next;
        opened ||= phase===2;
        closed ||= phase===3;
        if ([2,3,4].includes(phase)) for (const item of stocks.values()) eligibility(item,t);
      } else if (type==='R') {
        const padded=stockName(11), name=padded.trimEnd();
        check(loc && !s && name && /^[ -~]{8}$/.test(padded) && !names.has(name),'Invalid or duplicate directory entry');
        check(stocks.size<1024,'Viewer limit of 1,024 instruments exceeded');
        e.symbol=name;
        names.add(name);
        stocks.set(loc,{name,padded,orders:new Map(),keys:{B:[],S:[]},levels:levels()});
      } else if ('HhQ'.includes(type)) {
        check(s && stockName(type==='Q'?19:11)===s.padded,'Boundary stock does not match the directory');
        if (type==='H') {
          check('HPQT'.includes(char(19)),'Unknown trading state');
          s.trading=char(19)==='T';
          e.detail={H:'Halted',P:'Paused',Q:'Quotes only',T:'Trading'}[char(19)];
          eligibility(s,t);
        } else if (type==='h') {
          check('QBX'.includes(char(19)) && 'HT'.includes(char(20)),'Invalid operational halt');
          if (char(19)==='Q') {
            s.halt=char(20)==='H';
            eligibility(s,t);
          }
        } else {
          advance(s,t);
          boundary(s,'auction');
        }
      } else if (type==='P') {
        check(s && stockName(24)===s.padded && 'BS'.includes(char(19)) && u32(20),'Invalid trade');
        Object.assign(e,{order:id(11),side:char(19),qty:u32(20),price:u32(32),trade:u32(32)});
      } else if ('AFECXDU'.includes(type)) {
        check(s,'Unknown stock locate');
        const key=id(11), old=s.orders.get(key);
        let after;
        e.order=key;
        e.job=true;
        if ('AF'.includes(type)) {
          check(!old && stockName(24)===s.padded && 'BS'.includes(char(19)) && u32(20),'Invalid or duplicate add');
          after={side:char(19),qty:u32(20),price:u32(32)};
        } else {
          check(old,'Unknown live order');
          if (type==='U') {
            e.newOrder=id(19);
            check(!s.orders.has(e.newOrder) && u32(27),'Invalid replacement');
            after={side:old.side,qty:u32(27),price:u32(31)};
          } else {
            e.qty=type==='D'?old.qty:u32(19);
            check(e.qty && e.qty<=old.qty,'Invalid reduction');
            if (e.qty<old.qty) after={...old,qty:old.qty-e.qty};
            if (type==='C') {
              check('YN'.includes(char(31)),'Invalid execution printability');
              if (char(31)==='Y') e.trade=u32(32);
            }
            if (type==='E') e.trade=old.price;
          }
          s.orders.delete(key);
        }
        if (after) s.orders.set(e.newOrder || key,after);
        e.before=old;
        e.after=after;
        e.side=(after || old).side;
        e.price=type==='C'?u32(32):(after || old).price;
        e.qty ??= after.qty;
        jobs.push(e);
        advance(s,t);
        updateLevel(s,old,-1);
        updateLevel(s,after,1);
        const bid=s.keys.B[0],ask=s.keys.S[0];
        e.bid=bid;
        e.ask=ask;
        if (s.active) {
          if (!bid || !ask || bid>=ask) boundary(s,bid==null || ask==null?'missing_side':!bid || !ask?'zero_price':'locked_or_crossed');
          else {
            s.group={event:e,bid,ask};
            observer?.visit(s.name,i,t,bid,ask,s.levels.B.get(bid),s.levels.S.get(ask));
          }
        }
      }
      previous=t;
      events.push(e);
      offset=p+length;
    }
    while (offset<raw.length) {
      try { parse(); }
      catch (error) { throw new Error('Message '+(events.length+1)+' · '+error.message); }
    }
    check(opened && closed && phase===5,'Session requires market open, market close and end of messages');
    check(stocks.size && jobs.length,'No displayed order updates in session');
    for (const item of stocks.values()) {
      flush(item);
      boundary(item,'session_end');
    }
    versions.sort((a,b)=>a.event.i-b.event.i);
    return {raw,events,versions,jobs,symbols:[...names]};
  }
  function simulate(session, workers, cost, owners=null) {
    check([1,2,4,8].includes(workers) && Number.isInteger(cost) && cost>=1 && cost<=1000000,'Invalid simulation settings');
    if (owners) {
      check(owners instanceof Map && owners.size===session.symbols.length &&
        session.symbols.every(s=>Number.isInteger(owners.get(s)) && owners.get(s)>=0 && owners.get(s)<workers),
        'Invalid or incomplete worker assignment');
    }
    const shared=Array(workers).fill(0), isolated=new Map(), timing=new Map();
    for (const job of session.jobs) {
      const worker=owners?owners.get(job.symbol):job.loc%workers, start=Math.max(job.t,shared[worker]);
      const ownStart=Math.max(job.t,isolated.get(job.loc)||0);
      const finish=start+cost, own=ownStart+cost;
      check(finish>=own && Number.isSafeInteger(finish),'Inconsistent FIFO clock');
      shared[worker]=finish;
      isolated.set(job.loc,own);
      timing.set(job.i,{worker,start,finish,ownStart,own,delay:finish-own});
    }
    const scores=session.versions.map(v=>{
      const clock=timing.get(v.event.i), deadline=v.next?.t;
      const outcome=!v.next?'censored':clock.finish<deadline?'on_time':clock.own>=deadline?'intrinsic':'isolation_recoverable';
      return {...v,...clock,outcome};
    });
    return {timing,scores,workers,cost};
  }
  // Walk one worker backwards to its last idle instant. A completed job
  // still belongs in the replay if its wait propagated to a later job.
  function busyPeriod(session, run, score) {
    const target=score.event, ahead=[], rivals=new Map();
    let arrival=target.t;
    for (let i=target.i-2;i>=0;i--) {
      const e=session.events[i], job=run.timing.get(e.i);
      if (!job || job.worker!==score.worker) continue;
      if (job.finish<=arrival) break;
      arrival=e.t;
      const role=job.finish<=target.t?'completed_before_arrival':job.start<target.t?'in_service':'queued_ahead';
      const remaining=Math.max(0,job.finish-Math.max(target.t,job.start));
      ahead.push({e,job,role,remaining});
      if (e.loc!==target.loc) rivals.set(e.loc,e.symbol);
    }
    ahead.reverse();
    function replay(keep) {
      let free=arrival;
      for(const {e} of ahead) if(keep(e)) free=Math.max(e.t,free)+run.cost;
      return Math.max(target.t,free)+run.cost;
    }
    check(ahead.reduce((n,item)=>n+item.remaining,0)===score.start-target.t,'Queue wait mismatch');
    check(replay(e=>e.loc===target.loc)===score.own,'Own-symbol timing mismatch');
    function remove(locs) {
      check([...locs].every(loc=>rivals.has(loc)),'Unknown rival');
      const finish=replay(e=>!locs.has(e.loc));
      return {finish,advance:score.finish-finish,
        rescued:Boolean(score.next && score.finish>=score.next.t && finish<score.next.t)};
    }
    return {ahead,rivals,without:loc=>remove(new Set([loc])),remove,begin:arrival};
  }
  return {decode,cursor,simulate,busyPeriod,layouts,maxBytes,maxEvents};
})();
