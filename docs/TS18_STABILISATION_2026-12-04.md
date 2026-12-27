# TS18 stabilisation — initial corrective stack

This dated record preserves intermediate revisions. Use the [current Auxio pin](../scripts/ci/paired-auxio-source.txt) and the exact signed TESTING metadata for any new qualification. Earlier hardware observations apply only to their recorded revisions.

Baseline: PR #58 `21592804be63aaa7b24927db20f8e3ad33fd5cfb`, descendant of physically tested PR #57 `e60f3b0`. Keep prior signed testing assets unchanged. Companion tested revisions: Auxio #290 `08c78a7`; Maps #86 `2c861a8`. No N3, OEM, SystemUI, radio or native renderer changes.

## First implementation slice (WP1 / WP2 discovery)

- API29 Activity.performUserLeaving invokes onUserInteraction even without physical input. Six captured boots show the preparation START preceding home.first_input by 39–98 ms. Five completed boots do not establish untouched automatic Maps startup. Replace the generic callback with non-consuming touch/key/generic-motion dispatch observations and explicit drawer/settings/picker/cancel actions.
- Internal preparation entries use NEW_TASK | NO_USER_ACTION; automatic Maps cold launch uses the same combination, while manual launch retains NEW_TASK. This is supplementary to fixing the launcher callback interpretation.
- Preserve a genuine yield during a staging-owned HOME pause/resume. Retain the existing single staging owner, focus/readback checks, bounded mask and per-boot journal.
- Drain pending navigation reconciliation after initial discovery even if no task exists. No additional launch retry.
- Tests include source-contract guards. Actual API29 callback and physical TS18 verification remain required.

## Owner-specific presentation lease

The staging transaction owns a unique object lease. Only that owner releases it; release invalidates a prior managed presentation before reconciling an authorised goal even without a task. Internal onStart during the lease cannot reset a genuine operator yield. Host controller harness covers wrong-owner release, absent-task continuation, real yield preservation and guarded restoration of a parked warm map. The discovery harness also delivers affirmative consent while the initial absence observation is in flight. API29 and device testing remain outstanding.

## Uncertain preparation receipt

An accepted/uncertain service-only Music launch is observed under its original deadline rather than immediately treated as failed. Keep the fresh HOME/token check, no replay and the existing expiry/cancellation cleanup. Radio behaviour is unchanged. Added a production transaction harness case for uncertain receipt with Music already ready at HOME; after-deadline readiness classification remains separate.

## Durable legitimate Maps screen hold (WP2)

Retain the exact held task when the guarded helper observes a legitimate Maps non-map Activity. Duplicate peer snapshots and repeated HOME layout/visibility callbacks no longer trigger task reconciliation. A real HOME return, changed map lifecycle/task observation, explicit request or configuration change rechecks the task. The controller harness measures total status/resume/verify calls over 40 identical events rather than merely counting launches. Physical qualification remains NOT_RUN.

## Independent consent acquisition (WP2)

The live provider retains its two-second deadline. A failed or timed-out provider phase can now hand off to a separate single-worker cold consent phase with at most 1.5 seconds and the original 45-second window. No queued root work; late results cannot win a newer request. An authenticated peer invalidation prevents a raced cold receipt from authorising launch. Prior affirmative consent is retained only as diagnostic history; new launch authority fails closed until a current receipt is accepted. Distinct consentKnown/providerAvailable fields prevent a cold preference read qualifying a renderer. The host harness covers a blocked provider with successful independent cold consent. Final-head CI and physical qualification outstanding.

## Fresh Maps presentation evidence (WP3A)

Consume peer process ID, Activity instance, elapsed sample time and optional presentation-generation fields already present in V1. A mutation requires a peer observation sampled no earlier than verified task geometry; a known size-changing transition cannot reuse the same extended peer generation from the same host. A recreated host may use a new generation. The first pre-mutation fence is retained through bounded recovery. Older V1 peers are supported by fresh structural evidence; actual pixels and touch remain separate physical gates. Added actual Snapshot and controller harness assertions. Native renderer and manifest are unchanged.

Auxio #290 reconciled with dev through `0a12caaa27c69bc072186fc47b3254f1959eb5cb` (only upstream monitor metadata changed); paired source pinned to that head. Prior APK provenance remains historical.

## Lifecycle/consent hardening and read-only recovery

Authenticated peer invalidations immediately revoke new cold-launch consent, without conflating it with the last live provider observation. An in-flight receipt raced by the invalidation must be refreshed. Duplicate preference changes do not reset task discovery. A provider-loss or current-host/map-return edge permits read-only reconsideration of a held own-screen task. Renderer-only timeout first rechecks existing geometry rather than re-presenting it. Scheduled media refresh is no longer mislabelled HOME_RESUME, and a genuine HOME lifecycle edge or wake is required to clear the coordinator yield. Updated stale active N3 roadmap language. Actual TS18 acceptance remains NOT_RUN.

