import os
import hmac
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from flask import render_template, request, session, jsonify, redirect, url_for, send_from_directory, make_response
from app import app
from app.live_trace import replay, production_release, local_simulation_allowed
from app.activity_forecast import ForecastCache, rolling_windows, current_is_usable, WARNING_AGE
from pathlib import Path
from app.modules import wind_data_functionsc, tide_now, tidal_data_retrieval
from app.modules.wind_data_functionsc import NoWindDataError
from app.modules.tide_now import NoTideDataError
from app.modules.logging_utils import log

BERMUDA_TZ = ZoneInfo("Atlantic/Bermuda")

# Shared by the current-conditions card and compact legend. Chart.js receives
# this same configuration from the template for its display-only bands.
DEW_POINT_COMFORT_BANDS = (
    {"minimum": 80, "maximum": None, "range": "80+", "description": "Indoors, AC on", "color": "#3f454c", "chart_color": "#eef0f2", "text_color": "#ffffff"},
    {"minimum": 75, "maximum": 80, "range": "75–79", "description": "Extremely uncomfortable", "color": "#7a2731", "text_color": "#ffffff"},
    {"minimum": 70, "maximum": 75, "range": "70–74", "description": "Very uncomfortable", "color": "#d9554d", "text_color": "#212529"},
    {"minimum": 65, "maximum": 70, "range": "65–69", "description": "Moderately uncomfortable", "color": "#e8a34c", "text_color": "#212529"},
    {"minimum": 60, "maximum": 65, "range": "60–64", "description": "Slightly uncomfortable", "color": "#eee28a", "text_color": "#212529"},
    {"minimum": 55, "maximum": 60, "range": "55–59", "description": "Comfortable", "color": "#75ad87", "text_color": "#212529"},
    {"minimum": 50, "maximum": 55, "range": "50–54", "description": "Very comfortable", "color": "#7398ca", "text_color": "#ffffff"},
    {"minimum": -999, "maximum": 50, "range": "Below 50", "description": "Dry, Superhuman", "color": "#eef0f2", "text_color": "#212529"},
)


def _dew_point_comfort_band(dew_point):
    """Return the shared category definition for a dew-point reading."""
    return next(band for band in DEW_POINT_COMFORT_BANDS if dew_point >= band["minimum"])


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(
        os.path.join(app.root_path, "static", "icons"),
        "favicon.ico",
        mimetype="image/vnd.microsoft.icon",
    )


# ------------------------
# Helpers
# ------------------------

def _as_dt(x):
    """Coerce pandas.Timestamp to datetime for strftime."""
    try:
        import pandas as pd
        if isinstance(x, pd.Timestamp):
            return x.to_pydatetime()
    except Exception:
        pass
    return x


def _fmt_hhmm(x):
    """Format a datetime-like value as HH:MM, or a fallback dash."""
    x = _as_dt(x)
    try:
        return x.strftime("%H:%M")
    except Exception:
        return "–"


API_CLIENT_ENV_VARS = {
    "sailflow": "SAILFLOW_API_KEY",
    "bws": "BWS_API_KEY",
    "cameron": "CAMERON_KEY",
}


def _client_ip():
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    if forwarded_for:
        return forwarded_for.split(",", 1)[0].strip()
    return request.remote_addr or "unknown"


def _forbidden_api_response(client, reason):
    log(f"[api_auth] denied client={client!r} ip={_client_ip()} reason={reason}")
    return jsonify({"error": "forbidden"}), 403


def _format_api_timestamp(dt_value):
    dt_value = _as_dt(dt_value)
    if dt_value is None:
        return None

    if dt_value.tzinfo is None:
        dt_value = wind_data_functionsc.bda_tz.localize(dt_value)

    dt_utc = dt_value.astimezone(timezone.utc).replace(second=0, microsecond=0)
    return dt_utc.strftime("%Y-%m-%dT%H:%MZ")


