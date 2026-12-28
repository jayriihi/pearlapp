# Live Trace Phase 1 local prototype

**Forecast update:** the real, independently gated WG Mix integration and secure
local launch instructions are documented in [Live Trace Windguru](live-trace-windguru.md).
The simulation notes below describe the earlier prototype; simulation now also
requires `LIVE_TRACE_SIMULATED_FORECAST=1` and remains local development only.

Branch: `live-trace-redesign`, based on `0c6eb8d` on main. This work is local,
uncommitted and not pushed, merged or deployed. The existing dashboard, legacy
routes, partner APIs, wind acquisition, Wind Map, Activity Conditions, Sessions,
tides, production analytics preferences, production installation metadata and Golf
implementation remain unchanged. The development prototype has its own PWA identity.
The only pre-existing source file modified is `app/__init__.py`, which
registers the independently gated blueprint.

## Enable and open

Follow the [local development instructions](../AGENTS.md) for the pearl311 launcher,
Windguru key and Bermuda Tides dependency. Use port 5011 on 0.0.0.0.

- Mac: http://127.0.0.1:5011/live-trace/1
- iPhone on the same Wi-Fi: http://192.168.4.60:5011/live-trace/1
- Bermuda Tides: /live-trace/tides on either address.

Also available:

- `/live-trace/3` and `/live-trace/8`.
- `?station=pearl`, `nmb`, `crescent` or `model`.
- `?forecast_resolution=1h`, `2h` or `off` (optional forecast-outage review).
- **More → Development details** opens the local development page, including
  simulation resolution controls. **Understanding the chart** is the final
  collapsible section on the landing page.
- The original dashboard remains at `/winds/1`.

The flag defaults to false in every environment, including production, staging
and an unset APP_ENV. When disabled, page and tide endpoints return 404 before
any data access. No implicit enablement follows debug mode. Even with the preview
explicitly enabled, synthetic forecasts are restricted to APP_ENV=development
and local/private hosts. The current launcher enables WG Mix as described in the Windguru guide.

## Independent development PWA and physical iPhone review

The enabled local development prototype advertises its own gated manifest at
`/live-trace/manifest.webmanifest`. The original `/manifest.webmanifest`, shared
installation components, Live Winds identity and Golf are unchanged.

| Field | Live Trace development PWA |
| --- | --- |
| name / short_name | Live Trace / Live Trace |
| id | `/live-trace/` (distinct from Live Winds `/`) |
| scope | `/live-trace/` |
| start_url | `/live-trace/1` |
| display | standalone |
| Apple Home Screen title | Live Trace |
| Icons | Existing Pearl 192/512 and maskable icons; existing Apple touch icon |

This manifest and the scoped preferences route return 404 outside local/private
development, even if the general preview flag is explicitly enabled in staging or
production. Disabled previews also return 404. No service worker is added.

For the physical iPhone test:

1. Keep the existing Live Winds and Bermuda Golf icons installed.
2. In iPhone Safari on the same Wi-Fi, open
   `http://192.168.4.60:5011/live-trace/1`.
3. Use **Share → Add to Home Screen → Add**, keeping the name **Live Trace**. The
   prototype's **More → Install Live Trace** guide now targets only this app.
4. Launch the new Live Trace icon: it should open `/live-trace/1` in standalone.
5. Choose a station/period, background or lock the phone, then resume. The same
   Live Trace view should remain, with the existing bounded freshness recovery.
6. Open its scoped analytics preferences (five taps on the Install App heading).
   A short absence preserves preferences; at least two minutes away returns to
   `/live-trace/1`, never `/winds/1`. Normal in-page navigation is not time away.
7. Open Map and Tides in the installed app and check their return links. Replay
   opens separately in a browser.
8. Relaunch the original Live Winds and Golf icons and confirm their existing
   names, launch destinations, installation guides and resume behaviour.

`pwa.js` runs only on development prototype documents. It detects iOS or manifest
standalone mode, has a separate `upwind:live-trace:pwa-background:v1` session key,
preserves live history URLs, and redirects secondary prototype pages after the
existing two-minute absence policy. It also targets out-of-scope same-origin links
to a separate browser context, keeping production tools out of this installed
window. Ordinary browser visits retain their previous link behaviour. No code is
injected into production pages or Golf. There is no global cookie/localStorage
switch that could alter another app's resume destination.

The prototype's `/live-trace/analytics-preferences` page stays within its scope,
reuses the existing analytics exclusion implementation and preference keys, and
accepts only Live Trace history URLs as return targets. The old preferences page
is unchanged. Its exact origin/browser/app storage context still determines
exclusion, as before.

Manifest identity and scope follow the documented
[manifest id](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/id)
and [scope](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/scope)
semantics. Native iPhone installation and actual OS suspension remain physical
acceptance checks; browser emulation cannot perform them.

## Configurable forecast presentation

Defaults preserve a continuous numerical time axis with 80% history and
20% future:

