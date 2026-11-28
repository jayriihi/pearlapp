"""Cross-app context regression; production-shaped origins use local content only.

Standalone/fullscreen signals are controlled independently on each origin.
This exercises real app code and handoff links, not actual iOS OS routing or
Home Screen installation. Run both local development servers first.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

UA='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'


def review(output,engines):
    output.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        for engine in engines:
            results=[]
            browser=p.chromium.launch(channel='chrome',headless=True) if engine=='chrome' else p.webkit.launch(headless=True)
            for origins in ('local-ports','production-domains-local-content'):
                bases=({'pearl':'http://localhost:5001','golf':'http://localhost:5002'} if origins=='local-ports' else
                       {'pearl':'https://pearl.upwindsports.com','golf':'https://golf.upwindsports.com'})
                paths={'pearl':'/winds/1','golf':'/golf-map/mid-ocean?hole=5'}
                for app in ('pearl','golf'):
                    other='golf' if app=='pearl' else 'pearl'
                    combinations=[(a,b) for a in ('browser','navigator') for b in ('browser','navigator')]
                    combinations += [('navigator','media-standalone'),('navigator','media-fullscreen')]
                    for source_signal,target_signal in combinations:
                        ctx=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,user_agent=UA,ignore_https_errors=True)
                        ctx.route('**/*googletagmanager.com/**',lambda r:r.fulfill(content_type='application/javascript',body=''))
                        ctx.route('**/*google-analytics.com/**',lambda r:r.abort())
                        if origins!='local-ports':
                            def local_content(route):
                                u=urlsplit(route.request.url);port=5001 if u.hostname=='pearl.upwindsports.com' else 5002
                                local=f'http://localhost:{port}{u.path}'+('?' +u.query if u.query else '')
                                response=route.fetch(url=local,headers={**route.request.headers,'host':u.hostname})
                                route.fulfill(response=response)
                            ctx.route('https://pearl.upwindsports.com/**',local_content)
                            ctx.route('https://golf.upwindsports.com/**',local_content)
                        # Isolate context coverage from observation freshness;
                        # the separate refresh suite exercises unmodified retries.
                        def fresh(route):
                            u=urlsplit(route.request.url)
                            response=route.fetch(url='http://localhost:5001'+u.path+('?' +u.query if u.query else ''))
                            route.fulfill(response=response,body=response.text()+
                                '\nconst actualRefresh=PearlDashboard.startObservationRefresh;PearlDashboard.startObservationRefresh=(w,d,ms,key)=>actualRefresh(w,d,Date.now(),key);')
                        ctx.route('**/static/pearl-dashboard.js*',fresh)
                        settings={'sourceOrigin':bases[app],'sourceSignal':source_signal,'targetSignal':target_signal}
                        ctx.add_init_script('''const config=CONFIG;const signal=location.origin===config.sourceOrigin?config.sourceSignal:config.targetSignal;
                          Object.defineProperty(navigator,'standalone',{get:()=>signal==='navigator',configurable:true});
                          const actualMatchMedia=window.matchMedia.bind(window);
                          window.matchMedia=q=>{const m=actualMatchMedia(q);
                            if((signal==='media-standalone'&&q==='(display-mode: standalone)')||
                              (signal==='media-fullscreen'&&q==='(display-mode: fullscreen)'))
                              Object.defineProperty(m,'matches',{value:true});return m;};'''.replace('CONFIG',json.dumps(settings)))
                        source=ctx.new_page();source.goto(bases[app]+paths[app],wait_until='networkidle',timeout=90000)
                        source.wait_for_function('!!window.UpwindInstall')
                        source.evaluate('UpwindInstall.open()')
                        # Current-origin instructions must also be available.
                        source.locator(f'[data-install-app="{app}"]').click()
                        assert source.locator('#install-ios').is_visible()
                        source.locator('#install-back').click()
                        source.locator(f'[data-install-app="{other}"]').click()
                        assert source.locator('#install-handoff').is_visible()
                        assert source.locator('#install-handoff').get_attribute('href').startswith(bases[other])
                        assert source.locator('#install-handoff').get_attribute('target')=='_self'
                        source.locator('#install-handoff').click()
                        target=source;
                        assert len(ctx.pages)==1
                        target.wait_for_load_state('networkidle',timeout=90000)
                        target.wait_for_function('!!window.UpwindInstall')
                        def guide():
                            assert target.locator('#install-dialog').evaluate('(d)=>d.open')
                            assert target.locator('#install-ios').is_visible()
                            assert target.locator('#install-help').is_visible()
                            assert target.locator('#install-ios li strong').all_text_contents()==['Tap Share','Tap Add to Home Screen','Tap Add']
                            assert 'already using' not in target.locator('#install-details').inner_text()
                            assert 'already installed' not in target.locator('#install-details').inner_text()
                            assert target.locator('#install-message').is_hidden()
                            assert target.locator('#install-ios-title').inner_text()=='Add to Home Screen'
                            assert 'compass icon at the bottom right' in target.locator('#install-help-text').text_content()
                        guide();assert 'install=' not in target.url
                        events=target.evaluate('dataLayer.filter(e=>e[0]==="event"&&e[1].startsWith("install_")).map(e=>({event:e[1],params:e[2]}))')
                        assert len(events)==1 and events[0]['event']=='install_instructions_view',events
                        assert events[0]['params']['instruction_type']=='ios'
                        assert events[0]['params']['install_method']=='browser_instructions'
                        key='upwind-install-intent:v1:'+other
                        expiry=target.evaluate('(k)=>JSON.parse(sessionStorage.getItem(k)).expiresAt',key)
                        target.reload(wait_until='networkidle');target.wait_for_function('!!window.UpwindInstall');guide()
                        assert target.evaluate('dataLayer.filter(e=>e[0]==="event"&&e[1].startsWith("install_")).length')==0
                        assert target.evaluate('(k)=>JSON.parse(sessionStorage.getItem(k)).expiresAt',key)==expiry
                        if source_signal=='navigator' and target_signal=='navigator':
                            target.screenshot(path=str(output/f'{engine}-{origins}-{app}-to-{other}-standalone.png'))
                        target.locator('#install-back').click()
                        assert target.evaluate('(k)=>sessionStorage.getItem(k)',key) is None
                        target.locator(f'[data-install-app="{other}"]').click()
                        target.locator('#install-close').click()
                        assert target.evaluate('(k)=>sessionStorage.getItem(k)',key) is None
                        result=dict(engine=engine,origins=origins,source_app=app,target_app=other,
                                    source_signal=source_signal,target_signal=target_signal,guide_visible=True,
                                    reload_deduplicated=True,back_close_cleared=True,passed=True,physical_installation=False)
                        results.append(result)
                        (output/f'{engine}-results.json').write_text(json.dumps(results,indent=2)+'\n')
                        print(engine,origins,app,'→',other,source_signal,'→',target_signal,'PASS',flush=True)
                        ctx.close()
            browser.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engines',nargs='+',choices=['chrome','webkit'],default=['chrome','webkit'])
    parser.add_argument('--output',type=Path,default=Path('/private/tmp/upwind-phase2-standalone-fix/contexts'))
    args=parser.parse_args();review(args.output,args.engines)
