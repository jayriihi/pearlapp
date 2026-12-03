"""Activity Conditions: rolling source values and shared cache, no real API calls."""
from datetime import datetime, timezone
import copy
import json
import multiprocessing
import fcntl
import time
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock, patch

from app import app, views
from app import activity_forecast as weather

NOW = datetime(2026, 12, 1, 21, 45, tzinfo=timezone.utc).timestamp()


def fixture(now=NOW):
    start = int(now // 86400) * 86400
    return {
        'current_units': {'temperature_2m': '°F', 'dew_point_2m': '°F', 'relative_humidity_2m': '%'},
        'hourly_units': {'temperature_2m': '°F', 'dew_point_2m': '°F', 'relative_humidity_2m': '%'},
        'current': {'time': int(now // 900) * 900, 'temperature_2m': 72.1, 'relative_humidity_2m': 75, 'dew_point_2m': 63.2},
        'hourly': {'time': [start + i * 3600 for i in range(240)],
                   'temperature_2m': [68 + i % 9 / 10 for i in range(240)],
                   'relative_humidity_2m': [65 + i % 20 for i in range(240)],
                   'dew_point_2m': [58 + i % 12 / 10 for i in range(240)]},
    }


class ActivityForecastTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = NOW
        self.fetch = Mock(side_effect=lambda: weather.normalize(fixture(self.now)))
        self.cache = weather.ForecastCache(self.temp.name, clock=lambda: self.now, fetch=self.fetch)

    def page(self):
        with patch.object(views, 'ForecastCache', return_value=self.cache), patch.object(views, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime.fromtimestamp(self.now, timezone.utc)
            response = app.test_client().get('/dewpointplus')
        config = json.loads(re.search(r'<script id="activity-forecast-config"[^>]*>(.*?)</script>', response.text, re.S).group(1))
        return response, config

    def test_single_combined_public_request_no_key_and_ten_days_of_buffer(self):
        with patch.object(weather.requests, 'get', return_value=Mock(json=fixture)) as get:
            payload = weather.ForecastCache._fetch()
        get.assert_called_once_with(weather.URL, params=weather.PARAMS, timeout=(3.05, 8))
        self.assertEqual(weather.PARAMS['models'], 'gfs_global')
        self.assertEqual(weather.PARAMS['forecast_days'], 10)
        self.assertEqual(weather.PARAMS['timeformat'], 'unixtime')
        self.assertEqual(weather.PARAMS['timezone'], 'GMT')
        self.assertNotIn('apikey', weather.PARAMS)
        self.assertIn('dew_point_2m', weather.PARAMS['current'])
        self.assertEqual(payload['current']['dew_point'], 63.2)

    def test_both_rolling_windows_start_at_required_times_and_keep_raw_values(self):
        payload = weather.normalize(fixture())
        hourly, weekly = weather.rolling_windows(payload, NOW)
        self.assertEqual(len(hourly), 48)
        self.assertEqual(hourly[0]['timestamp'], int(NOW//3600)*3600)
        self.assertEqual(hourly[-1]['timestamp']-hourly[0]['timestamp'], 47*3600)
        self.assertEqual(len(weekly), 56)
        self.assertTrue(NOW <= weekly[0]['timestamp'] < NOW+10800)
        self.assertEqual(weekly[-1]['timestamp']-weekly[0]['timestamp'], 55*10800)
        self.assertTrue(all(p['timestamp']%10800 == 0 for p in weekly))
        lookup={p['timestamp']:p for p in payload['hourly']}
        self.assertTrue(all(p == lookup[p['timestamp']] for p in hourly+weekly))

    def test_exact_boundary_does_not_skip_the_supplied_current_three_hour_point(self):
        boundary = int(NOW//10800)*10800
        payload = weather.normalize(fixture())
        self.assertEqual(weather.rolling_windows(payload,boundary)[1][0]['timestamp'],boundary)
        self.assertEqual(weather.rolling_windows(payload,boundary+.01)[1][0]['timestamp'],boundary+10800)

    def test_cache_hit_reselects_after_hour_and_utc_three_hour_boundary(self):
        self.now=datetime(2026,12,1,23,58,tzinfo=timezone.utc).timestamp()
        first,_=self.page()
        self.now+=180
        second,config=self.page()
        self.assertEqual(self.fetch.call_count,1)
        self.assertEqual(len(config['hourly']),48)
        self.assertEqual(len(config['extended']),56)
        self.assertEqual(config['hourly'][0]['timestamp'],datetime(2026,12,2,0,tzinfo=timezone.utc).timestamp())
        self.assertEqual(config['extended'][0]['timestamp'],datetime(2026,12,2,3,tzinfo=timezone.utc).timestamp())
        first.close();second.close()

    def test_windows_advance_across_bermuda_midnight_and_dst_without_losing_coverage(self):
        for instant in ['2027-03-14T04:45:00+00:00','2027-03-14T06:15:00+00:00',
                        '2026-11-01T04:45:00+00:00','2026-11-01T05:15:00+00:00',
                        '2026-12-31T23:59:00+00:00','2026-12-02T03:59:00+00:00']:
            now=datetime.fromisoformat(instant).timestamp()
            payload=weather.normalize(fixture(now))
            hourly,weekly=weather.rolling_windows(payload,now)
            self.assertEqual(len(hourly),48);self.assertEqual(len(weekly),56)
            self.assertTrue(all(p['dew_point'] is not None for p in hourly+weekly))
            self.assertTrue(all(b['timestamp']-a['timestamp']==10800 for a,b in zip(weekly,weekly[1:])))

    def test_ten_days_support_maximum_stale_age_and_late_day_rolling_week(self):
        self.now=datetime(2026,12,1,23,59,tzinfo=timezone.utc).timestamp()
        payload=weather.normalize(fixture(self.now))
        hourly,weekly=weather.rolling_windows(payload,self.now+weather.MAX_FORECAST_AGE)
        self.assertTrue(all(p['dew_point'] is not None for p in hourly+weekly))

    def test_independent_metric_validation_and_missing_timestamps_leave_gaps(self):
        raw=fixture();idx=22
        raw['hourly']['temperature_2m'][idx]=float('nan')
        raw['hourly']['relative_humidity_2m'][idx]=101
        raw['hourly']['dew_point_2m'][idx+1]=True
        raw['hourly']['time'][idx+2]=10**1000
        raw['hourly']['time'][idx+3]=raw['hourly']['time'][idx+4]
        raw['current']={}
        payload=weather.normalize(raw)
        hourly,_=weather.rolling_windows(payload,NOW)
        self.assertIsNone(payload['current'])
        self.assertIsNone(hourly[1]['temp']);self.assertIsNone(hourly[1]['humidity'])
        self.assertIsNotNone(hourly[1]['dew_point']);self.assertIsNone(hourly[2]['dew_point'])
        self.assertTrue(all(hourly[3][field] is None for field in weather.FIELDS))
        json.dumps(payload,allow_nan=False)

    def test_incomplete_metric_column_does_not_discard_other_metrics(self):
        raw=fixture();raw['hourly']['relative_humidity_2m']=None
        payload=weather.normalize(raw)
        self.assertTrue(all(p['humidity'] is None for p in payload['hourly']))
        self.assertTrue(all(p['dew_point'] is not None for p in payload['hourly']))

    def test_corrupt_finite_current_values_cannot_crash_comfort_classification(self):
        raw=fixture();raw['current']['dew_point_2m']=-1001
        self.fetch.side_effect=None;self.fetch.return_value=weather.normalize(raw)
        response,config=self.page()
        self.assertEqual(response.status_code,200)
        self.assertIn('Current model conditions temporarily unavailable',response.text)
        self.assertTrue(all(p['temp'] is not None for p in config['hourly']))
        response.close()

    def test_invalid_units_error_and_empty_response_are_rejected(self):
        for raw in [None, [], {}, {'error':True}, {**fixture(),'hourly':{}},
                    {**fixture(),'hourly_units':{'temperature_2m':'°C'}}]:
            with self.assertRaises(ValueError):weather.normalize(raw)

    def test_cache_hit_does_not_fetch_and_schema_corruption_recovers(self):
        self.assertIsNotNone(self.cache.get().payload)
        self.assertIsNotNone(weather.ForecastCache(self.temp.name,clock=lambda:self.now,fetch=self.fetch).get().payload)
        self.assertEqual(self.fetch.call_count,1)
        Path(self.temp.name,'gfs-v1.json').write_text('{broken')
        self.assertIsNotNone(self.cache.get().payload);self.assertEqual(self.fetch.call_count,2)

    def test_warm_refresh_is_deferred_and_other_visitors_never_wait_or_duplicate_it(self):
        self.cache.get();self.now+=601
        winner=self.cache.get();self.assertIsNotNone(winner.refresh)
        for _ in range(5):
            other=self.cache.get();self.assertTrue(other.stale);self.assertIsNone(other.refresh)
        self.assertEqual(self.fetch.call_count,1)
        winner.refresh();winner.refresh()
        self.assertEqual(self.fetch.call_count,2)
        self.assertFalse(self.cache.get().stale)

    def test_warm_route_serves_stale_then_refreshes_on_response_close(self):
        first,_=self.page();first.close();self.now+=601
        response,config=self.page()
        self.assertEqual(response.status_code,200)
        self.assertNotIn('Forecast update delayed',response.text)
        self.assertEqual(self.fetch.call_count,1)
        response.close();self.assertEqual(self.fetch.call_count,2)

    def test_first_visit_after_quiet_period_renders_new_data_without_second_visit(self):
        for elapsed in [weather.WARNING_AGE + 1, 2 * 3600, 12 * 3600]:
            with self.subTest(elapsed=elapsed), tempfile.TemporaryDirectory() as directory:
                self.now = NOW
                self.cache = weather.ForecastCache(directory, clock=lambda: self.now, fetch=self.fetch)
                self.cache.get()
                calls = self.fetch.call_count
                self.now += elapsed
                response,config = self.page()
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.fetch.call_count, calls + 1)
                self.assertIn('class="conditions-meta current-valid"', response.text)
                self.assertNotIn('Forecast update delayed', response.text)
                self.assertNotIn('Current model conditions temporarily unavailable', response.text)
                self.assertIn('Forecast retrieved ' + datetime.fromtimestamp(self.now, timezone.utc).astimezone(views.BERMUDA_TZ).strftime('%a %b %-d, %-I:%M %p %Z'), response.text)
                self.assertEqual(config['hourly'][0]['timestamp'], int(self.now // 3600) * 3600)
                response.close()
                self.assertEqual(self.fetch.call_count, calls + 1)

    def test_expired_current_in_recent_cache_refreshes_before_rendering(self):
        self.cache.get()
        entry = self.cache._entry()
        entry['payload']['current']['timestamp'] = int(self.now - weather.MAX_CURRENT_AGE - 1)
        self.cache._write('gfs-v1.json', entry)
        response,_ = self.page()
        self.assertEqual(self.fetch.call_count, 2)
        self.assertIn('class="conditions-meta current-valid"', response.text)
        self.assertNotIn('Forecast update delayed', response.text)
        response.close()

    def test_synchronous_timeout_retains_forecast_and_honours_backoff_then_recovers(self):
        self.cache.get(); before = Path(self.temp.name, 'gfs-v1.json').read_bytes()
        self.now += 2 * 3600
        self.fetch.side_effect = weather.requests.Timeout()
        for _ in range(3):
            response,config = self.page()
            self.assertEqual(response.status_code, 200)
            self.assertIn('Forecast update delayed', response.text)
            self.assertIn('Current model conditions temporarily unavailable', response.text)
            self.assertIn('Forecast retrieved Tue Dec 1, 5:45 PM AST', response.text)
            self.assertTrue(all(point['dew_point'] is not None for point in config['extended']))
            response.close()
        self.assertEqual(self.fetch.call_count, 2)
        self.assertEqual(Path(self.temp.name, 'gfs-v1.json').read_bytes(), before)
        self.now += 61
        self.fetch.side_effect = lambda: weather.normalize(fixture(self.now))
        response,_ = self.page()
        self.assertNotIn('Forecast update delayed', response.text)
        self.assertIn('class="conditions-meta current-valid"', response.text)
        response.close()
        self.assertEqual(self.fetch.call_count, 3)

    def test_upstream_expired_current_keeps_new_forecast_but_does_not_repeat_fetches(self):
        self.fetch.side_effect = lambda: weather.normalize(fixture(self.now - 3600))
        first,_ = self.page(); first.close()
        second,config = self.page()
        self.assertEqual(self.fetch.call_count, 1)
        self.assertIn('Forecast update delayed', second.text)
        self.assertIn('Current model conditions temporarily unavailable', second.text)
        self.assertTrue(any(p['dew_point'] is not None for p in config['hourly']))
        second.close()

    def test_sync_lock_wait_is_bounded_without_duplicate_fetches(self):
        self.cache.get(); self.now += 7200
        monotonic = [0.0]
        def sleep(seconds):
            monotonic[0] += seconds
        cache = weather.ForecastCache(self.temp.name, clock=lambda: self.now, fetch=self.fetch,
                                      monotonic=lambda: monotonic[0], sleep=sleep)
        with Path(self.temp.name, 'refresh.lock').open('a+b') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = cache.get()
        self.assertAlmostEqual(monotonic[0], weather.LOCK_WAIT)
        self.assertEqual(self.fetch.call_count, 1)
        self.assertEqual(result.fetched_at, NOW)
        self.assertIsNone(result.refresh)

    def test_waiting_visitor_uses_other_workers_refresh_without_own_fetch(self):
        self.cache.get(); self.now += 7200
        lock = Path(self.temp.name, 'refresh.lock').open('a+b')
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        def finish_refresh(seconds):
            self.cache._write('gfs-v1.json', {'version':1, 'fetched_at':self.now, 'payload':weather.normalize(fixture(self.now))})
            lock.close()
        cache = weather.ForecastCache(self.temp.name, clock=lambda: self.now, fetch=self.fetch, sleep=finish_refresh)
        result = cache.get()
        self.assertEqual(result.fetched_at, self.now)
        self.assertIsNone(result.refresh)
        self.assertEqual(self.fetch.call_count, 1)

    def test_lock_recheck_avoids_fetch_when_other_worker_just_finished(self):
        self.cache.get(); self.now += 7200
        original = fcntl.flock
        def race(lock, operation):
            original(lock, operation)
            self.cache._write('gfs-v1.json', {'version':1, 'fetched_at':self.now, 'payload':weather.normalize(fixture(self.now))})
        with patch.object(weather.fcntl, 'flock', side_effect=race):
            result = self.cache.get()
        self.assertEqual(result.fetched_at, self.now)
        self.assertEqual(self.fetch.call_count, 1)

    def test_concurrent_processes_after_inactivity_share_one_refresh_and_fresh_result(self):
        self.cache.get(); self.now += 7200
        ctx = multiprocessing.get_context('fork')
        entered, release = ctx.Event(), ctx.Event()
        calls, results = ctx.Value('i', 0), ctx.Queue()
        directory, now = self.temp.name, self.now
        def fetch():
            with calls.get_lock():
                calls.value += 1
            entered.set()
            if not release.wait(5):
                raise RuntimeError('test synchronization timeout')
            return weather.normalize(fixture(now))
        def visit():
            cache = weather.ForecastCache(directory, clock=lambda: now, fetch=fetch)
            results.put(('started', None))
            result = cache.get()
            results.put(('finished', (result.fetched_at, weather.current_is_usable(result.payload, now))))
        first = ctx.Process(target=visit)
        first.start()
        workers = [first]
        try:
            self.assertTrue(entered.wait(5))
            for _ in range(3):
                process = ctx.Process(target=visit); process.start(); workers.append(process)
            # All processes are in their request before the refresher completes.
            started = 0
            while started < 4:
                kind,_ = results.get(timeout=5)
                self.assertEqual(kind, 'started'); started += 1
            release.set()
            for _ in workers:
                kind,result = results.get(timeout=5)
                self.assertEqual(kind, 'finished')
                self.assertEqual(result, (now, True))
            self.assertEqual(calls.value, 1)
        finally:
            release.set()
            for process in workers:
                process.join(5)
                self.assertEqual(process.exitcode, 0)

    def test_quiet_period_warning_threshold_and_successful_recovery(self):
        self.cache.get()
        self.now += weather.WARNING_AGE
        response,_ = self.page()
        self.assertNotIn('Forecast update delayed', response.text)
        response.close()
        self.now += weather.WARNING_AGE + 1
        self.fetch.side_effect = weather.requests.Timeout()
        response,_ = self.page()
        self.assertIn('Forecast update delayed', response.text)
        self.assertIn('Current model conditions temporarily unavailable', response.text)
        self.assertEqual(self.fetch.call_count, 3)
        response.close()
        self.now += 61
        self.fetch.side_effect = lambda: weather.normalize(fixture(self.now))
        recovered,_ = self.page()
        self.assertNotIn('Forecast update delayed', recovered.text)
        self.assertIn('class="conditions-meta current-valid"', recovered.text)
        recovered.close()

    def test_failed_refresh_warns_during_backoff_and_retry_then_clears_on_success(self):
        self.cache.get(); self.now += weather.TTL + 1
        self.fetch.side_effect = weather.requests.Timeout()
        first,_ = self.page()
        self.assertNotIn('Forecast update delayed', first.text)
        first.close()
        failed,_ = self.page()
        self.assertIn('Forecast update delayed', failed.text)
        self.assertIn('class="conditions-meta current-valid"', failed.text)
        failed.close()
        self.assertEqual(self.fetch.call_count, 2)
        self.now += 61
        self.fetch.side_effect = lambda: weather.normalize(fixture(self.now))
        retry,_ = self.page()
        self.assertIn('Forecast update delayed', retry.text)
        retry.close()
        fresh,_ = self.page()
        self.assertNotIn('Forecast update delayed', fresh.text)
        fresh.close()
        self.assertEqual(self.fetch.call_count, 3)

    def test_in_progress_cooldown_without_failure_does_not_warn(self):
        self.cache.get(); self.now += weather.TTL + 1
        self.cache._write('failure-v1.json', {'failures': 0, 'retry_at': self.now + 60})
        response,_ = self.page()
        self.assertNotIn('Forecast update delayed', response.text)
        response.close()
        self.assertEqual(self.fetch.call_count, 1)

    def test_failed_refresh_preserves_last_good_and_enforces_failure_backoff(self):
        self.cache.get();before=Path(self.temp.name,'gfs-v1.json').read_bytes();self.now+=601
        self.fetch.side_effect=weather.requests.Timeout()
        pending=self.cache.get();pending.refresh()
        self.assertEqual(Path(self.temp.name,'gfs-v1.json').read_bytes(),before)
        for _ in range(5):self.assertTrue(self.cache.get().stale)
        self.assertEqual(self.fetch.call_count,2)
        self.now+=61;self.cache.get().refresh();self.assertEqual(self.fetch.call_count,3)
        self.now+=61;self.assertIsNone(self.cache.get().refresh)

    def test_retry_after_and_exponential_backoff_are_shared(self):
        response=Mock(headers={'Retry-After':'300'})
        error=weather.requests.HTTPError(response=response)
        self.fetch.side_effect=error
        self.assertIsNone(self.cache.get().payload)
        self.now+=299;self.cache.get();self.assertEqual(self.fetch.call_count,1)
        self.now+=2;self.cache.get();self.assertEqual(self.fetch.call_count,2)

    def test_long_retry_after_is_not_cut_to_exponential_backoff_limit(self):
        self.fetch.side_effect=weather.requests.HTTPError(response=Mock(headers={'Retry-After':'7200'}))
        self.cache.get();self.now+=1800
        self.assertIsNone(self.cache.get().payload);self.assertEqual(self.fetch.call_count,1)

    def test_rejected_upstream_payload_does_not_replace_successful_cache(self):
        self.cache.get();before=Path(self.temp.name,'gfs-v1.json').read_bytes();self.now+=601
        self.fetch.side_effect=ValueError('bad units or payload')
        pending=self.cache.get();pending.refresh()
        self.assertEqual(Path(self.temp.name,'gfs-v1.json').read_bytes(),before)

    def test_truncated_forecast_does_not_replace_usable_full_cached_coverage(self):
        self.cache.get();before=Path(self.temp.name,'gfs-v1.json').read_bytes();self.now+=601
        short=weather.normalize(fixture(self.now));short['hourly']=short['hourly'][:72]
        self.fetch.side_effect=None;self.fetch.return_value=short
        result=self.cache.get();result.refresh()
        self.assertEqual(Path(self.temp.name,'gfs-v1.json').read_bytes(),before)

    def test_too_old_forecast_is_never_served_on_failure(self):
        self.cache.get();self.now+=weather.MAX_FORECAST_AGE+1
        self.fetch.side_effect=weather.requests.Timeout()
        response,config=self.page()
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.headers['Retry-After'],'60')
        self.assertTrue(all(p['dew_point'] is None for p in config['hourly']))
        self.assertIn('Current model conditions temporarily unavailable',response.text)
        response.close()

    def test_missing_or_old_current_does_not_hide_forward_forecasts(self):
        self.cache.get();self.now+=weather.MAX_CURRENT_AGE+1
        self.fetch.side_effect = weather.requests.Timeout()
        response,config=self.page()
        self.assertNotIn('class="conditions-meta current-valid"',response.text)
        self.assertIn('Current model conditions temporarily unavailable',response.text)
        self.assertTrue(all(p['dew_point'] is not None for p in config['extended']))
        response.close()

    def test_current_card_comfort_attribution_and_no_html_caching(self):
        response,config=self.page()
        self.assertEqual(response.status_code,200)
        self.assertIn('Slightly uncomfortable',response.text)
        self.assertIn('class="conditions-meta current-valid"',response.text)
        self.assertIn('<title>Bermuda Activity Conditions</title>', response.text)
        self.assertNotIn('activity-title', response.text)
        self.assertIn('>BERMUDA CURRENT CONDITIONS<', response.text)
        self.assertIn('creativecommons.org/licenses/by/4.0/',response.text)
        self.assertNotIn('OpenWeather',response.text)
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        self.assertEqual(config['comfortBands'],list(views.DEW_POINT_COMFORT_BANDS))
        response.close()

    def test_compact_valid_time_uses_bermuda_date_and_retains_previous_day(self):
        self.now = datetime(2026, 12, 2, 4, 5, tzinfo=timezone.utc).timestamp()
        previous = self.now - 20 * 60
        self.fetch.side_effect = lambda: weather.normalize(fixture(previous))
        response,_ = self.page()
        self.assertIn('>Valid Tue Dec 1, 2026, 11:45 PM</time>', response.text)
        self.assertIn('datetime="2026-12-01T23:45:00-04:00"', response.text)
        self.assertNotIn('Model estimate · Valid', response.text)
        response.close()
        # A same-day estimate shows only the compact Bermuda local time.
        self.now += weather.TTL + 1
        self.fetch.side_effect = lambda: weather.normalize(fixture(self.now))
        pending,_ = self.page(); pending.close()
        fresh,_ = self.page()
        self.assertIn('>Valid 12:15 AM</time>', fresh.text)
        self.assertNotIn('>Valid Wed Dec 2', fresh.text)
        fresh.close()

    def test_attribution_and_collapsed_information_follow_comfort_scale_in_all_states(self):
        for state in ['normal', 'stale', 'unavailable']:
            if state == 'stale':
                self.now += weather.MAX_CURRENT_AGE + 1
                self.fetch.side_effect = weather.requests.Timeout()
            elif state == 'unavailable':
                self.now += weather.MAX_FORECAST_AGE + 1
                self.fetch.side_effect = weather.requests.Timeout()
            response,_ = self.page()
            card = re.search(r'<section class="conditions-card\b.*?</section>', response.text, re.S).group(0)
            self.assertIn('>BERMUDA CURRENT CONDITIONS<', card)
            self.assertNotIn('activity-title', response.text)
            scale_start = response.text.index('<section class="comfort-legend')
            scale_end = response.text.index('</section>', scale_start) + len('</section>')
            footer = response.text[scale_end:response.text.index('</main>')]
            details = re.search(r'<details>.*?</details>', footer, re.S).group(0)
            outside = response.text.replace(card, '')
            self.assertIn('href="https://open-meteo.com/"', footer)
            self.assertIn('NOAA GFS', footer)
            self.assertIn('href="https://creativecommons.org/licenses/by/4.0/"', footer)
            self.assertNotIn('https://open-meteo.com/', response.text[:scale_end])
            self.assertNotIn('Forecast information', card)
            self.assertIn('Fahrenheit units; UTC-aligned three-hour samples', details)
            self.assertNotIn('Forecast retrieved', card)
            if state != 'unavailable':
                self.assertIn('Forecast retrieved', details)
            if state == 'normal':
                valid = re.search(r'<time[^>]*>Valid ([^<]+)', card).group(1)
                self.assertNotIn('Bermuda time', valid)
                self.assertEqual(valid.strip(), '5:45 PM')
            elif state == 'stale':
                self.assertIn('Forecast update delayed', outside)
                self.assertIn('Current model conditions temporarily unavailable', card)
            response.close()

    def test_unwritable_cache_fails_gracefully_without_uncoordinated_api_fetch(self):
        path=Path(self.temp.name,'not-a-directory');path.write_text('x')
        cache=weather.ForecastCache(path,fetch=self.fetch)
        self.assertIsNone(cache.get().payload);self.fetch.assert_not_called()

    def test_cache_write_failure_is_detected_before_an_api_request(self):
        with patch.object(self.cache,'_write',side_effect=OSError('permission denied')):
            self.assertIsNone(self.cache.get().payload)
        self.fetch.assert_not_called()

    def test_cancelled_refresh_releases_lock_and_worker_can_retry(self):
        self.cache.get();self.now+=601
        first=self.cache.get();first.refresh.cancel()
        second=self.cache.get();self.assertIsNotNone(second.refresh);second.refresh()
        self.assertEqual(self.fetch.call_count,2)

    def test_process_exit_releases_refresh_lock_without_manual_file_deletion(self):
        self.cache.get();self.now+=601
        ctx=multiprocessing.get_context('fork')
        acquired=ctx.Event();directory=self.temp.name;now=self.now

        def reserve_then_exit():
            import os
            cache=weather.ForecastCache(directory,clock=lambda:now)
            result=cache.get()
            if result.refresh:acquired.set()
            os._exit(0)

        process=ctx.Process(target=reserve_then_exit);process.start()
        self.assertTrue(acquired.wait(5));process.join(5);self.assertEqual(process.exitcode,0)
        result=self.cache.get();self.assertIsNotNone(result.refresh);result.refresh()
        self.assertEqual(self.fetch.call_count,2)

    def test_processes_share_cold_start_lock_and_one_persistent_response(self):
        ctx=multiprocessing.get_context('fork')
        entered,release=ctx.Event(),ctx.Event()
        calls=ctx.Value('i',0)
        directory=self.temp.name

        def fetch():
            with calls.get_lock():calls.value+=1
            entered.set()
            if not release.wait(5):raise RuntimeError('test synchronization timeout')
            return weather.normalize(fixture())

        def visit():
            weather.ForecastCache(directory,clock=lambda:NOW,fetch=fetch).get()

        first=ctx.Process(target=visit);first.start()
        try:
            self.assertTrue(entered.wait(5))
            others=[ctx.Process(target=visit) for _ in range(3)]
            for process in others:process.start()
            for process in others:process.join(3);self.assertEqual(process.exitcode,0)
            self.assertEqual(calls.value,1)
        finally:
            release.set();first.join(5)
        self.assertEqual(first.exitcode,0)
        self.assertIsNotNone(self.cache.get().payload)
        self.fetch.assert_not_called()

    def diagnostic_records(self, captured):
        return [json.loads(record.getMessage().split('Activity forecast ', 1)[1])
                for record in captured.records if record.getMessage().startswith('Activity forecast {')]

    def test_refresh_diagnostics_distinguish_sync_background_and_quiet_hits(self):
        with self.assertLogs(weather.LOG, level='INFO') as captured:
            self.cache.get()
        record = self.diagnostic_records(captured)[0]
        self.assertEqual((record['mode'], record['outcome']), ('synchronous', 'success'))
        self.assertEqual(record['cache_age_seconds'], 0)
        self.assertEqual(record['current_age_seconds'], 0)
        self.assertIsNotNone(record['current_valid_at'])
        self.assertGreaterEqual(record['duration_ms'], 0)
        with self.assertNoLogs(weather.LOG, level='INFO'):
            self.cache.get()
        self.now += weather.TTL + 1
        with self.assertNoLogs(weather.LOG, level='INFO'):
            pending = self.cache.get().refresh
        with self.assertLogs(weather.LOG, level='INFO') as captured:
            pending()
        record = self.diagnostic_records(captured)[0]
        self.assertEqual(record['mode'], 'background')
        self.assertEqual(record['cache_age_before_seconds'], weather.TTL + 1)

    def test_resume_metadata_exposes_render_clock_current_validity_and_server_backoff(self):
        self.cache.get(); self.now += 7200
        self.fetch.side_effect = weather.requests.Timeout('https://secret.example/?apikey=DO_NOT_LOG')
        with self.assertLogs(weather.LOG, level='WARNING') as captured:
            response, config = self.page()
        record = self.diagnostic_records(captured)[0]
        self.assertEqual(record['failure_category'], 'timeout')
        self.assertEqual(record['mode'], 'synchronous')
        self.assertNotIn('DO_NOT_LOG', '\n'.join(captured.output))
        self.assertEqual(config['freshness'], {'rendered_at':self.now, 'current_available':False,
                                               'current_valid_at':None, 'retry_at':self.now+60})
        self.assertEqual(record['retry_at'], datetime.fromtimestamp(self.now+60, timezone.utc).isoformat())
        response.close()
        self.now += 61; self.fetch.side_effect = lambda: weather.normalize(fixture(self.now))
        response, config = self.page()
        self.assertTrue(config['freshness']['current_available'])
        self.assertEqual(config['freshness']['current_valid_at'], weather.normalize(fixture(self.now))['current']['timestamp'])
        self.assertEqual(config['freshness']['retry_at'], 0)
        response.close()

    def test_expired_upstream_current_is_distinguishable_from_transport_failure(self):
        self.fetch.side_effect = lambda: weather.normalize(fixture(self.now-3600))
        with self.assertLogs(weather.LOG, level='WARNING') as captured:
            self.cache.get()
        record = self.diagnostic_records(captured)[0]
        self.assertEqual(record['failure_category'], 'validation')
        self.assertEqual(record['reason'], 'Response has no usable current estimate')
        self.assertEqual(record['current_age_seconds'], 3600)
        self.assertEqual(record['cache_age_seconds'], 0)

    def test_diagnostic_reasons_do_not_expose_urls_paths_or_arbitrary_exceptions(self):
        secret = 'https://user:password@example.test/?apikey=DO_NOT_LOG'
        response = Mock(status_code=429, headers={'Retry-After':'120'})
        error = weather.requests.HTTPError(secret, response=response)
        self.fetch.side_effect = error
        with self.assertLogs(weather.LOG, level='WARNING') as captured:
            result = self.cache.get()
        record = self.diagnostic_records(captured)[0]
        self.assertEqual((record['failure_category'], record['reason']), ('http', 'upstream HTTP 429'))
        self.assertEqual(result.retry_at, self.now+120)
        self.assertNotIn(secret, '\n'.join(captured.output))
        for error in [ValueError(secret), KeyError(secret), OSError(13, secret), weather.requests.ConnectionError(secret)]:
            self.assertNotIn(secret, str(weather.failure_details(error)))

    def test_lock_timeout_diagnostic_has_mode_wait_and_cached_model_age(self):
        self.cache.get(); self.now += 7200
        elapsed=[0.0]
        cache=weather.ForecastCache(self.temp.name, clock=lambda:self.now, fetch=self.fetch,
                                   monotonic=lambda:elapsed[0], sleep=lambda seconds:elapsed.__setitem__(0,elapsed[0]+seconds))
        with Path(self.temp.name,'refresh.lock').open('a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertLogs(weather.LOG, level='WARNING') as captured:
                cache.get()
        record=self.diagnostic_records(captured)[0]
        self.assertEqual((record['event'],record['mode'],record['outcome']),('lock','synchronous','timeout'))
        self.assertEqual(record['duration_ms'],2000)
        self.assertEqual(record['cache_age_seconds'],7200)
        self.assertEqual(self.fetch.call_count,1)

    def test_success_diagnostics_reach_wsgi_error_stream_without_root_configuration(self):
        from contextlib import redirect_stderr
        import io
        stream=io.StringIO()
        with redirect_stderr(stream):
            self.cache.get()
        self.assertIn('"mode": "synchronous"',stream.getvalue())
        self.assertIn('"outcome": "success"',stream.getvalue())
        self.assertFalse(weather.LOG.propagate)
