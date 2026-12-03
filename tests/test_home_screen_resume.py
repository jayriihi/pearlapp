"""Navigation bootstrap coverage without weather requests or identity changes."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from app import app


class HomeScreenResumeTests(unittest.TestCase):
    def test_bootstrap_is_once_in_each_document_head_and_precedes_freshness(self):
        root=Path(app.root_path)/'templates'
        for name in ['base.html','wind_map.html','chart.html','wind_dir.html','tidal_difference.html','dual_tide_plot.html','analytics_preferences.html']:
            with self.subTest(template=name):
                source=(root/name).read_text()
                self.assertEqual(source.count('{% include "_home_screen_resume.html" %}'),1)
        with patch('requests.get',side_effect=AssertionError('Unexpected weather request')):
            for route in ['/about','/wind-map','/analytics-preferences']:
                html=app.test_client().get(route).text
                self.assertEqual(html.count('PearlHomeResume.start(window, document,'),1)
                self.assertIn('"/winds/1"',html)
                self.assertLess(html.index('PearlHomeResume.start(window, document,'),html.index('</head>'))

    def test_fresh_launch_manifest_identity_and_start_route_are_unchanged(self):
        response=app.test_client().get('/')
        self.assertEqual(response.status_code,302)
        self.assertEqual(response.location,'/winds/1')
        with app.test_client().get('/manifest.webmanifest') as response:
            manifest=json.loads(response.data)
        self.assertEqual(manifest['id'],'/')
        self.assertEqual(manifest['start_url'],'/')
        self.assertEqual(manifest['name'],'Live Winds')
        self.assertEqual(manifest['display'],'standalone')
