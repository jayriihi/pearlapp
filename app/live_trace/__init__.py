"""Opt-in Live Trace preview; no changes to the production dashboard contracts."""
from datetime import datetime, timezone
from ipaddress import ip_address
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

from flask import Blueprint, abort, current_app, jsonify, make_response, redirect, render_template, request, url_for

from app.live_trace.data import read_station
from app.live_trace.forecast import ForecastCache, SimulatedProvider
from app.live_trace.windguru import WindguruCache, Policy
from app.modules import tide_now, wind_data_functionsc as wind

bp = Blueprint("live_trace", __name__, url_prefix="/live-trace")


def local_simulation_allowed():
    host = request.host.split(":")[0] if not request.host.startswith("[") else request.host[1:].split("]")[0]
    local = host == "localhost" or host.endswith((".local", ".localhost"))
    try:
        local = local or ip_address(host).is_private or ip_address(host).is_loopback
    except ValueError:
        pass
    return local and current_app.config["NAVIGATION_ENV"] == "development"


def production_release():
    return (current_app.config.get("LIVE_TRACE_DEFAULT", False)
            and current_app.config.get("LIVE_TRACE_ENABLED", False)
            and current_app.config["NAVIGATION_ENV"] == "production")


def pwa_available():
    return local_simulation_allowed() or production_release()


@bp.before_request
def enabled():
    if not current_app.config.get("LIVE_TRACE_ENABLED", False):
        abort(404)


@bp.context_processor
def prototype_pwa_context():
    release = production_release()
    app_key = "pearl" if release else "live-trace"
    return {"prototype_pwa": pwa_available(), "public_release": release,
            "trace_pwa_scope": "/" if release else "/live-trace/",
            "trace_manifest_url": url_for("installation_manifest") if release else url_for("live_trace.manifest"),
            "prototype_installation": {
                "app": app_key, "apps": {app_key: {
                    "name": "Live Winds", "url": url_for("live_trace.page", hours=1),
                    "icon": url_for("static", filename="icons/pearl-app-192.png")}}},
            "prototype_analytics_url": url_for("live_trace.analytics_preferences")}


