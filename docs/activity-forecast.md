# Activity Conditions: Open-Meteo GFS

Only `/dewpointplus` uses this integration. Dashboard observations, historical
wind, maps, session analysis, navigation and installation code are unchanged.
The existing `app/modules/climate_data.py` OpenWeather helper and credentials
are retained for other callers and rollback. No new dependency or secret is used.

## Provider and rolling windows

One public `https://api.open-meteo.com/v1/forecast` request combines current and
hourly `temperature_2m`, `relative_humidity_2m` and `dew_point_2m` with fixed
`models=gfs_global`, the existing coordinates 32.3078, -64.7505, Fahrenheit units,
UTC Unix timestamps and `forecast_days=10`. Dew point is used directly from the
API; the application does not calculate or interpolate weather values.

Every page request selects fresh windows from the cached timeline:

| Duration | First position | Count / interval | Last position |
|---|---|---|---|
| 48 hours | Current UTC hour, rounded down | 48 hourly samples | First + 47 hours |
| 7 days | First UTC three-hour boundary at or after now | 56 three-hourly samples | First + 165 hours |

The seven-day start can be up to three hours ahead; the final supplied value
is within seven days of now. Neither view starts at midnight unnecessarily.
The window counts refer to sample positions, not an extra inclusive endpoint.
Ten UTC days cover even a late-day request plus seven rolling days and the
six-hour maximum permitted cache age. Re-selection happens after a cold fetch,
so a request crossing an hour boundary cannot retain its pre-fetch start.

Missing source values/timestamps remain explicit null gaps, with a count shown
to the user. No replacement weather values are manufactured. Other valid metrics
remain usable. Validation requires expected units, finite numbers, humidity
within 0–100% and temperature/dew point within broad −200 to 200°F bounds;
invalid fields are missing rather than clipped. Each new page defaults to 48 hours
(or the other duration if only it has usable values). No usable cache yields
a 503 page with normal navigation, an unavailable message and Retry-After: 60.

Open-Meteo supplies hourly GFS output through forecast hour 120 and interpolates
the later three-hourly output to hours. The extended graph uses only UTC
00/03/06/09/12/15/18/21 samples, avoiding those later intermediate hours. Provider
spatial processing and stitching of model runs still apply; this is not raw
single-run GRIB data. All visible dates/times use `Atlantic/Bermuda`; UTC grids
remain regular across local DST transitions. Tooltips include AST/ADT and date
so repeated autumn hours are distinguishable.

## Presentation and analytics

Both durations use the original 2.5px line, colours, chart dimensions, comfort
bands, 45–85°F dew point scale and hover/touch interaction. The configured tension
remains .28. Chart.js's built-in monotone cubic mode controls the curve shape
instead of the default tension algorithm: it preserves extrema and avoids
artificial peaks/troughs. This is an intentional, small visual difference from
production's default cubic curve. No extra data samples are generated, and
tooltips use the raw supplied value. There are no range bars, persistent numeric
labels or default point markers. Labels adapt to available width, including
the first hourly interval and a short first evening in the extended view.

Current conditions retain the existing card and comfort classification. Their
source is explicitly a model-based Open-Meteo GFS estimate; the valid timestamp
comes from `current.time`, not the request time. A current estimate older than
30 minutes is unavailable even if the forecast remains usable. Forecast
retrieval time is shown separately; it is not claimed to be model issue time.

Duration is held in memory for the current document only; Activity Conditions
does not read or write localStorage. The former `upwind:activity:forecast-duration:v1`
key, if present in an existing browser, is ignored. New page loads and reloads
default to 48 hours. Metric changes preserve the selected duration. An existing
document restored from iOS suspension/history retains its view naturally; no
pageshow handler or forced reload resets it. Deliberate changes alone
emit `forecast_duration_select` with `forecast_duration` (`48h` / `7d`) and
`metric` (`dew` / `temp` / `humidity`). Initial rendering, existing-page restoration,
fallback, selecting the active duration and cache refreshes emit no event.
Control switching generates no requests. Shared GA configuration is unchanged.

