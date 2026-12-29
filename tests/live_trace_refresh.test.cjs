const {test}=require('node:test'),assert=require('node:assert/strict');
const {createController,attachPull,TIMEOUT,DEBOUNCE}=require('../app/static/live-trace/refresh.js');
function emitter(extra={}) {
  const handlers=new Map();return {...extra,addEventListener(name,fn,options){if(!handlers.has(name))handlers.set(name,[]);handlers.get(name).push({fn,options});},
    emit(name,event={}){for(const h of handlers.get(name)||[])h.fn(event);},handlers};
}
function harness(options={}) {
  let now=1000000,perf=0,observed=options.observed===undefined?now:options.observed,id=0,calls=0,resolveFetch;
  const timers=new Map(),data=options.data||new Map(),states=[],results=[],applied=[];
  const doc=emitter({visibilityState:'visible'});
  const win=emitter({Date:{now:()=>now},performance:{now:()=>perf},navigator:{onLine:true},AbortController,
    sessionStorage:{getItem:key=>data.get(key)??null,setItem:(key,value)=>{data.set(key,value);}},
    setTimeout(fn,delay){timers.set(++id,{fn,at:perf+delay});return id;},clearTimeout:id=>timers.delete(id),
    fetch:()=>{calls++;if(options.fetch)return options.fetch();return new Promise(resolve=>{resolveFetch=resolve;});}});
  if(options.storageBlocked)win.sessionStorage.getItem=()=>{throw Error('blocked');};
  const controller=createController(win,doc,{station:'pearl',url:'/live-trace/data/3?station=pearl',observationMs:()=>observed,
    desktop:options.desktop,canAutoRefresh:options.canAutoRefresh,
    state:(...value)=>states.push(value),result:value=>results.push(value),apply:value=>{applied.push(value);return options.apply?options.apply(value):'updated';}});
  function advance(ms){now+=ms;perf+=ms;let ready;do{ready=[...timers].filter(([,t])=>t.at<=perf);for(const[key,t]of ready){timers.delete(key);t.fn();}}while(ready.length);}
  return {win,doc,controller,data,states,results,applied,advance,flush:()=>advance(0),get calls(){return calls;},
    get now(){return now;},advanceWall:ms=>{now+=ms;},setObserved:value=>{observed=value;},respond:(payload={})=>resolveFetch({ok:true,json:async()=>payload})};
}
const microtasks=async()=>{for(let i=0;i<8;i++)await Promise.resolve();};
test('desktop checks once per reporting cycle and waits for inspection and visibility',async()=>{
  let inspecting=true;
  const desktop=emitter({matches:true});
  const h=harness({desktop,canAutoRefresh:()=>!inspecting});
  h.flush();
  h.advance(299999);
  assert.equal(h.calls,0);
  h.advance(1);
  await microtasks();
  assert.equal(h.calls,0);
  inspecting=false;
  h.advance(1000);
  await microtasks();
  assert.equal(h.calls,1);
  h.win.emit('focus');
  h.flush();
  assert.equal(h.calls,1);
  h.respond();
  await microtasks();
  h.doc.visibilityState='hidden';
  h.doc.emit('visibilitychange');
  h.advance(600000);
  await microtasks();
  assert.equal(h.calls,1);
  h.doc.visibilityState='visible';
  h.doc.emit('visibilitychange');
  h.flush();
  await microtasks();
  assert.equal(h.calls,2);
  h.respond();
  await microtasks();
  desktop.matches=false;
  desktop.emit('change');
  h.advance(600000);
  assert.equal(h.calls,2);
});
test('mobile and touch-only tablets do not schedule periodic requests',async()=>{
  for(const desktop of [undefined,emitter({matches:false})]){
    const h=harness({desktop});
    h.flush();
    h.advance(900000);
    await microtasks();
    assert.equal(h.calls,0);
  }
});
test('button and pull share one request, reject rapid repeats and release the lock after success',async()=>{
 const h=harness(),a=h.controller.refresh('button'),b=h.controller.refresh('pull');assert.equal(a,b);await microtasks();assert.equal(h.calls,1);
 h.respond({reading:1});assert.equal(await a,true);assert.deepEqual(h.applied,[{reading:1}]);assert.equal(h.controller.pending,false);assert.equal(h.win.pearlRefreshPending,false);
 await h.controller.refresh('pull');assert.equal(h.calls,1);h.advance(DEBOUNCE);const c=h.controller.refresh('pull');await microtasks();h.respond();await c;assert.equal(h.calls,2);
 assert.deepEqual(h.states.map(s=>s[0]),[true,false,true,false]);
});
test('network, HTTP, malformed JSON and synchronous failures retain the view and reset busy state',async()=>{
 for(const fetch of [()=>Promise.reject(Error('offline')),async()=>({ok:false}),async()=>({ok:true,json:()=>Promise.reject(Error('bad JSON'))}),()=>{throw Error('sync');}]){
  const h=harness({fetch});assert.equal(await h.controller.refresh('pull'),false);assert.equal(h.controller.pending,false);assert.equal(h.win.pearlRefreshPending,false);
  assert.deepEqual(h.applied,[]);assert.deepEqual(h.results,['failed']);assert.equal(h.states.at(-1)[0],false);
 }
});
test('timeout also covers a hung JSON body and permits a later manual retry',async()=>{
 const h=harness({fetch:async()=>({ok:true,json:()=>new Promise(()=>{})})});const p=h.controller.refresh('pull');await microtasks();h.advance(TIMEOUT);await p;
 assert.equal(h.controller.pending,false);assert.deepEqual(h.results,['failed']);h.advance(DEBOUNCE);assert.equal(h.controller.canRefresh(),true);
});
test('automatic resume coalesces visibility/focus/online bursts and uses the latest observation age',async()=>{
 const h=harness();h.flush();await microtasks();assert.equal(h.calls,0);h.advance(300000);
 h.win.emit('focus');h.win.emit('online');h.doc.emit('visibilitychange');h.flush();await microtasks();assert.equal(h.calls,1);
 h.setObserved(h.now);h.respond();await microtasks();h.advance(300001);h.setObserved(h.now);h.win.emit('pageshow');h.flush();await microtasks();assert.equal(h.calls,1);
 h.setObserved(h.now-300000);h.win.emit('focus');h.flush();await microtasks();assert.equal(h.calls,2);h.respond();await microtasks();
});
test('unchanged automatic responses cannot loop; manual refresh bypasses the automatic cooldown',async()=>{
 const h=harness({observed:0});h.flush();await microtasks();h.respond();await microtasks();
 h.advance(DEBOUNCE);h.win.emit('focus');h.flush();await microtasks();assert.equal(h.calls,1);
 const manual=h.controller.refresh('button');await microtasks();assert.equal(h.calls,2);h.respond();await manual;
 h.advance(300001);h.win.emit('focus');h.flush();await microtasks();assert.equal(h.calls,3);h.respond();await microtasks();
});
test('blocked/corrupt storage and offline state suppress automatic attempts but preserve manual refresh',async()=>{
 for(const options of [{storageBlocked:true},{data:new Map([['pearl_auto_refresh:live-trace:pearl','bad']])},{offline:true}]){
  const h=harness({...options,observed:0});if(options.offline)h.win.navigator.onLine=false;
  h.flush();await microtasks();assert.equal(h.calls,0);const p=h.controller.refresh('button');await microtasks();assert.equal(h.calls,1);h.respond();await p;
 }
});
test('background timeouts reset on resume and page exit cannot apply a late response',async()=>{
 const h=harness();const p=h.controller.refresh('pull');await microtasks();h.win.emit('pagehide');h.respond();await p;assert.deepEqual(h.applied,[]);
 const waiting=harness();const q=waiting.controller.refresh('pull');await microtasks();waiting.advance(TIMEOUT);await q;
 waiting.win.emit('pageshow');waiting.flush();await microtasks();assert.equal(waiting.calls,1);
});
test('wall-clock resume handles a paused monotonic clock for cooldowns and expired requests',async()=>{
 const h=harness({observed:0}),first=h.controller.refresh('button');await microtasks();h.respond();await first;
 h.advanceWall(300001);h.win.emit('focus');h.flush();await microtasks();assert.equal(h.calls,2);h.respond();await microtasks();
 const waiting=harness(),request=waiting.controller.refresh('pull');await microtasks();waiting.advanceWall(TIMEOUT+1);waiting.win.emit('focus');waiting.flush();await request;
 assert.equal(waiting.controller.pending,false);assert.deepEqual(waiting.results,['failed']);
});

