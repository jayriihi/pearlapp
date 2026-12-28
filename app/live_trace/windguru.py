"""Pearl WG Mix: one latest snapshot, shared by WSGI workers on POSIX hosts.

No application imports, timers, background threads or network activity at import.
Credentials and raw upstream error bodies never enter the cache or browser data.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import fcntl
import json
import math
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlsplit

import requests

from app.live_trace.forecast import interpolate

URL = "https://api.windguru.cz/v1/forecast/spot/942722/mix"
PAGE_URL = "https://www.windguru.cz/942722"
MAX_BYTES = 2 * 1024 * 1024


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def utc(value):
    if not isinstance(value, str):
        raise ValueError("Invalid timestamp")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Timestamp needs a timezone")
    return stamp.astimezone(timezone.utc).timestamp()


def safe_url(value):
    if not isinstance(value, str) or len(value) > 2048 or any(ord(c) < 32 for c in value):
        return ""
    try:
        url = urlsplit(value)
        return value if url.scheme in {"https", "http"} and url.hostname and not url.username and not url.password else ""
    except ValueError:
        return ""


def normalize(raw):
    """Use the supplied timeline and blend unchanged; never derive model weights."""
    if not isinstance(raw, dict) or raw.get("error"):
        raise ValueError("Invalid forecast")
    if raw.get("spot", {}).get("id") != 942722 or raw.get("units", {}).get("wind") not in {"kt", "knots"}:
        raise ValueError("Wrong spot or units")
    meta = raw.get("meta")
    if not isinstance(meta, dict) or meta.get("test_data"):
        raise ValueError("Real data required")
    attribution = meta.get("attribution")
    if not isinstance(attribution, list) or not 1 <= len(attribution) <= 100:
        raise ValueError("Attribution required")
    sources = []
    for item in attribution:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) and 0 < len(item[k]) <= 4000 for k in ("provider", "text")):
            raise ValueError("Invalid attribution")
        sources.append({"provider": item["provider"], "text": item["text"],
                        "url": safe_url(item.get("url")), "license_url": safe_url(item.get("license_url"))})
    forecasts = raw.get("forecasts")
    if not isinstance(forecasts, list):
        raise ValueError("Invalid forecasts")
    mixes = [f for f in forecasts if isinstance(f, dict) and f.get("model") == "mix"]
    if len(mixes) != 1:
        raise ValueError("WG Mix required")
    mix = mixes[0]
    times = mix.get("time")
    if not isinstance(times, list) or not 2 <= len(times) <= 1000:
        raise ValueError("Invalid timeline")
    for field in ("WINDSPD", "GUST", "WINDDIR"):
        if not isinstance(mix.get(field), list) or len(mix[field]) != len(times):
            raise ValueError("Misaligned values")
    points = []
    for i, value in enumerate(times):
        stamp = utc(value)
        if points and stamp <= points[-1]["timestamp"]:
            raise ValueError("Unordered timeline")
        row = {"timestamp": stamp}
        for target, source, upper in (("speed", "WINDSPD", 250), ("gust", "GUST", 300), ("direction", "WINDDIR", 360)):
            v = mix[source][i]
            row[target] = (v % 360 if target == "direction" else v) if numeric(v) and 0 <= v <= upper else None
        points.append(row)
    if sum(p["speed"] is not None for p in points) < 2:
        raise ValueError("No usable wind")
    return {"provider": "Windguru", "model": "WG Mix", "station": "pearl", "spot_id": 942722,
            "simulated": False, "units": "kt", "issued_at": utc(mix.get("run")),
            "points": points, "attribution": sources}


@dataclass(frozen=True)
class Policy:
    interval: float = 900
    freshness: float = 2700
    expiration: float = 21600
    max_run_age: float = 172800

    def __post_init__(self):
        if not all(numeric(v) and v > 0 for v in (self.interval, self.freshness, self.expiration, self.max_run_age)):
            raise ValueError("Invalid cache policy")
        if self.interval < 900 or self.freshness > self.expiration:
            raise ValueError("Invalid cache policy")


def retry_after(value, now):
    try:
        seconds = float(value)
        if math.isfinite(seconds) and seconds >= 0:
            return now + seconds
    except (TypeError, ValueError):
        pass
    try:
        return max(now, parsedate_to_datetime(value).timestamp())
    except (TypeError, ValueError, OverflowError):
        return now


def http_policy(headers, now, previous=None):
    """max-age/Age/Expires bound HTTP reuse; 304 can reuse prior directives."""
    directives = headers.get("Cache-Control", (previous or {}).get("directives", ""))
    parts = {p.strip().lower().split("=", 1)[0]: p.strip().split("=", 1)[-1].strip('"') for p in directives.split(",") if p.strip()}
    age = float(headers.get("Age", 0))
    if not math.isfinite(age) or age < 0:
        raise ValueError("Invalid HTTP age")
    # Include apparent age for stored intermediary responses, even without Age.
    if headers.get("Date"):
        try:
            age = max(age, now - parsedate_to_datetime(headers["Date"]).timestamp())
        except (ValueError, TypeError, OverflowError):
            pass
    lifetime = 900.0
    if "max-age" in parts:
        lifetime = float(parts["max-age"])
    elif headers.get("Expires"):
        lifetime = max(0, parsedate_to_datetime(headers["Expires"]).timestamp() - now + age)
    if not math.isfinite(lifetime) or lifetime < 0:
        raise ValueError("Invalid HTTP freshness")
    return {"directives": directives, "fresh_until": now if "no-cache" in parts else now + max(0, lifetime - age),
            "must_revalidate": "no-cache" in parts or "must-revalidate" in parts,
            "no_store": "no-store" in parts}


class WindguruCache:
    def __init__(self, directory, api_key, *, policy=None, clock=time.time, fetch=None, lock_wait=1.0):
        self.directory, self.api_key = Path(directory), api_key
        self.policy, self.clock = policy or Policy(), clock
        self.fetch, self.lock_wait = fetch or requests.get, lock_wait

    def _read(self):
        try:
            path = self.directory / "wg-mix-v1.json"
            if path.stat().st_size > MAX_BYTES:
                return {}
            entry = json.loads(path.read_text())
            if not isinstance(entry, dict) or entry.get("version") != 1:
                return {}
            # Treat damaged metadata as a miss, without executing or importing it.
            for key in ("next_attempt", "retrieved_at", "validated_at"):
                if key in entry and not numeric(entry[key]):
                    return {}
            payload = entry.get("payload")
            if payload:
                points = payload["points"]
                if payload["station"] != "pearl" or payload["simulated"] is not False or not numeric(payload["issued_at"]) or not 2 <= len(points) <= 1000:
                    return {}
                for i, p in enumerate(points):
                    if not numeric(p["timestamp"]) or (i and p["timestamp"] <= points[i-1]["timestamp"]):
                        return {}
                    for field in ("speed", "gust", "direction"):
                        if p[field] is not None and (not numeric(p[field]) or p[field] < 0 or (field == "direction" and p[field] >= 360)):
                            return {}
                if not isinstance(payload.get("attribution"), list) or not payload["attribution"]:
                    return {}
            return entry
        except (OSError, ValueError, KeyError, TypeError):
            return {}

    def _write(self, entry):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=self.directory, prefix=".wg-", delete=False) as f:
                temporary = f.name
                json.dump(entry, f, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, self.directory / "wg-mix-v1.json")
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    def _refresh(self, entry):
        now = self.clock()
        updated = {**entry, "version": 1, "last_attempt": now, "next_attempt": now + self.policy.interval, "refreshing": True}
        response = None
        error = "unavailable"
        # Reserve the cooldown on disk before spending any quota. If storage is
        # unwritable/full, callers must not repeatedly fetch without persistence.
        self._write(updated)
        try:
            headers = {"Authorization": "Bearer " + self.api_key, "Accept": "application/json"}
            if isinstance(entry.get("etag"), str) and len(entry["etag"]) <= 1024 and not any(ord(c) < 32 for c in entry["etag"]) and entry.get("payload"):
                headers["If-None-Match"] = entry["etag"]
            response = self.fetch(URL, headers=headers, timeout=(3.05, 8), allow_redirects=False, stream=True)
            now = self.clock()
            updated["next_attempt"] = max(updated["next_attempt"], now + self.policy.interval, retry_after(response.headers.get("Retry-After"), now))
            if response.status_code in (401, 403):
                error = "authentication"
            elif response.status_code == 429:
                error = "rate_limited"
            elif response.status_code in (200, 304):
                if response.headers.get("X-Test-Data") == "1":
                    error = "test_data"
                    raise ValueError("Test data is not real weather")
                caching = http_policy(response.headers, now, entry.get("http") if response.status_code == 304 else None)
                if caching["no_store"]:
                    error = "cache_policy"
                    raise ValueError("Response cannot be stored")
                if response.status_code == 304:
                    if not entry.get("payload") or "If-None-Match" not in headers:
                        raise ValueError("Unexpected 304")
                else:
                    body = bytearray()
                    for chunk in response.iter_content(65536):
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise ValueError("Oversized response")
                    raw = json.loads(body)
                    if response.headers.get("X-Test-Data") == "1" or (isinstance(raw, dict) and raw.get("meta", {}).get("test_data")):
                        error = "test_data"
                        raise ValueError("Test data is not real weather")
                    payload = normalize(raw)
                    if not (-120 <= now - payload["issued_at"] < self.policy.max_run_age) or payload["points"][-1]["timestamp"] <= now:
                        raise ValueError("Expired model run")
                    if payload["points"][0]["timestamp"] > now or payload["points"][-1]["timestamp"] < now + 14400:
                        raise ValueError("Incomplete forward coverage")
                    if entry.get("payload") and payload["issued_at"] < entry["payload"]["issued_at"]:
                        raise ValueError("Older model run")
                    updated.update(payload=payload, retrieved_at=now)
                updated.update(validated_at=now, http=caching, error=None, refreshing=False,
                               etag=response.headers.get("ETag", entry.get("etag") if response.status_code == 304 else None))
                updated["next_attempt"] = max(updated["next_attempt"], caching["fresh_until"])
                self._write(updated)
                return updated
            updated["error"] = error
        except requests.Timeout:
            updated["error"] = "timeout"
        except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            updated["error"] = error
        finally:
            if response is not None:
                response.close()
        # Never replace a good payload with an error body, or move its timestamps.
        updated["refreshing"] = False
        self._write(updated)
        return updated

    def _result(self, entry, start, end, *, validated_now=False):
        now, payload = self.clock(), entry.get("payload")
        status = "unavailable"
        if not payload:
            return None, status
        expires = min(entry["validated_at"] + self.policy.expiration,
                      payload["issued_at"] + self.policy.max_run_age, payload["points"][-1]["timestamp"])
        if now >= expires or now < entry["validated_at"] - 120:
            return None, "expired"
        http = entry.get("http", {})
        if entry.get("error") in {"cache_policy", "test_data"} or (not validated_now and http.get("must_revalidate") and now > http.get("fresh_until", 0)):
            return None, "unavailable"
        beginning, ending = interpolate(payload["points"], start), interpolate(payload["points"], end)
        if beginning is None or ending is None:
            return None, "coverage"
        plotted = [beginning] + [{**p, "native": True} for p in payload["points"] if start < p["timestamp"] < end] + [ending]
        if not any(p["speed"] is not None for p in plotted):
            return None, "unavailable"
        stale = bool(entry.get("error")) or now - entry["validated_at"] >= self.policy.freshness
        intervals = sorted({b["timestamp"] - a["timestamp"] for a, b in zip(payload["points"], payload["points"][1:])})
        # Browser receives only normalized weather, public attribution and times.
        return {**payload, "start": start, "end": end, "plot_points": plotted,
                "retrieved_at": entry["retrieved_at"], "validated_at": entry["validated_at"],
                "expires_at": expires, "stale_at": entry["validated_at"] + self.policy.freshness,
                "stale": stale, "native_intervals": intervals}, "outdated" if stale else "available"

    def get(self, start, end):
        if not isinstance(self.api_key, str) or not self.api_key.strip():
            return None, "unavailable"
        entry = self._read()
        try:
            if self.clock() < entry.get("next_attempt", 0) and (entry.get("payload") or not entry.get("refreshing")):
                return self._result(entry, start, end)
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Stable inode: do not unlink this lock, including after failures.
            with (self.directory / "refresh.lock").open("a+") as lock:
                until = time.monotonic() + self.lock_wait
                while True:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if entry.get("payload") or time.monotonic() >= until:
                            return self._result(self._read(), start, end)
                        time.sleep(0.025)
                entry = self._read()
                validated_now = False
                if self.clock() >= entry.get("next_attempt", 0):
                    entry = self._refresh(entry)
                    validated_now = entry.get("error") is None and "validated_at" in entry
                return self._result(entry, start, end, validated_now=validated_now)
        except OSError:
            try:
                return self._result({**entry, "error": "cache_io"}, start, end)
            except (KeyError, TypeError, ValueError, OverflowError):
                return None, "unavailable"
        except (KeyError, TypeError, ValueError, OverflowError):
            return None, "unavailable"
