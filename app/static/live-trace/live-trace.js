(function(root) {
  'use strict';
  const BERMUDA = 'Atlantic/Bermuda';
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const normalize = value => ((value % 360) + 360) % 360;
  const compass = value => ['N','NNE','NE','ENE','E','ESE','SE','SSE','S','SSW','SW','WSW','W','WNW','NW','NNW'][Math.round(normalize(value) / 22.5) % 16];
  const time = stamp => new Date(stamp * 1000).toLocaleTimeString('en-GB', {timeZone: BERMUDA, hour:'2-digit', minute:'2-digit'});
  const fullTime = stamp => new Date(stamp * 1000).toLocaleString('en-GB', {timeZone: BERMUDA, month:'short', day:'numeric', hour:'2-digit', minute:'2-digit', timeZoneName:'short'});
  const bearing = value => finite(value) ? `${String(Math.round(normalize(value)) % 360).padStart(3,'0')}°` : '—';
  const speed = value => `${finite(value) ? value.toFixed(1) : '—'} kt`;
  // Meteorological bearings stay FROM throughout the data/model layers.
  const travelBearing = from => finite(from) ? normalize(from + 180) : null;

  function drawDirectionArrow(ctx, point, y, color) {
    const toward = travelBearing(point.direction);
    if (toward === null) return;
    ctx.save();ctx.translate(point.x,y);ctx.rotate(toward * Math.PI / 180);
    ctx.fillStyle = color;
    ctx.beginPath();ctx.moveTo(0,-8);ctx.lineTo(4.5,7);ctx.lineTo(0,3);ctx.lineTo(-4.5,7);ctx.closePath();ctx.fill();ctx.restore();
  }

  function drawObservationMarkers(ctx, observation, points, selected) {
    if (!finite(observation.observed_at)) return;
    const latest = observation.points.findIndex(p => p.timestamp === observation.observed_at);
    const selection = observation.points.findIndex(p => p.timestamp === selected && p.timestamp <= observation.observed_at);
    ctx.save();ctx.setLineDash([]);ctx.fillStyle = '#40ddc3';ctx.lineWidth = 1.5;
    for (const index of new Set([latest,selection])) {
      const point = points[index];
      if (!point || point.skip || !finite(observation.points[index]?.speed) || !finite(point.x) || !finite(point.y)) continue;
      ctx.strokeStyle = index === selection ? '#eaf3f8' : '#092131';
      ctx.beginPath();ctx.arc(point.x,point.y,index === latest ? 4.5 : 4,0,Math.PI * 2);ctx.fill();ctx.stroke();
    }
    ctx.restore();
  }

  function boundCurveControls(points) {
    // Shorten standard cubic handles only as needed. Ordered controls prevent
    // overshoot/extra extrema; scaling both handles retains each shared tangent.
    const edge = (a,b) => a && b && !a.skip && !b.skip && !b.stop;
    const scale = (point,axis,factor) => {
      for (const name of ['cp1' + axis,'cp2' + axis]) point[name] = point[axis] + (point[name] - point[axis]) * factor;
    };
    points.forEach((point,index) => {
      if (point.skip) return;
      for (const axis of ['x','y']) {
        for (const key of ['cp1' + axis,'cp2' + axis]) if (!finite(point[key])) point[key] = point[axis];
        let factor = 1;
        for (const [neighbor,key,connected] of [[points[index - 1],'cp1' + axis,edge(points[index - 1],point)],
          [points[index + 1],'cp2' + axis,edge(point,points[index + 1])]]) {
          if (!connected) continue;
          const delta = neighbor[axis] - point[axis], handle = point[key] - point[axis];
          if (handle * delta < 0) factor = 0;
          else if (Math.abs(handle) > Math.abs(delta)) factor = Math.min(factor,Math.abs(delta / handle));
        }
        scale(point,axis,factor);
      }
    });
    for (let index = 1; index < points.length; index++) {
      const a = points[index - 1], b = points[index];
      if (!edge(a,b)) continue;
      for (const axis of ['x','y']) {
        const delta = b[axis] - a[axis];
        if (delta * (b['cp1' + axis] - a['cp2' + axis]) < 0) {
          const span = Math.abs(a['cp2' + axis] - a[axis]) + Math.abs(b[axis] - b['cp1' + axis]);
          const factor = span ? Math.abs(delta) / span : 0;
          scale(a,axis,factor);scale(b,axis,factor);
        }
      }
    }
  }
  const observedSmoothing = {id:'liveTraceObservedSmoothing',beforeDatasetsDraw(chart) {
    for (let index = 0; index < 2; index++) {
      const meta = chart.getDatasetMeta(index);
      if (meta.hidden || !meta.dataset) continue;
      meta.dataset.updateControlPoints(chart.chartArea,'x');
      boundCurveControls(meta.data);
    }
  }};

  function inspectionLines(point, stamp) {
    const status = !point ? 'No reading' : point.kind === 'forecast'
      ? `${point.simulated ? 'Simulated forecast' : 'WG Mix'} (${point.native ? 'native' : 'interp.'})`
      : point.kind === 'modelled' ? 'Modelled' : 'Observed';
    return [`${time(point?.timestamp ?? stamp)} · ${status}`,
      `Wind ${finite(point?.speed) ? point.speed.toFixed(1) : '—'} · Gust ${finite(point?.gust) ? point.gust.toFixed(1) : '—'} kt`,
      `From ${finite(point?.direction) ? compass(point.direction) + ' ' + bearing(point.direction) : '—'}`];
  }

  function dismissalTimer(win, dismiss) {
    let timer = null;
    function cancel() {if (timer !== null) win.clearTimeout(timer);timer = null;}
    return {cancel,restart() {cancel();timer = win.setTimeout(() => {timer = null;dismiss();},2000);}};
  }

  function inspectionPosition(chart, width, height, stamp) {
    const a = chart.chartArea, pad = 6;
    const clamp = (value,low,high) => Math.min(Math.max(value,low),Math.max(low,high));
    const left = clamp(a.left + 4,pad,chart.width - width - pad);
    const right = clamp(a.right - width - 4,pad,chart.width - width - pad);
    const top = clamp(a.top + 4,pad,chart.height - 38 - height - pad);
    const bottom = clamp(a.bottom - height - 4,pad,chart.height - 38 - height - pad);
    const samples = [];
    chart.data.datasets.forEach((dataset,index) => {
      const meta = chart.getDatasetMeta(index);
      if (meta.hidden) return;
      for (let i = 1; i < meta.data.length; i++) {
        const p = meta.data[i - 1], q = meta.data[i];
        if (p.skip || q.skip || q.stop) continue;
        const curved = meta.dataset.options.tension || meta.dataset.options.cubicInterpolationMode === 'monotone';
        for (let step = 0; step <= 6; step++) {
          const t = step / 6, u = 1 - t;
          samples.push(curved && [p.cp2x,p.cp2y,q.cp1x,q.cp1y].every(finite)
            ? {x:u*u*u*p.x + 3*u*u*t*p.cp2x + 3*u*t*t*q.cp1x + t*t*t*q.x,
               y:u*u*u*p.y + 3*u*u*t*p.cp2y + 3*u*t*t*q.cp1y + t*t*t*q.y}
            : {x:p.x + (q.x - p.x) * t,y:p.y + (q.y - p.y) * t});
        }
      }
    });
    const selectedX = chart.scales.x.getPixelForValue(stamp);
    return [{left,top},{left:right,top},{left,top:bottom},{left:right,top:bottom}].map(candidate => ({...candidate,
      score:samples.filter(p => p.x >= candidate.left - 4 && p.x <= candidate.left + width + 4 &&
        p.y >= candidate.top - 4 && p.y <= candidate.top + height + 4).length * 10 +
        (selectedX >= candidate.left && selectedX <= candidate.left + width ? 1 : 0)
    })).sort((p,q) => p.score - q.score)[0];
  }

  function interpolate(points, stamp) {
    const native = points.find(point => point.timestamp === stamp);
    if (native) return {...native, native:true};
    for (let index = 1; index < points.length; index++) {
      const a = points[index - 1], b = points[index];
      if (a.timestamp < stamp && stamp < b.timestamp) {
        const ratio = (stamp - a.timestamp) / (b.timestamp - a.timestamp);
        const result = {timestamp:stamp, native:false};
        for (const key of ['speed','gust','direction']) {
          if (!finite(a[key]) || !finite(b[key])) result[key] = null;
          else if (key === 'direction') {
            const delta = normalize(b[key] - a[key] + 180) - 180;
            result[key] = Math.abs(delta) === 180 ? null : normalize(a[key] + delta * ratio);
          } else result[key] = a[key] + (b[key] - a[key]) * ratio;
        }
        return result;
      }
    }
    return null;
  }

  function inspect(config, stamp) {
    const observation = config.observation, boundary = observation.observed_at;
    if (!finite(boundary)) return null;
    if (stamp > boundary) {
      if (!config.forecast || stamp > boundary + config.forecast_minutes * 60) return null;
      const point = interpolate(config.forecast.points, stamp);
      return point ? {kind:'forecast', simulated:config.forecast.simulated === true, ...point} : null;
    }
    const rows = observation.points.filter(p => finite(p.speed));
    const closest = rows.reduce((best, point) => !best || Math.abs(point.timestamp - stamp) < Math.abs(best.timestamp - stamp) ? point : best, null);
    if (!closest || Math.abs(closest.timestamp - stamp) > observation.interval_seconds * .6) return null;
    return {kind:config.modeled ? 'modelled' : 'observed', ...closest};
  }

  function bounds(config) {
    const boundary = config.observation.observed_at ?? config.server_time;
    return {min:boundary - config.hours * 3600, boundary, max:boundary + config.forecast_minutes * 60};
  }

  function yMaximum(config) {
    const rows = [...config.observation.points, ...(config.forecast?.plot_points || [])];
    const maximum = Math.max(0, ...rows.flatMap(p => [p.speed,p.gust]).filter(finite));
    return Math.max(5, Math.ceil(maximum * 1.08 / 5) * 5);
  }

  function ticks(config, width) {
    const {min,boundary,max} = bounds(config);
    const historyDivisions = width < 300 ? 2 : 4;
    const values = Array.from({length:historyDivisions + 1}, (_, i) => min + (boundary - min) * i / historyDivisions);
    // Keep room for HH:mm labels inside the shorter forecast window.
    const forecastWidth = width * (max - boundary) / (max - min);
    if (forecastWidth >= 96) values.push(boundary + (max - boundary) / 2);
    values.push(max);
    return values;
  }

  function directionPositions(config, pixel, minimumGap=18) {
    const {min,boundary,max} = bounds(config), observed = [];
    let last = Infinity;
    // Work back from the latest observation so that it always has an arrow.
    [...config.observation.points].reverse().forEach(p => {
      const x = pixel(p.timestamp);
      if (p.timestamp >= min && p.timestamp <= boundary && p.speed > 0 && finite(p.direction) && last - x >= minimumGap) {
        observed.push({...p,x,forecast:false}); last = x;
      }
    });
    const forecast = [];
    if (config.forecast) {
      const count = Math.max(1, Math.floor((pixel(max) - pixel(boundary)) / 24));
      for (let i = 1; i <= count; i++) {
        const stamp = boundary + (max - boundary) * i / count;
        const p = interpolate(config.forecast.points, stamp);
        if (finite(p?.direction)) forecast.push({...p,x:pixel(stamp),forecast:true});
      }
    }
    return [...observed.reverse(), ...forecast];
  }

  function datasets(config) {
    const observations = config.observation.points;
    const base = {tension:0, spanGaps:false, borderWidth:2, pointHoverRadius:4, pointHitRadius:10};
    const observed = {...base, tension:0.4, cubicInterpolationMode:'default'};
    const rows = [
      {...observed, label:'Wind', data:observations.map(p => ({x:p.timestamp,y:p.speed})), borderColor:'#40ddc3', backgroundColor:'#40ddc31c', pointBackgroundColor:'#40ddc3', pointRadius:0, fill:'origin'},
      {...observed, label:'Gust', data:observations.map(p => ({x:p.timestamp,y:p.gust})), borderColor:'#c8b69b', pointRadius:0},
    ];
    if (config.forecast) for (const [field,label,color] of [['speed','Forecast wind','#b5c1f5'],['gust','Forecast gust','#8896b9']]) {
      rows.push({...base, label, data:config.forecast.plot_points.map(p => ({x:p.timestamp,y:p[field],native:p.native})),
        borderColor:color, borderDash:[5,5], borderWidth:1.7, fill:false,
        pointRadius:context => context.raw?.native ? 3 : 0,
        pointBackgroundColor:'#1c314a', pointBorderColor:color, pointBorderWidth:1.8});
    }
    return rows;
  }

  function chartOptions(config, plugin) {
    const range = bounds(config);
    return {
      type:'line', data:{datasets:datasets(config)}, plugins:[observedSmoothing,plugin],
      options:{responsive:true, maintainAspectRatio:false, animation:false, devicePixelRatio:Math.min(2,root.devicePixelRatio || 1),
        parsing:false, events:[], layout:{padding:{top:12,right:10,bottom:38,left:0}},
        plugins:{legend:{display:false},tooltip:{enabled:false}},
        scales:{
          x:{type:'linear',min:range.min,max:range.max,offset:false,
            afterBuildTicks:scale => {scale.ticks = ticks(config, scale.width).map(value => ({value}));},
            ticks:{autoSkip:false, maxRotation:0, align:context => context.chart.width < 360 ? 'center' : 'inner',font:{size:context => context.chart.width >= 900 ? 14 : 11,family:'Arial, Helvetica, sans-serif'},padding:9,
              callback:value => time(value),color:context => context.tick?.value === range.boundary ? '#40ddc3' : context.tick?.value > range.boundary ? '#b5c1f5' : '#abc2cf'},
            border:{display:false},grid:{color:'#284759',lineWidth:.8}},
          y:{type:'linear',min:0,max:yMaximum(config),border:{display:false},
            ticks:{color:'#abc2cf',maxTicksLimit:6,font:{size:context => context.chart.width >= 900 ? 14 : 11,family:'Arial, Helvetica, sans-serif'},padding:8},grid:{color:'#2b495b',lineWidth:.8}}
        }}
    };
  }

  function validSnapshot(current, next) {
    if (!next || next.station !== current.station || next.hours !== current.hours || next.resolution !== current.resolution ||
        next.forecast_minutes !== current.forecast_minutes || next.modeled !== current.modeled || !finite(next.server_time)) return false;
    const obs = next.observation, number = value => value === null || (finite(value) && value >= 0);
    if (!obs || !['live','stale'].includes(obs.status) || typeof obs.message !== 'string' ||
        !finite(obs.observed_at) || obs.observed_at > next.server_time+120 || !obs.current ||
        !finite(obs.current.speed) || obs.current.speed < 0 || obs.current.timestamp !== obs.observed_at ||
        !number(obs.current.gust) || !number(obs.current.direction) ||
        !['mean','peak','minimum','mean_direction'].every(key => number(obs[key])) ||
        !(obs.trend === null || finite(obs.trend)) || !Number.isInteger(obs.coverage) || obs.coverage < 0 ||
        obs.expected !== current.observation.expected || obs.interval_seconds !== current.observation.interval_seconds ||
        !Array.isArray(obs.points) || !obs.points.length || obs.points.length > 5000) return false;
    return obs.points.every((p,i) => p && finite(p.timestamp) && p.timestamp <= obs.observed_at &&
      p.timestamp >= obs.observed_at-next.hours*3600 && (!i || p.timestamp > obs.points[i-1].timestamp) &&
      number(p.speed) && number(p.gust) && number(p.direction)) &&
      obs.points.at(-1).timestamp === obs.observed_at && obs.points.at(-1).speed === obs.current.speed;
  }

  function usableForecast(config) {
    const f = config.forecast, observation = config.observation;
    return f && (f.simulated === true || (f.simulated === false && f.provider === 'Windguru' && f.model === 'WG Mix' && f.spot_id === 942722 && config.station === 'pearl')) &&
      f.station === config.station && f.units === 'kt' &&
      finite(f.expires_at) && f.expires_at > config.server_time &&
      finite(f.issued_at) && f.issued_at <= config.server_time+120 &&
      f.start === observation.observed_at && f.end === observation.observed_at+config.forecast_minutes*60 &&
      ['points','plot_points'].every(key => Array.isArray(f[key]) && f[key].length >= 2 && f[key].length <= 1000 &&
        f[key].every((p,i) => p && finite(p.timestamp) && (!i || p.timestamp > f[key][i-1].timestamp) &&
          (p.speed === null || (finite(p.speed) && p.speed >= 0)) && (p.gust === null || (finite(p.gust) && p.gust >= 0)) &&
          (p.direction === null || (finite(p.direction) && p.direction >= 0 && p.direction < 360))));
  }

  function forecastStatus(config) {
    const f = config.forecast;
    if (f?.simulated) return 'Simulated forecast · not Windguru data';
    if (f) return `${f.stale ? 'WG Mix · outdated update' : 'WG Mix'} · validated ${time(f.validated_at)}`;
    if (config.forecast_status === 'unsupported_station') return 'WG Mix is available for Pearl Island only';
    if (config.forecast_status === 'expired') return 'Forecast outdated · live history remains available';
    return 'Forecast unavailable · live history remains available';
  }

  function forecastExplanation(forecast) {
    if (forecast?.simulated) return 'This prototype uses simulated forecasts, not Windguru data.';
    const intervals = new Set();
    for (let i=1;i<(forecast?.points.length || 0);i++) {
      const a=forecast.points[i-1], b=forecast.points[i];
      if (b.timestamp > forecast.start && a.timestamp < forecast.end) intervals.add(b.timestamp-a.timestamp);
    }
    const resolution = !intervals.size || (intervals.size === 1 && intervals.has(3600)) ? 'hourly intervals'
      : intervals.size === 1 && intervals.has(10800) ? 'three-hour intervals' : 'varying native intervals';
    return `Dashed lines show Windguru's forecast, combining several weather models. Forecast values are provided at ${resolution}, with estimates drawn between them. Tap the Windguru label for the full forecast.`;
  }

  function mount(win, doc) {
    const config = JSON.parse(doc.getElementById('live-trace-config').textContent);
    let obs = config.observation;
    const byId = id => doc.getElementById(id);
    function renderTrendIcon(value) {
      byId('lt-trend').querySelector('.lt-trend-icon path').setAttribute('d',
        finite(value) && value > 0 ? 'm22 7-8.5 8.5-5-5L2 17M16 7h6v6' :
        finite(value) && value < 0 ? 'm22 17-8.5-8.5-5 5L2 7M16 17h6v-6' : 'M5 12h14');
    }
    const track = (name, extra={}) => {try {win.gtag?.('event',name,{station:config.station,history_hours:config.hours,navigation_source:'user',...extra});} catch (_) {}};
    let clock = {server:config.server_time,perf:win.performance.now(),wall:win.Date.now()};
    const serverNow = () => clock.server + Math.max(0,win.performance.now()-clock.perf,win.Date.now()-clock.wall) / 1000;
    let chart = null, selected = null, freshnessTimer = null;
    const desktop = win.matchMedia?.('(min-width: 1000px) and (min-height: 551px) and (hover: hover) and (pointer: fine)');
    const polling = win.navigator.maxTouchPoints > 0 ? undefined : desktop;
    const inspectionTimer = dismissalTimer(win,() => dismiss());
    let range = bounds(config);

    function renderForecast() {
      const f = config.forecast;
      byId('lt-forecast-status').textContent = forecastStatus(config);
      byId('lt-wg-powered').hidden = !f || f.simulated;
      byId('lt-forecast-explanation').textContent = forecastExplanation(f);
      const sources = byId('lt-forecast-sources');sources.replaceChildren();
      if (f && !f.simulated) for (const source of f.attribution || []) {
        const row = doc.createElement('p');row.textContent = `${source.provider}: ${source.text}`;
        for (const [field,label] of [['url','Source'],['license_url','Licence']]) {
          try {
            const url = new URL(source[field]);
            if (!['http:','https:'].includes(url.protocol) || url.username || url.password) continue;
            const link=doc.createElement('a');link.href=url.href;link.textContent=label;link.target='_blank';link.rel='noopener noreferrer';
            row.append(' ',link);
          } catch (_) {}
        }
        sources.append(row);
      }
    }

    function renderReadings() {
      const current = obs.current;
      byId('lt-wind-reading').firstChild.nodeValue = finite(current?.speed) ? current.speed.toFixed(1) : '—';
      byId('lt-gust-reading').firstChild.nodeValue = finite(current?.gust) ? current.gust.toFixed(1) : '—';
      byId('lt-period-mean').textContent = speed(obs.mean);byId('lt-period-peak').textContent = speed(obs.peak);
      byId('lt-minimum').textContent = speed(obs.minimum);byId('lt-coverage').textContent = `${obs.coverage} of ${obs.expected}`;
      byId('lt-status').hidden = !obs.message;byId('lt-status').textContent = obs.message || '';
      renderForecast();
      if (finite(obs.observed_at)) {
        byId('lt-observed-time').textContent = time(obs.observed_at);
        byId('lt-observed-time').dateTime = new Date(obs.observed_at * 1000).toISOString();
        byId('lt-observed-time').title = fullTime(obs.observed_at);
      } else {byId('lt-observed-time').textContent = '—';byId('lt-age').textContent = 'Unavailable';}
      if (finite(current?.direction) && current.speed > 0) {
        const text = `From ${compass(current.direction)} ${bearing(current.direction)}`;
        byId('lt-direction').textContent = text;
        const toward = travelBearing(current.direction);
        byId('lt-compass').setAttribute('aria-label',`Wind travels towards ${compass(toward)} ${bearing(toward)}; ${text}` + (config.station === 'pearl' ? ', true north' : ''));
        byId('lt-needle').style.transform = `rotate(${toward}deg)`;
        byId('lt-needle').style.display = '';
      } else {
        byId('lt-needle').style.display = 'none';byId('lt-direction').textContent = 'From —';
        byId('lt-compass').setAttribute('aria-label','Wind direction unavailable');
      }
      byId('lt-mean-direction').textContent = finite(obs.mean_direction) ? `${bearing(obs.mean_direction)} ${compass(obs.mean_direction)}` : '—';
      const trend = obs.trend;
      byId('lt-trend-value').textContent = finite(trend) ? `${trend > 0 ? 'Up' : trend < 0 ? 'Down' : 'Steady'}${trend === 0 ? '' : ' ' + Math.abs(trend).toFixed(1) + ' kt'}` : 'Insufficient data';
      renderTrendIcon(trend);
    }
    renderReadings();

    let deferredSnapshot = null;
    function dismiss() {
      inspectionTimer.cancel();
      selected = null;
      byId('lt-inspection').hidden = true;
      chart?.draw();
      if (deferredSnapshot && doc.visibilityState === 'visible') {
        const next = deferredSnapshot;
        deferredSnapshot = null;
        applySnapshot(next, 'automatic');
      }
    }
    function positionInspection() {
      const panel = byId('lt-inspection');
      if (!chart || selected === null || panel.hidden) return;
      const position = inspectionPosition(chart,panel.offsetWidth,panel.offsetHeight,selected);
      panel.style.left = position.left + 'px';panel.style.top = position.top + 'px';
    }
    function inspectAt(stamp) {
      stamp = Math.max(range.min, Math.min(range.max, stamp));
      // Snap only to nearby native model markers. Other positions are estimates.
      if (stamp > range.boundary && config.forecast && chart) {
        const x = chart.scales.x;
        const native = config.forecast.points.find(p => p.timestamp >= range.boundary && p.timestamp <= range.max && Math.abs(x.getPixelForValue(p.timestamp) - x.getPixelForValue(stamp)) < 7);
        stamp = native ? native.timestamp : Math.max(range.boundary + 1, Math.round(stamp / 60) * 60);
      }
      const point = inspect(config, stamp), panel = byId('lt-inspection');
      selected = point?.timestamp ?? stamp;
      panel.hidden = false;
      panel.textContent = inspectionLines(point,stamp).join('\n');
      panel.title = fullTime(point?.timestamp ?? stamp);
      panel.setAttribute('aria-label',fullTime(point?.timestamp ?? stamp) + '. ' + panel.textContent);
      chart?.draw();
      inspectionTimer.restart();
    }

    const decorations = {
      id:'liveTrace',
      beforeDraw(c) {
        const {ctx,chartArea:a,scales:{x}} = c;
        if (!a) return;
        ctx.save();ctx.fillStyle = '#7080c426';
        ctx.fillRect(x.getPixelForValue(range.boundary),a.top,a.right - x.getPixelForValue(range.boundary),c.height - a.top - 1);
        ctx.restore();
      },
      afterDraw(c) {
        const {ctx,chartArea:a,scales:{x}} = c;
        if (!a) return;
        ctx.save();
        if (finite(obs.observed_at)) {
          const boundary = x.getPixelForValue(range.boundary);
          ctx.strokeStyle = '#91adbd';ctx.lineWidth = 1;
          ctx.beginPath();ctx.moveTo(boundary,a.top);ctx.lineTo(boundary,a.bottom + 1);ctx.stroke();
        }
        const arrowY = c.height - 16;
        directionPositions(config, value => x.getPixelForValue(value), config.hours === 1 ? 15 : 22).forEach(p => {
          drawDirectionArrow(ctx,p,arrowY,p.forecast ? '#b5c1f5' : p.timestamp === obs.observed_at ? '#40ddc3' : '#bbd0db');
        });
        if (selected !== null) {
          ctx.strokeStyle = '#eaf3f8';ctx.setLineDash([2,3]);ctx.beginPath();ctx.moveTo(x.getPixelForValue(selected),a.top);ctx.lineTo(x.getPixelForValue(selected),a.bottom);ctx.stroke();
        }
        drawObservationMarkers(ctx,obs,c.getDatasetMeta(0).data,selected);
        ctx.restore();
        positionInspection();
      }
    };
    if (win.Chart) {
      chart = new win.Chart(byId('lt-chart'), chartOptions(config,decorations));
      function inspectPointer(event) {
        const rect = chart.canvas.getBoundingClientRect();
        const x = (event.clientX - rect.left) * chart.width / rect.width;
        if (x < chart.chartArea.left || x > chart.chartArea.right) return false;
        inspectAt(chart.scales.x.getValueForPixel(x));
        return true;
      }
      byId('lt-chart').addEventListener('pointermove', event => {
        if (desktop?.matches && event.pointerType === 'mouse') inspectPointer(event);
      });
      byId('lt-chart').addEventListener('click', event => {
        if (inspectPointer(event)) track('live_trace_chart_inspect');
      });
      byId('lt-chart').addEventListener('keydown', event => {
        if (event.key === 'Escape') {dismiss();return;}
        if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
        event.preventDefault();
        inspectAt(event.key === 'Home' ? range.min : event.key === 'End' ? range.max : (selected ?? range.boundary) + (event.key === 'ArrowLeft' ? -300 : 300));
      });
      doc.addEventListener('click', event => {if (!byId('lt-chart').contains(event.target)) dismiss();});
      const pointers = new Set(), touches = new Set();let nativeSequence = false;
      doc.addEventListener('pointerdown',event => {
        if (!byId('lt-chart').contains(event.target)) {dismiss();return;}
        if (event.pointerType === 'touch') {if (!pointers.size && !touches.size) nativeSequence = false;pointers.add(event.pointerId);inspectionTimer.cancel();}
      },true);
      function releasePointer(event) {
        if (!pointers.delete(event.pointerId) || pointers.size || nativeSequence) return;
        if (selected !== null) inspectionTimer.restart();
      }
      doc.addEventListener('pointerup',releasePointer,true);doc.addEventListener('pointercancel',releasePointer,true);
      doc.addEventListener('touchstart',event => {
        if (!byId('lt-chart').contains(event.target)) {dismiss();return;}
        nativeSequence = true;inspectionTimer.cancel();
        Array.from(event.changedTouches).forEach(touch => touches.add(touch.identifier));
      },{capture:true,passive:true});
      function releaseTouch(event) {
        let released = false;
        Array.from(event.changedTouches).forEach(touch => {if (touches.delete(touch.identifier)) released = true;});
        if (!released || touches.size) return;
        pointers.clear();if (selected !== null) inspectionTimer.restart();
      }
      doc.addEventListener('touchend',releaseTouch,{capture:true,passive:true});doc.addEventListener('touchcancel',releaseTouch,{capture:true,passive:true});
    } else byId('lt-chart-fallback').hidden = false;

    function ageAndFreshness() {
      if (freshnessTimer !== null) win.clearTimeout(freshnessTimer);
      if (!finite(obs.observed_at)) return;
      const age = Math.max(0,serverNow() - obs.observed_at);
      const forecastExpiresIn = config.forecast ? config.forecast.expires_at - serverNow() : Infinity;
      if (forecastExpiresIn <= 0) {
        config.forecast = null;
        config.forecast_status = 'expired';renderForecast();
        if (!polling?.matches || selected > range.boundary) dismiss();
        if (chart) {chart.data.datasets = datasets(config);chart.update('none');}
      }
      if (config.forecast && finite(config.forecast.stale_at) && serverNow() >= config.forecast.stale_at && !config.forecast.stale) {
        config.forecast.stale = true;renderForecast();
      }
      byId('lt-age').textContent = age < 60 ? 'just now' : `${Math.floor(age / 60)} min ago`;
      if (age >= 360) {
        obs.status = 'stale';
        byId('lt-status').hidden = false;
        byId('lt-status').textContent = 'Readings are stale. Refresh for the latest station data.';
        byId('lt-trend-value').textContent = 'Stale readings';
        renderTrendIcon(null);
        config.forecast = null;
        renderForecast();
        byId('lt-forecast-status').textContent = 'Forecast unavailable · station readings are stale';
        if (!polling?.matches || selected > range.boundary) dismiss();
        if (chart) {chart.data.datasets = datasets(config);chart.update('none');}
      }
      const ageDelay = age >= 360 ? 60000 : Math.max(1000,(360 - age) * 1000);
      const expiryDelay = forecastExpiresIn > 0 ? forecastExpiresIn * 1000 : 60000;
      if (doc.visibilityState === 'visible') freshnessTimer = win.setTimeout(ageAndFreshness,Math.max(1000,Math.min(60000,ageDelay,expiryDelay)));
    }
    function applySnapshot(next, source) {
      if (!validSnapshot(config,next)) throw new Error('Invalid station snapshot');
      if (source === 'automatic' && polling?.matches && (selected !== null || doc.visibilityState === 'hidden')) {
        deferredSnapshot = next;
        return 'deferred';
      }
      deferredSnapshot = null;
      const newer = !finite(obs.observed_at) || next.observation.observed_at > obs.observed_at;
      const warning = !byId('lt-status').hidden || obs.status !== 'live' || serverNow()-obs.observed_at >= 360;
      if ((!newer && next.observation.observed_at < obs.observed_at) || (warning && !newer)) {ageAndFreshness();return 'unchanged';}
      dismiss();
      if (!usableForecast(next)) next.forecast = null;
      // Preserve the configuration object and chart instance for retained pages.
      Object.assign(config,next);obs = config.observation;range = bounds(config);
      clock = {server:next.server_time,perf:win.performance.now(),wall:win.Date.now()};
      renderReadings();
      if (chart) {const settings = chartOptions(config,decorations);chart.data.datasets = settings.data.datasets;chart.options = settings.options;chart.update('none');}
      ageAndFreshness();byId('live-trace-config').textContent = JSON.stringify(config);refreshTide();
      return obs.status === 'stale' ? 'stale' : newer ? 'updated' : 'unchanged';
    }
    const indicator = byId('lt-pull-indicator'),feedback = byId('lt-refresh-feedback');
    let feedbackTimer = null;
    function refreshState(busy,source) {
      byId('lt-refresh').disabled = busy;byId('lt-refresh').setAttribute('aria-busy',String(busy));
      indicator.hidden = !busy;indicator.classList.toggle('lt-refreshing',busy);
      indicator.style.setProperty('--lt-pull-distance',busy ? '64px' : '0px');
      indicator.querySelector('svg').style.transform = '';
      indicator.querySelector('span').textContent = 'Refreshing wind readings';
      if (busy) {feedback.hidden = true;win.clearTimeout(feedbackTimer);if (source !== 'automatic') track('live_trace_refresh',{refresh_source:source});}
    }
    const refreshController = win.LiveTraceRefresh.createController(win,doc,{
      station:config.station,url:config.refresh_url,
      desktop:polling, canAutoRefresh:() => !polling?.matches || selected === null,
      observationMs:() => finite(obs.observed_at) ? win.Date.now()-Math.max(0,serverNow()-obs.observed_at)*1000 : null,
      apply:applySnapshot,state:refreshState,
      result(outcome,source) {
        if (source === 'automatic' && polling?.matches && outcome !== 'failed') return;
        const messages = {updated:'Wind readings updated.',unchanged:'No newer station update yet.',stale:'Station readings are still out of date.',failed:'Could not refresh. Previous readings retained.'};
        feedback.textContent = messages[outcome];feedback.hidden = false;
        win.clearTimeout(feedbackTimer);feedbackTimer = win.setTimeout(() => {feedback.hidden = true;},4000);
      }
    });
    if (win.navigator.maxTouchPoints > 0 || 'ontouchstart' in win) win.LiveTraceRefresh.attachPull(win,doc,{
      canRefresh:refreshController.canRefresh,refresh:refreshController.refresh,
      progress(distance,ready) {
        if (refreshController.pending) return;
        indicator.hidden = !distance;indicator.dataset.ready = String(ready);
        indicator.style.setProperty('--lt-pull-distance',distance+'px');indicator.querySelector('svg').style.transform = `rotate(${distance*4}deg)`;
        const label = ready ? 'Release to refresh' : 'Pull to refresh';
        if (indicator.querySelector('span').textContent !== label) indicator.querySelector('span').textContent = label;
      }
    });
    win.refreshPearlPage = () => refreshController.refresh('button');
    byId('lt-refresh').addEventListener('click',win.refreshPearlPage);
    ageAndFreshness();
    doc.addEventListener('visibilitychange',() => {
      if (doc.visibilityState === 'hidden' || deferredSnapshot) dismiss();
      ageAndFreshness();
    });
    win.addEventListener('pageshow',ageAndFreshness);
    win.addEventListener('focus',ageAndFreshness);
    win.addEventListener('pagehide',() => {win.clearTimeout(freshnessTimer);deferredSnapshot=null;dismiss();});
    byId('lt-station').addEventListener('change',event => {
      track('live_trace_station_select',{selected_station:event.target.value});
      const url = new URL(win.location.href);url.searchParams.set('station',event.target.value);win.location.assign(url.href);
    });
    doc.querySelectorAll('.lt-periods a').forEach(link => link.addEventListener('click',() => {
      const selected=Number(link.textContent.trim().split(' ')[0]);
      track('live_trace_period_select',{selected_hours:selected,selection_type:selected === config.hours ? 'reselect' : 'change'});
    }));
    const more = byId('lt-more');
    byId('lt-more-open').addEventListener('click',() => more.showModal());
    byId('lt-more-close').addEventListener('click',() => more.close());
    more.addEventListener('click',event => {if (event.target === more) {const b = more.getBoundingClientRect();if (event.clientX < b.left || event.clientX > b.right || event.clientY < b.top || event.clientY > b.bottom) more.close();}});
    doc.querySelector('[data-install-open]')?.addEventListener('click',() => more.close());
    byId('install-dialog')?.addEventListener('close',() => {if (!more.open) byId('lt-more-open').focus({preventScroll:true});});

    let tidePending = false;
    function refreshTide() {
      if (tidePending) return;tidePending = true;
      const controller = new win.AbortController();
      const tideTimeout = win.setTimeout(() => controller.abort(),12000);
      win.fetch(config.tide_url,{signal:controller.signal,cache:'no-store'}).then(response => {
        if (!response.ok) throw new Error('Tide unavailable');return response.json();
      }).then(tide => {
        if (tide.status !== 'ok' || !finite(tide.timestamp)) throw new Error('Invalid tide');
        byId('lt-tide-state').textContent = tide.state;
        const dateKey = stamp => new Date(stamp * 1000).toLocaleDateString('en-CA',{timeZone:BERMUDA});
        byId('lt-tide-time').textContent = dateKey(tide.timestamp) === dateKey(serverNow()) ? time(tide.timestamp) : new Date(tide.timestamp * 1000).toLocaleString('en-GB',{timeZone:BERMUDA,weekday:'short',hour:'2-digit',minute:'2-digit'});
      }).catch(() => {byId('lt-tide-time').textContent = 'Unavailable';}).finally(() => {tidePending = false;win.clearTimeout(tideTimeout);});
    }
    refreshTide();
    return {config,chart,inspectAt,ageAndFreshness,refresh:refreshController.refresh,get refreshing() {return refreshController.pending;},get selected() {return selected;}};
  }
  const api = {normalize,compass,bearing,time,travelBearing,drawDirectionArrow,drawObservationMarkers,boundCurveControls,inspectionLines,dismissalTimer,inspectionPosition,interpolate,inspect,bounds,yMaximum,ticks,directionPositions,datasets,chartOptions,validSnapshot,usableForecast,forecastStatus,forecastExplanation,mount};
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {root.LiveTrace = api;if (root.document.getElementById("live-trace-config")) root.LiveTracePage = mount(root,root.document);}
})(typeof window === 'undefined' ? globalThis : window);
