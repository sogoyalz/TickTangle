// Check the actual website exporter. Keep only digests and data row counts.
'use strict';
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {createHash} = require('node:crypto');
require('../website/warmup.js');
require('../website/boundary.js');

const sha = text => createHash('sha256').update(text).digest('hex');

function describe(csv) {
  // The timeline's fixed schema has one physical line per record.
  assert.ok(csv.endsWith('\n'));
  const [header,...records] = csv.slice(0,-1).split('\n');
  assert.ok(header && records.length && records.every(line=>line.length));
  return [records.length,sha(csv)];
}

function matrix(path,pin) {
  const envelope = JSON.parse(readFileSync(path,'utf8'));
  assert.equal(envelope.sha256,pin);
  assert.equal(sha(envelope.payload),pin);
  const timeline = JSON.parse(envelope.payload);
  TTBoundary.validate(timeline);
  for(let runs=1;runs<=timeline.runs.length;runs++){
    const data = {...timeline,runs:timeline.runs.slice(0,runs)};
    for(const name of ['aligned','staggered','edge']){
      for(const arm of [0,1])for(let pair=0;pair<=10;pair++){
        for(const cursor of [-1,0,1]){
          const csv = TTBoundary.csv(data,name,arm,pair,cursor);
          console.log(JSON.stringify([runs,name,arm,pair,cursor,...describe(csv)]));
        }
      }
    }
  }
}

if(require.main===module) matrix(process.argv[2],process.argv[3]);
module.exports = {describe};
