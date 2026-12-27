# TS18 outstanding-findings disposition — 6 December 2026

Scope: independent reconciliation of the open launcher findings (December audit F03–F15 and the 6 December follow-up items A–K) against the live #59 head `a9932cc`, the Organic Maps companion `b0a8d9c` (APK byte-identical to #86 `2c861a8`), Auxio #290 `b13a0b9` and Android 10 framework source. It precedes the v3.7 physical campaign, which has not run. Nothing here is TS18 physical evidence.

Evidence labels: **static** (current repository source), **AOSP** (Android 10 `android10-release` framework source), **historical** (earlier dated captures/reports, not reopened here), **inference**, **NOT_RUN**.

## Decisions

| Item | Disposition | Evidence and reasoning |
|---|---|---|
| A — HOME input yields automatic Maps cold start until a new HOME admission | **Behaviour retained; diagnostics and status corrected** | Static: any genuine touch/key/media action sets `automaticColdYielded`; only a real HOME stop/return, explicit `CATEGORY_HOME`, or the panel's own action re-arms it. Contrary evidence against narrowing it to "navigation-relevant" input: with the default N2 method, `nav-window.sh` dispatches cold admission with `--windowingMode 1` and compacts afterwards, so an unrequested launch after the driver starts using HOME would briefly cover HOME. Narrowing therefore cannot be shown free of foreground takeover without physical timing of that fullscreen phase. A quiet-timer re-arm is excluded. Implemented instead: one `navigation automatic-cold-yield cause=… affectsColdStart=…` trace per yield edge, `automatic-cold-rearm cause=retry|home-return|explicit-home`, and a truthful map-panel status. Previously, input before any Maps task existed parked `reconcile()` behind the background goal, so the panel kept an earlier "Waiting for Maps startup preference" message although nothing would proceed automatically. It now reads "Map start paused after input · Tap to show"; the existing panel action starts the map explicitly. The status is written only where reconcile() would show the automatic-blocker message (Organic Maps, native-window mode, not N0, no failure/observation/unavailable panel). Retry from a non-yielded state records an `automatic-cold-yield cause=navigation-request` immediately followed by `automatic-cold-rearm cause=retry`; this pair is expected. |
| Dead `yieldForMediaPreparation` | **Removed** | Static: its only caller was removed in `81270d7` (12 Nov). It was a misleading apparent re-arm path for the yield above. |
| F01 — `onUserInteraction()` treated as physical input | **Verified corrected; retained** | Static: `LauncherActivity` routes only `dispatchTouchEvent`, `dispatchKeyEvent`, `dispatchGenericMotionEvent` and explicit actions to `noteUserInteraction(cause)`, and internal automatic launches in `nav-window.sh` use `0x10040000` (`NEW_TASK | NO_USER_ACTION`). Remaining gap: behavioural coverage on API 29 of real callbacks (internal preparation launch, external launch, touch, explicit HOME) beyond source-string tests. That needs instrumentation on an emulator or the device. |
| F02 — touch-down cancels Music preparation that the following Play should join | **Verified corrected (`da0bce1`); stage tests added** | Static: `yieldToOperator()` and its `completions.size()` heuristic were replaced by an explicit `Authority` (`AUTOMATIC`, `USER_JOINED`, `CANCELLED`). Touch-down only sets `operatorInput`, which matters solely before a launch is admitted; `join()` promotes the transaction and keeps the original deadline. `test_masked_source_runtime` now holds touch-down then same-source join at each stage named by the audit: before the mask is drawn, with the launch in flight, during post-launch observation, while settling at HOME, and after cleanup (not joinable). Each requires exactly one admitted launch, no HOME move and both completions. Reintroducing the old cancellation is caught by the in-flight stage alone. |
| F09 — alternate preparation generations | **Retained; not re-reviewed here** | The audit rates the correction sound. Its hardening suggestions (preserve the earliest failure after late readiness, richer readiness evidence) have no identified defect behind them and are not implemented. |
| F12 — Radio | **Regression scope only** | No defect or owner evidence; no change. |
| F03 — `internalHomePause = staging != null`; `CATEGORY_HOME` treated as explicit | **No change** | Static: misclassifying a foreign pause as internal only prevents clearing an existing yield (conservative direction). An explicit `CATEGORY_HOME` delivery re-arming automatic Maps matches its intent. A launch token cannot prove pause cause. Revisit only with device evidence of a missed or unsafe re-arm. |
| F05 — `workerCancel` thread per cancellation | **Not a defect** | AOSP: `ICancellationSignal.cancel()` is `oneway`, so each cancel thread finishes promptly. Static: cancellation runs only on a provider timeout of the single-flight refresh (≤1 per 2 s while stuck) and on close; every `execute` site handles `RejectedExecutionException` with an UNKNOWN result. |
| F06 — held own-screen task keyed by task id only | **No change** | AOSP: `ActivityStackSupervisor.getNextTaskIdForUserLocked` allocates monotonically within the user's range and skips ids still present in stacks or recents, so in-boot reuse is not a realistic hazard. Static: returning from a Maps screen to the map raises the renderer-ready edge, which clears the hold into read-only observation. |
| F07 — `Snapshot.surfaceMatches` accepts width/height `<=` target | **No change; earlier ±1 px proposal rejected** | Static (Maps): `InCarWindowGeometryCoordinator` reports `map_container` content size (≤ task bounds; caption/insets differ), sets the reported surface to 0×0 when a new geometry epoch starts, and reports the expected size only after convergence. An exact-size rule would reject valid freeform content. Resize staleness is fenced by `freshFor` presentation generations for extended peers. Legacy V1 peers keep weaker structural evidence. |
| F04 — consent expiry and dispatch atomicity | **Verified as implemented; residual race documented** | Static: `TS18_CONSENT_UNTIL_S` is floor(ms/1000), so the shell is never more permissive than Java. The shell rechecks it at claim and immediately before each `am start`. It requires HOME window focus for automatic claims. A revocation after the helper spawns is honoured only at those checks (bounded by the 8 s receipt). The 8 s value remains an unmeasured engineering choice. |
| F10 — Auxio preparation deadline | **Verified fixed in Auxio `b13a0b9`** | Static: missing, expired or more-than-12 s deadlines and Activity recreation are rejected, and `finish()` always runs. The launcher caps its own deadline at 12 s. |
| F15 — `StartupReadinessLoader.geometry()` | **Verified fixed** | Static: layout params are compared before mutation; screen bounds are compared separately. |
| F15 — remaining workload items (watch/refresh repetition, repeated verification, provider churn, focus requests, unchanged-state publication, collector contention) | **Measure first; no change** | The audit itself requires measured counts before any reduction, and none of these items has an identified defect. The analyser now reports root-broker and root-helper counts per action and per minute; the other metrics need capture data or new trace points and are not implemented. |
| `BrowserSessionStarter.userUnlocked()` | **Retained** (earlier "dead code" claim withdrawn) | Static: live defensive gate with diagnostics. In practice the launcher is not direct-boot aware, so it is expected to stay true; it is cheap and fail-safe. |
| F11 — transport skip acknowledgement | **Engine unchanged; contract pinned by regression tests** | Static: `ACKNOWLEDGED` on a NEXT/PREVIOUS only settles pending state. It means the owning session was observed committing the requested kind of change (a different item, or a PREVIOUS restart of the same item at ≤1000 ms that dropped ≥1500 ms from the position estimated at dispatch, with Auxio extrapolated at 1x). It is observational, not proof of causation, and nothing resends on it or on its absence. A natural track change inside the 2 s window can therefore acknowledge a skip, but this only changes which result is reported, never what is sent. `DirectTransportAcknowledgementTest` covers 30 sequential NEXTs each acknowledged by its own change, NEXT then PREVIOUS settled in dispatch order, natural change with no replay, metadata gaps (empty id, buffering), a late change after expiry (passive only), token replacement, and the PREVIOUS thresholds. Mutations of the 1500/1000 ms limits, the extrapolation, the loaded check and the rewind rule are each caught. Removing the `break` after an acknowledgement is an equivalent mutation, because the dispatch baseline reset already blocks reuse of the same observation. Audible output and real Auxio publication timing remain device-only. |
| F14 — SystemUI `ContrastColorUtil: background can not be translucent: #cd4f4e4e` | **Not supplied by TS18 repos; no change** | AOSP 10: `ContrastColorUtil.calculateContrast` calls `Log.wtf` for any non-opaque background. `Notification.Builder` uses framework `notification_material_background_color` as that background for non-colorized notifications (`resolveContrastColor`, `resolveNeutralColor`), and the app's own `notification.color` only for colorized ones (`resolveBackgroundColor`). AOSP defines that resource as opaque `#ffffffff`, and `@color/black` at night. Static, all three repos at their current heads: no source contains `cd4f4e4e`; ts-theme ships no SystemUI or framework overlay and posts no notification; Auxio sets no notification colour and does not colorize; Organic Maps' notification colours are opaque. Inference: the value comes from a device-side override of that resource or from another package's colorized notification; either way it is outside TS18 repo ownership. Any app-side avoidance (for example colorizing the Auxio notification) would be unsolicited restyling, and a resource fix would be a protected change, so neither is admissible. Read-only discriminator: one `dumpsys dropbox --print system_app_wtf` entry (its stack names the builder path) and the resolved value of `android:color/notification_material_background_color` together with `cmd overlay list`. `ts18-validate.sh` captures only the dropbox index. |
| F08 cold browser bind, F13 mask/input | **Deferred: device evidence required** | No change is admissible without the discriminating observations listed below. |

