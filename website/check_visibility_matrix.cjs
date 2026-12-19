/* Exercise the on-disk verifier, including a deliberately rehashed CSV.
   Supply a new, private directory so failed cases remain inspectable. */
'use strict';
const assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const {createHash}=require('node:crypto');
const fs=require('node:fs');
const path=require('node:path');
const digest=data=>createHash('sha256').update(data).digest('hex');
const root=process.argv[2];
assert.ok(root,'Supply a fresh private test directory.');
fs.mkdirSync(root,{mode:0o700});
const write=(dest,data)=>fs.writeFileSync(dest,data,{mode:0o600,flag:'wx'});
const tool=path.join(__dirname,'visibility_matrix.cjs');
const invoke=(action,folder,err)=>{
  const run=spawnSync(process.execPath,[tool,action,folder],{encoding:'utf8'});
  if(run.error)throw run.error;
  assert.equal(run.status,err?1:0,run.stderr);
  if(err)assert.match(run.stderr,err);
};
const good=path.join(root,'clean');
invoke('create',good);
invoke('create',good,/EEXIST/);
invoke('verify',good);
const name='summary.csv',manifest='manifest.json';
const files=Object.fromEntries(fs.readdirSync(good).map(f=>[f,fs.readFileSync(path.join(good,f))]));
const info=JSON.parse(files[manifest]);
assert.equal(info.runs.length,140);
const different=files[name].toString().replace('burst,2,300,price,4325,','burst,2,300,price,4326,');
assert.notEqual(digest(different),info.outputs[name]);
info.outputs[name]=digest(different);
for(const [key,edits,message] of [
  ['reattested',{[name]:different,[manifest]:JSON.stringify(info,null,2)+'\n'},/summary.csv differs/],
  ['incomplete',{'transitions.csv':files['transitions.csv'].subarray(0,-1)},/transitions.csv differs/],
  ['missing',{[manifest]:null},/inventory/],
  ['extra',{'another.csv':'unexpected'},/inventory/]
]){
  const dir=path.join(root,key);
  fs.mkdirSync(dir,{mode:0o700});
  for(const [file,data] of Object.entries({...files,...edits}))if(data!==null)write(path.join(dir,file),data);
  invoke('verify',dir,message);
}
console.log('Fresh directory regenerated. Existing destination, rehashed counts, truncated transitions and invalid inventories rejected.');
