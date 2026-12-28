"""Live Winds contracts with deterministic observations; no external requests."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from app import app
from app.live_trace import data, forecast

NOW = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
STAMP = int(NOW.timestamp())


def frame():
    return pd.DataFrame({"Date/Time": pd.date_range(end="2026-12-22 14:00", periods=120, freq="5min"),
                         "wind_spd": [10 + i % 9 for i in range(120)],
                         "wind_max": [20 + i % 11 for i in range(120)],
                         "wind_dir": [(350 + i * 3) % 360 for i in range(120)]})


class DataTests(unittest.TestCase):
    def test_bermuda_wall_times_aware_times_and_dst_are_explicit(self):
        self.assertEqual(data.epoch("2026-12-22 14:00"), STAMP)
        self.assertEqual(data.epoch("2026-07-22 14:00"), int(datetime(2026, 7, 22, 17, tzinfo=timezone.utc).timestamp()))
        self.assertEqual(data.epoch("2026-12-22T18:00Z"), STAMP)
        for value in ["2026-11-01 01:30", "2026-03-08 02:30", None, "invalid"]:
            self.assertIsNone(data.epoch(value))

    def test_all_windows_anchor_latest_and_exclude_opening_boundary_from_stats(self):
        records = data.normalize(frame())
        for hours in (1, 3, 8):
            result = data.summarize(records, hours, STAMP + 120)
            selected = [p for p in records if STAMP - hours * 3600 < p["timestamp"] <= STAMP]
            self.assertEqual(result["observed_at"], STAMP)
            self.assertEqual(result["coverage"], hours * 12)
            self.assertEqual(result["mean"], round(sum(p["speed"] for p in selected) / len(selected), 1))
            self.assertEqual(result["peak"], max(p["gust"] for p in selected))
            self.assertEqual(result["points"][0]["timestamp"], STAMP - hours * 3600)
            self.assertEqual(result["current"]["gust"], records[-1]["gust"])
            self.assertEqual(result["status"], "live")

    def test_trend_is_two_adjacent_three_sample_windows_and_missing_means_unavailable(self):
        records = [{"timestamp": STAMP - i * 300, "speed": float(12 - i), "gust": 20., "direction": float(i)} for i in range(12)][::-1]
        self.assertEqual(data.summarize(records, 1, STAMP)["trend"], 3.0)
        records[-2]["speed"] = None
        self.assertIsNone(data.summarize(records, 1, STAMP)["trend"])

    def test_gaps_are_inserted_without_moving_real_records_or_filling_values(self):
        records = data.normalize(frame().drop(index=117))
        result = data.summarize(records, 1, STAMP)
        gap = next(p for p in result["points"] if p["speed"] is None)
        self.assertEqual(gap["timestamp"], STAMP - 600)
        self.assertIsNone(gap["gust"])
        self.assertIsNone(gap["direction"])
        self.assertEqual(result["coverage"], 11)

    def test_latest_invalid_is_not_silently_replaced_with_older_reading(self):
        records = data.normalize(frame())
        records[-1]["speed"] = None
        result = data.summarize(records, 1, STAMP)
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["current"])

    def test_stale_flatline_future_and_empty_have_explicit_protections(self):
        records = data.normalize(frame())
        result = data.summarize(records, 1, STAMP + 360)
        self.assertEqual(result["status"], "stale")
        self.assertIsNone(result["trend"])
        self.assertEqual(result["observed_at"], STAMP)
        self.assertEqual(data.summarize(records, 1, STAMP - 121)["status"], "unavailable")
        for point in records:
            point.update(speed=10, direction=90)
        self.assertEqual(data.summarize(records, 1, STAMP)["status"], "unavailable")
        self.assertEqual(data.summarize([], 1, STAMP)["status"], "unavailable")

    def test_validation_calm_duplicates_and_input_frame_immutability(self):
        source = frame()
        original = source.copy(deep=True)
        source["wind_max"] = source["wind_max"].astype(float)
        source.loc[119, ["wind_spd", "wind_max", "wind_dir"]] = [0, float("inf"), 360]
        records = data.normalize(pd.concat([source, source.tail(1)]))
        self.assertEqual(len(records), 120)
        self.assertEqual(records[-1]["speed"], 0)
        self.assertIsNone(records[-1]["gust"])
        self.assertEqual(records[-1]["direction"], 0)
        data.normalize(original)
        pd.testing.assert_frame_equal(original, frame())
        self.assertAlmostEqual(data.circular_mean([359, 1]) % 360, 0, places=6)
        self.assertIsNone(data.circular_mean([0, 180]))

    def test_freshness_clock_is_read_after_download_and_clustered_trend_is_suppressed(self):
        elapsed = [0]
        def download(*args, **kwargs):
            elapsed[0] = 400
            return frame()
        with patch.object(data.wind, "fetch_sheet_csv", side_effect=download):
            result = data.read_station("pearl", 1, clock=lambda: STAMP + elapsed[0])
        self.assertEqual(result["status"], "stale")
        records = data.normalize(frame())
        for i, point in enumerate(records[-3:]):
            point["timestamp"] = STAMP - 2 + i
        self.assertIsNone(data.summarize(records, 1, STAMP)["trend"])


class ForecastTests(unittest.TestCase):
    def payload(self, resolution=3600):
        return forecast.SimulatedProvider().forecast("pearl", STAMP + 300, STAMP + 2100, STAMP + 420, resolution)

    def test_hourly_and_two_hourly_samples_are_native_not_five_minute_inventions(self):
        for resolution in (3600, 7200):
            raw = self.payload(resolution)
            result = forecast.prepare(raw, "pearl", STAMP + 300, STAMP + 2100, STAMP + 420)
            self.assertEqual(len(result["plot_points"]), 2)
            self.assertTrue(all(not p["native"] for p in result["plot_points"]))
            self.assertEqual(raw["points"][1]["timestamp"] - raw["points"][0]["timestamp"], resolution)

    def test_linear_speed_gust_circular_direction_and_no_extrapolation(self):
        points = [{"timestamp": 0, "speed": 10, "gust": 20, "direction": 350},
                  {"timestamp": 3600, "speed": 20, "gust": 30, "direction": 10}]
        middle = forecast.interpolate(points, 1800)
        self.assertEqual((middle["speed"], middle["gust"], middle["direction"]), (15, 25, 0))
        self.assertFalse(middle["native"])
        self.assertTrue(forecast.interpolate(points, 0)["native"])
        self.assertIsNone(forecast.interpolate(points, -1))
        self.assertIsNone(forecast.interpolate(points, 3601))
        points[1]["direction"] = 170
        self.assertIsNone(forecast.interpolate(points, 1800)["direction"])

    def test_stale_future_mismatched_expired_missing_and_insufficient_coverage_rejected(self):
        raw = self.payload()
        cases = [{"issued_at": STAMP - 12000}, {"issued_at": STAMP + 10000},
                 {"retrieved_at": STAMP - 12000}, {"expires_at": STAMP},
                 {"station": "nmb"}, {"units": "m/s"}, {"points": []},
                 {"resolution_seconds": 0}]
        for changes in cases:
            self.assertIsNone(forecast.prepare({**raw, **changes}, "pearl", STAMP + 300, STAMP + 2100, STAMP + 420))
        self.assertIsNone(forecast.prepare(raw, "pearl", STAMP - 1, STAMP + 2100, STAMP + 420))
        missing = deepcopy(raw)
        missing["points"][1]["speed"] = None
        self.assertIsNone(forecast.prepare(missing, "pearl", STAMP + 300, STAMP + 2100, STAMP + 420))
        gap = deepcopy(raw)
        gap["points"][1]["timestamp"] += 3600
        self.assertIsNone(forecast.prepare(gap, "pearl", STAMP + 300, STAMP + 2100, STAMP + 420))


class ForecastCacheTests(unittest.TestCase):
    def test_shared_snapshot_covers_all_views_and_manual_reads_do_not_force_provider_calls(self):
        cache = forecast.ForecastCache()
        provider = Mock(wraps=forecast.SimulatedProvider())
        for hours in (1, 3, 8, 1, 8):
            result = cache.get(provider, 'pearl', STAMP, STAMP+hours*1800, STAMP+60, 3600, 14400)
            self.assertIsNotNone(result)
            self.assertEqual(result['end'], STAMP+hours*1800)
        self.assertEqual(provider.forecast.call_count, 1)
        later = cache.get(provider, 'pearl', STAMP+3300, STAMP+3300+14400, STAMP+3360, 3600, 14400)
        self.assertIsNotNone(later)
        self.assertEqual(provider.forecast.call_count, 1)

    def test_expiry_resolution_and_station_keys_follow_normal_cache_policy(self):
        cache = forecast.ForecastCache()
        provider = Mock(wraps=forecast.SimulatedProvider())
        for station, resolution, now in [('pearl', 3600, STAMP), ('pearl', 7200, STAMP), ('nmb', 3600, STAMP), ('pearl', 3600, STAMP+3601)]:
            self.assertIsNotNone(cache.get(provider, station, now, now+1800, now, resolution, 14400))
        self.assertEqual(provider.forecast.call_count, 4)

    def test_provider_failure_backoff_and_real_payload_rejection_keep_forecasts_optional(self):
        cache = forecast.ForecastCache()
        provider = Mock();provider.forecast.side_effect = RuntimeError('offline')
        for now in (STAMP, STAMP+10):
            self.assertIsNone(cache.get(provider, 'pearl', now, now+1800, now, 3600, 14400))
        self.assertEqual(provider.forecast.call_count, 1)
        self.assertIsNone(cache.get(provider, 'pearl', STAMP+61, STAMP+1861, STAMP+61, 3600, 14400))
        self.assertEqual(provider.forecast.call_count, 2)
        cache.clear();provider.forecast.side_effect = None
        provider.forecast.return_value = {**forecast.SimulatedProvider().forecast('pearl', STAMP, STAMP+18000, STAMP, 3600), 'simulated': False}
        self.assertIsNone(cache.get(provider, 'pearl', STAMP, STAMP+1800, STAMP, 3600, 14400))

    def test_concurrent_reads_share_one_provider_generation(self):
        from concurrent.futures import ThreadPoolExecutor
        cache = forecast.ForecastCache()
        provider = Mock(wraps=forecast.SimulatedProvider())
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: cache.get(provider, 'pearl', STAMP, STAMP+1800, STAMP, 3600, 14400), range(8)))
        self.assertTrue(all(result is not None for result in results))
        self.assertEqual(provider.forecast.call_count, 1)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.settings = patch.dict(app.config, LIVE_TRACE_ENABLED=True, NAVIGATION_ENV="development",
                                   LIVE_TRACE_SIMULATED_FORECAST=True, LIVE_TRACE_WG_ENABLED=False)
        self.settings.start()
        self.addCleanup(self.settings.stop)
        self.client = app.test_client()
        app.extensions['live_trace_forecast_cache'].clear()

    def page(self, url="/live-trace/1", origin="http://localhost:5001"):
        with patch("app.live_trace.datetime", wraps=datetime) as clock, patch.object(data.wind, "fetch_sheet_csv", return_value=frame()) as fetch, patch("app.live_trace.tide_now.get_tide_data_for_now", side_effect=AssertionError("Tide must be independent")):
            clock.now.return_value = NOW
            response = self.client.get(url, base_url=origin)
        config = json.loads(re.search(r'<script id="live-trace-config"[^>]*>(.*?)</script>', response.text, re.S).group(1))
        return response, config, fetch

    def test_disabled_routes_fetch_nothing_and_invalid_hours_are_404(self):
        with patch.dict(app.config, LIVE_TRACE_ENABLED=False), patch("requests.get", side_effect=AssertionError("Disabled preview fetched data")):
            for url in ["/live-trace/1", "/live-trace/data/1", "/live-trace/tide", "/live-trace/map", "/live-trace/manifest.webmanifest", "/live-trace/analytics-preferences", "/live-trace/direction-history", "/live-trace/development"]:
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get("/live-trace/2").status_code, 404)
        self.assertEqual(self.client.get("/live-trace/data/2").status_code, 404)

    def test_json_refresh_uses_same_station_period_and_simulation_cache_without_force_option(self):
        provider = Mock(wraps=forecast.SimulatedProvider())
        with patch.dict(app.config, LIVE_TRACE_FORECAST_PROVIDER=provider):
            self.page('/live-trace/1')
            with patch("app.live_trace.datetime", wraps=datetime) as clock, patch.object(data.wind, 'fetch_sheet_csv', return_value=frame()) as fetch:
                clock.now.return_value = NOW
                for hours in (1, 3, 8, 1):
                    response = self.client.get(f'/live-trace/data/{hours}?station=pearl&force_forecast=1')
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.mimetype, 'application/json')
                    self.assertEqual(response.headers['Cache-Control'], 'no-store')
                    self.assertEqual(response.json['hours'], hours)
                    self.assertEqual(response.json['station'], 'pearl')
                    self.assertEqual(response.json['observation']['coverage'], hours*12)
                    self.assertIn(f'/live-trace/data/{hours}', response.json['refresh_url'])
                self.assertEqual(fetch.call_count, 4)
            self.assertEqual(provider.forecast.call_count, 1)

    def test_json_refresh_unavailable_is_503_but_stale_history_remains_inspectable(self):
        for observation, status in ((data.summarize([], 1, STAMP), 503),
                                    (data.summarize(data.normalize(frame()), 1, STAMP+1000), 200)):
            with patch('app.live_trace.read_station', return_value=observation):
                response = self.client.get('/live-trace/data/1')
            self.assertEqual(response.status_code, status)
            self.assertIsNone(response.json['forecast'])
            self.assertEqual(response.json['observation']['status'], 'unavailable' if status == 503 else 'stale')

    def test_all_stations_and_periods_reuse_one_small_download_and_model_label(self):
        for station, meta in data.wind.STATIONS.items():
            for hours in [1, 3, 8]:
                response, config, fetch = self.page(f"/live-trace/{hours}?station={station}")
                self.assertEqual(response.status_code, 200)
                fetch.assert_called_once_with(meta["sheet"], num_rows=123)
                self.assertEqual(config["station"], station)
                self.assertEqual(config["modeled"], station == "model")
                self.assertEqual(config["forecast_minutes"], {1: 15, 3: 45, 8: 120}[hours])
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertNotIn("PearlHomeResume.start", response.text)
                if station != "pearl":
                    self.assertNotIn("WIND / 2 MIN AVG", response.text)
                if station == "model":
                    self.assertIn("MODELLED DATA", response.text)

    def test_defaults_invalid_station_and_resolution(self):
        _, config, _ = self.page("/live-trace/1?station=invalid&forecast_resolution=invalid")
        self.assertEqual(config["station"], "pearl")
        self.assertEqual(config["resolution"], "1h")

    def test_understanding_has_station_specific_wording_and_dynamic_period_summary(self):
        for station in data.wind.STATIONS:
            for hours in (1, 3, 8):
                response, config, _ = self.page(f"/live-trace/{hours}?station={station}")
                understanding = re.search(r'<details[^>]+id="lt-understanding"[^>]*>(.*?)</details>', response.text, re.S).group(1)
                obs = config["observation"]
                self.assertIn("Understanding the chart", understanding)
                self.assertEqual(re.findall(r'<h3>(.*?)</h3>', understanding),
                                 ["Wind readings", "Wind trend", "Wind direction", "Windguru forecast", "Data availability"])
                self.assertIn(f'id="lt-coverage">{obs["coverage"]} of {obs["expected"]}</dd>', understanding)
                self.assertIn(f'id="lt-minimum">{obs["minimum"]:.1f} kt</dd>', understanding)
                self.assertIn('id="lt-mean-direction"', understanding)
                self.assertIn("simulated forecasts, not Windguru data", understanding)
                self.assertNotIn('lt-resolution', understanding)
                self.assertNotIn('firmware', understanding)
                self.assertNotIn('forecast-metadata', understanding)
                if station == "pearl":
                    self.assertIn("Pearl reports every five minutes", understanding)
                    self.assertIn("strongest three-second average", understanding)
                    self.assertIn("measured from true north", understanding)
                else:
                    self.assertNotIn("Pearl reports", understanding)
                    self.assertNotIn("averaged over two minutes", understanding)
                    self.assertNotIn("measured from true north", understanding)
                    self.assertIn("not been verified", understanding)
                if station == "model":
                    self.assertIn("modelled wind estimates", understanding)

    def test_development_details_and_controls_are_only_in_local_development(self):
        response, _, _ = self.page()
        for element in ('id="lt-development-details"', 'id="lt-resolution"', 'id="lt-forecast-metadata"'):
            self.assertNotIn(element, response.text)
        self.assertIn('id="lt-development-link"', response.text)
        self.assertRegex(response.text, r'(?s)id="lt-understanding".*?</details>\s*</main>')
        development, config, fetch = self.page('/live-trace/development?station=pearl&return_hours=8&forecast_resolution=2h')
        fetch.assert_called_once_with(data.wind.STATIONS["pearl"]["sheet"], num_rows=123)
        self.assertEqual(config["hours"], 8)
        self.assertEqual(config["resolution"], "2h")
        for text in ("Development details", "Pearl firmware", "Statistics exclude", 'id="lt-resolution"', 'id="lt-forecast-metadata"', "Wind Map returns to your selected Live Winds view"):
            self.assertIn(text, development.text)
        self.assertIn('action="/live-trace/8" method="get"', development.text)
        self.assertIn('name="station" value="pearl"', development.text)
        self.assertIn('name="forecast_resolution"', development.text)
        self.assertIn('href="/live-trace/8?station=pearl&amp;forecast_resolution=2h"', development.text)
        self.assertIn('href="/live-trace/manifest.webmanifest"', development.text)
        self.assertNotIn('live-trace/live-trace.js', development.text)
        self.assertNotIn('<canvas', development.text)
        self.assertEqual(development.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.text.count('id="lt-coverage"'), 1)
        self.assertEqual(response.text.count('id="lt-mean-direction"'), 1)
        for environment, origin in (("development", "https://pearl.upwindsports.com"),
                                    ("production", "http://localhost:5001"),
                                    ("staging", "http://localhost:5001")):
            with patch.dict(app.config, NAVIGATION_ENV=environment):
                response, _, _ = self.page(origin=origin)
            self.assertIn('id="lt-understanding"', response.text)
            for element in ('id="lt-development-details"', 'id="lt-resolution"', 'id="lt-forecast-metadata"', 'id="lt-development-link"'):
                self.assertNotIn(element, response.text)
            with patch.dict(app.config, NAVIGATION_ENV=environment), patch("requests.get", side_effect=AssertionError("Unavailable development page fetched data")):
                self.assertEqual(self.client.get('/live-trace/development', base_url=origin).status_code, 404)

    def test_development_page_preserves_station_context_and_handles_bad_parameters_and_outages(self):
        for station in data.wind.STATIONS:
            for hours in (1, 3, 8):
                response, config, _ = self.page(f'/live-trace/development?station={station}&return_hours={hours}&forecast_resolution=off')
                self.assertEqual(config["station"], station)
                self.assertEqual(config["hours"], hours)
                self.assertIsNone(config["forecast"])
                self.assertIn('Forecast unavailable', response.text)
                self.assertIn(f'action="/live-trace/{hours}"', response.text)
                self.assertIn(f'name="station" value="{station}"', response.text)
                if station != 'pearl':
                    self.assertNotIn('Pearl firmware:', response.text)
        response, config, _ = self.page('/live-trace/development?station=invalid&return_hours=99&forecast_resolution=bad')
        self.assertEqual((config["station"], config["hours"], config["resolution"]), ('pearl', 1, '1h'))
        self.assertEqual(response.status_code, 200)

    def test_missing_period_summary_remains_unavailable_and_zero_is_a_real_value(self):
        empty = data.summarize([], 3, STAMP)
        with patch("app.live_trace.read_station", return_value=empty):
            response, _, _ = self.page("/live-trace/3")
        self.assertIn('id="lt-coverage">0 of 36</dd>', response.text)
        self.assertIn('id="lt-minimum">— kt</dd>', response.text)
        empty["minimum"] = 0
        with patch("app.live_trace.read_station", return_value=empty):
            response, _, _ = self.page("/live-trace/3")
        self.assertIn('id="lt-minimum">0.0 kt</dd>', response.text)

    def test_direction_history_links_keep_station_period_and_forecast_choice(self):
        for station in data.wind.STATIONS:
            for hours in (1, 3, 8):
                response, _, _ = self.page(f"/live-trace/{hours}?station={station}&forecast_resolution=2h")
                self.assertIn(f'/live-trace/direction-history?station={station}&amp;return_hours={hours}&amp;forecast_resolution=2h', response.text)
                self.assertIn('class="lt-direction-strip"', response.text)
                self.assertIn('<span>Direction</span>', response.text)

    def test_direction_history_observations_only_and_preserved_navigation(self):
        observation = data.summarize(data.normalize(frame()), 3, STAMP)
        with patch("app.live_trace.read_station", return_value=observation) as read, patch("app.live_trace.WindguruCache.get", side_effect=AssertionError("Forecast fetched")):
            for station in data.wind.STATIONS:
                for hours in (1, 3, 8):
                    response = self.client.get(f"/live-trace/direction-history?station={station}&hours={hours}&return_hours=8&forecast_resolution=2h")
                    self.assertEqual(response.status_code, 200)
                    read.assert_called_with(station, hours, clock=unittest.mock.ANY)
                    self.assertIn('id="direction-config"', response.text)
                    self.assertIn('Understanding the chart</summary>', response.text)
                    self.assertNotIn('id="dh-understanding" open', response.text)
                    self.assertIn(f'href="/live-trace/8?station={station}&amp;forecast_resolution=2h"', response.text)
                    self.assertEqual(response.headers['Cache-Control'], 'no-store')
            response = self.client.get('/live-trace/direction-history?station=bad&return_hours=99&forecast_resolution=bad')
            self.assertIn('Pearl Island', response.text)
            read.assert_called_with('pearl', 3, clock=unittest.mock.ANY)
            snapshot = self.client.get('/live-trace/direction-data/3?station=pearl').get_json()
            self.assertIsNone(snapshot['forecast'])
            self.assertEqual(self.client.get('/live-trace/direction-data/99').status_code, 404)

    def test_simulation_is_only_local_development_and_resolution_can_be_changed(self):
        for origin in ["http://localhost:5001", "http://10.0.0.2:5001", "http://[::1]:5001"]:
            _, config, _ = self.page("/live-trace/1?forecast_resolution=2h", origin)
            self.assertEqual(config["forecast"]["resolution_seconds"], 7200)
        _, config, _ = self.page(origin="https://pearl.upwindsports.com")
        self.assertIsNone(config["forecast"])
        for environment in ["production", "staging"]:
            with patch.dict(app.config, NAVIGATION_ENV=environment):
                _, config, _ = self.page()
                self.assertIsNone(config["forecast"])

    def test_forecast_failure_outage_and_stale_wind_preserve_page(self):
        with patch("app.live_trace.SimulatedProvider.forecast", side_effect=RuntimeError("offline")):
            response, config, _ = self.page()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(config["observation"]["status"], "live")
        self.assertIsNone(config["forecast"])
        _, config, _ = self.page("/live-trace/1?forecast_resolution=off")
        self.assertIsNone(config["forecast"])
        stale = data.summarize(data.normalize(frame()), 1, STAMP + 1000)
        with patch("app.live_trace.read_station", return_value=stale):
            _, config, _ = self.page()
        self.assertIsNone(config["forecast"])

    def test_independent_tide_success_failure_and_safe_error(self):
        stamp = datetime(2026, 12, 22, 16, 0)
        with patch("app.live_trace.tide_now.get_tide_data_for_now", return_value=("Ebb", None, None, None, stamp, "H", 1)):
            response = self.client.get("/live-trace/tide")
            self.assertEqual(response.json["state"], "High tide")
            self.assertEqual(response.json["timestamp"], STAMP + 7200)
        with patch("app.live_trace.tide_now.get_tide_data_for_now", side_effect=RuntimeError("private diagnostic")):
            response = self.client.get("/live-trace/tide")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json, {"status": "unavailable"})

    def test_navigation_analytics_installation_and_single_windguru_anchor(self):
        response, _, _ = self.page()
        self.assertEqual(response.text.count('href="https://www.windguru.cz/942722"'), 2)
        self.assertIn('href="/windput"', response.text)
        self.assertEqual(response.text.count('href="/live-trace/map?hours=1&amp;station=pearl&amp;forecast_resolution=1h"'), 2)
        self.assertIn('href="http://localhost:5002/golf-map/mid-ocean"', response.text)
        self.assertEqual(response.text.count('UpwindAnalytics.boot(window, document,'), 1)
        self.assertIn('id="install-dialog"', response.text)

    def test_map_uses_native_imagery_and_returns_to_selected_live_trace_view(self):
        page, _, _ = self.page('/live-trace/8?station=nmb&forecast_resolution=off')
        url = '/live-trace/map?hours=8&station=nmb&forecast_resolution=off'
        self.assertEqual(page.text.count('href="' + url.replace('&', '&amp;') + '"'), 2)
        with patch('requests.get', side_effect=AssertionError('Unexpected remote request')):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('data-satellite="balanced10"', response.text)
        self.assertIn('href="/live-trace/8?station=nmb&amp;forecast_resolution=off"', response.text)
        self.assertIn('href="/live-trace/manifest.webmanifest"', response.text)
        self.assertNotIn('PearlHomeResume.start', response.text)
        self.assertNotIn('href="/winds/1"', response.text)
        self.assertEqual(self.client.get('/live-trace/map').status_code, 200)
        self.assertEqual(self.client.get(url, base_url='https://example.com').status_code, 404)
        original = self.client.get('/wind-map').text
        self.assertNotIn('data-satellite', original)
        self.assertIn('href="/winds/1"', original)

    def test_production_import_without_feature_flag_exposes_no_preview(self):
        environment = {key: value for key, value in os.environ.items() if not key.startswith("LIVE_TRACE_")}
        environment.update(APP_ENV="production", SECRET_KEY="isolated-regression-secret", PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "-B", "-c", "from app import app; assert not app.config['LIVE_TRACE_ENABLED']; assert app.test_client().get('/live-trace/1').status_code == 404; assert app.test_client().get('/').location == '/winds/1'"], env=environment, check=True, capture_output=True)

    def test_home_sail_links_preserve_context_and_public_name(self):
        observation = data.summarize(data.normalize(frame()), 3, STAMP)
        from app.modules.tidal_data_retrieval import NoTideDataError
        with patch("app.live_trace.read_station", return_value=observation), patch("app.live_trace.tides.predictions", side_effect=NoTideDataError):
            for path in ['/live-trace/8', '/live-trace/tides?hours=8', '/live-trace/direction-history?hours=3&return_hours=8']:
                sep = '&' if '?' in path else '?'
                response = self.client.get(path + sep + 'station=crescent&forecast_resolution=off')
                self.assertEqual(response.status_code, 200)
                self.assertRegex(response.text, r'class="lt-home-link" href="/live-trace/8\?station=crescent&amp;forecast_resolution=off" aria-label="Back to Live Winds"')
                self.assertNotIn('Live Trace', response.text)
                self.assertNotIn('LIVE TRACE', response.text)
                self.assertIn('<span>Live</span>', response.text)
            for path in ['/live-trace/map', '/live-trace/development', '/live-trace/analytics-preferences']:
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn('Live Trace', response.text)
                self.assertIn('Live Winds', response.text)
        original = self.client.get('/wind-map')
        self.assertIn('Back to Pearl', original.text)
        self.assertNotIn('Back to Live Winds', original.text)

    def test_development_manifest_has_independent_identity_and_reuses_existing_icons(self):
        with patch("requests.get", side_effect=AssertionError("Manifest fetched weather")):
            response = self.client.get("/live-trace/manifest.webmanifest", base_url="http://localhost:5001")
            with self.client.get("/manifest.webmanifest") as original_response:
                original = original_response.json
        self.assertEqual(response.mimetype, "application/manifest+json")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        manifest = response.json
        self.assertEqual(manifest["name"], "Live Winds")
        self.assertEqual(manifest["short_name"], "Live Winds")
        self.assertEqual(manifest["id"], "/live-trace/")
        self.assertEqual(manifest["scope"], "/live-trace/")
        self.assertEqual(manifest["start_url"], "/live-trace/1")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["icons"], original["icons"])
        self.assertEqual((original["name"], original["id"], original["start_url"]), ("Live Winds", "/", "/"))

    def test_pwa_identity_and_install_target_are_only_in_local_development_preview(self):
        response, _, _ = self.page()
        self.assertEqual(response.text.count('rel="manifest"'), 1)
        self.assertIn('href="/live-trace/manifest.webmanifest"', response.text)
        self.assertIn('name="apple-mobile-web-app-title" content="Live Winds"', response.text)
        install = json.loads(re.search(r'<script id="install-config"[^>]*>(.*?)</script>', response.text, re.S).group(1))
        self.assertEqual(install["app"], "live-trace")
        self.assertEqual(list(install["apps"]), ["live-trace"])
        self.assertEqual(install["apps"]["live-trace"]["url"], "/live-trace/1")
        self.assertIn('"url": "/live-trace/analytics-preferences"', response.text)
        for environment in ["production", "staging"]:
            with patch.dict(app.config, NAVIGATION_ENV=environment):
                for path in ["/live-trace/manifest.webmanifest", "/live-trace/analytics-preferences"]:
                    self.assertEqual(self.client.get(path).status_code, 404)
                public, _, _ = self.page()
                self.assertNotIn('href="/live-trace/manifest.webmanifest"', public.text)
                self.assertNotIn('live-trace/pwa.js', public.text)
        self.assertEqual(self.client.get('/live-trace/manifest.webmanifest', base_url='https://pearl.upwindsports.com').status_code, 404)

    def test_scoped_preferences_do_not_boot_analytics_weather_or_old_resume(self):
        target = "/live-trace/8?station=nmb&forecast_resolution=2h#history"
        with patch("requests.get", side_effect=AssertionError("Preferences fetched weather")):
            response = self.client.get("/live-trace/analytics-preferences", query_string={"return_to": target})
        self.assertEqual(response.status_code, 200)
        self.assertIn('Return to Live Winds', response.text)
        self.assertIn('live-trace/pwa.js', response.text)
        self.assertNotIn('PearlHomeResume', response.text)
        self.assertNotIn('UpwindAnalytics.boot(window', response.text)
        self.assertNotIn('id="install-dialog"', response.text)
        self.assertIn('href="/live-trace/8?station=nmb&amp;forecast_resolution=2h#history"', response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        for unsafe in ["https://example.com/", "//example.com/", "/winds/1", "/live-trace/analytics-preferences", "/live-trace/1%0dtest", "/live-trace/1\\x"]:
            html = self.client.get("/live-trace/analytics-preferences", query_string={"return_to": unsafe}).text
            self.assertIn('href="/live-trace/1" target="_self"', html)


if __name__ == "__main__":
    unittest.main()
