/* Lifecycle checks only: no polling, provider requests or chart reconstruction. */
(function (root) {
  'use strict';
  const DOCUMENT_AGE = 600, CURRENT_AGE = 1800, RETRY_COOLDOWN = 60;
  const KEY = 'upwind:activity:resume:v1';

  function startResumeFreshness(win, doc, config) {
    if (!config || !Number.isFinite(config.rendered_at)) return;
    // Align to the server's clock; device timezone/clock offsets must not turn
    // freshly rendered pages into old ones. Date elapsed time includes suspension.
    const clientStart = win.Date.now();
    const now = () => config.rendered_at + (win.Date.now() - clientStart) / 1000;
    let scheduled = false, pending = false, storage, storageAvailable = true;
    function read() {
      const text = storage.getItem(KEY);
      if (text === null) return null;
      const record = JSON.parse(text);
      if (!record || !Number.isFinite(record.attemptedAt) || !Number.isFinite(record.retryAfter)) throw Error('Invalid retry guard');
      return record;
    }
    function save(record) {
      try {
        const text = JSON.stringify(record);
        storage.setItem(KEY, text);
        if (storage.getItem(KEY) !== text) throw Error('Retry guard not persisted');
        return true;
      } catch (_) { storageAvailable = false; return false; }
    }
    try {
      storage = win.sessionStorage;
      const record = read();
      if (record?.awaitingResult) save({...record, awaitingResult: false,
        retryAfter: Math.max(record.retryAfter, now() + RETRY_COOLDOWN)});
    } catch (_) { storageAvailable = false; }

    function check() {
      scheduled = false;
      if (win.pearlHomeResumeNavigation?.claimNavigation()) return;
      if (pending || win.pearlRefreshPending || !storageAvailable ||
          doc.visibilityState !== 'visible' || win.navigator.onLine === false) return;
      const time = now(), age = time - config.rendered_at;
      const expired = config.current_available && Number.isFinite(config.current_valid_at) &&
        time - config.current_valid_at > CURRENT_AGE;
      if (!(age >= DOCUMENT_AGE || expired || (!config.current_available && age >= RETRY_COOLDOWN))) return;
      if (Number.isFinite(config.retry_at) && time < config.retry_at) return;
      let record;
      try { record = read(); } catch (_) { storageAvailable = false; return; }
      if (record && time < record.retryAfter) return;
      if (!save({attemptedAt: time, retryAfter: time + RETRY_COOLDOWN, awaitingResult: true})) return;
      pending = true;
      win.refreshPearlPage();
    }
    function schedule() {
      if (scheduled || pending) return;
      scheduled = true;
      // Coalesce iOS visibility/pageshow/focus bursts after visibility settles.
      win.setTimeout(check, 0);
    }
    doc.addEventListener('visibilitychange', () => { if (doc.visibilityState === 'visible') schedule(); });
    ['pageshow', 'focus', 'online'].forEach(event => win.addEventListener(event, schedule));
    return {check};
  }
  if (typeof module === 'object' && module.exports) module.exports = {startResumeFreshness, KEY};
  if (root.document) root.document.addEventListener('DOMContentLoaded', () => {
    const element = root.document.getElementById('activity-forecast-config');
    if (element) startResumeFreshness(root, root.document, JSON.parse(element.textContent).freshness);
  });
})(typeof window === 'undefined' ? globalThis : window);
