const {test}=require('node:test');
const assert=require('node:assert/strict');
const trace=require('../app/static/live-trace/live-trace.js');
const start=Date.parse('2026-12-24T01:15:00Z')/1000;
function config(hours=1) {
 const points=Array.from({length:8},(_,i)=>({timestamp:start-900+i*3600,speed:12+i,gust:20+i,direction:i%2?10:350}));
 const end=start+hours*900;
 return {station:'pearl',hours,resolution:'1h',forecast_minutes:hours*15,server_time:start+30,
  observation:{observed_at:start,points:[{timestamp:start,speed:18,gust:24,direction:90}]},
  forecast:{provider:'Windguru',model:'WG Mix',spot_id:942722,station:'pearl',simulated:false,units:'kt',
   issued_at:start-21600,retrieved_at:start,validated_at:start,expires_at:start+21600,start,end,points,
   plot_points:[trace.interpolate(points,start),...points.filter(p=>p.timestamp>start&&p.timestamp<end).map(p=>({...p,native:true})),trace.interpolate(points,end)]}};
}
test('real WG Mix survives refresh validation; other spots and stations fail closed',()=>{
 const c=config();assert.equal(trace.usableForecast(c),true);
 for(const edit of [c=>c.station='nmb',c=>c.forecast.spot_id=2491,c=>c.forecast.model='other',c=>c.forecast.expires_at=start]){
  const n=config();edit(n);assert.equal(trace.usableForecast(n),false);
 }
});
test('all real windows preserve 4:1 history/forecast and native markers only',()=>{
 for(const hours of [1,3,8]){
  const c=config(hours), rows=trace.datasets(c), bounds=trace.bounds(c);
  assert.equal((bounds.boundary-bounds.min)/(bounds.max-bounds.boundary),4);
  assert.equal(rows[2].data[0].y,trace.interpolate(c.forecast.points,start).speed);
  assert.notEqual(rows[2].data[0].y,c.observation.points[0].speed);
  assert.equal(rows[2].tension,0);assert.equal(rows[2].spanGaps,false);assert.deepEqual(rows[2].borderDash,[5,5]);
  const native=c.forecast.points.filter(p=>p.timestamp>=start&&p.timestamp<=bounds.max);
  assert.deepEqual(rows[2].data.filter(p=>p.native).map(p=>p.x),native.map(p=>p.timestamp));
  for(const p of rows[2].data){
   assert.ok(p.x>=start&&p.x<=bounds.max);
   assert.equal(rows[2].pointRadius({raw:p}),p.native?3:0);
  }
  assert.equal(trace.inspect(c,bounds.max).kind,'forecast');
  assert.equal(trace.inspect(c,bounds.max+1),null);
  assert.equal(trace.chartOptions(c,{}).options.scales.y.min,0);
 }
 assert.equal(config(1).forecast.plot_points.filter(p=>p.native).length,0);
});
test('WG tooltips distinguish actual timestamps and interpolation without simulation wording',()=>{
 const c=config(8);
 const interpolated=trace.inspect(c,start+300),native=trace.inspect(c,start+2700);
 assert.match(trace.inspectionLines(interpolated,start)[0],/WG Mix \(interp\.\)/);
 assert.match(trace.inspectionLines(native,start)[0],/WG Mix \(native\)/);
 assert.equal(trace.travelBearing(interpolated.direction),(interpolated.direction+180)%360);
 assert.equal(trace.inspect(c,c.forecast.end+1),null);
});
test('explanation follows the actual bracketing resolution, and null wind stays a gap',()=>{
 const c=config();assert.match(trace.forecastExplanation(c.forecast),/hourly intervals/);
 c.forecast.points[1].timestamp+=7200;c.forecast.points=c.forecast.points.slice(0,2);
 assert.match(trace.forecastExplanation(c.forecast),/three-hour intervals/);
 c.forecast.points[1].speed=null;
 assert.equal(trace.interpolate(c.forecast.points,start).speed,null);
});
test('unavailable, expired and stale forecasts have explicit independent presentation',()=>{
 const c=config();assert.match(trace.forecastStatus(c),/WG Mix · validated/);
 c.forecast.stale=true;assert.match(trace.forecastStatus(c),/outdated update/);
 c.forecast=null;c.forecast_status='expired';assert.match(trace.forecastStatus(c),/Forecast outdated/);
 c.forecast_status='unsupported_station';assert.match(trace.forecastStatus(c),/Pearl Island only/);
});
test('forecast inspection times handle Bermuda DST instants without local-device assumptions',()=>{
 for(const [stamp,expected] of [['2026-03-08T05:30:00Z','01:30'],['2026-03-08T06:30:00Z','03:30'],
  ['2026-11-01T04:30:00Z','01:30'],['2026-11-01T05:30:00Z','01:30']])assert.equal(trace.time(Date.parse(stamp)/1000),expected);
});
