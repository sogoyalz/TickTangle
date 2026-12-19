/* Run the complete generated quote visibility grid in a fresh private folder. */
'use strict';
global.window=global;
const fs=require('node:fs');
const path=require('node:path');
const {createHash}=require('node:crypto');
const modules=['samples.js','engine.js','analysis.js','calendar.js','visibility.js'];
for(const name of modules)require('./'+name);
const hash=data=>createHash('sha256').update(data).digest('hex');
const requireValid=(ok,message)=>{if(!ok)throw Error(message)};
const workers=[1,2,4,8],costs=[50,300,500,1000,2000];
const ids=['ties','f16','open','burst','calm','pair_train','pair_test'];
function sources(){
  return Object.fromEntries([...modules,'visibility_matrix.cjs'].map(file=>[file,hash(fs.readFileSync(path.join(__dirname,file)))]));
}
function labels(groups){
  // Ignore clocks and outcomes. Workload settings must not change the
  // observed population, successor keys, group barriers or censor masks.
  return hash(JSON.stringify(groups.map(g=>[g.symbol,g.t,g.first,g.last,g.kind,g.discarded,
    g.bid,g.ask,g.bidQty,g.askQty,...TTVisibility.keys.map(k=>{
      const s=g[k];return s?[s.barrier,s.next,s.reason]:null;
    })])));
}
async function build(){
  const source=sources();
  requireValid(Object.keys(TTVisibility.scenarios).length===ids.length&&ids.every(id=>Object.hasOwn(TTVisibility.scenarios,id)),
    'Generated inventory changed. Review the full comparison grid.');
  const summary=['example,workers,cost_ns,rule,eligible,censored,on_time,intrinsic,isolation_recoverable,recoverable_per_10000'];
  const transitions=['example,workers,cost_ns,rule,price_outcome,alternate_outcome,groups'];
  const runs=[],failures=[];
  for(const id of ids){
    let identity;
    const intrinsic=new Map();
    for(const w of workers)for(const cost of costs){
      const setting={id,workers:w,cost};
      try{
        const {report:r}=await TTVisibility.example(id,w,cost);
        const population=labels(r.groups);
        identity??={stream:r.stream,population};
        requireValid(identity.stream===r.stream&&identity.population===population,'Changed input or version population.');
        for(const k of TTVisibility.keys){
          const v=r.totals[k],key=cost+'/'+k;
          if(!intrinsic.has(key))intrinsic.set(key,v.intrinsic);
          requireValid(intrinsic.get(key)===v.intrinsic,'Worker count changed intrinsic misses.');
          requireValid(w<4||v.isolation_recoverable===0,'Unexpected sharing with one worker per symbol.');
          summary.push([id,w,cost,k,v.eligible,v.censored,v.on_time,v.intrinsic,v.isolation_recoverable,v.per10k??''].join(','));
        }
        for(const x of r.changes)transitions.push([id,w,cost,x.rule,x.from,x.to,x.count].join(','));
        runs.push({...setting,...identity,report_sha256:hash(JSON.stringify(r))});
      }catch(e){failures.push({...setting,reason:e.message})}
    }
  }
  requireValid(JSON.stringify(source)===JSON.stringify(sources()),'Source changed during replay.');
  if(failures.length)return {'failed.json':JSON.stringify({scope:'synthetic',source,runs,failures},null,2)+'\n'};
  requireValid(runs.length===140&&summary.length===421,'Incomplete setting matrix.');
  const files={'summary.csv':summary.join('\n')+'\n','transitions.csv':transitions.join('\n')+'\n'};
  const outputs=Object.fromEntries(Object.entries(files).map(([name,data])=>[name,hash(data)]));
  files['manifest.json']=JSON.stringify({schema:'viewer-visibility-grid-v1',scope:'synthetic',placement:'locate_modulo',
    ids,workers,costs,source,runs,outputs},null,2)+'\n';
  return files;
}
function checkFolder(folder,files){
  requireValid(fs.lstatSync(folder).isDirectory(),'Expected a direct results directory.');
  const entries=fs.readdirSync(folder);
  requireValid(entries.length===Object.keys(files).length&&entries.every(f=>Object.hasOwn(files,f)),'Unexpected output inventory.');
  for(const [name,expected] of Object.entries(files)){
    const file=path.join(folder,name),stat=fs.lstatSync(file);
    requireValid(stat.isFile()&&stat.nlink===1&&stat.size===Buffer.byteLength(expected)&&
      fs.readFileSync(file).equals(Buffer.from(expected)),name+' differs from regenerated results.');
  }
}
async function main(){
  const [action,folder,...extra]=process.argv.slice(2);
  requireValid(['create','verify'].includes(action)&&folder&&!extra.length,
    'Usage: node website/visibility_matrix.cjs create|verify DIRECTORY');
  if(action==='create')fs.mkdirSync(folder,{mode:0o700});
  const files=await build();
  if(action==='create'){
    for(const [name,value] of Object.entries(files))
      fs.writeFileSync(path.join(folder,name),value,{mode:0o600,flag:'wx'});
  }
  checkFolder(folder,files);
  requireValid(!files['failed.json'],'Incomplete comparison. See failed.json for the attempt ledger.');
  console.log('140 generated settings, 420 rule summaries and all transition counts verified.');
}
main().catch(e=>{console.error(e.message);process.exitCode=1});
