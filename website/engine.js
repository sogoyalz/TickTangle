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
    J:[35,'Price band'], N:[20,'Retail interest'], O:[48,'Direct listing'], B:[19,'Broken trade'], I:[50,'Imbalance']
  };
  const maxBytes = 3 * 1024 * 1024, maxEvents = 50000;
  function check(condition, reason) {
    if (!condition) throw new Error(reason);
  }
  // Stop decompression as soon as the output budget is exhausted.
  async function inflate(blob,limit,signal) {
    check(Number.isSafeInteger(limit)&&limit>0&&limit<=64*1024*1024,'Invalid decompression limit');
    check(globalThis.DecompressionStream,'This browser cannot open gzip data. Use an uncompressed file or a current browser.');
    signal?.throwIfAborted();
    const reader=blob.stream().pipeThrough(new DecompressionStream('gzip'),{signal}).getReader();
    const chunks=[];
    let size=0;
    try {
      for(;;) {
        const {value,done}=await reader.read();
        signal?.throwIfAborted();
        if(done) break;
        size+=value.byteLength;
        if(size>limit) {
          await reader.cancel();
          throw new RangeError('Inflated stream exceeds '+limit/1048576+' MiB.');
        }
        chunks.push(value);
      }
    } catch(error) {
      signal?.throwIfAborted();
      if(error instanceof RangeError) throw error;
      throw Error('Invalid or incomplete gzip stream. Check the file and retry.');
    } finally {
      reader.releaseLock();
    }
    const result=new Uint8Array(size);
    let offset=0;
    for(const chunk of chunks){result.set(chunk,offset);offset+=chunk.length}
    return result;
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
  // One chart cursor per loaded session. Only the selected interval and
  // symbol retain history. Undo restores the exact partial candle on rewind.
  function chartCursor(events) {
    let index=0, symbol, width, series=[], undo=[], histogram;
    function candles(end, selected, interval) {
      check(Number.isInteger(end) && end>=0 && end<=events.length, 'Invalid chart cursor');
      check(Number.isSafeInteger(interval) && interval>0, 'Invalid chart interval');
      if (symbol!==selected || width!==interval) {
        index=0; symbol=selected; width=interval; series=[]; undo=[];
      }
      while (index>end) {
        const e=events[--index];
        if (e.symbol!==symbol || e.trade==null) continue;
        const previous=undo.pop();
        if (previous) series[series.length-1]=previous;
        else series.pop();
      }
      while (index<end) {
        const e=events[index++];
        if (e.symbol!==symbol || e.trade==null) continue;
        const t=Math.floor(e.t/width)*width;
        const last=series.at(-1);
        if (!last || last.t!==t) {
          undo.push(null);
          series.push({t,o:e.trade,h:e.trade,l:e.trade,c:e.trade,v:e.qty});
        } else {
          undo.push(last);
          series[series.length-1]={t,o:last.o,h:Math.max(last.h,e.trade),
            l:Math.min(last.l,e.trade),c:e.trade,v:last.v+e.qty};
        }
      }
      // Borrowed view, valid until the next seek.
      return series;
    }
    function activity(count) {
      check(Number.isInteger(count) && count>0, 'Invalid activity width');
      if (histogram?.bins.length===count) return histogram;
      const bins=new Uint32Array(count);
      const start=events[0].t, duration=Math.max(1,events.at(-1).t-start);
      let peak=1;
      for (const e of events) {
        const bucket=Math.min(count-1,Math.floor(count*(e.t-start)/duration));
        peak=Math.max(peak,++bins[bucket]);
      }
      histogram={bins,peak};
      return histogram;
    }
    return {candles,activity};
  }
  // Reversible level deltas make backward stepping exact, including replacements.
  function cursor(session) {
    let index = 0;
    const books = new Map(session.symbols.map(s => [s, levels()]));
    const live = new Map(session.symbols.map(s => [s, new Map()]));
    for(const [symbol,orders] of session.checkpoint||[]) {
      for(const [id,order] of orders) {
        live.get(symbol).set(id,order);
        adjust(books.get(symbol),order,1);
      }
    }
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
    return parseStream(raw,observer,null);
  }
  // Only the private packager uses this path. A regular import must still
  // provide a complete ITCH session. No fabricated messages enter the feed.
  function decodeWindow(raw,clip) {
    check(clip && Array.isArray(clip.ordinals) && clip.ordinals.length<=maxEvents &&
      Number.isSafeInteger(clip.begin) && clip.begin>=0 && Number.isSafeInteger(clip.end) &&
      clip.begin<clip.end && clip.end<=86400000000000,'Invalid window');
    return parseStream(raw,null,clip);
  }
  function snapshot(rows) {
    check(Array.isArray(rows)&&rows.length>0&&rows.length<=1024,'Invalid book count');
    const directory=new Map(),symbols=new Set();
    let total=0;
    for(const row of rows) {
      check(row && Object.keys(row).length===5,'Unexpected checkpoint fields');
      const {loc,name,state,halt,orders}=row;
      check(Number.isInteger(loc)&&loc>0&&loc<=65535&&!directory.has(loc)&&
        typeof name==='string'&&/^[ -~]{1,8}$/.test(name)&&name.trimEnd()===name&&!symbols.has(name)&&
        ['H','P','Q','T'].includes(state)&&['T','H'].includes(halt)&&Array.isArray(orders),'Invalid checkpoint');
      symbols.add(name);
      const stock={name,padded:name.padEnd(8),state,halt:halt==='H',trading:state==='T',
        orders:new Map(),keys:{B:[],S:[]},levels:levels()};
      total+=orders.length;
      check(total<=1000000,'Checkpoint exceeds one million resting orders');
      for(const entry of orders) {
        check(Array.isArray(entry)&&entry.length===4,'Invalid checkpoint order fields');
        const [id,side,qty,price]=entry;
        check(typeof id==='string'&&/^(0|[1-9][0-9]{0,19})$/.test(id)&&BigInt(id)<=0xffffffffffffffffn&&
          !stock.orders.has(id)&&['B','S'].includes(side)&&Number.isInteger(qty)&&qty>0&&qty<=0xffffffff&&
          Number.isInteger(price)&&price>=0&&price<=0xffffffff,'Invalid checkpoint order');
        const order={side,qty,price};
        stock.orders.set(id,order);
        updateLevel(stock,order,1);
      }
      directory.set(loc,stock);
    }
    return directory;
  }
  function parseStream(raw,observer,clip) {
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
    const checkpoint=new Map();
    if(clip) {
      phase=2;
      for(const [loc,s] of snapshot(clip.initial)) {
        stocks.set(loc,s);
        names.add(s.name);
        checkpoint.set(s.name,new Map(s.orders));
        eligibility(s,clip.begin);
        const bid=s.keys.B[0],ask=s.keys.S[0];
        if(s.active && bid && ask && bid<ask) s.last={bid,ask};
      }
    }
    function parse() {
      check(offset+2<=raw.length,'Truncated length');
      const length=view.getUint16(offset), p=offset+2;
      if(!length && !clip) {
        check(p===raw.length,'Unexpected bytes after the end marker');
        offset=p;
        return;
      }
      const i=events.length+1;
      check(i<=maxEvents,'The local viewer supports up to 50,000 messages');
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
      if(clip) {
        const ordinal=clip.ordinals[i-1];
        check(s && 'AFECXDUHhQP'.includes(type) && t>=clip.begin && t<clip.end &&
          Number.isSafeInteger(ordinal)&&ordinal>(i===1?0:clip.ordinals[i-2]),'Invalid clip record');
        e.sourceOrdinal=ordinal;
      }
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
          s.state=char(19);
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
        // Trades never change the book. As in the native replay, an unusual one
        // stays in the feed, without details to show or chart.
        if (s && stockName(24)===s.padded && 'BS'.includes(char(19)) && u32(20))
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
    if(clip) {
      const expected=snapshot(clip.terminal);
      check(clip.ordinals.length===events.length&&expected.size===stocks.size,'Incomplete window');
      for(const [loc,s] of stocks) {
        const target=expected.get(loc);
        check(target && s.name===target.name && s.state===target.state && s.halt===target.halt &&
          s.orders.size===target.orders.size,'Terminal book mismatch');
        for(const [id,order] of target.orders) {
          const actual=s.orders.get(id);
          check(actual && actual.qty===order.qty && actual.price===order.price &&
            actual.side===order.side,'Terminal order mismatch');
        }
      }
    } else check(opened && closed && phase===5,'Session requires market open, market close and end of messages');
    check(stocks.size && jobs.length,'No displayed order updates in session');
    for (const item of stocks.values()) {
      flush(item);
      boundary(item,'session_end');
    }
    versions.sort((a,b)=>a.event.i-b.event.i);
    return {raw,events,versions,jobs,symbols:[...names],
      ...(clip?{checkpoint,window:{begin:clip.begin,end:clip.end}}:{})};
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
  return {inflate,decode,decodeWindow,cursor,chartCursor,simulate,busyPeriod,layouts,maxBytes,maxEvents};
})();
