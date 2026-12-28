"""Launch only the local Live Trace preview; load WG_API_KEY without shell output."""
import argparse
import os
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.append(str(ROOT / ".live-trace-deps"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key-file", type=Path)
    parser.add_argument("--port", type=int, default=5011)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--cache-dir", type=Path)
    args = parser.parse_args()
    if args.key_file:
        os.environ["WG_API_KEY"] = args.key_file.read_text().strip()
    os.environ.update(APP_ENV="development", LIVE_TRACE_ENABLED="true", LIVE_TRACE_WG_ENABLED="true",
                      LIVE_TRACE_SIMULATED_FORECAST="false", FLASK_DEBUG="0")
    os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))
    if args.cache_dir:
        os.environ["LIVE_TRACE_WG_CACHE_DIR"] = str(args.cache_dir)
    from app import app
    app.run(host=args.host, port=args.port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
