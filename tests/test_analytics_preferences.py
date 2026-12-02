"""Preferences routes are local-only, unlisted and independent of weather APIs."""
import unittest
from unittest.mock import patch
import app as package


class AnalyticsPreferencesTests(unittest.TestCase):
    def setUp(self):
        self.app = package.create_app() if hasattr(package, 'create_app') else package.app
        self.client = self.app.test_client()
        self.pearl = 'winds' in self.app.view_functions
        self.home = '/winds/1' if self.pearl else '/golf-map/mid-ocean'
        self.normal = '/wind-map' if self.pearl else self.home

    def test_preferences_are_unlisted_uncached_and_do_not_boot_analytics_or_weather(self):
        with patch('requests.get', side_effect=AssertionError('Unexpected weather request')):
            response = self.client.get('/analytics-preferences')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.headers['X-Robots-Tag'], 'noindex, nofollow')
        self.assertIn('UpwindAnalytics.preferences(window, document,', response.text)
        self.assertNotIn('UpwindAnalytics.boot(window, document,', response.text)
        self.assertNotIn('<script async src="https://www.googletagmanager.com', response.text)
        self.assertIn(f'href="{self.home}" target="_self"', response.text)
        self.assertNotIn('Set-Cookie', response.headers)
        normal = self.client.get(self.normal).text
        self.assertNotIn('href="/analytics-preferences', normal)
        self.assertEqual(normal.count('UpwindAnalytics.boot(window, document,'), 1)
        app_id = 'pearl' if self.pearl else 'golf'
        self.assertIn(f'upwind:analytics:excluded:{app_id}:v1', normal)
        self.assertIn(f'upwind_analytics_excluded_{app_id}', normal)

    def test_return_location_preserves_state_and_cannot_leave_the_app(self):
        target = self.home + '?hole=5&bearing=123#map'
        response = self.client.get('/analytics-preferences', query_string={'return_to': target})
        self.assertIn(f'href="{self.home}?hole=5&amp;bearing=123#map" target="_self"', response.text)
        for target in ['https://example.com', '//example.com', '/\\example.com', '/%2fexample.com', '/x\nhttps://example.com', '/analytics-preferences', 'relative']:
            with self.subTest(target=target):
                response = self.client.get('/analytics-preferences', query_string={'return_to': target})
                self.assertIn(f'href="{self.home}" target="_self"', response.text)
