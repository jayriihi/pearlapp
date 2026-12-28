'use strict';
const ReplayClock = (() => {
  const formatter = new Intl.DateTimeFormat('en-GB', {
    timeZone:'Atlantic/Bermuda', year:'numeric', month:'2-digit', day:'2-digit',
    hour:'2-digit', minute:'2-digit', hourCycle:'h23'
  });
  const pad = n => String(n).padStart(2, '0');
  function wall(stamp) {
    const parts = Object.fromEntries(formatter.formatToParts(stamp).map(p => [p.type,p.value]));
    return parts.year + '-' + parts.month + '-' + parts.day + 'T' + parts.hour + ':' + parts.minute;
  }
  function instants(value) {
    // Bermuda uses UTC-3 and UTC-4. Round-trip to detect skipped and repeated times.
    const utc = Date.parse(value + 'Z');
    if (!Number.isFinite(utc)) return [];
    return [3,4].map(hours => utc + hours * 3600000).filter(t => wall(t) === value);
  }
  function nextDay(date) {
    return new Date(Date.parse(date) + 86400000).toISOString().slice(0,10);
  }
  function finish(start, fold, minutes) {
    const stamp = instants(start)[fold];
    if (stamp === undefined) return null;
    const end = stamp + minutes * 60000;
    const value = wall(end);
    return {value, fold:instants(value).indexOf(end), end};
  }
  function duration(start, fold, finishTime, overnight, endFold) {
    const date = start.slice(0,10);
    const end = (overnight ? nextDay(date) : date) + 'T' + finishTime;
    return (instants(end)[endFold] - instants(start)[fold]) / 60000;
  }
  return {pad, wall, instants, finish, duration};
})();

