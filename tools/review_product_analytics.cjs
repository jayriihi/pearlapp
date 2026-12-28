/* Local review only. Every GA collection request is intercepted before transmission. */
const {webkit}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const {execFileSync}=require('node:child_process');
const base=process.env.ANALYTICS_REVIEW_URL||'http://127.0.0.1:5011';
const out=process.env.ANALYTICS_REVIEW_OUTPUT||'/private/tmp/live-winds-analytics';
const telemetry=/(?:google-analytics\.com|analytics\.google\.com|googletagmanager\.com\/.*collect)/;
(async()=>{
  await fs.mkdir(out,{recursive:true});const browser=await webkit.launch();const results=[];
  try {
    const replayHtml=execFileSync(process.env.ANALYTICS_REVIEW_PYTHON||'python',['-B','-c',`
from unittest.mock import patch
from app import app
from app.live_trace import replay
values=[dict(timestamp=replay.parse('2026-11-14T12:05','1:00')[0],speed=12,gust=20,direction=90)]
with patch('app.live_trace.replay.history',return_value=values),patch('app.live_trace.replay.tide_summary',return_value=None):
    result=app.test_client().post('/windput',data={'sessiondatetime':'2026-11-14T12:00','duration':'1:00','station':'pearl'})
    assert result.status_code==200
    print(result.text)
`],{cwd:process.cwd(),env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'}}).toString();
    for(const [width,height,standalone] of [[375,667,false],[390,844,true],[430,932,true]]) {
      const context=await browser.newContext({viewport:{width,height},isMobile:true,hasTouch:true});
      const requests=[],errors=[];
      await context.route('**/*',async route=>{
        const request=route.request(),url=new URL(request.url());
        if(telemetry.test(request.url())){
          for(const line of(request.postData()||'').split('\n')){
            const params=new URLSearchParams(url.search);for(const[k,v]of new URLSearchParams(line))params.set(k,v);
            if(params.has('en'))requests.push(Object.fromEntries([...params].filter(([k])=>['en','dl','dt','_p'].includes(k)||k.startsWith('ep.')||k.startsWith('epn.'))));
          }
          return route.abort();
        }
        if(url.pathname==='/windput' && request.method()==='POST')return route.fulfill({status:200,contentType:'text/html',body:replayHtml});
        if(request.isNavigationRequest() && ![new URL(base).hostname,'192.168.4.60'].includes(url.hostname))
          return route.fulfill({status:200,contentType:'text/html',body:'External destination blocked for local review.'});
        return route.continue();
      });
      await context.addInitScript(installed=>{
        Object.defineProperty(navigator,'standalone',{value:installed});
        const data=[],push=Array.prototype.push;
        data.push=function(...items){
          for(const item of items)if(item?.[0]==='event'){
            const events=JSON.parse(sessionStorage.getItem('audit-events')||'[]');events.push(Array.from(item));
            sessionStorage.setItem('audit-events',JSON.stringify(events));
          }
          return push.apply(this,items);
        };window.dataLayer=data;
      },standalone);
      const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
      const events=()=>page.evaluate(()=>JSON.parse(sessionStorage.getItem('audit-events')||'[]'));
      async function count(name){return(await events()).filter(e=>e[1]===name).length;}
      async function collected(name,before=0){
        for(let i=0;i<150 && !requests.slice(before).some(e=>e.en===name);i++)await page.waitForTimeout(100);
        assert.ok(requests.slice(before).some(e=>e.en===name),'Missing intercepted '+name);
      }
      async function ready(path){const before=requests.length;const r=await page.goto(base+path,{waitUntil:'domcontentloaded'});assert.equal(r.status(),200);await collected('page_view',before);}
      for(const h of[1,3,8]){
        await ready('/live-trace/'+h);await page.waitForFunction(()=>!!window.LiveTracePage?.chart);
        assert.ok((await page.title()).includes(h+'h Wind'));
        const before=await count('live_trace_period_select');
        const loading=requests.length;
        await page.locator('.lt-periods a[aria-current="page"]').click();await page.waitForFunction(()=>!!window.LiveTracePage?.chart);
        await collected('page_view',loading);
        assert.equal(await count('live_trace_period_select'),before+1);
        assert.equal((await events()).filter(e=>e[1]==='live_trace_period_select').at(-1)[2].selection_type,'reselect');
      }
      const windLoading=requests.length;await page.locator('.lt-periods a').filter({hasText:/^3 h$/}).click();await page.waitForFunction(()=>!!window.LiveTracePage?.chart);await collected('page_view',windLoading);
      assert.equal((await events()).filter(e=>e[1]==='live_trace_period_select').at(-1)[2].selection_type,'change');
      await page.locator('#lt-understanding summary').click();await page.locator('#lt-understanding summary').click();await page.locator('#lt-understanding summary').click();
      assert.equal((await events()).filter(e=>e[1]==='understanding_expand'&&e[2].section==='wind_chart').length,1);
      for(const id of['windguru-forecast-link','windguru-attribution-link']){
        await page.locator('#'+id).click();await page.waitForTimeout(1000);
        for(const other of context.pages())if(other!==page)await other.close();
      }
      const directionLoading=requests.length;await page.locator('#lt-direction-history-link').click();await page.waitForFunction(()=>!!window.DirectionHistoryPage);await collected('page_view',directionLoading);
      assert.ok((await page.title()).includes('3h Direction History'));assert.equal(await count('direction_history_period_select'),0);
      for(const h of[1,3,8]){
        const loading=requests.length;
        await page.locator('.lt-periods a').filter({hasText:new RegExp('^'+h+' h$')}).click();await page.waitForFunction(()=>!!window.DirectionHistoryPage);
        await collected('page_view',loading);
        assert.ok((await page.title()).includes(h+'h Direction History'));
      }
      await page.locator('#dh-chart').focus();await page.keyboard.press('ArrowDown');await page.keyboard.press('ArrowDown');
      assert.equal(await count('direction_history_chart_inspect'),1);
      const before=await count('direction_history_chart_inspect');await page.locator('#lt-refresh').click();await page.waitForFunction(()=>!document.getElementById('lt-refresh').disabled);
      assert.equal(await count('direction_history_chart_inspect'),before);
      await ready('/live-trace/tides');await page.waitForSelector('.events > *');
      assert.equal(await count('tide_date_select'),0);
      await page.locator('.height .plot').focus();await page.keyboard.press('ArrowRight');await page.keyboard.press('ArrowLeft');
      assert.equal(await count('tide_height_inspect'),1);
      await page.locator('#flow .plot').focus();await page.keyboard.press('ArrowRight');await page.keyboard.press('ArrowLeft');
      assert.equal(await count('tidal_flow_inspect'),1);
      await page.locator('#flow').scrollIntoViewIfNeeded();await page.waitForTimeout(1300);assert.equal(await count('tidal_flow_view'),1);
      await page.locator('[data-analytics-section="tides"] summary').click();
      const tomorrowLoading=requests.length;await page.getByText('Tomorrow',{exact:true}).click();await page.waitForSelector('.events > *');await collected('page_view',tomorrowLoading);
      const date=(await events()).filter(e=>e[1]==='tide_date_select').at(-1)[2];
      assert.deepEqual([date.date_selection,date.date_offset,date.selection_type],['tomorrow',1,'change']);
      await page.locator('.calendar').click();const latest=await page.locator('.date-controls').getAttribute('data-latest');
      while(!await page.locator('.calendar-days button[value="'+latest+'"]').count())await page.getByRole('button',{name:'Next month',exact:true}).click();
      const calendarLoading=requests.length;await page.locator('.calendar-days button[value="'+latest+'"]').click();await page.waitForSelector('.events > *');await collected('page_view',calendarLoading);
      assert.equal((await events()).filter(e=>e[1]==='tide_date_select').at(-1)[2].date_offset,30);
      await ready('/live-trace/map');await page.waitForFunction(()=>!!window.PearlWindController);
      const restoredDocument=requests.filter(r=>r.en==='page_view' && new URL(r.dl).pathname==='/live-trace/map').at(-1)._p;
      await page.locator('#wind-mode-toggle').click();await ready('/about');const historyLoading=requests.length;await page.goBack();await page.waitForSelector('#wind-mode-toggle');
      await page.waitForFunction(()=>!!window.UpwindUsage && !!window.PearlWindController);
      assert.equal(await count('history_navigation'),1);
      await collected('history_navigation',historyLoading);
      // WebKit may choose a new document for native Back. Exercise retained
      // restoration separately, including duplicate lifecycle notifications.
      await page.locator('#wind-mode-toggle').click();const historyBefore=await count('history_navigation');
      await page.evaluate(()=>{window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));});
      assert.equal((await events()).filter(e=>e[1]==='wind_map_live_return').at(-1)[2].navigation_source,'history_restore');
      assert.equal(await count('history_navigation'),historyBefore+1);
      if(standalone){
        await page.evaluate(()=>{sessionStorage.setItem('upwind:live-trace:pwa-background:v1',JSON.stringify({page:location.pathname+location.search+location.hash,at:Date.now()-121000}));window.dispatchEvent(new Event('focus'));});
        await page.waitForURL('**/live-trace/1*');await page.waitForFunction(()=>!!window.LiveTracePage);
        assert.equal(await count('pwa_navigation'),1);
        assert.equal((await events()).filter(e=>e[1]==='pwa_navigation').at(-1)[2].navigation_source,'pwa_resume');
      }
      await ready('/dewpointplus');await page.waitForSelector('[data-metric="temp"]');
      await page.locator('[data-metric="temp"]').click();await page.locator('[data-metric="temp"]').click();
      assert.equal(await count('forecast_metric_select'),1);
      await ready('/windput');await page.locator('#yesterday').click();await page.locator('#start').fill('12:00');await page.locator('.presets button[value="60"]').click();
      await page.getByRole('button',{name:'View replay'}).click();await page.waitForSelector('#replay-generated',{state:'attached'});
      await page.waitForFunction(()=>JSON.parse(sessionStorage.getItem('audit-events')||'[]').some(e=>e[1]==='replay_session_generated'));
      await collected('replay_session_generated');
      assert.equal(await count('replay_session_generated'),1);const reloadLoading=requests.length;await page.reload();await page.waitForLoadState('domcontentloaded');await collected('page_view',reloadLoading);
      assert.equal(await count('replay_session_generated'),1);
      if(standalone){
        await page.evaluate(()=>{sessionStorage.setItem('upwind:pearl:background-navigation:v1',JSON.stringify({page:location.pathname+location.search+location.hash,backgroundedAt:Date.now()-121000}));window.dispatchEvent(new Event('focus'));});
        await page.waitForURL('**/winds/1');await page.waitForLoadState('domcontentloaded');
        assert.equal((await events()).filter(e=>e[1]==='pwa_navigation').at(-1)[2].navigation_source,'pwa_resume');assert.equal(await count('pwa_navigation'),2);
      }
      await page.waitForTimeout(6500);
      for(const id of['windguru-forecast-link','windguru-attribution-link'])assert.ok(requests.some(r=>r.en==='click'&&r['ep.link_id']===id),'Missing enhanced outbound click '+id);
      for(const name of['direction_history_period_select','direction_history_chart_inspect','tide_date_select','tide_height_inspect','tidal_flow_view','tidal_flow_inspect','replay_session_generated','forecast_metric_select','understanding_expand','navigation_select','history_navigation'])assert.ok(requests.some(r=>r.en===name),'Missing transported '+name);
      assert.equal(requests.filter(r=>r.en==='replay_session_generated').length,1);
      const views=new Map();for(const r of requests.filter(r=>r.en==='page_view')){assert.ok(r._p);views.set(r._p,(views.get(r._p)||0)+1);}
      assert.ok(views.size>8);assert.ok([...views].every(([id,n])=>n<=(id===restoredDocument?2:1)),'Duplicate page_view outside a native history return');
      assert.deepEqual(errors,[]);
      await page.screenshot({path:out+'/review-'+width+'.png',fullPage:true});
      results.push({width,height,standalone,events:await events(),blockedRequests:requests});await context.close();
      console.log('Verified '+width+'px '+(standalone?'standalone':'Safari')+': semantic events, timeframes, outbound IDs, PWA and no page errors.');
    }
    const dynamic=await browser.newContext();await dynamic.route(telemetry,r=>r.abort());
    await dynamic.addInitScript(()=>Object.defineProperty(Storage.prototype,'getItem',{value(){throw Error('unavailable');}}));
    const dp=await dynamic.newPage();await dp.goto(base+'/live-trace/1');await dp.waitForFunction(()=>!!window.LiveTracePage);
    await dynamic.addCookies([{name:'upwind_analytics_excluded_pearl',value:'1',url:base}]);
    assert.equal(await dp.evaluate(()=>gtag('event','suppressed_after_cookie_change')),false);
    await dp.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
    assert.equal(await dp.evaluate(()=>window['ga-disable-G-BTFXTC61KN']),true);
    assert.equal(await dp.evaluate(()=>dataLayer.filter(e=>e?.[0]==='config').length),1);await dynamic.close();
    for(const mode of['localStorage','cookie']){
      const c=await browser.newContext();const attempted=[];
      await c.route(/googletagmanager|google-analytics|analytics\.google/,r=>{attempted.push(r.request().url());return r.abort();});
      if(mode==='localStorage')await c.addInitScript(()=>localStorage.setItem('upwind:analytics:excluded:pearl:v1','1'));
      else{await c.addCookies([{name:'upwind_analytics_excluded_pearl',value:'1',url:base}]);await c.addInitScript(()=>Object.defineProperty(Storage.prototype,'getItem',{value(){throw Error('unavailable');}}));}
      const p=await c.newPage();for(const path of['/live-trace/1','/live-trace/map','/live-trace/tides','/live-trace/direction-history']){
        await p.goto(base+path,{waitUntil:'domcontentloaded'});await p.evaluate(()=>{window.UpwindUsage?.track('understanding_expand',{section:'audit'});window.dispatchEvent(new Event('focus'));document.dispatchEvent(new Event('visibilitychange'));});
        assert.equal(await p.evaluate(()=>window['ga-disable-G-BTFXTC61KN']),true);assert.equal(await p.evaluate(()=>dataLayer.length),0);
      }assert.deepEqual(attempted,[]);await c.close();console.log('Opt-out passed: '+mode);
    }
    const c=await browser.newContext();for(const origin of[base,'http://192.168.4.60:5011'])for(const path of['/live-trace/1','/live-trace/tides'])assert.equal((await c.request.get(origin+path)).status(),200);await c.close();
    await fs.writeFile(out+'/results.json',JSON.stringify(results,null,2));
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
