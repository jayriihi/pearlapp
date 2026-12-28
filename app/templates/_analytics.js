/* Inline before Google loads: no extra request, consent pings or shared service. */
(function (root) {
  'use strict';
  const MEASUREMENT_ID = 'G-BTFXTC61KN';
  const DISABLE = 'ga-disable-' + MEASUREMENT_ID;
  function excluded(win, doc, config) {
    let local = false, cookie = false;
    try { local = win.localStorage.getItem(config.key) === '1'; } catch (_) {}
    try { cookie = doc.cookie.split(';').some(item => item.trim() === config.cookie + '=1'); } catch (_) {}
    return local || cookie;
  }

  function save(win, doc, config, value) {
    if (value) win[DISABLE] = true;
    let localSaved = false, cookieSaved = false;
    try {
      if (value) win.localStorage.setItem(config.key, '1');
      else win.localStorage.removeItem(config.key);
      localSaved = (win.localStorage.getItem(config.key) === '1') === value;
    } catch (_) {}
    try {
      doc.cookie = config.cookie + '=' + (value ? '1' : '') + '; Path=/; Max-Age=' +
        (value ? '31536000' : '0') + '; SameSite=Lax' + (win.location.protocol === 'https:' ? '; Secure' : '');
      cookieSaved = doc.cookie.split(';').some(item => item.trim() === config.cookie + '=1') === value;
    } catch (_) {}
    const current = excluded(win, doc, config);
    win[DISABLE] = current || (value && !localSaved && !cookieSaved);
    return {excluded: current, saved: current === value && (localSaved || cookieSaved)};
  }

  function boot(win, doc, config) {
    if (win.upwindAnalyticsController) return win.upwindAnalyticsController;
    let initialized = false, departed = false;
    win.dataLayer = win.dataLayer || [];
    win.gtag = function () {
      // A cookie-only exclusion can change while this document is suspended.
      // Recheck before every command, even without focus/storage events.
      if (win.location.pathname === config.url || excluded(win, doc, config)) win[DISABLE] = true;
      if (win[DISABLE]) return false;
      win.dataLayer.push(arguments);
      return true;
    };
    function synchronize(event) {
      win[DISABLE] = win.location.pathname === config.url || excluded(win, doc, config);
      if (!win[DISABLE] && initialized && event?.persisted && departed)
        win.gtag('event','history_navigation',{navigation_source:'history_restore'});
      if (win[DISABLE] || initialized) return;
      initialized = true;
      win.gtag('js', new Date());
      win.gtag('config', MEASUREMENT_ID);
      const script = doc.createElement('script');
      script.async = true;
      script.src = 'https://www.googletagmanager.com/gtag/js?id=' + MEASUREMENT_ID;
      doc.head.appendChild(script);
    }
    // Registered before Google's listeners, including for restored documents.
    win.addEventListener('pageshow', event => {synchronize(event);departed=false;});
    win.addEventListener('pagehide', () => {departed=true;});
    win.addEventListener('focus', synchronize);
    win.addEventListener('storage', synchronize);
    doc.addEventListener('visibilitychange', () => {
      if (!doc.hidden) synchronize();
    });
    function openPreferences() {
      const target = new URL(config.url, win.location.href);
      target.searchParams.set('return_to', win.location.pathname + win.location.search + win.location.hash);
      win.location.assign(target.href);
    }
    let taps = 0, previousTap = 0;
    doc.addEventListener('click', event => {
      if (!event.target.closest || !event.target.closest('#install-title')) return;
      const now = Date.now();
      taps = now - previousTap < 1000 ? taps + 1 : 1;
      previousTap = now;
      if (taps === 5) { taps = 0; openPreferences(); }
    });
    doc.addEventListener('keydown', event => {
      if (event.ctrlKey && event.altKey && event.shiftKey && event.code === 'KeyA' && !event.repeat
          && !event.target.closest('input, textarea, [contenteditable="true"]')) {
        event.preventDefault(); openPreferences();
      }
    });
    win.upwindAnalyticsController = {synchronize};
    synchronize();
    return win.upwindAnalyticsController;
  }

  function preferences(win, doc, config) {
    const status = doc.getElementById('analytics-status');
    const toggle = doc.getElementById('analytics-toggle');
    const error = doc.getElementById('analytics-save-error');
    function render() {
      const off = excluded(win, doc, config);
      status.textContent = off ? 'Analytics excluded for this browser/app.' : 'Analytics tracking enabled for this browser/app.';
      toggle.textContent = off ? 'Enable analytics tracking' : 'Exclude this browser/app';
      toggle.disabled = false;
    }
    // This page never calls boot(), loads Google, or emits events.
    win[DISABLE] = true;
    toggle.addEventListener('click', () => {
      const result = save(win, doc, config, !excluded(win, doc, config));
      win[DISABLE] = true;
      render();
      error.hidden = result.saved;
      error.textContent = result.saved ? '' : 'Your browser could not save this change. The requested preference is not confirmed for future pages. Allow local storage or cookies and try again.';
    });
    win.addEventListener('pageshow', render);
    win.addEventListener('focus', render);
    win.addEventListener('storage', render);
    doc.addEventListener('visibilitychange', () => { if (!doc.hidden) render(); });
    render();
  }
  const api = {boot, preferences, excluded, save, MEASUREMENT_ID, DISABLE};
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.UpwindAnalytics = api;
})(typeof window === 'undefined' ? globalThis : window);
