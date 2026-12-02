# Personal analytics exclusion

Each application has an unlisted `/analytics-preferences` page. It changes only
this app's local preference in the current browser/profile or installed app.
Other visitors retain the existing GA4 configuration `G-BTFXTC61KN`, automatic
page views, enhanced measurement and custom event parameters. No GA property,
internal-traffic filter, identity, manifest, weather refresh or map logic changes.

## Configure on Mac

For local testing, open each of these in the browser/profile you use:

- Pearl: `http://localhost:5001/analytics-preferences`
- Golf: `http://localhost:5002/analytics-preferences`

Choose **Exclude this browser/app** and confirm **Analytics excluded for this
browser/app.** Return using the page's link. Refresh and revisit preferences to
check the saved status. For a desktop installed app without an address bar,
Control+Alt+Shift+A (Control+Option+Shift+A on Mac) opens the page internally;
the shortcut ignores typing fields and repeated keydown events.

After deployment, configure the production origins separately:

- `https://pearl.upwindsports.com/analytics-preferences`
- `https://golf.upwindsports.com/analytics-preferences`

Localhost, a Mac's LAN IP, different ports, production domains, browser profiles
and private browsing sessions can have different storage. Configuring the local
site does not configure production. Repeat in Chrome and Safari if using both.

## Configure on iPhone / iPad

In Safari, visit the preferences URL for each app and exclude that context.
Then separately open **each installed Home Screen app**:

1. Open the existing **Install App** dialog (Pearl's menu or Golf's course dropdown).
2. Tap the **Install App** heading five times quickly, with less than one second
   between taps. This opens preferences in the same origin/window, inside the
   app's existing manifest scope. It does not use `window.open` or an external URL.
3. Choose **Exclude this browser/app**, confirm the status, and use **Return**.

Treat Safari, installed Live Winds and installed Bermuda Golf as separate
contexts. iOS storage sharing/seeding varies; verify the status independently in
each context rather than inferring it from standalone mode. No reinstall is needed.
The same steps work when analytics is already excluded, including re-enabling it.
Regular visitors see no additional menu item or settings link.

For an app installed against a local LAN URL, first verify exclusion there too;
its origin differs from the production installation. Update/reload old open pages
once after deployment so they contain the new exclusion gate.

## Verify tracking

Use a clean browser context with no exclusion as the control. In developer tools,
record Network requests while loading and interacting with a dashboard:

- Normal: the Google script loads once, GA4 initializes once, and page views and
  deliberate custom events are emitted as before. Golf `hole_select` and the
  existing `install_*` events retain their parameters and deduplication.
- Excluded: no Google tag is downloaded, no `g/collect` requests occur, and custom
  events are dropped rather than queued. Verify after navigation, reload and a
  real browser/app restart. Filters can include `googletagmanager`,
  `google-analytics`, `analytics.google` and `collect`.
- Preferences: no analytics initialization or requests occur in either state,
  including immediately after **Enable analytics tracking**. Return to a dashboard
  to resume tracking.
- Re-enable: the next dashboard loads normal GA4; opting out again stops it.

On iPhone, inspect the actual Safari/Home Screen context using Safari's remote
Web Inspector on the Mac if available. A changed GA dashboard total is not a
reliable immediate test because reporting and existing internal filters can lag.
The already-open-page guard is `window['ga-disable-G-BTFXTC61KN']`. It is true on
excluded pages and on the preferences page, even when its saved setting is enabled.

## Persistence and safeguards

Preference keys are `upwind:analytics:excluded:pearl:v1` and
`upwind:analytics:excluded:golf:v1`, storing only `1` for exclusion. First-party,
host-only cookies `upwind_analytics_excluded_pearl` / `_golf` mirror the preference
with a one-year Max-Age, Path=/ and SameSite=Lax (Secure on HTTPS). App-specific
cookie names prevent leakage between local apps sharing an IP with different
ports; localStorage is also origin-scoped. Either excluded value takes precedence.
Enabling tracking clears both copies. No identifying data is stored.

The inline gate evaluates preferences before appending Google's async script.
Excluded pages do not initialize the tag or use consent-mode pings. Google's
[documented disable property](https://developers.google.com/tag-platform/security/guides/privacy#turn_off_google_analytics)
protects a previously loaded tag. Storage, focus and pageshow handlers synchronize
restored/open documents without adding page refreshes, polling, configuration calls
or replaying excluded events. A newly enabled, previously excluded document can
initialize once; normal documents never initialize twice.

Cookies provide a fallback when localStorage is unavailable. If neither storage
mechanism can save exclusion, preferences shows an explicit failure instead of
claiming persistence. Browsers can clear/evict storage, and private contexts can
be temporary; check status after clearing website data or changing browser policy.
Existing requests/events sent before opting out cannot be withdrawn. This is
self-exclusion, not access control, and it never changes other visitors' tracking.

## Automated checks

Run the complete repository suites:

```sh
python -m unittest discover -s tests -p 'test_*.py' -q
node --test tests/*.test.cjs
```

The preferences unit tests cover both app identities, blocked storage/cookies,
normal initialization, event suppression, re-enable, restored documents, hidden
entry controls and safe same-origin return URLs. Browser checks must also inspect
real Google tag requests while intercepting collection delivery to avoid polluting
production analytics. Browser emulation cannot prove iOS's OS-level storage sharing
or persistence; finish with a physical check in each actual installed app.

With both local servers running and the optional Playwright environment available,
run `python tools/review_analytics_preferences.py --output /private/tmp/upwind-analytics-review/browser`.
This checks Chrome and WebKit, browser and simulated standalone contexts, local
ports and production-shaped origins serving local content. It verifies zero Google
requests while excluded, real tag page-view/custom-event payloads when enabled,
same-window access, cross-tab exclusion and an actual Chrome process restart.
Collection endpoints are intercepted so test events are not delivered to GA4.
Saved test profiles and reports belong outside the repository.
