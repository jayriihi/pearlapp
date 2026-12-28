# Live Winds product analytics

Implementation branch: `feature/live-winds-analytics`. See `live-winds-analytics-release.md` for release and rollback instructions.
Measurement ID remains `G-BTFXTC61KN`; property `358991817`, Upwind Sports - GA4.
Reporting timezone remains Bermuda. Bermuda Golf application code is unchanged.

## Measurement rules

- Preserve Google's automatic `page_view`; do not add manual page views or a second config call.
- Wind and Direction History selectors report deliberate taps, with `selection_type=change|reselect`.
  For popularity of actual changes, filter to `change`. Default loads do not emit selection events.
- Existing wind inspection remains per click for continuity. New direction/tide inspections are bounded
  to one signal per chart per document, including keyboard input. They measure feature adoption rather
  than the number of points scrubbed. No inspected time, bearing, wind reading or tide height is sent.
- Understanding expansion is once per section per document, never on collapse.
- Tidal flow exposure means at least half of the flow section visible for one uninterrupted foreground
  second. Inspection is a separate, stronger engagement signal. Neither is an extra page view.
- No new events for map gestures, calendar opening/month browsing, menu opening/closing, chart redraws,
  automatic data refresh, or installation-dialog dismissal.
- No personal identifiers, random analytics IDs, session start dates/times or raw session inputs are
  introduced. Tide selection sends a relative Bermuda civil-day offset, not an inspected timestamp.

## Event inventory

The shared product helper supplies `page_type`, `display_mode`, `navigation_source=user`, and
`station` / `history_hours` where the page has those observed-wind attributes. Existing events retain
their established names and payloads, with refinements stated below. Standard GA4 page/session
context also applies. `history_hours` is the source/current timeframe; `selected_hours` is the target.
Tides' `hours` URL parameter is wind-return navigation state and is not reported as a tidal timeframe.

| Event | Meaning / trigger | Additional or existing event-specific parameters |
| --- | --- | --- |
| `page_view` | One automatic view for a document load; existing history measurement retained | Standard `page_location`, `page_title`, `page_referrer` |
| `live_trace_period_select` | Wind selector tap, including reselection | `station`, `history_hours`, `selected_hours`, `selection_type`, `navigation_source=user` |
| `live_trace_station_select` | Station changed | `station` (source), `history_hours`, `selected_station`, `navigation_source=user` |
| `live_trace_chart_inspect` | Existing wind chart click | `station`, `history_hours`, `navigation_source=user` |
| `live_trace_refresh` | Existing manual button/pull attempt | `station`, `history_hours`, `refresh_source=button|pull`, `navigation_source=user` |
| `direction_history_period_select` | Direction selector tap | `selected_hours`, `selection_type` plus shared context |
| `direction_history_chart_inspect` | First successful direction inspection | `input_method=pointer|keyboard` plus shared context |
| `tide_date_select` | Valid, uncancelled date form submission | `date_selection=today|tomorrow|calendar`, `date_offset=0..30`, `selection_type` |
| `tide_height_inspect` | First height-chart inspection | `input_method=pointer|keyboard` |
| `tidal_flow_view` | First qualifying foreground flow exposure | Shared context only |
| `tidal_flow_inspect` | First flow-timetable inspection | `input_method=pointer|keyboard` |
| `replay_session_generated` | Successful result from a deliberate Replay POST | `station`; shared page context. No event on errors, empty results, GET, reload or history restoration |
| `forecast_duration_select` | Existing actual Activity duration change | `forecast_duration=48h|7d`, `metric` |
| `forecast_metric_select` | Actual Activity metric change, not reselect | `metric=dew|temp|humidity`, `forecast_duration`, `navigation_source=user` |
| `understanding_expand` | First expansion of an Understanding section | `section=wind_chart|direction_chart|tides` |
| `navigation_select` | Redesigned internal destination link activated | `destination` (category), `navigation_location=header|bottom_nav|more_menu|inline`, `navigation_source=user` |
| `pwa_navigation` | Actual automatic home return after the existing absence threshold | `destination=wind`, `navigation_source=pwa_resume` |
| `history_navigation` | Actual history restoration or recognised Back/Forward document load | `navigation_source=history_restore`; shared context on new document loads |
| `wind_map_explore_open` | Existing transition into Explore | `navigation_source=user` |
| `wind_map_live_return` | Existing transition from Explore to Live | `navigation_source=user|history_restore` |
| `click` | Existing enhanced outbound measurement | Standard `link_url`, `link_domain`, `link_id`, `link_classes`, `outbound` |
| `install_menu_open`, `install_app_select` | Existing installation choice flow | `source_app`, `target_app`, `display_mode` |
| `install_instructions_view` | Existing deduplicated instruction view | Above plus `instruction_type`, `install_method` |
| `install_handoff` | Existing application handoff | Installation context plus `install_method=handoff` |

