// Validate the exact bytes consumed by the game, independently of the feature code.
const assert=require('node:assert/strict'), fs=require('node:fs'), hash=require('node:crypto');
require('../tsume-engine.js');
const E=globalThis.TsumeEngine, root='data/selected/';
const get=f=>JSON.parse(fs.readFileSync(root+f));
const m=get('manifest.json'), report=get('report.json');
assert.equal(report.version,m.score_version);
assert.equal(report.keep,m.total);
assert.equal(report.settings.threshold,m.threshold);
const ids=new Set(), positions=new Set();
const exempt=report.selection?.score_exempt_minimum_plies??Infinity;
assert.equal(m.score_exempt_minimum_plies??Infinity,exempt);
let moves=0;
for(const g of m.groups){
  let previous=Infinity, n=0;
  for(const b of g.batches){
    const raw=fs.readFileSync(root+b.file);
    assert.equal(raw.length,b.bytes);
    assert(b.file.endsWith('-'+hash.createHash('sha256').update(raw).digest('hex').slice(0,16)+'.json'));
    const rows=JSON.parse(raw);
    assert.equal(rows.length,b.count);
    assert(b.count>0 && b.count<=100);
    assert.equal(n+1,b.first);
    for (const r of rows){
      assert(!ids.has(r.id));ids.add(r.id);
      assert.equal(r.score_version,m.score_version);
      assert.equal(r.verification.status,'verified');
      assert.equal(r.plies,g.plies);
      assert.equal(r.pv.length,r.plies);
      if(report.selection) assert(!/\+[PLNS]/i.test(r.sfen.split(' ')[0]),r.id+' forbidden initial promotion');
      assert((g.plies>=exempt || r.interest_score>=m.threshold) && Number.isFinite(r.interest_score) && r.interest_score>=0 && r.interest_score<=previous && r.interest_score<=100);
      previous=r.interest_score;
      let p=E.parse(r.sfen);
      const mirror=p.b.map((_,i)=>p.b[i+8-2*(i%9)]);
      const key=[E.encode(p,false),E.encode({...p,b:mirror},false)].sort()[0];
      assert(!positions.has(key),r.id);
      positions.add(key);
      for(const u of r.pv){
        assert(E.isLegal(p,u,p.t==='b'),r.id+' '+u);
        p=E.apply(p,u);
        moves++;
      }
      assert(E.checked(p) && !E.hasLegal(p),r.id);
      n++;
    }
    assert.equal(n,b.last);
  }
  assert.equal(n,g.count);
  assert.equal(n,report.lengths[g.plies].keep);
}
assert.equal(m.total,ids.size);
assert(m.total>0);
for(const r of get('review.json'))assert.equal(ids.has(r.id),(r.plies>=exempt || r.score>=m.threshold) && (!report.selection || !/\+[PLNS]/i.test(r.sfen.split(' ')[0])));
if(report.selection){assert.equal(report.selection.qualified_all,m.total);assert.equal(report.selection.qualified_long,m.groups.filter(g=>g.plies>=report.selection.minimum_long_plies).reduce((s,g)=>s+g.count,0));}
if(report.selection?.score_exempt_minimum_plies)assert.equal(report.selection.qualified_score_exempt,m.groups.filter(g=>g.plies>=exempt).reduce((s,g)=>s+g.count,0));
console.log({selected:ids.size,moves,threshold:m.threshold,scoreExempt:exempt});
