const {test} = require('node:test');
const assert = require('node:assert/strict');
const analytics = require('../app/templates/_analytics.js');

function harness({app='pearl', values=new Map(), cookies=new Map(), blocked=false, cookieBlocked=false, path='/wind-map'}={}) {
  const config={key:`upwind:analytics:excluded:${app}:v1`,cookie:`upwind_analytics_excluded_${app}`,url:'/analytics-preferences'};
  const listeners={},documentListeners={},scripts=[],navigations=[];
  const elements=Object.fromEntries(['analytics-status','analytics-toggle','analytics-save-error'].map(id=>[id,{hidden:true,disabled:true,textContent:'',addEventListener(name,fn){this[name]=fn;}}]));
  const doc={head:{appendChild(script){scripts.push(script);}},createElement:()=>({}),getElementById:id=>elements[id],addEventListener:(name,fn)=>{documentListeners[name]=fn;}};
  Object.defineProperty(doc,'cookie',{get(){if(cookieBlocked)throw Error('blocked');return [...cookies].map(([k,v])=>`${k}=${v}`).join('; ');},set(text){if(cookieBlocked)return;const [pair]=text.split(';'),[name,value]=pair.split('=');if(text.includes('Max-Age=0;'))cookies.delete(name);else cookies.set(name,value);}});
  const location=new URL('https://example.test'+path+'?hole=5#map');location.assign=url=>navigations.push(url);
  const win={location,localStorage:{getItem(key){if(blocked)throw Error('blocked');return values.get(key)??null;},setItem(key,value){if(blocked)throw Error('blocked');values.set(key,value);},removeItem(key){if(blocked)throw Error('blocked');values.delete(key);}},addEventListener:(name,fn)=>{listeners[name]=fn;}};
  return {config,doc,win,values,cookies,listeners,documentListeners,scripts,navigations,elements,boot:()=>analytics.boot(win,doc,config)};
}

for(const app of ['pearl','golf']) {
  test(`${app}: normal visitors initialize once with the unchanged measurement ID and custom events`,()=>{
    const h=harness({app});h.boot();h.boot();h.listeners.pageshow();h.listeners.focus();
    assert.equal(h.scripts.length,1);assert.equal(h.scripts[0].async,true);
    assert.equal(h.scripts[0].src,'https://www.googletagmanager.com/gtag/js?id=G-BTFXTC61KN');
    assert.equal(h.win[analytics.DISABLE],false);
    assert.deepEqual(Array.from(h.win.dataLayer[1]),['config','G-BTFXTC61KN']);
    h.win.gtag('event','hole_select',{hole_number:5});assert.equal(h.win.dataLayer.length,3);
    assert.equal(h.values.size,0);assert.equal(h.cookies.size,0);
  });
  test(`${app}: excluded local storage prevents all initialization and drops custom events`,()=>{
    const h=harness({app});h.values.set(h.config.key,'1');h.boot();h.win.gtag('event','install_menu_open');
    assert.equal(h.win[analytics.DISABLE],true);assert.equal(h.scripts.length,0);assert.deepEqual(h.win.dataLayer,[]);
    h.listeners.pageshow();h.listeners.focus();assert.equal(h.scripts.length,0);
  });
  test(`${app}: cookie fallback excludes when local storage is blocked`,()=>{
    const h=harness({app,blocked:true});assert.equal(analytics.save(h.win,h.doc,h.config,true).saved,true);
    h.boot();assert.equal(h.scripts.length,0);assert.equal(h.cookies.get(h.config.cookie),'1');
  });
  test(`${app}: storage changes and history restoration protect already loaded documents`,()=>{
    const h=harness({app});h.boot();h.values.set(h.config.key,'1');h.listeners.pageshow();
    h.win.gtag('event','install_app_select');assert.equal(h.win.dataLayer.length,2);assert.equal(h.win[analytics.DISABLE],true);
    h.values.delete(h.config.key);h.listeners.storage();h.win.gtag('event','hole_select');
    assert.equal(h.win[analytics.DISABLE],false);assert.equal(h.win.dataLayer.length,3);assert.equal(h.scripts.length,1);
  });
  test(`${app}: re-enabling a previously excluded document initializes once without replay`,()=>{
    const h=harness({app});h.values.set(h.config.key,'1');h.boot();h.win.gtag('event','discarded');
    h.values.delete(h.config.key);h.listeners.storage();h.listeners.pageshow();
    assert.equal(h.scripts.length,1);assert.equal(h.win.dataLayer.length,2);
  });
  test(`${app}: preferences page never initializes GA, even while re-enabling`,()=>{
    const h=harness({app,path:'/analytics-preferences'});analytics.preferences(h.win,h.doc,h.config);
    const button=h.elements['analytics-toggle'];assert.match(h.elements['analytics-status'].textContent,/enabled/);
    button.click();assert.match(h.elements['analytics-status'].textContent,/excluded/);
    assert.equal(h.elements['analytics-save-error'].hidden,true);
    button.click();assert.match(h.elements['analytics-status'].textContent,/enabled/);
    assert.equal(h.win[analytics.DISABLE],true);assert.equal(h.scripts.length,0);assert.equal(h.win.gtag,undefined);
    h.boot();assert.equal(h.scripts.length,0);assert.deepEqual(h.win.dataLayer,[]);
  });
}

