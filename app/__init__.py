import os
import warnings

from flask import Flask, make_response, render_template, request

from app.navigation import golf_entry_url

app = Flask(__name__)
APP_ENV = os.environ.get("APP_ENV", "development").lower()
app.config["NAVIGATION_ENV"] = os.environ.get("APP_ENV", "production").lower()
app.config["GOLF_BASE_URL"] = os.environ.get("GOLF_BASE_URL")
app.config["GOLF_DEV_PORT"] = int(os.environ.get("GOLF_DEV_PORT", "5002"))

app.jinja_env.globals["golf_entry_url"] = golf_entry_url

secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    if APP_ENV in {"staging", "production"}:
        raise RuntimeError(
            "SECRET_KEY environment variable must be set when APP_ENV is staging or production"
        )
    secret_key = "local-dev-secret-key-change-me"
    warnings.warn(
        "SECRET_KEY is not set; using the local development fallback.",
        stacklevel=2,
    )

app.config["SECRET_KEY"] = secret_key
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get(
    "SESSION_COOKIE_SECURE",
    "",
).lower() in {"1", "true", "yes", "on"}

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MAINTENANCE_FLAG = os.path.join(BASE_DIR, "maintenance.on")


@app.before_request
def maintenance_mode():
    if not os.path.exists(MAINTENANCE_FLAG):
        return None

    if request.path.startswith("/static/"):
        return None

    bypass_key = os.environ.get("MAINT_BYPASS_KEY", "")
    if bypass_key and request.args.get("bypass") == bypass_key:
        return None

    response = make_response(render_template("maintenance.html"), 503)
    response.headers["Retry-After"] = "300"
    return response

from app import views

from app.wind_map import wind_map_bp

app.register_blueprint(wind_map_bp)

from app.installation import register_installation

register_installation(app, "pearl")

from app.analytics_preferences import register_analytics_preferences

register_analytics_preferences(app, "pearl")

# Opt-in preview only. Neither debug mode nor APP_ENV implicitly enables it.
from app.live_trace import register_live_trace

register_live_trace(app)
