/* Observed direction only. Circular calculations are shared by rendering and tests. */
(function(root) {
  'use strict';
  const finite = v => typeof v === 'number' && Number.isFinite(v);
  const norm = v => ((v % 360) + 360) % 360;
  const delta = (v,m) => norm(v-m+180)-180;
  const valid = v => finite(v) && v >= 0 && v <= 360;
  const compass = v => ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW'][Math.round(norm(v)/22.5)%16];
  const bearing = v => `${compass(v)} ${String(Math.round(norm(v))%360).padStart(3,'0')}°`;
  const time = t => new Date(t*1000).toLocaleTimeString('en-GB',{timeZone:'Atlantic/Bermuda',hour:'2-digit',minute:'2-digit'});
  const fullTime = t => new Date(t*1000).toLocaleString('en-GB',{timeZone:'Atlantic/Bermuda',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short'});
  function calculate(observation,hours) {
    const end = observation.observed_at, start = end-hours*3600, interval = observation.interval_seconds || 300;
    const rows = (observation.points || []).filter(p=>finite(end)&&finite(p.timestamp)&&p.timestamp>=start&&p.timestamp<=end).slice().sort((a,b)=>a.timestamp-b.timestamp);
    const points = rows.filter(p=>valid(p.direction));
    // Statistics use the half-open selection window, matching the landing page.
    const selected = points.filter(p=>p.timestamp>start), n = selected.length;
    const x=selected.reduce((s,p)=>s+Math.cos(p.direction*Math.PI/180),0), y=selected.reduce((s,p)=>s+Math.sin(p.direction*Math.PI/180),0);
    const r = n ? Math.hypot(x,y)/n : 0;
    // Rayleigh finite-sample p approximation. Conservative n>=8 guard.
    const z=n*r*r, p=n ? Math.exp(-z)*(1+(2*z-z*z)/(4*n)-(24*z-132*z*z+76*z**3-9*z**4)/(288*n*n)) : 1;
    const mean = n>=8 && r>1e-6 && p<.05 ? norm(Math.atan2(y,x)*180/Math.PI) : null;
    const paths=[];let path=null,previous=null;
    for(const row of rows) {
      if(mean===null || !valid(row.direction)) {path=null;previous=null;continue;}
      const point={...row,deviation:delta(row.direction,mean)};
      if(!previous || row.timestamp-previous.timestamp>interval*1.5) {path=[point];paths.push(path);}
      else {
        const step=delta(row.direction,previous.direction);
        if(Math.abs(step)===180) {path=[point];paths.push(path);}
        else if(Math.abs(point.deviation-previous.deviation)>180) {
          const edge=step>0?180:-180;
          const fraction=(edge-previous.deviation)/step;
          const stamp=previous.timestamp+fraction*(point.timestamp-previous.timestamp);
          path.push({timestamp:stamp,deviation:edge});
          path=[{timestamp:stamp,deviation:-edge},point];paths.push(path);
        } else path.push(point);
      }
      previous=point;
    }
    const deviations=mean===null?[]:selected.map(p=>delta(p.direction,mean));
    const variation=deviations.length?{min:Math.min(...deviations),max:Math.max(...deviations)}:null;
    // Fixed clock windows, not the first/last three surviving records across gaps.
    function windowMean(window) {
      const n=window.length;
      if(n<3)return null;
      const x=window.reduce((sum,p)=>sum+Math.cos(p.direction*Math.PI/180),0);
      const y=window.reduce((sum,p)=>sum+Math.sin(p.direction*Math.PI/180),0);
      const r=Math.hypot(x,y)/n,z=n*r*r;
      const p=Math.exp(-z)*(1+(2*z-z*z)/(4*n)-(24*z-132*z*z+76*z**3-9*z**4)/(288*n*n));
      return r>1e-6&&p<.05?norm(Math.atan2(y,x)*180/Math.PI):null;
    }
    const firstMean=windowMean(selected.filter(p=>p.timestamp<=start+900));
    const lastMean=windowMean(selected.filter(p=>p.timestamp>end-900));
    const change=firstMean===null||lastMean===null?null:delta(lastMean,firstMean);
    // An exact half-turn has two equally short rotation directions.
    const netShift=change!==null&&Math.abs(Math.abs(change)-180)>1e-9?change:null;
    return {mean,r,points,paths,variation,netShift,firstMean,lastMean,start,end,latest:points.find(p=>p.timestamp===end)||null};
  }
  const signedDegrees=value=>{const rounded=Math.round(value);return `${rounded<0?'−':rounded>0?'+':''}${Math.abs(rounded)}°`;};
  function metrics(model) {
    return {
      variation:model.variation?`${signedDegrees(model.variation.min)} to ${signedDegrees(model.variation.max)}`:'Unavailable',
      shift:model.netShift===null?'Unavailable':Math.round(Math.abs(model.netShift))===0?'0°':`${Math.round(Math.abs(model.netShift))}° ${model.netShift>0?'clockwise':'anticlockwise'}`
    };
  }

  function mount(win,doc) {
    const el=id=>doc.getElementById(id), node=el('direction-config');if(!node)return;
    let config=JSON.parse(node.textContent), model, selected=null, timer, freshness, geometry;
    const canvas=el('dh-chart'), tip=el('dh-tooltip');
    function draw() {
      const w=canvas.clientWidth,h=canvas.clientHeight,dpr=win.devicePixelRatio||1;
      canvas.width=w*dpr;canvas.height=h*dpr;
      const c=canvas.getContext('2d');c.scale(dpr,dpr);c.font='12px Arial, Helvetica, sans-serif';
      const left=48,right=w-10,top=30,bottom=h-14;
      const x=d=>left+(d+180)/360*(right-left), y=t=>top+(model.end-t)/(config.hours*3600)*(bottom-top);
      geometry={left,right,top,bottom,x,y};
      c.textBaseline='middle';
      for(let d=-180;d<=180;d+=45) {
        c.strokeStyle=d===0?'#c8b69b':d%90===0?'#304e5e':'#213e4e';c.lineWidth=d===0?1.7:1;
        c.beginPath();c.moveTo(x(d),top);c.lineTo(x(d),bottom);c.stroke();
        if(d%90===0) {c.fillStyle='#abc2cf';c.textAlign=d===-180?'left':d===180?'right':'center';c.fillText(`${d>0?'+':d<0?'−':''}${Math.abs(d)}°`,x(d),12);}
      }
      if(finite(model.end)) {
        // UTC elapsed spacing remains continuous even when Bermuda clocks change.
        for(let i=0;i<=6;i++) {
          const t=model.end-i*config.hours*600,py=y(t);
          c.strokeStyle='#304e5e';c.lineWidth=1;c.beginPath();c.moveTo(left,py);c.lineTo(right,py);c.stroke();
          c.textAlign='right';c.fillStyle=i===0?'#40ddc3':'#abc2cf';c.fillText(time(t),left-8,py);
        }
        c.textAlign='right';c.fillStyle='#40ddc3';c.font='bold 10px Arial';
        c.fillText(config.observation.status==='live'?'Now':'Latest',left-8,top+15);
      }
      c.save();c.beginPath();c.rect(left-5,top-5,right-left+10,bottom-top+10);c.clip();
      c.strokeStyle='#40ddc3';c.lineWidth=2;c.lineJoin='round';
      for(const path of model.paths) {c.beginPath();path.forEach((p,i)=>{c[i?'lineTo':'moveTo'](x(p.deviation),y(p.timestamp));});c.stroke();}
      // Exactly one dot, always the latest genuine direction publication.
      if(model.mean!==null && model.latest) {c.fillStyle='#40ddc3';c.beginPath();c.arc(x(delta(model.latest.direction,model.mean)),y(model.latest.timestamp),4.5,0,Math.PI*2);c.fill();}
      if(selected && model.mean!==null) {c.setLineDash([3,3]);c.strokeStyle='#abc2cf';c.beginPath();c.moveTo(left,y(selected.timestamp));c.lineTo(right,y(selected.timestamp));c.stroke();}
      c.restore();
      if(model.mean===null) {c.fillStyle='#abc2cf';c.font='13px Arial';c.textAlign='center';c.fillText('No reliable mean to plot', (left+right)/2,(top+bottom)/2);}
    }
    function dismiss() {win.clearTimeout(timer);selected=null;tip.hidden=true;draw();}
    function inspect(t,method) {
      if(!model.points.length)return;
      selected=model.points.reduce((a,b)=>Math.abs(a.timestamp-t)<=Math.abs(b.timestamp-t)?a:b);
      tip.textContent=`${fullTime(selected.timestamp)}\nFrom ${bearing(selected.direction)}\n${model.mean===null?'Deviation unavailable':`${Math.abs(delta(selected.direction,model.mean)).toFixed(0)}° ${delta(selected.direction,model.mean)<0?'anticlockwise':'clockwise'} of mean`}`;
      tip.hidden=false;tip.style.top=Math.max(32,Math.min(canvas.clientHeight-tip.offsetHeight-8,geometry.y(selected.timestamp)+14))+'px';tip.style.left='54px';draw();
      if(method)win.UpwindUsage?.track('direction_history_chart_inspect',{input_method:method},'direction-inspect');
    }
    function status() {
      const o=config.observation,stale=finite(o.observed_at) && (config.server_time+(Date.now()-loaded)/1000-o.observed_at>=360);
      if(stale && o.status==='live')o.status='stale';
      el('dh-status').textContent=o.status==='stale'?'Readings are stale · showing the latest available history.':o.status==='unavailable'?o.message||'Wind data unavailable.':!valid(o.current?.direction)?'Latest wind direction unavailable.':'';
      el('dh-status').hidden=!el('dh-status').textContent;
    }
    let loaded=Date.now();
    function render() {
      model=calculate(config.observation,config.hours);const o=config.observation,dir=o.current?.direction;
      status();el('dh-current').textContent=valid(dir)?bearing(dir):'—';
      el('dh-time').textContent=finite(o.observed_at)?`${fullTime(o.observed_at)} · Bermuda time`:'Bermuda time';
      el('dh-mean').textContent=model.mean===null?'Mean unavailable':`Mean ${bearing(model.mean)}`;
      const values=metrics(model);
      el('dh-variation').textContent=values.variation;
      el('dh-shift').textContent=values.shift;
      el('dh-shift-label').textContent=`${config.hours}h net shift`;
      el('dh-variation').title=model.variation?'':'A reliable mean direction is unavailable.';
      el('dh-shift').title=model.netShift===null?'The first and last 15-minute windows need sufficient consistent observations and an unambiguous rotation direction.':'';
      const needle=el('lt-needle');needle.toggleAttribute('hidden',!valid(dir));needle.style.transform=`rotate(${norm((dir||0)+180)}deg)`;
      el('dh-compass').setAttribute('aria-label',valid(dir)?`Wind from ${bearing(dir)}, blowing towards ${bearing(norm(dir+180))}`:'Wind direction unavailable');
      canvas.setAttribute('aria-label',`Observed direction, fixed minus 180 to plus 180 degrees. Variation from mean ${values.variation}. ${config.hours}h net shift ${values.shift}.`);
      draw();
    }
    render();new win.ResizeObserver(draw).observe(canvas);
    let down=null;
    canvas.addEventListener('pointerdown',e=>{down={x:e.clientX,y:e.clientY};if(e.pointerType==='mouse')inspectY(e);win.clearTimeout(timer);});
    function inspectY(e) {const r=canvas.getBoundingClientRect();inspect(model.end-Math.max(0,Math.min(1,(e.clientY-r.top-geometry.top)/(geometry.bottom-geometry.top)))*config.hours*3600,'pointer');}
    canvas.addEventListener('pointermove',e=>{
      if (down) inspectY(e);
      else if (e.pointerType === 'mouse' && doc.querySelector('.desktop-nav')) {
        win.clearTimeout(timer);
        inspectY(e);
        timer = win.setTimeout(dismiss,2000);
      }
    });
    win.addEventListener('pointerup',e=>{if(!down)return;if(Math.hypot(e.clientX-down.x,e.clientY-down.y)<10 || e.pointerType==='mouse')inspectY(e);down=null;timer=win.setTimeout(dismiss,2000);});
    canvas.addEventListener('pointercancel',()=>{down=null;timer=win.setTimeout(dismiss,2000);});
    canvas.addEventListener('keydown',e=>{if(e.key==='Escape')dismiss();if(['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();const i=selected?model.points.indexOf(selected):model.points.length-1;const p=model.points[Math.max(0,Math.min(model.points.length-1,i+(e.key==='ArrowUp'?1:-1)))];if(p)inspect(p.timestamp,'keyboard');win.clearTimeout(timer);timer=win.setTimeout(dismiss,2000);}});
    const feedback=el('lt-refresh-feedback'),indicator=el('lt-pull-indicator');let feedbackTimer;
    const controller=win.LiveTraceRefresh.createController(win,doc,{
      station:config.station,url:config.refresh_url,observationMs:()=>finite(config.observation.observed_at)?config.observation.observed_at*1000:null,
      apply(payload) {if(payload.station!==config.station || payload.hours!==config.hours || !Array.isArray(payload.observation?.points))throw Error('Invalid snapshot');if(finite(config.observation.observed_at)&&payload.observation.observed_at<config.observation.observed_at)return 'unchanged';config=payload;loaded=Date.now();selected=null;tip.hidden=true;render();return payload.observation.status==='stale'?'stale':payload.observation.status==='unavailable'?'failed':'updated';},
      state(busy) {el('lt-refresh').disabled=busy;el('lt-refresh').classList.toggle('lt-refreshing',busy);indicator.hidden=true;},
      result(outcome) {feedback.textContent={updated:'Direction history updated.',unchanged:'No newer station update yet.',stale:'Station readings are still out of date.',failed:'Could not refresh. Previous readings retained.'}[outcome];feedback.hidden=false;win.clearTimeout(feedbackTimer);feedbackTimer=win.setTimeout(()=>feedback.hidden=true,4000);}
    });
    el('lt-refresh').addEventListener('click',()=>controller.refresh('button'));
    win.refreshPearlPage=()=>controller.refresh('button');
    win.LiveTraceRefresh.attachPull(win,doc,{canRefresh:controller.canRefresh,refresh:controller.refresh,progress(distance,ready){indicator.hidden=!distance;indicator.dataset.ready=String(ready);indicator.style.setProperty('--lt-pull-distance',distance+'px');}});
    const more=el('lt-more');el('lt-more-open').addEventListener('click',()=>more.showModal());el('lt-more-close').addEventListener('click',()=>more.close());doc.querySelector('[data-install-open]')?.addEventListener('click',()=>more.close());
    freshness=win.setInterval(()=>{status();draw();},30000);
    doc.addEventListener('visibilitychange',()=>{if(doc.hidden)dismiss();else {status();draw();}});
    win.addEventListener('pageshow',()=>{win.clearInterval(freshness);freshness=win.setInterval(()=>{status();draw();},30000);});
    win.addEventListener('pagehide',()=>{win.clearTimeout(timer);win.clearInterval(freshness);});
    return {get config(){return config;},get model(){return model;},inspect,dismiss,refresh:controller.refresh};
  }
  const api={norm,delta,bearing,time,fullTime,calculate,metrics,mount};
  if(typeof module==='object'&&module.exports)module.exports=api;
  else {root.DirectionHistory=api;root.DirectionHistoryPage=mount(root,root.document);}
})(typeof window==='undefined'?globalThis:window);
