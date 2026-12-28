# Live Trace WG Mix integration

Local work on `live-trace-redesign`; no PythonAnywhere, DNS, station upload,
Google Apps Script, original Live Winds or Golf configuration changes.
Existing Live Trace observations, smoothing, missing-data gaps, direction
convention and refresh gestures remain in place.

## Secure local configuration

The key belongs in server environment variable `WG_API_KEY`. Keep it out of the
repository, screenshots, command arguments, browser requests and logs. The local
launcher reads the user's private key file directly into the process environment:

```sh
/Users/jayriihiluoma/miniconda3/envs/pearl311/bin/python -B \
  tools/run_live_trace_local.py \
  --key-file /Users/jayriihiluoma/.config/upwind-sports/wg_api_key \
  --host 0.0.0.0 --port 5011
```

Visit `http://127.0.0.1:5011/live-trace/1` on the Mac or
`http://192.168.4.60:5011/live-trace/1` on the iPhone. The launcher binds to
all interfaces, disables the debugger/reloader, generates an independent local session
secret when needed and enables the two separate flags below. It does not print
the key or save it to a configuration file. Protect the existing private file
with owner-only permissions; do not paste its contents into chat.

For an environment already supplied by a secret manager, omit `--key-file`.
The Flask application also supports these independent settings:

| Setting | Default | Meaning |
| --- | --- | --- |
| `LIVE_TRACE_ENABLED` | false | Enable the Live Trace routes |
| `LIVE_TRACE_WG_ENABLED` | false | Enable Pearl WG Mix, independently of the UI flag |
| `WG_API_KEY` | absent | Server-side bearer credential; read at request time |
| `LIVE_TRACE_WG_CACHE_DIR` | `instance/live-trace-windguru` | Dedicated persistent cache, separate from Activity Conditions |
| `LIVE_TRACE_WG_INTERVAL` | 900 seconds | Minimum interval between attempts; values below 900 fail closed |
| `LIVE_TRACE_WG_FRESHNESS` | 2700 seconds | Mark an unvalidated forecast outdated after 45 minutes |
| `LIVE_TRACE_WG_EXPIRATION` | 21600 seconds | Hide it six hours after the last successful validation |
| `LIVE_TRACE_WG_MAX_RUN_AGE` | 172800 seconds | Hide runs older than 48 hours, even if HTTP validation succeeds |
| `LIVE_TRACE_SIMULATED_FORECAST` | false | Explicit local development/testing only; never a failure fallback |

Settings except the key are read at application startup. Policy values must be
finite and positive, and freshness cannot exceed expiration. Invalid settings,
missing credentials and cache I/O failures leave observations available.
Simulation additionally requires a local/private development host and is never
substituted when the real WG integration is selected but fails.

## Cache and API contract

Only Pearl Island's spot **942722**, product **WG Mix**, is requested at
`https://api.windguru.cz/v1/forecast/spot/942722/mix`. Station ID 2491 is not used
for forecasts. Windguru performs all model selection and blending.

One atomic `wg-mix-v1.json` stores the latest normalized forecast and necessary
request metadata. A stable `refresh.lock` uses POSIX `flock` across processes.
The lock must not be unlinked while workers may use it. Temporary files are
owner-readable/writable, flushed and atomically replaced. No historical archive
or database is created. The default runtime directory is ignored by Git.

Refreshes are demand-driven: the first eligible page/snapshot request checks
whether an update is due. Idle sites spend no quota. Button, pull, app resume,
station switching and period switching cannot force a forecast refresh. One
worker refreshes; warm concurrent visitors keep the previous usable snapshot,
and cold visitors wait briefly for the same request. There are no background
threads or scheduled jobs. The worker making the request can wait for the HTTP
connect/read timeout of 3.05/8 seconds.

The next-attempt time is persisted **before** contacting Windguru; unwritable
storage prevents the API call. The standard cooldown is at least 900 seconds.
Longer HTTP freshness or `Retry-After` extends that cooldown. `Cache-Control`,
`Age`/`Date` and `Expires` constrain reuse; `no-store` is not persisted and
mandatory revalidation prevents stale HTTP reuse. The last good data remain
intact after ordinary timeouts, 401/403, 429, 5xx or malformed responses, with an
outdated label until the configured hard expiration. Unsafe cache policy or API
test data are hidden. Error bodies and credentials are never cached or returned.

An ETag is sent as `If-None-Match`. HTTP 304 retains the exact forecast values,
model initialization and retrieval timestamps, while updating the successful
validation time and HTTP metadata. Browser data distinguish:

- `issued_at`: WG Mix initialization (`run`);
- each point's `timestamp`: UTC valid time;
- `retrieved_at`: last validated HTTP 200 body retrieval;
- `validated_at`: latest successful 200 or 304 validation;
- `stale_at` / `expires_at`: presentation freshness and hard expiry.

The actual response uses `units.wind = "kt"`; `"knots"` is also accepted without
conversion. Other units and spot IDs fail validation. Developer/test responses
(`meta.test_data` or `X-Test-Data`) cannot be displayed as real weather. Native
timestamps, including the later three-hour intervals, are retained verbatim.
No five-minute forecast samples or custom model blends are generated.

