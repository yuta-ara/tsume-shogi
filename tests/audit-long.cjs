// Audit the new release against every existing set using the live game rules.
const fs=require('node:fs'), assert=require('node:assert/strict');
require('../tsume-engine.js');
const E=globalThis.TsumeEngine;
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
function identity(s){
  const b=s.b.slice();
  for(let i=0;i<81;i+=9)b.splice(i,9,...s.b.slice(i,i+9).reverse());
  return [E.encode(s,false),E.encode({...s,b},false)].sort()[0];
}
const seen=new Set();
let added=0, baseline=0, plies=0;
const lengths={}, methods={}, ids=new Set();
for(const dir of ['interest-v4','interest-v4-left','generated-python-qualified','longmate']){
  const root='data/'+dir+'/';
  const fresh=dir==='longmate';
  if(!fs.existsSync(root+'manifest.json')){
    if(fresh)throw Error('Long mate catalog missing');
    continue;
  }
  const manifest=read(root+'manifest.json');
  let total=0;
  for(const g of manifest.groups){
    let n=0;
    for(const b of g.batches){
      const rows=read(root+b.file);
      assert.equal(rows.length,b.count);
      assert(rows.length>0 && rows.length<=100);
      n+=rows.length;
      for(const row of rows){
        let p=E.parse(row.sfen);
        const key=identity(p);
        if(fresh){
          assert(!seen.has(key) && !ids.has(row.id),row.id);
          ids.add(row.id);
          lengths[g.plies]=(lengths[g.plies]||0)+1;
          methods[row.source[0]]=(methods[row.source[0]]||0)+1;
          const cuts=p.b.filter(x=>x && x!=='k').length+Object.keys(p.h).filter(k=>k===k.toUpperCase()).length;
          assert.equal(row.verification.removals,cuts);
          assert.equal(p.t,'b');
          assert(!p.b.includes('K') && !E.checked(p,'w'));
          assert.equal(row.verification.status,'verified');
          assert(row.verification.removals>0 && row.plies===g.plies);
          assert(row.plies>=11 && row.plies%2===1 && row.pv.length===row.plies);
          assert(Number.isFinite(row.interest_score));
          for(const m of row.pv){
            assert(E.isLegal(p,m,p.t==='b'),row.id+' '+E.encode(p)+' '+m);
            p=E.apply(p,m);
            ++plies;
          }
          assert(E.checked(p) && !E.hasLegal(p),row.id);
          assert(!Object.keys(p.h).some(k=>k.toUpperCase()===k));
          ++added;
        }else ++baseline;
        seen.add(key);
      }
    }
    assert.equal(n,g.count);
    total+=n;
  }
  assert.equal(manifest.total,total);
}
const report=read('data/longmate/report.json');
assert(added>0 && added===report.total);
if(!report.initial){
  assert.deepEqual(lengths,report.by_length);
  assert.deepEqual(methods,report.accepted_by_method);
}
console.log({lengths,methods});
console.log({baseline,added,plies,total:baseline+added});
