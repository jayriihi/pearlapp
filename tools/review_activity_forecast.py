"""Offline Activity Conditions browser regression and visual baseline comparison.

Render fixture pages with Pearl's Python environment first (--render-only), then
run browsers with the existing optional Playwright review environment. Provider
and GA traffic are never sent by browser fixtures. The local server serves static
assets only. Screenshots and JSON results stay outside the repository.
"""
import argparse
import copy
import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def render_pages(output, fixture_file):
    from unittest.mock import Mock, patch
    import importlib.util
    sys.path.insert(0, str(ROOT))
    from app import app, views
    from app.activity_forecast import ForecastResult, ForecastCache, normalize
    spec = importlib.util.spec_from_file_location('activity_fixture', ROOT/'tests/test_activity_forecast.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    data = json.loads(fixture_file.read_text()) if fixture_file else module.fixture()
    now = data['current']['time']
    output.mkdir(parents=True, exist_ok=True)
    variants = {'normal': data, 'missing-current': {**data, 'current': {}}, 'stale': data, 'unavailable': None}
    partial = copy.deepcopy(data)
    partial['hourly']['dew_point_2m'][25] = None
    partial['hourly']['relative_humidity_2m'][30] = None
    partial['hourly']['temperature_2m'][35] = None
    variants['partial'] = partial
    missing_metric = copy.deepcopy(data)
    missing_metric['hourly']['relative_humidity_2m'] = None
    variants['missing-metric'] = missing_metric
    for name, payload in variants.items():
        result = ForecastResult(normalize(payload), now, name == 'stale') if payload else ForecastResult()
        if name == 'stale':
            result.fetched_at = now - 7200
            result.payload['current'] = None
        with patch.object(views, 'ForecastCache', return_value=Mock(get=lambda: result)), \
             patch.object(views, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime.fromtimestamp(now, timezone.utc)
            response = app.test_client().get('/dewpointplus', base_url='http://localhost:5001')
        assert response.status_code == (503 if payload is None else 200)
        (output / (name + '.html')).write_bytes(response.data)
    # Exercise the real cache decision path before rendering recovery/failure
    # pages. Only time and provider responses are simulated; no API is called.
    for name, elapsed in [('after-30-minutes',1801), ('after-two-hours',7200),
                          ('after-overnight',43200), ('sync-timeout',7200),
                          ('sync-backoff',7200), ('recent-cache-old-current',60)]:
        with tempfile.TemporaryDirectory() as directory:
            instant = [now]
            cache = ForecastCache(directory, clock=lambda: instant[0], fetch=lambda: normalize(module.fixture(instant[0])))
            cache.get()
            instant[0] += elapsed
            if name == 'recent-cache-old-current':
                entry = cache._entry(); entry['payload']['current']['timestamp'] = int(instant[0] - 1801)
                cache._write('gfs-v1.json', entry)
            if name in ('sync-timeout', 'sync-backoff'):
                import requests
                cache.fetch = Mock(side_effect=requests.Timeout())
                if name == 'sync-backoff': cache.get()
            with patch.object(views, 'ForecastCache', return_value=cache), patch.object(views, 'datetime', wraps=datetime) as clock:
                clock.now.return_value = datetime.fromtimestamp(instant[0], timezone.utc)
                response = app.test_client().get('/dewpointplus')
            assert response.status_code == 200
            (output/(name+'.html')).write_bytes(response.data)
            response.close()
    # Original production input series, independent of provider, for visual comparison.
    baseline_fixture = Path('/private/tmp/upwind-activity-forecast/provider-fixture.json')
    if baseline_fixture.exists():
        original = json.loads(baseline_fixture.read_text())
        hourly = [{'timestamp':h['dt'], 'temp':h.get('temp'), 'humidity':h.get('humidity'), 'dew_point':h['dew_point']} for h in original['hourly'][:48]]
        import re
        html = (output/'normal.html').read_text()
        pattern = r'(<script id="activity-forecast-config"[^>]*>)(.*?)(</script>)'
        match = re.search(pattern, html, re.S)
        config = json.loads(match.group(2)); config['hourly'] = hourly
        html = html[:match.start(2)] + json.dumps(config) + html[match.end(2):]
        (output/'visual-baseline.html').write_text(html)
    print('Rendered forecast and real-cache recovery scenarios, plus optional original-series visual page:', output)


def review(output, rendered, baseline, engines):
    from playwright.sync_api import sync_playwright
    output.mkdir(parents=True, exist_ok=True)
    results = []
    url = 'http://localhost:5001/dewpointplus'
    iphone = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'
    with sync_playwright() as p:
        for engine in engines:
            browser = p.chromium.launch(channel='chrome', headless=True) if engine == 'chrome' else p.webkit.launch(headless=True)
            profiles = [('desktop', 1440, 1000), ('iphone', 390, 844), ('classic', 375, 667), ('narrow', 350, 700), ('small', 320, 568),
                        ('landscape', 844, 390), ('ipad', 1024, 768), ('large-text', 390, 844)]
            for label, width, height in profiles:
                ctx = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1,
                    has_touch=label != 'desktop', is_mobile=label not in ('desktop', 'ipad'), timezone_id='Asia/Tokyo',
                    **({'user_agent': iphone} if label != 'desktop' else {}))
                ctx.route('**/*googletagmanager.com/**', lambda r: r.fulfill(content_type='application/javascript', body=''))
                ctx.route('**/*google-analytics.com/**', lambda r: r.abort())
                ctx.route(url, lambda r: r.fulfill(content_type='text/html', body=(rendered/('visual-baseline.html' if baseline else 'normal.html')).read_text()))
                ctx.add_init_script("localStorage.setItem('upwind:activity:forecast-duration:v1','7d')")
                page = ctx.new_page(); errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(url, wait_until='networkidle'); page.wait_for_function('!!Chart.getChart("dewPointChart")')
                assert page.title() == 'Bermuda Activity Conditions'
                assert page.locator('.activity-title').count() == 0
                assert page.locator('#conditions-heading').inner_text() == 'BERMUDA CURRENT CONDITIONS'
                assert page.locator('.current-valid').inner_text().startswith('Valid ')
                if label in ('desktop', 'iphone', 'classic'):
                    assert page.evaluate('''() => {
                      const row=document.querySelector('.current-summary'),summary=row.querySelector('.condition-summary').getBoundingClientRect(),
                        valid=row.querySelector('.current-valid').getBoundingClientRect(),box=row.getBoundingClientRect();
                      return Math.max(summary.top,valid.top)<Math.min(summary.bottom,valid.bottom)&&
                        Math.abs(valid.right-(box.right-parseFloat(getComputedStyle(row).paddingRight)))<1;
                    }'''), 'Comfort classification and right-aligned valid time must share a row'
                page.evaluate('document.fonts.ready')
                if label == 'large-text': page.add_style_tag(content='html { font-size: 200% !important; }')
                page.evaluate('Chart.getChart("dewPointChart").stop(); Chart.getChart("dewPointChart").options.animation=false')
                events = lambda: page.evaluate('dataLayer.filter(e=>e[0]==="event"&&e[1]==="forecast_duration_select").map(e=>e[2])')
                assert events() == []
                assert page.locator('[data-duration="48h"]').get_attribute('aria-pressed') == 'true'
                if label in ('iphone', 'classic'):
                    assert page.evaluate('''() => {
                      const boxes=[...document.querySelectorAll('.primary-reading,.support-reading strong')].map(e=>e.getBoundingClientRect());
                      return boxes.length===3&&Math.max(...boxes.map(b=>b.top))<Math.min(...boxes.map(b=>b.bottom));
                    }'''), 'Current readings no longer share a mobile row'
                assert page.evaluate('''() => document.querySelector('main details').getBoundingClientRect().top>
                  document.querySelector('.comfort-legend').getBoundingClientRect().bottom'''), 'Attribution must follow the comfort scale'
                requests = []; ctx.on('request', lambda r: requests.append(r.url))
                visual_comparisons = []
                for metric in ['dew', 'temp', 'humidity']:
                    page.locator(f'[data-metric="{metric}"]').click()
                    page.evaluate('Chart.getChart("dewPointChart").stop(); Chart.getChart("dewPointChart").update("none")')
                    if baseline and label in ('desktop', 'iphone', 'classic'):
                        path = output/f'{engine}-{label}-{metric}-hourly-chart.png'
                        page.locator('.chart-container').screenshot(path=str(path))
                        expected = baseline/f'{engine}-{label}-{metric}-chart.png'
                        comparison = page.evaluate("""async sources => {
                          const images=await Promise.all(sources.map(source=>new Promise((resolve,reject)=>{const i=new Image();i.onload=()=>resolve(i);i.onerror=reject;i.src=source;})));
                          const [a,b]=images;if(a.width!==b.width||a.height!==b.height)return {sameSize:false};
                          const canvas=document.createElement('canvas');canvas.width=a.width;canvas.height=a.height;
                          const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(a,0,0);const first=ctx.getImageData(0,0,a.width,a.height).data;
                          ctx.clearRect(0,0,a.width,a.height);ctx.drawImage(b,0,0);const second=ctx.getImageData(0,0,a.width,a.height).data;
                          let changed=0;for(let i=0;i<first.length;i+=4)if(first[i]!==second[i]||first[i+1]!==second[i+1]||first[i+2]!==second[i+2])changed++;
                          return {sameSize:true,changed,pixels:a.width*a.height};
                        }""", ['data:image/png;base64,'+base64.b64encode(file.read_bytes()).decode() for file in [path,expected]])
                        assert comparison['sameSize'],path
                        changed=comparison['changed']
                        visual_comparisons.append({'metric':metric,'changed_pixels':changed,'pixels':comparison['pixels']})
                        assert changed / comparison['pixels'] < .08, (path, changed, 'unexpected visual change beyond curve/tick refinements')
                assert events() == []
                # All six combinations retain the chosen metric, use real values,
                # and require no network calls after the page finishes loading.
                for metric in ['dew', 'humidity', 'temp']:
                    page.locator('[data-duration="48h"]').click()
                    page.locator(f'[data-metric="{metric}"]').click()
                    layout = '''() => {
                      const card=document.querySelector('.forecast-card').getBoundingClientRect(),
                        chart=document.querySelector('.chart-container').getBoundingClientRect(),
                        copy=document.querySelector('.forecast-heading-copy').getBoundingClientRect(),
                        toggle=document.querySelector('.duration-controls').getBoundingClientRect();
                      return {top:chart.top-card.top,height:card.height,chartHeight:chart.height,
                        beside:toggle.top<copy.bottom&&toggle.bottom>copy.top};
                    }'''
                    hourly_layout = page.evaluate(layout)
                    page.locator('[data-duration="7d"]').click()
                    weekly_layout = page.evaluate(layout)
                    for dimension in ['top','height','chartHeight']:
                        assert abs(hourly_layout[dimension]-weekly_layout[dimension]) < .1, (label, hourly_layout, weekly_layout)
                    if label in ['iphone','classic']:
                        assert hourly_layout['beside'] and weekly_layout['beside'], (label, weekly_layout)
                    if label in ['narrow','small','large-text']:
                        assert not hourly_layout['beside'] and not weekly_layout['beside'], (label, weekly_layout)
                    facts = page.evaluate('''() => {const c=Chart.getChart('dewPointChart');return {metric:c.$metric,duration:c.$duration,data:c.data.datasets[0].data,type:c.data.datasets[0].type,tension:c.data.datasets[0].tension,radius:c.data.datasets[0].pointRadius,min:c.scales.y.min,max:c.scales.y.max}}''')
                    assert facts['metric'] == metric and facts['duration'] == '7d'
                    assert len(facts['data']) == 56
                    assert facts['type'] == 'line' and facts['tension'] == .28 and facts['radius'] == 0
                    if metric != 'temp': assert [facts['min'], facts['max']] == ([45,85] if metric == 'dew' else [0,100])
                    assert page.evaluate('Chart.getChart(\"dewPointChart\").data.datasets[0].cubicInterpolationMode') == 'monotone'
                    # Inspect actual Bezier segments, not just interpolation configuration.
                    assert page.evaluate('''() => {
                      const points=Chart.getChart('dewPointChart').getDatasetMeta(0).data;
                      for(let i=1;i<points.length;i++) {
                        const a=points[i-1],b=points[i];if(a.skip||b.skip)continue;
                        if(!Number.isFinite(a.cp2y)||!Number.isFinite(b.cp1y))return false;
                        for(let n=0;n<=20;n++) {
                          const t=n/20,u=1-t,y=u*u*u*a.y+3*u*u*t*a.cp2y+3*u*t*t*b.cp1y+t*t*t*b.y;
                          if(y<Math.min(a.y,b.y)-.001||y>Math.max(a.y,b.y)+.001)return false;
                        }
                      }return true;
                    }'''), 'Curve introduced an artificial extremum'
                    assert page.locator('#forecast-heading').inner_text() == '7-day forecast'
                    assert page.locator('#forecast-subtitle').inner_text() == 'Three-hourly conditions'
                    assert not page.evaluate('document.documentElement.scrollWidth>innerWidth')
                    page.wait_for_timeout(200)  # Allow existing Bootstrap button colour transitions to settle.
                    page.locator('.forecast-card').screenshot(path=str(output/f'{engine}-{label}-{metric}-weekly.png'))
                assert requests == [], requests
                # Keep touch pinning and outside dismissal, in both resolutions.
                for period in ['7d', '48h']:
                    page.locator('[data-metric="dew"]').click()
                    page.locator(f'[data-duration="{period}"]').click()
                    page.locator('.chart-container').scroll_into_view_if_needed()
                    page.evaluate('Chart.getChart("dewPointChart").stop(); Chart.getChart("dewPointChart").update("none")')
                    point = page.evaluate('''() => {const c=Chart.getChart('dewPointChart'),p=c.getDatasetMeta(0).data[2],r=c.canvas.getBoundingClientRect();return {x:r.x+p.x,y:r.y+p.y}}''')
                    # Touch contexts test the actual tap event; desktop uses mouse.
                    if label == 'desktop': page.mouse.move(point['x'], point['y'])
                    else: page.touchscreen.tap(point['x'], point['y'])
                    page.wait_for_function('Chart.getChart("dewPointChart").tooltip.getActiveElements().length>0')
                    tooltip = page.evaluate('''() => {
                      const c=Chart.getChart('dewPointChart'),item=c.tooltip.dataPoints[0];
                      return {raw:item.raw,text:c.tooltip.body[0].lines.join(' '),title:c.tooltip.title[0],stamp:c.data.labels[item.dataIndex]};
                    }''')
                    assert str(tooltip['raw']).removesuffix('.0') in tooltip['text'], tooltip
                    assert ':' in tooltip['title'] and '2026' in tooltip['title'], tooltip
                    if label == 'desktop':
                        page.wait_for_timeout(2100)
                        assert page.evaluate('Chart.getChart("dewPointChart").tooltip.getActiveElements().length>0')
                    page.locator('#forecast-heading').click()
                    assert page.evaluate('Chart.getChart("dewPointChart").tooltip.getActiveElements().length===0')
                if label == 'iphone':
                    page.evaluate('window.reviewChart=Chart.getChart("dewPointChart")')
                    for period in ['48h', '7d']:
                        for metric in ['dew', 'temp', 'humidity']:
                            page.locator(f'[data-duration="{period}"]').click()
                            page.locator(f'[data-metric="{metric}"]').click()
                            page.locator('.chart-container').scroll_into_view_if_needed()
                            point = page.evaluate('''() => {const c=window.reviewChart,p=c.getDatasetMeta(0).data[2],r=c.canvas.getBoundingClientRect();return {x:r.x+p.x,y:r.y+p.y}}''')
                            page.touchscreen.tap(point['x'], point['y'])
                            page.wait_for_function('window.reviewChart.tooltip.getActiveElements().length>0')
                            # A new held touch cancels the first release's pending timer.
                            page.dispatch_event('#dewPointChart', 'pointerdown', {'pointerType':'touch','pointerId':99})
                            page.wait_for_timeout(2100)
                            assert page.evaluate('window.reviewChart.tooltip.getActiveElements().length>0')
                            page.dispatch_event('#dewPointChart', 'pointerup', {'pointerType':'touch','pointerId':99})
                            page.wait_for_timeout(1700)
                            assert page.evaluate('window.reviewChart.tooltip.getActiveElements().length>0')
                            page.wait_for_function('window.reviewChart.tooltip.getActiveElements().length===0', timeout=1500)
                            assert page.evaluate('window.reviewChart.getActiveElements().length===0')
                            assert page.evaluate('window.reviewChart===Chart.getChart("dewPointChart")')
                    assert requests == [], requests
                    page.locator('[data-duration="48h"]').click()
                before = len(events())
                page.locator('[data-duration="7d"]').click()
                assert len(events()) == before + 1
                page.locator('[data-duration="7d"]').click(); assert len(events()) == before + 1
                # Restoring an existing document must preserve its in-memory view.
                page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
                assert page.evaluate('Chart.getChart("dewPointChart").$duration') == '7d'
                page.reload(wait_until='networkidle'); page.wait_for_function('!!Chart.getChart("dewPointChart")')
                assert page.evaluate('Chart.getChart("dewPointChart").$duration') == '48h'
                assert events() == []
                # Standalone display context must not change data or selection behaviour.
                page.evaluate("Object.defineProperty(navigator,'standalone',{get:()=>true,configurable:true})")
                page.locator('[data-duration="7d"]').click(); assert len(events()) == 1
                assert not errors, errors
                row = {'engine':engine,'profile':label,'passed':True,'hourly_visual_comparisons':visual_comparisons}
                results.append(row); (output/'results.json').write_text(json.dumps(results, indent=2))
                print(engine, label, 'PASS', visual_comparisons, flush=True); ctx.close()
            for variant in ['partial','missing-metric','missing-current','stale','unavailable',
                            'after-30-minutes','after-two-hours','after-overnight','recent-cache-old-current','sync-timeout','sync-backoff']:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                ctx.route('**/*googletagmanager.com/**',lambda r:r.fulfill(content_type='application/javascript',body=''))
                ctx.route('**/*google-analytics.com/**',lambda r:r.abort())
                ctx.route(url,lambda r:r.fulfill(content_type='text/html',body=(rendered/(variant+'.html')).read_text()))
                ctx.add_init_script("localStorage.setItem('upwind:activity:forecast-duration:v1','7d')")
                page=ctx.new_page();page.goto(url,wait_until='networkidle');page.wait_for_function('!!Chart.getChart("dewPointChart")')
                assert page.evaluate('dataLayer.filter(e=>e[0]==="event"&&e[1]==="forecast_duration_select").length')==0
                if variant=='unavailable':
                    assert page.locator('[data-duration="7d"]').is_disabled()
                    assert page.locator('[data-duration="48h"]').is_disabled()
                    assert page.evaluate("localStorage.getItem('upwind:activity:forecast-duration:v1')")=='7d'
                    assert 'temporarily unavailable' in page.locator('#forecast-status').inner_text()
                else:
                    assert page.evaluate('Chart.getChart("dewPointChart").$duration')=='48h'
                    page.locator('[data-duration="7d"]').click()
                    for metric in ['dew','temp','humidity']:
                        page.locator(f'[data-metric="{metric}"]').click()
                        if variant=='missing-metric' and metric=='humidity':assert '0 of 56' in page.locator('#forecast-status').inner_text()
                    if variant=='stale':assert 'Forecast update delayed' in page.locator('main').inner_text()
                    if variant.startswith('after-') or variant == 'recent-cache-old-current':
                        assert page.locator('.current-valid').count() == 1
                        assert 'Forecast update delayed' not in page.locator('main').inner_text()
                        assert 'Current model conditions temporarily unavailable' not in page.locator('main').inner_text()
                    if variant in ('sync-timeout','sync-backoff'):
                        assert 'Forecast update delayed' in page.locator('main').inner_text()
                        assert 'Current model conditions temporarily unavailable' in page.locator('main').inner_text()
                results.append({'engine':engine,'profile':variant,'passed':True});(output/'results.json').write_text(json.dumps(results,indent=2))
                print(engine,variant,'PASS',flush=True);ctx.close()
            browser.close()
    return results


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--render-only',action='store_true')
    parser.add_argument('--fixture',type=Path)
    parser.add_argument('--output',type=Path,default=Path('/private/tmp/upwind-activity-forecast/review'))
    parser.add_argument('--rendered',type=Path,default=Path('/private/tmp/upwind-activity-forecast/fixtures'))
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--engines',nargs='+',default=['chrome','webkit'])
    args=parser.parse_args()
    if args.render_only: render_pages(args.output,args.fixture)
    else: review(args.output,args.rendered,args.baseline,args.engines)
