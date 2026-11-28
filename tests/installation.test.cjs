const { test } = require('node:test');
const assert = require('node:assert/strict');
const { createInstallation, mobilePlatform, createIntentStore } = require('../app/static/install/install.js');
function memoryStorage() {
 const data=new Map();return {getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k),data};
}
function harness({url='https://pearl.test/winds/1',standalone=false,ua='iPhone Safari',touch=0,platform='',gtag,storage=memoryStorage(),navigation='navigate',now=1795870800000,app='pearl',urls}={}) {
  const events=[];
  function emitter(extra={}) {
    const handlers={};
    return {...extra,addEventListener(n,fn){(handlers[n] ||= []).push(fn);},
      emit(n,e={}){return Promise.all((handlers[n]||[]).map(fn=>fn(e)));}};
  }
  function element(extra={}) {
    return emitter({hidden:true,textContent:'',value:'',dataset:{},attributes:{},open:false,
      remove(){this.removed=true;},setAttribute(n,v){this.attributes[n]=v;},getAttribute(n){return n==='src'?this.src:this.attributes[n];},showModal(){this.open=true;},
      close(){this.open=false;this.emit('close');},focus(options){this.focused=true;this.focusOptions=options;},...extra});
  }
  const ids={};for(const id of ['install-dialog','install-handoff','install-details','install-target','install-target-icon','install-content','install-selection','install-ios','install-android','install-reassurance','install-message','install-help','install-help-text','install-back','install-close'])ids[id]=element();
  const choices=['pearl','golf'].map(a=>element({dataset:{installApp:a}}));
  const icons=['/pearl.png','/golf.png'].map(src=>element({dataset:{installIcon:src}}));
  for(const icon of icons){let src;Object.defineProperty(icon,'src',{get:()=>src,set:v=>{src=v;icon.assignments=(icon.assignments||0)+1;}});}
  const menu=element(),entry=element(),media=emitter({matches:standalone});
  const win=emitter({navigator:{userAgent:ua,maxTouchPoints:touch,platform},location:{href:url},
    Date:{now:()=>now},sessionStorage:storage,performance:{getEntriesByType:()=>[{type:navigation}]},
    matchMedia:()=>media,history:{state:{existing:1},replaceState(state,unused,path){win.replaced={state,path};}},
    gtag:gtag||((...a)=>events.push(a))});
  const doc={activeElement:menu,getElementById:id=>ids[id],querySelectorAll:q=>({
    '[data-install-entry]':[entry],'[data-install-icon]':icons,'[data-install-open]':[menu],'[data-install-app]':choices,
  }[q]||[])};
  const api=createInstallation(win,doc,{app,apps:{pearl:{name:'Pearl Live Winds',url:urls?.pearl||'/winds/1',icon:'/pearl.png'},golf:{name:'Bermuda Golf',url:urls?.golf||'https://golf.test/golf-map/mid-ocean',icon:'/golf.png'}}});
  return {win,ids,choices,icons,menu,entry,api,events,storage};
}
const names=h=>h.events.map(e=>e[1]);
test('app selection is replaced by the visual guide and dismissal restores focus',async()=>{
 const h=harness();assert.equal(h.entry.hidden,false);assert.equal(h.ids['install-dialog'].open,false);
 await h.menu.emit('click');assert.equal(h.ids['install-dialog'].open,true);
 await h.choices[0].emit('click');assert.deepEqual(names(h),['install_menu_open','install_app_select','install_instructions_view']);
 assert.equal(h.ids['install-selection'].hidden,true);assert.equal(h.ids['install-details'].hidden,false);
 assert.equal(h.ids['install-ios'].hidden,false);assert.equal(h.ids['install-android'].hidden,true);
 assert.equal(h.ids['install-target-icon'].src,'/pearl.png');assert.equal(h.ids['install-help'].open,false);
 assert.equal(h.ids['install-target'].focused,true);assert.deepEqual(h.ids['install-target'].focusOptions,{preventScroll:true});
 await h.ids['install-close'].emit('click');assert.equal(h.ids['install-dialog'].open,false);assert.equal(h.menu.focused,true);
});
test('Android provides simple browser-menu guidance',async()=>{
 const h=harness({ua:'Android Chrome'});assert.equal(h.entry.hidden,false);h.api.open();await h.choices[0].emit('click');
 assert.equal(h.ids['install-android'].hidden,false);assert.equal(h.ids['install-ios'].hidden,true);assert.equal(h.ids['install-reassurance'].hidden,false);
 assert.equal(h.events.find(e=>e[1]==='install_instructions_view')[2].instruction_type,'android');
});
test('standalone keeps visual instructions accessible and retains other-app handoff',async()=>{
 const h=harness({standalone:true});h.api.open();await h.choices[0].emit('click');
 assert.equal(h.ids['install-message'].hidden,true);
 assert.match(h.ids['install-help-text'].textContent,/compass icon at the bottom right/);
 assert.equal(h.ids['install-ios'].hidden,false);assert.equal(h.ids['install-help'].hidden,false);
 assert.equal(h.events.find(e=>e[1]==='install_instructions_view')[2].instruction_type,'ios');
 await h.choices[1].emit('click');assert.equal(h.ids['install-handoff'].hidden,false);assert.match(h.ids['install-handoff'].href,/golf.test.*install=1/);
 assert.doesNotMatch(h.ids['install-message'].textContent,/already installed/);
 await h.ids['install-handoff'].emit('click');assert.equal(names(h).at(-1),'install_handoff');
 assert.deepEqual(new Set(names(h)),new Set(['install_menu_open','install_app_select','install_instructions_view','install_handoff']));
});
test('handoff removes only the temporary flag without changing history state',()=>{
 const h=harness({url:'https://pearl.test/winds/1?hole=5&install=1#details'});
 assert.deepEqual(h.win.replaced,{state:{existing:1},path:'/winds/1?hole=5#details'});
 assert.equal(h.ids['install-dialog'].open,true);assert.equal(h.ids['install-details'].hidden,false);
 assert.deepEqual(names(h),['install_instructions_view']);assert.equal(h.ids['install-ios'].hidden,false);assert.equal(h.ids['install-selection'].hidden,true);
});
test('desktop removes the menu and dialog even with a handoff flag or narrow window',async()=>{
 for(const ua of ['Macintosh Safari','Windows Chrome','Linux Firefox']){
  const h=harness({ua,touch:ua.startsWith('Windows')?10:0,url:'https://pearl.test/winds/1?install=1&range=3#chart'});
  assert.equal(h.entry.removed,true);assert.equal(h.ids['install-dialog'].removed,true);
  assert.deepEqual(h.win.replaced,{state:{existing:1},path:'/winds/1?range=3#chart'});
  for(const width of [1440,320,1024]){h.win.innerWidth=width;await h.win.emit('resize');h.api.open();assert.equal(h.ids['install-dialog'].open,false);}
  assert.deepEqual(names(h),[]);
 }
});
test('Back returns to app choices without reopening the menu or changing history',async()=>{
 const h=harness();h.api.open(h.menu);await h.choices[1].emit('click');
 h.ids['install-content'].scrollTop=100;h.ids['install-help'].open=true;
 await h.ids['install-back'].emit('click');
 assert.equal(h.ids['install-selection'].hidden,false);assert.equal(h.ids['install-details'].hidden,true);
 assert.equal(h.ids['install-help'].open,false);assert.equal(h.ids['install-content'].scrollTop,0);
 assert.equal(h.choices[1].focused,true);assert.deepEqual(h.choices[1].focusOptions,{preventScroll:true});
 assert.deepEqual(names(h),['install_menu_open','install_app_select','install_instructions_view']);assert.equal(h.win.replaced,undefined);
});
test('blocked analytics does not block choices, Back, handoff or dismissal',async()=>{
 const h=harness({gtag(){throw Error('blocked');}});h.api.open(h.menu);await h.choices[0].emit('click');
 await h.ids['install-back'].emit('click');await h.choices[1].emit('click');
 assert.equal(h.ids['install-handoff'].hidden,false);await h.ids['install-close'].emit('click');assert.equal(h.ids['install-dialog'].open,false);
});
test('device detection supports desktop-style iPadOS, iPhone and Android tablets without using screen width',()=>{
 const detect=(userAgent,maxTouchPoints=0,platform='')=>mobilePlatform({navigator:{userAgent,maxTouchPoints,platform},innerWidth:320});
 assert.equal(detect('Macintosh Safari',5,'MacIntel'),'ios');
 assert.equal(detect('iPhone CriOS'),'ios');assert.equal(detect('iPad Safari'),'ios');
 assert.equal(detect('Android Chrome'),'android');
 assert.equal(detect('Macintosh Safari',0,'MacIntel'),null);
 assert.equal(detect('Windows Chrome',10,'Win32'),null);assert.equal(detect('Linux Firefox'),null);
});
test('a fast mobile menu tap waits for the navbar opening transition before hiding it',()=>{
 const h=harness();let shown,hidden=0;
 h.ids.mainNav={classList:{contains:c=>c==='collapsing'},addEventListener(n,fn){assert.equal(n,'shown.bs.collapse');shown=fn;}};
 h.win.bootstrap={Collapse:{getOrCreateInstance(){return {hide(){hidden++;}};}}};
 h.api.open(h.menu);assert.equal(hidden,0);assert.equal(h.ids['install-dialog'].open,true);shown();assert.equal(hidden,1);
});

