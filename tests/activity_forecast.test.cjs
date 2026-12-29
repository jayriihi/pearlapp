const {test} = require('node:test');
const assert = require('node:assert/strict');
const {mount, series, hasData, forecastTime, tickIndices} = require('../app/static/activity-forecast.js');

function harness({preference, extended, storageBlocked=false, analyticsThrows=false}={}) {
  function element(dataset={}) {
    const handlers={};
    return {dataset,hidden:true,textContent:'',attributes:{},disabled:false,
      classList:{toggle(){}},setAttribute(k,v){this.attributes[k]=v;},
      addEventListener(k,fn){handlers[k]=fn;},click(){handlers.click?.();}};
  }
  const ids=Object.fromEntries(['forecast-status','forecast-heading','forecast-subtitle','forecast-unit','dewPointChart'].map(id=>[id,element()]));
  ids.dewPointChart.parentElement=element();
  ids.dewPointChart.contains=target=>target===ids.dewPointChart;
  const periods=['48h','7d'].map(duration=>element({duration}));
  const metrics=['dew','temp','humidity'].map(metric=>element({metric}));
  const events=[],writes=[],timers=new Map(); let now=0,nextTimer=0,constructions=0,storageReads=0;
  function advance(ms){now+=ms;for(const [id,timer] of timers){if(timer.at<=now){timers.delete(id);timer.fn();}}}
  const win={setTimeout(fn,ms){const id=++nextTimer;timers.set(id,{fn,at:now+ms});return id;},clearTimeout(id){timers.delete(id);},
    localStorage:{getItem(){storageReads++;if(storageBlocked)throw Error();return preference;},setItem(k,v){if(storageBlocked)throw Error();writes.push([k,v]);}},
    gtag(...args){if(analyticsThrows)throw Error();events.push(args);},fetch(){throw Error('Unexpected network request');}};
  const listeners={};
  const doc={getElementById:id=>ids[id],querySelectorAll:selector=>selector==='[data-duration]'?periods:metrics,addEventListener(k,fn){listeners[k]=fn;}};
  class Chart {constructor(canvas,settings){constructions++;this.canvas=canvas;this.data=settings.data;this.options=settings.options;this.plugins=settings.plugins;this.updates=[];
    let active=[];this.tooltip={setActiveElements(points){active=points;},getActiveElements:()=>active};}setActiveElements(points){this.active=points;}update(mode){this.updates.push(mode);}}
  const week=extended??Array.from({length:56},(_,i)=>({timestamp:1796169600+i*10800,dew_point:60+i/10,humidity:70+i/10,temp:72+i/10}));
  const hourly=Array.from({length:48},(_,i)=>({timestamp:1796126400+i*3600,time:`2026-12-01 ${String(i%24).padStart(2,'0')}:00`,dew_point:62,temp:72,humidity:70}));
  const chart=mount(win,doc,Chart,{hourly,extended:week,comfortBands:[{minimum:-999,maximum:null,color:'#fff',description:'Comfortable'}]});
  return {chart,periods,metrics,ids,events,writes,listeners,timers,advance,constructions:()=>constructions,storageReads:()=>storageReads};
}

test('touch release dismisses tooltip and highlight after two seconds in all six views without rebuilding',()=>{
 const h=harness(), point={datasetIndex:0,index:2};
 for(const duration of h.periods){duration.click();for(const metric of h.metrics){metric.click();
  const event={pointerType:'touch',pointerId:1,target:h.chart.canvas};
  h.listeners.pointerdown(event);h.chart.setActiveElements([point]);h.chart.tooltip.setActiveElements([point]);
  h.advance(3000);assert.equal(h.chart.tooltip.getActiveElements().length,1);assert.equal(h.timers.size,0);
  h.listeners.pointerup(event);h.advance(1999);assert.equal(h.chart.tooltip.getActiveElements().length,1);
  const updates=h.chart.updates.length;h.advance(1);
  assert.deepEqual(h.chart.tooltip.getActiveElements(),[]);assert.deepEqual(h.chart.active,[]);
  assert.equal(h.chart.updates.length,updates+1);assert.equal(h.chart.updates.at(-1),'none');assert.equal(h.constructions(),1);
 }}
});

test('touching again cancels dismissal, release restarts it, and outside taps dismiss immediately',()=>{
 const h=harness(),event={pointerType:'touch',pointerId:1,target:h.chart.canvas},point={datasetIndex:0,index:2};
 h.listeners.pointerdown(event);h.chart.tooltip.setActiveElements([point]);h.listeners.pointerup(event);h.advance(1500);
 h.listeners.pointerdown(event);h.advance(3000);assert.equal(h.chart.tooltip.getActiveElements().length,1);
 h.listeners.pointerup(event);h.advance(1999);assert.equal(h.chart.tooltip.getActiveElements().length,1);
 h.listeners.pointerdown({pointerType:'touch',pointerId:2,target:h.ids['forecast-heading']});
 assert.equal(h.chart.tooltip.getActiveElements().length,0);assert.equal(h.timers.size,0);
});

