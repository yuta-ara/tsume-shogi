/* Ver.1.22: six original rock/battle soundtracks, randomized without immediate repeats. No downloads or samples. */
(function(root){
'use strict';
const hz=n=>440*Math.pow(2,(n-69)/12);
function create(){
 let ctx=null,master=null,music=null,sfx=null,noiseBuffer=null,timer=null,nextTime=0,scene='lobby',mode='all',unlocked=false,visible=true;
 let trackIndex=-1,track=null,trackStep=0,musicVolume=.7,sfxVolume=.85;
 const tracks=[
 {name:'闘魂点火',bpm:150,roots:[40,40,43,38,40,45,43,38],motif:[12,null,15,17,19,17,15,null],beat:0},
 {name:'雷鳴の一手',bpm:164,roots:[38,38,41,43,38,45,46,43],motif:[12,12,19,null,17,15,14,15],beat:1},
 {name:'鋼鉄の王手',bpm:136,roots:[45,41,48,43,45,41,43,40],motif:[12,null,12,15,19,null,17,15],beat:2},
 {name:'疾風の詰み',bpm:176,roots:[43,46,41,43,48,46,41,38],motif:[19,17,15,12,15,null,17,19],beat:1},
 {name:'逆転の炎',bpm:148,roots:[36,39,41,43,36,44,41,43],motif:[12,15,null,19,22,19,17,null],beat:2},
 {name:'決戦の刻',bpm:158,roots:[42,42,45,40,42,47,45,40],motif:[12,18,19,null,15,12,10,12],beat:0}
 ];
 function chooseTrack(random=Math.random){const n=tracks.length;trackIndex=trackIndex<0?Math.floor(random()*n):(trackIndex+1+Math.floor(random()*(n-1)))%n;track=tracks[trackIndex];trackStep=0;return track;}
 function ready(){return ctx&&ctx.state==='running'&&mode!=='off'&&visible}
 function make(){
  const AC=root.AudioContext||root.webkitAudioContext;if(!AC)return false;
  ctx=new AC();master=ctx.createGain();music=ctx.createGain();sfx=ctx.createGain();
  master.gain.value=.75;music.gain.value=.37*musicVolume;sfx.gain.value=.65*sfxVolume;
  const comp=ctx.createDynamicsCompressor();comp.threshold.value=-13;comp.ratio.value=5;
  music.connect(master);sfx.connect(master);master.connect(comp);comp.connect(ctx.destination);
  noiseBuffer=ctx.createBuffer(1,Math.floor(ctx.sampleRate*.45),ctx.sampleRate);
  const samples=noiseBuffer.getChannelData(0);for(let i=0;i<samples.length;i++)samples[i]=Math.random()*2-1;
  return true;
 }
 function tone(t,f,d,v,type='triangle',bus=sfx,slide=null){
  const o=ctx.createOscillator(),g=ctx.createGain();o.type=type;
  o.frequency.setValueAtTime(f,t);if(slide)o.frequency.exponentialRampToValueAtTime(slide,t+d*.8);
  g.gain.setValueAtTime(.0001,t);g.gain.exponentialRampToValueAtTime(Math.max(.0002,v),t+.008);
  g.gain.exponentialRampToValueAtTime(.0001,t+d);o.connect(g);g.connect(bus);o.start(t);o.stop(t+d+.02);
 }
 function noise(t,d,v,frequency=1800,type='highpass',bus=sfx){
  const source=ctx.createBufferSource(),filter=ctx.createBiquadFilter(),g=ctx.createGain();source.buffer=noiseBuffer;
  filter.type=type;filter.frequency.value=frequency;g.gain.setValueAtTime(Math.max(.0002,v),t);g.gain.exponentialRampToValueAtTime(.0001,t+d);
  source.connect(filter);filter.connect(g);g.connect(bus);source.start(t);source.stop(t+d+.01);
 }
 function kick(t,v){tone(t,145,.18,v,'sine',music,42)}
 function snare(t,v){noise(t,.13,v,1150,'highpass',music);tone(t,175,.075,v*.35,'triangle',music)}
 function hat(t,v){noise(t,.035,v,6200,'highpass',music)}
 function tick(t,i,dt){
  const lobby=scene==='lobby',p=track,bar=Math.floor(i/16),q=i%16,b=p.roots[bar%p.roots.length],l=p.motif[(q+(bar%2?2:0))%8],accent=q===0||q===8;
  if(q===0||q===8||q===(p.beat===1?6:10)||p.beat===2&&q===14)kick(t,lobby?.24:.17);
  if(q===4||q===12)snare(t,lobby?.16:.12);
  if(q%2===0||p.beat===1)hat(t,accent?.065:.028);
  if(q%2===0||p.beat===1&&q%4===3){
   tone(t,hz(b-12),dt*1.7,.16,'triangle',music);
   tone(t,hz(b),dt*.8,lobby?.055:.04,'sawtooth',music);
   if(q%4===0)tone(t,hz(b+7),dt*1.5,.032,'square',music);
  }
  if(l!==null&&(lobby||q%4!==3)){
   const n=b+l; tone(t,hz(n),dt*1.45,lobby?.11:.08,'triangle',music);
   tone(t,hz(n-12),dt*.85,.038,'sawtooth',music);
   if(accent)tone(t,hz(n+7),dt*1.1,.025,'square',music);
  }
  if(q===0||q===8){for(const n of [b,b+7,b+12])tone(t,hz(n),dt*3.4,lobby?.043:.032,'triangle',music);}
 }
 function stopLoop(){if(timer!==null){root.clearInterval(timer);timer=null;}}
 function schedule(){
  if(!ready()||mode!=='all')return;
  const now=ctx.currentTime;
  if(nextTime<now)nextTime=now+.035;
  while(nextTime<now+.16){if(!track||trackStep>=256)chooseTrack();const dt=60/track.bpm/4;tick(nextTime,trackStep,dt);trackStep++;nextTime+=dt;}
 }
 function update(){
  stopLoop();if(!ctx)return;
  const t=ctx.currentTime;music.gain.cancelScheduledValues(t);music.gain.setTargetAtTime(mode==='all'&&visible?.37*musicVolume:0,t,.035);
  sfx.gain.cancelScheduledValues(t);sfx.gain.setTargetAtTime(mode!=='off'&&visible?.65*sfxVolume:0,t,.025);
  if(ready()&&mode==='all'){nextTime=t+.045;schedule();timer=root.setInterval(schedule,60);}
 }
 function unlock(){
  if(mode==='off'||!visible)return Promise.resolve(false);
  try{if(!ctx&&!make())return Promise.resolve(false);unlocked=true;
   return Promise.resolve(ctx.state==='running'?undefined:ctx.resume()).then(()=>{if(timer===null)update();return ready()}).catch(()=>false);
  }catch{return Promise.resolve(false)}
 }
 function setMode(m){mode=['all','effects','off'].includes(m)?m:'all';update();if(unlocked&&mode!=='off')unlock();}
 function setScene(s){if(scene===s)return;scene=s==='lobby'?'lobby':'play';chooseTrack();update();}
 function setVisible(v){visible=!!v;update();if(visible&&unlocked&&mode!=='off')unlock();}
 function effect(k){
  if(!ready())return;const t=ctx.currentTime+.008;
  try{
   if(k==='win'){
    // Double bell, brass-like victory chord and cymbal crash.
    [784,1046.5].forEach((f,i)=>{tone(t+i*.13,f,.35,.22,'sine');tone(t+i*.13,f*2.01,.18,.06,'triangle')});
    [72,76,79,84].forEach((n,i)=>tone(t+.27+i*.075,hz(n),.36,.13,'triangle'));
    [48,55,60].forEach(n=>tone(t+.49,hz(n),.28,.08,'sawtooth'));noise(t+.49,.28,.11,4100);
   }else if(k==='fail'){
    // Comic descending trombone followed by a small metallic gong.
    tone(t,330,.28,.15,'triangle',sfx,165);tone(t+.16,185,.34,.13,'triangle',sfx,85);
    tone(t+.34,440,.52,.14,'sine');tone(t+.34,1190,.36,.06,'sine');tone(t+.34,1810,.16,.03,'triangle');
   }else if(k==='move'||k==='defense'||k==='capture'){
    noise(t,.05,k==='capture'?.16:.08,950,'bandpass');tone(t,k==='defense'?390:570,.055,.12,'triangle',sfx,180);
    if(k==='capture')tone(t+.025,190,.11,.13,'sine',sfx,75);
   }else if(k==='promote'){
    [67,72,79].forEach((n,i)=>tone(t+i*.055,hz(n),.14,.1,'triangle'));
   }else if(k==='start'){
    [48,55,60,67].forEach((n,i)=>tone(t+i*.07,hz(n),.25,.14,'triangle'));noise(t+.22,.19,.08,3500);
   }else if(k==='next'||k==='reset'){
    tone(t,k==='next'?300:620,.14,.075,'triangle',sfx,k==='next'?650:260);
   }else if(k==='select'){tone(t,880,.035,.045,'sine')}
   if((k==='win'||k==='fail')&&mode==='all'){
    music.gain.cancelScheduledValues(t);music.gain.setTargetAtTime(.065*musicVolume,t,.025);music.gain.setTargetAtTime(.37*musicVolume,t+.78,.17);
   }
  }catch{}
 }
 function setVolumes(m,s){musicVolume=Math.max(0,Math.min(1,m));sfxVolume=Math.max(0,Math.min(1,s));update()}
 return {unlock,setMode,setScene,setVisible,setVolumes,effect,get trackName(){return track?.name||''},get mode(){return mode},get active(){return ready()}};
}
root.TsumeAudio=create();
})(typeof window!=='undefined'?window:globalThis);