## What v3.7 (or the next campaign) must discriminate

- Startup yield: the `a9932cc` build records `home.first_input` but not the cause. Correlate the first input time with automatic Maps dispatch and `AUTOSTART_*` codes. This follow-up adds `automatic-cold-yield cause=…` for later campaigns.
- N2 cold-admission fullscreen phase: the elapsed time between cold `am start` (mode 1) and the bridge's compact result, and whether HOME controls are covered. This decides whether a narrower yield is ever safe.
- Consent: the measured consent-receipt-to-dispatch interval against the 8 s receipt.
- Cold Music bind: the server-side sequence (framework admission → process → `onCreate` → `onBind` → `onGetRoot` → token) for the first failed browser connect.

All four items can be extracted offline with the read-only analyser:

```bash
python3 -I scripts/diagnostics/startup_authority_timeline.py TS18-Validation-v3.7.0-<run>.tar.gz --output timeline.md
```

It reads only `target-logcat-*.txt` and `framework-admission-*.txt` from `boot-<n>-<id>/` and `boot-followup-<uptime>-<id>/` folders (a reassembled archive, an evidence directory, one boot folder or individual files). Unreadable or truncated archives are reported as input problems, and any partial results are kept. The analyser detects mixed loose files only when startup markers identify more than one boot. Keep each capture in its own boot folder. It parses:

