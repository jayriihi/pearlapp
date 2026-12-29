/* Purposeful product signals only. No identifiers, raw session dates or gesture streams. */
(function(root) {
  'use strict';
  const REPLAY_INTENT='upwind:analytics:replay-intent:v1';
  function navigationType(win) {
    return win.performance?.getEntriesByType?.('navigation')?.[0]?.type
      || ({1:'reload',2:'back_forward'})[win.performance?.navigation?.type] || 'navigate';
  }
  function takeReplayIntent(win) {
    try {
      const raw=win.sessionStorage.getItem(REPLAY_INTENT);win.sessionStorage.removeItem(REPLAY_INTENT);
      const age=Date.now()-Number(raw);
      return raw!==null && Number.isFinite(age) && age>=0 && age<300000;
    } catch (_) {return false;}
  }
  function pageType(path) {
    if (/^\/live-trace\/(1|3|8)$/.test(path)) return 'wind';
    return ({'/live-trace/direction-history':'direction_history', '/live-trace/tides':'tides',
      '/live-trace/map':'wind_map', '/windput':'replay', '/wind':'replay', '/dewpointplus':'activity',
      '/about':'about', '/upwindsports':'upwind_sports'})[path]
      || (path.startsWith('/original/') ? 'original_dashboard' : 'legacy');
  }
  function selectionType(current, selected) { return String(current) === String(selected) ? 'reselect' : 'change'; }
  function dateSelection(form, submitter) {
    const selected = form.querySelector('time')?.dateTime, value = submitter?.value;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value || '') || value < form.dataset.today || value > form.dataset.latest) return null;
    const offset = (Date.parse(value+'T00:00:00Z')-Date.parse(form.dataset.today+'T00:00:00Z'))/86400000;
    if (!Number.isInteger(offset) || offset < 0 || offset > 30) return null;
    return {date_offset:offset, date_selection:submitter.closest('.calendar-days') ? 'calendar' : offset === 0 ? 'today' : 'tomorrow',
      selection_type:selectionType(selected,value)};
  }
  function create(win,doc) {
    const used = new Set();
    const read = id => {try {return JSON.parse(doc.getElementById(id)?.textContent || 'null');} catch (_) {return null;}};
    const config = read('live-trace-config') || read('direction-config') || read('map-config');
    const context = {page_type:pageType(win.location.pathname),
      display_mode:win.navigator.standalone || win.matchMedia?.('(display-mode: standalone)').matches ? 'standalone' : 'browser'};
    if (config?.station) context.station = config.station;
    if (config?.hours) context.history_hours = config.hours;
    function track(name,params={},once) {
      if (once && used.has(once)) return false;
      if (once) used.add(once);
      try {return win.gtag?.('event',name,{...context,navigation_source:'user',...params}) !== false;} catch (_) {return false;}
    }
    let mounted=false;
    function mount() {
      if(mounted)return;
      mounted=true;
      if(navigationType(win)==='back_forward')track('history_navigation',{navigation_source:'history_restore'},'history-navigation');
      doc.addEventListener('click',event => {
        const link=event.target.closest?.('a[href]');
        if (!link || !link.matches('.lt-home-link, .station-link, .lt-bottom a, #lt-more a, .lt-map-link, #lt-direction-history-link, .lt-tide a, #lt-direction-back, #back-to-pearl, .live-winds-map .wordmark')) return;
        const url = new URL(link.href,win.location.href);
        if (url.origin !== win.location.origin) return; // Enhanced measurement owns outbound clicks.
        track('navigation_select',{destination:url.hash === '#flow' ? 'tidal_flow' : pageType(url.pathname),
          navigation_location:link.closest('.lt-bottom') ? (link.closest('.lt-bottom').classList?.contains('desktop-nav') ? 'header' : 'bottom_nav') : link.closest('#lt-more') ? 'more_menu' :
            link.matches('.lt-home-link, #back-to-pearl, .wordmark, #lt-direction-back') ? 'header' : 'inline'});
      });
      doc.addEventListener('toggle',event => {
        const section=event.target.dataset?.analyticsSection;
        if (section && event.target.open) track('understanding_expand',{section},'understanding:'+section);
      },true);
      doc.addEventListener('submit',event => {
        if (event.defaultPrevented) return;
        const form=event.target;
        if (context.page_type==='replay' && form.method?.toLowerCase()==='post'
            && new URL(form.action,win.location.href).pathname==='/windput') {
          try {
            win.upwindAnalyticsController?.synchronize();
            if (!win['ga-disable-G-BTFXTC61KN']) win.sessionStorage.setItem(REPLAY_INTENT,String(Date.now()));
          } catch (_) {}
          return;
        }
        if (!form.matches('.date-controls')) return;
        const params=dateSelection(event.target,event.submitter);
        if (params) track('tide_date_select',params);
      });
      if (context.page_type === 'direction_history') doc.querySelectorAll('.lt-periods a').forEach(link => {
        link.addEventListener('click',() => {
          const selected=Number(new URL(link.href).searchParams.get('hours'));
          track('direction_history_period_select',{selected_hours:selected,selection_type:selectionType(config.hours,selected)});
        });
      });
      const replay=read('replay-generated');
      const replayIntent=context.page_type==='replay' && takeReplayIntent(win);
      if (replay && replayIntent && !['reload','back_forward'].includes(navigationType(win)))
        track('replay_session_generated',{station:replay.station},'replay-generated');
      const flow=doc.getElementById('flow');
      if (flow && win.IntersectionObserver) {
        let timer, visible=false;
        function schedule() {
          win.clearTimeout(timer);
          if (visible && !doc.hidden) timer=win.setTimeout(()=>{
            if (!doc.hidden) {track('tidal_flow_view',{},'flow-view');observer.disconnect();}
          },1000);
        }
        const observer=new win.IntersectionObserver(entries => {
          visible=entries.some(e=>e.isIntersecting && e.intersectionRatio >= 0.5);schedule();
        },{threshold:0.5});
        observer.observe(flow);
        doc.addEventListener('visibilitychange',schedule);
        win.addEventListener('pagehide',()=>win.clearTimeout(timer));
      }
    }
    return {track,mount,context};
  }
  const api={create,pageType,selectionType,dateSelection,takeReplayIntent,navigationType,REPLAY_INTENT};
  if (typeof module==='object' && module.exports) module.exports=api;
  else {root.UpwindUsage=create(root,root.document);root.UpwindUsage.mount();}
})(typeof window==='undefined'?globalThis:window);
