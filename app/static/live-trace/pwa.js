/* Redesigned Live Winds lifecycle; root scope in production, isolated preview locally. */
(function(root) {
  'use strict';
  const KEY = 'upwind:live-trace:pwa-background:v1';
  const GRACE = 120000;
  function isStandalone(win) {
    if (win.navigator.standalone === true) return true;
    try {return win.matchMedia('(display-mode: standalone)').matches === true;} catch (_) {return false;}
  }
  function start(win,doc,config) {
    if (!isStandalone(win)) return null;
    doc.documentElement?.classList?.add('lt-standalone');
    if (win.liveTracePwaNavigation) return win.liveTracePwaNavigation;
    let memory = null, leaving = false, pending = false, scheduled = false, storageAvailable = true;
    const page = () => win.location.pathname + win.location.search + win.location.hash;
    function save(value) {
      memory = value;
      if (!storageAvailable) return;
      try {if (value) win.sessionStorage.setItem(KEY,JSON.stringify(value));else win.sessionStorage.removeItem(KEY);} catch (_) {storageAvailable = false;}
    }
    function read() {
      if (!storageAvailable) return memory;
      try {
        const encoded = win.sessionStorage.getItem(KEY);
        if (encoded === null) return null;
        const record = JSON.parse(encoded);
        if (record && typeof record.page === 'string' && Number.isFinite(record.at) && record.at >= 0) return record;
        save(null);
      } catch (_) {storageAvailable = false; /* A retained document can still use memory. */}
      return memory;
    }
    function claimNavigation() {
      if (pending) return true;
      if (leaving || doc.visibilityState !== 'visible') return false;
      const record = read();save(null);
      if (!record || record.page !== page() || win.Date.now() - record.at < GRACE) return false;
      // Live history variants retain their station/period and existing freshness.
      if (/^\/live-trace\/(1|3|8)$/.test(win.location.pathname)) return false;
      pending = true;
      try {
        win.UpwindUsage?.track('pwa_navigation',{destination:'wind',navigation_source:'pwa_resume'});
      } catch (_) { /* Analytics cannot affect installed navigation. */ }
      win.location.replace(config.start_url);return true;
    }
    function schedule() {
      if (scheduled || pending) return;
      scheduled = true;win.setTimeout(() => {scheduled = false;claimNavigation();},0);
    }
    function background() {
      if (leaving || pending) return;
      const previous = read();
      if (previous?.page === page()) return;
      save({page:page(),at:win.Date.now()});
    }
    // Existing tools have their own production manifests/resume logic. Keep them
    // outside this installed window rather than changing those shared pages.
    doc.querySelectorAll('a[href]').forEach(link => {
      const url = new URL(link.href,win.location.href);
      if (url.origin === win.location.origin && !url.pathname.startsWith(config.scope)) {
        link.target = '_blank';link.rel = 'noopener noreferrer';
        link.setAttribute('aria-label',link.textContent.trim() + ', opens in browser');
      }
    });
    doc.addEventListener('visibilitychange',() => {if (doc.visibilityState === 'hidden') background();else schedule();});
    win.addEventListener('focus',schedule);
    win.addEventListener('pagehide',() => {leaving = true;save(null);});
    win.addEventListener('pageshow',() => {if (leaving) pending = false;leaving = false;schedule();});
    win.liveTracePwaNavigation = {claimNavigation};
    if (doc.visibilityState === 'hidden') background();else claimNavigation();
    return win.liveTracePwaNavigation;
  }
  const api = {start,isStandalone,KEY,GRACE};
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    root.LiveTracePwa = api;
    const element = root.document.getElementById('lt-pwa-config');
    if (element) start(root,root.document,JSON.parse(element.textContent));
  }
})(typeof window === 'undefined' ? globalThis : window);
