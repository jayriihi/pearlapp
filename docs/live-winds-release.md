# Live Winds production release

Approved production target: `pearl.upwindsports.com`, existing checkout
`/home/jayriihi/pearl-app`, Python 3.11.11 virtualenv
`/home/jayriihi/.virtualenvs/pearl-staging-venv`. The virtualenv name is historical;
it is production and must never be replaced, renamed or deleted.

## Baseline and backups

The clean production main revision before release is
`0c6eb8d27b2de39c0cc85f9e6b9469b05108a0bd`.
Rollback branch: `rollback/live-winds-before-20261227`.
Private server backup directory:
`/home/jayriihi/pearl-release-backups/live-winds-20261227-0c6eb8d`.
It contains the original Pearl WSGI, package versions, baseline revision and any
existing service-account file, with access restricted to the account owner.
No production secrets belong in Git, screenshots, command arguments or reports.
The initial local uncommitted work was also archived privately before preparation.

Account quota before release: 632.1 MB / 1 GB. Existing runtime versions included
Flask 3.1.3, pandas 3.0.5, numpy 2.4.6 and requests 2.34.2. The only required
addition is `astronomy-engine==2.1.19`, installed with `--no-deps --no-cache-dir`.
Existing packages, environments, DNS, subscription and other webapps are retained.

## Runtime configuration

Set these before importing the application in Pearl's existing WSGI:

- `LIVE_TRACE_ENABLED=true`
- `LIVE_TRACE_DEFAULT=true`
- `LIVE_TRACE_WG_ENABLED=true`
- `LIVE_TRACE_SIMULATED_FORECAST=false`
- `LIVE_TRACE_WG_CACHE_DIR=/home/jayriihi/pearl-app/instance/live-trace-windguru`
- `WG_API_KEY`: read from the owner-only private file
  `/home/jayriihi/.config/upwind-sports/wg_api_key`.

Keep the existing APP_ENV=production, SECRET_KEY, secure-cookie settings and
SailFlow/Cameron credentials unchanged. Tide caches use
`/home/jayriihi/pearl-app/instance/live-trace-tides`. Both new cache directories
are owner-only and were exercised with real providers before release. The
existing Activity Conditions cache is preserved. No simulation/development
endpoint is enabled on production, regardless of preview query strings.

## Existing users and appearance

`/`, `/home`, `/winds/1`, `/winds/3`, `/winds/8`, `/graph_3hr`, `/graph_8hr`
and `/wind-map` transition using non-cached temporary redirects. Relevant station,
wind timeframe, forecast and installation handoff parameters are retained.
The original dashboard remains at `/original/winds/<hours>` via More; its station
and timeframe links stay in that dashboard. The original vector map remains at
`/original/wind-map`. Session, chart-only, observation/API and data routes keep
existing behaviour; their acquisition/reporting code is unchanged.

Production uses the existing root manifest `/manifest.webmanifest`, id `/`,
start URL `/`, scope `/`, icons and installation key `pearl`. Existing Home Screen
launch URLs therefore reach the redesigned experience without reinstalling or
clearing browser/app storage. Analytics opt-out retains its existing Pearl
localStorage/cookie keys. The separate local preview identity remains available
only in development. New root-scoped PWA pages retain same-origin navigation.
An already-open cached document cannot be rewritten remotely; reload or relaunch
is needed to receive the release. Physical iOS icon labels/window routing still
need confirmation on the owner's existing installation.

The white preview strip becomes an aria-hidden navy spacer with the same font
and padding geometry. Browser checks compare header, chart and direction-arrow
positions before/after replacing the strip at each mobile viewport. No further
visual redesign is included. Only the 998 KB approved satellite and its 457 KB
fallback ship; unused prototype files, local review tools, keys and runtime caches
remain excluded. WebP content type is explicit because the production OS MIME
table does not recognise it automatically.

## Verification

Full local suites: 156 Python tests and 169 JavaScript tests. The isolated
candidate also passes all 156 Python tests in the existing production virtualenv.
Live candidate checks cover genuine station/Windguru data for 1h/3h/8h, NOAA and
local astronomical calculations through day 30, and authenticated SailFlow and
Cameron API responses in-process, avoiding secret-bearing HTTP query logs.

WebKit review covers 375px Safari and 390px/430px standalone profiles: existing
entry URLs, root PWA identity, geometry preservation, all chart periods, direction
metrics, home/return links, refresh, calendar month/year limits, satellite loading,
forced image failure/fallback, zoom/Explore, original dashboard and analytics
opt-out. Screenshots/logs stay outside source under the private release directory.
Production verification repeats the same review against the public HTTPS origin.
No fabricated forecasts or observations are used for these release screenshots.

## Precise rollback

If a critical regression occurs, restore only Pearl:

1. In the existing Pearl console, run `cd /home/jayriihi/pearl-app` and inspect
   `git status --short`. Stop if there are unexpected tracked modifications;
   preserve those files before switching. Never delete ignored production data.
2. Run `git switch --detach 0c6eb8d27b2de39c0cc85f9e6b9469b05108a0bd`.
3. Restore the private original WSGI backup `pearl_wsgi.py` to
   `/var/www/pearl_upwindsports_com_wsgi.py`, preserving its permissions. This
   restores the original environment settings and API credentials byte-for-byte.
4. Reload **pearl.upwindsports.com only** using the existing Web dashboard.
5. Verify `/`, `/winds/1`, authenticated `/api/pearl/latest`, Activity Conditions,
   map and sessions. Check Golf and Crescent availability without reloading them.

The extra Astronomy Engine installation can remain inert; rollback requires no
package upgrade/downgrade, environment recreation or data migration. New forecast
and tide caches can remain owner-only and unused; the existing activity cache,
station ingestion, cron/reporting tasks, credentials and source data are retained.
Temporary redirects have `Cache-Control: no-store`, so they do not pin old entry
URLs to a production-only destination after rollback.
