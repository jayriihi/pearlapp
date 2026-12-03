"""Local standalone navigation regression with simulated absence and isolated HTML.

Render under Pearl's Python first (--render-only), then use optional Playwright.
The server supplies static files only. Observation/GA traffic is intercepted. No
production or provider requests, cache changes or OS installation are performed.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
BASE='http://localhost:5001'
KEY='upwind:pearl:background-navigation:v1'
UA='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'


def render(output):
    sys.path.insert(0,str(ROOT))
    from app import app
    from flask import render_template_string
    output.mkdir(parents=True,exist_ok=True)
    client=app.test_client()
    for route,name in [('/about','about'),('/analytics-preferences','preferences'),('/wind-map','map')]:
        response=client.get(route,base_url=BASE)
        html=response.text
        if name=='about':html=html.replace('</body>','<input id="resume-state" value="initial"><a id="fixture-prefs" href="/analytics-preferences">Preferences fixture</a></body>')
        (output/(name+'.html')).write_text(html)
    with app.test_request_context('/winds/3?station=crescent',base_url=BASE):
        html=render_template_string('''{% extends "base.html" %}{% block content %}
        <h1>Live Winds fixture</h1><div id="station-fixture"></div>
        <script src="{{ url_for('static',filename='pearl-dashboard.js') }}"></script>
        <script>const station=new URL(location.href).searchParams.get('station')||'pearl';document.getElementById('station-fixture').textContent=station;
        PearlDashboard.startObservationRefresh(window,document,Date.now(),station);</script>{% endblock %}''')
    (output/'winds.html').write_text(html)
    print('Rendered non-weather navigation fixtures:',output)


def review(rendered,output,engines):
    from playwright.sync_api import sync_playwright
    output.mkdir(parents=True,exist_ok=True);rows=[]
    scenarios=['launch','brief','threshold','extended','active','hidden-focus','overlap','screen-lock',
               'manual-history','redirect-history','pagehide-first','hidden-first','activity-priority','activity-brief',
               'winds-exempt','map-exempt','process-restore','ordinary-browser','fullscreen-browser']
    with sync_playwright() as p:
        for engine in engines:
            browser=p.chromium.launch(channel='chrome',headless=True) if engine=='chrome' else p.webkit.launch(headless=True)
            for scenario in scenarios:
                for signal in (['browser'] if scenario in ['ordinary-browser','fullscreen-browser'] else ['ios','media']):
                    context=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,user_agent=UA)
                    positive=signal!='browser';elapsed=[0];epoch=int(time.time());documents=[];errors=[];events=[];refreshes=[];feed_calls=[]
                    context.route('**/*googletagmanager.com/**',lambda r:r.fulfill(content_type='application/javascript',body=''))
                    context.route('**/*google-analytics.com/**',lambda r:r.abort())
                    context.expose_binding('reviewDuration',lambda source,event:events.append(event))
                    context.expose_binding('reviewRefresh',lambda source:refreshes.append(source['page'].url))
                    init='''(() => {
                      const nativeNow=Date.now;const read=()=>Number(sessionStorage.getItem('review:elapsed')||0);
                      Date.now=()=>nativeNow()+read()*1000;
                      window.reviewAdvance=seconds=>sessionStorage.setItem('review:elapsed',String(read()+seconds));
                      const visibility=Object.getOwnPropertyDescriptor(Document.prototype,'visibilityState').get;
                      window.reviewHidden=null;Object.defineProperty(document,'visibilityState',{get:()=>reviewHidden===null?visibility.call(document):reviewHidden?'hidden':'visible'});
                      window.reviewHide=()=>{reviewHidden=true;document.dispatchEvent(new Event('visibilitychange'));};
                      window.reviewResume=()=>{reviewHidden=false;document.dispatchEvent(new Event('visibilitychange'));window.dispatchEvent(new Event('focus'));window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));window.dispatchEvent(new Event('focus'));};
                      window.dataLayer=[];const push=dataLayer.push;dataLayer.push=function(...items){for(const e of items)if(e[0]==='event'&&e[1]==='forecast_duration_select')reviewDuration(e[2]);return push.apply(this,items);};
                    })();'''
                    if signal=='ios':init+="Object.defineProperty(navigator,'standalone',{get:()=>true});"
                    elif signal=='media':init+="const media=matchMedia.bind(window);window.matchMedia=q=>q==='(display-mode: standalone)'?{matches:true,addEventListener(){},removeEventListener(){}}:media(q);"
                    if scenario=='fullscreen-browser':init+="const media=matchMedia.bind(window);window.matchMedia=q=>q==='(display-mode: fullscreen)'?{matches:true,addEventListener(){},removeEventListener(){}}:q==='(display-mode: standalone)'?{matches:false,addEventListener(){},removeEventListener(){}}:media(q);"
                    if scenario=='process-restore':
                        seed=json.dumps({'page':'/about','backgroundedAt':epoch*1000-121000})
                        init+=f"if(!sessionStorage.getItem('review:seeded')){{sessionStorage.setItem('review:seeded','1');sessionStorage.setItem('{KEY}',JSON.stringify({seed}));}}"
                    context.add_init_script(init)
                    def serve(route):
                        path=urlsplit(route.request.url).path;documents.append(route.request.url)
                        name='winds' if path.startswith('/winds/') else 'map' if path=='/wind-map' else 'preferences' if path=='/analytics-preferences' else 'normal' if path=='/dewpointplus' else 'about'
                        html=(rendered/(name+'.html')).read_text()
                        if name=='normal':
                            match=re.search(r'(<script id="activity-forecast-config"[^>]*>)(.*?)(</script>)',html,re.S);cfg=json.loads(match.group(2));cfg['freshness']={'rendered_at':epoch+elapsed[0],'current_valid_at':epoch+elapsed[0]-300,'current_available':True,'retry_at':0}
                            html=html[:match.start(2)]+json.dumps(cfg)+html[match.end(2):]
                        html=html.replace('</body>','<script>if(window.refreshPearlPage){const actual=refreshPearlPage;window.refreshPearlPage=()=>{reviewRefresh();actual();};}</script></body>')
                        route.fulfill(content_type='text/html',body=html)
                    context.route(BASE+'/**',lambda r:serve(r) if urlsplit(r.request.url).path in ['/about','/analytics-preferences','/wind-map','/dewpointplus'] or urlsplit(r.request.url).path.startswith('/winds/') else r.continue_())
                    def feed(route):
                        feed_calls.append(route.request.url);now=datetime.now(timezone.utc).isoformat()
                        route.fulfill(content_type='application/json',body=json.dumps({'status':'live','server_time':now,'poll_interval_seconds':60,'stale_after_seconds':360,'observation':{'station':'pearl','observed_at':now,'direction_deg':45,'speed_kts':18.2}}))
                    context.route('**/wind-map/observation',feed)
                    def map_hook(route):
                        response=route.fetch();route.fulfill(response=response,body='L.Map.addInitHook(function(){window.reviewMap=this;});\n'+response.text())
                    context.route('**/static/wind-map/map.js',map_hook)
                    page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                    def advance(seconds):elapsed[0]+=seconds;page.evaluate('reviewAdvance',seconds)
                    def settled():page.wait_for_load_state('networkidle');page.wait_for_timeout(100)
                    def unchanged(action):
                        before=len(documents);action();page.wait_for_timeout(180);assert len(documents)==before,documents
                    def navigate_home():
                        before=len(documents)
                        with page.expect_navigation(wait_until='networkidle'):page.evaluate('reviewResume()')
                        settled();assert page.url==BASE+'/winds/1';assert len(documents)==before+1,documents
                        unchanged(lambda:page.evaluate('reviewResume()'))
                    path='/' if scenario=='launch' else '/winds/3?station=crescent' if scenario=='winds-exempt' else '/wind-map' if scenario=='map-exempt' else '/dewpointplus' if scenario.startswith('activity-') else '/about'
                    page.goto(BASE+path,wait_until='networkidle');settled()
                    if scenario=='launch':assert page.url==BASE+'/winds/1'
                    elif scenario=='process-restore':assert page.url==BASE+'/winds/1';assert len(documents)==2
                    elif scenario in ['brief','ordinary-browser','fullscreen-browser']:
                        page.locator('#resume-state').fill('preserve me');page.evaluate('reviewHide()');advance(119 if scenario=='brief' else 7200)
                        unchanged(lambda:page.evaluate('reviewResume()'));assert page.url==BASE+'/about';assert page.locator('#resume-state').input_value()=='preserve me'
                        if not positive:assert page.evaluate(f"sessionStorage.getItem('{KEY}')") is None
                    elif scenario=='active':
                        page.locator('#resume-state').fill('active');advance(86400);unchanged(lambda:page.evaluate('reviewResume()'));assert page.locator('#resume-state').input_value()=='active'
                    elif scenario in ['threshold','extended','screen-lock','overlap','hidden-focus']:
                        page.evaluate('reviewHide()');advance(120 if scenario=='threshold' else 7200)
                        if scenario=='hidden-focus':unchanged(lambda:page.evaluate("window.dispatchEvent(new Event('focus'))"))
                        navigate_home();assert not refreshes,refreshes
                    elif scenario=='redirect-history':
                        page.evaluate("location.hash='first';location.hash='second'")
                        page.evaluate('reviewHide()');advance(120);navigate_home()
                        page.go_back(wait_until='networkidle');settled();assert page.url==BASE+'/about#first'
                        assert page.evaluate('pearlHomeResumeNavigation.claimNavigation()') is False
                        page.evaluate('reviewHide()');advance(120);navigate_home()
                    elif scenario=='manual-history':
                        page.locator('#fixture-prefs').click();settled();assert page.url==BASE+'/analytics-preferences'
                        advance(7200);page.go_back(wait_until='networkidle');settled();assert page.url==BASE+'/about'
                    elif scenario in ['pagehide-first','hidden-first']:
                        if scenario=='hidden-first':page.evaluate('reviewHide()')
                        page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}))")
                        if scenario=='pagehide-first':page.evaluate('reviewHide()')
                        advance(7200);unchanged(lambda:page.evaluate('reviewResume()'));assert page.url==BASE+'/about'
                    elif scenario.startswith('activity-'):
                        page.wait_for_function('!!Chart.getChart("dewPointChart")');page.locator('[data-duration="7d"]').click()
                        page.evaluate('window.reviewChart=Chart.getChart("dewPointChart")')
                        page.evaluate('reviewHide()');advance(119 if scenario=='activity-brief' else 7200)
                        if scenario=='activity-priority':
                            navigate_home();assert len([u for u in documents if '/dewpointplus' in u])==1
                            assert not refreshes,refreshes
                            assert page.evaluate("sessionStorage.getItem('upwind:activity:resume:v1')") is None
                        else:
                            unchanged(lambda:page.evaluate('reviewResume()'));assert page.locator('[data-duration="7d"]').get_attribute('aria-pressed')=='true'
                            assert page.evaluate('reviewChart===Chart.getChart("dewPointChart")')
                        assert len(events)==1,events
                    elif scenario=='winds-exempt':
                        page.evaluate('reviewHide()');advance(7200)
                        with page.expect_navigation(wait_until='networkidle'):page.evaluate('reviewResume()')
                        settled();assert page.url==BASE+path;assert page.locator('#station-fixture').inner_text()=='crescent'
                        assert len(refreshes)==1,refreshes
                    else:
                        page.wait_for_function('!!window.reviewMap')
                        page.evaluate('reviewMap.setView([32.3,-64.81],12.5)')
                        before=page.evaluate('({center:reviewMap.project(reviewMap.getCenter(),reviewMap.getZoom()),zoom:reviewMap.getZoom()})')
                        page.evaluate('window.originalMap=reviewMap')
                        page.evaluate('reviewHide()');advance(7200);unchanged(lambda:page.evaluate('reviewResume()'))
                        after=page.evaluate('({center:reviewMap.project(reviewMap.getCenter(),reviewMap.getZoom()),zoom:reviewMap.getZoom()})')
                        # Existing map layout rounds its centre by up to one pixel.
                        assert before['zoom']==after['zoom'] and page.evaluate('originalMap===reviewMap')
                        assert all(abs(before['center'][axis]-after['center'][axis])<=1.1 for axis in ['x','y']),(before,after)
                        assert len(feed_calls)>=2
                    assert not errors,errors
                    if not scenario.startswith('activity-'):assert not events,events
                    row={'engine':engine,'scenario':scenario,'signal':signal,'documents':len(documents),'passed':True}
                    rows.append(row);print(json.dumps(row),flush=True);(output/'results.json').write_text(json.dumps(rows,indent=2));context.close()
            browser.close()
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--render-only',action='store_true')
    parser.add_argument('--rendered',type=Path,default=Path('/private/tmp/upwind-home-screen-resume/fixtures'))
    parser.add_argument('--output',type=Path,default=Path('/private/tmp/upwind-home-screen-resume/browser'))
    parser.add_argument('--engines',nargs='+',choices=['chrome','webkit'],default=['chrome','webkit'])
    args=parser.parse_args();render(args.rendered) if args.render_only else review(args.rendered,args.output,args.engines)
