"""Isolated Chrome/WebKit lifecycle regression. No production/provider requests.

First render fixtures using review_activity_forecast.py --render-only. Both
browser time and server metadata advance together; all failure responses are
intercepted. The local server serves static assets only. No GA payload is sent.
"""
import argparse
import json
import re
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = 'http://localhost:5001/dewpointplus'
UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'


def review(rendered, output, engines):
    output.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        for engine in engines:
            browser = p.chromium.launch(channel='chrome', headless=True) if engine == 'chrome' else p.webkit.launch(headless=True)
            for scenario in ['brief', 'extended', 'model-expired', 'recovered', 'outage', 'history', 'overlapping', 'offline', 'hidden', 'blocked-storage']:
                base = int(time.time()); elapsed = [0]; requests = []; events = []; errors = []
                state = {'available': scenario not in ('recovered', 'outage', 'blocked-storage'),
                         'valid_age': 1790 if scenario == 'model-expired' else 300,
                         'retry_at': base+900 if scenario == 'outage' else 0}
                context = browser.new_context(viewport={'width':390, 'height':844}, is_mobile=True, has_touch=True, user_agent=UA)
                context.route('**/*googletagmanager.com/**', lambda r:r.fulfill(content_type='application/javascript',body=''))
                context.route('**/*google-analytics.com/**', lambda r:r.abort())
                context.expose_binding('reviewDuration', lambda source, parameters:events.append(parameters))
                context.add_init_script('''(() => {
                  Object.defineProperty(navigator,'standalone',{get:()=>true});
                  let elapsed=0;const realNow=Date.now;
                  const read=()=>{try{return Number(sessionStorage.getItem('review:elapsed')||0);}catch(_){return elapsed;}};
                  Date.now=()=>realNow()+read()*1000;
                  window.reviewAdvance=seconds=>{elapsed=read()+seconds;try{sessionStorage.setItem('review:elapsed',String(elapsed));}catch(_){}};
                  window.dataLayer=[];const push=dataLayer.push;
                  dataLayer.push=function(...items){for(const e of items)if(e[0]==='event'&&e[1]==='forecast_duration_select')reviewDuration(e[2]);return push.apply(this,items);};
                })();''')
                if scenario == 'blocked-storage':
                    context.add_init_script("const save=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(k==='upwind:activity:resume:v1')throw Error('blocked');return save.call(this,k,v);}")
                def serve(route):
                    requests.append(route.request.url)
                    html = (rendered/('normal.html' if state['available'] else 'missing-current.html')).read_text()
                    pattern = r'(<script id="activity-forecast-config"[^>]*>)(.*?)(</script>)'
                    match = re.search(pattern, html, re.S); config = json.loads(match.group(2))
                    config['freshness'] = {'rendered_at':base+elapsed[0], 'current_available':state['available'],
                        'current_valid_at':base+elapsed[0]-state['valid_age'] if state['available'] else None,
                        'retry_at':state['retry_at']}
                    html = html[:match.start(2)]+json.dumps(config)+html[match.end(2):]
                    route.fulfill(content_type='text/html',body=html,headers={'Cache-Control':'no-store'})
                context.route(URL, serve)
                page=context.new_page();page.on('pageerror',lambda e:errors.append(e.stack))
                def ready():
                    page.wait_for_load_state('networkidle');page.wait_for_function('!!window.Chart && !!Chart.getChart("dewPointChart")')
                def advance(seconds):
                    elapsed[0]+=seconds
                    if scenario=='blocked-storage':page.evaluate('(seconds)=>{const old=Date.now;Date.now=()=>old()+seconds*1000}',seconds)
                    else:page.evaluate('reviewAdvance',seconds)
                def burst():
                    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('focus'));window.dispatchEvent(new Event('online'))")
                def refresh():
                    count=len(requests)
                    with page.expect_navigation(wait_until='networkidle'):burst()
                    ready();assert len(requests)==count+1
                    assert page.locator('[data-duration="48h"]').get_attribute('aria-pressed')=='true'
                def stays():
                    count=len(requests);burst();page.wait_for_timeout(180);assert len(requests)==count
                page.goto(URL,wait_until='networkidle');ready()
                page.locator('[data-duration="7d"]').click();page.wait_for_timeout(50)
                assert len(events)==1
                if scenario=='brief':
                    advance(300);stays();assert page.locator('[data-duration="7d"]').get_attribute('aria-pressed')=='true'
                    assert page.evaluate('Chart.getChart("dewPointChart").$duration')=='7d'
                elif scenario in ('extended','overlapping','model-expired'):
                    advance(30 if scenario=='model-expired' else 7200);refresh();stays()
                elif scenario=='recovered':
                    advance(61);state['available']=True;refresh();assert page.locator('.current-layout').count()==1
                elif scenario=='outage':
                    advance(120);stays()
                    advance(781);state['retry_at']=base+1200;refresh()
                    assert 'Current model conditions temporarily unavailable' in page.locator('main').inner_text()
                    advance(10);stays()
                    guard=page.evaluate("JSON.parse(sessionStorage.getItem('upwind:activity:resume:v1'))")
                    assert guard['awaitingResult'] is False
                    advance(400);state['available']=True;state['retry_at']=0;refresh()
                    assert page.locator('.current-layout').count()==1
                elif scenario=='history':
                    # Deterministic retained-document pageshow plus real history.
                    advance(300);stays();assert page.locator('[data-duration="7d"]').get_attribute('aria-pressed')=='true'
                    context.route('http://localhost:5001/resume-review-away',lambda r:r.fulfill(content_type='text/html',body='<p>Away</p>'))
                    page.goto('http://localhost:5001/resume-review-away',wait_until='networkidle')
                    advance(7200)
                    page.go_back(wait_until='networkidle');ready()
                    # A full navigation or a retained page requiring revalidation
                    # must both finish with a fresh default-hourly document.
                    page.wait_for_function("document.querySelector('[data-duration=\"48h\"]').getAttribute('aria-pressed')==='true'")
                elif scenario=='offline':
                    context.set_offline(True);advance(7200);stays()
                    with page.expect_navigation(wait_until='networkidle'):context.set_offline(False)
                    ready();assert page.locator('[data-duration="48h"]').get_attribute('aria-pressed')=='true'
                elif scenario=='hidden':
                    page.evaluate("window.reviewVisible=false;Object.defineProperty(document,'visibilityState',{get:()=>reviewVisible?'visible':'hidden'})")
                    advance(7200);stays()
                    page.evaluate('reviewVisible=true');refresh()
                else:
                    advance(7200);stays()
                    page.reload(wait_until='networkidle');ready()
                    assert page.locator('[data-duration="48h"]').get_attribute('aria-pressed')=='true'
                page.wait_for_timeout(100)
                assert len(events)==1,events
                assert not errors,errors
                row={'engine':engine,'scenario':scenario,'documents':len(requests),'duration_events':len(events),'passed':True}
                results.append(row);print(json.dumps(row),flush=True)
                (output/'results.json').write_text(json.dumps(results,indent=2))
                context.close()
            browser.close()
    return results


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rendered',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=Path('/private/tmp/upwind-activity-resume/browser'))
    parser.add_argument('--engines',nargs='+',choices=['chrome','webkit'],default=['chrome','webkit'])
    args=parser.parse_args();review(args.rendered,args.output,args.engines)