def _latest_pearl_payload():
    station_key = "pearl"
    _, values, avg, maxv, minv, avg_dir, cur_dir, cur_spd = fetch_winds(
        1,
        station_key=station_key,
    )
    if not values:
        raise NoWindDataError("No wind data available for the requested period")

    start, end = wind_data_functionsc.get_window_strings(1)
    df = wind_data_functionsc.fetch_sheet_window_df(
        start,
        end,
        sheet_name=wind_data_functionsc.get_station_sheet(station_key),
    ).sort_index()

    if df.empty:
        raise NoWindDataError("No wind data available for the requested period")

    latest_timestamp = df.index.max()
    latest_timestamp = _format_api_timestamp(latest_timestamp)

    return {
        "station": "pearl",
        "timestamp": latest_timestamp,
        "wind_avg_kts": round(float(avg), 1) if avg is not None else None,
        "wind_gust_kts": round(float(maxv), 1) if maxv is not None else None,
        "wind_min_kts": round(float(minv), 1) if minv is not None else None,
        "wind_dir_deg": int(round(cur_dir if cur_dir is not None else avg_dir)) if (cur_dir is not None or avg_dir is not None) else None,
        "wind_current_kts": round(float(cur_spd), 1) if cur_spd is not None else None,
        "status": "ok",
    }


def get_tide_snapshot():
    """
    Fetch tide snapshot for 'now' with safe defaults.
    Returns a dict with:
      tide_ok, tide_error_msg,
      flow_state_beg,
      prev_peak_time_disp, prev_peak_state_disp, prev_peak_ht,
      next_peak_time_disp, next_peak_state_disp, next_peak_ht
    """
    tide_ok = True
    tide_error_msg = None

    try:
        (
            flow_state_beg,
            prev_peak_time,
            prev_peak_state,
            prev_peak_ht,
            next_peak_time,
            next_peak_state,
            next_peak_ht,
        ) = tide_now.get_tide_data_for_now()

        prev_peak_time_disp = _fmt_hhmm(prev_peak_time)
        next_peak_time_disp = _fmt_hhmm(next_peak_time)

        def _state_full(s):
            if s == "H":
                return "High"
            if s == "L":
                return "Low"
            return str(s)

        prev_peak_state_disp = _state_full(prev_peak_state)
        next_peak_state_disp = _state_full(next_peak_state)

    except Exception as e:
        log(f"[tide] {e}")
        tide_ok = False
        tide_error_msg = "Tide data temporarily unavailable."

        flow_state_beg = None
        prev_peak_time_disp = None
        prev_peak_state_disp = None
        prev_peak_ht = None
        next_peak_time_disp = None
        next_peak_state_disp = None
        next_peak_ht = None

    return {
        "tide_ok": tide_ok,
        "tide_error_msg": tide_error_msg,
        "flow_state_beg": flow_state_beg,
        "prev_peak_time_disp": prev_peak_time_disp,
        "prev_peak_state_disp": prev_peak_state_disp,
        "prev_peak_ht": prev_peak_ht,
        "next_peak_time_disp": next_peak_time_disp,
        "next_peak_state_disp": next_peak_state_disp,
        "next_peak_ht": next_peak_ht,
    }


def get_wind_dir_history(station_key=None, *, sheet_df=None):
    """
    3h wind direction history, JSON-friendly.
    Returns (labels, dirs) or ([], []) on error.
    """
    try:
        wd_labels_raw, wd_dirs_raw = wind_data_functionsc.wind_dir_3hours(
            station_key=station_key, sheet_df=sheet_df
        )
        wd_labels = [str(t) for t in wd_labels_raw]                 # ISO strings are fine
        wd_dirs = [float(d) for d in wd_dirs_raw if d is not None]  # 0–360 floats
        return wd_labels, wd_dirs
    except Exception as e:
        log(f"[wind_dir_vert] {e}")
        return [], []