if (typeof module !== 'undefined') module.exports = ReplayClock;
else {
  const el = id => document.getElementById(id);
  const menu = el('lt-more');
  el('lt-more-open').onclick = () => menu.showModal();
  el('lt-more-close').onclick = () => menu.close();
  document.querySelector('[data-install-open]')?.addEventListener('click', () => menu.close());
  const form = el('replay-form');
  if (form) {
    const clock = ReplayClock;
    const dates = form.querySelector('.date-controls');
    const date = dates.querySelector('time');
    const start = el('start'), finish = el('finish'), overnight = el('overnight');
    const first = el('start-fold').querySelector('input');
    const second = el('finish-fold').querySelector('input');
    const presets = form.querySelectorAll('.presets button');
    const now = Number(form.dataset.now) * 1000;
    const loaded = performance.now();
    const initialStation = el('station').value;
    const coverage = el('coverage').textContent;
    const status = document.querySelector('.lt-status');
    const earliest = dates.dataset.earliest;
    const yesterday = new Date(Date.parse(dates.dataset.today) - 86400000).toISOString().slice(0,10);
    const wallStart = () => date.dateTime + 'T' + start.value;
    let minutes = 0;
    function showDate(value) {
      date.dateTime = value;
      date.textContent = new Date(value).toLocaleDateString('en-GB', {
        timeZone:'UTC', weekday:'short', day:'numeric', month:'short', year:'numeric'
      });
      for (const button of [el('today'),el('yesterday')]) {
        const active = value === (button.id === 'today' ? dates.dataset.today : yesterday);
        button.setAttribute('aria-pressed',active);
        if (active) button.setAttribute('aria-current','date');
        else button.removeAttribute('aria-current');
      }
    }
    function validate() {
      const startTimes = clock.instants(wallStart());
      const end = clock.finish(wallStart(), Number(first.checked), minutes);
      let error = '';
      if (!start.value) error = 'Choose a start time.';
      else if (!startTimes.length || !Number.isFinite(minutes)) error = 'This time is skipped when Bermuda clocks change.';
      else if (minutes < 1 || minutes > 775) error = 'Choose a duration from 1 minute to 12 h 55 min.';
      else if (!finish.value) error = 'Choose a finish time.';
      else if (end.end > now + performance.now() - loaded) error = 'Choose a finish time in the past.';
      el('validation').textContent = error;
      el('validation').hidden = !error;
      return !error;
    }
    function update(fromFinish = false) {
      const startTimes = clock.instants(wallStart());
      el('start-fold').hidden = startTimes.length < 2;
      if (startTimes.length < 2) first.checked = false;
      if (fromFinish) {
        const finishDate = overnight.checked ? clock.nextDay(date.dateTime) : date.dateTime;
        const finishTimes = clock.instants(finishDate + 'T' + finish.value);
        el('finish-fold').hidden = finishTimes.length < 2;
        if (finishTimes.length < 2) second.checked = false;
        minutes = clock.duration(wallStart(), Number(first.checked), finish.value,
                                 overnight.checked, Number(second.checked));
      }
      const end = clock.finish(wallStart(), Number(first.checked), minutes);
      if (end && minutes > 0 && minutes <= 775) {
        finish.value = end.value.slice(11);
        overnight.checked = end.value.slice(0,10) !== date.dateTime;
        second.checked = end.fold === 1;
        el('finish-fold').hidden = clock.instants(end.value).length < 2;
      } else if (!fromFinish) {
        finish.value = '';
        el('finish-fold').hidden = true;
      }
      el('next-day').hidden = !overnight.checked && finish.value > start.value;
      document.querySelector('.day-options').hidden = [...document.querySelectorAll('.day-options label')].every(l => l.hidden);
      const valid = minutes > 0 && minutes <= 775;
      const h = Math.floor(minutes / 60), m = minutes % 60;
      el('elapsed').textContent = valid ? [h ? h + ' h' : '',m ? m + ' min' : ''].join(' ').trim() : '—';
      form.elements.sessiondatetime.value = wallStart();
      form.elements.duration.value = valid ? h + ':' + clock.pad(m) : '';
      form.elements.fold.value = Number(first.checked);
      if (valid) {
        el('hours').value = h;
        el('minutes').value = m;
      }
      for (const button of presets) {
        const active = Number(button.value) === minutes;
        button.setAttribute('aria-pressed',active);
        if (active) button.setAttribute('aria-current','true');
        else button.removeAttribute('aria-current');
      }
      validate();
    }
    function chooseDate(value) {
      showDate(value);
      update();
    }
    el('today').onclick = () => chooseDate(dates.dataset.today);
    el('yesterday').onclick = () => chooseDate(yesterday);
    dates.addEventListener('choose-date', event => chooseDate(event.detail));
    el('station').onchange = () => {
      const same = el('station').value === initialStation;
      if (status) status.hidden = !same;
      el('source').textContent = el('station').value === 'model' ? 'Estimate' : 'Observed';
      el('coverage').textContent = same ? coverage : 'Up to 8,064 rows · About 4 weeks at 5 min intervals';
      dates.dataset.earliest = same ? earliest : new Date(Date.parse(dates.dataset.today) - 28 * 86400000).toISOString().slice(0,10);
    };
    start.onchange = first.onchange = () => update();
    finish.onchange = () => {
      second.checked = false;
      overnight.checked = finish.value < start.value;
      const options = clock.instants(date.dateTime + 'T' + finish.value);
      if (options.length === 2 && options[0] <= clock.instants(wallStart())[Number(first.checked)]) {
        second.checked = true;
        overnight.checked = false;
      }
      update(true);
    };
    overnight.onchange = second.onchange = () => update(true);
    for (const button of presets) button.onclick = () => {
      minutes = Number(button.value);
      update();
    };
    el('custom').onclick = () => {
      const fields = el('custom-fields');
      fields.hidden = !fields.hidden;
      el('custom').setAttribute('aria-expanded', !fields.hidden);
    };
    el('hours').onchange = el('minutes').onchange = () => {
      minutes = Number(el('hours').value) * 60 + Number(el('minutes').value);
      update();
    };
    form.addEventListener('submit', event => {
      if (!validate()) event.preventDefault();
    });
    const [hours, mins] = form.elements.duration.value.split(':').map(Number);
    minutes = hours * 60 + mins;
    if (!Number.isFinite(minutes)) minutes = 0;
    first.checked = form.elements.fold.value === '1';
    chooseDate(date.dateTime);
    if (![30,60,90,120].includes(minutes)) el('custom').click();
  }
}