| Setting | Default |
| --- | --- |
| `LIVE_TRACE_FORECAST_MINUTES_1` | 15 |
| `LIVE_TRACE_FORECAST_MINUTES_3` | 45 |
| `LIVE_TRACE_FORECAST_MINUTES_8` | 120 |
| `LIVE_TRACE_FORECAST_RESOLUTION` | `1h` (`2h` also supported) |

The horizon settings are environment variables read at startup; valid values are
1–1440 minutes. Invalid settings fall back to their defaults. Flask tests or a
future approved integration can set `LIVE_TRACE_FORECAST_MINUTES` as a mapping.
Changing the horizon changes its proportional width honestly; the graph does not
stretch time to force a particular width. Resolution is independent of horizon.

### Real-world testing refinements (December 26, 2026)

The default windows are now 60 + 15, 180 + 45 and 480 + 120 minutes: 80% history
and 20% forecast on the same continuous time axis. Forecast shading, direction
arrows, tooltip coverage and clipping follow those bounds. Mobile time labels
retain the observation boundary and forecast endpoint, with an intermediate
forecast label only when there is sufficient space. Narrow charts center the
endpoint labels to keep them separated. Native markers remain limited to actual
forecast timestamps within the displayed window; clipped line endpoints retain
their existing interpolation and have no marker unless they are native.

The Wind legend is a plain turquoise 2px line matching the observed trace.
The prominent latest-observation dot, selected-reading dots and tooltip behavior
remain unchanged. The page uses version 8 of the preview CSS and chart script.

Verification: the full suites passed 142 Python and 154 JavaScript tests; the
additional native-marker endpoint regression passed in the 20-test Windguru
suite, and the final chart changes passed all 27 focused JavaScript tests.
All 18 browser views passed: three periods in mobile Chrome at 390px and 430px,
WebKit at 390px and 320px, WebKit Home Screen emulation and desktop Chrome.
Checks cover rendered 80:20 geometry/shading, label spacing, native markers,
arrow alignment, retained latest dot, line-only legend, forecast-end inspection,
keyboard dismissal, refresh, attribution, external links and station isolation.
Weather fixtures are explicitly labelled QA; browser/API traffic to Windguru is
intercepted. Screenshots and combined results are in
`/private/tmp/live-trace-chart-refinements/`. These are browser checks, not a new
physical-iPhone acceptance run. The local server on port 5001 was restarted and
returned HTTP 200 with a 15-minute forecast window and available WG Mix data.
All changes remain local on `live-trace-redesign`; no merge, push or deployment.

`ForecastProvider.forecast(station, start, end, now, resolution)` returns provider,
model, station, simulation flag, issue/retrieval/expiry timestamps, units, native
resolution and native points. The current route accepts **only simulated** output.
`SimulatedProvider` generates deterministic UTC-aligned hourly or two-hourly
samples independently of the observed wind, including bracketing samples.

Validation rejects stale, future-issued, expired, mismatched, non-finite,
unordered, excessively gapped or insufficient speed coverage. Gust and direction
can independently be absent. Speed/gust interpolate linearly; direction follows
the shortest circular arc, with exactly opposed directions left undefined.
There is no extrapolation. Plot vertices are native timestamps plus interpolated
clipped endpoints, not a synthetic five-minute sample grid. Only native vertices
receive hollow markers. Both forecast lines are dashed and use the shared wind
scale. There is no segment connecting observation and forecast datasets.

Every forecast is labelled **Simulated forecast · not Windguru data**. Only the
**Windguru Forecast ↗** text/symbol anchor links externally. The swatch, shading,
forecast plot and inspection panel do not navigate. The separately linked
Direction arrow strip opens only the local direction-history placeholder.
Forecast expiration and stale observations remove forecast datasets in retained
documents as well as on reload.

## Observations and measurement definitions

One call to the unchanged `fetch_sheet_csv` reader uses the existing station
mapping and 123-row dashboard range, including its Pearl export fallback. No
second fetch is used to obtain a timestamp. The frame is copied into validated,
chronological records without mutating shared inputs. Freshness time is checked
after acquisition so slow upstream responses cannot make the readings appear
younger. No new observation cache or background poller is introduced.

The observation boundary is the latest published station row's timestamp, never
wall-clock NOW. Readings with an invalid latest speed or excessive future time
are unavailable rather than silently promoting an older publication. The shared
flatline detector is reused. Readings at least six minutes old are explicitly
stale, retain their actual historical boundary and have no trend or forecast.

Sheet times are interpreted as Bermuda wall time and converted to epoch seconds.
Ambiguous/nonexistent DST times are rejected. All client labels explicitly use
Atlantic/Bermuda, including tooltips with date and timezone. Original timestamps
drive both chart geometry and direction arrows. Missing rows insert null breaks;
missing individual speed/gust values remain null. Observed speed/gust lines use
standard cubic interpolation at `tension: 0.4`, with bounded control handles as
described below. Actual samples and gaps are preserved.
The zero-based scale automatically includes observed and forecast speed/gust peaks.

## Direction arrows, smoothing and direction-history navigation follow-up