test('mouse hover has no dismissal timer; multiple touches wait for the final release and view changes cancel timers',()=>{
 const h=harness(),event={pointerType:'mouse',pointerId:1,target:h.chart.canvas},point={datasetIndex:0,index:2};
 h.listeners.pointerdown(event);h.chart.tooltip.setActiveElements([point]);h.listeners.pointerup(event);h.advance(5000);
 assert.equal(h.chart.tooltip.getActiveElements().length,1);assert.equal(h.timers.size,0);
 h.listeners.pointerdown({...event,pointerType:'touch',pointerId:2});h.listeners.pointerdown({...event,pointerType:'touch',pointerId:3});
 h.listeners.pointerup({pointerId:2});assert.equal(h.timers.size,0);
 h.listeners.pointercancel({pointerId:3});assert.equal(h.timers.size,1);
 h.metrics[1].click();assert.equal(h.timers.size,0);assert.equal(h.chart.tooltip.getActiveElements().length,0);
});

test('new visitors default to 48 hourly samples, with the original dimensions/styles/scales',()=>{
 const h=harness();assert.equal(h.chart.$duration,'48h');assert.equal(h.chart.data.datasets[0].data.length,48);
 assert.deepEqual([h.chart.options.scales.y.min,h.chart.options.scales.y.max],[45,85]);
 assert.equal(h.ids['forecast-heading'].textContent,'48-hour forecast');assert.equal(h.ids['forecast-subtitle'].textContent,'Hourly conditions');
 assert.deepEqual(h.events,[]);assert.deepEqual(h.writes,[]);
});
test('all six combinations are monotone curves without markers, labels, bars or generated values',()=>{
 const h=harness();
 for(const button of h.periods){button.click();for(const metric of h.metrics){metric.click();const ds=h.chart.data.datasets[0];
  assert.equal(ds.type,'line');assert.equal(ds.cubicInterpolationMode,'monotone');assert.equal(ds.tension,.28);
  assert.deepEqual([ds.borderWidth,ds.pointRadius,ds.pointHoverRadius,ds.pointHitRadius],[2.5,0,4,12]);assert.equal(ds.spanGaps,false);
  assert.equal(ds.data.length,h.chart.$duration==='7d'?56:48);assert.equal(typeof ds.data[0],'number');
  assert.deepEqual(h.chart.plugins.map(p=>p.id),['comfortBands']);
 }}
});
test('duration changes preserve metric and track only deliberate changes once',()=>{
 const h=harness();h.metrics[2].click();h.periods[1].click();h.periods[1].click();
 assert.equal(h.chart.$metric,'humidity');assert.equal(h.chart.data.datasets[0].data.length,56);
 assert.equal(h.ids['forecast-heading'].textContent,'7-day forecast');
 assert.equal(h.ids['forecast-subtitle'].textContent,'Three-hourly conditions');
 assert.deepEqual(h.events,[['event','forecast_metric_select',{metric:'humidity',forecast_duration:'48h',navigation_source:'user'}],['event','forecast_duration_select',{forecast_duration:'7d',metric:'humidity'}]]);
 assert.deepEqual(h.writes,[]);h.periods[0].click();assert.equal(h.chart.$metric,'humidity');assert.equal(h.events.length,3);
});
test('reselecting the Activity metric retains tooltip dismissal without another selection event',()=>{
 const h=harness();h.chart.tooltip.setActiveElements([{datasetIndex:0,index:2}]);
 h.metrics[0].click();assert.equal(h.chart.tooltip.getActiveElements().length,0);assert.deepEqual(h.events,[]);
});
test('every new page defaults to 48 hours even with legacy stored preferences or blocked storage',()=>{
 for(const options of [{preference:'7d'},{preference:'bad'},{storageBlocked:true}]){
  const h=harness(options);assert.equal(h.chart.$duration,'48h');assert.deepEqual(h.events,[]);assert.deepEqual(h.writes,[]);assert.equal(h.storageReads(),0);
 }
 const h=harness({storageBlocked:true,analyticsThrows:true});assert.doesNotThrow(()=>h.periods[1].click());assert.equal(h.chart.$duration,'7d');
});
test('metric changes retain duration in the existing page without storage or lifecycle reload handlers',()=>{
 const h=harness();h.periods[1].click();
 for(const metric of h.metrics){metric.click();assert.equal(h.chart.$duration,'7d');}
 assert.equal(h.listeners.pageshow,undefined);assert.equal(h.listeners.visibilitychange,undefined);
 assert.equal(h.storageReads(),0);assert.deepEqual(h.writes,[]);assert.equal(h.constructions(),1);
 assert.equal(harness({preference:'7d'}).chart.$duration,'48h');
});
test('unavailable extended data retains 48-hour default without storage or automatic events',()=>{
 const empty=Array.from({length:56},(_,i)=>({timestamp:1796169600+i*10800,dew_point:null,humidity:null,temp:null}));
 const h=harness({preference:'7d',extended:empty});assert.equal(h.chart.$duration,'48h');assert.equal(h.periods[1].disabled,true);
 assert.match(h.ids['forecast-status'].textContent,/temporarily unavailable/);h.metrics[1].click();h.periods[1].click();
 assert.equal(h.chart.$metric,'temp');assert.equal(h.chart.$duration,'48h');assert.deepEqual(h.events,[['event','forecast_metric_select',{metric:'temp',forecast_duration:'48h',navigation_source:'user'}]]);assert.deepEqual(h.writes,[]);
});
test('partial metric data leaves gaps and accurate missing-value messages',()=>{
 const points=[{timestamp:1796169600,dew_point:63.27,temp:null,humidity:80},{timestamp:1796180400,dew_point:null,temp:null,humidity:82}];
 assert.deepEqual(series(points,'dew'),[63.27,null]);assert.equal(hasData(points),true);
 const h=harness({extended:points});h.periods[1].click();h.metrics[1].click();
 assert.deepEqual(h.chart.data.datasets[0].data,[null,null]);assert.match(h.ids['forecast-status'].textContent,/0 of 2 three-hourly values/);
});
test('tooltips contain supplied raw values and exact Bermuda dates and times',()=>{
 const h=harness();h.periods[1].click();
 const tooltip=h.chart.options.plugins.tooltip.callbacks;
 assert.equal(tooltip.label({raw:63.27}),'Dew Point: 63.27°F');
 assert.match(tooltip.title([{dataIndex:0}]),/Dec 1, 2026/);assert.match(tooltip.title([{dataIndex:0}]),/8:00 PM/);
 h.metrics[2].click();assert.equal(tooltip.label({raw:75.4}),'Humidity: 75.4%');
});
test('Bermuda labels handle DST and viewer timezone independently, including repeated hours',()=>{
 for(const host of ['UTC','Europe/London','Asia/Tokyo','America/Los_Angeles']){
  const prior=process.env.TZ;process.env.TZ=host;
  try{
   const first=forecastTime({timestamp:Date.parse('2026-11-01T04:00:00Z')/1000});
   const second=forecastTime({timestamp:Date.parse('2026-11-01T05:00:00Z')/1000});
   assert.match(first.tooltip,/1:00 AM/);assert.match(second.tooltip,/1:00 AM/);assert.notEqual(first.tooltip,second.tooltip);
   const spring=forecastTime({timestamp:Date.parse('2027-03-14T06:00:00Z')/1000});assert.equal(spring.hourNumber,3);
  }finally{if(prior===undefined)delete process.env.TZ;else process.env.TZ=prior;}
 }
});
test('initial hourly labels and weekly day/date labels never collide at supported widths',()=>{
 for(const start of ['2026-12-01T23:00:00Z','2026-12-02T03:00:00Z','2027-03-14T05:00:00Z']){
  for(const weekly of [false,true]){
   const times=Array.from({length:weekly?56:48},(_,i)=>forecastTime({timestamp:Date.parse(start)/1000+i*(weekly?10800:3600)}));
   for(const width of [226,264,700,980]){
    const indices=tickIndices(times,width,weekly);assert.ok(indices.length>1);
    for(let i=1;i<indices.length;i++)assert.ok((indices[i]-indices[i-1])*(width-70)/(times.length-1)>=(weekly?35:52));
   }
  }
 }
});

