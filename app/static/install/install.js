/* Local installation UI only. No service worker, observation or map state access. */
(function (root) {
  'use strict';
  // Device signals, never viewport width: narrow desktop windows stay desktop.
  // iPadOS can use a Mac UA, so include its multi-touch platform signature.
  function mobilePlatform(win) {
    const nav = win.navigator;
    const ua = nav.userAgent || '';
    if (/iPad|iPhone|iPod/.test(ua)
      || (/Macintosh|MacIntel/.test(ua + ' ' + (nav.platform || '')) && nav.maxTouchPoints > 1)) return 'ios';
    if (/Android/.test(ua)) return 'android';
    return null;
  }
  // Per-origin, per-tab state. Only a reload of this exact route may resume it;
  // normal visits/history navigation discard it. Reloads never extend the TTL.
  function createIntentStore(win, app, route, targets) {
    const key = `upwind-install-intent:v1:${app}`;
    const lifetime = 15 * 60 * 1000;
    const now = () => win.Date.now();
    function clear() { try { win.sessionStorage.removeItem(key); } catch (_) {} }
    function take(allowed) {
      let raw;
      try { raw = win.sessionStorage.getItem(key); } catch (_) { return null; }
      clear();
      if (!allowed || !raw || win.performance?.getEntriesByType?.('navigation')?.[0]?.type !== 'reload') return null;
      try {
        const item = JSON.parse(raw);
        if (item.version !== 1 || item.app !== app || item.route !== route
          || !Object.prototype.hasOwnProperty.call(targets, item.target)
          || !Number.isFinite(item.createdAt) || !Number.isFinite(item.expiresAt)
          || item.createdAt > now() || item.expiresAt <= now()
          || item.expiresAt - item.createdAt !== lifetime
          || ![null, 'ios', 'android', 'target_origin'].includes(item.lastView)) return null;
        return item;
      } catch (_) { return null; }
    }
    function start(target) {
      const createdAt = now();
      return { version: 1, app, route, target, createdAt, expiresAt: createdAt + lifetime, lastView: null };
    }
    function save(item) {
      if (item.expiresAt <= now()) { clear(); return; }
      try { win.sessionStorage.setItem(key, JSON.stringify(item)); } catch (_) {}
    }
    return { take, start, save, clear };
  }
  function createInstallation(win, doc, config) {
    const dialog = doc.getElementById('install-dialog');
    const device = mobilePlatform(win);
    const url = new URL(win.location.href);
    const fromHandoff = url.searchParams.get('install') === '1';
    if (url.searchParams.has('install')) {
      url.searchParams.delete('install');
      win.history.replaceState(win.history.state, '', url.pathname + url.search + url.hash);
    }
    const store = createIntentStore(win, config.app, url.pathname + url.search + url.hash, config.apps);
    const restoredIntent = store.take(!!device && !fromHandoff);
    let intent = null;
    // Hidden in the initial HTML to avoid a desktop flash. Remove the native
    // option on desktop as option[hidden] support varies between browsers.
    doc.querySelectorAll('[data-install-entry]').forEach(entry => {
      if (device) entry.hidden = false;
      else entry.remove();
    });
    if (!device) {
      dialog.remove();
      return { open() {} };
    }
    let target = config.app, opener = null;
    const standalone = () => !!win.navigator.standalone || win.matchMedia('(display-mode: standalone)').matches
      || win.matchMedia('(display-mode: fullscreen)').matches;
    const mode = () => standalone() ? 'standalone' : 'browser';
    function track(event, extra = {}, app = target) {
      try {
        if (typeof win.gtag === 'function') win.gtag('event', event, {
          source_app: config.app, target_app: app, display_mode: mode(), ...extra,
        });
      } catch (_) { /* Analytics must never block installation or navigation. */ }
    }
    const handoff = doc.getElementById('install-handoff');
    const content = doc.getElementById('install-content');
    const selection = doc.getElementById('install-selection');
    const details = doc.getElementById('install-details');
    const title = doc.getElementById('install-target');
    const targetIcon = doc.getElementById('install-target-icon');
    const ios = doc.getElementById('install-ios');
    const android = doc.getElementById('install-android');
    const reassurance = doc.getElementById('install-reassurance');
    const message = doc.getElementById('install-message');
    const help = doc.getElementById('install-help');
    const helpText = doc.getElementById('install-help-text');
    const choices = [...doc.querySelectorAll('[data-install-app]')];
    const choiceIcons = [...doc.querySelectorAll('[data-install-icon]')];
    let iconsLoaded = false;
    function loadIcons() {
      if (iconsLoaded) return;
      choiceIcons.forEach(icon => { icon.src = icon.dataset.installIcon; });
      iconsLoaded = true;
    }
    function clearIntent() { intent = null; store.clear(); }
    function dismiss() {
      clearIntent();
      if (dialog.open) dialog.close();
    }
    function showSelection(restoreFocus = false) {
      clearIntent();
      selection.hidden = false;
      details.hidden = true;
      help.open = false;
      content.scrollTop = 0;
      if (restoreFocus) choices.find(button => button.dataset.installApp === target)?.focus({ preventScroll: true });
    }
    function select(app, record = true, retained = intent) {
      target = app;
      intent = !record && retained?.target === app ? retained : store.start(app);
      if (record) track('install_app_select');
      selection.hidden = true;
      details.hidden = false;
      title.textContent = config.apps[app].name;
      if (targetIcon.getAttribute('src') !== config.apps[app].icon) targetIcon.src = config.apps[app].icon;
      ios.hidden = android.hidden = reassurance.hidden = message.hidden = handoff.hidden = true;
      help.hidden = false;
      help.open = false;
      let type;
      if (app !== config.app) {
        type = 'target_origin';
        message.textContent = `Continue to ${config.apps[app].name}, then follow the steps there.`;
        message.hidden = false;
        const url = new URL(config.apps[app].url, win.location.href);
        url.searchParams.set('install', '1');
        handoff.href = url.href;
        handoff.textContent = `Continue to ${config.apps[app].name}`;
        handoff.hidden = false;
        help.hidden = true;
      } else {
        type = device;
        if (device === 'ios') {
          ios.hidden = false;
          helpText.textContent = 'If Add to Home Screen is unavailable, tap the compass icon at the bottom right to open Safari, then try again.';
        } else {
          android.hidden = false;
          helpText.textContent = "Older browsers may show Install app or Add to Home screen. If the options are missing, try Chrome.";
        }
        reassurance.hidden = false;
      }
      // Move reading focus to the new screen without scrolling the page or
      // obscuring the dialog's fixed heading. No editable control is focused.
      content.scrollTop = 0;
      title.focus({ preventScroll: true });
      const reportView = intent.lastView !== type;
      intent.lastView = type;
      // Save before emitting: an immediate freshness reload must not count the
      // same installation screen twice, even when analytics is unavailable.
      store.save(intent);
      if (reportView) track('install_instructions_view', { instruction_type: type,
        install_method: type === 'target_origin' ? 'handoff' : 'browser_instructions' });
    }
    function open(from, origin = 'menu', retained = null) {
      opener = from || doc.activeElement;
      showSelection();
      if (origin === 'menu') track('install_menu_open', {}, config.app);
      // A quick tap can arrive while Pearl's existing navbar is still opening.
      // Bootstrap ignores hide() during that transition, so defer only its hide
      // until shown. Golf has no navbar/Bootstrap and never enters this branch.
      const nav = doc.getElementById('mainNav');
      if (nav && win.bootstrap?.Collapse) {
        const collapse = win.bootstrap.Collapse.getOrCreateInstance(nav, { toggle: false });
        if (nav.classList.contains('collapsing')) {
          nav.addEventListener('shown.bs.collapse', () => collapse.hide(), { once: true });
        } else collapse.hide();
      }
      loadIcons();
      if (!dialog.open) dialog.showModal();
      content.scrollTop = 0;
      if (origin === 'handoff') select(config.app, false);
      else if (origin === 'resume') select(retained.target, false, retained);
    }
    doc.querySelectorAll('[data-install-open]').forEach(button => button.addEventListener('click', () => open(button)));
    choices.forEach(button => button.addEventListener('click', () => select(button.dataset.installApp)));
    doc.getElementById('install-back').addEventListener('click', () => showSelection(true));
    doc.getElementById('install-close').addEventListener('click', dismiss);
    dialog.addEventListener('cancel', clearIntent);
    dialog.addEventListener('click', event => { if (event.target === dialog) {
      const r = dialog.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) dismiss();
    } });
    // Keep Tab/Shift+Tab inside the dialog, including browsers that otherwise
    // move focus to their toolbar at the end of the native dialog's tab order.
    dialog.addEventListener('keydown', event => {
      if (event.key !== 'Tab') return;
      const items = [...dialog.querySelectorAll('button, a[href], summary, [tabindex="0"]')]
        .filter(item => !item.disabled && item.getClientRects().length);
      const first = items[0], last = items[items.length - 1];
      if (event.shiftKey && doc.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && doc.activeElement === last) { event.preventDefault(); first.focus(); }
    });
    dialog.addEventListener('close', () => {
      if (dialog.open) return; // Ignore an old queued close after a quick reopen.
      clearIntent();
      const returnTo = opener?.getClientRects?.().length === 0
        ? doc.querySelector('.navbar-toggler') : opener;
      returnTo?.focus({ preventScroll: true });
    });
    handoff.addEventListener('click', () => {
      clearIntent(); // The explicit intent transfers to the destination tab.
      track('install_handoff', { install_method: 'handoff' });
    });
    if (fromHandoff) open(null, 'handoff');
    else if (restoredIntent) open(null, 'resume', restoredIntent);
    win.addEventListener('pageshow', event => { if (event.persisted) dismiss(); });
    win.matchMedia('(display-mode: standalone)').addEventListener('change', () => {
      if (dialog.open && !details.hidden) select(target, false);
    });
    return { open };
  }
  if (typeof module === 'object' && module.exports) module.exports = { createInstallation, mobilePlatform, createIntentStore };
  if (root.document) {
    const config = root.document.getElementById('install-config');
    if (config) root.UpwindInstall = createInstallation(root, root.document, JSON.parse(config.textContent));
  }
})(typeof window === 'undefined' ? globalThis : window);
