/* Original, procedurally synthesized arena soundtrack. No downloads or samples. */
(function(root){
'use strict';
const hz=n=>440*Math.pow(2,(n-69)/12);
function create(){
 let ctx=null,master=null,music=null,sfx=null,noiseBuffer=null,timer=null,nextTime=0,step=0,scene='lobby',mode='all',unlocked=false,visible=true;
 const tempo={lobby:144,play:116};
 const bass=[40,40,43,40,45,40,46,45,40,40,43,40,38,38,41,43,36,36,39,36,41,36,43,41,38,38,41,38,43,43,46,43];
 // Original wrestling entrance riff; quieter syncopated version for thinking.
 const lead=[64,null,67,69,67,null,64,62,64,64,67,null,71,69,67,null,60,null,63,65,63,null,60,58,62,62,65,null,67,70,67,null];
 const quiet=[64,null,null,67,null,null,62,null,64,null,69,null,null,67,null,null,60,null,null,63,null,null,58,null,62,null,65,null,null,67,null,null];
 function ready(){return ctx&&ctx.state==='running'&&mode!=='off'&&visible}
 function make(){
  const AC=root.AudioContext||root.webkitAudioContext;if(!AC)return false;
  ctx=new AC();master=ctx.createGain();music=ctx.createGain();sfx=ctx.createGain();
  master.gain.value=.75;music.gain.value=.37;sfx.gain.value=.65;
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
  const lobby=scene==='lobby',b=bass[i],l=(lobby?lead:quiet)[i];
  if(i%8===0||i%8===3||i%8===6&&lobby)kick(t,lobby?.24:.14);
  if(i%8===4)snare(t,lobby?.16:.075);
  if(i%2===0||lobby)hat(t,i%4===0?.07:.035);
  if(lobby||i%2===0){tone(t,hz(b-12),dt*.9,.16,'triangle',music);if(lobby)tone(t,hz(b),dt*.65,.045,'sawtooth',music);}
  if(l!==null){tone(t,hz(l),dt*(lobby?.83:1.7),lobby?.1:.06,'triangle',music);if(lobby){tone(t,hz(l+7),dt*.64,.035,'square',music);tone(t,hz(l-12),dt*.73,.045,'sawtooth',music);}}
  if(i%8===0){for(const n of [b,b+7,b+12])tone(t,hz(n),dt*2.4,lobby?.04:.025,'triangle',music);}
 }
 function stopLoop(){if(timer!==null){root.clearInterval(timer);timer=null;}}
 function schedule(){
  if(!ready()||mode!=='all')return;
  const dt=60/tempo[scene]/4,now=ctx.currentTime;
  if(nextTime<now)nextTime=now+.035;
  while(nextTime<now+.16){tick(nextTime,step%32,dt);step++;nextTime+=dt;}
 }
 function update(){
  stopLoop();if(!ctx)return;
  const t=ctx.currentTime;music.gain.cancelScheduledValues(t);music.gain.setTargetAtTime(mode==='all'&&visible?.37:0,t,.035);
  sfx.gain.cancelScheduledValues(t);sfx.gain.setTargetAtTime(mode!=='off'&&visible?.65:0,t,.025);
  if(ready()&&mode==='all'){nextTime=t+.045;schedule();timer=root.setInterval(schedule,60);}
 }
 function unlock(){
  if(mode==='off'||!visible)return Promise.resolve(false);
  try{if(!ctx&&!make())return Promise.resolve(false);unlocked=true;
   return Promise.resolve(ctx.state==='running'?undefined:ctx.resume()).then(()=>{if(timer===null)update();return ready()}).catch(()=>false);
  }catch{return Promise.resolve(false)}
 }
 function setMode(m){mode=['all','effects','off'].includes(m)?m:'all';update();if(unlocked&&mode!=='off')unlock();}
 function setScene(s){if(scene===s)return;scene=s==='lobby'?'lobby':'play';step=0;update();}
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
    music.gain.cancelScheduledValues(t);music.gain.setTargetAtTime(.065,t,.025);music.gain.setTargetAtTime(.37,t+.78,.17);
   }
  }catch{}
 }
 return {unlock,setMode,setScene,setVisible,effect,get mode(){return mode},get active(){return ready()}};
}
root.TsumeAudio=create();
})(typeof window!=='undefined'?window:globalThis);
