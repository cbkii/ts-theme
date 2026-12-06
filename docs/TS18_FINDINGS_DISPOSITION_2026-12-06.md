# TS18 outstanding-findings disposition — 6 December 2026

Scope: independent reconciliation of the open launcher findings (December audit F03–F15 and the 6 December follow-up items A–K) against the live #59 head `a9932cc`, the Organic Maps companion `b0a8d9c` (APK byte-identical to #86 `2c861a8`), Auxio #290 `b13a0b9` and Android 10 framework source. It precedes the v3.7 physical campaign, which has not run. Nothing here is TS18 physical evidence.

Evidence labels: **static** (current repository source), **AOSP** (Android 10 `android10-release` framework source), **historical** (earlier dated captures/reports, not reopened here), **inference**, **NOT_RUN**.

## Decisions

| Item | Disposition | Evidence and reasoning |
|---|---|---|
| A — HOME input yields automatic Maps cold start until a new HOME admission | **Behaviour retained; diagnostics and status corrected** | Static: any genuine touch/key/media action sets `automaticColdYielded`; only a real HOME stop/return, explicit `CATEGORY_HOME`, or the panel's own action re-arms it. Contrary evidence against narrowing it to "navigation-relevant" input: with the default N2 method, `nav-window.sh` dispatches cold admission with `--windowingMode 1` and compacts afterwards, so an unrequested launch after the driver starts using HOME would briefly cover HOME. Narrowing therefore cannot be shown free of foreground takeover without physical timing of that fullscreen phase. A quiet-timer re-arm is excluded. Implemented instead: one `navigation automatic-cold-yield cause=… affectsColdStart=…` trace per yield edge, `automatic-cold-rearm cause=retry|home-return|explicit-home`, and a truthful map-panel status. Previously, input before any Maps task existed parked `reconcile()` behind the background goal, so the panel kept an earlier "Waiting for Maps startup preference" message although nothing would proceed automatically. It now reads "Map start paused after input · Tap to show"; the existing panel action starts the map explicitly. The status is written only where reconcile() would show the automatic-blocker message (Organic Maps, native-window mode, not N0, no failure/observation/unavailable panel). Retry from a non-yielded state records an `automatic-cold-yield cause=navigation-request` immediately followed by `automatic-cold-rearm cause=retry`; this pair is expected. |
| Dead `yieldForMediaPreparation` | **Removed** | Static: its only caller was removed in `81270d7` (12 Nov). It was a misleading apparent re-arm path for the yield above. |
| F03 — `internalHomePause = staging != null`; `CATEGORY_HOME` treated as explicit | **No change** | Static: misclassifying a foreign pause as internal only prevents clearing an existing yield (conservative direction). An explicit `CATEGORY_HOME` delivery re-arming automatic Maps matches its intent. A launch token cannot prove pause cause. Revisit only with device evidence of a missed or unsafe re-arm. |
| F05 — `workerCancel` thread per cancellation | **Not a defect** | AOSP: `ICancellationSignal.cancel()` is `oneway`, so each cancel thread finishes promptly. Static: cancellation runs only on a provider timeout of the single-flight refresh (≤1 per 2 s while stuck) and on close; every `execute` site handles `RejectedExecutionException` with an UNKNOWN result. |
| F06 — held own-screen task keyed by task id only | **No change** | AOSP: `ActivityStackSupervisor.getNextTaskIdForUserLocked` allocates monotonically within the user's range and skips ids still present in stacks or recents, so in-boot reuse is not a realistic hazard. Static: returning from a Maps screen to the map raises the renderer-ready edge, which clears the hold into read-only observation. |
| F07 — `Snapshot.surfaceMatches` accepts width/height `<=` target | **No change; earlier ±1 px proposal rejected** | Static (Maps): `InCarWindowGeometryCoordinator` reports `map_container` content size (≤ task bounds; caption/insets differ), sets the reported surface to 0×0 when a new geometry epoch starts, and reports the expected size only after convergence. An exact-size rule would reject valid freeform content. Resize staleness is fenced by `freshFor` presentation generations for extended peers. Legacy V1 peers keep weaker structural evidence. |
| F04 — consent expiry and dispatch atomicity | **Verified as implemented; residual race documented** | Static: `TS18_CONSENT_UNTIL_S` is floor(ms/1000), so the shell is never more permissive than Java. The shell rechecks it at claim and immediately before each `am start`. It requires HOME window focus for automatic claims. A revocation after the helper spawns is honoured only at those checks (bounded by the 8 s receipt). The 8 s value remains an unmeasured engineering choice. |
| F10 — Auxio preparation deadline | **Verified fixed in Auxio `b13a0b9`** | Static: missing, expired or more-than-12 s deadlines and Activity recreation are rejected, and `finish()` always runs. The launcher caps its own deadline at 12 s. |
| F15 — `StartupReadinessLoader.geometry()` | **Verified fixed** | Static: layout params are compared before mutation; screen bounds are compared separately. |
| `BrowserSessionStarter.userUnlocked()` | **Retained** (earlier "dead code" claim withdrawn) | Static: live defensive gate with diagnostics. In practice the launcher is not direct-boot aware, so it is expected to stay true; it is cheap and fail-safe. |
| F08 cold browser bind, F11 transport ACK, F13 mask/input, F14 contrast | **Deferred: device evidence required** | No change is admissible without the discriminating observations listed below. |

