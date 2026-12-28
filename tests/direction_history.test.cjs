const {test}=require('node:test');const assert=require('node:assert/strict');
const D=require('../app/static/live-trace/direction-history.js');
const end=1800000000;
const observation=values=>({observed_at:end,interval_seconds:300,points:values.map((direction,i)=>({timestamp:end-(values.length-1-i)*300,direction}))});
test('north crossings use signed shortest distances in both directions',()=>{assert.equal(D.delta(1,359),2);assert.equal(D.delta(359,1),-2);assert.equal(D.delta(180,0),-180);});
test('steady circular mean near north, quantitative oscillation envelope',()=>{const m=D.calculate(observation(Array.from({length:37},(_,i)=>(358+(i%2?7:-7))%360)),3);assert.ok(m.mean>350);assert.deepEqual(D.metrics(m),{variation:"−7° to +7°",shift:"5° anticlockwise"});assert.equal(m.paths.length,1);assert.ok(m.paths[0].every(p=>Math.abs(p.deviation)<8));});
for(const sign of [1,-1])test(`sustained ${sign} shift compares endpoint window means, not latest offset`,()=>{const m=D.calculate(observation(Array.from({length:37},(_,i)=>D.norm(313+sign*i*2.5))),3);assert.equal(m.netShift,sign*82.5);assert.match(D.metrics(m).shift,new RegExp(`83° ${sign>0?'clockwise':'anticlockwise'}`));assert.ok(Math.abs(D.delta(m.latest.direction,m.mean))<50);});
test('opposing, dispersed, sparse and absent directions never invent a mean',()=>{for(const values of [[0,180,0,180,0,180,0,180],Array.from({length:36},(_,i)=>i*10),[0,0],[],[null,NaN,undefined,400,-1]])assert.equal(D.calculate(observation(values),3).mean,null);});
test('±180 crossing splits at interpolated matching time without spanning the plot',()=>{const m=D.calculate(observation([...Array(30).fill(0),170,190,0,1,0]),3);assert.ok(m.paths.length>1);for(const path of m.paths)for(let i=1;i<path.length;i++)assert.ok(Math.abs(path[i].deviation-path[i-1].deviation)<=180);const edge=m.paths.flat().filter(p=>Math.abs(p.deviation)===180);assert.equal(edge.length,2);assert.equal(edge[0].timestamp,edge[1].timestamp);});
test('interior gaps break lines without invalidating complete endpoint windows',()=>{const o=observation(Array.from({length:37},(_,i)=>i));o.points[10].direction=null;o.points.splice(20,2);const m=D.calculate(o,3);assert.equal(m.paths.length,3);assert.equal(m.netShift,33);});
test('all timeframes clip genuine observations, anchor latest, never extrapolate',()=>{const o=observation(Array.from({length:100},(_,i)=>350+i%4));for(const h of [1,3,8]){const m=D.calculate(o,h);assert.equal(m.end,end);assert.equal(m.start,end-h*3600);assert.ok(m.points.every(p=>p.timestamp>=m.start&&p.timestamp<=end));}});
test('Bermuda time and DST are explicit',()=>{assert.equal(D.time(Date.parse('2026-12-22T18:00Z')/1000),'14:00');assert.equal(D.time(Date.parse('2026-07-22T18:00Z')/1000),'15:00');assert.equal(D.time(Date.parse('2026-11-01T04:30Z')/1000),'01:30');assert.equal(D.time(Date.parse('2026-11-01T05:30Z')/1000),'01:30');assert.notEqual(D.fullTime(Date.parse('2026-11-01T04:30Z')/1000),D.fullTime(Date.parse('2026-11-01T05:30Z')/1000));});

test('variation uses minimum and maximum signed deviations, with correct positive and zero signs',()=>{
  const m=D.calculate(observation(Array.from({length:37},(_,i)=>i%3===0?340:i%3===1?359:12)),3);
  const selected=m.points.filter(p=>p.timestamp>m.start),deviations=selected.map(p=>D.delta(p.direction,m.mean));
  assert.equal(m.variation.min,Math.min(...deviations));assert.equal(m.variation.max,Math.max(...deviations));
  assert.deepEqual(D.metrics({...m,variation:{min:-12,max:24}}).variation,'−12° to +24°');
  assert.equal(D.metrics({...m,variation:{min:0,max:0}}).variation,'0° to 0°');
});
for(const sign of [1,-1])test(`endpoint means cross north ${sign} without a 360° jump`,()=>{
  const values=Array(37).fill(0);values.splice(1,3,...(sign>0?[358,359,0]:[0,1,2]));values.splice(34,3,...(sign>0?[0,1,2]:[358,359,0]));
  const m=D.calculate(observation(values),3);assert.ok(Math.abs(m.netShift-sign*2)<1e-8);
  assert.equal(D.metrics(m).shift,`2° ${sign>0?'clockwise':'anticlockwise'}`);
});
test('fixed endpoint windows do not slide across missing data or include the opening boundary',()=>{
  const values=Array(37).fill(10);values[0]=180;const o=observation(values);assert.ok(Math.abs(D.calculate(o,3).netShift)<1e-8);
  o.points[1].direction=null;assert.equal(D.calculate(o,3).netShift,null);
  const last=observation(Array(37).fill(10));last.points.at(-1).direction=null;assert.equal(D.calculate(last,3).netShift,null);
  const late=observation(Array(37).fill(10));late.points=late.points.slice(5);assert.equal(D.calculate(late,3).netShift,null);
});
test('unreliable endpoint means and ambiguous half-turns show unavailable',()=>{
  for(const ending of [[0,120,240],[180,180,180]]){
    const values=Array(37).fill(0);values.splice(34,3,...ending);const m=D.calculate(observation(values),3);assert.equal(m.netShift,null);assert.equal(D.metrics(m).shift,'Unavailable');
  }
  const m=D.calculate(observation(Array.from({length:37},(_,i)=>i%2?180:0)),3);assert.equal(m.variation,null);assert.equal(D.metrics(m).variation,'Unavailable');
  assert.deepEqual(D.metrics(D.calculate(observation([]),3)),{variation:'Unavailable',shift:'Unavailable'});
});
test('net shift is independent of interior oscillations, input is immutable and every timeframe updates metrics',()=>{
  const o=observation(Array.from({length:100},(_,i)=>D.norm(330+i)));const before=JSON.stringify(o);
  for(const h of [1,3,8]){const m=D.calculate(o,h);assert.ok(Math.abs(m.netShift-(h*12-3))<1e-8);assert.ok(m.variation);}
  assert.equal(JSON.stringify(o),before);
  const values=Array.from({length:37},(_,i)=>i%2?300:45);values.splice(1,3,350,350,350);values.splice(34,3,8,8,8);
  assert.equal(Math.round(D.calculate(observation(values),3).netShift),18);
});
