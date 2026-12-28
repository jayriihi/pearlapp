const {test}=require('node:test');
const assert=require('node:assert/strict');
const usage=require('../app/static/product-analytics.js');

function harness({path='/live-trace/tides',config=null,replay=null,intent=false,navigation='navigate',analytics='enabled'}={}) {
  const listeners={},windowListeners={},events=[],timers=new Map(),periods=[];let next=0,observer;
  const nodes={'direction-config':config&&{textContent:JSON.stringify(config)},'replay-generated':replay&&{textContent:JSON.stringify(replay)}};
  const doc={hidden:false,getElementById:id=>nodes[id],querySelectorAll:()=>periods,
    addEventListener(n,fn){(listeners[n]??=[]).push(fn);}};
  const win={location:new URL('https://pearl.test'+path),navigator:{standalone:false},matchMedia:()=>({matches:false}),
    sessionStorage:{getItem:k=>records.get(k)??null,setItem:(k,v)=>records.set(k,v),removeItem:k=>records.delete(k)},
    performance:{getEntriesByType:()=>[{type:navigation}]},addEventListener(n,fn){windowListeners[n]=fn;},
    setTimeout(fn){timers.set(++next,fn);return next;},clearTimeout(id){timers.delete(id);},
    IntersectionObserver:class{constructor(fn,options){observer=this;this.fn=fn;this.options=options;}observe(){}disconnect(){this.disconnected=true;}},
    gtag(...args){if(analytics==='throws')throw Error('unavailable');if(analytics==='excluded')return false;events.push(args);return true;}};
  const records=new Map();if(intent)records.set(usage.REPLAY_INTENT,String(Date.now()));
  const api=usage.create(win,doc);
  return{api,win,doc,nodes,periods,events,timers,get observer(){return observer;},
    emit(n,event){for(const fn of listeners[n]||[])fn(event);},flush(){for(const fn of timers.values())fn();timers.clear();}};
}
function dateForm({today='2026-12-28',latest='2027-01-27',selected=today}={}){
  return{dataset:{today,latest},querySelector:()=>({dateTime:selected}),matches:s=>s==='.date-controls'};
}
const submitter=(value,calendar=false)=>({value,closest:()=>calendar});