## Media admission and transport evidence (WP4)

Browser attempt IDs, actual caller UID/PID, resolved component, callback failure versus synchronous exception, and session-token outcomes are logged without extra binds. Auxio #290 adds service/prepare admission and root-result evidence at `38427d29f793134a4db2cfb0579d9ba57f9dade4`; that revision provided the initial integration baseline. Local transport operation IDs distinguish dispatch and result for overlapping commands. These are diagnostic identities, not a new cross-UID acknowledgement protocol or proof of audible playback. Preserve existing one-send/one-observed-commit semantics and no replay. Navigation panel avoids unchanged status/description/visibility writes. CI and physical qualification remain separate.

## Explicit operator and HOME authority

Separate duplicate HOME visibility from explicit CATEGORY_HOME delivery and actual stop/return, preserving internal N2 and media handoffs. Real input, accessibility-dispatched media actions and BACK yield automatic work; a still-passive staging transaction is cancelled, whereas a joined explicit transaction retains its original deadline. A staging-owned HOME pause remains internal even if release precedes resume. Tests distinguish duplicate visibility from explicit HOME rearm.

## Late source readiness after alternate admission

The alternate preparation owns a fresh readiness generation even if the browser ledger had already failed. Retain its original Activity/transport deadline and first failure boundary. A late current-session observation may update passive readiness but must not dispatch or replay Play; a stale browser callback cannot complete the alternate generation. Added JVM policy and real coordinator-harness coverage. The paired source pin now includes Auxio's cold/warm retired-intent regression and explicitly limited v3.5.0 provenance (`367006d14254419875afa5073c03b430b00a50b5`).

## Repository-derived physical validation v3.7.0

The owner-provided v3.6.0/v3.6.1 captures are retained unchanged. The exact v3.6.1 generator source was not recoverable in this session; v3.7.0 is explicitly derived from the maintained repository collector, not claimed to be a byte-for-byte extension of that richer external generator. It keeps three bounded boot slots, uses a separate Download root, defers heavyweight producers for boot 2's first 90 seconds, and adds an optional bounded, registered input/window incident child for an actual reproduced shade-dependent failure. Pending APK pins are never substituted with historical artefacts. No physical pass implied. See the module START-HERE and TEST-MATRIX.

## Independent review corrective pass

Generic HOME input yields new Maps acquisition but does not cancel an existing preparation before the ensuing same-source click can join it. A joined transaction uses explicit ownership rather than callback count. Explicit departure, incompatible source, dismissal and screen-off remain cancellation boundaries. No deadline extension. Browser diagnostic tests assert ordered semantic receipts and common attempt ID. Auxio companion now rejects missing/overlong/restored preparation deadlines and always finishes on service refusal. CI and physical qualification outstanding.

## Bounded consent and renderer observation

Automatic consent expires after eight seconds or acquisition-window end; duplicate visibility callbacks cannot renew the window. The root shell receives the exact receipt expiry and checks it before claim and Activity dispatch. Revocation after the last shell check is still an unavoidable bounded race; keep the launch journal and never replay an accepted/uncertain command. Renderer waits retain the verified task until its original operation deadline with at most three additional peer refreshes, not repeated task mutations. A changed target invalidates the old observation. Internal HOME-stop lease evidence survives release-before-return. Mask geometry/status writes are deduplicated and removal uncertainty is logged, with the window hidden and new admission disabled. Final-head automated and physical gates remain outstanding.

## Collector provenance and incident capture refinements

The collector exports its build provenance, separate per-dump monotonic timestamps and payload-cap metadata independent of producer exit status. Focused input follow-up keeps the initial 90-second observation, then captures current APK/module identities in the same registered child (145-second outer bound). Current Android user must be successfully established; no guessed user zero. The prior externally generated v3.6.1 source was not found in the inspected file scope. Native/input defect qualification is still physical.

## API29 overlay qualification contract

Validate at `61a89f4` passed source, build, lint and unit tests but failed an obsolete pixel assertion that required the foreign Activity's status-bar background to remain black. The production mask has deliberately been bounded to HOME's actual safe area since b708a1a5; it must not paint or intercept OEM system bars. Preserve the full in-area 12-frame opacity checks, qualify actual attached View geometry, save each frame before checking it, and require a bright visible fixture after mask removal as a negative control. This is an instrumentation-only correction, not a SystemUI or production-mask change. The original failed artefact contains before-launch.png only; the failed frame was not saved. Physical SystemUI clock/input acceptance still requires the device. Final-head CI required.

## Not yet complete

command acknowledgement, diagnostics and final paired artefacts remain open. Cold bind cause, native black-map cause and transient input interception remain evidence-gated. Do not treat this first slice as a stable candidate. No claim of audible or physical acceptance.
