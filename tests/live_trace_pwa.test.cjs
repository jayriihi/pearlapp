const {test} = require('node:test');
const assert = require('node:assert/strict');
const pwa = require('../app/static/live-trace/pwa.js');
function emitter(extra={}) {
  const listeners = new Map();
  return {...extra,addEventListener(name,fn) {if (!listeners.has(name)) listeners.set(name,[]);listeners.get(name).push(fn);},
    emit(name,event={}) {for (const fn of listeners.get(name) || []) fn(event);}};
}
function storage() {
  const records = new Map();
  return {getItem:key => records.get(key) ?? null,setItem:(key,value) => records.set(key,value),removeItem:key => records.delete(key)};
}
function harness({standalone=true,media=false,path='/live-trace/analytics-preferences',store=storage(),now=1000}={}) {
  let clock = now;
  const queue = [], navigations = [];
  const links = ['/live-trace/3','/wind-map','/windput','/tide','https://golf.upwindsports.com/'].map(href => ({href:new URL(href,'http://localhost:5001').href,textContent:href,setAttribute(name,value){this[name] = value;}}));
  const doc = emitter({visibilityState:'visible',querySelectorAll:() => links});
  const win = emitter({navigator:{standalone},matchMedia:() => ({matches:media}),sessionStorage:store,
    Date:{now:() => clock},location:{pathname:path,search:'?station=nmb',hash:'#test',origin:'http://localhost:5001',href:'http://localhost:5001' + path,replace:url => navigations.push(url)},setTimeout:fn => queue.push(fn)});
  const controller = pwa.start(win,doc,{start_url:'/live-trace/1',scope:'/live-trace/'});
  return {win,doc,links,navigations,controller,store,advance:ms => {clock += ms;},flush:() => {while(queue.length) queue.shift()();},hidden(){doc.visibilityState='hidden';doc.emit('visibilitychange');},visible(){doc.visibilityState='visible';doc.emit('visibilitychange');}};
}
test('ordinary browser visits register no PWA navigation or link changes',() => {
  const h = harness({standalone:false});h.hidden();h.advance(500000);h.visible();h.flush();
  assert.equal(h.controller,null);assert.deepEqual(h.navigations,[]);assert.ok(h.links.every(link => !link.target));
});
test('both iOS standalone and display-mode standalone return secondary preview pages to Live Trace',() => {
  for (const signals of [{standalone:true},{standalone:false,media:true}]) {
    const h = harness(signals);h.hidden();h.advance(120000);h.visible();h.win.emit('focus');h.win.emit('pageshow');h.flush();
    assert.deepEqual(h.navigations,['/live-trace/1']);
  }
});
test('short absence and active viewing preserve the preferences page',() => {
  const h = harness();h.advance(500000);h.win.emit('focus');h.flush();assert.deepEqual(h.navigations,[]);
  h.hidden();h.advance(119999);h.visible();h.flush();assert.deepEqual(h.navigations,[]);
});
test('automatic redesigned home returns record one reason without affecting navigation',()=>{
  const h=harness({path:'/live-trace/map'}),events=[];
  h.win.UpwindUsage={track:(...a)=>events.push(a)};
  h.hidden();h.advance(120000);h.visible();h.win.emit('focus');h.win.emit('pageshow');h.flush();
  assert.deepEqual(events,[['pwa_navigation',{destination:'wind',navigation_source:'pwa_resume'}]]);
  assert.deepEqual(h.navigations,['/live-trace/1']);
});
test('Live Trace period/station URLs remain on Live Trace after long absence',() => {
  for (const hours of [1,3,8]) {
    const h = harness({path:'/live-trace/' + hours});h.hidden();h.advance(500000);h.visible();h.flush();
    assert.deepEqual(h.navigations,[]);assert.equal(h.win.location.search,'?station=nmb');
  }
});
test('installed legacy-tool links open separately; prototype links stay in scope',() => {
  const h = harness();assert.equal(h.links[0].target,undefined);
  for (const link of h.links.slice(1,4)) {assert.equal(link.target,'_blank');assert.equal(link.rel,'noopener noreferrer');}
  assert.equal(h.links[4].target,undefined);
});
test('prototype resume storage is independent of Live Winds and survives document restoration',() => {
  const store = storage();store.setItem('upwind:pearl:background-navigation:v1','untouched');
  const first = harness({store});first.hidden();
  const restored = harness({store,now:121000});assert.deepEqual(restored.navigations,['/live-trace/1']);
  assert.equal(store.getItem('upwind:pearl:background-navigation:v1'),'untouched');
});
test('internal page departures clear background state and cannot redirect',() => {
  const h = harness();h.hidden();h.win.emit('pagehide');h.advance(500000);h.visible();h.flush();
  assert.deepEqual(h.navigations,[]);assert.equal(h.store.getItem(pwa.KEY),null);
});
test('blocked or corrupt storage is safe, and a retained document can use memory',() => {
  for (const store of [{getItem(){throw Error();},setItem(){throw Error();},removeItem(){throw Error();}},
    {getItem(){return '{bad';},setItem(){},removeItem(){}}]) {
    const h = harness({store});h.hidden();h.advance(120000);h.visible();h.flush();assert.deepEqual(h.navigations,['/live-trace/1']);
  }
});
test('repeated hidden events retain original absence time and hidden focus cannot navigate',() => {
  const h = harness();h.hidden();h.advance(60000);h.hidden();h.advance(60000);h.win.emit('focus');h.flush();assert.deepEqual(h.navigations,[]);
  h.visible();h.flush();assert.deepEqual(h.navigations,['/live-trace/1']);
});