Replay additionally requires a one-use submit intent in tab session storage, containing only its
creation time and expiring after five minutes. It is consumed on the next Replay response, including
failure, before any success event. This prevents POST reloads being counted when a browser does not
provide reliable navigation timing. If session storage is unavailable, completion is conservatively
not counted; the report and navigation still work. The marker and its timestamp are never sent.

Windguru keeps enhanced outbound tracking. `link_id=windguru-forecast-link` identifies the forecast
legend; `link_id=windguru-attribution-link` identifies Powered by Windguru. Do not add a second custom
outbound event for the same referral. Historical legacy Windguru links used a different spot URL;
compare referrals using the Windguru domain when appropriate.

Enhanced `form_start` / `form_submit` remain enabled and may include station/date controls. They are
not Replay completions; use `replay_session_generated`. Instruction views are not completed installs.

## GA4 custom dimensions

All **21 definitions below were saved and verified as Event scope in the existing property on
December 28, 2026**. They enable existing and proposed payloads; new events start only after a future
approved release. No filters, key events, enhanced-measurement settings or Golf code were changed.

| Display name | Event parameter |
| --- | --- |
| Station | `station` |
| Selected station | `selected_station` |
| History hours | `history_hours` |
| Selected hours | `selected_hours` |
| Forecast duration | `forecast_duration` |
| Metric | `metric` |
| Source app | `source_app` |
| Target app | `target_app` |
| Display mode | `display_mode` |
| Instruction type | `instruction_type` |
| Install method | `install_method` |
| Refresh source | `refresh_source` |
| Selection type | `selection_type` |
| Navigation source | `navigation_source` |
| Navigation location | `navigation_location` |
| Destination | `destination` |
| Page type | `page_type` |
| Input method | `input_method` |
| Understanding section | `section` |
| Tide date offset | `date_offset` |
| Tide date selection | `date_selection` |

No remaining registration step is required. For another property, use Admin → Data display → Custom
definitions → Create custom dimension, enter the display name and exact parameter above, choose
Event scope and Save. Do not register additional copies of standard `link_id`, `page_title` or path
dimensions. Google documents 24–48 hours after creation and collection before custom dimensions can
be used in reports: https://support.google.com/analytics/answer/14239696?hl=en

Optional reporting setup, not performed: create an Exploration filtered to production hostname
`pearl.upwindsports.com`, with Event name and the relevant dimensions. Use users with an event to
compare feature adoption; use event counts only where the rate rules match. No new key events were
requested. Registrations do not retrospectively populate earlier standard custom-dimension reports.

## Navigation, page titles and privacy

Automatic page views remain native GA4 events. Navigation reason is measured explicitly:
`navigation_select` for user-activated destinations, `pwa_navigation` for actual automatic home
returns, and `history_navigation` for retained history restorations or Back/Forward loads recognised
by the browser's navigation timing (including the legacy timing API). A departure/restore guard
prevents overlapping lifecycle notifications from repeating a history event. No second config call
or manual PV is introduced. These event counts describe intent; do not treat all home PVs as deliberate
home-link taps. The existing PWA navigation destinations, timing and exemptions remain unchanged.

Wind and Direction History titles include station and 1h/3h/8h period. Tides includes the selected
Bermuda date. Replay chooser/result and retained legacy pages have meaningful distinct titles;
the duplicated title element on legacy Tidal Flow was removed. Visible UI layout is unchanged.
Changed JavaScript asset versions are bumped so cached browsers receive the hooks after release.
Imagery, forecast/tide caches, public page URLs and PWA identity are unchanged.

The existing opt-out key/cookie and measurement ID are preserved. The gate synchronizes before
Google's visible-resume listeners and rechecks stored exclusion before every `gtag` command, including
all new custom events. Cookie-only changes suppress the next event even without focus/storage
notifications. Preferences screens remain untracked; no discarded events are replayed when enabled.
Opt-out remains browser/app-specific, including separate Safari/PWA storage contexts and Golf origin.

## Historical route groupings

