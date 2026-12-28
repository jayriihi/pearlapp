"""Provider contract and synthetic local development data. No forecast HTTP client."""
from typing import Protocol
from copy import deepcopy
import math
from threading import RLock

from app.live_trace.data import number


class ForecastProvider(Protocol):
    def forecast(self, station: str, start: int, end: int, now: float, resolution: int) -> dict: ...


class SimulatedProvider:
    def forecast(self, station, start, end, now, resolution):
        # UTC-aligned model times, independent of station measurements. Include
        # bracketing native points, even when none falls inside a short horizon.
        first = math.floor(start / resolution) * resolution
        last = math.ceil(end / resolution) * resolution
        phase = {"pearl": 0, "nmb": 0.6, "crescent": 1.1, "model": 1.5}[station]
        points = []
        for stamp in range(first, last + 1, resolution):
            angle = stamp / 3600 / 3 + phase
            speed = round(15 + 3 * math.sin(angle), 1)
            points.append({"timestamp": stamp, "speed": speed,
                           "gust": round(speed + 4 + math.cos(angle), 1),
                           "direction": (350 + 30 * math.sin(angle / 2)) % 360})
        return {"provider": "Local simulation", "model": "Synthetic hourly scenario",
                "station": station, "simulated": True, "issued_at": int(now // 3600) * 3600,
                "retrieved_at": now, "expires_at": now + 3600,
                "resolution_seconds": resolution, "units": "kt", "points": points}


def interpolate(points, stamp):
    """Only interpolate within supplied coverage; never extrapolate or fill gaps."""
    for point in points:
        if point["timestamp"] == stamp:
            return {**point, "native": True}
    for left, right in zip(points, points[1:]):
        if left["timestamp"] < stamp < right["timestamp"]:
            ratio = (stamp - left["timestamp"]) / (right["timestamp"] - left["timestamp"])
            result = {"timestamp": stamp, "native": False}
            for field in ["speed", "gust", "direction"]:
                a, b = left[field], right[field]
                if a is None or b is None:
                    result[field] = None
                elif field == "direction":
                    delta = (b - a + 540) % 360 - 180
                    result[field] = None if abs(delta) == 180 else (a + delta * ratio) % 360
                else:
                    result[field] = a + (b - a) * ratio
            return result
    return None


def prepare(payload, station, start, end, now, max_age=3 * 3600):
    """Fail closed for stale, mismatched, malformed or incomplete model coverage."""
    if not isinstance(payload, dict) or payload.get("station") != station or payload.get("units") != "kt":
        return None
    for field in ["issued_at", "retrieved_at", "expires_at", "resolution_seconds"]:
        if number(payload.get(field)) is None:
            return None
    if not 0 < payload["resolution_seconds"] <= 86400:
        return None
    if not (-120 <= now - payload["issued_at"] <= max_age and
            -120 <= now - payload["retrieved_at"] <= max_age and payload["expires_at"] > now):
        return None
    raw = payload.get("points")
    if not isinstance(raw, list) or not 2 <= len(raw) <= 1000:
        return None
    points = []
    for row in raw:
        if not isinstance(row, dict) or number(row.get("timestamp")) is None:
            return None
        stamp = row["timestamp"]
        if points and (stamp <= points[-1]["timestamp"] or
                       stamp - points[-1]["timestamp"] > payload["resolution_seconds"] * 1.01):
            return None
        points.append({"timestamp": stamp, "speed": number(row.get("speed")),
                       "gust": number(row.get("gust")), "direction": number(row.get("direction"), True)})
    beginning, ending = interpolate(points, start), interpolate(points, end)
    if not beginning or not ending or any(p["speed"] is None for p in points):
        return None
    plotted = [beginning] + [{**p, "native": True} for p in points if start < p["timestamp"] < end] + [ending]
    return {**payload, "points": points, "plot_points": plotted, "start": start, "end": end}


class ForecastCache:
    """Normal cached reads for pages and refreshes; no force-refresh operation.

    Prototype process-local storage. A future shared WG cache can replace this
    adapter without adding any manual-refresh API call to a provider.
    """
    def __init__(self):
        self.default_provider = SimulatedProvider()
        self._entries = {}
        self._lock = RLock()

    def clear(self):
        with self._lock:
            self._entries.clear()

    def get(self, provider, station, start, end, now, resolution, horizon):
        key = (id(provider), station, resolution)
        with self._lock:
            entry = self._entries.get(key)
            if entry and entry[0] is provider and entry[1] <= now < entry[2]:
                return prepare(entry[3], station, start, end, now) if entry[3] else None
            # Request coverage for every view plus an hour of boundary movement.
            # Repeated pulls and changing history periods reuse the same snapshot.
            payload = None
            try:
                raw = provider.forecast(station, start, start + horizon + 3600, now, resolution)
                if isinstance(raw, dict) and raw.get("simulated") is True and prepare(raw, station, start, end, now):
                    payload = deepcopy(raw)
            except Exception:
                pass
            if len(self._entries) >= 32:
                self._entries.pop(next(iter(self._entries)))
            deadline = min(payload["expires_at"], now + 3600) if payload else now + 60
            self._entries[key] = (provider, now, deadline, payload)
            return prepare(payload, station, start, end, now) if payload else None
