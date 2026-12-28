# Live Winds analytics release — December 28, 2026

Approved target: Pearl only, `https://pearl.upwindsports.com`, existing checkout
`/home/jayriihi/pearl-app` and virtualenv `/home/jayriihi/.virtualenvs/pearl-staging-venv`.
The historical virtualenv name does not indicate a staging application.

## Focused readiness review

The change is limited to approved product analytics, opt-out synchronization, page titles,
Windguru link IDs, JavaScript cache-version updates, tests and documentation. No CSS, imagery,
wind/tide data acquisition, forecast calculations, provider configuration, cache implementations,
PWA identity, navigation destinations, resume thresholds or refresh rules are changed.
PWA additions emit guarded analytics at existing navigation points. Replay retains its existing
responses and URLs, adding a successful-result marker without session inputs or personal IDs.

Readiness tests: 186 JavaScript tests and 158 Python tests pass. Mobile WebKit verification at
375×667 Safari and 390×844 / 430×932 standalone verifies semantic events, transport parameters,
opt-out, history/PWA navigation and deduplication. Analytics collection is intercepted before
transmission. Production verification must use the same interception, and must not change GA4.

Existing limitations are accepted: Replay completion is conservatively omitted when tab session
storage is unavailable; physical installed-iPhone lifecycle behaviour is not certified by emulation.
The existing `/graph_temp` failure is outside this release and remains unchanged.

## Rollback point

Pre-release production and GitHub main:
`06b1ebc038662b62c4d7b3f70e0d528dd52d5e6a`.

Retain branch `rollback/live-winds-analytics-before-20261228` at that exact commit locally and on
GitHub. The existing December 27 rollback branch is a different, older rollback and must be retained.

Private server baseline:
`/home/jayriihi/pearl-release-backups/analytics-20261228-06b1ebc`.
It records WSGI/provider-key hashes, protected source/assets, Golf revision, package versions and
the Pearl error-log offset. Its WSGI copy is precautionary; this release requires no WSGI edits.
Never copy production credentials or private baseline contents into Git or public reports.

## Deployment and verification

1. Confirm the reviewed branch and working tree contain no unrelated changes. Commit the feature,
   merge it into current main, and push main, the feature branch and rollback branch to GitHub.
2. In the existing Pearl console, confirm the production checkout is clean and at the rollback
   revision. Fetch origin and fast-forward main to the reviewed release. Do not use `git clean`,
   reset ignored files, replace environments, install packages or edit WSGI/configuration.
3. Verify protected hashes and `/graph_temp` function/template remain identical. Run the Python
   regression suite in the existing virtualenv and import the unchanged production WSGI safely.
4. Reload **pearl.upwindsports.com only** from its PythonAnywhere Web panel.
5. Check production entry pages, all wind periods, Direction History, Tides, map and existing tools.
   Verify event requests, Windguru link IDs, saved/cookie-only opt-out, no duplicate page views and
   one Replay completion. Keep analytics collection blocked. Offline Replay fixtures are browser
   test responses, not production session submissions or stored analytics.
6. Confirm local main, GitHub main and production HEAD match. Verify production is clean and WSGI,
   keys, packages, protected sources and Golf revision remain unchanged. Retain verification output
   privately outside the checkout and report the final commit identifiers.

## Precise code-only rollback

If required, inspect and preserve any unexpected production changes first. In Pearl's existing
checkout, switch to the retained pre-release revision:

```sh
git status --short
git switch --detach 06b1ebc038662b62c4d7b3f70e0d528dd52d5e6a
```

Reload **Pearl only**, then verify public pages and existing APIs. Do not restore the December 27
WSGI backup: this rollback keeps the redesigned application and its existing configuration.
No database, cache or dependency migration is involved. Leave Golf and GA4 settings unchanged.
