# TS18 Dashboard

## First stable release · [TS18 Launcher 1.1.0](https://github.com/cbkii/ts-theme/releases/latest)

Install the standalone launcher APK on Android 10 and open it before selecting it as HOME. Keep the original launcher available for recovery. The dashboard integrates [Organic Maps In-Car](https://github.com/cbkii/organicmaps/releases/latest), [Auxio-TS](https://github.com/cbkii/Auxio-TS/releases/latest) and an existing NavRadio+ installation. Navigation speech and music levels are controlled in Maps and Auxio.

Start with the [documentation index](docs/README.md). It identifies current guides, historical evidence and the integration branch to inspect before a release review; old PR handoffs are not current build provenance.

Android dashboard development for CB's Topway TS18 (Android 10/API 29, 1280 x 720).

The repository has one launcher product and a separate test fixture:

- **`launcher/` - standalone TS18 HOME candidate (primary direction).** An ordinary independently signed Android launcher that owns the dashboard directly and removes DoFun/RePlugin from the normal runtime path.
- **`media-fixture/`** is a CI-only Media3 interoperability/decoder fixture, excluded from launcher runtime and distribution.
- The former `theme/` DoFun/RePlugin plug-in is **retired** and no longer built or released from this repository. The OEM DoFun host on the head unit is not affected and remains the HOME fallback.

DoFun remains installed and enabled during launcher qualification.

M2 is the intended TESTING default for Music and Radio, with explicit Legacy compatibility rollback. Cold Music Play uses the source-owned deadline contract; source-owned MediaBrowser sessions do not require notification access. Startup prefers silent service preparation and admits N2 Maps first; explicit NavRadio demand can use the bounded masked recovery described below. See [media](docs/MEDIA.md), [architecture](docs/ARCHITECTURE.md) and the [consolidated acceptance playbook](docs/CONSOLIDATED_TESTING_PLAYBOOK.md).

## Project posture: local, offline and private by default

**Local, offline and private by default** is the repository-wide position for `ts-theme`.

- **Network availability is optional.** Network access is not an assumed prerequisite for HOME operation.
- Prefer on-device state, local media libraries and offline-capable navigation applications where practical.
- There is **no remote analytics** by default. Do not add tracking, remote configuration, cloud logging or user-behaviour telemetry by default.
- Diagnostics are explicit, bounded and local/exportable; the user decides whether to share them.
- Remote services may be used only when a feature explicitly requires them and the dependency is visible, bounded and justified.

Recommended offline-capable ecosystem choices include **Organic Maps** and **OsmAnd/OsmAnd+** for navigation, and **Auxio-TS, Auxio and VLC** for local media. These are recommendations, not launcher dependencies.

## Standalone launcher

Package: `com.cbkii.ts18launcher`.

The launcher stays deliberately small: platform Android Views/Java, API 29, no Compose/AppCompat/Material runtime/Room/DataStore/Rx/DI, no launcher-owned player/queue/MediaSession/audio focus, no native libraries, and a one-DEX release envelope enforced by CI. A notification-listener service observes existing Android media sessions; bounded service readiness uses exact per-source adapters and standard MediaSession/MediaBrowser surfaces. Only the configured NavRadio explicit-demand fallback may lease a drawn opaque mask and initialise its source Activity; normal warm controls remain background-only.

### TS18 Mono Drive HOME

The known panel is 1280 x 720. Historical conservative geometry uses a 55 px top boundary, safe-right x=1225 and safe-bottom y=702; live display/decor/insets determine the current usable rectangle. HOME uses a **96 px side rail** and **88 px `[Radio controls] [shared active metadata] [Music controls] [DD MMM]` strip**. Physical SystemUI boundaries remain raw pixels; inner UI uses semantic Android dimensions where appropriate.

The rail can be Driver side, Left or Right; on this exact Australian RHD unit Driver side means right. Radio/Music control groups can be swapped independently with `Radio / Music sides`.

The rail order is fixed as **Apps at the top, optional 3-6 configurable quick slots in the middle, and Navigation at the bottom**. Quick 1 defaults to the **Settings** role. The HOME-shortcuts section can be disabled entirely from Settings; when disabled the middle quick slots disappear and their count/editor settings are hidden. When enabled, the visible middle slots divide the available middle rail height evenly rather than being packed as though all six were always present. Navigation remains fixed at the bottom.

The fixed Navigation button uses the selected accent hue. The date is display-only, transparent, non-clickable and non-focusable. Its compact 128 px allocation leaves more width for shared metadata.

### Shared media presentation

Radio and Music remain separate playback authorities but share one metadata area. The selected/last-explicit source has the strongest visual emphasis:

- selected source group uses a restrained charcoal-to-accent gradient pointing inward toward metadata;
- selected Play/Pause uses the filled semantic accent treatment;
- the inactive source remains fully actionable and retains a subtle accent gradient/ring rather than appearing disabled;
- source icons also distinguish selected versus inactive state without removing the inactive source's affordance.

The shared metadata surface uses a 22sp slow-marquee primary title/station plus static 16sp secondary artist/program/source. Identical session snapshots do not restart the marquee's five-second hold. MediaBrowser-acquired controllers are observed through their real MediaSession token and deduplicated against active sessions; empty/whitespace TITLE/ARTIST fields fall through to valid display-title/subtitle metadata. The last explicitly selected source resolves simultaneous stale `PLAYING` reports.

The Radio source icon always opens configured/default Radio. The Music source icon always opens configured/default Music. Normal app opening uses those explicit icons; a cold NavRadio Play may use its separate authenticated masked recovery; the shared metadata surface is display-only. Previous / Play-Pause / Next remain usable at all times. A press uses a bounded background sequence: exact package MediaSession -> evidence-backed source adapter -> exported MediaBrowser/session service -> bounded session discovery -> one directional command -> playback acknowledgement for Play/Pause. A Play/Pause intent is resolved once at tap time and retained through preparation; duplicate in-flight Play/Pause requests are coalesced. A non-dispatched Direct NavRadio Play may use one bounded masked Activity fallback; unsupported actions and already-dispatched transport are never retried through it. The launcher creates no MediaSession and never owns audio focus.

A **Warm media sources on HOME start** switch runs idempotent Media Ready reconciliation on HOME start/resume/focus. Auxio-TS may be passively prepared through its exact exported MediaBrowser wrapper with the source-owned Background Ready/PREPARE path. Generic sources use an exported standard MediaBrowser service when present. NavRadio+ remains **interactive-Play preparation only** until the installed API-29 build proves that starting its service while idle does not activate radio or switch routing. Preparing one source does not pause the other; a genuinely playing opposite source is paused only after the newly requested source has acknowledged Play.

On this exact unit **`com.tw.media` is Auxio-TS**, not native Topway music. NavRadio+ `com.navimods.radio` is adapted through its exported Media3 `RadioService` only when that component resolves in the installed build. Exact stock **`com.tw.radio`** declares no Android service component, so it remains existing-session/external-route only and is never secretly foregrounded for readiness. Private Topway radio commands remain outside this adapter until their transport/authority is separately qualified. Silent source-owned preparation is preferred. Explicit Radio demand may use one bounded, authenticated masked NavRadio Activity transaction when its background contract cannot become ready; current audio, legitimate setup flows and existing HOME/Maps task authority are preserved. Passive tuner activation remains gated. See the [current readiness contract](docs/CONTINUOUS_READINESS.md).

### Shortcut App / Icon model

HOME and drawer quick slots use one card with two clearly labelled halves:

- **App** - choose an installed app, use the semantic role default, or change role;
- **Icon** - `Auto` or a curated visual-only Material Symbols Rounded override.

`Auto` is truthful. An explicit app target previews and displays the installed application's real, untinted icon; a role shortcut uses its semantic monochrome role glyph. Explicit Icon overrides alter appearance only and never launch authority.

All fixed/user-selectable monochrome glyphs use one pinned family: **Google Material Symbols Rounded**, vendored from `google/material-design-icons@40a7a292a79d9394157e1ea24f83d52d5e17c556` under Apache-2.0. Only the curated set is shipped. See [icon sources](docs/ICON_SOURCES.md).

### Appearance and accent hue

Launcher chrome uses Auto / Day / Night appearance (older High contrast / Dim selections map to Day / Night). Scheduled Auto is the default, with 07:00/19:00 anchors unless changed; user anchors may cross midnight. Legacy sensor selection resolves to Schedule. Day/Night updates launcher chrome in place; the external navigation app owns its appearance independently.

Accent hue is deliberately simple and independent of appearance mode. Settings presents a **single strip of coloured circles** for Orange, Amber, Lime, Green, Teal, Cyan, Blue, Purple, Pink and Red. Hue affects only the semantic accent role: primary/selected/focus elements, subtle source accents, section accents and fixed Navigation. Neutral black/charcoal/white hierarchy remains unchanged.

Setup is a short, skippable checklist offered after HOME is usable when Music, Radio and Navigation assignments are all empty; it can be repeated from Settings. It never silently takes HOME or grants access.

### Apps drawer

Apps opens an in-HOME overlay. The drawer has Settings and Close actions, five configurable quick-access slots, always-visible local search with a prominent voice-search action, and a five-column installed-app grid with real application icons. Drawer shortcuts use the same App/Icon semantics as HOME slots.

### Exact-device responsiveness only

This launcher is not a generic resizable/split-screen HOME. Responsive work is limited to known TS18 landscape states: the physical 1280x720 panel, the decor-fitted surface, and exact right-sidebar shown/hidden geometry when runtime evidence supports it. The known 1225 px safe-right remains the default full-panel authority while the Topway right sidebar is present. Do not generalise to phone/tablet/split-screen breakpoints.

### HOME navigation surfaces

Settings has one authoritative **HOME navigation surface** preference with two mutually exclusive modes:

- **Native navigation window - TESTING** - primary path: one real external navigation task on display 0 in Android freeform `windowingMode=5`, bounded to the launcher navigation rectangle.
- **Fullscreen only** - explicit safe fallback.

The earlier launcher-owned Leaflet/WebView online map is **retired**. On upgrade or settings import, a stored `leaflet` surface or legacy `map.enabled=true` resolves to explicit **Fullscreen only**, historical `raw_freeform` resolves to `native_window`, and the retired keys are dropped. `navigation.surface.mode` is the sole surface authority.

Exact TS18 evidence from a known-good DoFun/Organic Maps launch establishes a real external navigation task on display 0 in freeform mode 5, alongside Topway `isPipLauncher ... :navi` policy. The launcher therefore treats package + task ID + current top component + display + windowing mode + task bounds as the machine-state authority. It does **not** claim that raw `am task resize` reproduces DoFun's full private Topway navigation policy.

The mode-5 path is root-assisted but bounded. Java resolves the configured package's ordinary exported launcher Activity and derives the Android user from the launcher process UID (the application UID itself is not used as a user ID). One helper transaction first adopts exactly one same-user, same-package task with a known matching component; only if none exists does it launch that component once with explicit display 0 and mode 5, then acquire, resize and verify the exact task. Ambiguous tasks fail closed. HOME stops do not cancel an in-flight transaction, callbacks coalesce behind one operation, and bounded event-driven recovery keeps HOME usable; Retry and Open fullscreen remain explicit escape paths, not normal startup requirements.

Physical testing of `PR11-5aea8bc` proved visible bounded Organic Maps rendering on standalone HOME but also exposed unreliable warm lifecycle/app handoff and permission/settings UI after launcher-driven task handling. Current code no longer restarts a warm navigation Activity merely to park it: one atomic helper transaction validates the same-user Organic Maps and canonical HOME tasks, focuses HOME, then revalidates the unchanged mode-5 task, component and bounds. Cold acquisition remains the ordinary direct MAIN/LAUNCHER start. Explicit fullscreen/freeform mode changes remain a separate Android-Q transaction and may use `am start --task` because the captured TS18 behaviour rejects resize until the existing task is first established in mode 5. These changes are repository-verified but still require exact-device retest; inside-map touch, warm recovery and vehicle lifecycle remain physical gates.

Machine-state success is not physical HOME success. Mode 5 still requires exact-device qualification of visible composition, map touch inside the rectangle, launcher touch outside it, app-drawer round trips, fullscreen/HOME transitions, unrelated-task isolation, navigator switching, process recreation, reverse return, reboot, cold boot and ACC sleep/wake.

See [native HOME navigation window](docs/NATIVE_NAVIGATION_WINDOW.md), the [physical playbook](docs/NAVIGATION_WINDOW_PHYSICAL_PLAYBOOK.md), the [roadmap](docs/NAVIGATION_SURFACE_ROADMAP.md) and [Topway desktop-window contracts](docs/TOPWAY_DESKTOP_WINDOW_CONTRACT.md).

## Configuration and diagnostics

Versioned SAF JSON export/import is whitelisted and transactional. It includes app/role assignments, HOME shortcut visibility/count, rail and Radio/Music sides, navigation-surface/map settings, media mode, startup media warm-up, accent hue, icon overrides and appearance schedule. It does not export secrets, caches or location history.

Read-only physical evidence helpers:

- `scripts/termux/measure-standalone-launcher.sh` - CPU/RAM/frame measurements;
- `scripts/termux/collect-window-media-evidence.sh` - bounded task/window, package/service, MediaBrowser/MediaSession, display-density and relevant-log capture;
- `scripts/termux/collect-fast-media-evidence.sh` - bounded source/user/root-domain/service/session readiness capture and a generated physical fast-media playbook under `/storage/emulated/0/Download/ts-theme/`;
- `scripts/termux/collect-navigation-window-evidence.sh` - read-only focused activity/window/input/surface checkpoints plus bounded broader platform/Topway/DoFun discovery;
- `scripts/termux/collect-topway-window-policy-evidence.sh` - read-only bounded exact-device collection for unresolved Topway/DoFun navigation policy.

These diagnostics do not mutate protected state. Permission/time-out/root gaps are BLOCKED/UNVERIFIED rather than evidence of absence.

## UX and physical qualification

[Mono Drive UX acceptance](docs/MONO_DRIVE_UX_ACCEPTANCE.md) defines quantitative contrast/touch/motion gates, the 1280x720 API29 emulator matrix, and physical TS18 measures.

Before any further typography, icon-size or touch-target redesign, capture and validate the actual device's `wm size`, `wm density`, `densityDpi` and relevant display metrics. Do not convert proven SystemUI boundaries away from raw pixels merely for stylistic consistency.

Physical validation is still required for the selected/inactive media hierarchy and gradients, 128 px date, adaptive rail spacing and shortcut-disable state, actual app-icon Settings preview, colour-circle accent selector, installed-source media readiness, appearance modes and exact sidebar/decor-fitted geometry. Fast-media qualification separately covers launcher/player restart, cold boot, repeated HOME returns, root unavailable, Auxio USB late/unavailable, opposite-source playback, reboot and ACC sleep/wake. Audible onset remains a physical observation rather than a CI claim. Native navigation qualification separately covers stable warm task reuse, map touch, drawer/app transitions, fullscreen/HOME return and lifecycle transitions without spurious permission/settings prompts or task/process churn.

## Safe HOME rollout

For a new installation, test the APK as an ordinary Activity before explicitly enabling/selecting its HOME alias. On an already configured unit, resolve and preserve the current HOME. DoFun remains installed/enabled as rollback through reboot/cold-boot/ACC qualification. Automatic compact startup and masked Radio recovery need the launcher selected as HOME; those checks cannot pass in ordinary-Activity mode.

Reverse-camera hand-off/return remains roadmapped physical validation only. There is no reverse-camera implementation in this launcher.

## Development

```bash
python3 tools/ts18_theme.py validate
python3 -m unittest discover -s tests -v

gradle :launcher:lintDebug :launcher:testDebugUnitTest :launcher:assembleDebug
```

CI also requires an empty launcher release runtime dependency graph, signed/minified one-DEX/no-native/no-Kotlin/no-AndroidX/no-RePlugin release envelope, no retired online-map assets or WebView bridge, Material Symbols attribution and valid APK signature.

## Testing and candidate releases

The fixed draft **000 Testing Only Version** is an explicit development/physical-validation channel rather than an automatic output of every PR validation. Request a snapshot in any of four ways:

- add the `testing-apk` label to a PR;
- put `/testing-apk` in the newest PR commit message;
- comment `/testing-apk` in the PR conversation;
- run **Refresh Testing APK Draft** manually from the default branch and set `source_to_build` to a PR number, branch, tag or commit SHA.

Commit/comment commands also ensure the PR carries the `testing-apk` label. The draft retains the two newest successfully published snapshot groups, each with distinct TESTING/DEBUG APKs and metadata. Its human-readable release notes identify the PR, snapshot head, actual built SHA, trigger and workflow run for each APK. TESTING keeps `versionName=0.0.0-testing`. New TESTING builds use the version code of the Latest stable release. A matching signer allows same-code replacement in either direction when data formats are compatible. A new stable release advances the code. Use the APK hash and source revision to identify each build.

Request a TESTING snapshot when an installable build is needed for exact TS18 physical validation or another meaningful engineering checkpoint; ordinary CI remains the right path for incidental commits that do not need device installation.

The separate **Standalone Launcher Candidate** workflow produces an explicitly versioned qualified bundle and may optionally publish a prerelease. The legacy **Manual Release** workflow remains separate.

CI proves source/build/release contracts only. It does not prove physical head-unit behaviour.

Current observation contract: M2 uses its source-owned browser sessions and event-driven registry; listener-only discovery requires notification access. `ProcessMediaSessionMonitor` is demand-gated to explicit Legacy sources, with Binder reads on one worker and publication on main; its visible-only one-second verification tick is idle when both sources use M2. Storage events can request background reconciliation while HOME is hidden. Browser authority neither grants notification access nor creates a second playback authority.
