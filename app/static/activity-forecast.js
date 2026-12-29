/* Preloaded UTC samples: no fetching, polling or browser weather storage. */
(function (root) {
  'use strict';
  const BERMUDA = 'Atlantic/Bermuda';
  const configs = {
    dew: {field: 'dew_point', label: 'Dew Point (°F)', tooltipLabel: 'Dew Point', unit: '°F', color: '#1f2933', title: 'Dew point (°F)'},
    temp: {field: 'temp', label: 'Temperature (°F)', tooltipLabel: 'Temperature', unit: '°F', color: '#efbe83', title: 'Temperature (°F)'},
    humidity: {field: 'humidity', label: 'Relative Humidity (%)', tooltipLabel: 'Humidity', unit: '%', color: '#60d8f3', title: 'Relative humidity (%)'},
  };
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  function valid(value, metric) {
    return finite(value) && (metric === 'humidity' ? value >= 0 && value <= 100 : Math.abs(value) <= 200);
  }
  const series = (points, metric) => points.map(point => {
    const value = point[configs[metric].field];
    return valid(value, metric) ? value : null;
  });

  // Use all supplied samples, independently of the number of ticks that fit.
  function axisBounds(values, metric) {
    if (metric === 'dew') return {min: 45, max: 85, stepSize: 5};
    const data = values.filter(value => valid(value, metric));
    if (!data.length) return null;
    const low = Math.min(...data), high = Math.max(...data);
    const midpoint = (low + high) / 2;
    if (metric === 'humidity') {
      const lower = Math.max(0, 10 * Math.floor((low - 1) / 10));
      const upper = Math.min(100, 10 * Math.ceil((high + 1) / 10));
      const span = Math.max(40, upper - lower);
      const centered = 10 * Math.round((midpoint - span / 2) / 10);
      const min = Math.max(0, upper - span, Math.min(100 - span, lower, centered));
      return {min, max: min + span, stepSize: 10};
    }
    for (const increment of [5, 1]) {
      const center = Math.round(midpoint / increment) * increment;
      if (center - 5 <= low - .5 && center + 5 >= high + .5) {
        return {min: center - 5, max: center + 5, stepSize: 1};
      }
    }
    const stepSize = high - low < 18 ? 2 : high - low < 42 ? 5 : 10;
    return {
      min: stepSize * Math.floor((low - 1) / stepSize),
      max: stepSize * Math.ceil((high + 1) / stepSize),
      stepSize
    };
  }
  const hasData = points => Object.keys(configs).some(metric => series(points, metric).some(value => value !== null));
  function forecastTime(item) {
    const date = new Date(item.timestamp * 1000);
    const format = options => date.toLocaleString('en-US', {timeZone: BERMUDA, ...options});
    return {
      day: format({weekday: 'short'}), date: format({month: 'short', day: 'numeric'}),
      dateKey: format({year: 'numeric', month: '2-digit', day: '2-digit'}),
      hour: format({hour: 'numeric'}), hourNumber: Number(format({hour: 'numeric', hourCycle: 'h23'})),
      tooltip: format({weekday: 'short', year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short'}),
    };
  }
  function tickIndices(times, width, weekly) {
    const interval = width < 520 ? 12 : 6, minimumGap = weekly ? 35 : 52;
    const spacing = Math.max(1, width - 70) / Math.max(1, times.length - 1);
    const candidates = times.map((time, index) => index === 0 || (weekly
      ? time.dateKey !== times[index - 1].dateKey : time.hourNumber % interval === 0) ? index : null).filter(index => index !== null);
    if (weekly && candidates.length > 1 && candidates[1] * spacing < minimumGap) candidates.shift();
    const selected = [];
    candidates.forEach(index => {
      if (!selected.length || (index - selected[selected.length - 1]) * spacing >= minimumGap) selected.push(index);
    });
    return selected;
  }
  function mount(win, doc, Chart, config) {
    const points = {'48h': config.hourly, '7d': config.extended};
    const times = Object.fromEntries(Object.entries(points).map(([key, value]) => [key, value.map(forecastTime)]));
    const available = Object.fromEntries(Object.entries(points).map(([key, value]) => [key, hasData(value)]));
    let duration = '48h';
    if (!available[duration]) duration = available['48h'] ? '48h' : available['7d'] ? '7d' : '48h';
    let metric = 'dew';
    const durationButtons = [...doc.querySelectorAll('[data-duration]')];
    const metricButtons = [...doc.querySelectorAll('[data-metric]')];
    const status = doc.getElementById('forecast-status');
    durationButtons.forEach(button => {
      button.disabled = !available[button.dataset.duration];
      button.setAttribute('aria-disabled', String(button.disabled));
    });
    const comfortBandsPlugin = {id: 'comfortBands', afterLayout(chart) {
      if (!legend) return;
      const area = chart.chartArea;
      const offset = chart.canvas.getBoundingClientRect().top - legend.getBoundingClientRect().top;
      legend.style.setProperty('--legend-top', offset + area.top + 'px');
      legend.style.setProperty('--legend-height', area.height + 'px');
    }, beforeDraw(chart) {
      if (chart.$metric !== 'dew') {
        const {ctx, chartArea: area} = chart;
        if (area) {
          ctx.fillStyle = '#081f2e';
          ctx.fillRect(area.left, area.top, area.width, area.height);
        }
        return;
      }
      const {ctx, chartArea, scales: {y}} = chart;
      if (!chartArea || !y) return;
      config.comfortBands.forEach(band => {
        const from = Math.max(45, band.minimum), to = Math.min(85, band.maximum === null ? 85 : band.maximum);
        if (to <= from) return;
        ctx.fillStyle = band.chart_color || band.color;
        ctx.fillRect(chartArea.left, y.getPixelForValue(to), chartArea.right - chartArea.left, y.getPixelForValue(from) - y.getPixelForValue(to));
      });
    }};
    function major(index) {
      const selected = times[duration];
      return duration === '7d' ? index > 0 && selected[index]?.dateKey !== selected[index - 1]?.dateKey : selected[index]?.hourNumber === 0;
    }
    const legend = doc.querySelector?.('.comfort-legend');
    const chart = new Chart(doc.getElementById('dewPointChart'), {
      type: 'line', data: {labels: points[duration].map(point => point.timestamp), datasets: []},
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        layout: {padding: {top: 6, right: 6}},
        interaction: {intersect: false, mode: 'index'},
        onClick(event, ignored, activeChart) {
          const nearest = activeChart.getElementsAtEventForMode(event, 'nearest', {intersect: true}, false);
          const active = activeChart.tooltip.getActiveElements();
          if (!nearest.length || active.some(point => nearest[0].datasetIndex === point.datasetIndex && nearest[0].index === point.index)) {
            activeChart.tooltip.setActiveElements([], {x: 0, y: 0}); activeChart.update(); return;
          }
          const point = nearest[0], position = activeChart.getDatasetMeta(point.datasetIndex).data[point.index].getProps(['x', 'y'], true);
          activeChart.tooltip.setActiveElements([point], position); activeChart.update();
        },
        scales: {
          x: {offset: false, grid: {
            color: context => context.chart.$metric !== 'dew' ? (major(context.index) ? '#46667a' : '#304e5e66') : major(context.index) ? 'rgba(33,37,41,.24)' : (duration === '7d' ? context.index % 2 === 0 : times[duration][context.index]?.hourNumber % 6 === 0) ? 'rgba(33,37,41,.10)' : 'transparent',
            lineWidth: context => major(context.index) ? 1.25 : 1,
          }, ticks: {color: '#abc2cf', autoSkip: false, maxRotation: 0, font: {size: 12}, callback(value, index) {
            const selected = times[duration], time = selected[index];
            if (!time || !tickIndices(selected, this.chart.width, duration === '7d').includes(index)) return '';
            return duration === '7d' ? [time.day, time.date] : time.hourNumber === 0 || index === 0 ? [time.day, time.hour] : time.hour;
          }}},
          y: {min: 45, max: 85, ticks: {stepSize: 5, color: '#abc2cf', font: {size: 12}, maxTicksLimit: 11},
            title: {display: false, text: configs.dew.title}, grid: {color: 'rgba(33,37,41,.10)'}},
        },
        plugins: {legend: {display: false}, tooltip: {backgroundColor: '#092131', borderColor: '#65818f', borderWidth: 1, displayColors: false, callbacks: {
          title: items => times[duration][items[0].dataIndex].tooltip,
          label: item => `${configs[metric].tooltipLabel}: ${item.raw}${configs[metric].unit}`,
        }}},
      }, plugins: [comfortBandsPlugin],
    });
    function setActive(buttons, property, selected) {
      buttons.forEach(button => {
        const active = button.dataset[property] === selected;
        button.classList.toggle('btn-dark', active); button.classList.toggle('active', active);
        button.classList.toggle('btn-outline-secondary', !active);
        button.setAttribute('aria-pressed', String(active));
      });
    }
    let tooltipDismissTimer = null;
    const touchingPointers = new Set();
    const nativeTouches = new Set();
    let nativeTouchSequence = false;
    function cancelTooltipDismissal() {
      if (tooltipDismissTimer !== null) win.clearTimeout(tooltipDismissTimer);
      tooltipDismissTimer = null;
    }
    function dismissActiveTooltip() {
      cancelTooltipDismissal();
      chart.setActiveElements([]); chart.tooltip.setActiveElements([], {x: 0, y: 0});
    }
    function render(initial = false) {
      const weekly = duration === '7d', settings = configs[metric], values = series(points[duration], metric);
      chart.$metric = metric; chart.$duration = duration;
      chart.data.labels = points[duration].map(point => point.timestamp);
      chart.data.datasets = [{type: 'line', data: values, label: settings.label, borderColor: settings.color,
        backgroundColor: settings.color + '14', fill: metric === 'dew' ? false : 'start',
        borderWidth: 2.5, tension: .28, cubicInterpolationMode: 'monotone',
        pointRadius: values.filter(finite).length === 1 ? 3 : 0, pointHoverRadius: 4, pointHitRadius: 12, spanGaps: false}];
      const y = chart.options.scales.y;
      y.beginAtZero = false; y.title.text = settings.title;
      const bounds = axisBounds(values, metric);
      y.min = bounds?.min;
      y.max = bounds?.max;
      y.ticks.stepSize = bounds?.stepSize;
      y.grid.color = metric === 'dew' ? 'rgba(33,37,41,.10)' : '#304e5e';
      const unit = doc.getElementById('forecast-unit');
      if (unit) unit.textContent = settings.unit;
      const cadence = doc.getElementById('forecast-cadence');
      if (cadence) cadence.textContent = weekly ? '3-hourly' : 'Hourly';
      const wrapper = chart.canvas.parentElement;
      if (wrapper) wrapper.hidden = !values.some(finite);
      doc.getElementById('forecast-heading').textContent = weekly ? '7-day forecast' : '48-hour forecast';
      doc.getElementById('forecast-subtitle').textContent = weekly ? 'Three-hourly conditions' : 'Hourly conditions';
      const count = values.filter(value => value !== null).length;
      status.textContent = !available['48h'] && !available['7d'] ? 'Forecast temporarily unavailable.'
        : !available['7d'] ? 'Seven-day forecast temporarily unavailable. The 48-hour forecast is still available.'
        : count < values.length ? `${count} of ${values.length} ${weekly ? 'three-hourly' : 'hourly'} values available for ${settings.tooltipLabel.toLowerCase()}. Missing values are left blank.` : '';
      status.hidden = !status.textContent;
      setActive(durationButtons, 'duration', duration); setActive(metricButtons, 'metric', metric);
      dismissActiveTooltip(); chart.update(initial ? 'none' : undefined);
    }
    doc.addEventListener('pointerdown', event => {
      if (!chart.canvas.contains(event.target)) { dismissActiveTooltip(); chart.update('none'); }
      else if (event.pointerType === 'touch') {
        if (!touchingPointers.size && !nativeTouches.size) nativeTouchSequence = false;
        cancelTooltipDismissal();
        touchingPointers.add(event.pointerId);
      }
    }, true);
    function scheduleTooltipDismissal() {
      cancelTooltipDismissal();
      tooltipDismissTimer = win.setTimeout(() => {
        tooltipDismissTimer = null;
        dismissActiveTooltip(); chart.update('none');
      }, 2000);
    }
    function releaseTouch(event) {
      if (!touchingPointers.delete(event.pointerId) || touchingPointers.size || nativeTouchSequence) return;
      scheduleTooltipDismissal();
    }
    doc.addEventListener('pointerup', releaseTouch, true);
    doc.addEventListener('pointercancel', releaseTouch, true);
    // Chart.js opens touch tooltips from touchstart/touchmove. Use that same
    // native lifecycle for stationary first taps too, even without pointer events.
    // Keep pointer handling as a fallback; compatibility mouse events must not
    // cancel a touch release's timer or arm a separate desktop-hover timer.
    doc.addEventListener('touchstart', event => {
      if (!chart.canvas.contains(event.target)) { dismissActiveTooltip(); chart.update('none'); return; }
      nativeTouchSequence = true;
      cancelTooltipDismissal();
      Array.from(event.changedTouches).forEach(touch => nativeTouches.add(touch.identifier));
    }, {capture: true, passive: true});
    function releaseNativeTouch(event) {
      let released = false;
      Array.from(event.changedTouches).forEach(touch => { if (nativeTouches.delete(touch.identifier)) released = true; });
      if (!released || nativeTouches.size) return;
      touchingPointers.clear();
      scheduleTooltipDismissal();
    }
    doc.addEventListener('touchend', releaseNativeTouch, {capture: true, passive: true});
    doc.addEventListener('touchcancel', releaseNativeTouch, {capture: true, passive: true});
    metricButtons.forEach(button => button.addEventListener('click', () => {
      const next=button.dataset.metric;
      const changed=next !== metric;
      metric=next;render();
      if(!changed)return;
      try {win.gtag?.('event','forecast_metric_select',{metric,forecast_duration:duration,navigation_source:'user'});} catch (_) {}
    }));
    durationButtons.forEach(button => button.addEventListener('click', () => {
      const next = button.dataset.duration;
      if (next === duration || !available[next]) return;
      duration = next; render();
      try {
        if (typeof win.gtag === 'function') win.gtag('event', 'forecast_duration_select', {forecast_duration: duration, metric});
      } catch (_) { /* Analytics must not affect chart use. */ }
    }));
    render(true);
    return chart;
  }
  if (typeof module === 'object' && module.exports) module.exports = {axisBounds, mount, series, hasData, forecastTime, tickIndices};
  if (root.document) root.document.addEventListener('DOMContentLoaded', () => {
    const config = root.document.getElementById('activity-forecast-config');
    if (config) mount(root, root.document, root.Chart, JSON.parse(config.textContent));
  });
})(typeof window === 'undefined' ? globalThis : window);