def _latest_displayed_wind_epoch_ms(sheet_df):
    """Interpret Sheet wall time in Bermuda, never in the web server's timezone."""
    try:
        import pandas as pd
        latest = pd.to_datetime(sheet_df["Date/Time"], errors="coerce").max()
        if pd.isna(latest):
            return None
        latest = latest.to_pydatetime()
        if latest.tzinfo is None:
            # Repeated/nonexistent DST wall times cannot identify an observation safely.
            latest = wind_data_functionsc.bda_tz.localize(latest, is_dst=None)
        return int(latest.astimezone(timezone.utc).timestamp() * 1000)
    except Exception:
        return None


def fetch_winds(hours: int, station_key=None, *, sheet_df=None):
    """
    Fetch wind data for the given window length (hours).
    Returns (labels, values, avg, maxv, minv, avg_dir, cur_dir, cur_spd).
    """
    try:
        (
            avg,
            maxv,
            minv,
            avg_dir,
            cur_dir,
            cur_spd,
            labels,
            series,
        ) = wind_data_functionsc.get_wind_data(hours, station_key=station_key, sheet_df=sheet_df)
    except NoWindDataError:
        raise
    except Exception as e:
        log(f"[fetch_winds] unexpected error: {e}")
        raise NoWindDataError("Unexpected error retrieving wind data") from e

    if labels is None or series is None or not len(series):
        raise NoWindDataError("No wind data available for the requested period")

    return labels, series, avg, maxv, minv, avg_dir, cur_dir, cur_spd




# ------------------------
# Routes
# ------------------------

@app.route("/")
@app.route("/home")
def homepage():
    # unified wind/tide view, default 1 hour
    return redirect("/winds/1")


@app.route("/api/pearl/latest")
def api_pearl_latest():
    client = (request.args.get("client") or "").strip().lower()
    token = request.args.get("token") or ""

    env_var_name = API_CLIENT_ENV_VARS.get(client)
    if env_var_name is None:
        return _forbidden_api_response(client, "unknown_client")

    expected_token = os.getenv(env_var_name, "")
    if not token or not expected_token or not hmac.compare_digest(token, expected_token):
        return _forbidden_api_response(client, "bad_token")

    try:
        return jsonify(_latest_pearl_payload())
    except NoWindDataError as e:
        log(f"[api_pearl_latest] unavailable client={client!r} ip={_client_ip()} error={e}")
        return jsonify({"error": "data_unavailable", "status": "unavailable"}), 503
    except Exception as e:
        log(f"[api_pearl_latest] unexpected client={client!r} ip={_client_ip()} error={e}")
        return jsonify({"error": "internal_error", "status": "error"}), 500


