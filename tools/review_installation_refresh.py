"""Controlled Golf→Pearl freshness regression; no OS installation or GA delivery.

Requires both local servers and optional Playwright. Only browser responses are
changed: the existing freshness checker receives fresh/stale/missing timestamps.
An optional --unavailable-html supplies a real server-rendered outage fixture.
Repeated retries expire only the existing freshness cooldown in test storage;
the installation TTL and application freshness code are never altered.
"""
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

INTENT = 'upwind-install-intent:v1:pearl'
UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'


def review(output, unavailable_html=None):
    output.mkdir(parents=True, exist_ok=True)
    results=[]
    with sync_playwright() as p:
        for engine in ('chrome','webkit'):
            browser=p.chromium.launch(channel='chrome',headless=True) if engine=='chrome' else p.webkit.launch(headless=True)
            for scenario in ('fresh','stale','unavailable'):
                events=[];documents=[]
                ctx=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,user_agent=UA,ignore_https_errors=True)
                ctx.route('**/*googletagmanager.com/**',lambda r:r.fulfill(content_type='application/javascript',body=''))
                ctx.route('**/*google-analytics.com/**',lambda r:r.abort())
                ctx.expose_binding('recordInstall',lambda source,event:events.append(event))
                ctx.add_init_script('''window.dataLayer=[];const originalPush=dataLayer.push;
                  dataLayer.push=function(...items){for(const e of items)if(e[0]==='event'&&e[1].startsWith('install_'))
                    window.recordInstall({origin:location.origin,event:e[1],parameters:e[2]});
                    return originalPush.apply(this,items);};''')
                ctx.on('request',lambda r:documents.append(r.url) if r.is_navigation_request() and ':5001/winds/1' in r.url else None)
                def freshness(route):
                    response=route.fetch()
                    stamp={'fresh':'Date.now()','stale':'Date.now()-600000','unavailable':'null'}[scenario]
                    body=response.text()+f'\nconst actualRefresh=PearlDashboard.startObservationRefresh;PearlDashboard.startObservationRefresh=(w,d,ms,key)=>actualRefresh(w,d,{stamp},key);\n'
                    route.fulfill(response=response,body=body)
                ctx.route('**/static/pearl-dashboard.js*',freshness)
                if scenario=='unavailable' and unavailable_html:
                    ctx.route('http://localhost:5001/winds/1*',lambda r:r.fulfill(content_type='text/html',body=unavailable_html.read_text()))
                source=ctx.new_page()
                source.goto('http://localhost:5002/golf-map/mid-ocean?hole=5',wait_until='networkidle')
                source.wait_for_function('!!window.UpwindInstall')
                source.select_option('#course-select','__install__')
                source.locator('[data-install-app="pearl"]').click()
                assert source.locator('#install-handoff').get_attribute('target')=='_self'
                source.locator('#install-handoff').click()
                target=source
                assert len(ctx.pages)==1
                def settled():
                    target.wait_for_load_state('networkidle',timeout=90000)
                    target.wait_for_function('!!window.UpwindInstall')
                    target.wait_for_timeout(250)
                def visible():
                    assert target.locator('#install-dialog').evaluate('(d)=>d.open')
                    assert target.locator('#install-ios').is_visible()
                    assert 'install=' not in target.url
                def instructions():
                    return [e for e in events if ':5001' in e['origin'] and e['event']=='install_instructions_view']
                def retry():
                    count=len(documents)
                    target.evaluate('''() => {const k='pearl_auto_refresh:pearl';const r=JSON.parse(sessionStorage.getItem(k));
                      r.retryAfter=0;sessionStorage.setItem(k,JSON.stringify(r));window.dispatchEvent(new Event('focus'));}''')
                    target.wait_for_event('framenavigated',predicate=lambda f:f==target.main_frame)
                    settled();assert len(documents)==count+1
                settled();visible()
                initial_documents=len(documents)
                assert initial_documents==(1 if scenario=='fresh' else 2),documents
                if scenario=='unavailable':assert target.evaluate('windAvailable===false') if unavailable_html else True
                assert len(instructions())==1,events
                expiry=target.evaluate('(k)=>JSON.parse(sessionStorage.getItem(k)).expiresAt',INTENT)
                if scenario!='fresh':
                    for _ in range(2):
                        retry();visible()
                        assert len(instructions())==1,events
                        assert target.evaluate('(k)=>JSON.parse(sessionStorage.getItem(k)).expiresAt',INTENT)==expiry
                target.screenshot(path=str(output/f'{engine}-{scenario}-surviving-guide.png'))
                target.locator('#install-back').click()
                assert target.evaluate('(k)=>sessionStorage.getItem(k)',INTENT) is None
                if scenario=='fresh':target.reload();settled()
                else:retry()
                assert not target.locator('#install-dialog').evaluate('(d)=>d.open')
                # Close must also survive the real freshness reload.
                target.evaluate('UpwindInstall.open()')
                target.locator('[data-install-app="pearl"]').click()
                target.locator('#install-close').click()
                assert target.evaluate('(k)=>sessionStorage.getItem(k)',INTENT) is None
                if scenario=='fresh':target.reload();settled()
                else:retry()
                assert not target.locator('#install-dialog').evaluate('(d)=>d.open')
                # A normal later visit must discard a still-open intent.
                target.evaluate('UpwindInstall.open()')
                target.locator('[data-install-app="pearl"]').click()
                target.goto('http://localhost:5001/winds/1',wait_until='networkidle');settled()
                assert not target.locator('#install-dialog').evaluate('(d)=>d.open')
                assert target.evaluate('(k)=>sessionStorage.getItem(k)',INTENT) is None
                allowed={'install_menu_open','install_app_select','install_instructions_view','install_handoff'}
                assert {e['event'] for e in events}<=allowed
                result=dict(engine=engine,scenario=scenario,initial_documents=initial_documents,
                    repeated_freshness_reloads=2 if scenario!='fresh' else 0,
                    initial_instructions_events=1,back_close_later_visit_cleared=True,passed=True)
                results.append(result);print(json.dumps(result),flush=True)
                (output/'refresh-results.json').write_text(json.dumps(results,indent=2)+'\n')
                ctx.close()
            browser.close()
    return results


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('/private/tmp/upwind-phase2-finding-fixes/refresh'))
    parser.add_argument('--unavailable-html',type=Path)
    args=parser.parse_args();review(args.output,args.unavailable_html)
