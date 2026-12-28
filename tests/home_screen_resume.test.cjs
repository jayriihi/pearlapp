const {test} = require('node:test');
const assert = require('node:assert/strict');
const nav = require('../app/templates/_home_screen_resume.js');
const {startResumeFreshness} = require('../app/static/activity-resume.js');
const {startObservationRefresh} = require('../app/static/pearl-dashboard.js');
const BASE=1796313600000;
function harness({path='/dewpointplus',mode='ios',values=new Map(),blocked=false}={}) {
 let time=BASE,reloads=0;const navigations=[],timers=[],windowEvents={},documentEvents={};
 const on=(map,k,fn)=>(map[k]??=[]).push(fn);
 const location=new URL('http://localhost:5001'+path);location.replace=target=>navigations.push(target);
 const win={location,Date:{now:()=>time},navigator:{standalone:mode==='ios',onLine:true},
  matchMedia:query=>({matches:mode==='standalone'&&query==='(display-mode: standalone)'}),
  sessionStorage:{getItem(k){if(blocked)throw Error();return values.get(k)??null;},setItem(k,v){if(blocked)throw Error();values.set(k,v);},removeItem(k){if(blocked)throw Error();values.delete(k);}},
  addEventListener:(k,fn)=>on(windowEvents,k,fn),setTimeout(fn,ms){assert.equal(ms,0);timers.push(fn);},
  refreshPearlPage(){reloads++;},fetch(){throw Error('Unexpected API request');},gtag(){throw Error('Unexpected analytics');}};
 const doc={visibilityState:'visible',addEventListener:(k,fn)=>on(documentEvents,k,fn)};
 const emit=(name,props={})=>{for(const fn of [...(windowEvents[name]??[]),...(documentEvents[name]??[])])fn(props);};
 const flush=()=>{while(timers.length)timers.shift()();};
 const hide=()=>{doc.visibilityState='hidden';emit('visibilitychange');};
 const resume=()=>{doc.visibilityState='visible';for(const name of ['visibilitychange','focus','pageshow','focus'])emit(name,{persisted:true});flush();};
 return {win,doc,values,navigations,timers,windowEvents,documentEvents,emit,flush,hide,resume,
  advance:ms=>{time+=ms;},reloads:()=>reloads,start:()=>nav.start(win,doc,'/winds/1')};
}
test('constant is exactly two minutes; iOS and display-mode standalone only',()=>{
 assert.equal(nav.NAVIGATION_GRACE_MS,120000);
 for(const mode of ['ios','standalone']){const h=harness({mode});assert.ok(h.start());}
 for(const mode of ['browser','fullscreen','mobile-browser']){const h=harness({mode});h.values.set(nav.KEY,'keep');assert.equal(h.start(),null);assert.equal(h.values.get(nav.KEY),'keep');assert.deepEqual(h.windowEvents,{});}
});
test('fresh foreground launch does not create absence state or navigate',()=>{
 const h=harness();h.start();h.emit('pageshow');h.emit('focus');h.flush();assert.deepEqual(h.navigations,[]);assert.equal(h.values.size,0);
});
test('automatic returns identify their source once; failed analytics cannot block navigation',()=>{
 const h=harness(),calls=[];h.win.gtag=(...args)=>calls.push(args);
 h.start();h.hide();h.advance(120000);h.resume();h.resume();
 assert.deepEqual(calls,[['event','pwa_navigation',{destination:'wind',navigation_source:'pwa_resume'}]]);
 assert.deepEqual(h.navigations,['/winds/1']);
 const failed=harness();failed.win.gtag=()=>{throw Error('blocked');};
 failed.start();failed.hide();failed.advance(120000);failed.resume();assert.deepEqual(failed.navigations,['/winds/1']);
});
test('119999ms preserves secondary page; 120000ms and longer navigate once',()=>{
 for(const delay of [119999,120000,3600000]){const h=harness();h.start();h.hide();h.advance(delay);h.resume();h.resume();assert.deepEqual(h.navigations,delay<120000?[]:['/winds/1']);assert.equal(h.values.has(nav.KEY),false);}
});
test('active viewing and focus events cannot create an absence, however long the page is open',()=>{
 const h=harness();h.start();h.advance(86400000);for(const name of ['focus','pageshow'])h.emit(name,{persisted:true});h.flush();assert.deepEqual(h.navigations,[]);assert.equal(h.values.size,0);
});
test('only time away counts; duplicate hidden events do not restart the clock',()=>{
 const h=harness();h.start();h.advance(7200000);h.hide();h.advance(100000);h.emit('visibilitychange');h.advance(20000);h.resume();assert.deepEqual(h.navigations,['/winds/1']);
});
test('a short return consumes old state and starts the next absence afresh',()=>{
 const h=harness();h.start();h.hide();h.advance(60000);h.resume();h.advance(7200000);h.hide();h.advance(60000);h.resume();assert.deepEqual(h.navigations,[]);
});
test('Live Winds variants, stations and Wind Map are exempt at all durations',()=>{
 for(const path of ['/','/home','/winds/1?station=crescent','/winds/3','/winds/8','/graph_3hr','/graph_8hr','/wind-map?bearing=123#map']){
  const h=harness({path});const before=h.win.location.href;h.start();h.hide();h.advance(86400000);h.resume();assert.deepEqual(h.navigations,[]);assert.equal(h.win.location.href,before);
 }
 assert.equal(nav.isExempt('/windput'),false);assert.equal(nav.isExempt('/wind_dir'),false);
});
test('history/manual departures clear absence in either visibility/pagehide order',()=>{
 for(const hiddenFirst of [true,false]){
  const h=harness();h.start();if(hiddenFirst)h.hide();h.emit('pagehide',{persisted:true});if(!hiddenFirst)h.hide();
  h.advance(3600000);h.resume();assert.deepEqual(h.navigations,[]);assert.equal(h.values.has(nav.KEY),false);
 }
});
test('a departing document cannot redirect while another document is loading',()=>{
 const h=harness();h.start();h.hide();h.advance(3600000);h.emit('pagehide',{persisted:false});h.doc.visibilityState='visible';h.emit('focus');h.flush();assert.deepEqual(h.navigations,[]);
});
test('process-restored same URL and saved tab storage can recover the original background time',()=>{
 const old=harness();old.start();old.hide();
 const restored=harness({values:old.values});restored.advance(120000);restored.start();assert.deepEqual(restored.navigations,['/winds/1']);
 const home=harness({path:'/winds/1',values:new Map([[nav.KEY,JSON.stringify({page:'/dewpointplus',backgroundedAt:BASE})]])});home.advance(7200000);home.start();assert.deepEqual(home.navigations,[]);assert.equal(home.values.size,0);
});
test('same-document fallback works with blocked storage; corrupt/future records do not redirect',()=>{
 const h=harness({blocked:true});h.start();h.hide();h.advance(120000);h.resume();assert.deepEqual(h.navigations,['/winds/1']);
 for(const text of ['bad JSON','null',JSON.stringify({page:'/dewpointplus',backgroundedAt:BASE+60000})]){
  const x=harness({values:new Map([[nav.KEY,text]])});x.start();assert.deepEqual(x.navigations,[]);
 }
});
test('hidden documents cannot navigate on focus; navigation waits until visible',()=>{
 const h=harness();h.start();h.hide();h.advance(120000);h.emit('focus');h.flush();assert.deepEqual(h.navigations,[]);h.resume();assert.deepEqual(h.navigations,['/winds/1']);
});
test('duplicate initialization and overlapping resume events produce one navigation',()=>{
 const h=harness();const controller=h.start();assert.equal(h.start(),controller);h.hide();h.advance(120000);h.doc.visibilityState='visible';for(let i=0;i<4;i++)h.emit('focus');assert.equal(h.timers.length,1);h.flush();h.resume();assert.deepEqual(h.navigations,['/winds/1']);
});
test('navigation beats Activity Conditions refresh in either listener registration order',()=>{
 for(const activityFirst of [true,false]){
  const h=harness();const activity=()=>startResumeFreshness(h.win,h.doc,{rendered_at:BASE/1000,current_valid_at:BASE/1000,current_available:true,retry_at:0});
  if(activityFirst)activity();h.start();if(!activityFirst)activity();h.hide();h.advance(7200000);h.resume();assert.deepEqual(h.navigations,['/winds/1']);assert.equal(h.reloads(),0);assert.equal(h.values.has('upwind:activity:resume:v1'),false);
 }
});
test('brief absence does not suppress an independently due Activity Conditions freshness reload',()=>{
 const h=harness();h.start();startResumeFreshness(h.win,h.doc,{rendered_at:BASE/1000,current_valid_at:BASE/1000,current_available:true,retry_at:0});
 h.advance(7200000);h.hide();h.advance(1000);h.resume();assert.deepEqual(h.navigations,[]);assert.equal(h.reloads(),1);
});
test('Live Winds original freshness checker still refreshes the same station after a long absence',()=>{
 const h=harness({path:'/winds/3?station=crescent'});h.start();startObservationRefresh(h.win,h.doc,BASE,'crescent');h.flush();h.hide();h.advance(600000);h.resume();assert.deepEqual(h.navigations,[]);assert.equal(h.reloads(),1);assert.equal(h.win.location.search,'?station=crescent');assert.ok(h.values.has('pearl_auto_refresh:crescent'));
});
test('failed storage removal cannot revive a consumed record in a retained document',()=>{
 const h=harness();h.start();h.hide();h.win.sessionStorage.removeItem=()=>{throw Error('blocked removal');};
 h.emit('pagehide',{persisted:true});h.advance(7200000);h.resume();assert.deepEqual(h.navigations,[]);
});
test('restoring an older history entry releases its previous navigation guard',()=>{
 const h=harness();const controller=h.start();h.hide();h.advance(120000);h.resume();
 assert.equal(controller.claimNavigation(),true);
 h.emit('pagehide',{persisted:true});h.emit('pageshow',{persisted:true});h.flush();
 assert.equal(controller.claimNavigation(),false);
 h.hide();h.advance(120000);h.resume();assert.equal(h.navigations.length,2);
});
