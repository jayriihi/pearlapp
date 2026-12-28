"""Explicit local smoke test: one fetch at most, then three shared-cache reads.

Run with the Pearl Python environment from the repository root. No key or raw
request/response diagnostics are printed. This never fetches station history.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key-file", type=Path)
    parser.add_argument("--cache-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.key_file:
        os.environ["WG_API_KEY"] = args.key_file.read_text().strip()
    if not os.environ.get("WG_API_KEY"):
        parser.error("Set WG_API_KEY or supply a private --key-file outside the repository")
    os.environ.setdefault("SECRET_KEY", "local-smoke-only")
    from app.live_trace.windguru import WindguruCache
    import requests
    calls = []

    def fetch(*a, **kw):
        if calls:
            raise RuntimeError("Smoke test request limit reached")
        response = requests.get(*a, **kw)
        calls.append({"status": response.status_code, "cost_units": response.headers.get("X-Cost"),
                      "test_data": response.headers.get("X-Test-Data") == "1"})
        return response

    cache = WindguruCache(args.cache_dir, os.environ["WG_API_KEY"], fetch=fetch)
    now = time.time()
    views = []
    for hours in (1, 3, 8):
        result, status = cache.get(now, now + hours * 1800)
        views.append({"hours": hours, "status": status, "real_data": bool(result and result["simulated"] is False),
                      "native_points": len(result["points"]) if result else 0})
    print(json.dumps({"requests": calls, "views": views}))
    return 0 if all(v["real_data"] for v in views) else 1


if __name__ == "__main__":
    raise SystemExit(main())
