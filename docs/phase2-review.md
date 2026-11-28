# Phase 2 local review handoff

Implementation is local only. No commit, push, deployment, PythonAnywhere reload,
GA4 property edit, production configuration change, service worker or offline
cache was made. No existing Home Screen installation was deleted or replaced.
Icon assets are staged solely to ensure Git tracks the approved exports;
application source changes remain available for review without a commit.

## Result

Pearl retains Live Winds and all legacy icon URLs, adds Install App immediately
before About on mobile, and keeps its wind-map interface unchanged. Golf uses its own
approved flag artwork and favicon, opens Mid Ocean from `/`, and exposes
Install App as a mobile-only action in its existing native course dropdown. Desktop exposes no Install App entry or dialog, even after resizing. Direct course
and hole links remain intact. Dialog dismissal restores focus, including on
small screens and when Pearl's navbar is still opening.

Both apps have separate origin identities and local installation components.
Cross-app installation uses a user-activated target-origin link, temporary
`install=1`, and `replaceState` removal. App selection now switches to a separate visual instruction screen with Back
and Close. iPhone/iPad use three illustrated steps; Android retains simple
browser-menu guidance. Addresses and clipboard controls are completely removed. Standalone handling is retained. Custom prompting,
prompt lifecycle code, desktop guidance and completion tracking have been
removed. The only installation events are `install_menu_open`,
`install_app_select`, `install_instructions_view` and `install_handoff`.

## Pre-deployment findings resolved

- A selected guide now survives Pearl's existing automatic freshness reload.
  A versioned session-storage record is limited to the current origin/tab/app,
  exact canonical route and 15-minute fixed expiry. Normal visits/history
  restoration discard it; Back, Close, Escape, backdrop and handoff clear it.
  Restoring the same instructions does not repeat GA events. The weather
  freshness checker, observation services and cooldown are unchanged.
- Android's visual guide now follows Google's current documented **More →
  Install and create shortcut → Install** path. Older labels appear only in
  collapsed compatibility help. No native prompt handling was introduced.
- The two selector icons load on first opening, rather than initial page load.
  Cold initial desktop/mobile loads avoid two requests and 80,804 bytes of PNG
  payload per app. The shared installation script grew by 3,181 bytes to support
  bounded restoration and lazy icon assignment; this still removes roughly
  77 kB of initial uncompressed payload before small CSS/HTML differences.
  The approved images and all icon metadata are byte-identical.
- Naming is consistent in both repositories: installed **Live Winds**, selector
  **Pearl Live Winds**, and installed/selector **Bermuda Golf**.

## Standalone-context correction

Physical iPhone testing exposed a false inference: an app-style destination
window suppressed the guide with an "already using" message. Both applications
now always display their selected current-origin guide, regardless of standalone
or fullscreen signals. iOS now uses one universal three-step Share guide with a prominent Add to Home
Screen heading. Safari advice appears only in collapsed help, describing the
compass-button fallback if Add to Home Screen is unavailable. Neither application claims that either app is installed. Cross-app
Continue links and independent identities are unchanged; no confirmation screen
or new browser-forcing mechanism is added. The `_self` handoff remains unchanged;
physical testing confirms it may open Safari View Controller. Successful
installation from that embedded browser is still awaiting physical verification.

The context regression covers both directions, both local-port and separate
production-domain configurations, and every browser/standalone source/destination
combination in Chrome and WebKit. Additional destination media-query cases cover
standalone and fullscreen independently. All 48 browser cases passed: the guide remains visible, its fixed expiry is
preserved across reload, duplicate GA events are avoided and Back/Close clear
the intent. The existing 44-case visual/network/state suite and
six-case fresh/stale/unavailable handoff suite are rerun as well. Results live in
`/private/tmp/upwind-phase2-standalone-fix/` (`contexts/`, `visual/`, `refresh/`).
Standalone signals are controlled; no OS installation is performed. The original
physical iPhone scenario remains the required final acceptance check.

## Final manifests

