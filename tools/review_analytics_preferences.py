"""Local analytics network regression. Real Google library, intercepted collection.

No GA payloads are delivered. Production-shaped origins serve local app content.
Requires both local servers and the optional Playwright review environment.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import sync_playwright

GA = '**/*google-analytics.com/**'
UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'


def setup(context, aliases):
    requests, events, payloads = [], [], []
    for origin, local in aliases.items():
        def local_content(route, request, origin=origin, local=local):
            response = route.fetch(url=local + route.request.url[len(origin):])
            route.fulfill(response=response)
        context.route(origin + '/**', local_content)
    def collect(route):
        request = route.request
        query = parse_qs(urlsplit(request.url).query)
        for line in (request.post_data or '').splitlines() or ['']:
            data = {**query, **parse_qs(line)}
            events.extend(data.get('en', []))
            payloads.append({key:value for key,value in data.items() if key == 'en' or key.startswith(('ep.', 'epn.'))})
        route.fulfill(status=204, body='')
    context.route(GA, collect)
    context.route('**/analytics.google.com/**', collect)
    context.on('request', lambda r: requests.append(r.url) if any(domain in r.url for domain in ['googletagmanager.com', 'google-analytics.com', 'analytics.google.com']) else None)
    def observation(route):
        now = datetime.now(timezone.utc).isoformat()
        route.fulfill(content_type='application/json', body=json.dumps({
            'status':'live','server_time':now,'poll_interval_seconds':60,'stale_after_seconds':360,
            'observation':{'station':'pearl','observed_at':now,'direction_deg':45,'speed_kts':18.2}}))
    context.route('**/golf-map/observation', observation)
    context.route('**/wind-map/observation', observation)
    return requests, events, payloads


def menu(page, app):
    if app == 'golf':
        page.select_option('#course-select', '__install__')
    else:
        if not page.locator('[data-install-open]').is_visible():
            page.locator('.navbar-toggler').click()
        page.locator('[data-install-open]').click()
    page.wait_for_selector('#install-dialog[open]')


def ready(page, app):
    page.wait_for_function('typeof UpwindAnalytics !== "undefined"')
    if app == 'golf': page.wait_for_selector('[data-hole="6"]')


def run(output, engines):
    output.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        for engine in engines:
            launcher = p.chromium if engine == 'chrome' else p.webkit
            launch = {'channel':'chrome'} if engine == 'chrome' else {}
            browser = launcher.launch(headless=True, **launch)
            for origins in ['local-ports', 'production-domains-local-content']:
                bases = {'pearl':'http://localhost:5001','golf':'http://localhost:5002'} if origins == 'local-ports' else {'pearl':'https://pearl.upwindsports.com','golf':'https://golf.upwindsports.com'}
                aliases = {} if origins == 'local-ports' else {bases['pearl']:'http://localhost:5001',bases['golf']:'http://localhost:5002'}
                for app in ['pearl', 'golf']:
                    for standalone in [False, True]:
                        context = browser.new_context(viewport={'width':390,'height':844}, is_mobile=True, has_touch=True, user_agent=UA)
                        if standalone: context.add_init_script("Object.defineProperty(navigator,'standalone',{get:()=>true})")
                        requests, events, payloads = setup(context, aliases)
                        page = context.new_page(); errors=[]
                        page.on('pageerror', lambda e:errors.append(str(e)))
                        base = bases[app]; home = '/about' if app == 'pearl' else '/golf-map/mid-ocean?hole=5'
                        # Preferences itself, including toggles, has no Google activity.
                        page.goto(base+'/analytics-preferences', wait_until='networkidle')
                        assert 'enabled' in page.locator('#analytics-status').inner_text()
                        assert not requests, requests
                        page.locator('#analytics-toggle').click()
                        assert 'excluded' in page.locator('#analytics-status').inner_text()
                        assert page.locator('#analytics-save-error').is_hidden()
                        assert not requests, requests
                        page.reload(wait_until='networkidle')
                        assert 'excluded' in page.locator('#analytics-status').inner_text()
                        page.goto(base+home, wait_until='networkidle');ready(page, app)
                        assert page.evaluate('window["ga-disable-G-BTFXTC61KN"]') is True
                        assert page.locator('script[src*="googletagmanager"]').count()==0
                        if app == 'golf':
                            page.locator('[data-hole="6"]').dispatch_event('click')
                            assert page.locator('#course-map').get_attribute('data-hole')=='6'
                        menu(page, app)
                        page.locator('[data-install-app="'+app+'"]').click()
                        assert page.locator('#install-details').is_visible()
                        page.locator('#install-back').click()
                        page.locator('#install-title').click(click_count=5, delay=120)
                        page.wait_for_url('**/analytics-preferences?return_to=*')
                        assert len(context.pages)==1
                        assert 'excluded' in page.locator('#analytics-status').inner_text()
                        assert urlsplit(page.url).netloc==urlsplit(base).netloc
                        assert not requests and not events, (requests, events)
                        # Persisted storage survives a new browser context (separate
                        # from the actual Chrome process-restart check below).
                        state = context.storage_state()
                        saved = output/f'{engine}-{origins}-{app}-{standalone}-state.json'
                        saved.write_text(json.dumps(state))
                        return_to = page.locator('main a').get_attribute('href')
                        assert return_to.startswith('/about' if app == 'pearl' else '/golf-map/mid-ocean')
                        if app == 'golf': assert 'hole=6' in return_to
                        page.locator('#analytics-toggle').click()
                        assert 'enabled' in page.locator('#analytics-status').inner_text()
                        assert not requests, requests
                        page.locator('main a').click();ready(page, app)
                        page.wait_for_function('typeof google_tag_manager !== "undefined"')
                        page.wait_for_timeout(5500)  # Google's normal event batching window.
                        assert sum('googletagmanager.com/gtag/js?' in u for u in requests)==1
                        assert page.evaluate('window["ga-disable-G-BTFXTC61KN"]') is False
                        assert events.count('page_view')==1, events
                        if app == 'golf':
                            page.locator('[data-hole="7"]').dispatch_event('click')
                        menu(page, app)
                        page.locator('[data-install-app="'+app+'"]').click()
                        page.wait_for_timeout(5500)
                        assert events.count('install_menu_open')==1, events
                        assert events.count('install_app_select')==1, events
                        assert events.count('install_instructions_view')==1, events
                        if app == 'golf':assert events.count('hole_select')==1, events
                        if app == 'golf':
                            hole = next(item for item in payloads if item.get('en') == ['hole_select'])
                            assert hole.get('ep.course') == ['mid_ocean'] and hole.get('epn.hole_number') == ['7'], hole
                        selection = next(item for item in payloads if item.get('en') == ['install_app_select'])
                        assert selection.get('ep.source_app') == [app] and selection.get('ep.target_app') == [app], selection
                        # Saving in another same-origin tab disables an already
                        # loaded tag. History restoration also synchronizes it.
                        prefs=context.new_page();prefs.goto(base+'/analytics-preferences',wait_until='networkidle')
                        prefs.locator('#analytics-toggle').click()
                        page.wait_for_function('window["ga-disable-G-BTFXTC61KN"]===true')
                        before=len(requests)
                        page.evaluate("gtag('event','page_view'); window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})); window.scrollTo(0,document.body.scrollHeight)")
                        page.wait_for_timeout(1200)
                        assert len(requests)==before, requests[before:]
                        assert not errors, errors
                        row={'engine':engine,'origins':origins,'app':app,'standalone':standalone,'passed':True,'normal_events':events,'excluded_collection_requests':0}
                        results.append(row);(output/'results.json').write_text(json.dumps(results,indent=2));print(engine,origins,app,standalone,'PASS',flush=True)
                        context.close()
                        restored=browser.new_context(storage_state=state); restored_requests,_,_=setup(restored,aliases)
                        restored_page=restored.new_page();restored_page.goto(base+home,wait_until='networkidle')
                        assert restored_page.evaluate('window["ga-disable-G-BTFXTC61KN"]') is True
                        assert not restored_requests, restored_requests
                        restored.close()
            browser.close()
        # Real Chromium process restart with an on-disk persistent profile.
        profile = output/'chrome-profile'
        for stage in ['save', 'restart']:
            context=p.chromium.launch_persistent_context(str(profile),channel='chrome',headless=True)
            requests,_,_=setup(context,{})
            page=context.new_page()
            for app, base in [('pearl','http://localhost:5001'),('golf','http://localhost:5002')]:
                page.goto(base+'/analytics-preferences',wait_until='networkidle')
                if stage=='save':page.locator('#analytics-toggle').click()
                assert 'excluded' in page.locator('#analytics-status').inner_text()
            assert not requests,requests
            context.close()
        print('CHROME_ACTUAL_PROCESS_RESTART PASS',flush=True)
        (output/'restart-result.json').write_text(json.dumps({'engine':'chrome','apps':['pearl','golf'],'actual_process_restart':True,'passed':True},indent=2))
    return results


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('/private/tmp/upwind-analytics-review/browser'))
    parser.add_argument('--engines',nargs='+',choices=['chrome','webkit'],default=['chrome','webkit'])
    args=parser.parse_args();run(args.output,args.engines)