At five units per uncached request, 96 fifteen-minute attempts are approximately
480 units/day. Actual cost varies with contributing models and upstream caching;
304 responses cost zero units. This cache is not an account-wide quota manager:
other applications and keys can consume the same account allowance. Respect
429/Retry-After and monitor the account before eventual deployment.

## Chart and attribution

The chart shows 1h + 15m, 3h + 45m or 8h + 2h, anchored to the latest real
observation. Forecasts are separate dashed datasets with native hollow markers;
they are never joined to the observation value. Boundary values are linearly
interpolated, directions use the shortest circular path, and missing fields stay
gaps. Interpolation never extrapolates beyond supplied coverage. Arrows point
towards wind travel; text retains meteorological FROM bearings.

Only Pearl gets WG Mix. Other stations retain their own observations and an
explicit Pearl-only forecast message. Stale/unavailable observations retain
their existing forecast suppression. The lavender Windguru label links only to
`https://www.windguru.cz/942722`; tapping the plot still inspects values.
“Powered by Windguru” links below the chart. All `meta.attribution` provider
texts and source/licence links appear inside Understanding the chart, escaped
as text with validated HTTP(S) URLs. No model weightings clutter the landing page.

## Verification

Automated tests use mocked API responses exclusively:

```sh
/Users/jayriihiluoma/miniconda3/envs/pearl311/bin/python -B -m unittest discover -s tests -p 'test_*.py'
node --test tests/*.test.cjs
```

An explicit limited smoke command is available (it may consume live quota):

```sh
/Users/jayriihiluoma/miniconda3/envs/pearl311/bin/python -B tools/windguru_smoke.py \
  --key-file /Users/jayriihiluoma/.config/upwind-sports/wg_api_key \
  --cache-dir /private/tmp/live-trace-wg-live-cache
```

The initial live verification returned genuine, non-test WG Mix: 187 native
points and five attribution entries. Two HTTP 200 requests cost eight units
(five plus three). The first exposed the `kt` unit spelling; the saved second
response was parsed and replayed locally for screenshot verification without
further Windguru requests. Live HTTP 304 has not been forced; its behavior is
covered with mocks.

`tools/review_windguru_server.py` supports a deterministic QA fixture or a saved
genuine response. Neither review mode loads the real key or contacts Windguru.
The browser runner `tools/review_windguru.cjs` checks the three views, source
attribution, native/interpolated inspection, manual refresh, chart proportions,
zero axis, overflow and external-link behavior in Chrome and WebKit. Its default
screenshots are marked QA; `--real` requires the genuine-response review server.

Physical iPhone verification remains necessary for real Safari/Home Screen
chrome and safe areas, native pull-to-refresh arbitration, background suspension
and actual touch feel. Desktop WebKit plus standalone emulation cannot certify
those OS behaviors. No merge, push, deployment or hosting/DNS change is included.

## Local verification artifacts (December 23, 2026)

- Python: 142 tests, including 19 WG tests for parsing, UTC/DST, persistent cache,
  processes/threads, conditional requests, rate limiting, malformed/partial
  values, truncation, read-only/full storage and station isolation.
- JavaScript: 154 tests, including real-WG acceptance after refresh, native-only
  markers, independent datasets, interpolation, FROM/travel direction and DST.
- Genuine WG Mix browser review: 15 views (three periods each in Chrome, WebKit,
  WebKit Home Screen emulation, narrow WebKit and desktop Chrome).
- Mocked browser review: 15 views plus station switching in those five profiles.
- Pull-to-refresh/resume regression review: nine views across WebKit Home Screen,
  mobile Chrome and desktop Chrome; real WG-shaped data remain cached.
- Genuine screenshots and browser results:
  `/private/tmp/live-trace-windguru-real/`.
- Clearly labelled QA screenshots/results:
  `/private/tmp/live-trace-windguru-qa/`.
- Refresh results: `/private/tmp/live-trace-wg-refresh/`.

The real-data screenshots contain actual Pearl station readings and the genuine
WG Mix response captured at 20:47 Bermuda time. They are a dated verification
snapshot, not a continuously live feed. Other stations are tested with fixtures
so their independent upstream availability cannot mask integration regressions.

Changed files for this integration: `.gitignore`, `app/live_trace/__init__.py`,
new `app/live_trace/windguru.py`, `app/static/live-trace/live-trace.js` and `.css`,
`app/templates/live_trace/page.html` and `development.html`, this document and the
notice in `docs/live-trace.md`, `tests/test_live_trace.py`, `tests/live_trace.test.cjs`,
new `tests/test_windguru.py` and `tests/windguru.test.cjs`, and four new local tools:
`windguru_smoke.py`, `run_live_trace_local.py`, `review_windguru_server.py`,
`review_windguru.cjs`. Pre-existing uncommitted `app/__init__.py` blueprint
registration and all other Live Trace refinements were preserved.
