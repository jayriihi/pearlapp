import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import pandas as pd

from app import app
from app.live_trace import replay


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.start, _ = replay.parse("2026-11-14T10:00", "1:00")
        self.end = self.start + 3600
        self.rows = [dict(timestamp=self.start + i * 300, speed=i, gust=i + 3,
                          direction=40 if i % 2 else 320) for i in range(1, 13)]

    def test_window_excludes_opening_and_outside_gusts(self):
        outside = [dict(timestamp=self.start + i * 300, speed=60, gust=90, direction=180)
                   for i in (-1, 0, 13)]
        result = replay.summarize(sorted(self.rows + outside, key=lambda p: p["timestamp"]),
                                  self.start, self.end)
        self.assertEqual(result["points"], self.rows)
        self.assertEqual(result["peak"]["gust"], 15)
        self.assertEqual(result["mean"], 6.5)
        self.assertEqual(result["trend"], 9)
        self.assertAlmostEqual(result["direction"] % 360, 0)
        self.assertFalse(result["missing"])

    def test_gaps_and_incomplete_windows(self):
        result = replay.summarize(self.rows[1:4] + self.rows[6:], self.start, self.end)
        self.assertTrue(result["missing"])
        self.assertIsNone(result["trend"])
        self.assertIsNone(result["points"][3]["speed"])
        self.assertEqual(result["points"][4]["timestamp"], self.rows[6]["timestamp"])
        for row in self.rows:
            row.update(direction=None, gust=None)
        result = replay.summarize(self.rows, self.start, self.end)
        self.assertIsNone(result["direction"])
        self.assertIsNone(result["peak"])
        self.assertEqual(result["mean"], 6.5)

    def test_off_grid_reports_and_opposing_bearings(self):
        for i, row in enumerate(self.rows):
            row.update(timestamp=row["timestamp"] - 240, direction=90 if i % 2 else 270)
        result = replay.summarize(self.rows, self.start, self.end - 60)
        self.assertFalse(result["missing"])
        self.assertIsNone(result["direction"])
        self.assertTrue(replay.summarize(self.rows[:-1], self.start, self.end - 60)["missing"])

    def test_invalid_duration_and_daylight_changes(self):
        for duration in ["", "0:00", "-1:00", "1:60", "12:56", "1.5", "abc"]:
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                replay.parse("2026-11-14T10:00", duration)
        with self.assertRaises(ValueError):
            replay.parse("2026-03-08T02:30", "1:00")
        start, _ = replay.parse("2026-03-08T01:30", "1:00")
        self.assertEqual(replay.local(start + 3600).strftime("%H:%M"), "03:30")
        start, _ = replay.parse("2026-11-01T01:30", "1:00")
        self.assertEqual(replay.parse("2026-11-01T01:30", "1:00", "1")[0], start + 3600)
        start, _ = replay.parse("2026-11-14T23:45", "1:00")
        self.assertEqual(replay.local(start + 3600).strftime("%d %H:%M"), "15 00:45")

    def test_tide_turns_across_midnight(self):
        start = replay.parse("2026-11-14T23:45", "1:00")[0]
        frame = pd.DataFrame(dict(t=[replay.local(start + offset) for offset in (-21000, 1800, 23400)],
                                  type=["L", "H", "L"], v=[0.1, 1.2, 0.1]))
        with patch.object(replay.noaa, "fetch_hilo_tide_predictions", return_value=frame):
            tide = replay.tide_summary(start, start + 3600)
            self.assertEqual(tide["turns"], [("High", "15 Nov 00:15")])
            self.assertEqual(tide["phase"], "Rising then falling")
            frame.loc[1, "v"] = float("nan")
            self.assertIsNone(replay.tide_summary(start, start + 3600))

    def test_navigation_edit_and_unavailable_tide(self):
        client = app.test_client()
        with patch.dict(app.config, LIVE_TRACE_ENABLED=True, TESTING=True), \
                patch("app.views.datetime", wraps=datetime) as clock, \
                patch.object(replay, "history", return_value=self.rows), \
                patch.object(replay, "tide_summary", side_effect=TimeoutError):
            clock.now.return_value = datetime(2026, 11, 14, 15, tzinfo=timezone.utc)
            path = "/windput?station=nmb&hours=3&forecast_resolution=off"
            form = client.get(path).text
            self.assertIn('value="nmb" selected', form)
            self.assertIn('value="2026-11-14T10:00"', form)
            result = client.post(path, data=dict(sessiondatetime="2026-11-14T10:00",
                                                  duration="0:57", station="crescent"))
            self.assertEqual(result.status_code, 200)
            self.assertIn("Tide predictions unavailable", result.text)
            self.assertNotIn("Slack", result.text)
            self.assertIn('href="/live-trace/3?station=nmb&amp;forecast_resolution=off"', result.text)
            for html in (form, result.text):
                self.assertIn('aria-current="page"', html)
                self.assertNotIn("Sessions", html)
            edited = client.get("/windput?edit=1").text
            self.assertIn('value="crescent" selected', edited)
            self.assertIn('value="0:57"', edited)
            self.assertEqual(client.post(path, data=dict(sessiondatetime="2026-11-14T10:00",
                                                         duration="0:00")).status_code, 400)
