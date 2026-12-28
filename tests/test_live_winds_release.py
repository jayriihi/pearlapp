"""Production transition contracts, isolated from live providers and credentials."""
from datetime import datetime, timezone
from unittest.mock import patch
import json
import re
import unittest
from app import app
from app.live_trace.data import summarize

STAMP = datetime(2026,12,27,18,tzinfo=timezone.utc).timestamp()
OBS = summarize([dict(timestamp=STAMP-i*300,speed=10+i%3,gust=20+i%4,direction=(355+i)%360) for i in range(100)][::-1],8,STAMP)

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        config=patch.dict(app.config,LIVE_TRACE_ENABLED=True,LIVE_TRACE_DEFAULT=True,NAVIGATION_ENV='production',LIVE_TRACE_WG_ENABLED=False,LIVE_TRACE_SIMULATED_FORECAST=True)
        config.start();self.addCleanup(config.stop)
        read=patch('app.live_trace.read_station',return_value=OBS);read.start();self.addCleanup(read.stop)
        self.client=app.test_client()

    def get(self,path,**kwargs):
        return self.client.get(path,base_url='https://pearl.upwindsports.com',**kwargs)

    def test_existing_entry_points_transition_without_persistent_redirect_or_lost_preferences(self):
        for path,hours in [('/',1),('/home',1),('/winds/1',1),('/winds/3',3),('/winds/8',8),('/graph_3hr',3),('/graph_8hr',8)]:
            r=self.get(path+'?station=nmb&forecast_resolution=off&hours=99&_install=pearl')
            self.assertEqual(r.status_code,302)
            self.assertEqual(r.headers['Cache-Control'],'no-store')
            self.assertIn(f'/live-trace/{hours}?',r.location)
            for value in ['station=nmb','forecast_resolution=off','_install=pearl']:self.assertIn(value,r.location)
        self.assertEqual(self.get('/wind-map?hours=3&station=nmb').location,'/live-trace/map?hours=3&station=nmb')
        for path in ['/winds/3', '/wind-map']:
            redirect=self.get(path+'?_external=1&_scheme=http&_anchor=unsafe&_method=POST')
            self.assertEqual(redirect.status_code,302)
            self.assertTrue(redirect.location.startswith('/live-trace/'))
        with patch.dict(app.config,LIVE_TRACE_DEFAULT=False):
            self.assertEqual(self.get('/').location,'/winds/1')

    def test_release_uses_existing_identity_and_analytics_storage_without_preview_or_simulation(self):
        r=self.get('/live-trace/3?station=pearl&forecast_resolution=2h')
        self.assertEqual(r.status_code,200)
        self.assertIn('lt-preview lt-release-space',r.text)
        self.assertNotIn('LOCAL PREVIEW',r.text)
        self.assertNotIn('lt-development-link',r.text)
        self.assertIn('href="/manifest.webmanifest"',r.text)
        self.assertIn('"app": "pearl"',r.text)
        self.assertIn('upwind:analytics:excluded:pearl:v1',r.text)
        pwa=json.loads(re.search(r'<script id="lt-pwa-config"[^>]*>(.*?)</script>',r.text,re.S).group(1))
        self.assertEqual(pwa['scope'],'/')
        config=json.loads(re.search(r'<script id="live-trace-config"[^>]*>(.*?)</script>',r.text,re.S).group(1))
        self.assertIsNone(config['forecast'])
        self.assertIn('/original/winds/3?station=pearl',r.text)
        with self.get('/manifest.webmanifest') as response:
            m=response.json
        self.assertEqual((m['id'],m['start_url'],m['scope']),('/','/','/'))
        self.assertEqual(m['name'],'Live Winds')

    def test_secondary_routes_work_in_production_but_development_stays_disabled(self):
        for path in ['/live-trace/map','/live-trace/direction-history','/live-trace/analytics-preferences']:
            r=self.get(path);self.assertEqual(r.status_code,200)
            self.assertIn('href="/manifest.webmanifest"',r.text)
        r=self.get('/live-trace/map');self.assertIn('data-satellite="balanced10"',r.text)
        self.assertEqual(self.get('/live-trace/development').status_code,404)
        self.assertEqual(self.get('/api/pearl/latest?client=unknown').status_code,403)

    def test_legacy_endpoint_and_its_period_station_links_remain_legacy(self):
        with patch('app.modules.wind_data_functionsc.fetch_sheet_csv',side_effect=RuntimeError('fixture unavailable')), patch('app.modules.tide_now.get_tide_data_for_now',side_effect=RuntimeError('fixture unavailable')):
            r=self.get('/original/winds/3?station=nmb')
        self.assertEqual(r.status_code,200)
        self.assertIn('/original/winds/1?station=nmb',r.text)
        self.assertIn('/original/winds/8?station=nmb',r.text)
        self.assertIn('/original/winds/3?station=pearl',r.text)
        self.assertNotIn('lt-release-space',r.text)
        original=self.get('/original/wind-map')
        self.assertEqual(original.status_code,200)
        self.assertNotIn('data-satellite=',original.text)
        self.assertIn('/original/winds/1',original.text)