## What v3.7 (or the next campaign) must discriminate

- Startup yield: the `a9932cc` build records `home.first_input` but not the cause. Correlate the first input time with automatic Maps dispatch and `AUTOSTART_*` codes. This follow-up adds `automatic-cold-yield cause=…` for later campaigns.
- N2 cold-admission fullscreen phase: the elapsed time between cold `am start` (mode 1) and the bridge's compact result, and whether HOME controls are covered. This decides whether a narrower yield is ever safe.
- Consent: the measured consent-receipt-to-dispatch interval against the 8 s receipt.
- Cold Music bind: the server-side sequence (framework admission → process → `onCreate` → `onBind` → `onGetRoot` → token) for the first failed browser connect.

All four items can be extracted offline with the read-only analyser:

```bash
python3 -I scripts/diagnostics/startup_authority_timeline.py TS18-Validation-v3.7.0-<run>.tar.gz --output timeline.md
```

It reads only `target-logcat-*.txt` and `framework-admission-*.txt` from `boot-<n>-<id>/` folders (a reassembled archive, an evidence directory or individual files). It parses:

- the launcher's `TS18Startup`, `TS18Media` and `TS18Nav` lines;
- the source app's `TS18Browser` service phases;
- only those `ActivityManager`, `MediaBrowser` and `MBServiceCompat` lines that concern the package the launcher tried to connect.

It writes Markdown plus JSON for each boot:

- startup phases;
- helper cold-launch mode and the fullscreen-phase duration up to the matching `windowed … transaction=` result;
- consent age at dispatch against the 8 s window;
- yield and re-arm causes, on builds that trace them;
- helper and controller failure codes;
- each browser connect attempt (`m2/start-diagnostic`), ordered against process start, server create/token/bind/root, client `onConnectFailed` and the outcome.

Its inference lines are interpretations and do not count as qualification. Maps, location and notification lines are never copied. Durations measured between `TS18Nav` lines use logcat's monotonic clock; the reported elapsed−monotonic offset range shows whether a suspend separated them.

Collector gap (source-verified, not changed in v3.7): `androidx.media` 1.8.0 logs `MediaBrowserServiceCompat` events under the tag `MBServiceCompat`. The v3.7 `framework` stream filters on `MediaBrowserServiceCompat`, so it never captures the server's `No root for client` line. A failed bind that shows a `phase=root` line followed by client `onConnectFailed` therefore cannot separate a null root from a failed `onConnect` delivery. The next collector revision should add `MBServiceCompat:I` under its own version, leaving the v3.7 module bytes unchanged.

## Test-environment note

Several host harnesses assume a non-root user and a clean JVM stderr. Run as root, or with an injected `JAVA_TOOL_OPTIONS` banner, they fail spuriously (`test_root_task_session_server`, `test_navigation_lifecycle`). `test_campaign` native-worker interruption also depends on process-group signalling that some sandboxes do not provide. CI runs as a normal user.