test('Bermuda civil date offsets remain correct across month/year boundaries and DST',()=>{
  assert.deepEqual(usage.dateSelection(dateForm(),submitter('2027-01-01',true)),{date_offset:4,date_selection:'calendar',selection_type:'change'});
  assert.equal(usage.dateSelection(dateForm(),submitter('2026-12-27')),null);
  assert.equal(usage.dateSelection(dateForm(),submitter('2027-01-28')),null);
  assert.equal(usage.dateSelection(dateForm({today:'2027-03-13',latest:'2027-04-12'}),submitter('2027-03-15',true)).date_offset,2);
  assert.equal(usage.dateSelection(dateForm(),submitter('2026-12-28')).selection_type,'reselect');
});
test('inspection signals are bounded per chart per document and carry no inspected timestamps or readings',()=>{
  const h=harness({path:'/live-trace/direction-history',config:{station:'pearl',hours:3,points:['not telemetry']}});
  for(let i=0;i<100;i++)h.api.track('direction_history_chart_inspect',{input_method:'pointer'},'inspect');
  assert.equal(h.events.length,1);
  assert.deepEqual(h.events[0],['event','direction_history_chart_inspect',{page_type:'direction_history',station:'pearl',history_hours:3,display_mode:'browser',navigation_source:'user',input_method:'pointer'}]);
});
test('Understanding emits on expansion only, once per section, and mount is idempotent',()=>{
  const h=harness();h.api.mount();h.api.mount();const target={dataset:{analyticsSection:'tides'},open:false};
  h.emit('toggle',{target});assert.equal(h.events.length,0);target.open=true;
  for(let i=0;i<5;i++)h.emit('toggle',{target});assert.equal(h.events.length,1);assert.equal(h.events[0][2].section,'tides');
});
test('only valid uncancelled date submissions emit semantic selection events',()=>{
  const h=harness();h.api.mount();const form=dateForm();
  h.emit('submit',{target:form,submitter:submitter('2026-12-29'),defaultPrevented:true});
  h.emit('submit',{target:form,submitter:submitter('2027-01-28'),defaultPrevented:false});assert.equal(h.events.length,0);
  h.emit('submit',{target:form,submitter:submitter('2026-12-29'),defaultPrevented:false});
  assert.equal(h.events[0][1],'tide_date_select');assert.equal(h.events[0][2].date_offset,1);
});
test('Direction selections distinguish change from reselect and never fire on default load',()=>{
  const h=harness({path:'/live-trace/direction-history',config:{station:'pearl',hours:3}});
  for(const selected of[3,8])h.periods.push({href:'https://pearl.test/live-trace/direction-history?hours='+selected,addEventListener(n,fn){this.click=fn;}});
  h.api.mount();assert.equal(h.events.length,0);h.periods.forEach(p=>p.click());
  assert.deepEqual(h.events.map(e=>[e[2].history_hours,e[2].selected_hours,e[2].selection_type]),[[3,3,'reselect'],[3,8,'change']]);
});
test('Replay success requires the successful server marker, excludes reloads, and is not replayed on mounting',()=>{
  for(const options of[{replay:null},{replay:{station:'pearl'}},{replay:{station:'pearl'},intent:true,navigation:'reload'},{replay:{station:'pearl'},intent:true,navigation:'back_forward'}]){const h=harness({path:'/windput',...options});h.api.mount();assert.equal(h.events.filter(e=>e[1]==='replay_session_generated').length,0);}
  const h=harness({path:'/windput',replay:{station:'crescent'},intent:true});h.api.mount();h.api.mount();
  assert.equal(h.events.length,1);assert.equal(h.events[0][1],'replay_session_generated');assert.equal(h.events[0][2].station,'crescent');
});
test('a full-document Back/Forward load records its navigation reason once, with legacy timing fallback',()=>{
  const h=harness({path:'/live-trace/3',navigation:'back_forward'});h.api.mount();h.api.mount();
  assert.equal(h.events.length,1);assert.equal(h.events[0][1],'history_navigation');assert.equal(h.events[0][2].navigation_source,'history_restore');
  assert.equal(usage.navigationType({performance:{navigation:{type:2}}}),'back_forward');
});
test('Replay consumes a short-lived submit intent, including failed results and unavailable storage',()=>{
  const h=harness({path:'/windput'});h.api.mount();
  const form={method:'post',action:'https://pearl.test/windput'};
  h.emit('submit',{target:form,defaultPrevented:false});assert.equal(usage.takeReplayIntent(h.win),true);assert.equal(usage.takeReplayIntent(h.win),false);
  h.emit('submit',{target:form,defaultPrevented:true});assert.equal(usage.takeReplayIntent(h.win),false);
  h.win.sessionStorage.setItem(usage.REPLAY_INTENT,String(Date.now()-300001));assert.equal(usage.takeReplayIntent(h.win),false);
  h.win.sessionStorage.getItem=()=>{throw Error('blocked');};assert.equal(usage.takeReplayIntent(h.win),false);
});
test('flow exposure requires half the section visible for one continuous foreground second',()=>{
  const h=harness();h.nodes.flow={};h.api.mount();
  h.observer.fn([{isIntersecting:true,intersectionRatio:.4}]);assert.equal(h.timers.size,0);
  h.observer.fn([{isIntersecting:true,intersectionRatio:.7}]);assert.equal(h.timers.size,1);
  h.doc.hidden=true;h.emit('visibilitychange');assert.equal(h.timers.size,0);
  h.doc.hidden=false;h.emit('visibilitychange');h.flush();assert.equal(h.events.length,1);assert.equal(h.events[0][1],'tidal_flow_view');
  h.observer.fn([{isIntersecting:true,intersectionRatio:1}]);h.flush();assert.equal(h.events.length,1);
});
test('excluded or unavailable analytics never prevents product interactions or queues a delayed signal',()=>{
  for(const analytics of['throws','excluded']){const h=harness({analytics});assert.doesNotThrow(()=>h.api.track('understanding_expand',{},'section'));assert.equal(h.api.track('understanding_expand',{},'section'),false);assert.deepEqual(h.events,[]);}
});
