/* Installed Live Winds navigation; one analytics signal per actual automatic return. */
(function (root) {
  'use strict';
  const NAVIGATION_GRACE_MS = 120 * 1000;
  const KEY = 'upwind:pearl:background-navigation:v1';

  function isStandalone(win) {
    if (win.navigator?.standalone === true) return true;
    try { return win.matchMedia?.('(display-mode: standalone)').matches === true; }
    catch (_) { return false; }
  }
  function isExempt(path) {
    const page = path.replace(/\/$/, '') || '/';
    return ['/', '/home', '/wind-map', '/graph_3hr', '/graph_8hr'].includes(page) || /^\/winds\/\d+$/.test(page);
  }
  function start(win, doc, destination) {
    if (!isStandalone(win)) return null;
    if (win.pearlHomeResumeNavigation) return win.pearlHomeResumeNavigation;
    let memory = null, leaving = false, scheduled = false, pending = false, storageAvailable = true;
    const page = () => win.location.pathname + win.location.search + win.location.hash;
    function write(record) {
      memory = record;
      if (!storageAvailable) return;
      try {
        if (record) win.sessionStorage.setItem(KEY, JSON.stringify(record));
        else win.sessionStorage.removeItem(KEY);
      } catch (_) { storageAvailable = false; /* Use memory in this document. */ }
    }
    function read() {
      if (!storageAvailable) return memory;
      try {
        const text = win.sessionStorage.getItem(KEY);
        if (text === null) return null;
        const record = JSON.parse(text);
        if (record && Number.isFinite(record.backgroundedAt) && record.backgroundedAt >= 0 && typeof record.page === 'string') return record;
        write(null);
        return null;
      } catch (_) { storageAvailable = false; return memory; }
    }
    function background() {
      if (leaving || pending) return;
      const previous = read();
      // Repeated hidden events must not restart the time-away interval.
      if (previous && previous.page === page()) { memory = previous; return; }
      write({backgroundedAt: win.Date.now(), page: page()});
    }
    function claimNavigation() {
      if (pending) return true;
      if (leaving || doc.visibilityState !== 'visible') return false;
      const record = read();
      if (!record) return false;
      // Consume before any action: later focus/pageshow events cannot repeat it.
      write(null);
      if (record.page !== page() || win.Date.now() - record.backgroundedAt < NAVIGATION_GRACE_MS || isExempt(win.location.pathname)) return false;
      pending = true;
      try {
        win.gtag?.('event','pwa_navigation',{destination:'wind',navigation_source:'pwa_resume'});
      } catch (_) { /* Analytics must never change the return behaviour. */ }
      win.location.replace(destination);
      return true;
    }
    function schedule() {
      if (scheduled || pending) return;
      scheduled = true;
      win.setTimeout(() => { scheduled = false; claimNavigation(); }, 0);
    }
    win.pearlHomeResumeNavigation = {claimNavigation};
    doc.addEventListener('visibilitychange', () => {
      if (doc.visibilityState === 'hidden') background();
      else if (doc.visibilityState === 'visible') schedule();
    });
    // Navigating to another document (including history) is not app absence.
    // Handle either pagehide/visibilitychange ordering used by browsers.
    win.addEventListener('pagehide', () => { leaving = true; write(null); });
    win.addEventListener('pageshow', () => {
      // An older same-document history entry can restore a frame that already
      // navigated automatically. Release its old pending flag only after a real
      // departure, not for overlapping resume events during navigation.
      if (leaving) pending = false;
      leaving = false;
      schedule();
    });
    win.addEventListener('focus', schedule);
    if (doc.visibilityState === 'hidden') background();
    else claimNavigation(); // Best effort when iOS restores the URL and tab storage.
    return win.pearlHomeResumeNavigation;
  }
  const api = {start, isStandalone, isExempt, NAVIGATION_GRACE_MS, KEY};
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PearlHomeResume = api;
})(typeof window === 'undefined' ? globalThis : window);