- the launcher's `TS18Startup`, `TS18Media` and `TS18Nav` lines;
- the source app's `TS18Browser` service phases;
- only those `ActivityManager` lines that concern the package the launcher tried to connect;
- only those `MediaBrowser` lines that come from the launcher's own pid;
- server-side lines (`TS18Browser`, `MediaBrowserService`, `MBServiceCompat`) concerning the launcher as client, attributed to the server package by pid. If that process start was not captured, they are reported as unattributed and are not used for inference.

It writes one Markdown report and one JSON report with sections for each boot.

- startup phases;
- for each helper cold launch:
  - the method actually dispatched and the dispatch time, from the last `launch-journal phase=dispatching` line. The `cold launch … mode=` line follows `am start` and can misreport the mode after an option fallback.
  - whether it was fullscreen-first (N2), and the `am start` duration;
  - dispatch→`windowed` time. Transaction ids restart for each controller, so matches never cross a reused id.
- consent age at dispatch against the 8 s window (`sampledAt <= now < sampledAt + 8000`);
- yield and re-arm causes, on builds that trace them;
- helper and controller failure codes;
- each browser connect attempt (`m2/start-diagnostic`), ordered against process start, server create/token/bind/root, client `onConnectFailed` and the outcome.
- for F13, each launcher startup mask's hold interval and removal result (`startup-loader/mask-attached|mask-removed|mask-removal-unconfirmed`, elapsedRealtime). In follow-up runs with `input-incident/` samples, every `TS18Ready_` mask window listed by `dumpsys input` or `dumpsys window` is classified against the launcher's own trace:
  - `attached-per-trace`;
  - `removed-before-dump`: the window survived a confirmed removal. This would directly support the stale-mask hypothesis.
  - `listed-after-unconfirmed-removal`;
  - `unknown-to-trace`.
- for F15, root work measured rather than assumed: `root-broker` requests per action (results, unconfirmed outcomes, maximum round trip, result codes) and one-shot `helper action=` runs (non-zero exits, total and maximum time), plus a per-minute series from the launcher process start. Startup and steady-state root load can then be compared on the same boot.

  Incident sample times come from `/proc/uptime`, the same boot-time clock as elapsedRealtime. Only mask titles are read from the dumps.

Its inference lines are interpretations and do not count as qualification. Maps, location and notification lines are never copied. Durations measured between `TS18Nav` lines use logcat's monotonic clock; the reported elapsed−monotonic offset range shows whether a suspend separated them.

Cold-bind interpretation, verified against the AOSP 10 sources (`MediaBrowser`, `MediaBrowserService`, `IMediaBrowserService.aidl`), androidx.media 1.8.0 and Auxio `b13a0b9`:

