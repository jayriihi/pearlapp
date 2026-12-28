"""No real API quota: HTTP, worker coordination, route and licence contracts."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import json
import multiprocessing
import os
from pathlib import Path
import re
import tempfile
import time
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import requests
from requests.structures import CaseInsensitiveDict

from app import app
from app.live_trace import windguru as wg

NOW = datetime(2026, 12, 24, 1, 15, tzinfo=timezone.utc).timestamp()


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat().replace("+00:00", "Z")


def fixture(now=NOW):
    run = int(now // 3600) * 3600 - 6 * 3600
    stamps = [run + i * 3600 for i in range(90)] + [run + i * 3600 for i in range(90, 100, 3)]
    return {"spot": {"id": 942722, "timezone": "Atlantic/Bermuda"}, "units": {"wind": "kt"},
            "forecasts": [{"model": "mix", "model_name": "WG Mix", "run": iso(run),
                           "hours": [(s-run)//3600 for s in stamps], "time": [iso(s) for s in stamps],
                           "WINDSPD": [12 + i % 5 for i in range(len(stamps))],
                           "GUST": [20 + i % 5 for i in range(len(stamps))],
                           "WINDDIR": [350 if i % 2 == 0 else 10 for i in range(len(stamps))]}],
            "mix_models": [{"model": "test-model", "weight": 1}],
            "meta": {"cost": 5, "cached": False, "attribution": [
                {"provider": "Windguru", "text": "Powered by Windguru", "url": "https://www.windguru.cz/942722"},
                {"provider": "Fixture model provider", "text": "Model attribution <not markup>",
                 "url": "https://example.com/model", "license_url": "https://example.com/licence"}]}}


class Response:
    def __init__(self, status=200, raw=None, headers=None):
        self.status_code = status
        self.headers = CaseInsensitiveDict({"ETag": '"mix-one"', "Cache-Control": "public, max-age=900", **(headers or {})})
        self.body = json.dumps(fixture() if raw is None else raw).encode()
        self.closed = False

    def iter_content(self, size):
        yield self.body

    def close(self):
        self.closed = True


def worker(directory, count, gate, queue):
    gate.wait()
    def fetch(*args, **kwargs):
        with count.get_lock():
            count.value += 1
        time.sleep(0.1)
        return Response()
    result, status = wg.WindguruCache(directory, "mock-only", fetch=fetch, clock=lambda: NOW).get(NOW, NOW+1800)
    queue.put((result is not None, status))


class ParsingTests(unittest.TestCase):
    def test_native_timestamps_knots_attribution_and_no_custom_blend(self):
        raw = fixture()
        payload = wg.normalize(raw)
        self.assertEqual(payload["points"][6]["speed"], raw["forecasts"][0]["WINDSPD"][6])
        self.assertEqual(payload["points"][91]["timestamp"] - payload["points"][90]["timestamp"], 10800)
        self.assertEqual(payload["attribution"][1]["license_url"], "https://example.com/licence")
        self.assertNotIn("mix_models", payload)
        self.assertNotIn("request_id", payload)

    def test_invalid_units_location_timeline_test_data_and_missing_attribution_rejected(self):
        changes = [lambda r:r["units"].update(wind="m/s"), lambda r:r["spot"].update(id=2491),
                   lambda r:r["meta"].update(test_data=True), lambda r:r["meta"].update(attribution=[]),
                   lambda r:r["forecasts"][0]["time"].__setitem__(1, r["forecasts"][0]["time"][0]),
                   lambda r:r["forecasts"][0].update(GUST=[]),
                   lambda r:r["forecasts"][0].update(run="2026-12-24 00:00")]
        for change in changes:
            raw = fixture(); change(raw)
            with self.subTest(change=change), self.assertRaises(ValueError):
                wg.normalize(raw)

    def test_missing_values_are_gaps_not_zero_and_links_are_safe(self):
        raw = fixture()
        raw["forecasts"][0]["WINDSPD"][7] = None
        raw["forecasts"][0]["GUST"][7] = "20"
        raw["forecasts"][0]["WINDDIR"][7] = 999
        raw["meta"]["attribution"][0]["url"] = "javascript:alert(1)"
        p = wg.normalize(raw)
        self.assertEqual([p["points"][7][k] for k in ("speed", "gust", "direction")], [None]*3)
        self.assertEqual(p["attribution"][0]["url"], "")

    def test_utc_forecast_instants_cross_both_bermuda_dst_transitions(self):
        for value, expected in (("2026-03-08T05:30:00Z", "01:30 -0400"),
                                ("2026-03-08T06:30:00Z", "03:30 -0300"),
                                ("2026-11-01T04:30:00Z", "01:30 -0300"),
                                ("2026-11-01T05:30:00Z", "01:30 -0400")):
            local = datetime.fromtimestamp(wg.utc(value), ZoneInfo("Atlantic/Bermuda"))
            self.assertEqual(local.strftime("%H:%M %z"), expected)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.now = NOW; self.calls = []; self.response = Response()

    def fetch(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def cache(self, **kwargs):
        return wg.WindguruCache(self.temp.name, "mock-server-secret", clock=lambda:self.now, fetch=self.fetch, **kwargs)

    def get(self, **kwargs):
        return self.cache(**kwargs).get(self.now, self.now+1800)

    def entry(self):
        return json.loads((Path(self.temp.name)/"wg-mix-v1.json").read_text())

    def test_persists_across_instances_all_views_and_refreshes_share_one_request(self):
        for hours in (1, 3, 8, 1, 8):
            result, status = self.cache().get(NOW, NOW+hours*900)
            self.assertEqual(status, "available")
            self.assertEqual((result["start"],result["end"]), (NOW,NOW+hours*900))
            self.assertEqual(result["plot_points"][0]["timestamp"], NOW)
            self.assertFalse(result["plot_points"][0]["native"])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.cache().get(NOW,NOW+1800)[0]["plot_points"]), 2)
        self.assertEqual(self.calls[0][1]["headers"]["Authorization"], "Bearer mock-server-secret")
        self.assertFalse(self.calls[0][1]["allow_redirects"])
        self.assertNotIn("mock-server-secret", json.dumps(self.entry()))
        self.assertEqual(os.stat(Path(self.temp.name)/"wg-mix-v1.json").st_mode & 0o777, 0o600)

    def test_304_retains_values_initialization_and_retrieval_but_validates_again(self):
        first, _ = self.get();self.now += 901;self.response = Response(304)
        current, _ = self.get()
        self.assertEqual(current["points"], first["points"])
        self.assertEqual(current["issued_at"], first["issued_at"])
        self.assertEqual(current["retrieved_at"], first["retrieved_at"])
        self.assertEqual(current["validated_at"], self.now)
        self.assertEqual(self.calls[-1][1]["headers"]["If-None-Match"], '"mix-one"')
        self.assertTrue(self.response.closed)

    def test_short_windows_keep_only_supplied_native_timestamps_including_endpoints(self):
        native = wg.normalize(fixture())["points"]
        for offset in (0, 900, 2700):
            start = NOW - 900 + offset
            for minutes in (15, 45, 120):
                end = start + minutes * 60
                result, status = self.cache().get(start, end)
                self.assertEqual(status, "available")
                plotted = result["plot_points"]
                self.assertEqual([p["timestamp"] for p in plotted if p["native"]],
                                 [p["timestamp"] for p in native if start <= p["timestamp"] <= end])
                self.assertTrue(all(start <= p["timestamp"] <= end for p in plotted))
                # Only clipped line endpoints may be interpolated; no extra sample grid.
                self.assertTrue(all(p["native"] for p in plotted[1:-1]))
                self.assertEqual((plotted[0]["timestamp"], plotted[-1]["timestamp"]), (start, end))
        self.assertEqual(len(self.calls), 1)

    def test_outage_invalid_credentials_rate_limit_and_malformed_keep_last_good(self):
        first, _ = self.get()
        for failure in (requests.Timeout("private diagnostic"), Response(401), Response(403), Response(429), Response(503), Response(raw={"invalid":True})):
            self.now += 901; self.response = failure
            result, status = self.get()
            self.assertEqual(status, "outdated")
            self.assertTrue(result["stale"])
            self.assertEqual(result["retrieved_at"], first["retrieved_at"])
            self.assertEqual(result["validated_at"], first["validated_at"])
            calls = len(self.calls);self.get();self.assertEqual(len(self.calls), calls)
            self.assertNotIn("private diagnostic", json.dumps(self.entry()))

    def test_retry_after_seconds_and_http_date_survive_worker_restarts(self):
        for retry in ("7200", iso(NOW+7200)):
            # Retry-After dates use RFC 7231, not ISO 8601.
            if retry != "7200":
                retry = "Thu, 24 Dec 2026 03:15:00 GMT"
            self.response = Response(429, headers={"Retry-After":retry})
            self.get();self.assertEqual(self.entry()["next_attempt"], NOW+7200)
            self.now = NOW+7199;count=len(self.calls);self.get();self.assertEqual(len(self.calls),count)
            self.now=NOW

    def test_http_freshness_age_and_revalidation_are_respected(self):
        self.response = Response(headers={"Cache-Control":"max-age=3600", "Age":"600"})
        self.get();self.now += 2999;self.get();self.assertEqual(len(self.calls),1)
        self.now += 2;self.get();self.assertEqual(len(self.calls),2)
        self.response = Response(headers={"Cache-Control":"max-age=10, must-revalidate"})
        self.now += 4000;self.get();self.now += 11
        self.assertIsNone(self.get()[0])
        self.assertEqual(len(self.calls),3)

    def test_no_store_and_test_data_never_replace_real_values_or_appear_as_real(self):
        first, _ = self.get()
        for response in (Response(headers={"Cache-Control":"no-store"}),
                         Response(raw={**fixture(),"meta":{**fixture()["meta"],"test_data":True}}),
                         Response(headers={"X-Test-Data":"1"})):
            self.now += 901; self.response = response
            self.assertIsNone(self.get()[0])
            self.assertEqual(self.entry()["payload"]["points"], first["points"])

    def test_truncated_response_and_write_failure_preserve_last_good(self):
        first,_=self.get();self.now+=901
        raw=fixture()
        for field in ("time","WINDSPD","GUST","WINDDIR","hours"):
            raw["forecasts"][0][field]=raw["forecasts"][0][field][:8]
        self.response=Response(raw=raw)
        current,status=self.get()
        self.assertEqual(status,"outdated");self.assertEqual(current["points"],first["points"])
        self.now+=901;calls=len(self.calls)
        with patch.object(wg.WindguruCache,"_write",side_effect=OSError("full")):
            current,status=self.get()
        self.assertEqual(status,"outdated");self.assertEqual(current["points"],first["points"])
        self.assertEqual(len(self.calls),calls)

    def test_no_cache_can_serve_just_validated_response_but_not_reuse_it(self):
        self.response=Response(headers={"Cache-Control":"no-cache"})
        self.assertIsNotNone(self.get()[0])
        self.now+=1
        self.assertIsNone(self.get()[0]);self.assertEqual(len(self.calls),1)

    def test_expiration_run_age_and_missing_bracketing_never_extrapolate(self):
        self.get()
        self.assertEqual(self.cache().get(NOW-100000,NOW)[1], "coverage")
        self.now += 21601;self.response=requests.ConnectionError()
        self.assertEqual(self.get()[1], "expired")

    def test_missing_key_unwritable_storage_and_invalid_policy_spend_no_quota(self):
        self.assertIsNone(wg.WindguruCache(self.temp.name,"",fetch=self.fetch).get(NOW,NOW+1800)[0])
        with patch.object(wg.WindguruCache,"_write",side_effect=OSError("disk full")):
            self.assertIsNone(self.get()[0])
        self.assertEqual(self.calls,[])
        with self.assertRaises(ValueError):wg.Policy(interval=60)
        with self.assertRaises(ValueError):wg.Policy(freshness=10000,expiration=100)

    def test_atomic_replace_failure_preserves_readable_last_good_file(self):
        self.get();before=(Path(self.temp.name)/"wg-mix-v1.json").read_bytes()
        with patch.object(wg.os,"replace",side_effect=OSError("disk full")):
            with self.assertRaises(OSError):self.cache()._write({"broken":True})
        self.assertEqual((Path(self.temp.name)/"wg-mix-v1.json").read_bytes(),before)
        self.assertFalse(list(Path(self.temp.name).glob(".wg-*")))

    def test_concurrent_visitors_and_separate_processes_spend_one_request(self):
        def slow(*args, **kwargs):
            time.sleep(0.05);return self.fetch(*args,**kwargs)
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows=list(pool.map(lambda _:wg.WindguruCache(self.temp.name,"mock",clock=lambda:NOW,fetch=slow).get(NOW,NOW+1800),range(8)))
        self.assertTrue(all(r[0] for r in rows));self.assertEqual(len(self.calls),1)
        with tempfile.TemporaryDirectory() as directory:
            ctx=multiprocessing.get_context("fork");count=ctx.Value("i",0);gate=ctx.Event();queue=ctx.Queue()
            processes=[ctx.Process(target=worker,args=(directory,count,gate,queue)) for _ in range(4)]
            for p in processes:p.start()
            gate.set();results=[queue.get(timeout=5) for _ in processes]
            for p in processes:p.join(5);self.assertEqual(p.exitcode,0)
            self.assertTrue(all(r[0] for r in results));self.assertEqual(count.value,1)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        settings=patch.dict(app.config,LIVE_TRACE_ENABLED=True,LIVE_TRACE_WG_ENABLED=True,
                            LIVE_TRACE_SIMULATED_FORECAST=False,LIVE_TRACE_WG_CACHE_DIR=self.temp.name)
        settings.start();self.addCleanup(settings.stop)
        env=patch.dict(os.environ,WG_API_KEY="mock-not-real");env.start();self.addCleanup(env.stop)
        self.client=app.test_client()

    def snapshot(self,hours=1,station="pearl"):
        from app.live_trace.data import summarize
        points=[{"timestamp":NOW-i*300,"speed":10+i%5,"gust":20+i%5,"direction":90+i%5} for i in range(hours*12+1)][::-1]
        observation=summarize(points,hours,NOW)
        with patch("app.live_trace.read_station",return_value=observation), patch.object(wg.time,"time",return_value=NOW), patch("app.live_trace.WindguruCache",side_effect=lambda *a,**kw:wg.WindguruCache(*a,clock=lambda:NOW,**kw)):
            return self.client.get(f"/live-trace/data/{hours}?station={station}&force_forecast=1")

    def test_all_views_and_refresh_requests_use_one_cache_without_browser_secrets(self):
        with patch.object(wg.requests,"get",return_value=Response()) as get:
            for hours in (1,3,8,1,8):
                response=self.snapshot(hours)
                self.assertEqual(response.status_code,200)
                self.assertFalse(response.json["forecast"]["simulated"])
                self.assertEqual(response.json["forecast"]["end"]-NOW,{1:900,3:2700,8:7200}[hours])
                self.assertNotIn("mock-not-real",response.text)
            self.assertEqual(get.call_count,1)

    def test_other_stations_disabled_flags_and_missing_credentials_do_not_fetch(self):
        with patch.object(wg.requests,"get",side_effect=AssertionError("Unexpected API request")):
            for station in ("nmb","crescent","model"):
                response=self.snapshot(station=station)
                self.assertIsNone(response.json["forecast"])
                self.assertEqual(response.json["forecast_status"],"unsupported_station")
            with patch.dict(app.config,LIVE_TRACE_WG_ENABLED=False):self.assertIsNone(self.snapshot().json["forecast"])
            with patch.dict(os.environ,WG_API_KEY=""):
                self.assertIsNone(self.snapshot().json["forecast"])
            with patch.dict(app.config,LIVE_TRACE_ENABLED=False):self.assertEqual(self.snapshot().status_code,404)

    def test_rendered_sources_are_escaped_and_legend_alone_links_forecast(self):
        from app.live_trace import view_config
        with patch.object(wg.requests,"get",return_value=Response()):config=self.snapshot().json
        with patch("app.live_trace.view_config",return_value=(config,{"pearl":"Pearl Island"})):
            response=self.client.get("/live-trace/1")
        self.assertIn("Model attribution &lt;not markup&gt;",response.text)
        self.assertIn("Powered by Windguru",response.text)
        self.assertIn('href="https://example.com/licence"',response.text)
        self.assertRegex(response.text,r'lt-forecast-key.*?<a href="https://www.windguru.cz/942722"')
        self.assertNotIn('href="https://www.windguru.cz/32728"',response.text)


if __name__ == "__main__":
    unittest.main()