test('stationary first native tap dismisses after release without pointer events in all six views',()=>{
 for(let duration=0;duration<2;duration++)for(let metric=0;metric<3;metric++){
  const h=harness();h.periods[duration].click();h.metrics[metric].click();
  const touch={identifier:0},point={datasetIndex:0,index:2},event={target:h.chart.canvas,changedTouches:[touch]};
  h.listeners.touchstart(event);h.chart.setActiveElements([point]);h.chart.tooltip.setActiveElements([point]);
  h.advance(3000);assert.equal(h.chart.tooltip.getActiveElements().length,1);assert.equal(h.timers.size,0);
  // No touchmove, pointerdown or pointerup occurs in this sequence.
  h.listeners.touchend(event);assert.equal(h.timers.size,1);h.advance(1999);
  assert.equal(h.chart.tooltip.getActiveElements().length,1);h.advance(1);
  assert.deepEqual(h.chart.tooltip.getActiveElements(),[]);assert.deepEqual(h.chart.active,[]);
  assert.equal(h.constructions(),1);
 }
});
test('native and pointer release streams schedule one timer; compatibility mouse events cannot cancel it',()=>{
 const h=harness(),point={datasetIndex:0,index:2};
 const pointer={target:h.chart.canvas,pointerType:'touch',pointerId:7};
 const touch={target:h.chart.canvas,changedTouches:[{identifier:0}]};
 h.listeners.pointerdown(pointer);h.listeners.touchstart(touch);h.chart.tooltip.setActiveElements([point]);
 h.listeners.pointerup(pointer);assert.equal(h.timers.size,0);h.listeners.touchend(touch);assert.equal(h.timers.size,1);
 h.listeners.pointerdown({...pointer,pointerType:'mouse',pointerId:1});h.listeners.pointerup({pointerId:1});
 h.advance(2000);assert.deepEqual(h.chart.tooltip.getActiveElements(),[]);
 // A following pointer-only gesture still has its original fallback support.
 h.listeners.pointerdown(pointer);h.chart.tooltip.setActiveElements([point]);h.listeners.pointerup(pointer);
 h.advance(2000);assert.deepEqual(h.chart.tooltip.getActiveElements(),[]);
});
test('native retouch cancels dismissal, multi-touch waits for the last release, outside touch dismisses immediately',()=>{
 const h=harness(),point={datasetIndex:0,index:2};
 const event=ids=>({target:h.chart.canvas,changedTouches:ids.map(identifier=>({identifier}))});
 h.listeners.touchstart(event([1]));h.chart.tooltip.setActiveElements([point]);h.listeners.touchend(event([1]));h.advance(1500);
 h.listeners.touchstart(event([2,3]));h.advance(3000);assert.equal(h.chart.tooltip.getActiveElements().length,1);
 h.listeners.touchend(event([2]));assert.equal(h.timers.size,0);h.listeners.touchcancel(event([3]));assert.equal(h.timers.size,1);
 h.listeners.touchstart({target:h.ids['forecast-heading'],changedTouches:[{identifier:4}]});
 assert.equal(h.timers.size,0);assert.deepEqual(h.chart.tooltip.getActiveElements(),[]);
});

