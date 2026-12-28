const {test} = require('node:test');
const assert = require('node:assert/strict');
const trace = require('../app/static/live-trace/live-trace.js');
const boundary = Date.parse('2026-12-22T18:00:00Z') / 1000;
function config(hours=1) {
  const points = Array.from({length:hours * 12 + 1},(_,i) => ({timestamp:boundary - hours * 3600 + i * 300,speed:10 + i % 9,gust:21 + i % 8,direction:(350 + i * 3) % 360}));
  const native = [{timestamp:boundary,speed:16,gust:23,direction:350}, {timestamp:boundary + 3600,speed:20,gust:27,direction:10}];
  return {station:'pearl',hours,server_time:boundary + 120,forecast_minutes:hours * 15,modeled:false,
    observation:{observed_at:boundary,points,interval_seconds:300},
    forecast:hours === 1 ? {points:native,plot_points:[{...native[0],native:true},{timestamp:boundary + 900,speed:17,gust:24,direction:355,native:false}]} : null};
}
test('all chart windows anchor the observation timestamp and preserve 4:1 elapsed time',() => {
  for (const hours of [1,3,8]) {
    const range = trace.bounds(config(hours));
    assert.equal(range.boundary,boundary);
    assert.equal(range.boundary - range.min,hours * 3600);
    assert.equal(range.max - range.boundary,{1:900,3:2700,8:7200}[hours]);
    assert.equal((range.boundary - range.min) / (range.max - range.boundary),4);
  }
});
test('refresh snapshots reject wrong view identities, invalid timestamps and malformed readings',() => {
  const c=config();Object.assign(c.observation,{status:'live',message:'',current:c.observation.points.at(-1),mean:12,peak:24,minimum:10,mean_direction:22,trend:-1,coverage:12,expected:12});
  assert.equal(trace.validSnapshot(c,structuredClone(c)),true);
  for(const change of [n=>n.station='nmb',n=>n.hours=3,n=>n.resolution='off',n=>n.server_time=null,n=>n.observation.observed_at=boundary+1000,
    n=>n.observation.points[2].speed='20',n=>n.observation.points[3].timestamp=n.observation.points[2].timestamp,n=>n.observation.current.speed=null]){
    const next=structuredClone(c);change(next);assert.equal(trace.validSnapshot(c,next),false);
  }
});
test('forecast interpolation crosses north and never extrapolates',() => {
  const points = config().forecast.points;
  assert.deepEqual(trace.interpolate(points,boundary + 1800),{timestamp:boundary + 1800,speed:18,gust:25,direction:0,native:false});
  assert.equal(trace.interpolate(points,boundary).native,true);
  assert.equal(trace.interpolate(points,boundary - 1),null);
  assert.equal(trace.interpolate(points,boundary + 3601),null);
  points[1].direction = 170;
  assert.equal(trace.interpolate(points,boundary + 1800).direction,null);
});
test('missing fields do not become zero or fabricated directions',() => {
  const points = config().forecast.points;
  points[0].gust = null;points[1].direction = null;
  const p = trace.interpolate(points,boundary + 900);
  assert.equal(p.gust,null);assert.equal(p.direction,null);assert.equal(p.speed,17);
});
test('one zero-based scale contains every observed and forecast gust without clipping',() => {
  const c = config();c.forecast.plot_points[1].gust = 81;
  const chart = trace.chartOptions(c,{});
  assert.equal(chart.options.scales.y.min,0);
  assert.ok(chart.options.scales.y.max > 81);
  assert.equal(chart.options.scales.x.type,'linear');
});
test('observed lines use bounded standard cubic smoothing while preserving every timestamp, value and gap in all views',() => {
  for (const hours of [1,3,8]) {
    const c = config(hours);c.observation.points[3].speed = null;c.observation.points[3].gust = null;
    const original = structuredClone(c.observation.points), sets = trace.datasets(c);
    for (const [index,field] of [[0,'speed'],[1,'gust']]) {
      assert.equal(sets[index].tension,.4);assert.equal(sets[index].cubicInterpolationMode,'default');assert.equal(sets[index].spanGaps,false);
      assert.equal(sets[index].pointRadius,0);assert.ok(sets[index].pointHitRadius >= 10);assert.ok(sets[index].pointHoverRadius >= 4);
      assert.deepEqual(sets[index].data,original.map(point => ({x:point.timestamp,y:point[field]})));
    }
    assert.deepEqual(c.observation.points,original);
  }
});
test('only latest and selected observations receive wind markers, with no duplicates or data changes',() => {
  for (const hours of [1,3,8]) {
    const c = config(hours), observation = c.observation, original = structuredClone(observation);
    const points = observation.points.map((p,i) => ({x:i*10,y:p.speed*3,skip:false}));
    function draw(selected) {
      const calls=[];
      const ctx=Object.fromEntries(['save','restore','setLineDash','beginPath','arc','fill','stroke'].map(name=>[name,(...args)=>calls.push([name,...args])]));
      trace.drawObservationMarkers(ctx,observation,points,selected);return calls.filter(c=>c[0]==='arc').map(c=>c.slice(1,4));
    }
    const latest=points.at(-1), selected=points[3];
    assert.deepEqual(draw(null),[[latest.x,latest.y,4.5]]);
    assert.deepEqual(draw(observation.points[3].timestamp),[[latest.x,latest.y,4.5],[selected.x,selected.y,4]]);
    assert.deepEqual(draw(boundary),[[latest.x,latest.y,4.5]]);
    assert.deepEqual(draw(boundary+900),[[latest.x,latest.y,4.5]]);
    assert.deepEqual(draw(null),[[latest.x,latest.y,4.5]],'Dismissal removes only the selected dot');
    assert.deepEqual(observation,original);
  }
});
test('wind markers never promote older readings or fill missing values and gaps',() => {
  const c=config(),observation=c.observation,points=observation.points.map((p,i)=>({x:i,y:p.speed}));
  function arcs(stamp) {
    const calls=[],ctx=Object.fromEntries(['save','restore','setLineDash','beginPath','arc','fill','stroke'].map(name=>[name,(...args)=>{if(name==='arc')calls.push(args);} ]));
    trace.drawObservationMarkers(ctx,observation,points,stamp);return calls;
  }
  observation.points[3].speed=null;points[3].skip=true;
  assert.equal(arcs(observation.points[3].timestamp).length,1);
  observation.points.at(-1).speed=null;points.at(-1).skip=true;
  assert.deepEqual(arcs(null),[]);
  observation.observed_at=null;assert.deepEqual(arcs(null),[]);
});
test('bounded cubic handles cannot invent extrema or reverse time, including sharp and flat transitions',() => {
  for (const values of [[0,100,1,99,0],[30,30,20,20,40],[10,0,5,70,3]]) {
    const points = values.map((y,i) => ({x:i * i * 3,y,cp1x:i*i*3-50,cp2x:i*i*3+50,cp1y:y-75,cp2y:y+75}));
    const original = points.map(({x,y}) => ({x,y}));
    trace.boundCurveControls(points);
    assert.deepEqual(points.map(({x,y}) => ({x,y})),original);
    for (let i = 1; i < points.length; i++) for (const axis of ['x','y']) {
      const a = points[i-1], b = points[i], sign = Math.sign(b[axis]-a[axis]);
      for (const v of [a['cp2'+axis],b['cp1'+axis]]) assert.ok(v >= Math.min(a[axis],b[axis]) && v <= Math.max(a[axis],b[axis]));
      assert.ok(sign * (b['cp1'+axis]-a['cp2'+axis]) >= 0);
    }
    const once = structuredClone(points);trace.boundCurveControls(points);assert.deepEqual(points,once);
  }
});
test('smoothing skips missing-data edges and never adjusts forecast controls',() => {
  const points = [{x:0,y:10,cp1x:0,cp2x:10,cp1y:8,cp2y:12},{skip:true},{x:20,y:20,cp1x:10,cp2x:20,cp1y:18,cp2y:22}];
  const original = structuredClone(points);trace.boundCurveControls(points);assert.deepEqual(points,original);
  const calls = [], metas = Array.from({length:4},(_,i) => ({data:[],dataset:{updateControlPoints:() => calls.push(i)}}));
  trace.chartOptions(config(),{}).plugins[0].beforeDatasetsDraw({chartArea:{},getDatasetMeta:i => metas[i]});
  assert.deepEqual(calls,[0,1]);
});
test('compact inspection has three lines and identifies native and interpolated simulations',() => {
  const point = {timestamp:boundary,speed:12.3,gust:23.4,direction:22,kind:'observed'};
  assert.deepEqual(trace.inspectionLines(point,boundary),['14:00 · Observed','Wind 12.3 · Gust 23.4 kt','From NNE 022°']);
  for (const native of [false,true]) {
    const lines = trace.inspectionLines({...point,kind:'forecast',native,simulated:true},boundary);
    assert.equal(lines.length,3);assert.match(lines[0],native ? /Simulated forecast \(native\)/ : /Simulated forecast \(interp\.\)/);
  }
  assert.deepEqual(trace.inspectionLines(null,boundary),['14:00 · No reading','Wind — · Gust — kt','From —']);
});
test('inspection dismissal waits two seconds after the most recent selection and can be cancelled',() => {
  let now = 0, count = 0, next = 0;const timers = new Map();
  const win = {setTimeout(fn,delay) {const id = ++next;timers.set(id,{fn,at:now+delay});return id;},clearTimeout:id => timers.delete(id)};
  const advance = amount => {now += amount;for (const [id,timer] of timers) if (timer.at <= now) {timers.delete(id);timer.fn();}};
  const timer = trace.dismissalTimer(win,() => count++);
  timer.restart();advance(1500);assert.equal(count,0);timer.restart();advance(1999);assert.equal(count,0);
  advance(1);assert.equal(count,1);assert.equal(timers.size,0);
  timer.restart();timer.cancel();advance(2500);assert.equal(count,1);
});
test('inspection placement prefers a clear corner and stays inside the chart above the direction strip',() => {
  const chart = {chartArea:{left:30,right:300,top:12,bottom:210},width:310,height:285,
    data:{datasets:[{}]},scales:{x:{getPixelForValue:() => 40}},
    getDatasetMeta:() => ({dataset:{options:{}},data:[{x:30,y:22},{x:300,y:22}]})};
  const position = trace.inspectionPosition(chart,180,54,boundary);
  assert.equal(position.top,152);assert.equal(position.left,116);assert.equal(position.score,0);
  for (const width of [200,280]) {
    const p = trace.inspectionPosition(chart,width,54,boundary);
    assert.ok(p.left >= 6 && p.left + width <= chart.width - 6);
    assert.ok(p.top >= 6 && p.top + 54 <= chart.height - 38 - 6);
  }
});
test('forecast is a separate dataset with native markers only and no observed-value bridge',() => {
  const c = config(), sets = trace.datasets(c);
  assert.notEqual(sets[0].data.at(-1).y,sets[2].data[0].y);
  assert.deepEqual(sets[2].borderDash,[5,5]);
  for (const dataset of sets.slice(2)) {assert.equal(dataset.tension,0);assert.equal(dataset.cubicInterpolationMode,undefined);}
  assert.equal(sets[2].pointRadius({raw:sets[2].data[0]}),3);
  assert.equal(sets[2].pointRadius({raw:sets[2].data[1]}),0);
  assert.equal(sets[2].data.length,2);
});
test('chart inspection distinguishes observed, native and interpolated values',() => {
  const c = config();c.forecast_minutes = 60;
  assert.equal(trace.inspect(c,boundary).kind,'observed');
  assert.equal(trace.inspect(c,boundary + 3600).native,true);
  assert.equal(trace.inspect(c,boundary + 900).native,false);
  c.modeled = true;assert.equal(trace.inspect(c,boundary).kind,'modelled');
  c.forecast = null;assert.equal(trace.inspect(c,boundary + 300),null);
});
test('inspection never extrapolates beyond the displayed forecast horizon',() => {
  const c = config();
  assert.equal(trace.inspect(c,boundary + 900).kind,'forecast');
  assert.equal(trace.inspect(c,boundary + 901),null);
});
test('missing observation intervals are not presented as a nearby supplied reading',() => {
  const c = config();c.observation.points.splice(3,2);
  assert.equal(trace.inspect(c,boundary - 2700),null);
});
test('direction arrows use the same timestamp projection at different widths and densities',() => {
  for (const hours of [1,3,8]) for (const width of [240,320,430]) {
    const c = config(hours), range = trace.bounds(c);
    const pixel = stamp => (stamp - range.min) / (range.max - range.min) * width;
    const arrows = trace.directionPositions(c,pixel);
    for (const p of arrows) assert.equal(p.x,pixel(p.timestamp));
    assert.ok(arrows.some(p => p.timestamp === boundary && !p.forecast));
    assert.ok(arrows.length <= Math.ceil(width / 15) + 2);
  }
});
test('time labels always use Bermuda even on an overseas viewer; bearing wraps at north',() => {
  assert.equal(trace.time(boundary),'14:00');
  assert.equal(trace.compass(359),'N');assert.equal(trace.compass(22),'NNE');
  assert.equal(trace.bearing(359.9),'000°');assert.equal(trace.bearing(null),'—');
});
test('travel-direction presentation rotates bearings without changing meteorological direction data',() => {
  for (const [from,toward] of [[0,180],[22,202],[90,270],[180,0],[270,90],[359,179],[360,180]]) {
    assert.equal(trace.travelBearing(from),toward);
    const point = {x:44,timestamp:boundary,direction:from}, original = structuredClone(point), calls = [];
    const ctx = Object.fromEntries(['save','restore','translate','rotate','beginPath','moveTo','lineTo','closePath','fill'].map(name => [name,(...args) => calls.push([name,...args])]));
    trace.drawDirectionArrow(ctx,point,50,'#abc');
    assert.deepEqual(calls.find(call => call[0] === 'rotate'),['rotate',toward * Math.PI / 180]);
    assert.deepEqual(point,original);
  }
  assert.equal(trace.travelBearing(null),null);assert.equal(trace.bearing(22),'022°');assert.equal(trace.compass(22),'NNE');
});
test('ticks preserve the observation boundary and endpoint at small and large widths',() => {
  for (const hours of [1,3,8]) for (const width of [200,320,430]) {
    const c = config(hours), range = trace.bounds(c), values = trace.ticks(c,width);
    assert.equal(values[0],range.min);assert.equal(values.at(-1),range.max);assert.ok(values.includes(boundary));
    assert.equal(new Set(values).size,values.length);
    assert.deepEqual(values.filter(value => value > boundary),[range.max]);
  }
  const c = config(), range = trace.bounds(c);
  assert.deepEqual(trace.ticks(c,600).filter(value => value > boundary),[boundary + 450,range.max]);
});