function gestureHarness() {
 const target={closest:()=>null,parentElement:null,scrollHeight:0,clientHeight:0},progress=[],refresh=[];
 const doc=emitter({body:target,documentElement:{classList:{add(){}}},scrollingElement:{scrollTop:0},querySelector:()=>null});
 const win=emitter({scrollY:0,visualViewport:{scale:1},getComputedStyle:()=>({overflowY:'visible'})});let allowed=true;
 attachPull(win,doc,{canRefresh:()=>allowed,progress:(...p)=>progress.push(p),refresh:s=>refresh.push(s)});
 const touch=(x,y,id=1)=>({identifier:id,clientX:x,clientY:y});
 function event(type,touches,extra={}){const e={target,touches,changedTouches:touches,cancelable:true,prevented:false,preventDefault(){this.prevented=true;},...extra};doc.emit(type,e);return e;}
 return {doc,win,target,progress,refresh,event,touch,setAllowed:v=>{allowed=v;}};
}
test('pull refresh requires a top-origin downward gesture, threshold and release; first move cancels native refresh',()=>{
 const h=gestureHarness();h.event('touchstart',[h.touch(100,80)]);const move=h.event('touchmove',[h.touch(100,82)]);assert.equal(move.prevented,true);
 h.event('touchmove',[h.touch(100,185)]);assert.equal(h.refresh.length,0);assert.deepEqual(h.progress.at(-1),[52.5,true]);
 h.event('touchend',[h.touch(100,185)]);assert.deepEqual(h.refresh,['pull']);assert.deepEqual(h.progress.at(-1),[0,false]);
 assert.equal(h.doc.handlers.get('touchmove')[0].options.passive,false);
});
test('returning to top mid-scroll never arms a refresh, and short pulls reset cleanly',()=>{
 const h=gestureHarness();h.win.scrollY=100;h.doc.scrollingElement.scrollTop=100;h.event('touchstart',[h.touch(10,10)]);
 h.win.scrollY=0;h.doc.scrollingElement.scrollTop=0;const move=h.event('touchmove',[h.touch(10,200)]);h.event('touchend',[h.touch(10,200)]);
 assert.equal(move.prevented,false);assert.deepEqual(h.refresh,[]);
 h.event('touchstart',[h.touch(10,10)]);h.event('touchmove',[h.touch(10,65)]);h.event('touchend',[h.touch(10,65)]);assert.deepEqual(h.refresh,[]);
});
test('chart/controls/nested scrolling, horizontal/upward gestures, pinch and in-flight pulls are left alone',()=>{
 for(const kind of ['control','nested','horizontal','upward','pinch','busy','uncancelable','multitouch']){
  const h=gestureHarness();if(kind==='control')h.target.closest=()=>({});if(kind==='nested'){h.target.scrollHeight=200;h.target.clientHeight=100;h.win.getComputedStyle=()=>({overflowY:'auto'});h.doc.body={};}
  if(kind==='pinch')h.win.visualViewport.scale=1.5;if(kind==='busy')h.setAllowed(false);
  h.event('touchstart',[h.touch(20,100)]);
  const move=h.event('touchmove',kind==='multitouch'?[h.touch(20,210),h.touch(25,220,2)]:[h.touch(kind==='horizontal'?200:20,kind==='upward'?70:210)],{cancelable:kind!=='uncancelable'});
  h.event('touchend',[h.touch(20,210)]);assert.deepEqual(h.refresh,[],kind);assert.equal(move.prevented,false,kind);
 }
});
test('touch cancellation and backgrounding disarm an otherwise ready pull',()=>{
 for(const cancel of ['touchcancel','visibilitychange','pagehide']){
  const h=gestureHarness();h.event('touchstart',[h.touch(0,0)]);h.event('touchmove',[h.touch(0,120)]);
  if(cancel==='visibilitychange')h.doc.visibilityState='hidden';if(cancel==='pagehide')h.win.emit(cancel);else h.doc.emit(cancel);
  h.event('touchend',[h.touch(0,120)]);assert.deepEqual(h.refresh,[]);assert.deepEqual(h.progress.at(-1),[0,false]);
 }
});
