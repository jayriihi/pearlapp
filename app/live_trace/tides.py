"""Bermuda civil days, NOAA predictions and local astronomical events."""
from bisect import bisect_right
from datetime import datetime, time, timedelta, timezone
import fcntl
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from scipy.interpolate import PchipInterpolator

from app.modules import tidal_data_retrieval as noaa

BDA = ZoneInfo("Atlantic/Bermuda")
DAY = timedelta(days=1)
STATION = 2695540
LIMIT = 30
STEP = 900
FOOT = 0.3048
STRENGTHS = ("very weak", "weak", "moderate", "strong", "very strong", "extreme")


def midnight(day):
    return datetime.combine(day, time.min, BDA)


def sky(day):
    import astronomy as astro

    def instant(dt):
        utc = dt.astimezone(timezone.utc)
        return astro.Time.Make(utc.year, utc.month, utc.day, utc.hour, utc.minute, 0)

    def stamp(value):
        return value.Utc().replace(tzinfo=timezone.utc).timestamp()

    start = instant(midnight(day))
    noon = instant(datetime.combine(day, time(12), BDA))
    observer = astro.Observer(32.3734, -64.7033, 0)
    sun = [round(stamp(astro.SearchRiseSet(astro.Body.Sun, observer, direction, start, 1)))
           for direction in (astro.Direction.Rise, astro.Direction.Set)]
    event = astro.SearchMoonQuarter(start)
    phase = astro.MoonPhase(noon)
    fraction = astro.Illumination(astro.Body.Moon, noon).phase_fraction
    growing = phase < 180
    label = "Towards neap tides" if phase % 180 < 90 else "Towards spring tides"
    if stamp(event.time) < midnight(day + DAY).timestamp():
        fraction = (0, 0.5, 1, 0.5)[event.quarter]
        growing = (None, True, None, False)[event.quarter]
        label = ("No moon · Spring tides", "Neap tides", "Spring tides", "Neap tides")[event.quarter]
    return dict(sun=sun, moon=dict(fraction=fraction, growing=growing, label=label))


def fetch(today):
    # NOAA accepts UTC dates. Include both adjacent nights and the sample before midnight.
    first, last = today - DAY, today + (LIMIT + 2) * DAY
    detail = noaa.get_detailed_tide_predictions(STATION, first, last)
    peaks = noaa.fetch_hilo_tide_predictions(STATION, first, last)
    return dict(day=today.isoformat(),
                samples=[[int(t.timestamp()), float(v)] for t, v in zip(detail.t, detail.v)],
                events=[[int(t.timestamp()), float(v), kind] for t, v, kind in zip(peaks.t, peaks.v, peaks.type)])


def validate(data, today):
    samples, events = data["samples"], data["events"]
    if not all(math.isfinite(row[0]) and math.isfinite(row[1]) for row in samples + events):
        raise ValueError("Invalid prediction")
    if any(b[0] - a[0] != STEP for a, b in zip(samples, samples[1:])):
        raise ValueError("Incomplete NOAA series")
    if any(row[2] not in ("H", "L") for row in events) or any(
            b[0] <= a[0] or b[2] == a[2] or b[0] - a[0] > 12 * 3600
            for a, b in zip(events, events[1:])):
        raise ValueError("Invalid tide events")
    start = midnight(today).timestamp()
    end = midnight(today + (LIMIT + 1) * DAY).timestamp()
    if samples[0][0] > start - STEP or samples[-1][0] < end + STEP or events[0][0] >= start or events[-1][0] < end:
        raise ValueError("Insufficient coverage")
    times = [row[0] for row in samples]
    for t, height, _ in events:
        i = bisect_right(times, t)
        if 0 < i < len(times) and abs(samples[i-1][1] - height) > 0.025:
            raise ValueError("Inconsistent NOAA heights")
    return data


def predictions(directory, today):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    cache = directory / "bermuda-v1.json"
    with (directory / "refresh.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = json.loads(cache.read_text())
            if data["day"] == today.isoformat():
                return validate(data, today)
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            pass
        data = validate(fetch(today), today)
        with NamedTemporaryFile(mode="w", dir=directory, delete=False) as tmp:
            json.dump(data, tmp, separators=(",", ":"), allow_nan=False)
        os.replace(tmp.name, cache)
        return data


def day_data(data, day, now):
    start, end = (int(midnight(d).timestamp()) for d in (day, day + DAY))
    samples = [row for row in data["samples"] if start - STEP <= row[0] <= end + STEP]
    events = data["events"]
    # Preserve the original backward difference, in metres per hour, at each sample.
    flow = []
    for (a, old), (b, new) in zip(samples, samples[1:]):
        if b <= end:
            slope = (new - old) / (15 * 60) * 3600
            flow.append([b, slope, STRENGTHS.index(noaa.classify_flow_strength(slope))])
    # Insert authoritative extrema into the height curve only. Shape-preserving
    # interpolation avoids overshoot between samples and retains negative lows.
    points = dict(samples)
    points.update((t, v) for t, v, _ in events if start - STEP <= t <= end + STEP)
    times = sorted(points)
    curve = PchipInterpolator(times, [points[t] / FOOT for t in times])
    grid = sorted(set(range(start, end + 1, 60)) | {t for t in times if start <= t <= end})
    heights = [[t, round(float(v), 4)] for t, v in zip(grid, curve(grid))]
    daily = [[t, v / FOOT, kind] for t, v, kind in events if start <= t < end]
    times = [row[0] for row in events]
    first = bisect_right(times, start) - 1
    last = bisect_right(times, end) + 1
    surrounding = [[t, v / FOOT, kind] for t, v, kind in events[first:last]]
    ticks = [[int(datetime.combine(day, time(hour), BDA).timestamp()), f"{hour:02}"]
             for hour in (0, 6, 12, 18)] + [[end, "24"]]
    return dict(start=start, end=end, now=now.timestamp() if start <= now.timestamp() < end else None,
                heights=heights, events=daily, surrounding=surrounding, flow=flow, ticks=ticks,
                **sky(day))
