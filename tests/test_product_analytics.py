"""Product analytics contracts; wind, tides and forecasts are isolated fixtures."""
import json
import re
import unittest
from unittest.mock import patch
from app import app

SESSION = ('12:00', '13:00', 1, 0, '2026-12-28', '12:00', 12, 20, 5, 90, ['12:00'], [12])


class ProductAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.config = patch.dict(app.config, TESTING=True)
        self.config.start()
        self.addCleanup(self.config.stop)
        self.client = app.test_client()

    def generate(self, result=SESSION, error=None):
        with patch('app.modules.wind_data_functionsc.get_sesh_wind', return_value=result, side_effect=error), \
                patch('app.views.sesh_tide.get_tide_data_for_session', return_value=('Incoming', 'Outgoing', '11:00', 'Low', '14:00', 'High')):
            return self.client.post('/windput', data={'sessiondatetime': '2026-12-28T12:00', 'duration': '1:00', 'station': 'pearl'})

    def test_success_marker_has_only_station_and_is_absent_on_get(self):
        response = self.generate()
        self.assertEqual(response.status_code, 200)
        marker = re.search(r'<script id="replay-generated"[^>]*>(.*?)</script>', response.text)
        self.assertEqual(json.loads(marker[1]), {'station': 'pearl'})
        self.assertIn('Replay session · Pearl', response.text)
        with patch('app.modules.wind_data_functionsc.get_sesh_wind', return_value=SESSION), \
                patch('app.views.sesh_tide.get_tide_data_for_session', side_effect=RuntimeError('fixture')):
            result = self.client.get('/wind')
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('id="replay-generated"', result.text)

    def test_failed_or_empty_session_never_marks_generation_success(self):
        for result, error, status in [(SESSION, RuntimeError('fixture'), 503),
                                      (SESSION[:6] + (None,) + SESSION[7:], None, 404)]:
            response = self.generate(result, error)
            self.assertEqual(response.status_code, status)
            self.assertNotIn('id="replay-generated"', response.text)
