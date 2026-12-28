"""Product analytics contracts; wind, tides and forecasts are isolated fixtures."""
import json
import re
import unittest
from unittest.mock import patch
from app import app

from app.live_trace import replay

REPORTS = [dict(timestamp=replay.parse('2026-11-14T12:05', '1:00')[0], speed=12, gust=20, direction=90)]


class ProductAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.config = patch.dict(app.config, TESTING=True)
        self.config.start()
        self.addCleanup(self.config.stop)
        self.client = app.test_client()

    def generate(self, result=REPORTS, error=None):
        with patch('app.live_trace.replay.history', return_value=result, side_effect=error), \
                patch('app.live_trace.replay.tide_summary', return_value=None):
            return self.client.post('/windput', data={'sessiondatetime': '2026-11-14T12:00', 'duration': '1:00', 'station': 'pearl'})

    def test_success_marker_has_only_station_and_is_absent_on_get(self):
        response = self.generate()
        self.assertEqual(response.status_code, 200)
        marker = re.search(r'<script id="replay-generated"[^>]*>(.*?)</script>', response.text)
        self.assertEqual(json.loads(marker[1]), {'station': 'pearl'})
        self.assertIn('Replay · Pearl Island', response.text)
        with patch('app.live_trace.replay.history', return_value=REPORTS), \
                patch('app.live_trace.replay.tide_summary', side_effect=RuntimeError('fixture')):
            result = self.client.get('/wind')
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('id="replay-generated"', result.text)

    def test_failed_or_empty_replay_never_marks_generation_success(self):
        for result, error, status in [(REPORTS, RuntimeError('fixture'), 503),
                                      ([], None, 404)]:
            response = self.generate(result, error)
            self.assertEqual(response.status_code, status)
            self.assertNotIn('id="replay-generated"', response.text)
