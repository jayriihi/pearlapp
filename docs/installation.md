# Phase 2: independent app installation

Local development only. Baselines: Pearl `a7dcaef` on
`performance-optimization`; Golf `8f6bf1e` on `main`. No service worker,
offline weather cache, runtime dependency, GA4 property change or production
configuration change is introduced. Belmont and donations remain out of scope.

## What changed

Both apps serve `/manifest.webmanifest` as `application/manifest+json`, with
origin-relative `id`, `scope` and `start_url` all `/`, and `display: standalone`.
Each origin has a separate app identity. Manifest name and short name are `Live Winds` / `Live Winds` and `Bermuda Golf` / `Bermuda Golf`. Pearl uses theme `#0b2033` and its
existing dashboard background `#edf2f7`; Golf uses `#102c35` for both.

Pearl's root and `/home` redirects still lead to `/winds/1`. Its Apple title is `Live Winds`; legacy icons, application identity and URLs remain unchanged. The selector retains `Pearl Live Winds`. The dashboard menu adds Install App
immediately before About on mobile. Desktop removes the installation entry and dialog. The wind-map page gains metadata only: no visible
control, dialog or installation script.

Golf's root now redirects to Mid Ocean. Port Royal, Mid Ocean and `?hole=N`
direct links remain valid. On mobile, Install App is the final native course-picker option
and is intercepted before any course load/analytics/history operation. The
picker immediately returns to the actual course. The installation controller
has no references to the map, hole view, wind controller or observation fetches.
Golf's page title now identifies Bermuda Golf and its favicon is its own.

Each repository owns its own `app/installation.py`, template partials,
`static/install/install.js` and CSS, assets and tests. No runtime file is loaded
from the other repository. The other app's small local icon is included so the
dialog does not need a cross-origin image request.

## Artwork and exports

Pearl uses the existing 1024px PNG master without replacing any old asset.
Its 192/512px manifest PNGs preserve the original artwork, including its pale
rounded corners. The 512px maskable export uses safe padding; only new
installation exports are affected. The existing 16/32px PNG favicons are now
explicitly unignored alongside the new exports.

Golf retains `golf-master-original.png`, the exact supplied 1254px artwork,
and `golf-master-fullbleed.png`, a corner-extension derivative produced with
imagegen. The flag composition and blue/yellow identity are preserved. The
`golf-master-maskable.png` derivative provides additional emblem padding for OS masks.
Golf exports manifest PNGs at 192/512px, a 512px maskable PNG, Apple Touch PNGs
at 120/152/167/180px, favicon PNGs at 16/32px and an ICO containing 16/32/48px.
Resampling uses Pillow LANCZOS during preparation only, not at runtime.
Inspect actual OS masks before release; they vary by launcher and platform.

## User experience and analytics

Install App is available only on iPhone, iPad and Android phones/tablets. It is
hidden in initial HTML, then enabled from device signals: iOS/Android user-agent
identifiers and iPadOS's Mac-style UA plus multi-touch signature. Viewport width
is never used. Narrowing or resizing a desktop window cannot enable the entry;
a touchscreen Windows PC remains desktop. Desktop removes the entry (including
the native dropdown option) and dialog, and does not initialize dialog handlers.
Manifests and icon metadata remain on desktop. A desktop `install=1` link has
its temporary flag removed but does not open installation UI or emit events.

The mobile dialog has two screens. The first shows the two approved icons and
full app names. Choosing an app replaces those choices with its guide. Back
returns to the choices without changing the app's state or browser history;
Close, Escape and backdrop dismissal return to the application.

The iPhone/iPad guide is shared by normal Safari and Safari View Controller.
The prominent **Add to Home Screen** heading and "Look for this option in the
Share menu" appear before three visual steps:
1. Tap Share. "Can't see Share? Tap the browser menu first." A separate **Browser
   menu** row shows the three-line symbol with its shorter bottom line, at the
   same size as the Apple-style Share symbol.
2. Tap Add to Home Screen. "Scroll down or tap View More to find it."
3. Tap Add, using the existing blue Add label.

The rounded square/plus symbol is retained. The guide ends with **You're all
set!** as instructional reassurance, not an installation-completion signal.
Android's existing three-step guide is unchanged: **More → Install and create
shortcut → Install**, with older menu labels in collapsed help.

"Can't find these options?" stays collapsed. On iOS it explains that, if Add to
Home Screen is unavailable, users can tap the compass icon at the bottom right
to open Safari and try again. There is no prominent Safari requirement, separate
embedded-browser guide, or additional browser-detection logic. Successful
installation directly through Safari View Controller remains physically
unconfirmed; the user has confirmed that its Share button is visible.
No address fields, clipboard controls, extra confirmation screens or automatic
browser-opening attempts are introduced.

The header and Close control are outside the scrollable content. Typical
390x844 and 375x667 iPhone screens are checked for no guide scrolling; smaller
screens, landscape and enlarged text use scrolling as a fallback. View changes
reset only the dialog content to the top and move reading focus to the selected
app heading with `preventScroll`; no editable control is focused or keyboard
opened. Tab/Shift+Tab remain within the dialog.

