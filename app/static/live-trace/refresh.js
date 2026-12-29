/* Live Trace only: in-place refresh, resume cooldown and one-finger pull gesture. */
(function(root) {
  'use strict';
  const FIVE = 300000, DEBOUNCE = 3000, TIMEOUT = 25000, THRESHOLD = 90;

  function createController(win, doc, options) {
    const key = 'pearl_auto_refresh:live-trace:' + options.station;
    let flight = null, abort = null, scheduled = false, storageAvailable = true;
    let manualAfter = 0, manualAfterWall = 0, leaving = false, deadline = 0, expire = null;
    function read() {
      const raw = win.sessionStorage.getItem(key);
      if (raw === null) return null;
      const value = JSON.parse(raw);
      if (!value || !Number.isFinite(value.attemptedAt) || !Number.isFinite(value.retryAfter)) throw new Error('Invalid cooldown');
      return value;
    }
    function save(value) {
      try {
        const raw = JSON.stringify(value);win.sessionStorage.setItem(key,raw);
        if (win.sessionStorage.getItem(key) !== raw) throw new Error('Blocked storage');
      } catch (_) {storageAvailable = false;}
    }
    try {
      const previous = read();
      if (previous?.awaitingResult) save({...previous,retryAfter:Math.max(previous.retryAfter,win.Date.now()+FIVE),awaitingResult:false});
    } catch (_) {storageAvailable = false;}

    function canRefresh() {return !flight && !win.pearlRefreshPending && !leaving && (win.performance.now() >= manualAfter || win.Date.now() >= manualAfterWall);}
    function refresh(source='button') {
      if (flight) return flight;
      const automatic = source === 'automatic', started = win.Date.now();
      if (win.pearlRefreshPending || leaving || (!automatic && !canRefresh())) return Promise.resolve(false);
      if (automatic) {
        if (options.canAutoRefresh && !options.canAutoRefresh()) return Promise.resolve(false);
        if (!storageAvailable || doc.visibilityState !== 'visible' || win.navigator.onLine === false) return Promise.resolve(false);
        try {
          const record = read(), observed = options.observationMs();
          if ((Number.isFinite(observed) && started-observed < FIVE) || (record && started < record.retryAfter)) return Promise.resolve(false);
        } catch (_) {storageAvailable = false;return Promise.resolve(false);}
      }
      save({attemptedAt:started,retryAfter:started+FIVE,awaitingResult:false});
      if (automatic && !storageAvailable) return Promise.resolve(false);
      win.pearlRefreshPending = true;abort = new win.AbortController();deadline = started+TIMEOUT;
      options.state(true,source);
      let timeout;
      const expired = new Promise((_,reject) => {
        expire = () => {abort?.abort();reject(new Error('Refresh timed out'));};
        timeout = win.setTimeout(expire,TIMEOUT);
      });
      flight = Promise.resolve().then(async () => {
        try {
          const response = await Promise.race([win.fetch(options.url,{signal:abort.signal,cache:'no-store',headers:{Accept:'application/json'}}),expired]);
          if (!response.ok) throw new Error('Station unavailable');
          const payload = await Promise.race([response.json(),expired]);
          if (leaving) return false;
          const outcome = options.apply(payload, source);
          options.result(outcome,source);return true;
        } catch (_) {
          if (!leaving) options.result('failed',source);
          return false;
        } finally {
          win.clearTimeout(timeout);expire = null;abort = null;flight = null;
          manualAfter = win.performance.now()+DEBOUNCE;manualAfterWall = win.Date.now()+DEBOUNCE;win.pearlRefreshPending = false;
          if (storageAvailable) save({attemptedAt:started,retryAfter:Math.max(started+FIVE,win.Date.now()+FIVE),awaitingResult:false});
          options.state(false,source);
          planCheck();
        }
      });
      return flight;
    }
    // Desktop only. Keep a single wake-up, aligned to the reporting cycle
    // and the same cooldown used by resume and manual requests.
    let wakeup;
    function planCheck() {
      if (!options.desktop) return;
      win.clearTimeout(wakeup);
      if (!options.desktop.matches || leaving || doc.visibilityState !== 'visible' ||
          !storageAvailable || win.navigator.onLine === false || flight) return;
      const now = win.Date.now();
      const observed = options.observationMs();
      let retryAfter;
      try { retryAfter = read()?.retryAfter || 0; }
      catch (_) { storageAvailable = false; return; }
      const due = Math.max(retryAfter, Number.isFinite(observed) ? observed + FIVE : 0);
      // A held inspection or a busy refresh can make an overdue check wait.
      wakeup = win.setTimeout(schedule, Math.max(1000, due - now));
    }
    function check() {
      scheduled = false;
      if (doc.visibilityState !== 'visible' || leaving) return;
      if (flight) {if (win.Date.now() >= deadline) expire?.();return;}
      refresh('automatic');
      planCheck();
    }
    function schedule() {if (!scheduled) {scheduled = true;win.setTimeout(check,0);}}
    doc.addEventListener('visibilitychange',() => {
      if (doc.visibilityState === 'visible') schedule();
      else win.clearTimeout(wakeup);
    });
    options.desktop?.addEventListener('change', planCheck);
    win.addEventListener('pageshow',() => {leaving = false;schedule();});
    win.addEventListener('focus',schedule);win.addEventListener('online',schedule);
    win.addEventListener('pagehide',() => {leaving = true;win.clearTimeout(wakeup);abort?.abort();});
    schedule();
    return {refresh,canRefresh,get pending() {return !!flight;}};
  }

  function attachPull(win, doc, options) {
    let gesture = null;
    const atTop = () => win.scrollY <= 1 && (doc.scrollingElement?.scrollTop || 0) <= 1;
    function cancel() {if (gesture) {gesture = null;options.progress(0,false);}}
    function excluded(target) {
      if (!target?.closest || target.closest('canvas,a,button,select,input,textarea,summary,dialog,[contenteditable],[role="slider"]')) return true;
      if (doc.querySelector('dialog[open]')) return true;
      for (let node = target; node && node !== doc.body; node = node.parentElement) {
        if (node.scrollHeight > node.clientHeight+1 && /auto|scroll/.test(win.getComputedStyle(node).overflowY)) return true;
      }
      return false;
    }
    doc.documentElement.classList.add('lt-pull-root');
    doc.addEventListener('touchstart',event => {
      cancel();
      if (event.touches.length !== 1 || !atTop() || !options.canRefresh() || excluded(event.target) ||
          (win.visualViewport && win.visualViewport.scale > 1.01)) return;
      const touch = event.touches[0];gesture = {id:touch.identifier,x:touch.clientX,y:touch.clientY,distance:0,active:false};
    },{passive:true});
    doc.addEventListener('touchmove',event => {
      if (!gesture) return;
      const touch = Array.from(event.touches).find(t => t.identifier === gesture.id);
      if (!touch || event.touches.length !== 1 || !atTop()) {cancel();return;}
      const dx = touch.clientX-gesture.x,dy = touch.clientY-gesture.y;
      if (dy < -6 || (Math.abs(dx) > 6 && Math.abs(dx) > Math.abs(dy))) {cancel();return;}
      if (dy <= 0 || dy < Math.abs(dx)) return;
      // Cancel the first downward move, before Safari can claim native refresh.
      // Every other scroll/chart/control gesture keeps its normal event path.
      if (!event.cancelable) {cancel();return;}
      event.preventDefault();gesture.distance = dy;gesture.active = dy >= 8;
      options.progress(gesture.active ? Math.min(64,dy*.5) : 0,dy >= THRESHOLD);
    },{passive:false});
    doc.addEventListener('touchend',event => {
      if (!gesture || !Array.from(event.changedTouches).some(t => t.identifier === gesture.id)) return;
      const ready = gesture.active && gesture.distance >= THRESHOLD && atTop() && options.canRefresh();
      cancel();if (ready) options.refresh('pull');
    },{passive:true});
    doc.addEventListener('touchcancel',cancel,{passive:true});
    doc.addEventListener('visibilitychange',() => {if (doc.visibilityState === 'hidden') cancel();});
    win.addEventListener('pagehide',cancel);
    return {cancel};
  }
  const api = {createController,attachPull,THRESHOLD,TIMEOUT,DEBOUNCE};
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.LiveTraceRefresh = api;
})(typeof window === 'undefined' ? globalThis : window);
