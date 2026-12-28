"""Read-only presentation adapter. The production acquisition code is unchanged."""
from datetime import datetime, timezone
import math

import pandas as pd

from app.modules import wind_data_functionsc as wind

INTERVAL = 300
STALE_SECONDS = 360
FUTURE_TOLERANCE = 120


def number(value, direction=False):
    try:
        if isinstance(value, bool):
            return None
        result = float(value)
        if not math.isfinite(result) or result < 0 or (direction and result > 360):
            return None
        return result % 360 if direction else result
    except (ValueError, TypeError, OverflowError):
        return None


def epoch(value):
    """Sheet wall time belongs to Bermuda, never the Python server's timezone."""
    try:
        stamp = pd.Timestamp(value)
        if pd.isna(stamp):
            return None
        stamp = stamp.to_pydatetime()
        if stamp.tzinfo is None:
            stamp = wind.bda_tz.localize(stamp, is_dst=None)
        return int(stamp.astimezone(timezone.utc).timestamp())
    except Exception:
        return None


def circular_mean(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    x = sum(math.cos(math.radians(v)) for v in values)
    y = sum(math.sin(math.radians(v)) for v in values)
    if math.hypot(x, y) / len(values) < 1e-6:
        return None
    return math.degrees(math.atan2(y, x)) % 360


def normalize(frame):
    records = {}
    # Duplicate timestamps deterministically retain the first published row.
    for row in frame.to_dict("records"):
        stamp = epoch(row.get("Date/Time"))
        if stamp is not None and stamp not in records:
            records[stamp] = {"timestamp": stamp,
                              "speed": number(row.get("wind_spd")),
                              "gust": number(row.get("wind_max")),
                              "direction": number(row.get("wind_dir"), direction=True)}
    return sorted(records.values(), key=lambda item: item["timestamp"])


def with_gaps(records, interval=INTERVAL):
    result = []
    for row in records:
        if result and row["timestamp"] - result[-1]["timestamp"] > interval * 1.5:
            result.append({"timestamp": result[-1]["timestamp"] + interval,
                           "speed": None, "gust": None, "direction": None})
        result.append(dict(row))
    return result


def summarize(records, hours, now):
    empty = {"status": "unavailable", "message": "Wind data currently unavailable for this station.",
             "observed_at": None, "current": None, "points": [], "mean": None,
             "peak": None, "minimum": None, "mean_direction": None, "trend": None,
             "coverage": 0, "expected": hours * 12, "interval_seconds": INTERVAL}
    if not records:
        return empty
    newest = records[-1]
    # Do not silently promote an older row when the newest publication is invalid.
    if newest["timestamp"] > now + FUTURE_TOLERANCE or newest["speed"] is None:
        return {**empty, "message": "Latest station publication is invalid; please refresh later."}
    boundary = newest["timestamp"]
    rows = [p for p in records if boundary - hours * 3600 <= p["timestamp"] <= boundary]
    recent = [p for p in records if boundary - 3600 < p["timestamp"] <= boundary]
    complete = [p for p in recent if p["speed"] is not None and p["direction"] is not None]
    if wind.is_stale_wind([p["speed"] for p in complete], [p["direction"] for p in complete]):
        return {**empty, "message": "Station readings appear flatlined; live data is unavailable."}
    selected = [p for p in rows if p["timestamp"] > boundary - hours * 3600]
    speeds = [p["speed"] for p in selected if p["speed"] is not None]
    gusts = [p["gust"] for p in selected if p["gust"] is not None]
    stale = now - boundary >= STALE_SECONDS
    windows = [[p for p in records if boundary - end < p["timestamp"] <= boundary - start
                and p["speed"] is not None] for start, end in [(0, 900), (900, 1800)]]
    trend = None
    if not stale and all(len(window) == 3 and window[-1]["timestamp"] - window[0]["timestamp"] >= INTERVAL * 1.6
                         and all(b["timestamp"] - a["timestamp"] <= INTERVAL * 1.5 for a, b in zip(window, window[1:]))
                         for window in windows):
        trend = round(sum(p["speed"] for p in windows[0]) / 3 - sum(p["speed"] for p in windows[1]) / 3, 1)
    return {**empty, "status": "stale" if stale else "live",
            "message": "Readings are stale. Forecast hidden until fresh observations return." if stale else "",
            "observed_at": boundary, "current": dict(newest), "points": with_gaps(rows),
            "mean": round(sum(speeds) / len(speeds), 1) if speeds else None,
            "peak": max(gusts) if gusts else None, "minimum": min(speeds) if speeds else None,
            "mean_direction": circular_mean([p["direction"] for p in selected]),
            "trend": trend, "coverage": len(speeds)}


def read_station(station, hours, *, clock=None):
    clock = clock or (lambda: datetime.now(timezone.utc).timestamp())
    try:
        frame = wind.fetch_sheet_csv(wind.get_station_sheet(station), num_rows=wind.DASHBOARD_NUM_ROWS)
        return summarize(normalize(frame), hours, clock())
    except Exception:
        return summarize([], hours, clock())
