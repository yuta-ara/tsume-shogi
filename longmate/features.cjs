// Stage 4 only. The original ten counters, computed from a verified PV.
// Reuse game move generation. This process never calls a mate solver.
require('../tsume-engine.js');
const E=globalThis.TsumeEngine;
function metrics({sfen,pv}){
  let p=E.parse(sfen);
  const v={first:0,sacrifices:0,exchanges:0,blocks:0,nonpromotions:0,
           limited_drops:0,limited_moves:0,king_steps:0,surprises:0,alternatives:0};
  const to=i=>pv[i]?.slice(2,4);
  for(let i=0;i<pv.length;i++){
    const m=pv[i], src=m.slice(0,2), drop=m[1]==='*', dst=to(i);
    const piece=drop?m[0]:p.b[E.idx(src)], capture=!!p.b[E.idx(dst)];
    if(i%2===0){
      const checks=E.legal(p,true);
      if(!checks.includes(m))throw Error('invalid proof move '+m);
      if(!i)v.first=checks.length;
      v.alternatives+=checks.length-1;
      if(checks.includes(m+'+'))v.nonpromotions++;
      if(checks.some(c=>c.startsWith(src) && c.slice(2,4)!==dst))
        v[drop?'limited_drops':'limited_moves']++;
      const taken=to(i+1)===dst;
      if(taken && (capture || to(i+2)===dst))v.exchanges++;
      else if(taken)v.sacrifices++;
      if((taken && ['R','B'].includes(piece)) ||
         (checks.length>=4 && !capture && !m.endsWith('+')))v.surprises++;
    }else if(piece==='k')v.king_steps++;
    else if(!capture)v.blocks++;
    p=E.apply(p,m);
  }
  return v;
}
const rows=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
console.log(JSON.stringify(rows.map(metrics)));
