"""Open-Meteo GFS for Activity Conditions; independent of live wind freshness.

The shared JSON cache is replaced atomically. A persistent POSIX lock file
coordinates WSGI processes; never unlink it (locks belong to the open inode).
Routine warm refreshes run on response close, not an unsupported background thread.
Missing/expired current estimates are refreshed before rendering when possible.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import fcntl
import json
import logging
import math
import os
from pathlib import Path
import tempfile
import time

import requests
from flask.logging import default_handler

URL = "https://api.open-meteo.com/v1/forecast"
PARAMS = {
    "latitude": 32.3078, "longitude": -64.7505, "models": "gfs_global",
    "current": "temperature_2m,relative_humidity_2m,dew_point_2m",
    "hourly": "temperature_2m,relative_humidity_2m,dew_point_2m",
    "temperature_unit": "fahrenheit", "timeformat": "unixtime",
    "timezone": "GMT", "forecast_days": 10,
}
TTL = 600
WARNING_AGE = 30 * 60
MAX_FORECAST_AGE = 6 * 3600
MAX_CURRENT_AGE = 30 * 60
TIMEOUT = (3.05, 8)
LOCK_WAIT = 2.0
LOCK_POLL = 0.05
FIELDS = {"temp": "temperature_2m", "humidity": "relative_humidity_2m", "dew_point": "dew_point_2m"}
LOG = logging.getLogger(__name__)
# Only this module's infrequent refresh/lock diagnostics; ordinary hits stay quiet.
LOG.setLevel(logging.INFO)
# A bare WSGI import may have no parent handlers (lastResort drops INFO).
# Use Flask's request-aware WSGI error stream, scoped here without duplicates.
if not LOG.handlers:
    LOG.addHandler(default_handler)
LOG.propagate = False


def failure_details(error):
    """Never include request URLs, response bodies, paths or arbitrary messages."""
    if isinstance(error, requests.Timeout):
        return "timeout", "upstream request timed out"
    if isinstance(error, requests.HTTPError):
        status = getattr(getattr(error, "response", None), "status_code", None)
        return "http", f"upstream HTTP {status if isinstance(status, int) else 'error'}"
    if isinstance(error, requests.ConnectionError):
        return "connection", "upstream connection failed"
    if isinstance(error, requests.exceptions.JSONDecodeError):
        return "validation", "invalid upstream JSON"
    if isinstance(error, requests.RequestException):
        return "network", "upstream request failed"
    if isinstance(error, OSError):
        return "cache_io", f"cache I/O error (errno={error.errno})"
    safe_reasons = {
        "Invalid forecast response", "Invalid hourly timeline", "Unexpected forecast units",
        "No usable forecast values", "Response has no forward hourly coverage",
        "Truncated response would discard usable extended coverage",
        "Response has no usable current estimate",
    }
    reason = str(error) if isinstance(error, ValueError) else ""
    return "validation", reason if reason in safe_reasons else "invalid or incomplete forecast payload"


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def timestamp(value):
    value = number(value)
    return int(value) if value is not None and value == int(value) and 946684800 <= value <= 4102444800 else None


def values(record):
    result = {field: number(record.get(field)) for field in FIELDS}
    # Broad surface-weather bounds reject corrupt values, without clipping or
    # substituting forecasts. These intentionally exceed Bermuda's climate.
    for field in ("temp", "dew_point"):
        if result[field] is not None and not -200 <= result[field] <= 200:
            result[field] = None
    if result["humidity"] is not None and not 0 <= result["humidity"] <= 100:
        result["humidity"] = None
    return result


def normalize(raw):
    """Keep independently usable metrics; never calculate weather values."""
    if not isinstance(raw, dict) or raw.get("error"):
        raise ValueError("Invalid forecast response")
    hourly = raw.get("hourly")
    units = raw.get("hourly_units", {})
    if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list) or len(hourly["time"]) > 400:
        raise ValueError("Invalid hourly timeline")
    if not isinstance(units, dict) or any(units.get(field) != unit for field, unit in
            [("temperature_2m", "°F"), ("dew_point_2m", "°F"), ("relative_humidity_2m", "%")]):
        raise ValueError("Unexpected forecast units")
    points = {}
    for index, raw_time in enumerate(hourly["time"]):
        stamp = timestamp(raw_time)
        if stamp is None or stamp % 3600 or stamp in points:
            continue
        record = {}
        for field, source in FIELDS.items():
            column = hourly.get(source)
            record[field] = column[index] if isinstance(column, list) and index < len(column) else None
        points[stamp] = {"timestamp": stamp, **values(record)}
    if not any(p[field] is not None for p in points.values() for field in FIELDS):
        raise ValueError("No usable forecast values")
    current, current_units = raw.get("current"), raw.get("current_units")
    if isinstance(current, dict) and isinstance(current_units, dict) and all(current_units.get(field) == units[field] for field in FIELDS.values()):
        stamp = timestamp(current.get("time"))
        current = {"timestamp": stamp, **values({field: current.get(source) for field, source in FIELDS.items()})} if stamp else None
    else:
        current = None
    return {"hourly": sorted(points.values(), key=lambda p: p["timestamp"]), "current": current}


def rolling_windows(payload, now):
    """Exact UTC grids; absent values are explicit gaps, never interpolation.

    48 hours includes the current hour. Seven days starts at the first UTC
    three-hour boundary >= now, with 56 supplied-sample positions.
    """
    start_hour = int(now // 3600) * 3600
    start_week = math.ceil(now / 10800) * 10800
    points = {p["timestamp"]: p for p in payload["hourly"]} if payload else {}

    def window(start, step, count):
        return [dict(points.get(stamp, {"timestamp": stamp, **{field: None for field in FIELDS}}))
                for stamp in range(start, start + step * count, step)]

    return window(start_hour, 3600, 48), window(start_week, 10800, 56)


def has_values(points):
    return any(p[field] is not None for p in points for field in FIELDS)


def current_is_usable(payload, now):
    current = payload.get("current") if payload else None
    return bool(current and -900 <= now - current["timestamp"] <= MAX_CURRENT_AGE
                and all(current[field] is not None for field in FIELDS))


@dataclass
class ForecastResult:
    payload: dict | None = None
    fetched_at: float | None = None
    stale: bool = False
    refresh: object = None
    refresh_failed: bool = False
    retry_at: float | None = None


class PendingRefresh:
    def __init__(self, cache, lock):
        self.cache, self.lock = cache, lock

    def __call__(self):
        if self.lock is not None:
            lock, self.lock = self.lock, None
            self.cache._refresh(lock, mode="background")

    def cancel(self):
        if self.lock is not None:
            self.lock.close()
            self.lock = None

    def __del__(self):
        self.cancel()


class ForecastCache:
    def __init__(self, directory, *, clock=time.time, fetch=None, monotonic=time.monotonic, sleep=time.sleep):
        self.directory = Path(directory)
        self.clock = clock
        self.fetch = fetch or self._fetch
        self.monotonic, self.sleep = monotonic, sleep

    @staticmethod
    def _fetch():
        response = requests.get(URL, params=PARAMS, timeout=TIMEOUT)
        response.raise_for_status()
        return normalize(response.json())

    def _read(self, name):
        try:
            path = self.directory / name
            if path.stat().st_size > 1024 * 1024:
                return None
            with path.open() as file:
                result = json.load(file)
            return result if isinstance(result, dict) else None
        except (OSError, ValueError):
            return None

    def _entry(self):
        entry = self._read("gfs-v1.json")
        if not entry or entry.get("version") != 1 or number(entry.get("fetched_at")) is None:
            return None
        try:
            payload = entry["payload"]
            points = payload["hourly"]
            if not isinstance(points, list) or not 1 <= len(points) <= 400:
                return None
            last = 0
            for point in points:
                stamp = timestamp(point["timestamp"])
                if stamp is None or stamp % 3600 or stamp <= last or values(point) != {field: point[field] for field in FIELDS}:
                    return None
                last = stamp
            current = payload.get("current")
            if current is not None and (timestamp(current["timestamp"]) is None or values(current) != {field: current[field] for field in FIELDS}):
                return None
            if not has_values(points):
                return None
        except (KeyError, TypeError, ValueError):
            return None
        return entry

    def _write(self, name, value):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=self.directory, prefix=".gfs-", delete=False) as file:
                temporary = file.name
                json.dump(value, file, allow_nan=False)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.directory / name)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    def _result(self, entry, now):
        failure = self._read("failure-v1.json") or {}
        retry_at = number(failure.get("retry_at"))
        if entry and 0 <= now - entry["fetched_at"] <= MAX_FORECAST_AGE:
            hourly, extended = rolling_windows(entry["payload"], now)
            if has_values(hourly) or has_values(extended):
                failures = number(failure.get("failures"))
                return ForecastResult(
                    entry["payload"], entry["fetched_at"], now - entry["fetched_at"] >= TTL,
                    refresh_failed=failures is not None and failures > 0,
                    retry_at=retry_at,
                )
        return ForecastResult(retry_at=retry_at)

    def _diagnostic(self, event, mode, outcome, started, *, error=None, cache_age_before=None):
        now = self.clock()
        entry = self._entry()
        current = entry["payload"].get("current") if entry else None
        def iso(stamp):
            return datetime.fromtimestamp(stamp, timezone.utc).isoformat() if number(stamp) is not None and 946684800 <= stamp <= 4102444800 else None
        failure = self._read("failure-v1.json") or {}
        category, reason = failure_details(error) if error is not None else (None, None)
        record = {
            "event": event, "mode": mode, "outcome": outcome,
            "duration_ms": round((self.monotonic() - started) * 1000, 1),
            "cache_age_before_seconds": cache_age_before,
            "retrieved_at": iso(entry["fetched_at"]) if entry else None,
            "cache_age_seconds": round(now - entry["fetched_at"], 1) if entry else None,
            "current_valid_at": iso(current["timestamp"]) if current else None,
            "current_age_seconds": round(now - current["timestamp"], 1) if current else None,
            "retry_at": iso(number(failure.get("retry_at")) or None),
            "failure_category": category, "reason": reason,
        }
        LOG.log(logging.WARNING if error is not None or outcome == "timeout" else logging.INFO,
                "Activity forecast %s", json.dumps(record, sort_keys=True))

    def _backoff(self, now):
        failure = self._read("failure-v1.json") or {}
        retry = number(failure.get("retry_at"))
        return retry is not None and retry > now

    @staticmethod
    def _needs_sync(result, now):
        return (result.payload is None or now - result.fetched_at > WARNING_AGE
                or not current_is_usable(result.payload, now))

    def _needs_refresh(self, result, now):
        return result.stale or self._needs_sync(result, now)

    def get(self):
        now = self.clock()
        entry = self._entry()
        result = self._result(entry, now)
        # An in-flight fetch also writes a retry cooldown. A synchronous
        # visitor must first check/wait on its lock, rather than mistaking
        # that cooldown for a completed failure. Recheck backoff under lock.
        if not self._needs_refresh(result, now) or (self._backoff(now) and not self._needs_sync(result, now)):
            return result
        lock = None
        mode = "synchronous" if self._needs_sync(result, now) else "background"
        waiting_since = self.monotonic()
        contended = False
        try:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            lock = (self.directory / "refresh.lock").open("a+b")
            # Routine warm requests never wait. Requests needing current data
            # can wait briefly for the worker already refreshing it. The wait
            # uses monotonic time and never starts a competing upstream call.
            deadline = self.monotonic() + (LOCK_WAIT if self._needs_sync(result, now) else 0)
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    contended = True
                    now = self.clock()
                    result = self._result(self._entry(), now)
                    remaining = deadline - self.monotonic()
                    if not self._needs_refresh(result, now) or remaining <= 0:
                        lock.close()
                        outcome = "peer_refreshed" if not self._needs_refresh(result, now) else "timeout" if mode == "synchronous" else "busy"
                        self._diagnostic("lock", mode, outcome, waiting_since)
                        return result
                    self.sleep(min(LOCK_POLL, remaining))
        except OSError as error:
            if lock:
                lock.close()
            self._diagnostic("lock", mode, "unavailable", waiting_since, error=error)
            return result
        if contended:
            self._diagnostic("lock", mode, "acquired", waiting_since)
        # A worker may have refreshed between our read and lock acquisition.
        now = self.clock()
        result = self._result(self._entry(), now)
        if not self._needs_refresh(result, now) or self._backoff(now):
            lock.close()
            return result
        if not self._needs_sync(result, now):
            result.refresh = PendingRefresh(self, lock)
            return result
        self._refresh(lock)
        return self._result(self._entry(), self.clock())

    def _refresh(self, lock, mode="synchronous"):
        started = self.monotonic()
        before = self._entry()
        cache_age_before = round(self.clock() - before["fetched_at"], 1) if before else None
        failure_error = None
        try:
            # Establish shared retry state before touching the network. If the
            # directory is unwritable, do not fetch on every visitor's request.
            # A worker dying during a fetch also leaves a brief shared cooldown.
            failure = self._read("failure-v1.json") or {}
            self._write("failure-v1.json", {"failures": failure.get("failures", 0), "retry_at": self.clock() + 60})
            payload = self.fetch()
            now = self.clock()
            hourly, extended = rolling_windows(payload, now)
            if not has_values(hourly):
                raise ValueError("Response has no forward hourly coverage")
            previous = self._result(self._entry(), now).payload
            if previous and payload["hourly"][-1]["timestamp"] < extended[-1]["timestamp"] <= previous["hourly"][-1]["timestamp"]:
                raise ValueError("Truncated response would discard usable extended coverage")
            self._write("gfs-v1.json", {"version": 1, "fetched_at": self.clock(), "payload": payload})
            # Forecasts remain independently useful, but repeated requests must
            # not hammer a provider returning missing/expired current data.
            if not current_is_usable(payload, self.clock()):
                raise ValueError("Response has no usable current estimate")
            self._write("failure-v1.json", {"failures": 0, "retry_at": 0})
        except (requests.RequestException, OSError, ValueError, TypeError, KeyError) as error:
            failure_error = error
            failure = self._read("failure-v1.json") or {}
            count = failure.get("failures", 0)
            count = min(5, max(0, count)) + 1 if isinstance(count, int) else 1
            delay = min(900, 60 * 2 ** (count - 1))
            # Honour a server Retry-After while limiting prolonged lockout.
            response = getattr(error, "response", None)
            header = response.headers.get("Retry-After") if response is not None else None
            if header:
                try:
                    requested = float(header) if header.strip().isdigit() else parsedate_to_datetime(header).timestamp() - self.clock()
                    delay = max(delay, min(86400, requested))
                except (ValueError, TypeError, OverflowError):
                    pass
            try:
                self._write("failure-v1.json", {"failures": count, "retry_at": self.clock() + delay})
            except OSError:
                LOG.warning("Activity forecast cache is not writable", exc_info=False)
        finally:
            lock.close()
            self._diagnostic("refresh", mode, "failure" if failure_error is not None else "success",
                             started, error=failure_error, cache_age_before=cache_age_before)