There is no custom installation prompt, completion tracking, desktop guidance
or scheduled promotional dialog. Browser-owned installation controls remain
outside this feature because the manifests are retained.

A cross-app selection offers a user-activated link to the target's own origin
with `install=1`. The destination opens its own instructions and removes that
flag using `replaceState`, retaining other parameters, fragments and history
state. Pearl handoff uses `/winds/1` because its root redirect intentionally
remains unchanged and does not forward query strings. Links preserve Phase 1
hostname/scheme/port detection and configured base-URL overrides.

The selected guide is retained in `sessionStorage` only for a reload of the
same canonical route, on the same origin and tab, for at most 15 minutes from
selection. Reloading never extends that expiry. This preserves the guide through
Pearl's existing automatic stale/missing-observation refresh without changing
its freshness checker, cooldown or reload timing. The last instruction type is
saved before analytics so automatic restoration does not replay selection,
menu or instruction-view events. Back, Close, Escape, backdrop dismissal and
handoff clear the stored intent immediately. A normal visit, route change,
history navigation or BFCache restoration discards it. Blocked storage safely
falls back to the visible guide without persistent restoration.

The dialog's two 192px app images have no initial `src`/`srcset`. Their sources
are assigned once when the dialog first opens, including an explicit incoming
handoff. Normal initial desktop and mobile loads therefore avoid two requests
and 80,804 bytes of PNG payload (41,073 Pearl + 39,731 Golf). Artwork, favicon,
Apple Touch and manifest references are untouched; browser-owned metadata
fetching is independent of the dialog. The images are deferred, not removed.

The handoff uses an ordinary `target=_self` link, matching normal cross-app navigation. This does not guarantee full Safari rather than Safari View Controller on iOS.
Browsers/OSes decide whether this is a tab, out-of-scope window or installed
app; no browser-specific forcing scheme is used. The handoff screen contains
only the selected app identity, a short sentence and a Continue button.

Standalone/fullscreen detection describes only the current display context;
it does not establish that either app has its own Home Screen installation.
The same iOS guide remains accessible in every context. Safari fallback advice
appears only in collapsed help. Analytics and temporary intent behaviour are
unchanged: context changes do not repeat an instruction-view event or extend
its expiry. Existing Pearl shortcuts continue to
work, but old bookmark entries may retain their old label/icon or browser launch
mode. An automatic upgrade of every old bookmark is not promised or required.

Both apps retain GA4 `G-BTFXTC61KN`. The only new installation events are
`install_menu_open`, `install_app_select`, `install_instructions_view` and
`install_handoff`. Parameters include source/target app, display mode and
applicable method/instruction type. These measure interest and guidance only;
no successful installation is inferred from instructions or standalone use.
Analytics exceptions are swallowed. GA4 property configuration is unchanged.

Device identification is necessarily heuristic. Spoofed or unusual
request-desktop-site user agents can hide mobile guidance. Normal iPhone,
desktop-style iPadOS and Android signatures are covered. Physical device checks
remain necessary; viewport emulation does not establish actual OS installation.

## Run and review locally

Run each command in its own terminal, from the corresponding repository:

```sh
# Pearl (existing pearl311 environment)
APP_ENV=development FLASK_DEBUG=0 python run.py
# Golf (existing golf311 environment)
APP_ENV=development python run.py
```

Open `http://localhost:5001/` and `http://localhost:5002/`. For an iPhone on the
same Wi-Fi, substitute the Mac's LAN hostname/IP in both URLs. Both servers must
be running. No local IP is stored in source. Ordinary LAN HTTP is suitable for
layout, instructions and navigation. Full manifest-based Android installation
may need trusted HTTPS; no certificates or system
trust settings are installed by this change.

In each repository/environment:

```sh
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s tests -v
node --test tests/*.test.cjs
```

The optional existing Playwright review dependency is not a runtime dependency.
With both servers running, `python tools/review_installation.py` runs Chrome and
WebKit against both apps using eleven device profiles: desktop, narrow desktop,
touchscreen Windows desktop, iPhone, classic iPhone (375x667), small iPhone
(320x568), 200% text iPhone, landscape iPhone, desktop-style iPadOS, Android
phone and Android tablet. It verifies desktop absence during
same-document resizing (320px, 1024px and 1440px), metadata retention and desktop
handoff cleanup. Mobile checks include instructions, dropdown/map/hole/wind
state, continued polling/animation, Back/dismiss behavior, header visibility,
fit at typical phone sizes, enlarged-text scrolling, hidden help, no editable
controls/visible URLs, keyboard focus, handoff flag cleanup,
simulated standalone use and exactly the four approved installation events.
Initial icon network requests must be zero in every profile; first opening must fetch both icons. Screenshots/results go to `/private/tmp/upwind-phase2-finding-fixes`.
Browser observation responses and test handles are intercepted locally, and GA
network requests are blocked. No OS installation or removal is performed.

