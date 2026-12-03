const {test} = require('node:test');
const assert = require('node:assert/strict');
const {startResumeFreshness, KEY} = require('../app/static/activity-resume.js');
const BASE = 1796239800;
function harness({config={},values=new Map(),blocked=false,clockOffset=0}={}) {
  let elapsed=0, reloads=0; const timers=[],events={},documentEvents={};
  const win={Date:{now:()=>BASE*1000+clockOffset+elapsed*1000},navigator:{onLine:true},
    sessionStorage:{getItem(k){if(blocked)throw Error();return values.get(k)??null;},setItem(k,v){if(blocked)throw Error();values.set(k,v);}},
    setTimeout(fn,ms){assert.equal(ms,0);timers.push(fn);},addEventListener(k,fn){events[k]=fn;},
    refreshPearlPage(){reloads++;},fetch(){throw Error('Unexpected API request');},gtag(){throw Error('Unexpected analytics');}};
  const doc={visibilityState:'visible',addEventListener(k,fn){documentEvents[k]=fn;}};
  const metadata={rendered_at:BASE,current_available:true,current_valid_at:BASE-300,retry_at:0,...config};
  startResumeFreshness(win,doc,metadata);
  const emit=(name='focus')=>(events[name]??documentEvents[name])({persisted:true});
  const flush=()=>{while(timers.length)timers.shift()();};
  const burst=()=>{for(const name of ['pageshow','visibilitychange','focus','online'])emit(name);};
  return {win,doc,values,timers,emit,flush,burst,advance:s=>{elapsed+=s;},reloads:()=>reloads};
}
test('initial load and brief app switching keep the existing document without polling',()=>{
 const h=harness();h.burst();h.flush();h.advance(300);h.burst();h.flush();assert.equal(h.reloads(),0);assert.equal(h.timers.length,0);assert.equal(h.values.size,0);
});
test('ten-minute document age coalesces all lifecycle events into exactly one refresh',()=>{
 const h=harness();h.advance(599);h.burst();h.flush();assert.equal(h.reloads(),0);
 h.advance(1);h.burst();assert.equal(h.timers.length,1);h.flush();h.burst();h.flush();assert.equal(h.reloads(),1);
 assert.equal(JSON.parse(h.values.get(KEY)).awaitingResult,true);
});
test('expired model validity refreshes even a document younger than ten minutes',()=>{
 const h=harness({config:{current_valid_at:BASE-1790}});h.advance(10);h.emit();h.flush();assert.equal(h.reloads(),0);
 h.advance(1);h.emit();h.flush();assert.equal(h.reloads(),1);
});
test('unavailable current data gets one event-driven recovery attempt after sixty seconds',()=>{
 const h=harness({config:{current_available:false,current_valid_at:null}});h.emit('pageshow');h.flush();h.advance(59);h.emit();h.flush();assert.equal(h.reloads(),0);
 h.advance(1);assert.equal(h.reloads(),0);h.emit();h.flush();assert.equal(h.reloads(),1);
});
test('ongoing outage honours the server retry deadline without scheduling a request',()=>{
 const h=harness({config:{current_available:false,retry_at:BASE+900}});h.advance(899);h.burst();h.flush();assert.equal(h.reloads(),0);assert.equal(h.timers.length,0);
 h.advance(1);assert.equal(h.reloads(),0);h.emit('online');h.flush();assert.equal(h.reloads(),1);
});
test('retry guard survives reload, extends past a slow response and prevents a reload loop',()=>{
 const first=harness({config:{current_available:false}});first.advance(60);first.emit();first.flush();
 const restored=harness({values:first.values,config:{rendered_at:BASE+120,current_available:false,current_valid_at:null}});
 restored.burst();restored.flush();assert.equal(restored.reloads(),0);
 assert.equal(JSON.parse(first.values.get(KEY)).retryAfter,BASE+180);
 restored.advance(59);restored.burst();restored.flush();assert.equal(restored.reloads(),0);
 restored.advance(1);restored.emit();restored.flush();assert.equal(restored.reloads(),1);
});
test('history-restored documents re-read a guard written by another document in this tab',()=>{
 const h=harness();h.advance(700);h.values.set(KEY,JSON.stringify({attemptedAt:BASE+699,retryAfter:BASE+760}));
 h.emit('pageshow');h.flush();assert.equal(h.reloads(),0);h.advance(60);h.emit('pageshow');h.flush();assert.equal(h.reloads(),1);
});
test('hidden or offline documents wait for visible/connectivity restoration',()=>{
 const h=harness();h.advance(7200);h.doc.visibilityState='hidden';h.burst();h.flush();assert.equal(h.reloads(),0);
 h.doc.visibilityState='visible';h.win.navigator.onLine=false;h.burst();h.flush();assert.equal(h.reloads(),0);
 h.win.navigator.onLine=true;h.emit('online');h.flush();assert.equal(h.reloads(),1);
});
test('blocked or corrupt session storage leaves manual refresh available and cannot loop',()=>{
 for(const h of [harness({blocked:true}),harness({values:new Map([[KEY,'not JSON']])})]){
  h.advance(7200);h.burst();h.flush();assert.equal(h.reloads(),0);
 }
});
test('device clock offset does not age newly rendered server metadata',()=>{
 for(const offset of [-86400000,86400000]){const h=harness({clockOffset:offset});h.burst();h.flush();assert.equal(h.reloads(),0);h.advance(600);h.emit();h.flush();assert.equal(h.reloads(),1);}
});
test('another in-flight Pearl refresh prevents duplicate navigation',()=>{
 const h=harness();h.advance(7200);h.win.pearlRefreshPending=true;h.burst();h.flush();assert.equal(h.reloads(),0);
});
