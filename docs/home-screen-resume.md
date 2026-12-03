# Live Winds Home Screen resume navigation

Local implementation on `home-screen-resume-navigation`, based on production
`1b0937fd4472f509fd727e9c114007978666c729`. Local and GitHub main matched this
baseline; the owner supplied matching PythonAnywhere HEAD/origin-main hashes.
No release, commit, merge or deployment is part of this implementation review.

## Scope and policy

`NAVIGATION_GRACE_MS = 120 * 1000` in `_home_screen_resume.js` is the single
navigation threshold. Only `navigator.standalone === true` or
`matchMedia('(display-mode: standalone)').matches` enables the controller.
Viewport size, mobile user agent and ordinary browser fullscreen do not qualify.
This detects the current document's app display context, not whether any other
application is installed. Only Pearl includes this code; Golf is unchanged.

A real fresh launch retains the existing manifest start URL `/`, whose server
redirect opens `/winds/1`. Manifest identity, artwork and installation metadata
are unchanged.

A hidden visibility transition stores `{backgroundedAt, page}` under
`upwind:pearl:background-navigation:v1` in sessionStorage. `page` is the current
relative URL. Repeated hidden events retain the first timestamp. Focus and
pageshow never start an absence. A visible resume consumes this record once:

- Less than 120 seconds away: no navigation or state change by this controller.
- At least 120 seconds away: secondary pages use same-origin `location.replace`
  to open `/winds/1`. Automatic navigation does not add a history entry.
- `/winds/<hours>` (including station/query selection), `/wind-map`, the root and
  `/home`, and legacy Live Winds aliases `/graph_3hr` and `/graph_8hr` are exempt.
  Exempt views consume the background record and keep their original URL and
  existing freshness behaviour. `/wind` session analysis and wind-direction-only
  charts are secondary pages.

No record means no navigation, however long a page has remained visible. There
are no intervals or periodic checks: a zero-delay callback only coalesces
visibility, focus and pageshow bursts. State is cleared before navigation, and a
pending flag prevents duplicates. It never emits analytics or fetches data.

## Internal navigation and coordination

Pagehide marks a document as departing and clears its absence state. Later hidden
events from that departure are ignored. Pageshow resets the departure flag and releases an old pending-navigation guard
when an earlier history entry restores that departed document. Both
visibility-before-pagehide and pagehide-before-visibility orderings are covered,
so internal links and history restoration are not mistaken for time away. A new
document ignores saved state for a different relative URL.

The inline bootstrap runs in every routed HTML head, including standalone chart
pages and the unlisted analytics preferences page. It adds no script download,
visible markup, styles, settings or navigation entries. Ordinary browser visits
register no navigation listeners and do not read or write the preference key.

Activity Conditions calls the controller's `claimNavigation()` before its
existing freshness check. Eligible navigation therefore takes precedence even
if lifecycle callbacks arrive in a different order: it does not first reload
Activity Conditions, write its retry guard, or trigger an extra weather request.
If navigation is not due, Activity Conditions keeps all existing freshness rules.
In particular, a brief absence can still be followed by its independently due
data-freshness reload when that document/model estimate is expired; this change
does not override the approved freshness policy or forecast defaults. Fresh
retained Activity Conditions documents preserve their selected view as before.

Live Winds freshness, Wind Map refresh/controls, Activity Conditions server cache,
expiry, backoff, diagnostics, forecast controls/tooltips, analytics/exclusion,
installation and Golf code are unchanged. No environment variables or dependencies
are added.

## Files

- `app/templates/_home_screen_resume.js`: standalone detection, background state,
  navigation threshold, exemptions and lifecycle controller.
- `app/templates/_home_screen_resume.html`: inline bootstrap and same-origin
  destination supplied by `url_for`.
- Head includes in `base.html`, `wind_map.html`, `chart.html`, `wind_dir.html`,
  `tidal_difference.html`, `dual_tide_plot.html`, `analytics_preferences.html`.
- `app/static/activity-resume.js`: one navigation-priority check before freshness.
- `tests/home_screen_resume.test.cjs`, `tests/test_home_screen_resume.py` and
  `tools/review_home_screen_resume.py`: automated regression coverage.
- `docs/home-screen-resume.md`: policy, implementation and physical-test notes.

## iOS and storage limits

Screen lock and app switching normally provide the same visibility lifecycle.
Actual iPhone OS suspension is still a physical-test requirement. Browsers do not
expose a reliable Home Screen icon-tap event or guarantee final events before
process eviction. If iOS restores the same secondary URL and its tab storage, the
saved timestamp supports revalidation in the new document. If storage/events are
lost, the code does not invent an absence; a genuinely fresh manifest launch still
opens Live Winds. Pagehide is conservatively treated as document navigation to
avoid false redirects on history traversal.

With blocked/unwritable storage, the current document can track absence in memory,
but a replaced/evicted document cannot recover it. The record is tab-scoped, not
shared through cookies or localStorage; it does not affect analytics exclusion.
Manual changes to the device clock can affect the measured interval. Backward
clock changes are treated conservatively as a short absence, with the record
consumed to prevent repeated decisions.

A browser may request a restored secondary document before its JavaScript runs;
client code cannot prevent that initial server response after process eviction.
The coordination prevents a subsequent Activity Conditions freshness reload.
No service worker or unsupported iOS navigation scheme is introduced.

## Validation and physical review

```sh
python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/*.test.cjs
python tools/review_activity_forecast.py --render-only --output /private/tmp/upwind-home-screen-resume/fixtures
python tools/review_home_screen_resume.py --render-only
python tools/review_home_screen_resume.py
```

Browser commands use the existing optional Playwright environment and the local
static server. Tests isolate HTML, elapsed time, visibility, standalone signals,
wind observations and analytics delivery. They cover fresh launch, both sides of
the threshold, active viewing, lock-style/app-switch transitions, overlapping
events, real history navigation, both pagehide orderings, process restoration,
ordinary/fullscreen browsers, Activity Conditions priority and the live-view
exemptions. The Wind Map check allows its existing one-pixel layout rounding;
legacy map assertions are compared separately against the production baseline.

Mac URL: `http://localhost:5001/winds/1`. Same-Wi-Fi iPhone URL:
`http://<Mac-LAN-IP>:5001/winds/1`. Ordinary browser visits intentionally do not
apply the new navigation policy. For actual behaviour, use the existing local
Home Screen installation and reload it once to obtain the new bootstrap.

1. Visit About or Activity Conditions. Leave for 30–60 seconds and return: no
   navigation; sufficiently fresh Activity Conditions keeps its selected view.
2. Leave a secondary page for at least two minutes and return: Live Winds opens
   once, with no preceding Activity Conditions refresh.
3. Stay actively on About for several minutes: no navigation. Follow internal
   links and use Back: no time-away navigation is triggered by those actions.
4. Repeat long absences while viewing a non-default Live Winds station/period
   and Wind Map: keep those pages and their normal freshness behaviour.
5. Repeat using screen lock/unlock and app switching. Check process restoration
   when convenient, recognising that iOS determines document/storage retention.
6. Confirm ordinary Safari/Chrome, analytics opt-out, installation and tooltips
   continue to behave normally.
