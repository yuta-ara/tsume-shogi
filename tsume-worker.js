importScripts('tsume-engine.js');
self.onmessage=e=>{const {sfen,depth,id}=e.data;try{self.postMessage({id,...TsumeEngine.search(TsumeEngine.parse(sfen),depth)})}catch(err){self.postMessage({id,status:'error',message:String(err)})}};
