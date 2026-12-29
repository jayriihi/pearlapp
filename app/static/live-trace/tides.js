(() => {
  const select = selector => document.querySelector(selector);
  const menu = select('#lt-more');
  select('#lt-more-open').onclick = () => menu.showModal();
  select('#lt-more-close').onclick = () => menu.close();
  menu.addEventListener('click', event => {
    if (event.target === menu) menu.close();
  });
  menu.querySelectorAll('a').forEach(link => link.addEventListener('click', () => menu.close()));
  select('[data-install-open]')?.addEventListener('click', () => menu.close());
  select('.lt-refresh').onclick = () => location.reload();
  const data = JSON.parse(select('#tides-data').textContent);
  if (!data) return;

  const {start, end, heights, events, surrounding, flow, ticks, sun} = data;
  const plots = [...document.querySelectorAll('.plot')];
  const time = new Intl.DateTimeFormat('en-GB', {
    timeZone:'Atlantic/Bermuda', hour:'2-digit', minute:'2-digit'
  });
  const clock = stamp => time.format(new Date(stamp * 1000));
  const x = stamp => (stamp - start) / (end - start);
  const position = stamp => `${100 * x(stamp)}%`;
  const feet = value => `${value.toFixed(1).replace('-0.0','0.0')} ft`;
  const names = [...document.querySelectorAll('.strengths span')].map(span => span.textContent);
  const direction = slope => slope > 0 ? 'Incoming' : slope < 0 ? 'Outgoing' : 'Level';
  const interval = stamp => flow[Math.min(flow.length - 1, Math.max(0, Math.ceil((stamp - start) / 900)))];
  const values = heights.map(row => row[1]);
  const low = Math.min(0, Math.floor(Math.min(...values)));
  const high = Math.ceil(Math.max(...values));
  const y = value => (high - value) / (high - low);
  function vertical(parent, cls, stamp, content = '') {
    const line = document.createElement('div');
    line.className = cls;
    line.style.left = position(stamp);
    line.innerHTML = content;
    parent.append(line);
    return line;
  }
  for (const plot of plots) {
    for (const [stamp, label] of ticks) vertical(plot, 'tick', stamp, `<span>${label}</span>`);
  }
  for (let level = low; level <= high; level++) {
    const line = vertical(plots[0], 'level', start, `<span>${level}</span>`);
    line.style.top = `${y(level) * 100}%`;
  }
  const curve = select('.curve');
  const path = heights.map(([stamp, value]) => `${x(stamp) * 1000},${y(value) * 200}`).join(' ');
  curve.innerHTML = `<rect x="${x(sun[0])*1000}" width="${(x(sun[1])-x(sun[0]))*1000}" height="200" fill="#153644"/>
    <polygon points="0,200 ${path} 1000,200" fill="#40ddc31c"/>
    <polyline points="${path}" stroke="#40ddc3" stroke-width="2.5" vector-effect="non-scaling-stroke" fill="none"/>`;
  sun.forEach((stamp, i) => {
    const icon = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-label="${i ? 'Sunset' : 'Sunrise'}" role="img">
      <path d="M2 17h20M5 21h14M6 17a6 6 0 0 1 12 0M2 11l2 1m16 0 2-1M5 5l2 2m10 0 2-2"/>
      <path d="${i ? 'M12 1v7M9 5l3 3 3-3' : 'M12 8V1M9 4l3-3 3 3'}"/></svg>`;
    vertical(plots[0], 'sun', stamp, `<span>${icon}${clock(stamp + 30)}</span>`);
  });
  const rails = document.querySelectorAll('.rail');
  for (const [stamp, slope, strength] of flow.slice(1)) {
    if (!slope) continue;
    const tile = document.createElement('i');
    tile.className = 's' + strength;
    tile.style.left = position(stamp - 900);
    tile.style.width = `${90000 / (end - start)}%`;
    rails[slope < 0 ? 0 : 1].append(tile);
  }
  function eventCard([stamp, value, kind]) {
    const high = kind === 'H';
    return `<b class="${high ? 'high' : 'low'}">${high ? 'HIGH' : 'LOW'}</b>
      <strong>${clock(stamp)}</strong><div class="feet">${feet(value)}</div>`;
  }
  for (const event of events) {
    vertical(plots[1], 'transition', event[0]);
    const card = document.createElement('div');
    card.innerHTML = eventCard(event);
    select('.events').append(card);
  }

  function duration(seconds) {
    const minutes = Math.floor(Math.abs(seconds) / 60);
    const hours = Math.floor(minutes / 60);
    return hours ? `${hours}h ${minutes % 60}m` : `${minutes} min`;
  }
  function summary(now) {
    const index = surrounding.findIndex(row => row[0] > now);
    const previous = surrounding[index - 1], next = surrounding[index];
    select('#previous').innerHTML = `<small>Previous tide</small>${eventCard(previous)}<small>${duration(now - previous[0])} ago</small>`;
    select('#next').innerHTML = `<small>Next tide</small>${eventCard(next)}<small>in ${duration(next[0] - now)}</small>`;
    const rising = previous[2] === 'L';
    select('#trend').innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.3" aria-hidden="true">
      <path d="${rising ? 'M4 20L20 4M9 4h11v11' : 'M4 4l16 16M9 20h11V9'}"/></svg>${rising ? 'Rising' : 'Falling'}`;
    const [, slope, strength] = interval(now);
    const status = select('#status');
    status.className = 's' + strength;
    status.textContent = direction(slope) + ' · ' + names[strength];
  }
  function heightAt(stamp) {
    const i = heights.findIndex(row => row[0] >= stamp);
    if (i === 0) return heights[0][1];
    const [a, v] = heights[i-1], [b, w] = heights[i];
    return v + (w-v) * (stamp-a) / (b-a);
  }
  let selected = null, active = null, timer;
  const opened = Date.now();
  function draw() {
    const now = data.now === null ? null : data.now + (Date.now() - opened) / 1000;
    if (now !== null && now >= end) return;
    if (now !== null) summary(now);
    const stamp = selected ?? now;
    for (const plot of plots) {
      const marker = plot.querySelector('.marker');
      const panel = plot.querySelector('output');
      marker.hidden = stamp === null;
      panel.hidden = active !== plot;
      if (stamp === null) continue;
      marker.style.left = position(stamp);
      const height = heightAt(stamp);
      marker.innerHTML = plot === plots[0] ? `<i style="top:${y(height)*100}%"></i>` : '';
      if (selected === null && plot === plots[1]) {
        marker.insertAdjacentHTML('beforeend', '<span>Now</span>');
        marker.firstChild.style.left = Math.max(21, Math.min(plot.clientWidth-21, x(stamp)*plot.clientWidth)) - x(stamp)*plot.clientWidth + 'px';
      }
      if (!panel.hidden) {
        const [, slope, strength] = interval(stamp);
        panel.textContent = `${clock(stamp)} · ${feet(height)}\n${direction(slope)} · ${names[strength]}`;
        panel.style.left = x(stamp) < .5 ? 'auto' : '5px';
        panel.style.right = x(stamp) < .5 ? '5px' : 'auto';
      }
    }
  }
  function clear() {
    clearTimeout(timer);
    active = selected = null;
    draw();
  }
  function finish() {
    clearTimeout(timer);
    timer = setTimeout(clear, 2000);
  }
  for (const plot of plots) {
    let pointer = null;
    function inspect(stamp,method) {
      clearTimeout(timer);
      active = plot;
      selected = Math.min(end - 60, Math.max(start, Math.round(stamp / 60) * 60));
      draw();
      window.UpwindUsage?.track(plot === plots[0] ? 'tide_height_inspect' : 'tidal_flow_inspect',
        {input_method:method},plot === plots[0] ? 'tide-height-inspect' : 'tidal-flow-inspect');
    }
    function move(event) {
      const rect = plot.getBoundingClientRect();
      inspect(start + (end - start) * (event.clientX - rect.left) / rect.width,'pointer');
    }
    plot.onpointerdown = event => {
      if (!event.isPrimary || event.button !== 0) return;
      pointer = event.pointerId;
      plot.setPointerCapture(pointer);
      move(event);
    };
    plot.onpointermove = event => {
      if (pointer === event.pointerId) move(event);
      else if (event.pointerType === 'mouse' && select('.desktop-nav')) {
        move(event);
        finish();
      }
    };
    plot.onlostpointercapture = () => { pointer = null; finish(); };
    plot.onpointercancel = () => { pointer = null; clear(); };
    plot.onkeydown = event => {
      if (event.key === 'Escape') return clear();
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      const base = selected ?? data.now ?? start;
      inspect({Home:start, End:end, ArrowLeft:base-900, ArrowRight:base+900}[event.key],'keyboard');
      finish();
    };
  }
  document.addEventListener('visibilitychange', clear);
  window.addEventListener('pageshow', event => {
    if (event.persisted) location.reload();
    else draw();
  });
  draw();
  if (data.now !== null) setInterval(draw, 30000);
})();
