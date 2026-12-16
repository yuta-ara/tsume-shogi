/* Independent tsume-shogi rules and bounded AND/OR mate search.
   Attacker king may be absent, as is usual for composed tsume positions.
   No puzzle graph is read by this engine. */
(function(global){
'use strict';
const TYPES='RBGSNLP', BASE={P:[[0,-1]],L:[[0,-1,1]],N:[[-1,-2],[1,-2]],S:[[-1,-1],[0,-1],[1,-1],[-1,1],[1,1]],G:[[-1,-1],[0,-1],[1,-1],[-1,0],[1,0],[0,1]],K:[[-1,-1],[0,-1],[1,-1],[-1,0],[1,0],[-1,1],[0,1],[1,1]],B:[[-1,-1,1],[1,-1,1],[-1,1,1],[1,1,1]],R:[[0,-1,1],[0,1,1],[-1,0,1],[1,0,1]]};
const sq=i=>String(9-i%9)+'abcdefghi'[Math.floor(i/9)];
const idx=s=>9-Number(s[0])+9*('abcdefghi'.indexOf(s[1]));
const side=p=>!p?null:p.slice(-1)===p.slice(-1).toUpperCase()?'b':'w';
const other=t=>t==='b'?'w':'b';
const zone=(t,i)=>t==='b'?i<27:i>=54;
const dead=(p,t,i)=>{const y=Math.floor(i/9),r=t==='b'?y:8-y;return (p==='P'||p==='L')&&r===0||p==='N'&&r<2};
function parse(sfen){const [board,turn,hand,ply]=sfen.trim().split(/\s+/),b=[],h={};for(const row of board.split('/')){let promoted=false,n=0;for(const c of row){if(/[1-9]/.test(c)){for(let j=0;j<+c;j++){b.push('');n++}}else if(c==='+')promoted=true;else{b.push((promoted?'+':'')+c);promoted=false;n++}}if(n!==9||promoted)throw Error('SFEN rank')}if(b.length!==81||!['b','w'].includes(turn))throw Error('SFEN');for(const m of hand.matchAll(/(\d*)([RBGSNLPrbgsnlp])/g))h[m[2]]=+(m[1]||1);return {b,h,t:turn,ply:+ply||1}}
function encode(s,withPly=true){const rows=[];for(let y=0;y<9;y++){let row='',n=0;for(let x=0;x<9;x++){const p=s.b[y*9+x];if(!p)n++;else{if(n)row+=n;n=0;row+=p}}if(n)row+=n;rows.push(row)}let h='';for(const p of TYPES+TYPES.toLowerCase()){const n=s.h[p]||0;if(n)h+=(n>1?n:'')+p}return rows.join('/')+' '+s.t+' '+(h||'-')+(withPly?' '+s.ply:'')}
function steps(p){const k=p.toUpperCase();if(k==='+R')return BASE.R.concat([[-1,-1],[1,-1],[-1,1],[1,1]]);if(k==='+B')return BASE.B.concat([[0,-1],[0,1],[-1,0],[1,0]]);return BASE[k.startsWith('+')?'G':k]}
function* destinations(b,i,p){const x=i%9,y=Math.floor(i/9),d=side(p)==='b'?1:-1;for(const [dx,dy,slide] of steps(p)){for(let n=1;n<=9;n++){const xx=x+dx*d*n,yy=y+dy*d*n;if(xx<0||xx>8||yy<0||yy>8)break;const j=yy*9+xx;yield j;if(b[j]||!slide)break}}}
function checked(s,t=s.t){const k=s.b.indexOf(t==='b'?'K':'k');if(k<0)return false;for(let i=0;i<81;i++){const p=s.b[i];if(side(p)!==other(t))continue;for(const j of destinations(s.b,i,p))if(j===k)return true}return false}
function apply(s,m){const b=s.b.slice(),h={...s.h},j=idx(m.slice(2,4));let p;if(m[1]==='*'){p=s.t==='b'?m[0]:m[0].toLowerCase();h[p]--;if(!h[p])delete h[p]}else{const i=idx(m.slice(0,2));p=b[i];if(b[j]){const c=b[j].slice(-1),k=s.t==='b'?c.toUpperCase():c.toLowerCase();h[k]=(h[k]||0)+1}b[i]='';if(m.endsWith('+'))p='+'+p}b[j]=p;return {b,h,t:other(s.t),ply:s.ply+1}}
function* pseudo(s){const {b,h,t}=s;for(let i=0;i<81;i++){const p=b[i];if(side(p)!==t)continue;const k=p.toUpperCase();for(const j of destinations(b,i,p)){if(side(b[j])===t||b[j]?.toUpperCase()==='K')continue;const u=sq(i)+sq(j);if(!dead(k,t,j))yield u;if('RBSNLP'.includes(k)&&k.length===1&&(zone(t,i)||zone(t,j)))yield u+'+'}}const pawns=new Set();for(let i=0;i<81;i++)if(b[i]===(t==='b'?'P':'p'))pawns.add(i%9);for(const k of TYPES){const p=t==='b'?k:k.toLowerCase();if(!h[p])continue;for(let j=0;j<81;j++)if(!b[j]&&!dead(k,t,j)&&!(k==='P'&&pawns.has(j%9)))yield k+'*'+sq(j)}}
function* legalMoves(s,checkingOnly=false,pawnTest=true,only=null){for(const m of pseudo(s)){if(only!==null&&m!==only)continue;const n=apply(s,m);if(checked(n,s.t))continue;const check=checked(n,n.t);if(checkingOnly&&!check)continue;if(pawnTest&&m.startsWith('P*')&&check){const j=idx(m.slice(2,4)),k=n.b.indexOf(n.t==='b'?'K':'k');if(k===j+(s.t==='b'?-9:9)&&!hasLegal(n,false,false))continue}yield m}}
function isLegal(s,move,checkingOnly=false){return typeof move==="string"&&!legalMoves(s,checkingOnly,true,move).next().done}
function hasLegal(s,checkingOnly=false,pawnTest=true){return !legalMoves(s,checkingOnly,pawnTest).next().done}
function legal(s,checkingOnly=false,pawnTest=true){return Array.from(legalMoves(s,checkingOnly,pawnTest))}
const UNKNOWN=Symbol('unknown');
function search(s,maxDepth,limit=180000,ms=2500){let nodes=0;const start=Date.now(),cache=new Map();function budget(){if(++nodes>limit||(nodes%32===0&&Date.now()-start>ms))throw UNKNOWN}
function distance(pos,d){budget();const attacking=pos.t==='b';if(attacking&&d<=0)return Infinity;if(!attacking&&!checked(pos))return Infinity;
const key=encode(pos,false)+' '+d;if(cache.has(key))return cache.get(key);
if(!attacking&&d<=0)return hasLegal(pos)?Infinity:0;
let best=attacking?Infinity:0,found=false;for(const m of legalMoves(pos,attacking)){found=true;const v=distance(apply(pos,m),d-1)+1;if(attacking){best=Math.min(best,v);if(best===1)break}else{best=Math.max(best,v);if(best===Infinity)break}}
if(!found)best=attacking?Infinity:0;cache.set(key,best);return best}
const attacking=s.t==='b';if(!attacking&&!checked(s))return {status:'no-check',move:null,nodes};let best=null,score=attacking?Infinity:-1,found=false;
try{for(const m of legalMoves(s,attacking)){found=true;const v=distance(apply(s,m),Math.max(0,maxDepth-1))+1;if(best===null||(attacking?v<score:v>score)){best=m;score=v}if(attacking&&score===1||!attacking&&score===Infinity)break}
if(!found)return {status:!attacking?'mate':'no-move',move:null,nodes};
return {status:score===Infinity?'not-within-limit':'proved',move:best,distance:Number.isFinite(score)?score:null,nodes}}
catch(e){if(e!==UNKNOWN)throw e;return {status:'unknown',move:null,distance:null,nodes}}}
global.TsumeEngine={parse,encode,apply,legal,isLegal,hasLegal,checked,search,sq,idx};
})(typeof self!=='undefined'?self:globalThis);
