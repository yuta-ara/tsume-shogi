// Verify compatibility with the actual player without running a second mate search.
require('../tsume-engine.js');
const fs=require('node:fs'), assert=require('node:assert/strict');
const E=globalThis.TsumeEngine, root=process.argv[2];
const read=f=>JSON.parse(fs.readFileSync(root+'/'+f));
const manifest=read('manifest.json');
const fresh=new Set(process.argv.slice(3));
let total=0,replayed=0;
for (const g of manifest.groups) {
  let count=0;
  for (const b of g.batches) {
    const rows=read(b.file);
    assert(rows.length===b.count && b.count>0 && b.count<=100);
    count+=b.count;
    for (const r of rows) {
      assert(r.plies===g.plies && r.pv.length===r.plies);
      total++;
      if(fresh.size && !fresh.has(b.file)) continue;
      replayed++;
      let p=E.parse(r.sfen);
      assert.equal(p.t,'b');
      for (const m of r.pv) {
        // Shidare checks move legality. Here check the browser's transitions.
        p=E.apply(p,m);
        if(p.t==='w') assert(E.checked(p),r.id+' '+m);
      }
      assert(!E.hasLegal(p) && !Object.keys(p.h).some(k=>k===k.toUpperCase()),r.id);
    }
  }
  assert.equal(count,g.count);
}
assert.equal(total,manifest.total);
console.log('Replayed',replayed,'positions');