@app.route("/original/winds/<int:hours>", endpoint="original_winds")
@app.route("/winds/<int:hours>")
def winds(hours: int):
    raw_station = request.args.get("station")
    station_key = wind_data_functionsc.resolve_station_key(raw_station)
    station_param = raw_station if raw_station in wind_data_functionsc.STATIONS else None
    station_label = wind_data_functionsc.STATIONS[station_key]["label"]
    stations = [
        {"key": key, "label": wind_data_functionsc.STATIONS[key]["label"]}
        for key in ("pearl", "nmb", "model", "crescent")
    ]

    dashboard_df = None
    wind_available = True
    wind_error = None

    labels = []
    values = []
    avg = maxv = minv = avg_dir = cur_dir = cur_spd = None

    try:
        try:
            dashboard_df = wind_data_functionsc.fetch_sheet_csv(
                wind_data_functionsc.get_station_sheet(station_key),
                num_rows=wind_data_functionsc.DASHBOARD_NUM_ROWS,
            )
        except Exception as e:
            log(f"[fetch_winds] unexpected error: {e}")
            raise NoWindDataError("Unexpected error retrieving wind data") from e
        labels, values, avg, maxv, minv, avg_dir, cur_dir, cur_spd = fetch_winds(
            hours,
            station_key=station_key,
            sheet_df=dashboard_df,
        )
    except NoWindDataError as e:
        wind_available = False
        wind_error = str(e)
    except Exception as e:
        log(f"[winds] unexpected wind error: {e}")
        wind_available = False
        wind_error = "Unexpected error retrieving wind data"

    # current wind speed: last point in the speed series if available,
    # otherwise fall back to the computed "cur_spd" from fetch_winds
    cur_wind_spd = None
    cur_wind_dir = None
    if wind_available:
        cur_wind_spd = values[-1] if values else None
        if cur_wind_spd is None and cur_spd is not None:
            cur_wind_spd = cur_spd
        if cur_wind_spd is not None:
            cur_wind_spd = round(cur_wind_spd, 1)

        # current wind direction: prefer cur_dir, fall back to avg_dir
        if cur_dir is not None:
            cur_wind_dir = int(round(cur_dir))
        elif avg_dir is not None:
            cur_wind_dir = int(round(avg_dir))

    # tide snapshot
    tide = get_tide_snapshot()

    tide_available = True
    tide_error = None
    tide_labels = []
    tide_values = []

    try:
        tide_labels, tide_values = tide_now.fetch_tide_predictions()
    except NoTideDataError as e:
        tide_available = False
        tide_error = str(e)
    except Exception as e:
        log(f"[winds] unexpected tide error: {e}")
        tide_available = False
        tide_error = "Unexpected error retrieving tide data"

    # Optional test switch to simulate tide outage without waiting for a real one
    simulate_tide_down = request.args.get("simulate_tide_down", "").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    if simulate_tide_down:
        tide_available = False
        tide_error = "Simulated tide outage"
        tide_labels = []
        tide_values = []
        # also suppress the tide summary when simulating an outage
        tide["tide_ok"] = False
        tide["tide_error_msg"] = tide_error
        tide["flow_state_beg"] = None
        tide["prev_peak_time_disp"] = None
        tide["prev_peak_state_disp"] = None
        tide["next_peak_time_disp"] = None
        tide["next_peak_state_disp"] = None

    # 3h wind direction history for the vertical chart
    if dashboard_df is None:
        wd_labels, wd_dirs = [], []
    else:
        wd_labels, wd_dirs = get_wind_dir_history(
            station_key=station_key, sheet_df=dashboard_df
        )

    scalar_mean = None
    if hours == 3 and wd_dirs:
        scalar_mean = float(sum(wd_dirs) / len(wd_dirs))
        log(f"[winds] 3h vert-panel scalar mean = {scalar_mean}")
        log(
            f"[winds] 3h vert-panel count = {len(wd_dirs)}, "
            f"min={min(wd_dirs)}, max={max(wd_dirs)}"
        )

    return render_template(
        "wind_tide_dir.html",
        hours=hours,
        station_key=station_key,
        station_label=station_label,
        station_param=station_param,
        stations=stations,
        labels=labels,
        values=values,
        latest_wind_observation_ms=(
            _latest_displayed_wind_epoch_ms(dashboard_df) if wind_available else None
        ),
        past_hour_avg_wind_spd=avg,
        past_hour_avg_wind_max=maxv,
        past_hour_avg_wind_min=minv,

        # NEW: current + average for cards
        cur_wind_spd=cur_wind_spd,
        avg_wind_dir=avg_dir,
        cur_wind_dir=cur_wind_dir,

        tide_ok=tide["tide_ok"],
        tide_error_msg=tide["tide_error_msg"],
        flow_state_beg=tide["flow_state_beg"],
        prev_peak_time=tide["prev_peak_time_disp"],
        prev_peak_state=tide["prev_peak_state_disp"],
        next_peak_time=tide["next_peak_time_disp"],
        next_peak_state=tide["next_peak_state_disp"],
        is_modeled=False,   # Pearl real data
        wd_labels=wd_labels,
        wd_dirs=wd_dirs,
        wind_available=wind_available,
        wind_error=wind_error,
        tide_available=tide_available,
        tide_error=tide_error,
        tide_labels=tide_labels,
        tide_values=tide_values,
    )






# legacy links mapped to the unified view
@app.route("/graph_3hr")
def graph_3hr():
    return winds(3)