| Field | Pearl | Golf |
|---|---|---|
| URL | `/manifest.webmanifest` | `/manifest.webmanifest` |
| MIME | `application/manifest+json` | `application/manifest+json` |
| name | Live Winds | Bermuda Golf |
| short_name | Live Winds | Bermuda Golf |
| Apple title | Live Winds | Bermuda Golf |
| Dialog selector | Pearl Live Winds | Bermuda Golf |
| id / scope / start_url | `/` / `/` / `/` | `/` / `/` / `/` |
| display | standalone | standalone |
| theme_color | #0b2033 | #102c35 |
| background_color | #edf2f7 | #102c35 |
| icons | 192/512px any; 512px maskable | 192/512px any; 512px maskable |

Relative URLs resolve separately on each production origin or local development
port. Pearl `/` and `/home` still redirect to `/winds/1`; Golf `/` now redirects
to `/golf-map/mid-ocean`.

## Verification

| Suite | Pearl | Golf |
|---|---:|---:|
| Python unittest | 40 passed | 21 passed |
| Node tests | 45 passed | 39 passed |

The visual-guide browser review passed all 44 app/engine/device combinations:
Chrome and WebKit, both apps and eleven profiles including 390x844, 375x667,
320x568, landscape and 200% text iPhones, desktop-style iPadOS and Android.
Desktop checks resize the same document through 320px, 1024px and 1440px and
verify absence, metadata retention and handoff flag cleanup.

Mobile checks cover separate choice/guide screens, local SVG steps, collapsed
help, Back without extra history/events, fixed header and Close, no editable
fields or visible URLs, no automatic page scrolling, typical-iPhone fit and
enlarged-text scrolling fallback. They also retain course/hole/map/wind state,
continued LIVE polling and particle movement, Explore bearing, controller/Canvas
identity, Back/Forward, handoff, keyboard focus and simulated standalone use.
All 12 desktop absence cases and 32 mobile cases passed. Every initial page must make zero dialog-icon requests; opening a mobile dialog must request both icons. The 390x844 and
375x667 iPhone guides fit without scrolling; 200% text stays within the
visible viewport with scrolling confined to the content. Updated result JSON
and screenshots are in the location below.

The additional freshness regression passes six scenarios: Chrome and WebKit,
with fresh, ten-minute-old and server-rendered unavailable observations. Fresh
handoff loads once; stale/unavailable handoff still performs the existing
recovery reload (two document requests) and keeps the guide open. Two further
freshness retries retain the same expiry and emit no duplicate instruction-view
event. Back, Close and a later ordinary visit prevent reopening. Unit tests
also cover expiry, route/app scoping, malformed/blocked storage and BFCache.
See `tools/review_installation_refresh.py` and `refresh/refresh-results.json`.
A separate 12-case network inspection covers both apps in Chrome/WebKit on
desktop, iPhone and Android profiles: zero initial dialog-icon requests; mobile
first-open responses total exactly 80,804 image bytes. See `network-results.json`.

All six tracked legacy Pearl icon files match `a7dcaef` byte for byte. Geography,
wind infrastructure and licensing files are unchanged. All icon files are
eligible for Git tracking; new exports and Golf's replacement favicon are staged.
Both staged and unstaged diffs pass `git diff --check`.

**These are automated/emulated browser checks, not physical-device installation
results.** No actual installation was attempted. Analytics measure interest
and instructions, with no installation confirmation event.

## Screenshots and local servers

Updated screenshots and results: `/private/tmp/upwind-phase2-finding-fixes/`.
Representative files: `webkit-pearl-iphone-selection.png`,
`webkit-pearl-iphone-instructions.png`, `webkit-golf-iphone-classic-selection.png`,
`webkit-golf-iphone-classic-instructions.png` and
`webkit-golf-iphone-large-text-instructions.png`. Desktop screenshots retain
`chrome-pearl-desktop-narrow.png` / `webkit-golf-desktop.png` names. Older
screenshot directories describe superseded versions of the installation UI.