The compass needle and every observed/simulated direction arrow now point
**towards** wind travel. `travelBearing` adds 180 degrees only when rendering;
station readings, historical bearings, forecast direction interpolation and all
statistics remain meteorological FROM bearings. Main text and inspection still
say, for example, **From NNE 022°**. The compass's accessible description explains
both travel and source bearings. No Wind Map implementation was changed.

At the initial follow-up, the `tension: 0.3`/monotone observed-line settings were checked in the
actual Chart.js 4.4.1 renderer, rather than assumed from configuration. Curved
Bezier segments are active for both speed and gust in every view. Samples along
each rendered segment stayed between the adjacent observations; original points,
timestamps and null-data breaks remain unchanged. Forecast lines remain straight,
dashed and separate. No smoothing/filtering of the measured data was introduced.
Chart.js documents the [monotone interpolation behaviour](https://www.chartjs.org/docs/latest/charts/line.html#cubicinterpolationmode).

The bottom 38 pixels already reserved for direction arrows now have a native
anchor covering the whole strip. **Direction** replaces the old From label, with
the turquoise **History ›** link caption immediately alongside it. Both sit above the arrow row within the same
reserved area, so chart dimensions and timestamp-to-pixel alignment are unchanged.
The link remains within the development PWA scope and supports keyboard activation.
Versioned CSS/JS URLs ensure a page refresh obtains the updated presentation.

`/live-trace/direction-history?station=<station>&return_hours=<1|3|8>&forecast_resolution=<1h|2h|off>`
is a gated, station-aware placeholder only. It identifies the planned **3-hour**
view and provides a back link retaining the selected station, source period and
forecast setting. It has no wind/tide/forecast fetch and no chart, and never
redirects to the production dashboard. Full direction-history development is
deferred, as are satellite mapping, Tides redesign, Replay and real forecast APIs.

Verification after the initial follow-up: **113 Python tests**, **128 JavaScript tests**
and **24 mobile views** passed. The mobile matrix is Chrome and WebKit at 320×568,
375×667, 390×844 and 430×932, for each of 1h/3h/8h. Tests cover actual rendered
curves, zero-based scale bounds, original observations, missing-data breaks,
arrow rotation/alignment, full-width strip touch targets and placeholder/back
navigation. Analytics collection and all Windguru requests are intercepted.
Production chart/data/map/installation files remain unchanged from main.

Results, test logs, baseline captures and updated real-station screenshots are in
`/private/tmp/live-trace-direction-review/`. Representative images:

- `webkit-390x844-1h.png`
- `webkit-390x844-3h.png`
- `webkit-390x844-8h.png`
- `chrome-430x932-1h.png`
- `webkit-direction-history-placeholder.png`

Re-run the focused browser review with the existing optional Playwright tools:

```sh
PLAYWRIGHT_MODULE=/private/tmp/live-trace-browser/node_modules/playwright \
PLAYWRIGHT_BROWSERS_PATH=/private/tmp/live-trace-browser/browsers \
node tools/review_live_trace_direction.cjs
```

The review may reuse the unmodified, pinned Chart.js asset from
`/private/tmp/live-trace-direction-review/chart.umd.4.4.1.js` to avoid CDN latency;
it verifies the runtime version. The application still uses its existing CDN URL.

## Physical-iPhone UI refinements

Observed wind and gust now use Chart.js standard cubic Bezier interpolation at
`tension: 0.4`. The prototype-only `liveTraceObservedSmoothing` plugin shortens
rendered control handles where necessary, preserving shared tangents while
keeping each segment's controls ordered in both time and speed. This prevents
overshoots and extra turning points between readings. It runs before dataset
drawing so both the line and wind fill use the bounded geometry. It changes no
data points, timestamps, statistics or missing-data edges. Forecast datasets
retain their original straight dashed styling and interpolation.

The inspection panel now has exactly three lines: Bermuda time and status,
wind/gust in knots, and meteorological FROM direction. Simulated forecast values
are explicitly labelled, including native versus interpolated values. Full date
and timezone remain in the accessible description and title. The panel is at
most 230px wide and 54px high at normal text size. It chooses the least occupied
of four plot corners by sampling the rendered curves, staying above the direction
strip and within the chart container. Avoiding overlap is best effort when the
plot is crowded. The tooltip and vertical selection line clear together after
two seconds of inactivity; selecting another reading restarts the timer. Active
touches pause dismissal until release, with native touch and pointer fallback
handling consistent with Activity Conditions. Escape, outside taps, backgrounding
and page exit clear the selection immediately.

The muted Direction caption is followed immediately by **History ›**, using the
same turquoise as Wind Map and Tides. There is no separate far-right chevron.
The whole strip remains a station-aware native link to the existing placeholder.
Arrow coordinates, the 38px strip and overall chart dimensions are unchanged.
Prototype CSS/JS cache versions are now `v=3` for physical-phone refreshes.

Current review artifacts and test logs: `/private/tmp/live-trace-ui-refinements/`.
The full automated suites passed **113 Python tests** and **133 JavaScript
tests**. The **24-view** mobile matrix passed in Chrome and WebKit at 320×568,
375×667, 390×844 and 430×932, across all three periods. Rendered controls and
sampled curves stay between adjacent observations without time reversals or
extra extrema. Tests retain the original data, null gaps, zero/dynamic axis,
forecast styling, arrow alignment and chart footprint; verify three-line tooltip
size and placement, two-second dismissal/restart of both panel and selection,
touch holds/releases, keyboard/outside dismissal; and exercise the full strip
and station-aware placeholder/back navigation. **Six additional focused views**
(both engines × all three periods at 390×844) passed the forecast-text check,
verifying that the compact panel contains every text line without overflow.
Final captures wait for the independent tide request to finish.

Representative screenshots: `webkit-390x844-1h.png`,
`webkit-390x844-3h.png`, `webkit-390x844-8h.png`,
`webkit-390-1h-tooltip.png` and `webkit-390-3h-forecast-tooltip.png`.
Additional tooltip readability captures/results are in `tooltip-review/`.
The focused review accepts `LIVE_TRACE_REVIEW_PROFILES=390x844` and
`LIVE_TRACE_DIRECTION_OUTPUT=<directory>` for targeted captures, retaining the
full four-size matrix by default. No production dashboard, installation,
Bermuda Golf or Activity Conditions source file was changed.

## Inline icon refinement

The trend indicator uses inline SVG paths for increasing, decreasing and steady
wind, with rounded Lucide-style strokes in the existing turquoise. The measured
30×20px icon slot is unchanged; a centred 30px SVG keeps all states aligned.
Unavailable/stale readings use the same SVG minus while retaining their existing
status text. Trend arithmetic and thresholds are unchanged. Windguru Forecast's
external-link glyph is now a small outlined SVG inheriting the lavender label
colour. The link destination, new-tab behaviour and rel attributes are retained,
with an accessible external-site description. The legend keeps its prior line
height so the chart does not move. No icon library or new icon background is used.
Prototype CSS/JS URLs now use `v=4`.

Review artifacts and logs are in `/private/tmp/live-trace-icon-review/`.
The existing focused suites passed 24 Python and 27 JavaScript checks.
All 35 browser cases passed, covering iPhone WebKit at 320px and 390px, Android Chrome,
desktop Chrome and desktop WebKit, all history periods and up/down/steady/missing
trend states. The check compares trend-slot, card and chart coordinates with the
pre-change captures. These are browser profiles, not physical OS device tests.

## Cleaner observed trace and chart explanations

Wind observations no longer have visible historical dots in any period. The
existing bounded cubic interpolation and tension `0.4` remain unchanged. A solid
turquoise dot marks the latest observation; inspecting a historical reading adds
a dot at that reading's actual timestamp/value, with a light outline. Selecting
the latest reading highlights its existing dot rather than duplicating it.
Missing wind values and gaps receive no marker. Forecast inspection adds no
observed marker. Gust styling and hollow native forecast markers are unchanged.

The marker decoration uses the existing wind dataset's rendered coordinates and
selection state. It draws no new data points and changes no source values,
timestamps or calculations. The existing x-based nearest-reading selection,
10px point hit radius, touch/keyboard handling and compact tooltip remain. The
two-second idle dismissal clears both selection marker and vertical indicator;
the latest-reading marker persists. Chart dimensions, zero-based dynamic scaling,
direction alignment, navigation and inline SVG icons are retained.

**Understanding the chart** replaces the technical disclosure. Five turquoise
headings introduce the owner-supplied explanations, with muted body text and an
explicit simulated/not-Windguru notice. Pearl alone receives its verified
five-minute reporting, nominal two-minute mean/three-second gust and true-north
wording. Other stations retain their unverified averaging/north-reference caveat;
the Crescent model remains labelled as estimates. The compact summary uses
selected-period coverage/expected count, minimum speed and circular mean direction
(bearing plus compass point). Missing values stay unavailable rather than zero.

**Development details** is now a separate page, linked from More only for the
local/private development prototype. It retains precise firmware/sample-window
definitions, statistical conventions, simulation resolution controls, forecast
metadata, temporary navigation notes and the original-dashboard link. Generic
forecast explanations remain provider-independent so the simulation notice can
be updated after permission and real WG Mix access. No forecast API was added.
Prototype CSS/JS cache versions are `v=5`.

The complete suites passed **116 Python** and **135 JavaScript** tests. Current
mobile review artifacts and logs are in `/private/tmp/live-trace-clean-trace-review/`.
The **24-view** Chrome/WebKit mobile matrix passed at 320×568, 375×667, 390×844
and 430×932 across all periods, plus **18 station/period selections** for the
three other sources and both relocated simulation-control checks. The focused
browser review checks rendered marker coordinates and removal,
nearby touch selection without visible dots, tooltip timing/reselection, preserved
curves/gaps/scales, period summaries and development controls. It also exercises
the station selector and all periods for Crescent, NMB and the Crescent model.
Updated screenshots include `webkit-390x844-1h.png`, `webkit-390x844-3h.png`,
`webkit-390x844-8h.png`, `webkit-390-3h-tooltip.png` and
`webkit-390-1h-understanding.png`. Analytics collection and Windguru requests
were intercepted. Production Live Winds, shared data/installation code and Golf
remain unchanged; all edits remain local on `live-trace-redesign`.

## Landing and More menu housekeeping

The landing page ends with **Understanding the chart**. The Development details
section and its divider have been removed entirely. **More → Development details**
now opens `/live-trace/development?station=<station>&return_hours=<1|3|8>&forecast_resolution=<1h|2h|off>`.
The route and menu link are gated to the enabled local/private development
prototype; staging, production and public-host requests have no navigation link
and the route returns 404 before data retrieval. The page reuses the existing
preview handler's read-only station/simulation acquisition, with no chart or tide
request. Forecast issue metadata is explicitly labelled in UTC. A native GET form
preserves station/period while applying the selected simulation resolution back
to Live Trace. The separate back link retains the current settings and PWA scope.

More no longer lists Station information. Its underlying route/content and the
About link/page remain intact. Radar uses the same outlined SVG path as Windguru,
inherits turquoise and retains the original destination, new-tab attributes and
48px touch row. The remaining menu labels contain no native arrow emojis. Other
destinations, chart code, wind acquisition and simulated forecasts are unchanged.
Prototype CSS/JS cache versions are `v=6`.

Verification passed **117 Python tests**, **135 JavaScript tests** and **12 mobile
housekeeping views**: Chrome and WebKit at 320×568, 375×667, 390×844 and 430×932,
with all periods checked at 390px. A before/after comparison confirms identical
chart, trend and Understanding section rectangles above the removed section.
Both engines additionally exercised the development controls, outage choice,
return navigation, touch inspection and two-second dismissal. Tests cover
development-route gating, safe default parameters, every station/period and
unavailable forecasts. Windguru, Radar and analytics requests were intercepted.

Artifacts: `/private/tmp/live-trace-housekeeping-review/`. Representative images:
`webkit-390-1h-landing.png`, `webkit-390-1h-understanding.png`,
`webkit-390-1h-more.png`, `webkit-390-development.png` and
`webkit-390-development-controls.png`. Re-run with the optional Playwright setup:

```sh
PLAYWRIGHT_MODULE=/private/tmp/live-trace-browser/node_modules/playwright \
PLAYWRIGHT_BROWSERS_PATH=/private/tmp/live-trace-browser/browsers \
node tools/review_live_trace_housekeeping.cjs
```

The review uses `--before` for an intentional pre-change capture and can reuse the
unmodified Chart.js 4.4.1 asset in its output directory to avoid CDN latency.

For statistics, `(boundary - period, boundary]` excludes the opening endpoint to
avoid double counting. The opening reading can still be drawn for chart context.
The mean is the scalar mean of reported speeds; the peak is the maximum reported
gust. Coverage, minimum speed and circular mean direction remain in details.
Trend compares `(boundary - 15m, boundary]` against `(boundary - 30m, boundary -
15m]`, requiring three sufficiently spaced valid speed samples in each. Neither
period means nor trends reconstruct continuous wind between publications.

Available Pearl firmware was inspected read-only at:

`/Users/jayriihiluoma/Documents/WeatherStations/pearl-station/src/main.cpp`

- Lines 141–154: field block 300 seconds, nominal sampling 1 Hz, mean window 120
  samples, gust window three samples and gust lookback equal to the field block.
- Lines 475–586: speed is the scalar mean of the last min(120, valid sample count)
  samples; direction is their unweighted circular mean; gust is the maximum
  running three-valid-sample mean in the block. State resets each block.
- Lines 769–789: speed and gust are converted to knots for transmission.
- `app/wind_map_config.py` independently records owner-confirmed true-north
  alignment, with zero magnetic correction.

Thus Pearl retains **WIND / 2 MIN AVG** and **GUST / 5 MIN**, with the three-second
gust definition explained in details. These are nominal periods: missing input
can change the elapsed coverage of the valid samples. The sheet does not carry
sample-count/quality flags. Physical deployed firmware version and precise
sheet-timestamp latency relative to block completion remain unverified. These
limits are inherited from acquisition, not solved by interpolating the chart.
Other stations deliberately have no Pearl-specific window labels; Crescent model
is visibly labelled modelled, including in chart inspection.

## Navigation, installation, freshness and independent tides

The new shell/CSS/JS is isolated. More links to existing functionality, including
the original dashboard, Sessions, Tides, Tidal flow, Activity Conditions, Radar,
Golf, station information, About, Upwind Sports and the reused installation
dialog, configured only for Live Trace in development. Replay temporarily opens
`/windput`; no Replay feature is implemented.

Live Trace opens the native 10-metre Balanced map at `/live-trace/map` from the
Map tab and Wind map link. It loads the original Balanced image if the larger
image fails. The return link preserves the selected wind view or tide date.
The original dashboard uses `/wind-map` with a return to `/winds/1`. Existing Live Winds
secondary-page long-absence navigation and manifest launches retain `/winds/1`.
Installed Live Trace opens legacy tools in a separate browser context and uses
its own scoped lifecycle controller, as described above.

The prototype now uses its own in-place refresh controller, preserving the
established five-minute observation-age policy and the existing station-scoped
`pearl_auto_refresh:live-trace:<station>` cooldown records. The shared production
refresh module is unchanged. Checks still run on lifecycle/connectivity events
rather than continuous polling. Manual refresh preserves query, period, scroll,
focus and the chart instance, and does not reload or alter zoom. A local display
timer ages the header and hides expired forecasts without fetching weather.

The unchanged analytics include evaluates exclusion before Google initialization.
New deliberate events are `live_trace_station_select`, `live_trace_period_select`,
`live_trace_chart_inspect` and `live_trace_refresh`. Automatic age changes and
refreshes emit no custom event. The hidden five-tap Install App heading and
desktop shortcut retain access to analytics preferences, with return to the
prototype URL. The development prototype uses its own manifest, Apple title and
single-app install configuration, reusing existing icons and instruction code.
Closing installation restores focus to the More button.

## Pull-to-refresh and in-place updates

The top-right button and pull gesture use the same controller and gated JSON
endpoint, `/live-trace/data/<1|3|8>?station=<station>&forecast_resolution=<1h|2h|off>`.
The endpoint reuses the presentation adapter and validation used by page loads;
unavailable observations return 503 while stale historical snapshots remain
available. The client validates station/period/resolution, timestamps and data
shape before updating the hero, compass, trend, chart, period summaries and
reading timestamp together. It keeps the existing Chart.js object, actual
observations, missing-data gaps, bounded `0.4` curves, zero-based scale and native
forecast-marker semantics. Tide retrieval stays independent and non-overlapping.

Pull starts only with one finger already at the document top and outside chart,
links, controls, dialogs or independently scrolling content. A roughly 90px pull
arms refresh; releasing triggers it. A 34px turquoise SVG indicator shows progress
and loading without moving page content. Short, cancelled, horizontal, upward or
multi-touch gestures reset. A gesture begun while scrolled down cannot re-arm
when it reaches the top. Desktop mouse/trackpad scrolling does not trigger a pull.
Root overscroll suppression plus a non-passive handler on the first eligible
downward move prevent native/custom refresh duplication where supported.

Requests are coalesced, with a three-second repeat guard after completion. The
25-second deadline covers both response and JSON-body delivery, aborts on exit,
and resets on failure. Errors retain readings and status warnings, with brief
accessible feedback above the bottom navigation. Older responses cannot replace
newer data; an unchanged response cannot clear a displayed stale warning. A newly
received, recent station timestamp is required to recover from stale data.
Lifecycle bursts share one request and the five-minute cooldown; successful
updates use the latest observation age. Wall time covers iOS suspension where
the monotonic clock may pause. Blocked/corrupt storage disables automatic attempts
while leaving manual refresh available, matching the established policy.

All forecast consumers now use `ForecastCache.get`, with no force-refresh API.
Its provider-independent prototype store is process-local, retains original
issue/retrieval/expiry metadata, provides an hour of coverage headroom, coalesces
generation and backs off after failures. Pages, period changes, development
details and refreshes share cached simulated native points. No Windguru API was
implemented or called. The future WG integration must replace/wire this adapter
to the deployment-wide shared WG cache and its normal revalidation policy;
manual client requests must continue to be ordinary cache reads, never a
per-gesture provider fetch or cache invalidation. This prototype accepts only
payloads explicitly marked simulated. No observation cache was added.

Verification: **123 Python tests**, **148 JavaScript tests**, **15 refresh views**
and an additional actual-Pearl JSON round trip without navigation. Browser cases
cover iPhone Home Screen/Safari profiles at 390px, small iPhone at 320px, Android
Chrome at 393/430px using CDP native touch input, and desktop Chrome/WebKit. All
three periods, another station/model, two-hourly resolution, request coalescing,
rapid-repeat suppression, failures, malformed JSON, timeout, stale/older responses,
resume bursts, ignored gestures and retained tooltip dismissal are exercised.
Controlled update/failure responses are QA fixtures, not recorded station data;
pull/working screenshots are captured before fixtures change the real readings.
The separate live integration check calls the actual local endpoint. Analytics
collection and Windguru traffic are blocked by the review harness.

Artifacts: `/private/tmp/live-trace-refresh-review/`, including `results.json`,
`python-tests.log`, `javascript-tests.log`, and `final/ios-app-pull-ready.png` /
`final/ios-app-refreshing.png`. The review uses the existing optional Playwright
setup with `tools/review_live_trace_refresh.cjs`; `--smoke` captures one iPhone
case, `--live` performs a real local endpoint check, and
`LIVE_TRACE_REFRESH_PROFILES` / `LIVE_TRACE_REFRESH_OUTPUT` narrow/relocate runs.
Prototype cache versions are `v=7`.

Physical iPhone acceptance remains necessary in both installed Home Screen and
ordinary Safari: native refresh suppression and rubber-banding, threshold feel,
safe-area/address-bar placement, normal scrolling back to the top, chart touches,
and offline/lock/unlock recovery during an in-flight request. Desktop WebKit
touch-event emulation cannot reproduce Safari's browser UI or iOS suspension.
WebKit has a [reported native pull-to-refresh suppression issue](https://bugs.webkit.org/show_bug.cgi?id=275947),
so CSS support alone is not treated as evidence of physical acceptance. Review on
the same Wi-Fi with the local server running; no Home Screen reinstallation is
required, but refresh/reopen once to obtain the new script.

`/live-trace/tide` independently calls the existing NOAA high/low helper, validates
the next tide state and returns a minimal safe response. The browser applies a
12-second timeout and an unavailable fallback. The HTML/wind response never
waits for NOAA. Full tide and flow pages remain accessible.

## Verification and screenshots

Commands:

```sh
PYTHONDONTWRITEBYTECODE=1 /Users/jayriihiluoma/miniconda3/envs/pearl311/bin/python -B -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/*.test.cjs
```

The full suites passed after the PWA follow-up: **111 Python tests** (89 existing +
22 prototype tests) and **127 JavaScript tests** (106 existing + 12 chart/data tests
and nine PWA/lifecycle tests).

The optional browser tool uses Playwright solely for review. No app dependencies
were installed or changed. For this session Playwright and WebKit were installed
in `/private/tmp/live-trace-browser`, reusing installed Chrome:

```sh
PLAYWRIGHT_MODULE=/private/tmp/live-trace-browser/node_modules/playwright \
PLAYWRIGHT_BROWSERS_PATH=/private/tmp/live-trace-browser/browsers \
LIVE_TRACE_REVIEW_ENGINES=chrome,webkit node tools/review_live_trace.cjs
```

`LIVE_TRACE_REVIEW_URL` and `LIVE_TRACE_REVIEW_OUTPUT` optionally override the
server and output directory. The tool intercepts Google tag/collection endpoints
and blocks any Windguru request. Its screenshots use actual station data; outage
and lifecycle checks are controlled tests, not changes to upstream services.
Results and images are in `/private/tmp/live-trace-review/`.

The Phase 1 browser run passed 24 scenarios, twelve each in Chrome and WebKit.
They cover four actual-data phone sizes (320×568, 375×667, 390×844 and 430×932),
touch/keyboard inspection, period/resolution changes, modelled station selection,
More/cross-app links, forecast outage, delayed/failed tides, forecast expiry and
stale readings, simulated standalone resume, manual refresh/scroll restoration,
orientation changes, chart-library failure, installation focus and analytics
exclusion/preferences return. Google collection was intercepted, and no Windguru
request occurred. Logs are `python-tests.log`, `javascript-tests.log` and
`results.json` in the same review directory. `git diff --check` passed.

The development-PWA follow-up passed **28 browser scenarios**, fourteen each in
Chrome and WebKit. In addition to the preceding checks, these verify the separate
manifest and unchanged Live Winds identity, Live Trace installation name/guide,
in-scope preferences, isolated legacy-tool links and a long standalone absence
returning from preferences to `/live-trace/1`. Analytics collection was intercepted.
The native iPhone install itself is left for the owner's physical test.

Representative screenshots are `chrome-pearl-390x844.png`,
`webkit-pearl-390x844.png`, `chrome-pearl-320x568.png`,
`chrome-pearl-3h.png`, `chrome-pearl-8h-two-hourly.png` and
`chrome-forecast-inspection.png`. Both viewport and full-document phone captures
are retained. The 390×844 layout was visually compared with the v4 PDF and tightened
so fresh-data chart, direction strip and tide fit above the fixed bottom bar.
Small phones scroll; large text/outage notices can also require scrolling.

Automated browser checks cannot prove physical iOS suspension, installation,
notch handling or OS storage persistence. No installed apps were deleted or
replaced. Physical Home Screen acceptance and desktop adaptation remain for review.

## Deliberate differences and remaining review

- Approved zero-based dynamic axis replaces the PDF's non-zero lower bound.
- Real hourly/two-hourly sample spacing replaces the demo's apparent five-minute
  forecast detail. Short horizons can have no native in-range marker; inspection
  explicitly identifies the interpolation between bracketing samples.
- Local-preview and simulation labels prevent source confusion. Forecast gust is
  also shown as a separate, muted dashed line, with no observational bridge.
- Reading/forecast details expose coverage and measurement definitions without
  crowding the primary display. Smaller phones use ordinary vertical scrolling.
- The original Wind Map and Live Winds launch/secondary-page return destinations
  remain the original dashboard. The development Live Trace PWA now has a separate scoped
  manifest and resume target; no shared production manifest/navigation was changed.
- No real forecast permission/access/resolution is assumed. No Windguru forecast
  data was accessed. Future provider integration requires separate approval.
- Confirm the deployed firmware and station metadata for non-Pearl sources.
- No desktop design or new Replay functionality is included.

## Files and rollback

Modified: `app/__init__.py` (isolated registration only).

Created:

```text
app/live_trace/__init__.py
app/live_trace/data.py
app/live_trace/forecast.py
app/templates/live_trace/page.html
app/templates/live_trace/_pwa_head.html
app/templates/live_trace/analytics_preferences.html
app/templates/live_trace/direction_history.html
app/templates/live_trace/development.html
app/static/live-trace/live-trace.css
app/static/live-trace/live-trace.js
app/static/live-trace/pwa.js
app/static/live-trace/refresh.js
tests/test_live_trace.py
tests/live_trace.test.cjs
tests/live_trace_pwa.test.cjs
tests/live_trace_refresh.test.cjs
tools/review_live_trace.cjs
tools/review_live_trace_direction.cjs
tools/review_live_trace_housekeeping.cjs
tools/review_live_trace_refresh.cjs
docs/live-trace.md
```

To disable the preview, stop the local preview server and start the application
without LIVE_TRACE_ENABLED (or set it to 0). All production URLs continue working;
preview URLs return 404. There are no data migrations, shared cache changes,
service workers or production settings to undo. The separate development icon is
only a local test installation; leave existing production icons intact. Any future
release must record its deployment baseline and obtain separate approval.

## Public name and home branding

The redesigned application is publicly named **Live Winds**. Its technical
`live-trace` routes, module names, configuration keys, installation app key,
manifest id `/live-trace/`, scope, start URL, storage keys and icon assets remain
unchanged. The original dashboard and Bermuda Golf keep their existing branding
and installation metadata. The shared map template changes its title/back label
only when opened through the redesigned application.

Visible names in page titles, return links, More/install UI and analytics/development
pages, along with the redesigned manifest name/short_name and Apple web-app title,
use Live Winds. Existing Home Screen artwork and launch destinations are preserved.
Previously saved iOS Home Screen labels may retain their saved name; updating the
webpage metadata does not guarantee a rename of an existing user-created icon.
New installations receive the Live Winds name. No reinstall or storage reset is
required for the compatibility-preserving changes.

Every existing sail SVG in the landing, Tides and Direction History headers is
wrapped in an accessible “Back to Live Winds” home link. Its URL preserves the
selected station, original wind timeframe and forecast resolution, including when
the Direction History timeframe differs. A 44×44 CSS-pixel invisible pseudo-element
extends the touch target without changing the sail's dimensions or flex geometry.
Links remain in `/live-trace/` and the same installed window.

Direction History uses the Tides pattern of blank space above the header:
`padding-top: calc(env(safe-area-inset-top) + 12px)` on the shell, with no safe-area
padding inside the header. Header height remains 58px; chart-height calculations
and all subsequent component spacing are unchanged. The existing status-bar blur
continues to cover only the safe-area band.

Verification: 152 Python tests and 169 JavaScript tests pass. The local WebKit
review `tools/review_live_winds_branding.cjs` checks home navigation, unchanged
sail geometry, hit-target size, public names, manifest identity and simulated
standalone safe areas. Because desktop WebKit emulation exposes zero hardware
insets, review-only CSS substitutes representative 0/20/59px top insets at
320/390/430px viewport widths; production CSS retains env() throughout. Physical
iPhone status-bar compositing and existing-icon label updates require device
review. Screenshots and measurements: `/private/tmp/live-winds-branding-review`.

### Shared secondary-page safe areas

`safe-area.css`, loaded only by the redesigned PWA head, now defines
`--lt-safe-header-top: calc(env(safe-area-inset-top) + 12px)`. Tides and Direction
History reuse that value with their previous expression as a fallback, preserving
both pages' geometry. The landing page layout and chart dimensions are unchanged.

The existing PWA lifecycle detector adds `lt-standalone` to the root only when
`navigator.standalone` or display-mode detection identifies an installed window.
At coarse-pointer viewport widths up to 1024px, only the redesigned map receives
a navy strip above its header. Its original internal top padding/minimum header
height are replaced rather than stacked, conserving map area. Ordinary browsers,
desktop and the original dashboard map retain their prior layout. The development
page moves its preview strip below the shared clearance; analytics preferences
uses that clearance as a minimum top margin. No content is clipped or hidden.

`tools/review_live_winds_safe_area.cjs` passed 54 geometry comparisons covering all
six redesigned pages in portrait and landscape standalone mode, ordinary mobile
browsing and desktop (including desktop standalone). Review-only 0/59px insets
substitute for hardware safe areas unavailable in desktop WebKit. Landing/chart
geometry matched the baseline exactly. With a 59px portrait top inset, map area
was reduced by only 4px while its controls moved below the full clearance. Map
Explore toggling, preserved return URL and loopback/LAN accessibility passed.
Screenshots and measurements: `/private/tmp/live-winds-safe-area-review`.
The full regression suite passed 152 Python and 169 JavaScript tests; the final
secondary-template changes also passed the focused Live Trace/Tides suite.
Physical iPhone status-bar compositing remains a device-review limitation.
