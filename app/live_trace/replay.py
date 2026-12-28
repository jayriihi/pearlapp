"""Historical reports. All elapsed-time arithmetic uses UTC seconds."""
from datetime import datetime, timedelta, timezone
from math import isfinite
import re
from statistics import mean
from zoneinfo import ZoneInfo

from app.live_trace import data
from app.modules import wind_data_functionsc as wind
from app.modules import tidal_data_retrieval as noaa

BDA = ZoneInfo("Atlantic/Bermuda")
MAX_MINUTES = 12 * 60 + 55
STATION_LABELS = {key: info["label"] for key, info in wind.STATIONS.items()}
STATION_LABELS.update(pearl="Pearl Island", model="Crescent model")


def local(stamp):
    return datetime.fromtimestamp(stamp, BDA)


def valid_wall(start):
    try:
        return datetime.strptime(start, "%Y-%m-%dT%H:%M").strftime("%Y-%m-%dT%H:%M") == start
    except ValueError:
        return False


def parse(start, duration, fold="0"):
    if not valid_wall(start):
        raise ValueError("Choose a Bermuda date and start time.")
    wall = datetime.fromisoformat(start)
    if fold not in ("0", "1") or not 1900 <= wall.year <= 2100:
        raise ValueError("Choose a valid start time.")
    instant = wall.replace(tzinfo=BDA, fold=int(fold))
    if local(instant.timestamp()).replace(tzinfo=None) != wall:
        raise ValueError("This time is skipped when Bermuda clocks change.")
    if instant.fold and not local(instant.timestamp()).fold:
        raise ValueError("Choose a valid start time.")
    if not re.fullmatch(r"\d{1,2}:[0-5]\d", duration):
        raise ValueError("Enter a duration in hours and minutes.")
    hours, minutes = map(int, duration.split(":"))
    total = hours * 60 + minutes
    if not 1 <= total <= MAX_MINUTES:
        raise ValueError("Choose a duration from 1 minute to 12 hours 55 minutes.")
    return int(instant.timestamp()), total


def history(station, now):
    frame = wind.fetch_sheet_csv(wind.get_station_sheet(station), num_rows=wind.SESSION_NUM_ROWS)
    return [point for point in data.normalize(frame) if point["timestamp"] <= now]


def summarize(records, start, end):
    # A report closes its sampling window. Match Live Winds' (start, end] convention.
    rows = [p for p in records if start < p["timestamp"] <= end]
    speeds = [p for p in rows if p["speed"] is not None]
    if not speeds:
        return None
    gusts = [p for p in rows if p["gust"] is not None]
    directions = [p["direction"] for p in speeds if p["speed"] > 0]
    # Use the station’s reporting cadence, which can be offset from the hour.
    offset = rows[0]["timestamp"] % data.INTERVAL
    expected = (end - offset) // data.INTERVAL - (start - offset) // data.INTERVAL
    missing = (len(speeds) < expected or len(gusts) < len(rows)
               or any(p["direction"] is None for p in speeds)
               or any(b["timestamp"] - a["timestamp"] > data.INTERVAL * 1.5
                      for a, b in zip(rows, rows[1:])))
    trend = None
    if end - start >= 1800:
        windows = [[p for p in speeds if left < p["timestamp"] <= left + 900]
                   for left in (start, end - 900)]
        if all(len(w) == 3 and all(b["timestamp"] - a["timestamp"] == data.INTERVAL
                                    for a, b in zip(w, w[1:])) for w in windows):
            first, last = (mean(p["speed"] for p in w) for w in windows)
            trend = round(last - first, 1)
    return dict(start=start, end=end, points=data.with_gaps(rows), missing=missing, trend=trend,
                mean=round(mean(p["speed"] for p in speeds), 1),
                direction=data.circular_mean(directions),
                low=min(speeds, key=lambda p: p["speed"]),
                peak=max(gusts, key=lambda p: p["gust"], default=None))


def tide_summary(start, end):
    # Request UTC dates on either side so the predictions bracket the entire trip.
    first = datetime.fromtimestamp(start, timezone.utc).date() - timedelta(days=1)
    last = datetime.fromtimestamp(end, timezone.utc).date() + timedelta(days=1)
    frame = noaa.fetch_hilo_tide_predictions(2695540, first, last)
    events = sorted((p.t.timestamp(), p.type) for p in frame.itertuples() if isfinite(p.v))
    if len(events) != len(frame) or any(not isfinite(stamp) for stamp, _ in events):
        return None
    if (not events or events[0][0] >= start or events[-1][0] <= end
            or any(kind not in ("H", "L") for _, kind in events)
            or any(a[1] == b[1] or not 0 < b[0] - a[0] <= 43200
                   for a, b in zip(events, events[1:]))):
        return None
    previous = max(p for p in events if p[0] <= start)
    following = min(p for p in events if p[0] > end)
    turns = [p for p in events if start <= p[0] <= end]
    phases = ["Rising" if previous[1] == "L" else "Falling"]
    for stamp, kind in turns:
        if start < stamp < end:
            phases.append("rising" if kind == "L" else "falling")

    def describe(event):
        stamp, kind = event
        dt = local(stamp)
        label = dt.strftime("%H:%M" if dt.date() == local(start).date() else "%d %b %H:%M")
        return ("High" if kind == "H" else "Low", label)

    return dict(turns=[describe(p) for p in turns], phase=" then ".join(phases),
                previous=describe(previous), following=describe(following))
