(() => {
  const nav = document.querySelector('.lt-bottom');
  if (!nav) return;
  const date = nav.querySelector('.lt-date');
  const format = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Atlantic/Bermuda', weekday: 'short', day: 'numeric', month: 'short', year: 'numeric'
  });
  const wide = matchMedia('(min-width: 1000px) and (min-height: 551px)');
  let dateTimer;
  function update() {
    nav.classList.toggle('desktop-nav', wide.matches);
    clearTimeout(dateTimer);
    if (!wide.matches || document.hidden) return;
    const now = new Date();
    date.textContent = format.format(now);
    dateTimer = setTimeout(update, 60000 - now.getTime() % 60000);
  }
  update();
  wide.addEventListener('change', update);
  window.addEventListener('pageshow', update);
  document.addEventListener('visibilitychange', update);

  const menu = document.getElementById('lt-more');
  const trigger = document.getElementById('lt-more-open');
  const close = document.getElementById('lt-more-close');
  if (document.querySelector('.secondary-page, .live-winds-map')) {
    trigger.onclick = () => menu.showModal();
    close.onclick = () => menu.close();
    menu.addEventListener('click', event => {
      if (event.target === menu || event.target.closest('[data-install-open]')) menu.close();
    });
  }
  menu.addEventListener('close', () => trigger.focus({preventScroll: true}));
  menu.querySelectorAll('a').forEach(link => link.addEventListener('click', () => menu.close()));
  document.getElementById('install-dialog')?.addEventListener('close', () => trigger.focus({preventScroll: true}));
})();
