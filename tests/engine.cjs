const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
require('../tsume-engine.js');
const E=globalThis.TsumeEngine;
const mate=E.parse('4k4/9/4G4/9/9/9/9/9/8K b G2r2b2g4s4n4l18p 1');
assert(E.legal(mate,true).includes('G*5b'));
const end=E.apply(mate,'G*5b');
assert(E.checked(end));assert.equal(E.legal(end).length,0);
const nifu=E.parse('4k4/9/9/9/4P4/9/9/9/8K b P 1');
assert(!E.legal(nifu).includes('P*5b'));assert(E.legal(nifu).includes('P*4b'));
const uchifuzume=E.parse('3pkp3/3p1p3/4G4/9/9/9/9/9/9 b P 1');
assert(!E.legal(uchifuzume).includes('P*5b'));
const promotion=E.parse('8k/4P4/9/9/9/9/9/9/8K b - 1');
assert(E.legal(promotion).includes('5b5a+'));assert(!E.legal(promotion).includes('5b5a'));
const three=E.parse('3k5/9/9/3N1S3/9/9/9/9/8K b GS2r2b3g2s3n4l18p 1');
const result=E.search(three,3,180000,4000);
assert.equal(result.status,'proved');assert.equal(result.distance,3);
let tested=0;
for(const dir of ['data/v6','data/standard','data/expert']){
 const mf=path.join(dir,'manifest.json');if(!fs.existsSync(mf))continue;
 const manifest=JSON.parse(fs.readFileSync(mf));
 for(const g of manifest.groups)for(const batch of g.batches){
   const rows=JSON.parse(fs.readFileSync(path.join(dir,batch.file)));
   for(const r of dir.endsWith('v6')?rows.slice(0,2):rows){
     let s=E.parse(r.sfen);
     if(!dir.endsWith('v6')){
       assert(E.legal(s,true).length>=5,r.id);
       const after=E.apply(s,r.pv[0]);assert(E.legal(after).length>=3,r.id);
       if(dir.endsWith('standard'))assert(!s.b[E.idx(r.pv[0].slice(2,4))],r.id);
       if(dir.endsWith('expert')){
          const sacs=[];for(let i=0;i+1<r.pv.length;i+=2)if(r.pv[i+1][1]!=='*'&&r.pv[i+1].slice(2,4)===r.pv[i].slice(2,4))sacs.push(i+1);
          assert(sacs[0]===1&&sacs.length>=2,r.id);
       }
     }
     for(const u of r.pv){assert(E.legal(s,s.t==='b').includes(u),r.id+' '+u);s=E.apply(s,u)}
     assert(E.checked(s)&&E.legal(s).length===0,r.id);tested++;
   }
 }
}
console.log('PASS engine rules, 3-ply search and',tested,'source lines');
