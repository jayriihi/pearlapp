"""Stationary first-tap, drag and desktop-hover regression on isolated fixtures.

Each mobile combination starts in a new page, or follows a real automatic resume
reload. Native-touch-only cases exercise the event path omitted by pointer-only
unit tests. No production, provider or analytics collection requests are sent.
"""
import argparse
import json
import re
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

URL='http://localhost:5001/dewpointplus'
UA='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'


def review(rendered, output, engines):
    output.mkdir(parents=True,exist_ok=True);results=[]
    with sync_playwright() as p:
        for engine in engines:
            browser=p.chromium.launch(channel='chrome',headless=True) if engine=='chrome' else p.webkit.launch(headless=True)
            for phase in ['fresh','resume','native-only','desktop']:
                for duration in ['48h','7d']:
                    for metric in ['dew','temp','humidity']:
                        mobile=phase!='desktop';base=int(time.time());elapsed=[0];documents=[];errors=[];requests=[]
                        context=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 1000},is_mobile=mobile,has_touch=mobile,**({'user_agent':UA} if mobile else {}))
                        context.route('**/*googletagmanager.com/**',lambda r:r.fulfill(content_type='application/javascript',body=''))
                        context.route('**/*google-analytics.com/**',lambda r:r.abort())
                        context.add_init_script('''(() => {
                          const now=Date.now;Date.now=()=>now()+Number(sessionStorage.getItem('tooltip-review:offset')||0);
                          window.reviewTimers=[];const timeout=setTimeout;
                          window.setTimeout=(fn,ms,...args)=>{if(ms===2000)reviewTimers.push({delay:ms});return timeout(fn,ms,...args);};
                        })();''')
                        def serve(route):
                            documents.append(route.request.url)
                            html=(rendered/'normal.html').read_text();match=re.search(r'(<script id="activity-forecast-config"[^>]*>)(.*?)(</script>)',html,re.S)
                            config=json.loads(match.group(2));config['freshness']={'rendered_at':base+elapsed[0],'current_valid_at':base+elapsed[0]-300,'current_available':True,'retry_at':0}
                            html=html[:match.start(2)]+json.dumps(config)+html[match.end(2):]
                            route.fulfill(content_type='text/html',body=html,headers={'Cache-Control':'no-store'})
                        context.route(URL,serve)
                        page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                        page.on('request',lambda r:requests.append(r.url))
                        def ready():
                            page.wait_for_load_state('networkidle');page.wait_for_function('!!window.Chart && !!Chart.getChart("dewPointChart")')
                        page.goto(URL,wait_until='networkidle');ready()
                        if phase=='resume':
                            elapsed[0]=7200
                            with page.expect_navigation(wait_until='networkidle'):
                                page.evaluate("sessionStorage.setItem('tooltip-review:offset','7200000');window.dispatchEvent(new Event('focus'));window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
                            ready();assert len(documents)==2
                            assert page.locator('[data-duration="48h"]').get_attribute('aria-pressed')=='true'
                            assert page.evaluate("dataLayer.filter(e=>e[0]==='event'&&e[1]==='forecast_duration_select').length")==0
                        page.locator('[data-duration="'+duration+'"]').click();page.locator('[data-metric="'+metric+'"]').click()
                        page.locator('#dewPointChart').scroll_into_view_if_needed()
                        page.evaluate('''() => {
                          window.reviewChart=Chart.getChart('dewPointChart');reviewChart.stop();reviewChart.update('none');
                          window.reviewPoint=index=>{const c=reviewChart,b=c.canvas.getBoundingClientRect(),p=c.getDatasetMeta(0).data[index];return{x:b.x+p.x,y:b.y+p.y};};
                          window.reviewTouch=(type,index=12,id=1)=>{const p=reviewPoint(index),touch={identifier:id,clientX:p.x,clientY:p.y,target:reviewChart.canvas};const event=new Event(type,{bubbles:true});Object.defineProperties(event,{touches:{value:type==='touchend'||type==='touchcancel'?[]:[touch]},changedTouches:{value:[touch]}});reviewChart.canvas.dispatchEvent(event);};
                        }''')
                        active='reviewChart.tooltip.getActiveElements().length'
                        def visible():page.wait_for_function(active+'>0')
                        def dismissed():
                            page.wait_for_function(active+'===0',timeout=3500)
                            assert page.evaluate('reviewChart.getActiveElements().length')==0
                        before_events=page.evaluate("dataLayer.filter(e=>e[0]==='event'&&e[1]==='forecast_duration_select').length")
                        initial_requests=len(requests);initial_documents=len(documents)
                        point=page.evaluate('reviewPoint(12)')
                        if phase=='desktop':
                            page.mouse.move(point['x'],point['y']);visible();page.wait_for_timeout(2300)
                            assert page.evaluate(active)>0;assert page.evaluate('reviewTimers.length')==0
                            page.mouse.move(2,2);dismissed()
                        else:
                            # First graph contact: stationary, with no touchmove.
                            if phase=='native-only':
                                page.evaluate("reviewTouch('touchstart')");visible();page.evaluate("reviewTouch('touchend')")
                            else:page.touchscreen.tap(point['x'],point['y']);visible()
                            assert page.evaluate('reviewTimers.length')==1
                            page.wait_for_timeout(1200);assert page.evaluate(active)>0
                            dismissed()
                            if phase=='fresh':
                                # Drag/hold and retouch cancellation, then release.
                                page.evaluate("reviewTouch('touchstart',10)");visible()
                                page.evaluate("reviewTouch('touchmove',20)")
                                page.wait_for_function('reviewChart.tooltip.getActiveElements()[0]?.index===20')
                                page.wait_for_timeout(2100);assert page.evaluate(active)>0
                                page.evaluate("reviewTouch('touchend',20)");page.wait_for_timeout(1000)
                                page.evaluate("reviewTouch('touchstart',15)");page.wait_for_timeout(1300)
                                assert page.evaluate(active)>0
                                page.evaluate("reviewTouch('touchmove',22)");page.evaluate("reviewTouch('touchend',22)");dismissed()
                                # Native-only outside touch also clears immediately.
                                page.evaluate("reviewTouch('touchstart',12)");visible();page.evaluate("reviewTouch('touchend',12)")
                                page.evaluate("document.querySelector('#forecast-heading').dispatchEvent(new Event('touchstart',{bubbles:true}))")
                                dismissed()
                            assert all(t['delay']==2000 for t in page.evaluate('reviewTimers'))
                        assert page.evaluate('reviewChart===Chart.getChart("dewPointChart")')
                        assert len(documents)==initial_documents and len(requests)==initial_requests
                        assert page.evaluate("dataLayer.filter(e=>e[0]==='event'&&e[1]==='forecast_duration_select').length")==before_events
                        assert not errors,errors
                        row={'engine':engine,'phase':phase,'duration':duration,'metric':metric,'passed':True}
                        results.append(row);print(json.dumps(row),flush=True);(output/'results.json').write_text(json.dumps(results,indent=2))
                        context.close()
            browser.close()
    return results


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rendered',type=Path,default=Path('/private/tmp/upwind-activity-resume/fixtures'))
    parser.add_argument('--output',type=Path,default=Path('/private/tmp/upwind-activity-tooltips'))
    parser.add_argument('--engines',nargs='+',choices=['chrome','webkit'],default=['chrome','webkit'])
    args=parser.parse_args();review(args.rendered,args.output,args.engines)