const intentKey='upwind-install-intent:v1:pearl';
test('instructions resume through repeated reloads without repeating analytics or extending expiry',async()=>{
 const storage=memoryStorage();const first=harness({url:'https://pearl.test/winds/1?install=1',storage});
 assert.equal(first.ids['install-dialog'].open,true);assert.deepEqual(names(first),['install_instructions_view']);
 const original=JSON.parse(storage.getItem(intentKey));
 for(let i=0;i<4;i++){
  const h=harness({storage,navigation:'reload',now:original.createdAt+i*1000});
  assert.equal(h.ids['install-dialog'].open,true);assert.equal(h.ids['install-ios'].hidden,false);
  assert.deepEqual(names(h),[]);assert.equal(JSON.parse(storage.getItem(intentKey)).expiresAt,original.expiresAt);
 }
});
test('Back, Close, cancel and handoff clear retained intent immediately',async()=>{
 for(const action of ['back','close','cancel','handoff']){
  const storage=memoryStorage(),h=harness({storage});h.api.open();await h.choices[0].emit('click');
  assert.ok(storage.getItem(intentKey));
  if(action==='cancel')await h.ids['install-dialog'].emit('cancel');
  else await h.ids['install-'+action].emit('click');
  assert.equal(storage.getItem(intentKey),null,action);
  const next=harness({storage,navigation:'reload'});assert.equal(next.ids['install-dialog'].open,false,action);
 }
});
test('normal visits and restored history do not reopen a previous guide',async()=>{
 const storage=memoryStorage(),h=harness({storage});h.api.open();await h.choices[0].emit('click');
 const visit=harness({storage});assert.equal(visit.ids['install-dialog'].open,false);assert.equal(storage.getItem(intentKey),null);
 h.api.open();await h.choices[0].emit('click');await h.win.emit('pageshow',{persisted:true});
 assert.equal(h.ids['install-dialog'].open,false);assert.equal(storage.getItem(intentKey),null);
});
test('retention is scoped to app/route and expires; malformed or unavailable storage is safe',async()=>{
 const storage=memoryStorage(),first=harness({storage});first.api.open();await first.choices[0].emit('click');
 const record=storage.getItem(intentKey),item=JSON.parse(record);
 for(const override of [{url:'https://pearl.test/winds/3'},{now:item.expiresAt},{navigation:'back_forward'}]){
  storage.setItem(intentKey,record);const h=harness({storage,navigation:'reload',...override});
  assert.equal(h.ids['install-dialog'].open,false);assert.equal(storage.getItem(intentKey),null);
 }
 for(const raw of ['broken','null',JSON.stringify({...item,target:'__proto__'}),JSON.stringify({...item,expiresAt:Infinity})]){
  storage.setItem(intentKey,raw);assert.equal(harness({storage,navigation:'reload'}).ids['install-dialog'].open,false);
 }
 storage.setItem(intentKey,record);
 const w={Date:{now:()=>item.createdAt},sessionStorage:storage,performance:{getEntriesByType:()=>[{type:'reload'}]}};
 assert.equal(createIntentStore(w,'golf','/winds/1',{pearl:{},golf:{}}).take(true),null);
 assert.equal(storage.getItem(intentKey),record);
 const blocked={getItem(){throw Error();},setItem(){throw Error();},removeItem(){throw Error();}};
 const h=harness({storage:blocked,url:'https://pearl.test/winds/1?install=1'});assert.equal(h.ids['install-dialog'].open,true);
 await h.ids['install-close'].emit('click');assert.equal(h.ids['install-dialog'].open,false);
});
test('icons have no source until the dialog opens and are assigned only once per document',async()=>{
 const h=harness();assert.ok(h.icons.every(i=>i.src===undefined));h.api.open();
 assert.deepEqual(h.icons.map(i=>i.src),['/pearl.png','/golf.png']);await h.ids['install-close'].emit('click');h.api.open();
 assert.ok(h.icons.every(i=>i.assignments===1));
});