@bp.get("/manifest.webmanifest")
def manifest():
    if not pwa_available():
        abort(404)
    response = jsonify({
        "name": "Live Winds", "short_name": "Live Winds", "id": "/live-trace/",
        "start_url": "/live-trace/1", "scope": "/live-trace/", "display": "standalone",
        "theme_color": "#0b2738", "background_color": "#092131",
        "icons": [
            {"src": "/static/icons/pearl-app-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/static/icons/pearl-app-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/static/icons/pearl-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    })
    response.mimetype = "application/manifest+json"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@bp.get("/analytics-preferences")
def analytics_preferences():
    if not pwa_available():
        abort(404)
    destination = request.args.get("return_to", "/live-trace/1")
    try:
        decoded = unquote(destination)
        parsed = urlsplit(decoded)
        if (parsed.scheme or parsed.netloc or not decoded.startswith("/") or decoded.startswith("//")
                or "\\" in decoded or any(ord(char) < 32 for char in decoded)
                or parsed.path not in {"/live-trace/1", "/live-trace/3", "/live-trace/8"}):
            destination = "/live-trace/1"
    except ValueError:
        destination = "/live-trace/1"
    response = make_response(render_template("live_trace/analytics_preferences.html", return_to=destination))
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


def view_config(hours, observations_only=False):
    if hours not in (1, 3, 8):
        abort(404)
    station = wind.resolve_station_key(request.args.get("station"))
    observation = read_station(station, hours, clock=lambda: datetime.now(timezone.utc).timestamp())
    now = datetime.now(timezone.utc).timestamp()
    resolution_key = request.args.get("forecast_resolution", current_app.config["LIVE_TRACE_FORECAST_RESOLUTION"])
    if resolution_key not in ("1h", "2h", "off"):
        resolution_key = "1h"
    horizon = current_app.config["LIVE_TRACE_FORECAST_MINUTES"][hours]
    forecast, forecast_status = None, "unavailable"
    if station != "pearl":
        forecast_status = "unsupported_station"
    if not observations_only and observation["status"] == "live" and resolution_key != "off":
        start = observation["observed_at"]
        try:
            if station == "pearl" and current_app.config["LIVE_TRACE_WG_ENABLED"]:
                policy = Policy(interval=current_app.config["LIVE_TRACE_WG_INTERVAL"],
                                freshness=current_app.config["LIVE_TRACE_WG_FRESHNESS"],
                                expiration=current_app.config["LIVE_TRACE_WG_EXPIRATION"],
                                max_run_age=current_app.config["LIVE_TRACE_WG_MAX_RUN_AGE"])
                cache = WindguruCache(current_app.config["LIVE_TRACE_WG_CACHE_DIR"],
                                      os.environ.get("WG_API_KEY", ""), policy=policy)
                forecast, forecast_status = cache.get(start, start + horizon * 60)
            elif current_app.config["LIVE_TRACE_SIMULATED_FORECAST"] and local_simulation_allowed():
                cache = current_app.extensions["live_trace_forecast_cache"]
                provider = current_app.config.get("LIVE_TRACE_FORECAST_PROVIDER") or cache.default_provider
                forecast = cache.get(provider, station, start, start + horizon * 60, now,
                                     3600 if resolution_key == "1h" else 7200,
                                     max(current_app.config["LIVE_TRACE_FORECAST_MINUTES"].values()) * 60)
                forecast_status = "simulation" if forecast else "unavailable"
        except Exception:
            pass  # Optional forecast failure cannot affect observations or navigation.
    elif observation["status"] != "live":
        forecast_status = "stale_observation"
    labels = {"pearl": "Pearl Island", **{k: v["label"] for k, v in wind.STATIONS.items() if k != "pearl"}}
    config = {"station": station, "hours": hours, "server_time": now, "observation": observation,
              "forecast": forecast, "forecast_status": forecast_status,
              "forecast_minutes": horizon, "resolution": resolution_key,
              "modeled": station == "model", "tide_url": "/live-trace/tide",
              "refresh_url": url_for("live_trace.snapshot", hours=hours, station=station,
                                     forecast_resolution=resolution_key)}
    return config, labels


@bp.get("/data/<int:hours>")
def snapshot(hours):
    config, _ = view_config(hours)
    response = jsonify(config)
    if config["observation"]["status"] == "unavailable":
        response.status_code = 503
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@bp.get("/<int:hours>")
def page(hours, development=False):
    config, labels = view_config(hours)
    station, resolution_key, forecast = config["station"], config["resolution"], config["forecast"]
    template = "live_trace/development.html" if development else "live_trace/page.html"
    response = make_response(render_template(template, config=config,
                             stations=labels, station=station, hours=hours,
                             local_simulation=local_simulation_allowed(),
                             return_url=url_for("live_trace.page", hours=hours, station=station,
                                                forecast_resolution=resolution_key),
                             forecast_issued_at=datetime.fromtimestamp(forecast["issued_at"], timezone.utc).isoformat()
                                                if development and forecast else None))
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@bp.get("/development")
def development():
    """Local development notes/controls, with the same read-only preview data."""
    if not local_simulation_allowed():
        abort(404)
    hours = request.args.get("return_hours", 1, type=int)
    return page(hours if hours in (1, 3, 8) else 1, development=True)


@bp.get("/direction-data/<int:hours>")
def direction_snapshot(hours):
    config, _ = view_config(hours, observations_only=True)
    response = jsonify(config)
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.get("/direction-history")
def direction_history():
    history_hours = request.args.get("hours", 3, type=int)
    if history_hours not in (1, 3, 8):
        history_hours = 3
    config, labels = view_config(history_hours, observations_only=True)
    station = config["station"]
    return_hours = request.args.get("return_hours", 1, type=int)
    if return_hours not in (1, 3, 8):
        return_hours = 1
    config["refresh_url"] = url_for("live_trace.direction_snapshot", hours=history_hours,
                                    station=station, forecast_resolution=config["resolution"])
    response = make_response(render_template("live_trace/direction_history.html", config=config,
                             station=station, station_label=labels[station], stations=labels,
                             hours=return_hours, history_hours=history_hours,
                             local_simulation=local_simulation_allowed(),
                             return_url=url_for("live_trace.page", hours=return_hours,
                                                station=station, forecast_resolution=config["resolution"])))
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


def navigation_context():
    hours = request.args.get("hours", 1, type=int)
    if hours not in (1, 3, 8):
        hours = 1
    station = wind.resolve_station_key(request.args.get("station"))
    resolution = request.args.get("forecast_resolution", "1h")
    if resolution not in ("1h", "2h", "off"):
        resolution = "1h"
    return hours, station, resolution


def selected_tide_date(value):
    from datetime import date
    from app.live_trace import tides

    today = datetime.now(tides.BDA).date()
    try:
        selected = date.fromisoformat(value)
    except ValueError:
        return today
    return selected if today <= selected <= today + tides.LIMIT * tides.DAY else today


@bp.get("/map")
def wind_map():
    from app.wind_map_config import PEARL_STATION
    from app.wind_map_observation import POLL_SECONDS, STALE_SECONDS

    if not pwa_available():
        abort(404)
    hours, station, resolution = navigation_context()
    history = url_for("live_trace.page", hours=hours, station=station, forecast_resolution=resolution)
    destination = history
    tide_date = None
    if "tide_date" in request.args:
        tide_date = selected_tide_date(request.args["tide_date"])
        destination = url_for("live_trace.tides_page", date=tide_date, hours=hours,
                              station=station, forecast_resolution=resolution)
    response = make_response(render_template("wind_map.html", station=PEARL_STATION,
        satellite="balanced10", trace_return=destination, trace_history=history,
        nav_station=station, hours=hours, config={"resolution": resolution}, tide_date=tide_date,
        poll_seconds=POLL_SECONDS, stale_seconds=STALE_SECONDS))
    response.headers.update({"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"})
    return response


@bp.get("/tides")
def tides_page():
    from datetime import date, timedelta
    from app.live_trace import tides

    now = datetime.now(tides.BDA)
    today = now.date()
    latest = today + timedelta(days=tides.LIMIT)
    try:
        day = date.fromisoformat(request.args.get("date", today.isoformat()))
    except ValueError:
        abort(400)
    if not today <= day <= latest:
        abort(400)
    hours, station, resolution = navigation_context()
    directory = current_app.config.get("LIVE_TRACE_TIDES_CACHE_DIR", Path(current_app.instance_path) / "live-trace-tides")
    try:
        data = tides.predictions(directory, today)
        chart = tides.day_data(data, day, datetime.now(tides.BDA))
    except (OSError, ValueError, TypeError, KeyError, IndexError, ImportError, tides.noaa.NoTideDataError):
        current_app.logger.exception("Live Trace tide predictions unavailable")
        chart = None
    response = make_response(render_template("live_trace/tides.html", chart=chart, day=day,
        today=today, tomorrow=today + tides.DAY, latest=latest, hours=hours, station=station,
        config={"resolution": resolution}, local_simulation=local_simulation_allowed()))
    response.headers.update({"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"})
    return response


@bp.get("/tide")
def tide():
    try:
        result = tide_now.get_tide_data_for_now()
        stamp, state = result[4], result[5]
        if state not in ("H", "L"):
            raise ValueError("Invalid next tide")
        # The existing NOAA helper returns Bermuda wall time.
        if stamp.tzinfo is None:
            stamp = wind.bda_tz.localize(stamp, is_dst=None)
        payload = {"status": "ok", "timestamp": stamp.timestamp(),
                   "state": "High tide" if state == "H" else "Low tide"}
        status = 200
    except Exception:
        payload, status = {"status": "unavailable"}, 503
    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def register_live_trace(app):
    app.config.setdefault("LIVE_TRACE_DEFAULT", os.environ.get("LIVE_TRACE_DEFAULT", "").lower() in {"1", "true", "yes", "on"})

    @app.context_processor
    def live_winds_navigation():
        if request.endpoint in {"dewpoint", "about", "upwindsports"}:
            hours, station, resolution = navigation_context()
            enabled = current_app.config["LIVE_TRACE_ENABLED"]
            context = dict(hours=hours, station=station, forecast_resolution=resolution)
            tide_date = selected_tide_date(request.args["date"]) if "date" in request.args else None
            map_context = dict(context, tide_date=tide_date) if tide_date else context
            return dict(hours=hours, station=station, config={"resolution": resolution},
                        trace_enabled=enabled, public_release=production_release(), tide_date=tide_date,
                        live_url=url_for("live_trace.page" if enabled else "winds", **context),
                        map_url=url_for("live_trace.wind_map", **map_context)
                        if enabled and pwa_available() else url_for("wind_map.page"))
        return {}

    @app.before_request
    def released_entry_points():
        if not production_release() or request.method not in ("GET", "HEAD"):
            return None
        if request.endpoint == "homepage":
            hours = 1
        elif request.endpoint in {"graph_3hr", "graph_8hr"}:
            hours = 3 if request.endpoint == "graph_3hr" else 8
        elif request.endpoint == "wind_map.page":
            params = {k: v for k, v in request.args.lists() if k not in {"_external", "_scheme", "_anchor", "_method"}}
            response = redirect(url_for("live_trace.wind_map", **params), code=302)
            response.headers["Cache-Control"] = "no-store"
            return response
        elif request.endpoint == "winds" and request.view_args.get("hours") in (1, 3, 8):
            hours = request.view_args["hours"]
        else:
            return None
        # Retain station/forecast preferences and installation handoff parameters.
        params = {k: v for k, v in request.args.lists() if k not in {"hours", "_external", "_scheme", "_anchor", "_method"}}
        response = redirect(url_for("live_trace.page", hours=hours, **params), code=302)
        response.headers["Cache-Control"] = "no-store"
        return response

    app.extensions["live_trace_forecast_cache"] = ForecastCache()
    app.config.setdefault("LIVE_TRACE_ENABLED", os.environ.get("LIVE_TRACE_ENABLED", "").lower() in {"1", "true", "yes", "on"})
    for key in ("LIVE_TRACE_WG_ENABLED", "LIVE_TRACE_SIMULATED_FORECAST"):
        app.config.setdefault(key, os.environ.get(key, "").lower() in {"1", "true", "yes", "on"})
    app.config.setdefault("LIVE_TRACE_WG_CACHE_DIR", os.environ.get("LIVE_TRACE_WG_CACHE_DIR") or str(Path(app.instance_path) / "live-trace-windguru"))
    for key, default in (("INTERVAL", 900), ("FRESHNESS", 2700), ("EXPIRATION", 21600), ("MAX_RUN_AGE", 172800)):
        try:
            value = float(os.environ.get("LIVE_TRACE_WG_" + key, default))
        except ValueError:
            value = float("nan")  # Invalid policy fails closed in the preview.
        app.config.setdefault("LIVE_TRACE_WG_" + key, value)
    app.config.setdefault("LIVE_TRACE_FORECAST_RESOLUTION", os.environ.get("LIVE_TRACE_FORECAST_RESOLUTION", "1h"))
    horizons = {}
    for hours, minutes in [(1, 15), (3, 45), (8, 120)]:
        try:
            value = int(os.environ.get(f"LIVE_TRACE_FORECAST_MINUTES_{hours}", minutes))
            horizons[hours] = value if 1 <= value <= 1440 else minutes
        except ValueError:
            horizons[hours] = minutes
    app.config.setdefault("LIVE_TRACE_FORECAST_MINUTES", horizons)
    app.register_blueprint(bp)
