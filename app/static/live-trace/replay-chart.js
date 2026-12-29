(() => {
  'use strict';
  const {compass, bearing, time, travelBearing, drawDirectionArrow, yMaximum} = window.LiveTrace;
  const {points, start, end, direction, low, peak} = JSON.parse(document.getElementById('replay-data').textContent);
  const canvas = document.getElementById('chart');
  const ctx = canvas.getContext('2d');
  const panel = document.getElementById('inspection');
  const wind = '#40ddc3', gust = '#c8b69b', muted = '#abc2cf';
  const bearingLabel = value => compass(value) + ' ' + bearing(value);
  if (direction !== null) {
    const needle = document.getElementById('lt-needle');
    needle.removeAttribute('hidden');
    needle.style.transform = 'rotate(' + travelBearing(direction) + 'deg)';
    document.getElementById('mean-direction').textContent = 'Mean from ' + bearingLabel(direction);
    document.getElementById('dh-compass').setAttribute('aria-label','Wind travelling towards ' + bearing(travelBearing(direction)));
  }
  const maximum = yMaximum({observation:{points}});
  const reports = points.filter(p => p.speed !== null || p.gust !== null || p.direction !== null);
  let selected = null, left, right;
  const x = stamp => left + (stamp - start) / (end - start) * (right - left);
  const zone = {timeZone:'Atlantic/Bermuda'};
  const day = new Date(start * 1000).toLocaleDateString('en-CA',zone);
  const label = stamp => {
    const dt = new Date(stamp * 1000);
    const local = dt.toLocaleDateString('en-CA',zone);
    return time(stamp) + (local === day ? '' : ' +1');
  };
  function line(x1,y1,x2,y2,color) {
    ctx.strokeStyle = color;
    ctx.beginPath();
    ctx.moveTo(x1,y1);
    ctx.lineTo(x2,y2);
    ctx.stroke();
  }
  function dot(x,y,color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x,y,4,0,2*Math.PI);
    ctx.fill();
    ctx.strokeStyle = '#092131';
    ctx.stroke();
  }
  function draw() {
    const {width,height} = canvas.getBoundingClientRect();
    const ratio = Math.min(3,window.devicePixelRatio || 1);
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    ctx.scale(ratio,ratio);
    left = 26;
    right = width - 19;
    const top = 11, bottom = height - 56;
    const y = value => bottom - value / maximum * (bottom - top);
    ctx.font = '12px Arial';
    ctx.fillStyle = muted;
    ctx.textAlign = 'right';
    ctx.lineWidth = 0.8;
    const step = Math.max(5,Math.ceil(maximum / 30) * 5);
    for (let v=0; v<=maximum; v+=step) {
      line(left,y(v),right,y(v),'#304e5e');
      ctx.fillText(v,left-8,y(v)+4);
    }
    ctx.textAlign = 'center';
    const ticks = width < 320 || (end-start) % 240 !== 0 ? 3 : 4;
    for (let i=0; i<=ticks; i++) {
      const stamp = start + (end-start)*i/ticks;
      const pos = x(stamp);
      line(pos,top,pos,bottom,'#304e5e');
      ctx.fillText(time(stamp),pos,bottom+21);
    }
    ctx.lineWidth = 2;
    for (const [field,color] of [['speed',wind],['gust',gust]]) {
      let previous = null;
      for (const point of points) {
        if (point[field] === null) { previous = null; continue; }
        const px = x(point.timestamp), py = y(point[field]);
        if (previous) {
          const a = x(previous.timestamp), b = y(previous[field]);
          if (field === 'speed') {
            ctx.fillStyle = '#40ddc31c';
            ctx.beginPath();
            ctx.moveTo(a,bottom);
            ctx.lineTo(a,b);
            ctx.lineTo(px,py);
            ctx.lineTo(px,bottom);
            ctx.fill();
          }
          line(a,b,px,py,color);
        }
        if (point.timestamp === (field === 'speed' ? low : peak) || point.timestamp === selected) dot(px,py,color);
        previous = point;
      }
    }
    let last = Infinity;
    for (const p of [...reports].reverse()) {
      if (p.speed > 0 && p.direction !== null && last - x(p.timestamp) >= 17) {
        last = x(p.timestamp);
        drawDirectionArrow(ctx,{...p,x:last},height-16,p.timestamp === selected ? wind : muted);
      }
    }
    if (selected !== null) {
      ctx.lineWidth = 1;
      line(x(selected),top,x(selected),bottom,'#eaf3f8');
    }
  }
  function inspect(stamp) {
    const closest = reports.reduce((a,b) => Math.abs(a.timestamp-stamp) < Math.abs(b.timestamp-stamp) ? a : b);
    const point = Math.abs(closest.timestamp-stamp) <= 180 ? closest : null;
    selected = point ? point.timestamp : stamp;
    const value = v => v === null ? '—' : v.toFixed(1) + ' kt';
    panel.hidden = false;
    document.querySelector('.lt-legend').hidden = true;
    panel.textContent = label(selected) + ' · ' + (point ?
      'Wind ' + value(point.speed) + ' · Gust ' + value(point.gust) + ' · ' +
      (point.direction === null ? '—' : 'From ' + bearingLabel(point.direction)) : 'No reading');
    draw();
  }
  function clear() {
    selected = null;
    panel.hidden = true;
    document.querySelector('.lt-legend').hidden = false;
    draw();
  }
  function pointer(event) {
    const pos = event.clientX - canvas.getBoundingClientRect().left;
    inspect(start + (end-start)*Math.min(1,Math.max(0,(pos-left)/(right-left))));
  }
  canvas.onpointerdown = event => {
    canvas.setPointerCapture(event.pointerId);
    pointer(event);
  };
  canvas.onpointermove = event => {
    if (canvas.hasPointerCapture(event.pointerId) ||
        (event.pointerType === 'mouse' && document.querySelector('.desktop-nav'))) pointer(event);
  };
  document.addEventListener('pointerdown', event => {
    if (selected !== null && !canvas.contains(event.target) && !event.target.closest('[data-stamp]')) clear();
  });
  canvas.onkeydown = event => {
    if (event.key === 'Escape') {
      clear();
    } else if (['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) {
      event.preventDefault();
      const previous = [...reports].reverse().find(p => p.timestamp < selected);
      const next = reports.find(p => p.timestamp > selected);
      const first = reports[0], last = reports.at(-1);
      const point = {Home:first,End:last,ArrowLeft:previous || first,ArrowRight:next || last}[event.key];
      inspect(point.timestamp);
    }
  };
  document.querySelectorAll('[data-stamp]').forEach(button => {
    button.onclick = () => inspect(Number(button.dataset.stamp));
  });
  new ResizeObserver(draw).observe(canvas);
})();
