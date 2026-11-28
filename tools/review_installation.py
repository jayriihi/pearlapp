"""Local Chromium/WebKit review. OS installation is NOT performed.

Uses the existing optional Playwright review dependency. Browser responses alone
receive test handles/short polling. Analytics requests are blocked throughout.
Run both local apps first; screenshots/results are written outside the repos.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from playwright.sync_api import sync_playwright


def snapshot(page):
    return page.evaluate('''() => ({url:location.href,history:history.length,
      course:document.querySelector('#course-select').value,
      hole:document.querySelector('#course-map').dataset.hole,
      center:[reviewMap.getCenter().lat,reviewMap.getCenter().lng],zoom:reviewMap.getZoom(),bearing:reviewMap.golfBearing,
      mode:reviewLive.mode,explore:reviewLive.exploreBearing,
      canvas:document.querySelectorAll('.wind-canvas').length})''')


def open_menu(page, app):
    if app=='golf':
        page.select_option('#course-select','__install__')
    else:
        if not page.locator('[data-install-open]').is_visible():page.locator('.navbar-toggler').click()
        page.locator('[data-install-open]').click()
    page.wait_for_selector('#install-dialog[open]')


def review(output, engines, pearl_url, golf_url, viewports=None):
    output.mkdir(parents=True,exist_ok=True)
    results=[]
    with sync_playwright() as p:
        for engine in engines:
            browser=p.chromium.launch(channel='chrome',headless=True) if engine=='chrome' else p.webkit.launch(headless=True)
            iphone = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'
            ipad = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15'
            android = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0.0.0 Mobile Safari/537.36'
            cases = [
                ('desktop',1440,900,'desktop',None,False),
                ('desktop-narrow',390,844,'desktop',None,False),
                ('desktop-touch',1366,768,'desktop','Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0 Safari/537.36',True),
                ('iphone',390,844,'ios',iphone,True),
                ('iphone-classic',375,667,'ios',iphone,True),
                ('iphone-small',320,568,'ios',iphone,True),
                ('iphone-large-text',390,844,'ios',iphone,True),
                ('iphone-landscape',844,390,'ios',iphone,True),
                ('ipad',1024,768,'ios',ipad,True),
                ('android',390,844,'android',android,True),
                ('android-tablet',1280,800,'android',android.replace('Mobile ',''),True),
            ]
            for label,width,height,kind,ua,touch in cases:
                if viewports and label not in viewports: continue
                for app,base,path in [('pearl',pearl_url,'/winds/1'),('golf',golf_url,'/golf-map/mid-ocean?hole=5')]:
                    options = {'user_agent': ua} if ua else {}
                    ctx=browser.new_context(viewport={'width':width,'height':height},has_touch=touch,
                        is_mobile=kind != 'desktop' and label != 'ipad',ignore_https_errors=True,**options)
                    if label == 'ipad':
                        ctx.add_init_script("Object.defineProperty(navigator,'maxTouchPoints',{get:()=>5}); Object.defineProperty(navigator,'platform',{get:()=>'MacIntel'});")
                    # No local-review interactions are sent to the production GA property.
                    ctx.route('**/*googletagmanager.com/**',lambda r:r.fulfill(content_type='application/javascript',body=''))
                    ctx.route('**/*google-analytics.com/**',lambda r:r.abort())
                    calls=[]
                    def observation(route):
                        calls.append(route.request.url)
                        now=datetime.now(timezone.utc).isoformat()
                        route.fulfill(content_type='application/json',body=json.dumps({'status':'live','server_time':now,'observation':{'station':'pearl','direction_deg':45,'speed_kts':12.1,'observed_at':now}}))
                    ctx.route('**/golf-map/observation',observation)
                    ctx.route('**/wind-map/observation',observation)
                    def hook(route):
                        r=route.fetch();s=r.text().replace("    map.on('rotate',", "    window.reviewMap=map; window.reviewLive=live;\n    map.on('rotate',")
                        # Browser-test-only accelerated polling proves it continues through dialogs.
                        s=s.replace('new window.PearlWindController(config)','new window.PearlWindController({...config,pollSeconds:1})')
                        route.fulfill(response=r,body=s)
                    ctx.route('**/golf-map/preview.js',hook)
                    icon_requests=[]
                    ctx.on('request',lambda r:icon_requests.append(r.url) if '/static/icons/' in r.url and r.url.split('/')[-1] in ('pearl-app-192.png','golf-app-192.png') else None)
                    page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.goto(base+path,wait_until='networkidle',timeout=90000)
                    page.wait_for_function('!!window.UpwindInstall')
                    assert icon_requests == [], ('Initial installation icon downloads',icon_requests)
                    if kind == 'desktop':
                        def absent():
                            assert page.locator('[data-install-open]').count()==0
                            assert page.locator('#course-select option[value="__install__"]').count()==0
                            assert page.locator('#install-dialog').count()==0
                            assert page.locator('link[rel="manifest"]').count()==1
                            assert page.locator('meta[name="apple-mobile-web-app-capable"]').count()==1
                        absent()
                        # Resize the same desktop document, rather than spoof a phone UA.
                        for w,h in [(320,568),(1024,768),(1440,900)]:
                            page.set_viewport_size({'width':w,'height':h});absent()
                        page.goto(base+path+('&' if '?' in path else '?')+'install=1',wait_until='networkidle')
                        page.wait_for_function('!!window.UpwindInstall');absent()
                        assert 'install=' not in page.url
                        assert not page.evaluate('dataLayer.some(e=>e[0]==="event" && e[1].startsWith("install_"))')
                        page.set_viewport_size({'width':width,'height':height})
                        if app=='golf':page.wait_for_selector('#course-map[data-ready="true"]')
                        page.screenshot(path=str(output/f'{engine}-{app}-{label}.png'))
                        assert not errors,errors
                        results.append({'engine':engine,'app':app,'device':label,'installation_ui':False,'passed':True,'physical_installation':False})
                        (output/'results.json').write_text(json.dumps(results,indent=2)+'\n')
                        print(engine,app,label,'PASS (absent, including resize)',flush=True);ctx.close();continue
                    if label == 'iphone-large-text':
                        page.add_style_tag(content='html { font-size: 200% !important; }')
                    if app=='golf':
                        page.wait_for_selector('#course-map[data-ready="true"]')
                        page.wait_for_function('reviewLive.wind && reviewLive.pollTimer !== null')
                        page.evaluate('reviewMap.panBy([12,8],{animate:false})')
                        before=snapshot(page);ref=page.evaluate_handle('({map:reviewMap,wind:reviewLive.wind,canvas:document.querySelector(".wind-canvas"),controller:reviewLive})')
                    open_menu(page,app)
                    page.wait_for_function('Array.from(document.querySelectorAll("[data-install-icon]")).every(i=>i.complete && i.naturalWidth===192)')
                    assert len(icon_requests)==2,icon_requests
                    if app=='golf':assert snapshot(page)==before
                    assert page.locator('#install-selection').is_visible()
                    assert page.locator('#install-details').is_hidden()
                    assert page.locator('[data-install-app]').all_text_contents() == ['Pearl Live Winds', 'Bermuda Golf']
                    assert page.evaluate('document.querySelector("#install-dialog").contains(document.activeElement)')
                    if app == 'pearl':page.wait_for_selector('#mainNav:not(.show):not(.collapsing)', state='attached')
                    page.screenshot(path=str(output/f'{engine}-{app}-{label}-selection.png'))
                    scroll=page.evaluate('[scrollX,scrollY]')
                    page.locator(f'[data-install-app="{app}"]').click()
                    assert page.locator('#install-selection').is_hidden()
                    assert page.locator('#install-details').is_visible()
                    assert page.locator('#install-dialog input, #install-dialog textarea').count() == 0
                    assert 'http' not in page.locator('#install-dialog').inner_text()
                    assert page.evaluate('document.querySelector("#install-content").scrollTop===0')
                    assert page.evaluate('[scrollX,scrollY]') == scroll
                    assert page.locator('#install-help-text').is_hidden()
                    assert not page.locator('#install-help').evaluate('(e)=>e.open')
                    if kind == 'ios':
                        assert page.locator('#install-ios li').count() == 3
                        assert page.locator('#install-ios svg').count() == 3
                        assert page.locator('#install-ios li strong').all_text_contents() == ['Tap Share', 'Tap Add to Home Screen', 'Tap Add']
                        assert page.locator('#install-ios-title').inner_text()=='Add to Home Screen'
                        assert page.locator('.install-goal-hint').inner_text()=='Look for this option in the Share menu.'
                        assert page.locator('.install-share-fallback p').inner_text()=="Can't see Share? Tap the browser menu first."
                        assert page.locator('.install-browser-menu').inner_text()=='Browser menu'
                        assert page.locator('#install-ios li').nth(1).inner_text().endswith('Scroll down or tap View More to find it.')
                        symbol_sizes=page.locator('#install-ios .install-symbol svg').evaluate_all('(items)=>items.map(i=>({w:i.getBoundingClientRect().width,h:i.getBoundingClientRect().height}))')
                        assert all(s['w']>=32 and s['h']>=32 for s in symbol_sizes),symbol_sizes
                        assert page.locator('#install-ios-title').evaluate('(e)=>parseFloat(getComputedStyle(e).fontSize)') > page.locator('#install-ios strong').first.evaluate('(e)=>parseFloat(getComputedStyle(e).fontSize)')
                    else:
                        assert page.locator('#install-android').is_visible()
                        assert page.locator('#install-android li').count() == 3
                        assert page.locator('#install-android li strong').all_text_contents() == ['Tap More', 'Tap Install and create shortcut', 'Tap Install']
                    assert page.locator('#install-reassurance').inner_text() == "You're all set!"
                    if label in ('iphone','iphone-classic'):
                        assert page.locator('#install-content').evaluate('(e)=>e.scrollHeight<=e.clientHeight+1'), 'Typical iPhone requires scrolling'
                    if app=='golf':
                        particles=page.evaluate('reviewLive.wind.particles.slice(0,5).map(p=>[p.x,p.y])')
                        count=len(calls);page.wait_for_timeout(1150);assert len(calls)>count,'LIVE polling paused by dialog'
                        assert page.evaluate('reviewLive.wind.particles.slice(0,5).map(p=>[p.x,p.y])') != particles, 'Wind animation paused by dialog'
                        assert snapshot(page)==before
                        assert page.evaluate('(r)=>r.map===reviewMap && r.wind===reviewLive.wind && r.controller===reviewLive && r.canvas===document.querySelector(".wind-canvas")',ref)
                    if app == 'pearl':
                        page.wait_for_selector('#mainNav:not(.show):not(.collapsing)', state='attached')
                    # No automatic scrolling on transitions. Header is outside
                    # the scrollable content and remains visible at 200% text.
                    bounds=page.locator('#install-dialog').bounding_box()
                    assert bounds and bounds['x'] >= 0 and bounds['y'] >= 0 and bounds['x']+bounds['width']<=width and bounds['y']+bounds['height']<=height, bounds
                    r=page.locator('.install-heading').bounding_box()
                    close=page.locator('#install-close').bounding_box()
                    assert r and r['y'] >= 0 and r['y'] + r['height'] <= height
                    assert close and close['y'] >= 0 and close['y'] + close['height'] <= height
                    assert page.locator('#install-content').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'), 'Instruction content clips horizontally'
                    page.screenshot(path=str(output/f'{engine}-{app}-{label}-instructions.png'))
                    page.locator('#install-help summary').click()
                    assert page.locator('#install-help-text').is_visible()
                    if kind == 'ios': assert 'compass icon at the bottom right' in page.locator('#install-help-text').inner_text()
                    page.locator('#install-help summary').click()
                    if label == 'iphone-large-text':
                        assert page.locator('#install-content').evaluate('(e)=>e.scrollHeight>e.clientHeight')
                        page.locator('#install-content').evaluate('(e)=>e.scrollTop=e.scrollHeight')
                        close=page.locator('#install-close').bounding_box()
                        assert close['y']>=0 and close['y']+close['height']<=height
                    # Back is an in-dialog view change, not another menu/history event.
                    history=page.evaluate('history.length')
                    event_count=page.evaluate('dataLayer.length')
                    page.locator('#install-back').click()
                    assert page.locator('#install-selection').is_visible()
                    assert page.locator('#install-details').is_hidden()
                    assert page.evaluate('history.length')==history
                    assert page.evaluate('dataLayer.length')==event_count
                    page.locator(f'[data-install-app="{app}"]').click()
                    # Native dialog focus containment and Escape restoration.
                    for _ in range(12):
                        page.keyboard.press('Tab')
                        assert page.evaluate('document.querySelector("#install-dialog").contains(document.activeElement)')
                    page.keyboard.press('Escape');assert not page.locator('#install-dialog').evaluate('(d)=>d.open')
                    if app=='golf':
                        assert snapshot(page)==before
                        page.wait_for_function('document.querySelector("#course-select")===document.activeElement')
                        page.locator('#wind-mode-toggle').click()
                        page.evaluate('reviewLive.selectBearing(217.25)')
                        before_explore=snapshot(page);open_menu(page,app);page.locator('[data-install-app="golf"]').click()
                        page.locator('#install-close').click();assert snapshot(page)==before_explore
                        # Existing switching, direct hole links and Back/Forward still work.
                        page.select_option('#course-select','port-royal');page.wait_for_selector('#course-map[data-course="port-royal"][aria-busy="false"]')
                        page.go_back();page.wait_for_selector('#course-map[data-course="mid-ocean"][data-hole="5"]')
                        page.go_forward();page.wait_for_selector('#course-map[data-course="port-royal"]')
                    # Local standalone simulation: does not assert OS installation.
                    other='golf' if app=='pearl' else 'pearl'
                    page.evaluate("Object.defineProperty(navigator,'standalone',{get:()=>true,configurable:true})")
                    open_menu(page,app);page.locator(f'[data-install-app="{app}"]').click()
                    assert page.locator('#install-ios' if kind=='ios' else '#install-android').is_visible()
                    assert 'already using' not in page.locator('#install-details').inner_text()
                    if kind=='ios':assert page.locator('#install-message').is_hidden()
                    page.locator('#install-back').click()
                    page.locator(f'[data-install-app="{other}"]').click();assert page.locator('#install-handoff').is_visible()
                    # Other app has its own origin and a temporary installation flag.
                    href=page.locator('#install-handoff').get_attribute('href')
                    assert href.startswith(golf_url if other=='golf' else pearl_url),href
                    assert 'install=1' in href
                    source_events=[]
                    page.on('console',lambda message:source_events.extend(json.loads(message.text.split(':',1)[1])) if message.text.startswith('review-install-events:') else None)
                    page.evaluate('''document.querySelector('#install-handoff').addEventListener('click',()=>console.log('review-install-events:'+JSON.stringify(Array.from(dataLayer).filter(e=>e[0]==='event'&&e[1].startsWith('install_')).map(e=>e[1]))))''')
                    assert page.locator('#install-handoff').get_attribute('target')=='_self'
                    page.locator('#install-handoff').click()
                    target=page
                    assert len(ctx.pages)==1
                    target.wait_for_load_state('networkidle');target.wait_for_selector('#install-dialog[open]')
                    assert 'install=' not in target.url
                    assert not target.locator('#install-details').is_hidden()
                    assert target.locator('#install-selection').is_hidden()
                    assert target.locator('#install-dialog input').count()==0
                    assert set(source_events)=={'install_menu_open','install_app_select','install_instructions_view','install_handoff'},source_events
                    assert not errors,errors
                    assert page.evaluate('!navigator.serviceWorker || navigator.serviceWorker.controller===null')
                    results.append({'engine':engine,'app':app,'device':label,'installation_ui':True,'passed':True,'physical_installation':False})
                    (output/'results.json').write_text(json.dumps(results,indent=2)+'\n')
                    print(engine,app,label,'PASS',flush=True);ctx.close()
            browser.close()
    return results


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('/private/tmp/upwind-phase2-finding-fixes'))
    parser.add_argument('--engines',nargs='+',default=['chrome','webkit'])
    parser.add_argument('--pearl-url',default='http://localhost:5001')
    parser.add_argument('--golf-url',default='http://localhost:5002')
    parser.add_argument('--viewports',nargs='+',choices=['desktop','desktop-narrow','desktop-touch','iphone','iphone-classic','iphone-small','iphone-large-text','iphone-landscape','ipad','android','android-tablet'])
    args=parser.parse_args();review(args.output,args.engines,args.pearl_url,args.golf_url,args.viewports)
