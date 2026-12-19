'use strict';
const assert=require('node:assert/strict');
const {gzipSync}=require('node:zlib');
require('./engine.js');
async function check(){
  const source=Buffer.alloc(1024*1024,98),encoded=gzipSync(source);
  assert.deepEqual(Buffer.from(await TT.inflate(new Blob([encoded]),source.length)),source);
  await assert.rejects(TT.inflate(new Blob([encoded]),source.length-1),/exceeds/);
  await assert.rejects(TT.inflate(new Blob([encoded.subarray(0,-1)]),source.length),/gzip/);
  const corrupt=Buffer.from(encoded);
  corrupt[corrupt.length-8]^=1;
  await assert.rejects(TT.inflate(new Blob([corrupt]),source.length),/gzip/);
  const controller=new AbortController();
  controller.abort();
  await assert.rejects(TT.inflate(new Blob([encoded]),source.length,controller.signal),{name:'AbortError'});
  await assert.rejects(TT.inflate(new Blob([encoded]),Infinity),/limit/);
  console.log('Exact limit, excessive output, truncated gzip, CRC, cancellation and invalid limit passed');
}
check().catch(e=>{console.error(e);process.exitCode=1});
