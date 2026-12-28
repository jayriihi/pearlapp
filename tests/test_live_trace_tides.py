from datetime import date, datetime, timedelta
import tempfile
import unittest
from unittest.mock import patch

import astronomy
import pandas as pd

from app import app
from app.live_trace import tides


def predictions(day):
    """Deterministic test inputs for boundary checks, never used by the page."""
    start = int(tides.midnight(day).timestamp())
    samples, events = [], []
    for i in range(-96, 33 * 96):
        offset = (i + 12) % 48
        value = round(-0.1 + min(offset, 48 - offset) * 0.035, 3)
        stamp = start + i * 900
        samples.append([stamp, value])
        if offset in (0, 24):
            events.append([stamp, value, 'L' if offset == 0 else 'H'])
    return dict(day=day.isoformat(), samples=samples, events=events)


class TideTests(unittest.TestCase):
    def test_both_dst_transitions_and_midnight_flow(self):
        for day, hours in [(date(2026, 3, 8), 23), (date(2026, 11, 1), 25)]:
            data = predictions(day)
            chart = tides.day_data(data, day, tides.midnight(day))
            self.assertEqual(chart['end'] - chart['start'], hours * 3600)
            self.assertEqual(len(chart['flow']), hours * 4 + 1)
            self.assertEqual(chart['ticks'][1][0] - chart['start'], (hours - 18) * 3600)
            self.assertLess(chart['surrounding'][0][0], chart['start'])
            self.assertGreater(chart['surrounding'][-1][0], chart['end'])
            self.assertLess(min(v for _, v in chart['heights']), 0)
            for stamp, height, _ in chart['events']:
                self.assertAlmostEqual(dict(chart['heights'])[stamp], height, places=4)
            original = tides.noaa.calculate_tide_slope(pd.DataFrame(data['samples'], columns=['t','v']))
            slopes = original.set_index('t').slope
            for stamp, slope, strength in chart['flow']:
                self.assertEqual(slope, slopes[stamp])
                self.assertEqual(tides.STRENGTHS[strength], tides.noaa.classify_flow_strength(slope))

    def test_fixed_thresholds(self):
        self.assertEqual(tides.noaa.thresholds, [0.118, 0.176, 0.204, 0.228, 0.268])
        for i, limit in enumerate(tides.noaa.thresholds):
            for sign in (-1, 1):
                self.assertEqual(tides.noaa.classify_flow_strength(sign * limit), tides.STRENGTHS[i+1])
                self.assertEqual(tides.noaa.classify_flow_strength(sign * (limit - .0001)), tides.STRENGTHS[i])

    def test_date_range_cache_and_unavailable_data(self):
        today = datetime.now(tides.BDA).date()
        with tempfile.TemporaryDirectory() as folder, patch.dict(app.config, LIVE_TRACE_ENABLED=True,
                LIVE_TRACE_TIDES_CACHE_DIR=folder), patch.object(tides, 'fetch', return_value=predictions(today)) as fetch:
            client = app.test_client()
            for offset in range(31):
                day = today + timedelta(days=offset)
                page = client.get(f'/live-trace/tides?date={day}')
                self.assertEqual(page.status_code, 200)
                self.assertIn('ft · MLLW', page.text)
                self.assertEqual('id="previous"' in page.text, offset == 0)
            self.assertEqual(fetch.call_count, 1)
            for offset in (-1, 31):
                self.assertEqual(client.get(f'/live-trace/tides?date={today + timedelta(days=offset)}').status_code, 400)
            self.assertEqual(client.get('/live-trace/tides?date=invalid').status_code, 400)
            with patch.object(tides, 'predictions', side_effect=tides.noaa.NoTideDataError()):
                page = client.get('/live-trace/tides')
                self.assertIn('predictions are unavailable', page.text)
                self.assertNotIn('ft · MLLW', page.text)
            with patch.dict(app.config, LIVE_TRACE_ENABLED=False):
                self.assertEqual(client.get('/live-trace/tides').status_code, 404)

    def test_incomplete_predictions(self):
        day = date(2026, 12, 27)
        for key in ('samples', 'events'):
            data = predictions(day)
            del data[key][100]
            with self.assertRaises(ValueError):
                tides.validate(data, day)

    def test_usno_december_2026_phases(self):
        # https://aa.usno.navy.mil/calculated/moon/phases?date=2026-12-01&format=t&nump=5&submit=Get+Data
        event = astronomy.SearchMoonQuarter(astronomy.Time.Make(2026, 12, 1, 0, 0, 0))
        for day, hour, minute, phase in [(1,6,8,3), (9,0,52,0), (17,5,42,1), (24,1,28,2), (30,18,59,3)]:
            self.assertEqual(event.quarter, phase)
            reference = datetime(2026, 12, day, hour, minute)
            self.assertLess(abs((event.time.Utc() - reference).total_seconds()), 90)
            event = astronomy.NextMoonQuarter(event)
        for day, fraction, direction, label in [
            (8,0,None,'No moon · Spring tides'), (17,.5,True,'Neap tides'),
            (23,1,None,'Spring tides'), (30,.5,False,'Neap tides')
        ]:
            moon = tides.sky(date(2026,12,day))['moon']
            self.assertEqual((moon['fraction'], moon['growing'], moon['label']), (fraction,direction,label))
        for day, growing, target in [(5,False,'spring'), (12,True,'neap'), (20,True,'spring'), (27,False,'neap')]:
            moon = tides.sky(date(2026,12,day))['moon']
            self.assertEqual(moon['growing'], growing)
            self.assertEqual(moon['label'], f'Towards {target} tides')

    def test_bermuda_weather_service_daylight(self):
        # https://www.weather.bm/Tools/DaylightTimes.asp?Month=12+&Year=2026
        for day, sunrise, sunset in [(23,'07:17','17:19'), (27,'07:19','17:21'), (31,'07:20','17:24')]:
            times = tides.sky(date(2026,12,day))['sun']
            self.assertEqual([datetime.fromtimestamp(t+30, tides.BDA).strftime('%H:%M') for t in times],
                             [sunrise, sunset])