The additional `tools/review_installation_refresh.py` checks Golf→Pearl with
fresh, ten-minute-old and unavailable observations in Chrome and WebKit. It
exercises the actual freshness checker and automatic reload, two further
cooldown-expired retries, unchanged installation expiry, event deduplication,
Back/Close cleanup and a later ordinary visit. An optional `--unavailable-html`
accepts a server-rendered outage fixture. Only browser responses/test storage
are controlled; production code and weather data are not changed.

`tools/review_installation_contexts.py` tests both handoff directions on local
ports and separate production-domain URLs served entirely from local servers.
For each configuration it covers browser→browser, browser→standalone,
standalone→browser and standalone→standalone, plus separate destination
standalone/fullscreen media signals. Chrome and WebKit run 48 cases in total.
The guide remains visible before/after reload, GA is deduplicated, the fixed
intent expiry is preserved, and Back/Close clear it. Unit tests also cover the
context combinations for iOS and Android. These controlled signals do not
simulate actual iOS window routing or independently installed applications.
Results/screenshots: `/private/tmp/upwind-phase2-standalone-fix/contexts/`.

## Physical-device checklist (required before release)

- Keep the existing Pearl Home Screen icon. Do not delete, replace or reinstall it.
- Record its label/icon/launch URL/mode before deployment, then verify that same
  icon still opens Pearl afterwards, including refresh, background/resume and
  existing dashboard range/station controls.
- Add a separate fresh Pearl installation; confirm Live Winds, its unchanged
  artwork and dashboard launch. Do not remove the old icon to do this test.
- Install Bermuda Golf; verify its Golf icon/name and Mid Ocean default.
- Keep both apps installed on the same device and launch each independently.
- Open saved Port Royal, Mid Ocean and individual hole links. Check Back/Forward.
- Reload the existing app to pick up the updated local script; retain its Home Screen icon.
- Repeat the reported scenario on an iPhone with only Live Winds installed: launch its Home Screen icon, choose Bermuda Golf, Continue, and verify the Golf guide remains accessible regardless of which window iOS opens. Complete installation in Safari. Repeat Golf → Pearl with only Golf installed where practical.
- From each standalone app, select Install App and choose the other app. Verify
  Continue handoff remains usable if the OS opens another app window rather
  than a full browser. Do not assume the other app is uninstalled.
- On iPhone/iPad follow the three visual steps in Safari and Safari View Controller; physically confirm installation through both routes. Check the menu,
  Share and plus symbols against the device. Confirm the prominent Add to Home Screen heading is easy to remember, the direct Share route works, the Browser menu fallback symbol is recognisable, and the compass fallback stays under collapsed help.
- Verify both full app names/icons on the selection screen, replacement by the
  guide, Back, Close and dismissal. Check a typical iPhone needs no scrolling;
  use a small iPhone and enlarged accessibility text to verify scrolling works
  without clipping the heading or Close. Check VoiceOver and reading focus.
- Verify Golf's Home Screen label remains Bermuda Golf. The user has confirmed the full name fits on iPhone. Pearl uses
  Live Winds for new installations; do not rename or replace its existing installation.
- On Android verify More → Install and create shortcut → Install on a phone and tablet. No physical Android device is currently available: browser emulation verifies app UI only, not the actual Chrome menu or launcher.
  Follow the browser's menu to add each app; check its icon, label, launch URL
  and launcher mask. No completion analytics should be emitted.
- On iPad check availability with its default desktop-style Safari UA, in both
  orientations and with a hardware keyboard where available.
- On desktop Chrome, Edge and Safari verify Install App is absent, including in
  narrow/resized windows and on a touchscreen PC. Confirm manifests/icons remain
  available; a copied `install=1` URL must clean up without showing a dialog.
- Handoff Golf → Pearl with fresh, stale and unavailable observations; confirm the guide survives automatic reload, Back/Close prevent reopening, and Analytics DebugView shows one instruction-view event for a restored guide. Repeat after foreground resume.
- Test stale/no-network observations and foreground resume. No old reading may
  be presented as a fresh live observation; no service worker should appear.

## Proposed deployment and rollback (not executed)

After review and explicit approval, commit each repository independently,
including all new/unignored icon assets. Record release commits and retain the
Phase 1 baselines. Deploy through each app's current process/environment and
existing WSGI application; no domain, credential, GA4 or service-worker setup
is needed. Confirm manifest MIME type, icons and installation links over public
HTTPS, then reload only the approved application's existing PythonAnywhere app.
Perform the legacy Pearl and fresh-install device checks immediately.

For rollback, deploy the recorded previous release through the same process;
do not reset a developer's working tree or remove user installations. Retain
new manifest/icon URLs on the rollback release if new installations have been
created, so those installations keep resolving stable identity/assets. This
compatibility rollback should be prepared before release. Existing launch URLs
remain valid under Phase 1 (Golf `/` would again launch Port Royal); newly added
menu controls can be removed without a worker-cache cleanup. No cache purge or
user reinstallation is required. Rollback cannot guarantee an OS will restore
an icon or name it has already cached.