Both existing-environment local development servers are left running:
`http://localhost:5001/` and `http://localhost:5002/`. They bind to the LAN as
well. Use the Mac's current LAN hostname/IP on iPhone. Full Android manifest-installation
tests may require trusted HTTPS; LAN HTTP is for layout/navigation.
See [installation notes](installation.md) for commands, platform limitations,
the physical-device checklist and proposed deployment/rollback steps.

The user has already physically tested iPhone installation and confirmed the names.
After these fixes, repeat a short handoff/Back/Close smoke check there. Android
Chrome menus, actual installation and launcher masks remain unverified on physical
hardware because no Android device is available. Browser emulation verifies the
app UI, layout and interactions; the menu wording is checked against Google Help.
The previously identified legacy map assertions and Pearl one-pixel centring
discrepancy are unchanged and outside this fix. No blank-screen investigation
was undertaken.

For release checks, retain the existing Pearl icon without removing it,
a fresh Pearl install and a fresh Golf install; keep both apps installed; check
names/icons/launch destinations, cross-app links, installing the other app from
standalone mode, actual OS masks, and weather refresh/resume/staleness. No
automatic upgrade of every legacy Home Screen bookmark is promised.

Deployment remains subject to explicit approval. The proposed rollback preserves
new manifest/icon URLs for fresh installs while reverting application controls
through each app's existing deployment process; it does not require deleting
user installations or clearing worker caches.

## Files added or modified

### pearlapp

```text
.gitignore
app/__init__.py
app/installation.py
app/static/icons/favicon-16x16.png
app/static/icons/favicon-32x32.png
app/static/icons/golf-app-192.png
app/static/icons/pearl-app-192.png
app/static/icons/pearl-app-512.png
app/static/icons/pearl-maskable-512.png
app/static/install/install.css
app/static/install/install.js
app/static/manifest.webmanifest
app/templates/_install_dialog.html
app/templates/_install_head.html
app/templates/base.html
app/templates/wind_map.html
docs/installation.md
docs/phase2-review.md
tests/installation.test.cjs
tests/test_installation.py
tools/review_installation.py
tools/review_installation_refresh.py
tools/review_installation_contexts.py
```

### bermuda-golf-wind

```text
README.md
app/__init__.py
app/installation.py
app/static/golf-map/preview.js
app/static/icons/favicon-16x16.png
app/static/icons/favicon-32x32.png
app/static/icons/favicon.ico
app/static/icons/golf-app-192.png
app/static/icons/golf-app-512.png
app/static/icons/golf-apple-touch-120.png
app/static/icons/golf-apple-touch-152.png
app/static/icons/golf-apple-touch-167.png
app/static/icons/golf-apple-touch-180.png
app/static/icons/golf-maskable-512.png
app/static/icons/golf-master-fullbleed.png
app/static/icons/golf-master-maskable.png
app/static/icons/golf-master-original.png
app/static/icons/pearl-app-192.png
app/static/install/install.css
app/static/install/install.js
app/static/manifest.webmanifest
app/templates/_install_dialog.html
app/templates/_install_head.html
app/templates/golf_map_preview.html
docs/installation.md
docs/phase2-review.md
tests/installation.test.cjs
tests/test_app.py
tests/test_installation.py
tests/test_navigation.py
tools/review_installation.py
tools/review_installation_refresh.py
tools/review_installation_contexts.py
```

## Universal iOS guide review

The primary guide now reads Share → Add to Home Screen → Add. Share and Browser
menu use equally sized SVGs on distinct rows; Browser menu is a step-1 fallback,
not a fourth numbered step. The largest instructional heading says Add to Home
Screen before the user opens Apple's Share menu. Android content, approved icons,
names, navigation, manifests, identities, analytics, installation intent and
freshness protection are unchanged. Screenshots and updated browser results:
`/private/tmp/upwind-phase2-ios-guide/`. Physical installation via Safari View
Controller remains unconfirmed; normal Safari remains available through the
brief collapsed compass-button fallback.
