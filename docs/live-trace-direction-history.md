# Direction History (local preview)

Entry: `/live-trace/direction-history`, default 3 hours. Optional `hours=1|3|8`,
`station`, `return_hours` and `forecast_resolution` preserve navigation context.
The landing page's existing link now opens the implemented route. Live remains
active in the shared bottom navigation. Legacy dashboard charts are unchanged.

## Observations and geometry

The existing read-only station adapter supplies five-minute observations. No
Windguru cache or provider is accessed by this page or its refresh endpoint.
The window ends at the latest station publication, including when stale. All
clock labels explicitly use Atlantic/Bermuda; elapsed UTC time controls spacing
across DST changes. Inspection includes date and zone offset to distinguish
repeated autumn clock times. Missing directions break the line; timestamp gaps
greater than 1.5 reporting intervals break it too, matching the existing adapter.
The boundary observation can be drawn but is excluded from statistics, matching
the landing page's half-open `(latest − hours, latest]` statistics window.

Directions are FROM bearings. The reused compass needle rotates to FROM + 180°.
Each observation has equal weight. The circular mean is atan2(sum sin, sum cos),
normalised to [0,360). Signed deviation is `(bearing − mean + 540) % 360 − 180`.
The horizontal scale is always −180 to +180, with 45° grids and 90° labels.
The only plotted dot marks the latest publication, if its direction is valid.
No smoothing, resampling, forecasting or interpolation of observation values occurs.
Straight line segments are visual connectors, not additional measurements.

A segment crossing the ±180 edge is split at the interpolated crossing time;
the other half continues at the opposite edge. The edge vertices are geometry,
not observations and cannot be inspected. Exactly opposed consecutive bearings
have ambiguous rotation and are disconnected instead of inventing a direction.

## Mean reliability

We suppress an undefined resultant and require at least eight valid selected
samples plus a finite-sample Rayleigh p approximation below 0.05. The eight-sample
guard avoids applying the approximation to extremely small samples; 0.05 is a
conventional uniformity-screening level, not a new wind-variability category.
Opposing/balanced and broadly dispersed samples fail this screen. Because station
observations are serially correlated, this is a conservative display heuristic,
not a claim of independent-sample confidence or proof of a single wind regime.
When it fails, show “Mean unavailable” and retain the current direction and
inspection of genuine historical bearings, without plotting arbitrary offsets.

## Summary methodology

Two metrics are always shown, with muted labels and warm-sand values:

- **Variation from mean:** minimum and maximum signed shortest angular deviations
  among valid observations in the existing half-open statistics window. Values
  are rounded to the nearest whole degree, with explicit minus/plus signs and no
  negative zero. An unreliable full-window mean makes this metric unavailable.
- **1h/3h/8h net shift:** shortest signed angular difference between circular
  averages in `(start, start + 15 minutes]` and `(end − 15 minutes, end]`.
  Endpoint windows are fixed clock windows; gaps never cause them to slide.
  Each needs at least three valid observations (the native five-minute feed's
  complete 15-minute sample). As with the full-window mean, reject an undefined
  resultant and a finite-sample Rayleigh approximation p ≥ 0.05. This short-window
  screen is a display heuristic, with particularly limited confidence from only
  three serially correlated samples; it is not a statistical confidence claim.
  Round the absolute angular difference to whole degrees, followed by clockwise
  or anticlockwise. Rounded zero is shown as **0°**. Exact 180° differences are
  unavailable because their rotation direction is ambiguous. Missing or unreliable
  endpoint averages show **Unavailable**, with explanatory title text.

Net shift depends on its two endpoint means, independently of interior oscillations
or full-window mean reliability. It measures endpoint change, not accumulated
rotation or the latest observation's deviation from the mean. North crossings use
shortest circular distance. Interior missing data still break chart lines but do
not invalidate complete endpoint windows. Both metrics update with the timeframe
and refresh. The collapsed explanation briefly describes these calculations.

## Interaction and review

Tap/drag inspects the nearest genuine observation by vertical time, without
cancelling native vertical scrolling. A scrolling touch may be cancelled by iOS;
tap or mouse/keyboard inspection remains available. Up/down keys inspect history,
Escape dismisses. The compact tooltip hides two seconds after release/cancellation;
the latest dot never moves. Inspection draws a horizontal guide, not another dot.
Shared refresh controller supplies manual refresh, automatic resume cooldown,
request timeout and pull-to-refresh outside chart/controls. Failed requests retain
the previous view. Stale messages age with the server-relative clock.

`node --test tests/*.test.cjs` covers circular calculations plus existing client
regressions. Python suite covers route, feed and navigation contracts and existing
landing, Windguru, Tides, map and dashboard regressions. Run mobile WebKit review:

```sh
PLAYWRIGHT_BROWSERS_PATH=/tmp/live-trace-browser/browsers node tools/review_direction_history.cjs
```

Screenshots/results are saved under `/private/tmp/direction-history-review`.
Genuine station screenshots are separate from explicitly labelled browser-only
steady, clockwise, anticlockwise, boundary, opposing, missing and stale fixtures.
Emulation checks Safari mobile and `navigator.standalone`; physical iPhone safe
areas, scroll arbitration and installed-app behaviour still merit device review.

## Files changed for this implementation

- `app/live_trace/__init__.py`: implemented route and observations-only snapshot.
- `app/templates/live_trace/direction_history.html`: approved page, shared navigation,
  and exact five approved paragraphs under collapsed “Understanding the chart”.
- `app/static/live-trace/direction-history.css`: page-scoped mobile and safe-area styles.
- `app/static/live-trace/direction-history.js`: calculations, canvas, inspection and refresh.
- `tests/direction_history.test.cjs`: circular/summary/gap/DST scenarios.
- `tests/test_live_trace.py`: replaced placeholder contract with page/feed/navigation checks.
- `tools/review_direction_history.cjs`: repeatable WebKit mobile review and screenshots.
- `docs/live-trace-direction-history.md`: methodology, limitations and review notes.

Verification: 151 Python tests and 169 JavaScript tests passed. WebKit review
covers 375×667 and 390×844 mobile Safari profiles plus 430×932 standalone emulation,
all three timeframes, fixed scale labels, single latest dot, compass visibility,
tooltip dismissal, collapsed content, refresh and preserved return links. Both
loopback and LAN URLs return HTTP 200 for Direction History, Live Trace, Tides and Map.
No physical iPhone was controlled during this review. Existing uncommitted work,
credentials and caches were retained; no commit, push or deployment was performed.