- **Route.** On API 29 the launcher's framework `MediaBrowser` reaches Auxio through the framework `MediaBrowserService` delegate inside `MediaBrowserServiceCompat`. A null root is therefore logged under the tag `MediaBrowserService` ("No root for client …"), not `MBServiceCompat`. androidx's own `MBServiceCompat` "No root" path serves only legacy messenger clients. The v3.7 filter `MediaBrowserServiceCompat` matches neither tag.
- **Client failure paths.** The client calls `onConnectionFailed` only in two cases:
  - `bindService` returned false (silent) or threw ("Failed binding to service …");
  - the service sent `onConnectFailed`, which the framework service does only for a null `onGetRoot`.
- **Other outcomes.** A `RemoteException` during `connect` ends as a suspension. A root requested while the session token is unset gets no reply, so the client waits.
- **Auxio's root.** `getRoot()` is never null. `AuxioService.onGetRoot` rejects only a malformed client identity, so a launcher failure with no server lines most likely means `bindService` returned false.
- **Binding.** The framework calls `onBind` once per service instance for each intent; later binds reuse the cached binder. A missing `phase=bind` on a warm attempt is therefore normal, and a recreated service calls `onBind` again.
- **Collector gap.** The v3.7 `framework` stream filters on `MediaBrowserServiceCompat` and does not capture `MediaBrowserService`. A null root still shows as client `onConnectFailed for …`, which v3.7 does capture. The server line would add the service class. The next collector revision may add `MediaBrowserService:I` under its own version; the v3.7 module bytes stay unchanged.

## Companion changes since the v3.7 builds (27 December source review)

Static review of every commit after the v3.7 companions: Organic Maps `2c861a8..master` (51 commits), Auxio `b13a0b9..dev` (28 commits), and #61 for the launcher. None of these is v3.7 physical evidence. Before attributing a v3.7 symptom to the launcher, rule out these companion-side causes. Each is present in the v3.7 companions and changed afterwards.

| v3.7 symptom | v3.7 cause (evidence) | Changed in |
|---|---|---|
| InCar voice guidance found off after a boot | **Static:** every `TtsPlayer` engine failure path calls `lockDown()`, which persists `TTS.setEnabled(false)`. `initialize()` does not retry while unavailable. **Inference:** one slow or failed TTS bind at a cold boot mutes all later drives. | Maps `0bcebd14ed`, `d761b8fdbb`, `2a83e125fb` |
| No tone when TTS is unavailable | **Observation (file):** `in_car_tts_fallback.ogg` (blob `b4c2177d30`) is not decodable. `ffmpeg` reports a CRC mismatch, and there is no Ogg page after the 3,650-byte headers, so it has no audio packets. `speed_cams_beep.m4a` and the 19 voice-pack clips decode. | Maps `a5035eb0a7` (PCM WAV, verified uncompressed in each APK) |
| Music left ducked after a Maps prompt | **Static:** navigation speech focus is not released when the engine never sends a terminal callback, or when `isSpeaking()` throws | Maps `ea82cd3037`, `41e4f35617` |
| Clipped arrival prompt; stale "then …" after a new turn | **Static:** `onDestroy` stopped speech at arrival. A superseded submission loop appended its suffix. | Maps `836dc9fc39`, `d68844d3c6` |
| Guidance stops, or planning stays "calculating", after HOME replaces the Maps Activity | **Static:** UI hosts stopped `NavigationService`. The old Activity's `detach()` cleared the new container. | Maps `4965e82262`, `80c1aea899` |
| F13: map blank after a surface recovery; mask lifted over a background-only frame; next tap swallowed or zoomed after HOME | **Static:** the process-static renderer context counter could miss or duplicate the ready announcement. The empty init frame reported presentation. Gesture state was not reset on `ACTION_CANCEL`. | Maps `7e589e747a`, `ffe673a2ad`, `07783ffe73` |
| A Topway display keeps old metadata after its broadcast mode is switched off in Auxio Settings | **Static:** the mode-exit clear in Auxio `7b9fd2825` is reachable only from the coordinator setter, which nothing calls. The Settings preference writes the mode directly, so no clear is sent. | **Open:** awaits a decision on sending one clear after broadcasting is disabled |

Read-only discriminators for the first two rows: the Maps TTS-enabled preference compared with the boot's `Failed to … TextToSpeech` lines, and a MediaPlayer error at the fallback cue. Current Maps builds add a separate test tone and a voice test with a reported outcome (done, failed, timeout, no focus, busy). They also add a dimension-only `InCarGeometry` line to `dumpsys activity` for F13. v3.7 has none of these.

## Test-environment note

Several host harnesses assume a non-root user and a clean JVM stderr. Run as root, or with an injected `JAVA_TOOL_OPTIONS` or `_JAVA_OPTIONS` banner (unset both), they fail spuriously (`test_root_task_session_server`, `test_navigation_lifecycle`). `test_campaign` native-worker interruption also depends on process-group signalling that some sandboxes do not provide. CI runs as a normal user.
