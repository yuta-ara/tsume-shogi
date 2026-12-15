/* Human-interest scoring, v1.0.  Source proof is verified independently.
   Scores are hypotheses, not human-rated difficulty. */
'use strict';
require('./tsume-engine.js');
const E=globalThis.TsumeEngine;
const W={first_sacrifice:10,multiple_sacrifices:8,major_sacrifice:5,meaningful_sacrifice:7,first_choices:5,middle_choices:5,tempting_errors:8,defense_choices:5,nonpromotion:5,discovered_check:3,double_check:3,obstacle_removal:5,defender_lure:4,king_lure:4,limited_move:4,cooperation:3,attack_change:3,foreshadowing:7,economy:3,mate_beauty:3};
const DEN=Object.values(W).reduce((a,b)=>a+b,0);
const clamp=(x)=>Math.max(0,Math.min(1,x));
const same=(a,b)=>E.encode(E.parse(a),false)===E.encode(E.parse(b),false);
const own=p=>p&&p.slice(-1)===p.slice(-1).toUpperCase();
const idx=m=>E.idx(m.slice(2,4));
const count=p=>p.b.filter(Boolean).length;
const pieceValue=p=>({P:1,L:3,N:3,S:5,G:6,B:8,R:10,K:0})[p.slice(-1).toUpperCase()]||0;
const setdiff=(a,b)=>[...a].filter(x=>!b.has(x));
const DIRECTIONS={P:[[0,-1]],L:[[0,-1,1]],N:[[-1,-2],[1,-2]],S:[[-1,-1],[0,-1],[1,-1],[-1,1],[1,1]],G:[[-1,-1],[0,-1],[1,-1],[-1,0],[1,0],[0,1]],K:[[-1,-1],[0,-1],[1,-1],[-1,0],[1,0],[-1,1],[0,1],[1,1]],B:[[-1,-1,1],[1,-1,1],[-1,1,1],[1,1,1]],R:[[0,-1,1],[0,1,1],[-1,0,1],[1,0,1]]};
function reach(s,i){const p=s.b[i];if(!p)return new Set();const k=p.toUpperCase(),d=own(p)?1:-1;const dirs=k==='+R'?DIRECTIONS.R.concat([[-1,-1],[1,-1],[-1,1],[1,1]]):k==='+B'?DIRECTIONS.B.concat([[0,-1],[0,1],[-1,0],[1,0]]):DIRECTIONS[k.startsWith('+')?'G':k];const out=new Set();for(const [dx,dy,slide] of dirs){for(let n=1;n<=8;n++){const x=i%9+dx*d*n,y=Math.floor(i/9)+dy*d*n;if(x<0||x>8||y<0||y>8)break;const j=y*9+x;out.add(j);if(s.b[j]||!slide)break}}return out}
function attackers(s,j){const out=[];for(let i=0;i<81;i++)if(own(s.b[i])&&reach(s,i).has(j))out.push(i);return out}
function ring(s){const k=s.b.indexOf('k'),x=k%9,y=Math.floor(k/9),out=[];for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++)if((dx||dy)&&x+dx>=0&&x+dx<9&&y+dy>=0&&y+dy<9)out.push((y+dy)*9+x+dx);return out}
function controlled(s){return new Set(ring(s).filter(j=>attackers(s,j).length))}
function rayChanges(a,b){let n=0;for(let i=0;i<81;i++){if(a.b[i]!==b.b[i]||!own(a.b[i])||!/[RBL]$/.test(a.b[i]))continue;n+=setdiff(reach(b,i),reach(a,i)).length}return n}
function graphVerify(row,raw){
 const graph=raw.graph;const ns=Array.isArray(graph.nodes)?graph.nodes:Object.values(graph.nodes);
 const nodes=new Map(ns.map(n=>[String(n.id),n]));
 const get=id=>{const n=nodes.get(String(id));if(!n)throw Error('missing graph node');return n};
 const memo=new Map();let checkedNodes=0,checkedDefenses=0;
 function visit(id,s,depth){
   const key=String(id),n=get(id);
   if(!same(n.sfen,E.encode(s))||n.distance!==depth||n.side!==(s.t==='b'?'attack':'defense'))throw Error('proof position or distance mismatch');
   if(memo.has(key)){if(memo.get(key)!==E.encode(s,false)+'|'+depth)throw Error('inconsistent transposition');return}
   memo.set(key,E.encode(s,false)+'|'+depth);checkedNodes++;
   const legal=E.legal(s,s.t==='b'),ls=new Set(legal),ms=n.moves||[];
   if(s.t==='w'&&!E.checked(s))throw Error('defense not checked');
   if(s.t==='w'&&depth===0){if(legal.length||ms.length)throw Error('false mate');return}
   if(new Set(ms.map(m=>m.usi)).size!==ms.length||ms.some(m=>!ls.has(m.usi)))throw Error('illegal proof move');
   if(ms.length!==legal.length)throw Error('incomplete legal move coverage');
   if(s.t==='b'){
     const wins=ms.filter(m=>m.outcome==='MATE');
     if(ms.some(m=>!['MATE','REFUTED'].includes(m.outcome))||wins.length!==1||wins[0].distance!==depth)throw Error('unknown or alternate mate');
     const m=wins[0],p=E.apply(s,m.usi);
     if(depth===1){if(!E.checked(p)||E.hasLegal(p)||Object.keys(p.h).some(k=>own(k)&&p.h[k]>0))throw Error('not clean mate');if(m.next!=null)visit(m.next,p,0)}
     else visit(m.next,p,depth-1);
     for(const wrong of ms.filter(m=>m.outcome==='REFUTED')){
       const p=E.apply(s,wrong.usi);
       if(typeof wrong.refutation!=='string'||!E.legal(p).includes(wrong.refutation))throw Error('invalid refutation');
     }
   }else{
     if(!ms.length||ms.some(m=>m.outcome!=='MATE'||m.next==null))throw Error('missing defense proof');
     let max=-1;
     for(const m of ms){const child=get(m.next),d=child.distance;if(!Number.isInteger(d)||d<1||d>=depth||d%2!==1)throw Error('invalid defense distance');max=Math.max(max,d+1);checkedDefenses++;visit(m.next,E.apply(s,m.usi),d)}
     if(max!==depth)throw Error('not longest defense');
   }
 }
 if(raw.stats?.budgetExhausted===true||raw.defenseCoverageVerified===false)throw Error('unresolved source');
 visit(graph.root,E.parse(row.sfen),row.plies);
 return {get,root:get(graph.root),checkedNodes,checkedDefenses};
}
function lineFeatures(row,proof){
 const states=[E.parse(row.sfen)],att=[],def=[],sacs=[],wrong=[],tags=new Set();let g=proof.root;
 for(let i=0;i<row.pv.length;i+=2){
   const before=states[i],u=row.pv[i],after=E.apply(before,u);states.push(after);
   const moves=E.legal(before,true),d=E.legal(after),m=g.moves.find(m=>m.usi===u);
   if(!m||m.outcome!=='MATE')throw Error('main line outside proof');
   const capture=Boolean(before.b[idx(u)]),from=u[1]==='*'?-1:E.idx(u.slice(0,2)),p=after.b[idx(u)];
   const a={i,u,before,after,choices:moves.length,defenses:d.length,capture,p,from,checking:attackers(after,after.b.indexOf('k')),wrong:g.moves.filter(x=>x.outcome==='REFUTED')};
   if(i+1<row.pv.length){
     const v=row.pv[i+1],reply=E.apply(after,v);states.push(reply);const dn=proof.get(m.next),dm=dn.moves.find(x=>x.usi===v);if(!dm)throw Error('main defense absent');
     const recapture=i+2<row.pv.length&&row.pv[i+2][1]!=='*'&&row.pv[i+2].slice(2,4)===v.slice(2,4);
     const sacrifice=v[1]!=='*'&&idx(v)===idx(u)&&!recapture;
     const king=after.b[E.idx(v.slice(0,2))]==='k';
     if(sacrifice){
       const effects=[];
       if(king)effects.push('玉の誘導');else effects.push('守備駒の誘導');
       if(rayChanges(before,reply)>0)effects.push('長駒の利きの開放');
       if(i+2<row.pv.length&&row.pv[i+2][1]==='*'&&before.b[idx(row.pv[i+2])]&&!reply.b[idx(row.pv[i+2])])effects.push('駒打ち空間の確保');
       if(setdiff(controlled(reply),controlled(before)).length)effects.push('逃走経路の封鎖');
       sacs.push({ply:i+1,piece:p,effects,meaningful:effects.length>=2||effects.some(x=>x.includes('開放')||x.includes('空間'))});
     }
     a.reply=reply;a.v=v;a.sacrifice=sacrifice;a.kingMoved=king;a.recaptured=recapture&&idx(v)===idx(u);def.push(d.length);g=proof.get(dm.next);
   }
   att.push(a);
 }
 return {states,att,def,sacs,tags,wrong};
}
// A bounded minimax of checking continuity after a refutation. Unknown is not scored.
function tempting(a,budget){
 let nodes=0;
 const deadline=Date.now()+180;
 function survive(s,k){if(++nodes>budget||Date.now()>deadline)throw Error('artistic budget');if(k===0)return true;
   if(s.t==='b'){for(const u of E.legal(s,true))if(survive(E.apply(s,u),k-1))return true;return false}
   const d=E.legal(s);if(!d.length)return false;for(const u of d)if(!survive(E.apply(s,u),k))return false;return true}
 let score=0,unknown=0,examples=[];
 for(const m of a.wrong.slice(0,8)){
   try{const p=E.apply(E.apply(a.before,m.usi),m.refutation);if(survive(p,2)){score++;examples.push({move:m.usi,refutation:m.refutation,continued_checks_at_least:2})}}
   catch{unknown++}
 }
 return {score,unknown,examples,nodes};
}
const scoreFns={
 first_sacrifice:f=>Number(f.sacs.some(s=>s.ply===1)),
 multiple_sacrifices:f=>clamp((f.sacs.length-1)/2),
 major_sacrifice:f=>clamp(f.sacs.filter(s=>/[RB]$/.test(s.piece)).length),
 meaningful_sacrifice:f=>clamp(f.sacs.filter(s=>s.meaningful).length/2),
 first_choices:f=>clamp((f.att[0].choices-4)/8),
 middle_choices:f=>f.att.slice(1,-1).reduce((v,a)=>Math.max(v,clamp((a.choices-2)/5)),0),
 tempting_errors:f=>clamp(f.tempt.score/3),
 defense_choices:f=>clamp((Math.max(0,...f.def)-2)/5),
 nonpromotion:f=>Number(f.att.some(a=>!a.u.endsWith('+')&&a.u[1]!=='*'&&a.wrong.some(m=>m.usi===a.u+'+'))),
 discovered_check:f=>Number(f.att.some(a=>a.checking.some(i=>i!==idx(a.u))&&a.from>=0)),
 double_check:f=>Number(f.att.some(a=>a.checking.length>=2)),
 obstacle_removal:f=>clamp(f.att.filter(a=>a.reply&&rayChanges(a.before,a.reply)>=2).length/2),
 defender_lure:f=>clamp(f.sacs.filter(s=>s.effects.includes('守備駒の誘導')).length/2),
 king_lure:f=>clamp(f.sacs.filter(s=>s.effects.includes('玉の誘導')).length/2),
 limited_move:f=>clamp(f.att.filter(a=>a.wrong.some(m=>m.usi.slice(0,2)===a.u.slice(0,2)&&m.usi.slice(2,4)!==a.u.slice(2,4))).length/3),
 cooperation:f=>clamp(f.finalContributors.size/3),
 attack_change:f=>clamp(f.att.reduce((s,a)=>s+Math.min(4,rayChanges(a.before,a.after)),0)/9),
 foreshadowing:f=>f.foreshadow.proven?1:f.foreshadow.estimated?.5:0,
 economy:f=>clamp((12-count(f.states[0]))/8),
 mate_beauty:f=>clamp((8-count(f.states.at(-1)))/5)
};
const JA={first_sacrifice:'初手の捨て駒',multiple_sacrifices:'複数の捨て駒',major_sacrifice:'大駒の捨て駒',meaningful_sacrifice:'効果のある捨て駒',first_choices:'初手の選択肢',middle_choices:'中盤の選択肢',tempting_errors:'魅力的な誤答',defense_choices:'玉方の応手',nonpromotion:'不成',discovered_check:'開き王手',double_check:'両王手',obstacle_removal:'邪魔駒消去（推定）',defender_lure:'守備駒の誘導',king_lure:'玉の誘導',limited_move:'限定打・限定移動',cooperation:'駒の連携',attack_change:'利きの変化',foreshadowing:'伏線回収（推定含む）',economy:'配置効率',mate_beauty:'詰み上がり'};
function evaluate(row,raw){
 const proof=graphVerify(row,raw),f=lineFeatures(row,proof),a=f.att[0],last=f.states.at(-1);
 if(a.recaptured)throw Error('initial simple exchange');
 const expertConditions={first_no_capture:!a.capture,first_checks_at_least_5:a.choices>=5,first_defenses_at_least_3:a.defenses>=3,first_sacrifice:f.sacs.some(s=>s.ply===1),two_sacrifices:f.sacs.length>=2,no_initial_exchange:!a.recaptured};
 const expert=Object.values(expertConditions).every(Boolean);
 f.tempt=tempting(a,4000);
 f.finalContributors=new Set();for(const j of [last.b.indexOf('k'),...ring(last)])for(const i of attackers(last,j))f.finalContributors.add(i);
 // A local counterfactual at the final position, not a proof that an alternative
 // earlier move fails: record it as estimated only.
 const first=f.att[0],firstSac=f.sacs.find(s=>s.ply===1);
 const finalMove=f.att.at(-1).u;
 f.foreshadow={proven:false,estimated:!!firstSac&&(firstSac.effects.some(e=>e.includes('開放')||e.includes('空間'))||first.from>=0&&finalMove.slice(2,4)===E.sq(first.from)),reason:'局所的な盤面・利きの変化からの推定。初手の必要性の因果証明ではない'};
 const items={};for(const k of Object.keys(W))items[k]=Math.round(W[k]*clamp(scoreFns[k](f))*100/ DEN*100)/100;
 const forced=f.att.filter(a=>a.choices===1).length/f.att.length,captures=f.att.filter(a=>a.capture).length/f.att.length;
 const repetition=f.att.length>=3&&new Set(f.att.map(a=>a.u.slice(0,2))).size===1;
 const kingOnly=f.att.length>1&&f.att.slice(0,-1).every(a=>a.kingMoved&&!a.sacrifice);
 const penalties={forced_checks:Math.round(15*forced),king_chase:kingOnly?10:0,capture_only:Math.round(10*captures),repeated_checks:repetition?7:0,unused_pieces:0,empty_variation:Math.max(0,...f.def)>5&&!f.sacs.length&&!f.tempt.score?5:0};
 // Only penalize a piece if it never moves, checks, or controls a king-adjacent square along the line.
 const init=f.states[0];let unused=0;for(let i=0;i<81;i++){if(!own(init.b[i])||init.b[i]==='K')continue;if(f.states.every(s=>s.b[i]===init.b[i])&&f.states.every(s=>!ring(s).some(j=>reach(s,i).has(j))&&!reach(s,i).has(s.b.indexOf('k'))))unused++}
 penalties.unused_pieces=Math.min(10,unused*2);
 // Repetition may be artistic; suppress that penalty if sacrifices or discovered checks break monotony.
 if(f.sacs.length>=2||items.discovered_check>0)penalties.repeated_checks=0;
 const positive=Object.values(items).reduce((x,y)=>x+y,0),total=Math.round(Math.max(0,Math.min(100,positive-Object.values(penalties).reduce((x,y)=>x+y,0)))*10)/10;
 const difficulty=Math.round(Math.min(100,20*Math.log10(1+(row.solver_nodes_proof??row.solver_nodes??0))+2*Math.log2(1+a.choices)+1.5*row.plies+3*f.tempt.score)*10)/10;
 const techniques=Object.keys(items).filter(k=>items[k]>0&&['first_sacrifice','multiple_sacrifices','major_sacrifice','meaningful_sacrifice','nonpromotion','discovered_check','double_check','obstacle_removal','defender_lure','king_lure','limited_move','foreshadowing'].includes(k));
 const reasons=Object.keys(items).filter(k=>items[k]>0).sort((a,b)=>items[b]-items[a]).slice(0,5).map(k=>JA[k]);
 return {...row,expert,expert_conditions:expertConditions,interest_score:total,interest_items:items,interest_penalties:penalties,difficulty_score:difficulty,sacrifice_count:f.sacs.length,sacrifices:f.sacs,check_counts:f.att.map(a=>a.choices),defense_counts:f.def,techniques,interest_reasons:reasons,explanation:'初手には'+a.choices+'通りの王手、玉方には'+a.defenses+'通りの応手があります。'+(f.sacs.length?'本手順には単純交換を除いた捨て駒が'+f.sacs.length+'回あります。':'')+'着目点：'+reasons.join('、')+'。',foreshadowing:f.foreshadow,artistic_search:f.tempt,license:'CC BY 4.0',verification:{source:'KomoringHeights v6, strict source flags',independent:'full legal move coverage and proof graph replay',nodes:proof.checkedNodes,defenses:proof.checkedDefenses,status:'verified'},score_version:'2.0-quality-only'};
}
if(require.main===module){const readline=require('node:readline');const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});rl.on('line',line=>{try{const {row,raw}=JSON.parse(line);console.log(JSON.stringify({ok:true,row:evaluate(row,JSON.parse(raw))}))}catch(e){console.log(JSON.stringify({ok:false,reason:String(e.message)}))}})}
module.exports={evaluate,W,DEN,graphVerify};