test('blocked storage fails open for ordinary visitors but never falsely confirms a saved exclusion',()=>{
  const h=harness({blocked:true,cookieBlocked:true});h.boot();assert.equal(h.scripts.length,1);
  analytics.preferences(h.win,h.doc,h.config);h.elements['analytics-toggle'].click();
  assert.equal(h.elements['analytics-save-error'].hidden,false);assert.match(h.elements['analytics-save-error'].textContent,/not confirmed/);
});
test('app-specific cookie names avoid cross-port preference leakage',()=>{
  const cookies=new Map(),pearl=harness({cookies}),golf=harness({app:'golf',cookies});
  analytics.save(pearl.win,pearl.doc,pearl.config,true);assert.equal(analytics.excluded(golf.win,golf.doc,golf.config),false);
  golf.boot();assert.equal(golf.scripts.length,1);
});

test('cookie-only changes block the next custom event without any lifecycle notification',()=>{
  const h=harness({blocked:true});h.boot();h.cookies.set(h.config.cookie,'1');
  assert.equal(h.win.gtag('event','must_not_send'),false);
  assert.equal(h.win.dataLayer.length,2);assert.equal(h.win[analytics.DISABLE],true);
  h.cookies.delete(h.config.cookie);h.doc.hidden=false;h.documentListeners.visibilitychange();
  assert.equal(h.scripts.length,1);assert.equal(h.win.gtag('event','new_explicit_action'),true);
  assert.equal(h.win.dataLayer.length,3);
});

test('visible resume synchronizes exclusion before automatic Google listeners and never reinitializes',()=>{
  const h=harness({blocked:true});h.boot();h.cookies.set(h.config.cookie,'1');
  h.doc.hidden=false;h.documentListeners.visibilitychange();assert.equal(h.win[analytics.DISABLE],true);
  h.documentListeners.visibilitychange();assert.equal(h.scripts.length,1);assert.equal(h.win.dataLayer.length,2);
});

test('history navigation emits once per actual departure/restore, never on focus or duplicate pageshow',()=>{
  const h=harness();h.boot();h.listeners.pageshow({persisted:true});h.listeners.focus();
  assert.equal(h.win.dataLayer.length,2);
  h.listeners.pagehide();h.listeners.pageshow({persisted:true});h.listeners.pageshow({persisted:true});
  assert.equal(h.win.dataLayer.length,3);assert.deepEqual(Array.from(h.win.dataLayer[2]),['event','history_navigation',{navigation_source:'history_restore'}]);
  assert.equal(h.scripts.length,1);h.cookies.set(h.config.cookie,'1');h.listeners.pagehide();h.listeners.pageshow({persisted:true});assert.equal(h.win.dataLayer.length,3);
});

test('five deliberate heading taps open same-origin preferences with the exact return location',()=>{
  const h=harness();h.boot();const previous=Date.now;let now=10000;Date.now=()=>now;
  try {
    const event={target:{closest:selector=>selector==='#install-title'}};
    h.documentListeners.click(event);now+=2000;h.documentListeners.click(event);
    for(let i=0;i<3;i++){now+=150;h.documentListeners.click(event);}assert.equal(h.navigations.length,0);
    now+=150;h.documentListeners.click(event);assert.equal(h.navigations.length,1);
    const url=new URL(h.navigations[0]);assert.equal(url.origin,'https://example.test');assert.equal(url.pathname,'/analytics-preferences');assert.equal(url.searchParams.get('return_to'),'/wind-map?hole=5#map');
  } finally {Date.now=previous;}
});
test('desktop shortcut is explicit, ignores repeats and typing fields, and uses the same window',()=>{
  const h=harness();h.boot();const key={ctrlKey:true,altKey:true,shiftKey:true,code:'KeyA',target:{closest:()=>false},preventDefault(){this.prevented=true;}};
  h.documentListeners.keydown({...key,ctrlKey:false});h.documentListeners.keydown({...key,repeat:true});
  h.documentListeners.keydown({...key,target:{closest:()=>true}});assert.equal(h.navigations.length,0);
  h.documentListeners.keydown(key);assert.equal(key.prevented,true);assert.equal(h.navigations.length,1);
});
