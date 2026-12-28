(() => {
  const form = document.querySelector('.date-controls');
  const dialog = form.querySelector('dialog');
  const days = dialog.querySelector('.calendar-days');
  const [previous, next] = dialog.querySelectorAll('.calendar-header button');
  let selected = form.querySelector('time').dateTime;
  const {today, latest} = form.dataset;
  let earliest = form.dataset.earliest;
  const bermuda = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Atlantic/Bermuda', year: 'numeric', month: '2-digit', day: '2-digit'
  });
  const monthName = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC', month: 'long', year: 'numeric'
  });
  const dayName = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC', dateStyle: 'full'
  });

  // Use UTC for calendar arithmetic only. Each cell represents a Bermuda civil date.
  const iso = date => date.toISOString().slice(0, 10);
  const available = date => date >= (earliest || today) && date <= latest;
  let month;

  function renderMonth() {
    const first = iso(month);
    const nextMonth = new Date(Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + 1, 1));
    previous.disabled = first <= (earliest || today);
    next.disabled = iso(nextMonth) > latest;
    dialog.querySelector('#calendar-month').textContent = monthName.format(month);
    days.replaceChildren();
    for (let date = new Date(month); date < nextMonth; date.setUTCDate(date.getUTCDate() + 1)) {
      const value = iso(date);
      const button = document.createElement('button');
      button.type = earliest ? 'button' : 'submit';
      button.name = 'date';
      button.value = value;
      button.textContent = date.getUTCDate();
      button.disabled = !available(value);
      button.setAttribute('aria-label', dayName.format(date));
      button.setAttribute('aria-pressed', String(value === selected));
      if (value === today) button.setAttribute('aria-current', 'date');
      if (value === first) button.style.gridColumnStart = date.getUTCDay() + 1;
      days.append(button);
    }
  }

  function shiftMonth(delta) {
    month.setUTCMonth(month.getUTCMonth() + delta);
    renderMonth();
    const active = delta > 0 ? next : previous;
    if (active.disabled) days.querySelector('button:enabled').focus();
  }

  // Refresh the server's date window on rollover, including when iOS resumes a suspended page.
  function checkDay() {
    const parts = Object.fromEntries(bermuda.formatToParts(new Date()).map(p => [p.type, p.value]));
    const current = [parts.year, parts.month, parts.day].join('-');
    if (current === today) return true;
    const url = new URL(location.href);
    if (selected < current) url.searchParams.delete('date');
    location.replace(url);
    return false;
  }

  form.querySelector('.calendar').onclick = () => {
    if (earliest) {
      earliest = form.dataset.earliest;
      selected = form.querySelector('time').dateTime;
    }
    else if (!checkDay()) return;
    month = new Date(selected.slice(0, 7) + '-01');
    renderMonth();
    dialog.showModal();
    (days.querySelector('[aria-pressed="true"]') || days.querySelector("button:enabled"))?.focus();
  };
  previous.onclick = () => shiftMonth(-1);
  next.onclick = () => shiftMonth(1);
  dialog.querySelector('.calendar-close').onclick = () => dialog.close();
  if (earliest) {
    days.onclick = event => {
      if (!event.target.matches('button:enabled')) return;
      form.dispatchEvent(new CustomEvent('choose-date', {detail:event.target.value}));
      dialog.close();
    };
    return;
  }
  form.addEventListener('submit', event => {
    if (!event.submitter || !available(event.submitter.value) || !checkDay()) event.preventDefault();
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) checkDay();
  });
  window.addEventListener('pageshow', checkDay);
  setInterval(checkDay, 15000);
})();