## Shared cache and failures

The standard-library cache lives at
`<Flask instance_path>/activity-forecast/` (normally `<repository>/instance/activity-forecast/`).
It is not under `static` and is narrowly ignored by Git. All workers using the
same checkout share it. An optional Flask config `ACTIVITY_FORECAST_CACHE_DIR`
allows a deployment/test to supply another shared private directory, but no
environment or production configuration change is required by default.

`gfs-v1.json` contains the validated combined current/forecast payload and fetch
time. The version identifies the fixed provider/model/coordinates/units/fields;
bump it if those parameters change. Writes use unique temporary files, fsync
and atomic replacement. Readers see either the complete old file or new file.
Invalid JSON/schema and oversized files are treated as absent caches. A truncated
response cannot replace usable extended coverage in the previous good cache.

`refresh.lock` uses `fcntl.flock(LOCK_EX | LOCK_NB)` across workers. Never delete
this file while workers are running: replacing its inode defeats coordination.
The lock is released on completion, cancellation or process exit. A second read
after acquiring it avoids duplicate fetches by workers that raced with a refresh.
`failure-v1.json` holds shared retry state independently of the last good payload.
Retry state is written before fetching, so a non-writable directory causes no
upstream request and an interrupted fetch leaves a short shared cooldown.

* Fresh responses are reused for ten minutes, provided current conditions remain
  usable (complete and no older than 30 minutes, with the existing 15-minute
  future-clock tolerance).
* With valid current conditions and retrieval age between ten and 30 minutes,
  one worker reserves the refresh and
  registers it with Flask's `Response.call_on_close`. The response body is sent
  first. Other workers serve the previous response without waiting or fetching.
  The refresher worker remains occupied during its bounded network request;
  this is WSGI response cleanup, not a background thread or persistent job.
* Missing/expired current conditions, retrieval age over 30 minutes, a cold start
  or a cache older than six hours trigger one synchronous refresh before
  rendering, unless failure backoff applies. The first visitor after a quiet
  period therefore receives refreshed current data in the same response when
  the provider succeeds. Cache contents and retry state are rechecked after
  acquiring the lock. No second request is made in the same page request.
* Synchronous visitors contending for the lock wait at most two seconds, checking
  every 50ms using a monotonic deadline. They reuse the other worker's refreshed
  response when ready, otherwise return the latest permitted-age forecast (or
  503 when none exists). They never start a competing API call. Routine warm
  visitors do not wait. An in-progress fetch's preflight cooldown does not
  prevent a synchronous visitor from waiting; completed backoff is checked
  under the lock and returns without an upstream call or a deliberate wait.
* Connect/read timeouts are 3.05 / 8 seconds. There are no immediate retries.
  Failure backoff starts at 60 seconds, doubles, and caps at 15 minutes.
  A valid HTTP Retry-After can extend the delay (bounded to one day).
  A normal successful first-visitor load adds one provider round trip (the local
  investigation measured 0.21 seconds). A connection/read timeout can take
  roughly 11 seconds per connection attempt; a visitor that waits then takes
  over an abandoned lock can add up to two seconds. These are socket operation
  limits, not a hard wall-clock guarantee for DNS/multiple IPs or a trickling
  response. No retries, threads or new dependencies enforce an additional timer.
* Failures retain the last good response and display a delayed-update message
  with actual retrieval time. Forecasts older than six hours are not served.
  Current conditions have their separate 30-minute valid-time limit.
* Routine ten-minute expiry and an in-progress refresh do not trigger a warning.
  A delayed-update warning appears when a refresh has actually failed (including
  during its backoff/retry), or the last successful retrieval is more than
  30 minutes old. This allows three normal refresh intervals and short quiet
  periods. After a longer quiet period a successful synchronous refresh avoids
  the warning; failure, exhausted lock waiting or active backoff can leave it
  visible with the fallback. This describes retrieval age,
  not the upstream model issue time. A successful refresh clears failure state;
  the next page request reflects recovery. Already-open pages remain snapshots.