test('changing display context retains the guide without duplicate instruction analytics',async()=>{
 const h=harness();h.api.open();await h.choices[0].emit('click');
 const expiry=JSON.parse(h.storage.getItem(intentKey)).expiresAt;
 h.win.navigator.standalone=true;
 await h.win.matchMedia().emit('change');
 assert.equal(h.ids['install-ios'].hidden,false);
 assert.equal(h.ids['install-message'].hidden,true);
 assert.match(h.ids['install-help-text'].textContent,/compass icon at the bottom right/);
 assert.equal(names(h).filter(n=>n==='install_instructions_view').length,1);
 assert.equal(JSON.parse(h.storage.getItem(intentKey)).expiresAt,expiry);
 const next=harness({standalone:true,storage:h.storage,navigation:'reload'});
 assert.equal(next.ids['install-ios'].hidden,false);assert.deepEqual(names(next),[]);
});

test('both directions retain guides for every source/destination context on local and production URLs',async()=>{
 for(const urls of [
  {pearl:'http://localhost:5001/winds/1',golf:'http://localhost:5002/golf-map/mid-ocean'},
  {pearl:'https://pearl.upwindsports.com/winds/1',golf:'https://golf.upwindsports.com/golf-map/mid-ocean'}]){
  for(const app of ['pearl','golf'])for(const sourceStandalone of [false,true])for(const destinationStandalone of [false,true]){
   const other=app==='pearl'?'golf':'pearl';
   for(const ua of ['iPhone Safari','Android Chrome']){
    const source=harness({app,urls,url:urls[app],standalone:sourceStandalone,ua});
    source.api.open();await source.choices[other==='pearl'?0:1].emit('click');
    assert.equal(source.ids['install-handoff'].hidden,false);
    const link=new URL(source.ids['install-handoff'].href);
    assert.equal(link.origin,new URL(urls[other]).origin);assert.equal(link.searchParams.get('install'),'1');
    await source.ids['install-handoff'].emit('click');
    const destination=harness({app:other,urls,url:link.href,standalone:destinationStandalone,ua});
    const guide=ua.startsWith('iPhone')?'ios':'android';
    assert.equal(destination.ids['install-dialog'].open,true);
    assert.equal(destination.ids['install-'+guide].hidden,false);
    assert.doesNotMatch(destination.ids['install-message'].textContent,/already (using|installed)/i);
    assert.deepEqual(names(destination),['install_instructions_view']);
    assert.equal(destination.events[0][2].instruction_type,guide);
    assert.equal(destination.events[0][2].install_method,'browser_instructions');
   }
  }
 }
});