@app.route("/graph_8hr")
def graph_8hr():
    return winds(8)


@app.template_filter("replay_time")
def replay_time(stamp):
    return replay.local(stamp).strftime("%H:%M")


def replay_page(values, records, now, result=None, error=None, status=200, generated=False):
    station = values["station"]
    origin = values["origin"]
    hours = values["hours"]
    resolution = values["resolution"]
    context = dict(station=origin, hours=hours, forecast_resolution=resolution)
    enabled = app.config["LIVE_TRACE_ENABLED"]
    live_url = url_for("live_trace.page" if enabled else "winds", **context)
    map_url = url_for("live_trace.wind_map", **context) if enabled and (production_release() or local_simulation_allowed()) else url_for("wind_map.page")
    first = replay.local(records[0]["timestamp"]) if records else None
    last = replay.local(records[-1]["timestamp"]) if records else None
    today = replay.local(now).date()
    if not replay.valid_wall(values["start"]):
        values["duration"] = "1:00"
        finish = last if last and last.date() == today else replay.local(now)
        if finish.hour == 0 and finish.minute == 0:
            finish = replay.local(now)
        start = replay.local(finish.timestamp() - 3600)
        if start.date() != today:
            start = replay.local(now).replace(hour=0, minute=0)
            elapsed = max(1, int((finish.timestamp() - start.timestamp()) // 60))
            values["duration"] = f"{elapsed // 60}:{elapsed % 60:02}"
        values.update(start=start.strftime("%Y-%m-%dT%H:%M"), fold=str(start.fold))
    response = make_response(render_template(
        "sesh_wind.html" if result else "windput.html", replay_view=True, station=origin,
        station_key=station, station_label=replay.STATION_LABELS[station], stations=replay.STATION_LABELS,
        hours=hours, config={"resolution": resolution}, live_url=live_url, map_url=map_url,
        local_simulation=local_simulation_allowed(), public_release=production_release(),
        trace_enabled=enabled, values=values, first=first, last=last, today=today,
        now=now, earliest=first.date() if first else today - timedelta(days=28),
        result=result, error=error, replay_generated=generated), status)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.route("/windput", methods=["POST", "GET"])
def windput():
    args = request.args
    origin = wind_data_functionsc.resolve_station_key(args.get("station"))
    hours = args.get("hours", 1, type=int)
    resolution = args.get("forecast_resolution", "1h")
    values = dict(station=origin, origin=origin, hours=hours if hours in (1, 3, 8) else 1,
                  resolution=resolution if resolution in ("1h", "2h", "off") else "1h",
                  start="", duration="1:00", fold="0")
    if request.method == "POST":
        values.update(station=request.form.get("station", origin),
                      start=request.form.get("sessiondatetime", ""),
                      duration=request.form.get("duration", ""), fold=request.form.get("fold", "0"))
        return wind(values)
    if args.get("edit") and session.get("replay"):
        values = session["replay"]
    now = int(datetime.now(timezone.utc).timestamp())
    try:
        records = replay.history(values["station"], now)
    except Exception:
        return replay_page(values, [], now, error="Station history unavailable. Try again shortly.")
    if not records:
        return replay_page(values, [], now, error="No readings available for this station.")
    return replay_page(values, records, now)


@app.route("/wind")
def wind(values=None):
    if values is None:
        values = session.get("replay")
        if not values and session.get("sessiondatetime") and session.get("duration"):
            station = wind_data_functionsc.resolve_station_key(session.get("station_key"))
            values = dict(station=station, origin=station, hours=1, resolution="1h", fold="0",
                          start=session["sessiondatetime"], duration=session["duration"])
        if not values:
            return redirect(url_for("windput"))
    now = int(datetime.now(timezone.utc).timestamp())
    if values["station"] not in replay.STATION_LABELS:
        values["station"] = values["origin"]
        return replay_page(values, [], now, error="Choose a station.", status=400)
    try:
        start, minutes = replay.parse(values["start"], values["duration"], values["fold"])
        end = start + minutes * 60
        if end > now:
            raise ValueError("Choose a finish time in the past.")
    except ValueError as exc:
        return replay_page(values, [], now, error=str(exc), status=400)
    session["replay"] = values
    try:
        records = replay.history(values["station"], now)
    except Exception:
        return replay_page(values, [], now, error="Station history unavailable. Please try again.", status=503)
    if not records:
        return replay_page(values, [], now, error="No readings available for this station.", status=404)
    result = replay.summarize(records, start, end)
    if not result:
        return replay_page(values, records, now, error="No wind readings in this period. Try another time.", status=404)
    begin, finish = replay.local(start), replay.local(end)
    clock_change = begin.utcoffset() != finish.utcoffset() or begin.fold or finish.fold
    result.update(begin=begin, finish=finish, minutes=minutes, clock_change=clock_change)
    try:
        result["tide"] = replay.tide_summary(start, end)
    except Exception:
        result["tide"] = None
    return replay_page(values, records, now, result=result, generated=request.method == "POST")


@app.route("/graph_temp")
def graph_temp():
    try:
        (
            avg_wind_spd,
            wind_max,
            wind_min,
            avg_wind_dir,
            cur_wind_dir,
            cur_wind_spd,
            date_time_index_series_str,
            wind_spd_series,
        ) = wind_data_functionsc.pearl_1hr_quik()
    except NoWindDataError as e:
        log(f"[graph_temp] {e}")
        avg_wind_spd = wind_max = wind_min = avg_wind_dir = None
        cur_wind_dir = cur_wind_spd = None
        date_time_index_series_str = []
        wind_spd_series = []


    return render_template(
        "graph_temp.html",
        labels=date_time_index_series_str,
        values=wind_spd_series,
        past_hour_avg_wind_spd=avg_wind_spd,
        past_hour_avg_wind_min=wind_min,
        past_hour_avg_wind_max=wind_max,
        avg_wind_dir=avg_wind_dir,
    )



@app.route("/crescent")
def crescent_descr():
    return render_template("crescent_descr.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/upwindsports")
def upwindsports():
    return render_template("upwindsports.html")


@app.route("/tide")
def tide_home():
    return render_template("chart.html")


@app.route("/data")
def data():
    try:
        times, values = tide_now.fetch_tide_predictions()
        return jsonify({"values": values, "times": times})
    except NoTideDataError as e:
        return jsonify({"error": str(e)})
    except Exception as e:
        log(f"[data] unexpected tide error: {e}")
        return jsonify({"error": "No tide data available"})


@app.route("/wind_dir")
def wind_dir():
    timestamps, wind_directions = wind_data_functionsc.wind_dir_3hours()
    return render_template(
        "wind_dir.html",
        labels=timestamps,
        wind_dirs=wind_directions,
    )


@app.route("/wind_dir_vert")
def wind_dir_vert():
    labels, wind_directions = wind_data_functionsc.wind_dir_3hours()
    return render_template(
        "wind_dir_vert.html",
        labels=labels,
        wind_dirs=wind_directions,
    )


@app.route("/tidal_difference")
def tidal_difference():
    today = datetime.now().date()
    start_date = today - timedelta(days=1)
    end_date = today + timedelta(days=1)

    flow_data_json, hilo_data_json = tidal_data_retrieval.get_tidal_flow_differences_json(
        2695540, start_date, end_date
    )

    return render_template(
        "tidal_difference.html",
        flow_data_json=flow_data_json,
        hilo_data_json=hilo_data_json,
    )


@app.route("/dual_tide_plot")
def dual_tide_plot():
    station_id = 2695540
    start_date = datetime.now()
    end_date = datetime.now() + timedelta(days=2)
    buffer = timedelta(hours=1)
    buffered_start = start_date - buffer
    buffered_end = end_date + buffer
    fixedMaxY = 0.35

    (
        flow_data_json,
        hilo_data_json,
        height_data_json,
        slope_data_json,
        thresholds_json,
        max_slope_json,
    ) = tidal_data_retrieval.get_dual_tide_plot_json(
        station_id, buffered_start, buffered_end, start_date, end_date, fixedMaxY
    )

    return render_template(
        "dual_tide_plot.html",
        flow_data_json=flow_data_json,
        hilo_data_json=hilo_data_json,
        height_data_json=height_data_json,
        slope_data_json=slope_data_json,
        thresholds_json=thresholds_json,
        max_slope_json=max_slope_json,
    )


@app.route("/tidal_flow")
def tidal_flow():
    station_id = 2695540
    start_date = datetime.now() - timedelta(days=1)
    end_date = datetime.now() + timedelta(days=3)

    visible_start = datetime.now()
    visible_end = visible_start + timedelta(days=3)

    buffer = timedelta(hours=1)
    buffered_start = start_date - buffer
    buffered_end = end_date + buffer

    fixedMaxY = 0.35

    (
        flow_data_json,
        hilo_data_json,
        height_data_json,
        slope_data_json,
        thresholds_json,
        max_slope_json,
    ) = tidal_data_retrieval.get_dual_tide_plot_json(
        station_id, buffered_start, buffered_end, start_date, end_date, fixedMaxY
    )

    return render_template(
        "tidal_flow.html",
        flow_data_json=flow_data_json,
        hilo_data_json=hilo_data_json,
        height_data_json=height_data_json,
        slope_data_json=slope_data_json,
        thresholds_json=thresholds_json,
        max_slope_json=max_slope_json,
    )


@app.route("/dewpointplus")
def dewpoint():
    directory = app.config.get("ACTIVITY_FORECAST_CACHE_DIR", Path(app.instance_path) / "activity-forecast")
    result = ForecastCache(directory).get()
    now = datetime.now(timezone.utc).timestamp()
    hourly, extended = rolling_windows(result.payload, now)

    def bermuda_time(stamp):
        return datetime.fromtimestamp(stamp, timezone.utc).astimezone(BERMUDA_TZ).strftime("%a %b %-d, %-I:%M %p %Z")

    current = result.payload.get("current") if result.payload else None
    current_conditions = None
    if current_is_usable(result.payload, now):
        valid = datetime.fromtimestamp(current["timestamp"], timezone.utc).astimezone(BERMUDA_TZ)
        today = datetime.fromtimestamp(now, timezone.utc).astimezone(BERMUDA_TZ).date()
        current_conditions = {
            "source": "Open-Meteo GFS", "temperature": current["temp"],
            "humidity": current["humidity"], "dew_point": current["dew_point"],
            "updated": valid.strftime("%-I:%M %p" if valid.date() == today else "%a %b %-d, %Y, %-I:%M %p"),
            "valid_iso": valid.isoformat(),
            "comfort": _dew_point_comfort_band(current["dew_point"]),
        }
    cache_status = {
        "stale": result.payload is not None and (
            result.refresh_failed or now - result.fetched_at > WARNING_AGE
        ),
        "retrieved": bermuda_time(result.fetched_at) if result.fetched_at is not None else None,
        "unavailable": result.payload is None,
    }
    try:
        response = make_response(render_template(
            "dewpointplus.html", forecasts=hourly, extended_forecasts=extended,
            current_conditions=current_conditions, cache_status=cache_status,
            comfort_bands=DEW_POINT_COMFORT_BANDS,
            resume_freshness={
                "rendered_at": now,
                "current_available": current_conditions is not None,
                "current_valid_at": current["timestamp"] if current_conditions else None,
                "retry_at": result.retry_at,
            },
        ), 200 if result.payload else 503)
    except Exception:
        if result.refresh:
            result.refresh.cancel()
        raise
    # No page/HTML cache: select both rolling windows for every page request.
    response.headers["Cache-Control"] = "no-store"
    if result.payload is None:
        response.headers["Retry-After"] = "60"
    if result.refresh:
        response.call_on_close(result.refresh)
    return response