* A response with usable forecasts but missing/expired current conditions keeps
  those independently valid forecasts and records failure backoff for current
  availability. Visitors see unavailable current conditions and the existing
  delayed-update warning; they do not trigger repeated blocking fetches. A later
  complete successful response clears failure state normally.
* Cache permission/locking errors fail closed: retain readable permitted-age
  data or report unavailable, without bypassing interprocess coordination.

This cache contains weather data only, never HTML, live wind observations,
installation intent or analytics state. Activity Conditions HTML uses
`Cache-Control: no-store` so its rolling windows are recomputed on each request.
An already-open page is a snapshot; it does not poll or advance without a new
page request. The response cache does not alter existing live wind freshness.

Continuous visits require approximately 144 upstream requests/day (4,320 per
30 days) for this one cache. Quiet periods make fewer requests. Cache loss or
permission failures and provider outages change this estimate. No paid plan is
required for Upwind Sports' described noncommercial community use.

## Attribution and PythonAnywhere

Below the outdoor activity comfort scale are linked Open-Meteo attribution,
NOAA GFS identification and the CC BY 4.0 link, even when current conditions are
unavailable. The collapsed **Forecast information** section holds the retrieval
time and transformation notice (Fahrenheit units, UTC subsampling, visual curves).
The current conditions card shows a compact Bermuda valid time beside the comfort
classification, aligned right and wrapping when needed. Previous-day estimates
retain their full date; source/model attribution remains below the comfort scale.
Its heading is **BERMUDA CURRENT CONDITIONS**; the standalone page heading is
omitted to save space. The browser title and navigation naming are unchanged.
On mobile its readings share a wrapping horizontal row, with dew point dominant,
and reduced spacing raises the forecast without changing the graph height.
Stale-data warnings remain visible outside the disclosure.
Touch tooltips and point highlights dismiss two seconds after the final finger
release. Touching again cancels the timer; outside taps dismiss immediately.
Desktop mouse hover is unchanged. Dismissal updates the existing chart only,
without navigation, network requests or chart reconstruction.
See [Open-Meteo's licence](https://open-meteo.com/en/licence),
[terms](https://open-meteo.com/en/terms) and [GFS documentation](https://open-meteo.com/en/docs/gfs-api).

PythonAnywhere's [allowlist](https://www.pythonanywhere.com/whitelist/) includes
`api.open-meteo.com`; paid accounts have unrestricted outbound access. A real
production connectivity check remains required. Free Open-Meteo usage is
rate-limited by application/IP and has no uptime guarantee; shared egress can
affect availability. No API key or proxy override should be added.

PythonAnywhere [does not support background threads in WSGI web apps](https://help.pythonanywhere.com/pages/AsyncInWebApps/).
It also [discourages SQLite for production/network filesystems](https://help.pythonanywhere.com/pages/MySiteIsSlow/).
This implementation uses neither. The persistent private instance directory
must be writable by the web-app user and visible to all workers. File-lock and
response-close behaviour must be smoke-tested on the actual WSGI deployment;
local multiprocessing and Flask tests cannot prove hosting-specific behaviour.
With only one worker, its after-response refresh can briefly queue later
requests. No worker count, server configuration or paid service was changed.

## Validation and physical review

```sh
python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/*.test.cjs
python tools/review_activity_forecast.py --render-only --output /private/tmp/upwind-openmeteo-integration/fixtures
# Run with an existing optional Playwright environment and running local server:
python tools/review_activity_forecast.py --rendered /private/tmp/upwind-openmeteo-integration/fixtures --output /private/tmp/upwind-openmeteo-integration/browser --baseline /private/tmp/upwind-activity-forecast/baseline
```

Browser fixtures make no provider calls and block GA. The optional baseline uses
the original production hourly series so provider differences do not contaminate
the visual comparison; it records the expected monotone-curve/tick differences
and compares chart dimensions. Baseline files are local review artifacts, not
runtime inputs. Without `--baseline`, the tool uses normal Open-Meteo fixtures.

Review all six combinations on a physical iPhone in Safari and the installed
app; rotate, enlarge text, inspect/dismiss tooltips and check that metric changes
retain duration while a new load/reload defaults to 48 hours. An actual iOS
suspension/history restoration can preserve the existing document; browser
tests simulate the persisted pageshow event but cannot prove OS restoration.
Confirm exact forecast times/values and that initial x-axis labels
are separated. Browser emulation does not replace physical-device acceptance.

## Deployment and rollback

For an approved deployment, record the actual production commit and branch, verify
PythonAnywhere outbound connectivity and private shared-cache permissions, and
rerun full tests. Deliberately fast-forward `main` to the approved feature commit,
push, then separately switch PythonAnywhere's deployment checkout from
`performance-optimization` to `main`, fast-forward and reload. Do not combine
that branch transition with an implicit configuration change.

Smoke-test the rolling windows, source/valid times, cache hit/miss and shared-lock
behaviour under WSGI; confirm the next warm refresh occurs after the response,
stale failures are labelled, and live winds/installation/navigation remain sound.
Check production logs before declaring deployment complete.

Rollback by restoring the recorded production revision/branch and reloading
through the established procedure. The previous known production baseline is
`2292fe1`; re-confirm it at deployment time. Retained OpenWeather credentials
allow the old implementation to resume. The isolated GFS instance cache is
ignored by old code; do not delete a live lock file during rollback.

## Resume freshness and diagnostics (local implementation)

Branch `activity-conditions-resume-reliability` starts from the clean production
baseline `dc90143`. This work changes Activity Conditions only. The approved
presentation, chart/tooltip code, Live Winds resume logic, tides, navigation,
installation and Golf remain unchanged.

`activity-resume.js` checks on visible `visibilitychange`, `pageshow` (including
history restoration), focus and online events. There is no interval, delayed
network retry, background browser task or provider fetch. One zero-delay callback
coalesces an event burst after iOS settles visibility. A qualifying event performs
one full page reload through the existing `refreshPearlPage()` helper.

Thresholds:

- **Document age: ten minutes**, measured from server render metadata using elapsed
  device time. This matches the cache refresh interval and avoids reloads for
  brief app switches. It is not based on cache retrieval age: an ordinary warm
  response awaiting its response-close refresh must not immediately reload.
- **Current validity: thirty minutes**. A resumed document exceeding the existing
  model-current expiry is revalidated even if the document itself is younger than
  ten minutes. The server expiry policy is unchanged.
- **Unavailable current conditions: sixty seconds after rendering** before an
  event can attempt recovery. Initial load events do not immediately retry a
  request the server has just handled.
- **Retry guard: sixty seconds per tab**, persisted in sessionStorage under
  `upwind:activity:resume:v1` before navigation. A returning response extends the
  guard to at least sixty seconds after rendering, preventing slow or unsuccessful
  reload loops. The server's later retry deadline always takes precedence.

The browser clock is aligned to the rendered server timestamp at mount; timezone
or a pre-existing device clock offset cannot make a new page immediately stale.
No reload occurs while hidden or offline. Restored documents reread the tab guard
rather than relying on a stale in-memory copy. If sessionStorage is blocked,
unwritable or corrupt, automatic revalidation is disabled to avoid loops; manual
reload/navigation remains available. Moving the device clock while a document is
open can still affect elapsed-time decisions.

Fresh retained documents preserve their selected duration and metric. Every new
load or reload still initializes at 48 hours. Lifecycle checks emit no analytics
and do not invoke duration buttons or rebuild the chart. An actual reload can
produce the normal page view for visitors who have not opted out; analytics
exclusion continues to apply.

The ten-minute server interval, response-close warm refresh, synchronous recovery,
shared POSIX lock, atomic JSON replacement, failure backoff, current/forecast
expiry and warning policy are unchanged. `ForecastResult.retry_at` exposes the
existing failure file's deadline for the client; it does not establish a separate
server retry policy.

The forecast logger enables INFO for this module only. Each completed upstream
refresh writes one JSON diagnostic with synchronous/background mode, success or
failure, duration, retrieval age before/after, UTC retrieval/current-valid times,
current age, failure category/reason and retry deadline. Lock contention writes a
single result (busy, acquired, peer_refreshed or timeout), with wait duration.
Failures/timeouts use WARNING. Ordinary hits and ordinary backoff hits remain
quiet. HTTP status and known validation reasons are allowed; arbitrary exception
messages, URLs, credentials, response bodies, filesystem paths and visitor details
are never included. These records distinguish a freshly retrieved but expired
current estimate from network failure or old cached data.

Local verification:

```sh
python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/*.test.cjs
python tools/review_activity_forecast.py --render-only --output /private/tmp/upwind-activity-resume/fixtures
python tools/review_activity_resume.py --rendered /private/tmp/upwind-activity-resume/fixtures
python tools/review_activity_forecast.py --rendered /private/tmp/upwind-activity-resume/fixtures --output /private/tmp/upwind-activity-resume/charts
```

Browser commands use the existing optional Playwright environment and local static
server. Failure, backoff, elapsed time and server metadata are isolated fixtures;
no production failure simulation or cache mutation is performed. Browser tests
cover Chrome/WebKit brief and extended suspension, expired current validity,
unavailable recovery, continuing outage, persisted cooldown, history restoration,
offline/online and hidden/visible transitions, coalescing, blocked storage, hourly
defaults and absence of extra duration analytics. Chart regressions cover all six
views and touch tooltip dismissal. Actual iPhone OS suspension, process eviction
and storage policy still require physical testing.

For physical review, use `http://localhost:5001/dewpointplus` on the Mac and
`http://<Mac-LAN-IP>:5001/dewpointplus` on the same Wi-Fi iPhone. Select seven days,
switch away briefly and return: the retained fresh view should stay selected.
Return after ten minutes: one full refresh should restore the 48-hour default.
Test both Safari and the existing local Home Screen app, including history Back
and offline/online. During a genuine outage/backoff, a new request may still show
unavailable conditions; with no polling or scheduled retry, recovery is attempted
on the next eligible lifecycle event or manual navigation/refresh. No production
outage or cache clearing is needed for this review; use fixtures for failure cases.

### Touch tooltip release regression

Tooltip timing follows native `touchstart` / `touchend` / `touchcancel`, matching
Chart.js's touch input path. A stationary first tap does not need movement or a
matching PointerEvent pair to arm its two-second release timer. Pointer handling
remains a fallback for pointer-only input. Combined native/pointer streams produce
one timer; compatibility mouse events cannot cancel it. Native touches are tracked
until the final finger is released, and passive listeners preserve scrolling.
Retouching cancels dismissal; outside touch/pointer input dismisses immediately.
Desktop hover, chart options, resume freshness and caching are unchanged.

`tools/review_activity_tooltips.py` tests all six combinations in Chrome/WebKit:
first stationary graph contact on a new page, first contact after an automatic
resume reload, native-touch-only stationary taps, and desktop hover. Fresh-page
cases also check dragging, holding, retouching and outside dismissal. It checks
that no requests, chart reconstruction or duration-selection events result from
tooltip interactions. Run with the existing optional Playwright environment:

```sh
python tools/review_activity_tooltips.py --rendered /private/tmp/upwind-activity-resume/fixtures
```

The native-touch-only browser sequence reproduces the previous stuck tooltip and
now dismisses it. It is a synthetic regression, not a capture of the physical
phone's exact event stream; repeat the first-tap test on the actual iPhone after
reloading the local page to obtain the new script.