Use the **December 27, 2026 production cutover in Bermuda time**. Keep hostname in the grouping;
the unchanged stream also serves other Upwind origins and development code can use the same tag.
The existing active internal-traffic filter was left unchanged; do not assume it excludes every preview.

| Logical group | Before redesign | Current routes |
| --- | --- | --- |
| Wind 1h | `/`, `/home`, `/winds/1` | `/live-trace/1`; optional retained `/original/winds/1` |
| Wind 3h | `/winds/3`; `/graph_3hr` is a redirect alias | `/live-trace/3`; optional retained `/original/winds/3` |
| Wind 8h | `/winds/8`; `/graph_8hr` is a redirect alias | `/live-trace/8`; optional retained `/original/winds/8` |
| Wind map | `/wind-map` | `/live-trace/map`; retained `/original/wind-map` |
| Direction history | `/wind_dir`, `/wind_dir_vert`; charts embedded in wind pages | `/live-trace/direction-history`, with selected `hours` query |
| Tide information | `/tide`, `/tidal_flow`, `/tidal_difference`, `/dual_tide_plot` | `/live-trace/tides`; retained legacy tools |
| Replay | `/windput`, `/wind` | Same paths; successful POST can render the result at `/windput` |
| Activity | `/dewpointplus` | Same path |

Query strings do not change the logical page group. Extract station/period deliberately: `hours` on
Direction History is its period, whereas `hours` on Tides/map is wind-return state. Do not count redirect
aliases in addition to final page views. The `#flow` fragment is not a separate historical page group.

Compare users/sessions alongside views: separating features into pages and replacing reloads with
in-place refresh changes views per user. Old embedded chart use cannot be inferred from old PVs.
Old generic titles must be grouped by paths, not joined directly to the new meaningful titles. Keep
technical `live_trace_*` event names to preserve continuity. The new rate-limited inspection events
are not directly comparable to old per-click counts.

## Legacy `/graph_temp` investigation

Reproduced offline with valid wind data: Jinja raises `UndefinedError: 'prev_peak_time' is undefined`.
The route only supplies wind values, but `graph_temp.html` still expects legacy tide context.
No active templates, navigation or current code reference this URL; the only relevant references
are its route/template and historical backups. Current wind pages supersede its function.
It is not needed by current application navigation. External bookmarks and historical production
traffic have not been ruled out, so retain the URL unchanged pending a separate retirement decision.
No repair, redirect or removal was bundled into the analytics change.

## Verification

December 28, 2026: **186 JavaScript tests and 158 Python tests passed**. Browser checks passed at
all three sizes below, including intercepted transport for every new semantic event, distinct
Windguru link IDs, exactly one Replay completion despite reload, full and retained history returns,
automatic PWA navigation, and no repeated PV outside a genuine history return. Initial opt-out and
cookie-only preference changes also passed. Loopback and reserved LAN addresses both returned
successful Live Winds and Tides pages on port 5011. No test collection was sent to GA4.

Unit tests cover source/target selection semantics, Bermuda date offsets across year and DST
boundaries, validated submissions, bounded inspection/exposure signals, Replay success versus
failure/reload/history, opt-out changes without lifecycle notifications, navigation reasons,
history mode transitions, and existing wind/tide/forecast/installation/PWA contracts.

Browser review uses mobile WebKit at 375×667 Safari, 390×844 standalone and 430×932 standalone.
GA collection is intercepted before sending, while the actual Google tag is loaded to verify outbound
IDs and page-view behaviour. Replay uses an offline successful server response, never live session
inputs/upstream lookups. Report/screenshots go to `/private/tmp/live-winds-analytics`.

```sh
node --test tests/*.test.cjs
PYTHONPATH=.live-trace-deps PYTHONDONTWRITEBYTECODE=1 /Users/jayriihiluoma/miniconda3/envs/pearl311/bin/python -B -m unittest discover -s tests -p 'test_*.py'
NODE_PATH=/tmp/live-trace-browser/node_modules PLAYWRIGHT_BROWSERS_PATH=/tmp/live-trace-browser/browsers ANALYTICS_REVIEW_PYTHON=/Users/jayriihiluoma/miniconda3/envs/pearl311/bin/python node tools/review_product_analytics.cjs
```

These are Safari-engine/standalone simulations, not a physical-iPhone certification. Browser
collection interception verifies the generated requests without adding them to GA4. After an
approved deployment, check naturally occurring events and dimensions in production reports; no
synthetic production statistics are required.