test('axis limits follow the forecast extrema, including the four design examples', () => {
  const {axisBounds} = require('../app/static/activity-forecast.js');
  for (const [metric, values, min, max, stepSize] of [
    ['temp', [69.6, 71.5], 65, 75, 1],
    ['temp', [59.6, 71.5], 58, 74, 2],
    ['humidity', [77, 90], 60, 100, 10],
    ['humidity', [51, 90], 50, 100, 10],
    ['humidity', [0], 0, 40, 10],
    ['humidity', [100, 100], 60, 100, 10],
    ['humidity', [17, 30, 45], 10, 50, 10],
    ['humidity', [0, 100], 0, 100, 10],
    ['temp', [70, 70], 65, 75, 1],
    ['temp', [0], -5, 5, 1],
    ['temp', [40, 85], 30, 90, 10],
    ['dew', [50, 72], 45, 85, 5]
  ]) {
    assert.deepEqual(axisBounds([...values, null, NaN, Infinity, '12'], metric), {min, max, stepSize});
  }
  assert.equal(axisBounds([null, NaN, Infinity], 'temp'), null);
  assert.equal(axisBounds([-1, 101, null], 'humidity'), null);
  assert.deepEqual(series([{humidity: 0}, {humidity: -1}, {humidity: 101}], 'humidity'), [0, null, null]);
});

test('changing period and metric replaces both axis limits and units, including missing values', () => {
  const h = harness({extended: [
    {timestamp: 1796169600, temp: 59.6, humidity: 51},
    {timestamp: 1796180400, temp: null, humidity: 101},
    {timestamp: 1796191200, temp: 71.5, humidity: 90}
  ]});
  const y = h.chart.options.scales.y;
  const check = (min, max, unit) => {
    assert.deepEqual([y.min, y.max], [min, max]);
    assert.equal(h.ids['forecast-unit'].textContent, unit);
  };
  h.periods[1].click();
  assert.equal(h.ids.dewPointChart.parentElement.hidden, true);
  h.metrics[1].click();
  check(58, 74, '°F');
  assert.equal(h.ids.dewPointChart.parentElement.hidden, false);
  h.metrics[2].click();
  check(50, 100, '%');
  assert.deepEqual(h.chart.data.datasets[0].data, [51, null, 90]);
  h.periods[0].click();
  check(50, 90, '%');
  h.metrics[0].click();
  check(45, 85, '°F');
});
