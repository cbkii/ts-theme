package com.cbkii.ts18launcher;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.location.Location;
import android.os.SystemClock;
import android.util.Log;

/** Coordinates launcher-owned geometry with one authoritative external navigation task. */
final class NavigationWindowController {
    private static final String TAG = "TS18Nav";

    private enum State { IDLE, ACQUIRING, PRESENTING, WINDOWED, SUSPENDING, SUSPENDED, FULLSCREEN_HANDOFF, FAILED, DESTROYED }

    private final Activity activity;
    private final NativeNavigationPanel panel;
    private final NavigationWindowUiState uiState = new NavigationWindowUiState();
    private final NavigationOverlayGate overlayGate = new NavigationOverlayGate();
    private NavigationSurfaceBackend backend;
    private String backendMode = "";
    private State state = State.IDLE;
    private boolean needsValidation = true;
    private boolean needsPresentation = true;
    private boolean pendingReconcile;
    private boolean pendingDeparture;
    private boolean departureExternalOnly;
    private String departurePackage = "";
    private int departureTaskId = -1;
    private int focusGeneration;
    private String pendingSuspendReason = "";
    private boolean fullscreenRequested;
    private boolean fullscreenGoal;
    private boolean retryRequested;
    private boolean observationOnly;
    // A legitimate peer Activity is not a failed map presentation. Hold this exact
    // managed task until a real authority or map-lifecycle edge warrants rechecking.
    private int heldUserActivityTask = -1;
    private String repairedObservation = "";
    private boolean homeStopped = true;
    private boolean internalHomeStop;
    private boolean normalBootstrapInFlight;
    private Runnable operationTimeout;
    private long taskMaintenanceDeadline;
    private static final long TASK_MAINTENANCE_MS = 12000L;
    private int externalLaunchGeneration;
    private String testingProfile = "";
    private Location pendingFullscreenLocation;
    private int authorityGeneration;
    private int nextTransactionId;
    private int activeOperationId;
    private final NavigationRecoveryPolicy recovery = new NavigationRecoveryPolicy();
    private Runnable recoveryCallback;
    private String lastHelperCode = "";
    private int failureGeneration = -1;
    private String failurePackage = "";
    private String failureMode = "";
    private String failureDetail = "";
    private boolean waitingForHomeFocus;
    private boolean consentRefreshUsed;
    private long refusedConsentExpiry = -1L;
    private String configuredPackage = "";
    private String configuredMode = "";
    private String activePackage = "";
    private int activeTaskId = -1;
    private NavigationWindowBounds bounds;
    private NavigationWindowBounds appliedBounds;
    private java.util.function.Consumer<Boolean> pendingPresentationCallback;
    private Runnable explicitNavigation = () -> { };
    void setExplicitNavigationListener(Runnable listener) { explicitNavigation = listener; }

    private boolean startupPresentationDeferred;
    // Separate owner-specific media lease from the legacy renderer-only deferral.
    private Object startupPresentationLease;
    private final CompactStartupClient compactStartup;
    private CompactStartupClient.Snapshot compactSnapshot = CompactStartupClient.Snapshot.unknown();
    private boolean compactResolved;
    private boolean reportedStartupReady;
    // A queued user request and the one dispatch consuming it have separate identities.
    private int nextExplicitRequest;
    private int pendingExplicitRequest;
    private int manualOperationId;
    private long explicitRequestDeadline;
    private boolean automaticColdYielded;
    private int yieldedOperationId;
    private enum Presentation { COMPACT_HOME, FULLSCREEN_MAPS, BACKGROUND_FULLSCREEN }
    private Presentation desiredPresentation = Presentation.COMPACT_HOME;
    private static final java.util.concurrent.atomic.AtomicLong NEXT_PRESENTATION = new java.util.concurrent.atomic.AtomicLong();
    private long presentationEpoch = NEXT_PRESENTATION.incrementAndGet();
    private long operationPresentationEpoch;
    private boolean startupDiscoveryPerformed;
    private boolean startupConsentObserved;
    private int pendingHomeReturn;
    private long pendingHomeReturnUntil;
    private NavigationHelperResult pendingPeerResult;
    private Runnable peerCheck;
    private NavigationWindowBounds pendingPeerBounds;
    private long pendingPeerEpoch;
    private CompactStartupClient.Snapshot beforePeerMutation;
    private NavigationWindowBounds peerMutationTarget;
    private long peerMutationEpoch;
    private long peerSampleNotBefore = -1L;
    private boolean peerMutationResized;
    private boolean lastTaskFullscreen;

    private void desire(Presentation presentation) {
        pendingHomeReturn = 0;
        desiredPresentation = presentation;
        cancelPeerWait();
        clearPeerMutation();
        presentationEpoch = NEXT_PRESENTATION.incrementAndGet();
        if (backend != null) backend.setPresentationEpoch(presentationEpoch);
    }

    void finishLoaderPresentation() {
        // The loader owns no task/presentation authority. Explicit user departure is
        // handled by cancelAutomaticColdStart; a visual deadline cannot revoke consent.
        updateColdPolicy();
    }

    void cancelAutomaticColdStart() { cancelAutomaticColdStart("unspecified"); }

    /**
     * Genuine input or departure blocks NEW automatic cold acquisition until a new HOME admission
     * or an explicit request. Deliberately not narrowed to "navigation-relevant" input: N2 cold
     * admission dispatches windowingMode 1 before the bridge compacts the task (nav-window.sh), so
     * an unrequested launch after the driver starts using HOME would briefly cover it.
     */
    void cancelAutomaticColdStart(String cause) {
        if (state == State.DESTROYED) return;
        if (!automaticColdYielded) traceColdYield(cause);
        automaticColdYielded = true;
        // HOME input yields an unfinished automatic launch, not the healthy map already shown.
        // Keep its task, presentation and readiness while blocking any new automatic cold start.
        if (state == State.WINDOWED && activeOperationId == 0 && !normalBootstrapInFlight) {
            cancelRecovery();
            updateColdPolicy();
            return;
        }
        // The task is already resumed into its compact bounds; only Maps' own renderer evidence
        // is outstanding. Observing that evidence takes no focus, so HOME input must not discard
        // it (TS18 capture 2026-11-14: a visible map stayed unverified for 25 s after one tap).
        if (activeOperationId == 0 && pendingPeerResult != null && pendingPeerEpoch == presentationEpoch) {
            normalBootstrapInFlight = false;
            cancelRecovery();
            updateColdPolicy();
            return;
        }
        // Once input cancels setup observation, there is no timer left to change
        // the panel. Keep its compact Retry action and the accepted task identity.
        if (observationOnly && "BOOTSTRAP_PENDING".equals(lastHelperCode)
                && desiredPresentation == Presentation.COMPACT_HOME && !fullscreenGoal
                && uiState.canPresentNavigation() && !isFailureLatched())
            panel.showStarting("Maps", "Map start paused · Tap to resume");
        desire(Presentation.BACKGROUND_FULLSCREEN);
        cancelRecovery();
        // Input supersedes the compact request. An admitted worker still owns
        // its result, but no later operation may reuse this manual launch budget.
        if (!fullscreenGoal && pendingExplicitRequest != 0) clearExplicitAdmission();
        if (activeOperationId == 0) {
            // A renderer wait has no remaining task mutation to own the foreground lane.
            normalBootstrapInFlight = false;
            pendingReconcile = false;
            needsValidation = true; needsPresentation = true;
            state = State.SUSPENDED;
            // reconcile() is parked behind the background goal until a new HOME admission, so
            // the panel must state the blocker now rather than keep an earlier waiting message.
            // Same preconditions as reconcile()'s automatic-blocker branch only: never replace
            // N0/fullscreen-only, failure, observation or startup-unavailable panels.
            if (activeTaskId <= 0 && pendingExplicitRequest == 0 && uiState.canPresentNavigation()
                    && !isFailureLatched() && !observationOnly && !fullscreenGoal
                    && !(compactSnapshot.acquisitionEnded && !compactResolved)
                    && NavigationProvider.ORGANIC_MAPS_INCAR.equals(configuredPackage)
                    && HomeNavigationSurfacePolicy.NATIVE_WINDOW.equals(configuredMode)
                    && !"N0".equals(TestingProfiles.navigation(activity)))
                panel.showStarting(label(configuredPackage), automaticBlockerStatus());
        }
        if (activeOperationId != 0 && manualOperationId != activeOperationId) {
            // Keep the bounded transaction owned until its result/deadline. Destroying an
            // executor cannot prove every privileged child has stopped. Its accepted/uncertain
            // claim remains intact; late completion cannot trigger presentation or recovery.
            yieldedOperationId = activeOperationId;
            pendingReconcile = false;
            needsValidation = true; needsPresentation = true;
        }
        updateColdPolicy();
    }

    private void updateColdPolicy() {
        if (backend == null) return;
        String policy = explicitRequestActive() ? "manual"
                : !NavigationProvider.ORGANIC_MAPS_INCAR.equals(selectedPackage()) ? "manual"
                : !automaticColdYielded && CompactStartupClient.automaticAllowed(activity)
                        && compactSnapshot.allowsAutomatic(SystemClock.elapsedRealtime())
                    ? "automatic" : "deny";
        backend.setColdLaunchPolicy(policy, compactSnapshot.automaticExpiry());
    }

    /** The actual reason no automatic cold acquisition is being made (no task exists yet). */
    private String automaticBlockerStatus() {
        if (compactResolved && !compactSnapshot.enabled) return "Maps automatic startup disabled";
        // Consent arriving later cannot lift this; only HOME or the panel's own action re-arms it.
        if (automaticColdYielded) return "Map start paused after input · Tap to show";
        if (!compactResolved) return "Waiting for Maps startup preference";
        if (!compactSnapshot.allowsAutomatic(SystemClock.elapsedRealtime())) return "Maps startup permission expired · Retry";
        return "Waiting for HOME admission";
    }

    /** One record per yield edge: what input caused it and what it could still affect. */
    private void traceColdYield(String cause) {
        MediaEventTrace.record("navigation", "automatic-cold-yield", "cause=" + cause
                + " state=" + state + " task=" + activeTaskId + " operation=" + activeOperationId
                + " bootstrap=" + normalBootstrapInFlight + " consent="
                + (compactSnapshot.consentKnown ? (compactSnapshot.enabled ? "ON" : "OFF") : "UNKNOWN")
                + " affectsColdStart=" + (activeTaskId <= 0 || normalBootstrapInFlight));
    }

    private void clearAutomaticColdYield(String cause) {
        if (automaticColdYielded) MediaEventTrace.record("navigation", "automatic-cold-rearm", "cause=" + cause);
        automaticColdYielded = false;
    }

    /** Order automatic staging only; the controller retains the sole Maps task/launch authority. */
    boolean acquireStartupPresentationLease(Object owner) {
        if (owner == null || state == State.DESTROYED || startupPresentationLease != null)
            return false;
        startupPresentationLease = owner;
        MediaEventTrace.record("navigation", "presentation-lease-acquired");
        return true;
    }

    void releaseStartupPresentationLease(Object owner, boolean changedTaskPresentation) {
        if (owner == null || startupPresentationLease != owner) return;
        // Mark the prior map observation stale before reopening the presentation lane.
        if (changedTaskPresentation && hasManagedNativeTask()) {
            needsValidation = true; needsPresentation = true;
            if (state == State.WINDOWED) state = State.SUSPENDED;
        }
        startupPresentationLease = null;
        MediaEventTrace.record("navigation", "presentation-lease-released");
        // A genuine input yield prevents a NEW cold launch, not guarded restoration
        // of a previously healthy managed map parked for an explicit media command.
        // reconcile still honours the current desired presentation and foreground checks.
        boolean restoreManaged = changedTaskPresentation && hasManagedNativeTask()
                && desiredPresentation == Presentation.COMPACT_HOME;
        if (state != State.DESTROYED && uiState.canPresentNavigation()
                && (!automaticColdYielded || restoreManaged))
            reconcile(false);
    }

    void deferAutomaticStartupPresentation(boolean defer) {
        if (startupPresentationDeferred == defer || state == State.DESTROYED) return;
        startupPresentationDeferred = defer;
        if (!defer && uiState.canPresentNavigation() && !automaticColdYielded) reconcile(false);
    }

    private java.util.function.BiConsumer<Boolean, String> startupListener;

    void setStartupListener(java.util.function.BiConsumer<Boolean, String> listener) {
        startupListener = listener;
    }

    boolean startupNavigationReady() {
        return state == State.WINDOWED && !needsValidation && !needsPresentation
                && (!NavigationProvider.ORGANIC_MAPS_INCAR.equals(activePackage)
                    || peerSurfaceMatches(activeTaskId, appliedBounds));
    }

    private void reportStartupReadiness(String boundary) {
        boolean ready = startupNavigationReady();
        if (ready != reportedStartupReady) {
            reportedStartupReady = ready;
            if (startupListener != null) startupListener.accept(ready, ready ? "" : boundary);
        }
    }

    int startupTaskId() { return activeTaskId; }

    boolean startupNavigationBusy() { return activeOperationId != 0 || normalBootstrapInFlight; }

    /** The existing controller owns the only Maps launch claim and all task/window verification. */
    void reconcileStartupEvidence() {
        if (state != State.DESTROYED) compactStartup.refresh();
    }
    void watchStartupEvidence() {
        if (state == State.DESTROYED) return;
        if (uiState.canPresentNavigation()) compactStartup.watch();
        else compactStartup.refresh();
    }

    void reconcileStartup() {
        reconcileStartupEvidence();
        if (uiState.canPresentNavigation()) reconcile(false);
    }

    /** Re-arm a pre-dispatch refusal only on an actual eligible HOME focus event. */
    void onHomeFocusAvailable() {
        if (state == State.DESTROYED || !activity.hasWindowFocus()
                || !uiState.canPresentNavigation() || automaticColdYielded) return;
        if (waitingForHomeFocus && CompactStartupClient.automaticAllowed(activity)) {
            waitingForHomeFocus = false;
            cancelRecovery();
            clearFailureLatch(); observationOnly = false;
            reconcile(false);
        }
        reconcileStartupEvidence();
    }

    NavigationWindowController(Activity activity, NativeNavigationPanel panel) {
        this.activity = activity; this.panel = panel;
        compactStartup = new CompactStartupClient(activity, snapshot -> {
            boolean changedHost = compactSnapshot.providerAvailable && snapshot.providerAvailable
                    && compactSnapshot.pid > 0 && snapshot.pid > 0
                    && (compactSnapshot.pid != snapshot.pid
                        || compactSnapshot.activityInstance != snapshot.activityInstance);
            boolean lostRenderer = compactSnapshot.rendererReady && (!snapshot.providerAvailable
                    || !snapshot.rendererReady || snapshot.task != activeTaskId || changedHost
                    || (appliedBounds != null && !snapshot.surfaceMatches(
                        appliedBounds.right - appliedBounds.left, appliedBounds.bottom - appliedBounds.top)));
            boolean changed = compactSnapshot.consentKnown != snapshot.consentKnown
                    || compactSnapshot.providerAvailable != snapshot.providerAvailable
                    || compactSnapshot.enabled != snapshot.enabled
                    || compactSnapshot.rendererReady != snapshot.rendererReady || compactSnapshot.task != snapshot.task
                    || compactSnapshot.acquisitionEnded != snapshot.acquisitionEnded;
            if (heldUserActivityTask > 0
                    && ((compactSnapshot.providerAvailable && !snapshot.providerAvailable)
                        || (snapshot.providerAvailable && ((snapshot.task > 0 && snapshot.task != heldUserActivityTask)
                            || (snapshot.rendererReady && (!compactSnapshot.rendererReady || changedHost)))))) {
                heldUserActivityTask = -1;
                // A meaningful edge warrants read-only task/top-Activity discovery,
                // not an immediate task resize or focus mutation.
                observationOnly = true;
                needsPresentation = false;
            }
            boolean rendererArrived = snapshot.providerAvailable && snapshot.rendererReady
                    && snapshot.task > 0 && snapshot.task == activeTaskId
                    && (!compactSnapshot.rendererReady || compactSnapshot.task != snapshot.task || changedHost);
            boolean discoveryChanged = compactSnapshot.task != snapshot.task
                    || compactSnapshot.providerAvailable != snapshot.providerAvailable;
            compactSnapshot = snapshot;
            compactResolved = snapshot.consentKnown;
            if (!startupConsentObserved && snapshot.consentKnown && snapshot.enabled) {
                startupConsentObserved = true;
                if (activeTaskId <= 0 && activeOperationId == 0) recovery.reset();
            }
            if (discoveryChanged) startupDiscoveryPerformed = false;
            // A fresh authenticated ON sample can have the same value as an expired one.
            if (refusedConsentExpiry >= 0L && snapshot.automaticExpiry() > refusedConsentExpiry
                    && snapshot.allowsAutomatic(SystemClock.elapsedRealtime())) {
                refusedConsentExpiry = -1L;
                clearFailureLatch();
            }
            if (changed) clearFailureLatch();
            updateColdPolicy();
            if (pendingPeerResult != null && pendingPeerEpoch == presentationEpoch
                    && peerSurfaceMatches(pendingPeerResult.taskId, pendingPeerBounds)) {
                NavigationHelperResult verified = pendingPeerResult;
                NavigationWindowBounds target = pendingPeerBounds;
                cancelPeerWait();
                markWindowed(verified, activePackage, target);
                // A new Activity supplied the fresh frame for this exact task and resize.
                // The previous host disappearing cannot revoke the new observation.
                if (state == State.WINDOWED && target.equals(appliedBounds)) return;
            }
            reportStartupReadiness("renderer-or-task-evidence-lost");
            if (state == State.WINDOWED && lostRenderer) {
                needsValidation = true; needsPresentation = true;
                // Pause/resize or an unknown observation is not evidence of task death.
                reportStartupReadiness("renderer-or-task-evidence-lost");
                if (uiState.canPresentNavigation()) {
                    scheduleRecovery(activePackage, "PRESENTATION_UNCONFIRMED");
                    // Lost renderer evidence is not lost task geometry or focus. First re-read
                    // the existing task; only a verified mismatch may authorise a repair.
                    needsPresentation = false;
                }
            }
            // A matching peer can finish startup between observations. Bring the
            // scheduled read forward, including when our own N2 entry covers HOME.
            // Status, task geometry and renderer freshness still decide readiness.
            boolean wakeBootstrap = rendererArrived && observationOnly && recoveryCallback != null
                    && "BOOTSTRAP_PENDING".equals(lastHelperCode) && !fullscreenGoal
                    && desiredPresentation == Presentation.COMPACT_HOME && !automaticColdYielded
                    && startupPresentationLease == null && !startupPresentationDeferred
                    && (uiState.canPresentNavigation() || normalBootstrapInFlight);
            if (wakeBootstrap) cancelRecovery();
            if (state != State.DESTROYED && state != State.WINDOWED && (uiState.canPresentNavigation() || wakeBootstrap))
                reconcile(false);
        });
        panel.setBoundsListener(this::onBoundsChanged);
        compactStartup.setHomeReturnCallback(this::returnHomeFromMaps);
        panel.setAction("Restore map here", this::retry);
        panel.setRecoveryActions(this::retry, () -> openFullscreen(null));
    }

    void onHomeVisible() { onHomeVisible(false); }

    void onHomeVisible(boolean explicitHome) {
        if (state == State.DESTROYED) return;
        boolean newHome = startupPresentationLease == null && !normalBootstrapInFlight
                && (explicitHome || homeStopped && !internalHomeStop);
        boolean overlayReturn = !homeStopped && !uiState.canPresentNavigation()
                && !overlayGate.isPending() && startupPresentationLease == null;
        // Repeated layout/visibility callbacks are not new HOME admissions. A real
        // stop/start or overlay exit can recheck the held task, as can explicit Retry.
        if (heldUserActivityTask > 0 && !newHome && !homeStopped && uiState.canPresentNavigation()
                && configuredPackage.equals(selectedPackage())
                && configuredMode.equals(HomeNavigationSurfacePolicy.mode(activity))
                && testingProfile.equals(TestingProfiles.navigation(activity) + "/" + TestingProfiles.transition(activity)))
            return;
        if (newHome || overlayReturn) heldUserActivityTask = -1;
        // onStart can run during a masked source handoff. That lifecycle edge is
        // not authority to undo an actual operator yield or supersede an explicit goal.
        if (newHome || overlayReturn) {
            if (desiredPresentation != Presentation.COMPACT_HOME) desire(Presentation.COMPACT_HOME);
            fullscreenGoal = false; fullscreenRequested = false; pendingFullscreenLocation = null;
            if (newHome) {
                boolean yieldedIdle = automaticColdYielded && state == State.SUSPENDED
                        && recoveryCallback == null && pendingExplicitRequest == 0;
                clearAutomaticColdYield(explicitHome ? "explicit-home" : "home-return");
                startupDiscoveryPerformed = false;
                consentRefreshUsed = false; refusedConsentExpiry = -1L;
                // singleTask HOME need not stop/start the Activity. A completed
                // failure or cancelled wait can be old. Keep any live work bounded.
                if (explicitHome && activeOperationId == 0 && (state == State.FAILED || yieldedIdle)) {
                    cancelRecovery();
                    recovery.reset(); clearFailureLatch(); repairedObservation = "";
                    needsValidation = true; needsPresentation = true;
                }
            }
            if (waitingForHomeFocus) { waitingForHomeFocus = false; clearFailureLatch(); }
            pendingHomeReturn = 0;
        }
        updateColdPolicy();
        if (overlayGate.isPending()) { uiState.onHomeVisibleWithOverlay(); overlayGate.onVisible(); return; }
        overlayGate.onVisible();
        uiState.onHomeVisible();
        if (homeStopped && !fullscreenGoal && !normalBootstrapInFlight) { recovery.reset(); clearFailureLatch(); observationOnly = false; repairedObservation = ""; }
        homeStopped = false; internalHomeStop = false;
        String profile = TestingProfiles.navigation(activity) + "/" + TestingProfiles.transition(activity);
        if (!profile.equals(testingProfile)) {
            testingProfile = profile; pendingHomeReturn = 0; cancelActiveOperation(); beginReacquisitionGeneration();
        }
        pendingSuspendReason = "";
        focusGeneration++; pendingDeparture = false;
        if (state == State.FULLSCREEN_HANDOFF) { state = State.IDLE; needsValidation = true; }
        NavigationWindowBounds measured = panel.currentBounds(); if (measured != null) bounds = measured;
        compactStartup.watch(newHome);
        reconcile(false);
    }

    void onHomeStopped() {
        if (state == State.DESTROYED) return;
        focusGeneration++; // onStop supersedes the pending focus-only departure.
        pendingSuspendReason = ""; // A hidden drawer must not park a task by focusing HOME.
        // A touch can yield an admitted N2 launch before Recents covers HOME. That stop
        // is no longer owned by Maps. Keep the worker and its launch claim, but allow
        // guarded departure on a late success and warm reuse on the next real HOME.
        // An explicit Retry still owns its bootstrap across Splash and a masked source
        // handoff remains internal.
        if (normalBootstrapInFlight && startupPresentationLease == null && automaticColdYielded
                && desiredPresentation == Presentation.BACKGROUND_FULLSCREEN && !retryRequested)
            normalBootstrapInFlight = false;
        homeStopped = true; internalHomeStop = startupPresentationLease != null || normalBootstrapInFlight;
        externalLaunchGeneration++;
        // A verified resize can still be waiting on a renderer frame. Once another
        // app covers HOME the task may be stopped, so that frame cannot restore it.
        // Retain the exact task for guarded warm resume, never replay a cold launch.
        if (!internalHomeStop && pendingPeerResult != null) {
            cancelPeerWait();
            clearPeerMutation();
        }
        // Nothing outstanding needs Maps' evidence while HOME is hidden; its own notifications
        // still arrive. onHomeVisible's watch() resumes polling (TS18 capture: ~25 reads while
        // another app was in front).
        if (!normalBootstrapInFlight && pendingPeerResult == null)
            compactStartup.suspendPolling();
        if (overlayGate.isPending()) MediaEventTrace.record("external-launch", "cancelled-home-stopped");
        if (!normalBootstrapInFlight) cancelRecovery();
        uiState.onHomeStopped(); overlayGate.onStopped(); needsValidation = true; needsPresentation = true;
        if (activeOperationId != 0) Log.i(TAG, "HOME stopped during bounded transaction; transaction retained id=" + activeOperationId);
        else Log.i(TAG, "HOME stopped; task authority retained without relaunch");
        if (state != State.FULLSCREEN_HANDOFF && !fullscreenGoal && !normalBootstrapInFlight && !internalHomeStop) { recovery.reset(); requestDeparture(false); }
    }

    /** Focus loss can be our healthy native map, or a direct SystemUI/Recents handoff. */
    void onHomeFocusLost() {
        reconcileStartupEvidence();
        final int generation = ++focusGeneration;
        activity.getWindow().getDecorView().postDelayed(() -> {
            if (state == State.DESTROYED || homeStopped || generation != focusGeneration
                    || activity.hasWindowFocus() || state == State.FULLSCREEN_HANDOFF) return;
            requestDeparture(true);
        }, 300L);
    }

    private void requestDeparture(boolean externalOnly) {
        if (state == State.DESTROYED || normalBootstrapInFlight || !hasManagedNativeTask() || TestingProfiles.retainCompact(activity)) return;
        // onStop has stronger lifecycle evidence than a focus-only check.
        boolean sameRequest = pendingDeparture && activePackage.equals(departurePackage)
                && activeTaskId == departureTaskId;
        departureExternalOnly = sameRequest ? departureExternalOnly && externalOnly : externalOnly;
        departurePackage = activePackage;
        departureTaskId = activeTaskId;
        pendingDeparture = true;
        drainPendingWork();
    }

    private void restoreBackgroundFullscreen() {
        final String pkg = departurePackage;
        final int task = departureTaskId;
        final boolean externalOnly = departureExternalOnly;
        pendingDeparture = false;
        // A timed-out operation destroys the backend but retains the task hint. Its
        // outcome is unknown. Drop queued maintenance instead of replaying or crashing.
        if (backend == null || !hasManagedNativeTask() || !pkg.equals(activePackage) || task != activeTaskId) {
            Log.i(TAG, "Discarded HOME departure after task authority changed");
            drainPendingWork();
            return;
        }
        int operation = beginOperation(SystemClock.elapsedRealtime() + TASK_MAINTENANCE_MS);
        if (operation == 0) { pendingDeparture = true; return; }
        backend.backgroundFullscreen(pkg, task, activity.getPackageName(), activity.getTaskId(),
                externalOnly, result -> {
            if (!finishOperation(operation, result, pkg)) return;
            if (acceptIdentity(result, pkg, task) && result.windowingMode == 1) {
                needsValidation = true; needsPresentation = true; state = State.SUSPENDED;
                Log.i(TAG, "HOME departure fullscreen task=" + task + " toTop=false");
            } else if (!"FOREGROUND_CHANGED".equals(result.code)) {
                // Preserve task authority on unsupported/uncertain observations. No focus fallback.
                Log.w(TAG, "HOME departure retained task=" + task + " code=" + result.code
                        + " raw=" + result.raw);
            }
            drainPendingWork();
        });
    }

    void onLauncherOverlayOpened() {
        if (state == State.DESTROYED || !uiState.onLauncherOverlayOpened()) return;
        suspendForLauncherSurface("launcher overlay");
    }

    /** Show the drawer first, then park the foreign task; View focus does not prove task z-order. */
    void openLauncherOverlay(Runnable show) {
        if (state == State.DESTROYED || !uiState.onLauncherOverlayOpened()) return;
        desire(Presentation.BACKGROUND_FULLSCREEN);
        overlayGate.cancel(); if (show != null) show.run();
        // This also queues parking behind an admitted operation. Its late result may reveal
        // a task that was not known when the user opened the drawer.
        Log.i(TAG, "launcher overlay visible; guarded navigation parking requested");
        suspendForLauncherSurface("launcher overlay");
    }

    void cancelLauncherOverlay() { overlayGate.cancel(); pendingSuspendReason = ""; }

    /** A user app launch owns focus immediately; map maintenance is never its prerequisite. */
    void launchAfterSuspension(Runnable launch) {
        if (state == State.DESTROYED || launch == null) return;
        desire(Presentation.BACKGROUND_FULLSCREEN);
        clearExplicitAdmission(); cancelRecovery(); overlayGate.cancel();
        normalBootstrapInFlight = false;
        fullscreenGoal = false; fullscreenRequested = false; retryRequested = false;
        pendingReconcile = false; pendingDeparture = false; pendingSuspendReason = "";
        int generation = ++externalLaunchGeneration;
        uiState.onLauncherOverlayOpened();
        recovery.reset(); needsValidation = true; needsPresentation = true;
        state = State.SUSPENDED;
        MediaEventTrace.record("external-launch", "dispatched", "action=" + generation);
        launch.run();
    }

    /** Explicit independent escape route. Never used by automatic map recovery. */
    boolean openNormally(Location location) {
        explicitNavigation.run();
        beginExplicitRequest();
        String pkg = selectedPackage();
        if (pkg.isEmpty() || state == State.DESTROYED) { clearExplicitAdmission(); return false; }
        launchAfterSuspension(() -> openOrdinaryFullscreen(pkg, location, "explicit-normal-open"));
        return true;
    }


    boolean openFullscreen(Location location) {
        explicitNavigation.run();
        beginExplicitRequest();
        if (state == State.DESTROYED) { clearExplicitAdmission(); return false; }
        desire(Presentation.FULLSCREEN_MAPS);
        if ("N0".equals(TestingProfiles.navigation(activity))) return openNormally(location);
        cancelRecovery(); overlayGate.cancel(); externalLaunchGeneration++;
        normalBootstrapInFlight = false;
        heldUserActivityTask = -1;
        fullscreenGoal = true; retryRequested = false; observationOnly = false; repairedObservation = ""; pendingDeparture = false;
        pendingFullscreenLocation = location;
        pendingSuspendReason = ""; String pkg = selectedPackage();
        if (pkg.isEmpty()) { clearExplicitAdmission(); panel.showUnavailable("Choose a Navigation app in Settings", null); return false; }
        if (activeOperationId != 0) { fullscreenRequested = true; pendingFullscreenLocation = location; panel.showStarting(label(pkg), "Finishing the current navigation transaction"); return true; }
        return continueFullscreen();
    }

    private boolean continueFullscreen() {
        if (desiredPresentation != Presentation.FULLSCREEN_MAPS || !fullscreenGoal) {
            fullscreenGoal = false; pendingFullscreenLocation = null;
            clearExplicitAdmission();
            return false;
        }
        if (!explicitRequestActive()) {
            latchFailure(selectedPackage(), configuredMode, "ACTION_TIMEOUT");
            return false;
        }
        recovery.reset(); clearFailureLatch();
        return openFullscreenNow(selectedPackage(), pendingFullscreenLocation);
    }

    void destroy() { pendingHomeReturn = 0; cancelPeerWait(); clearExplicitAdmission(); compactStartup.close(); cancelActiveOperation(); cancelRecovery(); overlayGate.cancel(); finishPresentationCallback(false); authorityGeneration++; activeOperationId = 0; state = State.DESTROYED; destroyBackendInstance(); }

    void whenHomePresented(java.util.function.Consumer<Boolean> callback) {
        if (callback == null) return;
        if (state == State.WINDOWED && !needsPresentation && uiState.canPresentNavigation()) {
            callback.accept(true); return;
        }
        if (state == State.DESTROYED) {
            callback.accept(false); return;
        }
        if (state == State.FAILED) {
            callback.accept(!hasManagedNativeTask()); return;
        }
        finishPresentationCallback(false);
        pendingPresentationCallback = callback;
        activity.getWindow().getDecorView().postDelayed(() -> {
            if (pendingPresentationCallback == callback)
                finishPresentationCallback(!hasManagedNativeTask());
        }, 6000L);
    }

    private void finishPresentationCallback(boolean success) {
        java.util.function.Consumer<Boolean> callback = pendingPresentationCallback;
        pendingPresentationCallback = null;
        if (callback != null) callback.accept(success);
    }

    private void onBoundsChanged(NavigationWindowBounds next) {
        if (state == State.DESTROYED || next.equals(bounds)) return;
        if (pendingPeerResult != null && desiredPresentation == Presentation.COMPACT_HOME)
            desire(Presentation.COMPACT_HOME); // old bounds cannot qualify the new goal
        bounds = next; needsValidation = true; needsPresentation = true;
        if (activeOperationId != 0) pendingReconcile = true; else if (uiState.canPresentNavigation()) reconcile(false);
    }

    private void reconcile(boolean force) {
        if (desiredPresentation != Presentation.COMPACT_HOME && !fullscreenGoal) return;
        if (waitingForHomeFocus && !force) return;
        if (pendingPeerResult != null && pendingPeerEpoch == presentationEpoch) return;
        if ((startupPresentationDeferred || startupPresentationLease != null)
                && !force && !normalBootstrapInFlight) return;
        if ((!uiState.canPresentNavigation() && !normalBootstrapInFlight) || state == State.DESTROYED || bounds == null || recoveryCallback != null) return;
        if (activeOperationId != 0) { pendingReconcile = true; return; }
        String desiredMode = HomeNavigationSurfacePolicy.mode(activity), desiredPackage = selectedPackage();
        if (!desiredMode.equals(configuredMode) || !desiredPackage.equals(configuredPackage)) {
            if (hasManagedNativeTask() && (!HomeNavigationSurfacePolicy.NATIVE_WINDOW.equals(desiredMode) || !desiredPackage.equals(activePackage))) { transitionManagedTask(desiredMode, desiredPackage); return; }
            adoptAuthority(desiredMode, desiredPackage);
        }
        if ("N0".equals(TestingProfiles.navigation(activity))) {
            panel.showFullscreenOnly("N0 · Normal opening", () -> openNormally(null)); return;
        }
        if (isFailureLatched()) { showLatchedFailure(); return; }
        if (heldUserActivityTask > 0 && heldUserActivityTask == activeTaskId && !force && !fullscreenGoal)
            return;
        if (observationOnly) { observeRecovery(); return; }
        if (fullscreenGoal) { openFullscreenNow(selectedPackage(), pendingFullscreenLocation); return; }
        if (HomeNavigationSurfacePolicy.FULLSCREEN.equals(configuredMode)) { state = State.IDLE; panel.showFullscreenOnly(label(configuredPackage), () -> openFullscreen(null)); return; }
        if (!HomeNavigationSurfacePolicy.NATIVE_WINDOW.equals(configuredMode)) { latchFailure(configuredPackage, configuredMode, "Unsupported navigation surface mode"); return; }
        if (configuredPackage.isEmpty()) { latchFailure("", configuredMode, "Choose a Navigation app in Settings"); return; }
        if (isFailureLatched()) { showLatchedFailure(); return; }
        ensureNativeBackend(); if (backend == null) { latchFailure(configuredPackage, configuredMode, "Native backend unavailable"); return; }
        String component = resolveLaunchComponent(configuredPackage); if (component.isEmpty()) { latchFailure(configuredPackage, configuredMode, "No exported launcher Activity"); return; }
        NavigationWindowBounds target = bounds;
        if (activeTaskId > 0) {
            if (!force && !needsValidation && !needsPresentation && State.WINDOWED == state && target.equals(appliedBounds)) { showWindowedStatus(configuredPackage, activeTaskId, target); return; }
            // Known tasks are read-only verified before any repair transaction.
            if (needsPresentation) startResume(configuredPackage, component, target, activeTaskId);
            else startVerify(configuredPackage, component, target, activeTaskId);
        } else {
            if (NavigationProvider.ORGANIC_MAPS_INCAR.equals(configuredPackage) && pendingExplicitRequest == 0
                    && (automaticColdYielded || !compactSnapshot.allowsAutomatic(SystemClock.elapsedRealtime())
                        || !CompactStartupClient.automaticAllowed(activity))) {
                // Admission policy applies to task creation, never to read-only adoption of an
                // existing manually opened task. Unknown cannot dispatch a known-denied launch.
                if (!startupDiscoveryPerformed) {
                    startupDiscoveryPerformed = true;
                    int operation = beginOperation();
                    if (operation == 0) return;
                    backend.status(configuredPackage, 0, result -> {
                        if (!finishOperation(operation, result, configuredPackage)) return;
                        retainObservedTask(result, configuredPackage);
                        if (activeTaskId > 0) reconcile(false);
                        // Consent may have arrived during this read-only discovery. Absence
                        // must not strand a valid pending acquisition until an unrelated event.
                        drainPendingWork();
                    });
                }
                if (!compactResolved && compactSnapshot.acquisitionEnded) {
                    panel.showStartupUnavailable(this::retry);
                    if (startupListener != null) startupListener.accept(false, "CONSENT_ACQUISITION_ENDED");
                    return;
                }
                panel.showStarting(label(configuredPackage), automaticBlockerStatus());
                return;
            }
            startPresent(configuredPackage, component, target, -1);
        }
    }

    private void observeRecovery() {
        ensureNativeBackend();
        final String pkg = selectedPackage();
        int operation = beginOperation(); if (operation == 0) return;
        final int expectedTask = activeTaskId;
        backend.status(pkg, expectedTask, result -> {
            if (!finishOperation(operation, result, pkg)) return;
            retainObservedTask(result, pkg);
            if ("TASK_NOT_FOUND".equals(result.code)) {
                // The helper has corroborated live-task absence, not just a parser miss.
                activeTaskId = -1; observationOnly = false; repairedObservation = "";
                if (normalBootstrapInFlight && !uiState.canPresentNavigation()) {
                    // N2 may cover HOME before its first task is observable. The
                    // continuation can observe that launch, never start a new one.
                    scheduleRecovery(pkg, "TASK_NOT_FOUND");
                    drainPendingWork(); return;
                }
                if (fullscreenGoal) openFullscreenNow(pkg, pendingFullscreenLocation);
                else reconcile(false);
                return;
            }
            if (acceptIdentity(result, pkg, 0) && NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg)
                    && NavigationTaskStage.USER_ACTIVITY.equals(NavigationTaskStage.of(result.component))) {
                holdForUserActivity(pkg, result.taskId); drainPendingWork(); return;
            }
            if (tryResumeHiddenSplash(pkg, expectedTask, result)) return;
            if (!acceptIdentity(result, pkg, 0) || (NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg)
                    && !result.component.endsWith("/app.organicmaps.MwmActivity"))) {
                scheduleRecovery(pkg, result.success ? "BOOTSTRAP_PENDING" : result.code);
                drainPendingWork(); return;
            }
            String observed = result.taskId + "/" + result.component + "/" + result.windowingMode
                    + "/" + result.bounds;
            if (observed.equals(repairedObservation)) {
                if (fullscreenGoal) {
                    latchFailure(pkg, configuredMode, "UNCHANGED_AFTER_REPAIR · choose another testing method");
                    drainPendingWork(); return;
                }
                int verifyOperation = beginOperation(); if (verifyOperation == 0) return;
                NavigationWindowBounds target = bounds;
                backend.verify(pkg, target, result.taskId, verified -> {
                    if (!finishOperation(verifyOperation, verified, pkg)) return;
                    if (deferNonMapActivity(verified, pkg, result.taskId)) {
                        drainPendingWork(); return;
                    }
                    if (acceptWindowedResult(verified, pkg, target, result.taskId) && verified.windowVisible == 0) {
                        // Geometry is intact but the platform reports the stack not visible:
                        // present it again rather than re-declaring a hidden map healthy.
                        observationOnly = false; repairedObservation = ""; needsPresentation = true;
                        Log.i(TAG, "verified geometry but stack not visible; re-presenting task=" + result.taskId);
                        reconcile(false);
                    } else if (acceptWindowedResult(verified, pkg, target, result.taskId))
                        completeCompactPresentation(verified, pkg, target);
                    else scheduleRecovery(pkg, "PRESENTATION_UNCONFIRMED");
                    drainPendingWork();
                });
                return;
            }
            repairedObservation = observed;
            observationOnly = false;
            if (fullscreenGoal) openFullscreenNow(pkg, pendingFullscreenLocation);
            else reconcile(false);
        });
    }

    private boolean tryResumeHiddenSplash(String pkg, int expectedTask, NavigationHelperResult observed) {
        // InCar defers core handoff while Splash is stopped. Waiting for MwmActivity
        // in that state can never restore the map. Observe once before this action.
        if (expectedTask <= 0 || !NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg)
                || !acceptIdentity(observed, pkg, expectedTask) || !"STATUS".equals(observed.code)
                || observed.displayId != 0 || observed.stackId < 0 || observed.windowingMode != 5
                || observed.windowVisible != 0 || !NavigationTaskStage.isSplash(observed.component)
                || bounds == null || !bounds.toString().equals(observed.bounds)
                || !"N2".equals(TestingProfiles.navigation(activity)) || fullscreenGoal
                || desiredPresentation != Presentation.COMPACT_HOME || automaticColdYielded
                || homeStopped || !uiState.canPresentNavigation() || !activity.hasWindowFocus()
                || startupPresentationDeferred || startupPresentationLease != null
                || !CompactStartupClient.automaticAllowed(activity)
                || (!explicitRequestActive() && !compactSnapshot.allowsAutomatic(SystemClock.elapsedRealtime()))
                || !recovery.claimSplashFocus()) return false;
        int operation = beginOperation();
        if (operation == 0) return true;
        consumeExplicitDispatch(operation);
        backend.resumeSplash(pkg, bounds, expectedTask, observed.stackId,
                activity.getPackageName(), activity.getTaskId(), result -> {
            if (!finishOperation(operation, result, pkg)) return;
            Log.i(TAG, "hidden splash continuation task=" + expectedTask + " result=" + result.code);
            // Even a confirmed focus is not map readiness. The next independent
            // status owns task identity, then the ordinary renderer check runs.
            scheduleRecovery(pkg, "BOOTSTRAP_PENDING");
            drainPendingWork();
        });
        return true;
    }

    private void adoptAuthority(String mode, String packageName) {
        boolean packageChanged = !packageName.equals(configuredPackage);
        heldUserActivityTask = -1; clearPeerMutation(); lastTaskFullscreen = false;
        configuredMode = mode; configuredPackage = packageName; authorityGeneration++; recovery.reset(); observationOnly = false; repairedObservation = ""; cancelRecovery(); clearFailureLatch(); needsValidation = true; needsPresentation = true; appliedBounds = null;
        if (packageChanged) { activePackage = packageName; activeTaskId = -1; }
        if (!HomeNavigationSurfacePolicy.NATIVE_WINDOW.equals(mode) && activeTaskId <= 0) { backendMode = ""; destroyBackendInstance(); }
    }

    private void startVerify(String pkg, String component, NavigationWindowBounds target, int taskId) {
        int operation = beginOperation(); if (operation == 0) return; state = State.PRESENTING;
        panel.showStarting(label(pkg), "Verifying task " + taskId + " at HOME bounds");
        backend.verify(pkg, target, taskId, result -> {
            if (!finishOperation(operation, result, pkg)) return; retainObservedTask(result, pkg);
            if (deferUncertainTaskObservation(result, pkg, "verify")) { drainPendingWork(); return; }
            if (deferNonMapActivity(result, pkg, taskId)) { drainPendingWork(); return; }
            if (acceptWindowedResult(result, pkg, target, taskId)) {
                // A verified-geometry stack that the platform reports not visible is not presented.
                if (result.windowVisible == 0) {
                    needsPresentation = true;
                    Log.i(TAG, "verified geometry but stack not visible; resuming task=" + taskId);
                }
                if (needsPresentation) startResume(pkg, component, target, taskId);
                else {
                    completeCompactPresentation(result, pkg, target);
                    drainPendingWork();
                }
                return;
            }
            if ("TASK_NOT_FOUND".equals(result.code)) { activeTaskId = -1; scheduleRecovery(pkg, "TASK_NOT_FOUND"); drainPendingWork(); return; }
            if (result.repairableGeometry()) startPresent(pkg, component, currentTarget(target), taskId);
            else { latchFailure(pkg, configuredMode, result.code); drainPendingWork(); }
        });
    }

    private void startResume(String pkg, String component, NavigationWindowBounds target, int taskId) {
        // The bootstrap exception is load-bearing: the cold transaction's own launch covers HOME
        // transiently, and its bounded continuation (status poll to resume) must proceed. It is
        // not a licence for non-bootstrap work: those paths stay HOME-presentable-gated.
        if (!uiState.canPresentNavigation() && !normalBootstrapInFlight) { needsPresentation = true; drainPendingWork(); return; }
        int operation = beginOperation(); if (operation == 0) return;
        beginPeerMutation(pkg, target, taskId);
        state = State.PRESENTING;
        backend.resume(pkg, target, taskId, activity.getPackageName(), activity.getTaskId(), result -> {
            if (!finishOperation(operation, result, pkg)) return;
            if ("USER_ACTIVITY".equals(result.code)) { holdForUserActivity(pkg, taskId); drainPendingWork(); return; }
            retainObservedTask(result, pkg);
            if ("RESUMED_NATIVE".equals(result.code)
                    && acceptWindowedResult(result, pkg, target, taskId)) {
                notePeerMutationVerified();
                completeCompactPresentation(result, pkg, target);
                drainPendingWork(); return;
            }
            if (deferUncertainTaskObservation(result, pkg, "resume")) { drainPendingWork(); return; }
            if ("FOREGROUND_CHANGED".equals(result.code)) {
                needsPresentation = true; scheduleRecovery(pkg, result.code); drainPendingWork(); return;
            }
            if ("TASK_NOT_FOUND".equals(result.code)) {
                activeTaskId = -1;
                scheduleRecovery(pkg, "TASK_NOT_FOUND");
                drainPendingWork(); return;
            }
            // A focus refusal or an uncertain transaction cannot authorise a different mutation.
            if (result.repairableGeometry()) startPresent(pkg, component, currentTarget(target), taskId);
            else { latchFailure(pkg, configuredMode, result.code); drainPendingWork(); }
        });
    }

    private void startPresent(String pkg, String component, NavigationWindowBounds target, int taskHint) {
        if (!uiState.canPresentNavigation() && !normalBootstrapInFlight) { needsValidation = true; drainPendingWork(); return; }
        boolean acquisition = taskHint <= 0;
        int operation = beginOperation(); if (operation == 0) return;
        beginPeerMutation(pkg, target, taskHint);
        if (acquisition && "N2".equals(TestingProfiles.navigation(activity))) normalBootstrapInFlight = true;
        state = acquisition ? State.ACQUIRING : State.PRESENTING;
        panel.showStarting(label(pkg), acquisition ? "Acquiring one configured task · transaction " + operation : "Repairing task " + taskHint + " · transaction " + operation);
        consumeExplicitDispatch(operation);
        backend.present(pkg, component, target, taskHint, operation, result -> {
            // An external launch can stop HOME before the first compact result names its
            // task. Queue only an exact, successful map for the existing foreground guard.
            // The stale presentation itself must still be discarded by finishOperation.
            if (operation == activeOperationId && operationPresentationEpoch != presentationEpoch
                    && homeStopped && !internalHomeStop && !hasManagedNativeTask()
                    && desiredPresentation == Presentation.BACKGROUND_FULLSCREEN
                    && NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg)
                    && acceptWindowedResult(result, pkg, target, taskHint)
                    && NavigationTaskStage.MAP.equals(NavigationTaskStage.of(result.component))) {
                retainObservedTask(result, pkg);
                requestDeparture(true);
            }
            if (!finishOperation(operation, result, pkg)) return;
            if ("USER_ACTIVITY".equals(result.code)) {
                // A task can first appear between discovery and admission. The shell
                // reports its observed identity even when it refuses to change it.
                if (taskHint > 0) holdForUserActivity(pkg, taskHint);
                else if (!deferNonMapActivity(result, pkg, 0))
                    scheduleRecovery(pkg, "TASK_OBSERVATION_UNCERTAIN");
                drainPendingWork(); return;
            }
            if ("N2".equals(result.method) && (result.launched == 1 || "BOOTSTRAP_PENDING".equals(result.code)))
                normalBootstrapInFlight = true;
            logCapabilityEvidence(result); retainObservedTask(result, pkg);
            if (deferUncertainTaskObservation(result, pkg, "pre-present")) { drainPendingWork(); return; }
            if ("FOREGROUND_CHANGED".equals(result.code)) {
                normalBootstrapInFlight = false;
                state = State.SUSPENDED; needsValidation = true; needsPresentation = true;
                scheduleRecovery(pkg, result.code); drainPendingWork(); return;
            }
            if (acceptWindowedResult(result, pkg, target, taskHint)) {
                notePeerMutationVerified();
                completeCompactPresentation(result, pkg, target);
            }
            else if (taskHint > 0 && "TASK_NOT_FOUND".equals(result.code)) { activeTaskId = -1; scheduleRecovery(pkg, "TASK_NOT_FOUND"); }
            else scheduleRecovery(pkg, result.code);
            drainPendingWork();
        });
    }

    private boolean deferNonMapActivity(NavigationHelperResult result, String pkg, int expectedTask) {
        if (!NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg)
                || (!result.success && !"USER_ACTIVITY".equals(result.code))
                || result.displayId != 0 || result.userId != AndroidUserId.current()
                || result.taskId <= 0 || (expectedTask > 0 && result.taskId != expectedTask)
                || !pkg.equals(result.packageName) || !componentMatches(result.component, pkg)) return false;
        String stage = NavigationTaskStage.of(result.component);
        if (NavigationTaskStage.MAP.equals(stage)) return false;
        if (NavigationTaskStage.USER_ACTIVITY.equals(stage)) holdForUserActivity(pkg, result.taskId);
        else scheduleRecovery(pkg, "BOOTSTRAP_PENDING");
        return true;
    }

    /**
     * The managed task is healthy but the driver has opened one of the navigation app's own
     * screens (settings, downloader, bookmarks, ...). Observe only: no repair, no recovery budget,
     * no failure latch. The next peer/HOME event re-verifies; returning to the map re-presents it.
     */
    private void holdForUserActivity(String pkg, int taskId) {
        clearExplicitAdmission();
        cancelRecovery(); recovery.reset(); clearFailureLatch();
        observationOnly = false; repairedObservation = ""; normalBootstrapInFlight = false; lastHelperCode = "";
        if (taskId > 0) { activePackage = pkg; activeTaskId = taskId; }
        heldUserActivityTask = activeTaskId;
        pendingReconcile = false;
        needsValidation = true; needsPresentation = true; state = State.SUSPENDED;
        if (uiState.canPresentNavigation())
            panel.showStarting(label(pkg), "Open in Maps · return to the map to show it here");
        finishPresentationCallback(true);
        MediaEventTrace.record("navigation", "user-activity-held", "task=" + activeTaskId);
        Log.i(TAG, "navigation task shows its own screen; held without repair task=" + activeTaskId);
    }

    /**
     * Another owner (masked media staging) changed task focus/z-order. The controller treats its
     * presentation as unproven and re-presents it now, instead of trusting the old WINDOWED state.
     */
    void restorePresentationAfterStaging() {
        if (state == State.DESTROYED || !hasManagedNativeTask()) return;
        needsValidation = true; needsPresentation = true;
        if (state == State.WINDOWED) state = State.SUSPENDED;
        MediaEventTrace.record("navigation", "re-present-after-staging", "task=" + activeTaskId);
        if (uiState.canPresentNavigation()) reconcile(false);
    }

    private void beginReacquisitionGeneration() { heldUserActivityTask = -1; clearPeerMutation(); authorityGeneration++; recovery.reset(); observationOnly = false; repairedObservation = ""; cancelRecovery(); clearFailureLatch(); needsValidation = true; needsPresentation = true; }

    private void clearPeerMutation() {
        beforePeerMutation = null; peerMutationTarget = null; peerSampleNotBefore = -1L;
        peerMutationResized = false;
    }

    private void beginPeerMutation(String pkg, NavigationWindowBounds target, int task) {
        if (!NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg)) { clearPeerMutation(); return; }
        // Preserve the first pre-mutation generation through bounded recovery of
        // the same goal; a failed observation is not permission to lower its fence.
        if (peerMutationTarget == null || !peerMutationTarget.equals(target) || peerMutationEpoch != presentationEpoch) {
            beforePeerMutation = compactSnapshot;
            peerMutationTarget = target;
            peerMutationEpoch = presentationEpoch;
            peerMutationResized = task > 0 && (lastTaskFullscreen
                    || (appliedBounds != null && (appliedBounds.right - appliedBounds.left != target.right - target.left
                        || appliedBounds.bottom - appliedBounds.top != target.bottom - target.top)));
        }
        peerSampleNotBefore = SystemClock.elapsedRealtime();
    }

    private void notePeerMutationVerified() {
        if (peerMutationTarget != null) peerSampleNotBefore = SystemClock.elapsedRealtime();
    }

    private boolean peerSurfaceMatches(int task, NavigationWindowBounds target) {
        return target != null && compactSnapshot.providerAvailable && compactSnapshot.task == task
                // Outer task bounds are helper-verified. Maps independently verifies its content
                // geometry; caption bars/insets need not equal the map-container dimensions.
                && compactSnapshot.surfaceMatches(target.right - target.left, target.bottom - target.top)
                && compactSnapshot.freshFor(beforePeerMutation, peerSampleNotBefore, peerMutationResized);
    }

    private void completeCompactPresentation(NavigationHelperResult result, String pkg,
            NavigationWindowBounds target) {
        // A warm resume can finish after onStop. Keep its identity, but its frame
        // cannot certify the next HOME presentation. An N2 bootstrap can cover HOME.
        if (homeStopped && !internalHomeStop) {
            clearPeerMutation();
            needsValidation = true; needsPresentation = true;
            return;
        }
        // A peer frame can outlive its visible window. Unknown WM evidence still
        // permits peer verification, but an explicit negative must be rechecked.
        if (result.windowVisible == 0 || result.windowDrawn == 0) {
            scheduleRecovery(pkg, "PRESENTATION_UNCONFIRMED");
            return;
        }
        if (NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg)) awaitPeerSurface(result, pkg, target);
        else if (result.presentationConfirmed()) markWindowed(result, pkg, target);
        else scheduleRecovery(pkg, "PRESENTATION_UNCONFIRMED");
    }

    private void awaitPeerSurface(NavigationHelperResult result, String pkg, NavigationWindowBounds target) {
        if (peerSurfaceMatches(result.taskId, target)) { markWindowed(result, pkg, target); return; }
        cancelPeerWait();
        pendingPeerResult = result; pendingPeerBounds = target; pendingPeerEpoch = presentationEpoch;
        long now = SystemClock.elapsedRealtime();
        long until = recovery.deadline(now);
        if (pendingExplicitRequest != 0) until = Math.min(until, explicitRequestDeadline);
        // A verified compact task is not another cold launch. Keep its observation
        // alive for the original transaction budget, not the cosmetic 2.5s timer.
        compactStartup.refresh();
        observePeerUntil(result, pkg, until, 0);
    }

    private void cancelPeerWait() {
        if (peerCheck != null) activity.getWindow().getDecorView().removeCallbacks(peerCheck);
        peerCheck = null;
        pendingPeerResult = null;
        pendingPeerBounds = null;
    }

    private void observePeerUntil(NavigationHelperResult result, String pkg, long until, int checks) {
        if (pendingPeerResult != result || pendingPeerEpoch != presentationEpoch) return;
        long now = SystemClock.elapsedRealtime();
        long delay = checks < 3 ? Math.min(until - now, 2500L << checks) : until - now;
        peerCheck = () -> {
            peerCheck = null;
            if (pendingPeerResult != result || pendingPeerEpoch != presentationEpoch || state == State.DESTROYED) return;
            if (SystemClock.elapsedRealtime() >= until) {
                cancelPeerWait();
                needsPresentation = false;
                latchFailure(pkg, configuredMode, "PRESENTATION_UNCONFIRMED");
                drainPendingWork();
                return;
            }
            // Peer evidence only; never repeat a verified resize for a missing frame.
            compactStartup.refresh();
            observePeerUntil(result, pkg, until, checks + 1);
        };
        activity.getWindow().getDecorView().postDelayed(peerCheck, Math.max(1L, delay));
    }

    private void transitionManagedTask(String nextMode, String nextPackage) {
        if (activeOperationId != 0) { pendingReconcile = true; return; }
        ensureNativeBackend(); if (backend == null) { adoptAuthority(nextMode, nextPackage); latchFailure(nextPackage, nextMode, "Previous navigation backend unavailable"); return; }
        final String managedPackage = activePackage; final int managedTask = activeTaskId; int operation = beginOperation(); if (operation == 0) return; state = State.SUSPENDING;
        panel.showStarting(label(managedPackage), "Leaving native navigation window");
        backend.suspend(managedPackage, managedTask, activity.getPackageName(), activity.getTaskId(), result -> {
            if (!finishOperation(operation, result, managedPackage)) return; boolean missing = "TASK_NOT_FOUND".equals(result.code);
            if (!missing && !(acceptIdentity(result, managedPackage, managedTask) && result.windowingMode == 5)) { adoptAuthority(nextMode, nextPackage); latchFailure(nextPackage, nextMode, "Could not leave previous navigation task · " + result.code); drainPendingWork(); return; }
            if (missing || !managedPackage.equals(nextPackage)) { activeTaskId = -1; activePackage = nextPackage; } else activeTaskId = result.taskId;
            adoptAuthority(nextMode, nextPackage); state = State.SUSPENDED; reconcile(true); drainPendingWork();
        });
    }

    private void suspendForLauncherSurface(String reason) {
        if (state == State.DESTROYED) return; if (activeOperationId != 0) { pendingSuspendReason = reason; return; }
        if (!hasManagedNativeTask()) { state = State.SUSPENDED; Log.i(TAG, "suspend " + reason + " without managed task"); overlayGate.onSettled(); return; }
        ensureNativeBackend(); if (backend == null) return; final String pkg = activePackage; final int task = activeTaskId;
        int operation = beginOperation(SystemClock.elapsedRealtime() + TASK_MAINTENANCE_MS);
        if (operation == 0) return;
        state = State.SUSPENDING;
        backend.suspend(pkg, task, activity.getPackageName(), activity.getTaskId(), result -> {
            if (!finishOperation(operation, result, pkg)) return; if (!result.success) Log.w(TAG, "suspend helper failure: " + result.raw);
            if ("TASK_NOT_FOUND".equals(result.code)) activeTaskId = -1;
            else if (acceptIdentity(result, pkg, task) && result.windowingMode == 5) activeTaskId = result.taskId;
            else latchFailure(pkg, configuredMode, "Could not suspend navigation · " + result.code);
            state = State.SUSPENDED; needsValidation = true; needsPresentation = true; Log.i(TAG, "suspended navigation reason=" + reason + " task=" + task); pendingSuspendReason = ""; overlayGate.onSettled(); drainPendingWork();
        });
    }

    private boolean openFullscreenNow(String pkg, Location location) {
        if ("ROOT_UNAVAILABLE".equals(lastHelperCode) || "ROOT_REQUIRED".equals(lastHelperCode)
                || "INSTALL_TIMEOUT".equals(lastHelperCode))
            return openOrdinaryFullscreen(pkg, location, lastHelperCode);
        ensureNativeBackend();
        String component = resolveLaunchComponent(pkg);
        if (component.isEmpty()) { latchFailure(pkg, configuredMode, "No exported launcher Activity"); return false; }
        final int task = pkg.equals(activePackage) ? activeTaskId : -1;
        int operation = beginOperation(); if (operation == 0) return true;
        fullscreenGoal = true;
        pendingDeparture = false;
        focusGeneration++;
        state = State.FULLSCREEN_HANDOFF;
        panel.showStarting(label(pkg), "Resolving navigation task for fullscreen");
        consumeExplicitDispatch(operation);
        backend.fullscreen(pkg, component, task, result -> {
            if (!finishOperation(operation, result, pkg)) return;
            retainObservedTask(result, pkg);
            if (acceptIdentity(result, pkg, 0) && result.displayId == 0 && result.windowingMode == 1
                    && result.fullscreenGeometryConfirmed()) {
                clearExplicitAdmission();
                state = State.FULLSCREEN_HANDOFF; fullscreenGoal = false; cancelRecovery(); recovery.reset(); observationOnly = false;
                activeTaskId = result.taskId; activePackage = pkg; lastHelperCode = "";
                needsValidation = true; needsPresentation = true; clearFailureLatch();
                Log.i(TAG, "fullscreen task=" + result.taskId + " package=" + pkg + " verifiedBounds=" + result.bounds);
                if (location != null && !NavigationProvider.open(activity, pkg, location))
                    Log.w(TAG, "location handoff failed after fullscreen transition package=" + pkg);
            } else {
                Log.w(TAG, "fullscreen helper failed code=" + result.code + " raw=" + result.raw);
                if (NavigationRecoveryPolicy.ordinaryFullscreenAllowed(result.code)) {
                    openOrdinaryFullscreen(pkg, location, result.code); return;
                }
                state = State.SUSPENDED;
                if (!deferUncertainTaskObservation(result, pkg, "fullscreen"))
                    latchFailure(pkg, configuredMode, "Fullscreen unavailable · " + result.code);
            }
            drainPendingWork();
        });
        return true;
    }

    private boolean deferUncertainTaskObservation(NavigationHelperResult result, String pkg, String phase) {
        if (result == null || !("TASK_OBSERVATION_UNCERTAIN".equals(result.code)
                || "BOOTSTRAP_PENDING".equals(result.code) || "LAUNCH_PENDING".equals(result.code)
                || "PHASE_TIMEOUT".equals(result.code) || "TASK_REPLACED".equals(result.code))) return false;
        needsValidation = true;
        needsPresentation = true;
        state = State.SUSPENDED;
        scheduleRecovery(pkg, result.code);
        finishPresentationCallback(false);
        Log.w(TAG, "navigation task observation uncertain phase=" + phase + " task=" + activeTaskId);
        return true;
    }

    private boolean openOrdinaryFullscreen(String pkg, Location location, String reason) {
        // Only this explicit-user action uses Android's ordinary launcher route. No task flags,
        // force-stop, synthetic input, automatic HOME replacement or permission bypass.
        cancelRecovery(); pendingReconcile = false; pendingDeparture = false;
        state = State.FULLSCREEN_HANDOFF; needsValidation = true; needsPresentation = true;
        clearExplicitAdmission();
        boolean opened = NavigationProvider.open(activity, pkg, location);
        if (opened) fullscreenGoal = false;
        if (!opened) latchFailure(pkg, configuredMode, "Android launch unavailable");
        Log.i(TAG, "explicit ordinary fullscreen package=" + pkg + " reason=" + reason + " dispatched=" + opened);
        return opened;
    }

    private boolean scheduleRecovery(String pkg, String code) {
        if ("BOOTSTRAP_PENDING".equals(code) && activeTaskId <= 0) code = "TASK_OBSERVATION_UNCERTAIN";
        lastHelperCode = code; observationOnly = true;
        needsValidation = true; needsPresentation = true;
        if ("AUTOSTART_DISABLED_OR_UNAVAILABLE".equals(code) && activeTaskId <= 0
                && NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg) && pendingExplicitRequest == 0
                && !automaticColdYielded && !consentRefreshUsed && !recovery.expired(SystemClock.elapsedRealtime())) {
            // Only this pre-dispatch refusal can request one new receipt. A refreshed
            // preference still goes through all focus, safety and launch-claim gates.
            consentRefreshUsed = true;
            refusedConsentExpiry = Math.max(0L, compactSnapshot.automaticExpiry());
            observationOnly = false;
            latchFailure(pkg, configuredMode, code);
            compactStartup.refresh();
            return true;
        }
        if ("STARTUP_FOCUS_CHANGED".equals(code)) {
            // Refused before dispatch: do not poll-launch into another app or SystemUI.
            normalBootstrapInFlight = false;
            waitingForHomeFocus = true; observationOnly = false; state = State.SUSPENDED;
            panel.showFailure("Waiting for HOME focus", this::retry, () -> openFullscreen(null));
            if (startupListener != null) startupListener.accept(false, code);
            long focusDelay = recovery.nextDelay("FOREGROUND_CHANGED", SystemClock.elapsedRealtime());
            if (focusDelay >= 0L) {
                recoveryCallback = () -> { recoveryCallback = null; onHomeFocusAvailable(); };
                activity.getWindow().getDecorView().postDelayed(recoveryCallback, focusDelay);
            }
            return true;
        }
        if (recoveryCallback != null) return true;
        long delay = recovery.nextDelay(code, SystemClock.elapsedRealtime());
        if (delay < 0L) { latchFailure(pkg, configuredMode, code); return false; }
        state = State.SUSPENDED;
        final int generation = authorityGeneration;
        Runnable followup = () -> {
            recoveryCallback = null;
            if (state == State.DESTROYED || generation != authorityGeneration
                    || (!uiState.canPresentNavigation() && !normalBootstrapInFlight) || state == State.FULLSCREEN_HANDOFF) return;
            clearFailureLatch(); reconcile(false);
        };
        recoveryCallback = followup;
        activity.getWindow().getDecorView().postDelayed(followup, delay);
        if (uiState.canPresentNavigation()) {
            if ("BOOTSTRAP_PENDING".equals(code))
                panel.showStarting("Maps", "Starting Maps…");
            else
                panel.showFailure("Recovering navigation · " + code + " · observation " + recovery.observations(),
                        this::retry, () -> openNormally(null));
        }
        Log.i(TAG, "recovery code=" + code + " observation=" + recovery.observations()
                + " delayMs=" + delay + " task=" + activeTaskId
                + " generation=" + generation + " attempt=" + nextTransactionId);
        return true;
    }

    private void cancelRecovery() {
        if (recoveryCallback != null) activity.getWindow().getDecorView().removeCallbacks(recoveryCallback);
        recoveryCallback = null;
    }

    private void consumeExplicitDispatch(int operation) {
        if (explicitRequestActive()) {
            manualOperationId = operation;
        }
        updateColdPolicy();
    }

    private void beginExplicitRequest() {
        pendingExplicitRequest = ++nextExplicitRequest;
        explicitRequestDeadline = SystemClock.elapsedRealtime() + 45000L;
    }

    private boolean explicitRequestActive() {
        return pendingExplicitRequest != 0 && SystemClock.elapsedRealtime() < explicitRequestDeadline;
    }

    private void clearExplicitAdmission() {
        pendingExplicitRequest = 0;
        explicitRequestDeadline = 0L;
        manualOperationId = 0;
        updateColdPolicy();
    }

    private int beginOperation() { return beginOperation(0L); }

    // Parking, departure and BACK target existing tasks. They can happen minutes
    // after startup yielded. None spends or renews cold launch consent.
    private int beginOperation(long maintenanceUntil) {
        if (activeOperationId != 0 || state == State.DESTROYED) { pendingReconcile = true; return 0; }
        long now = SystemClock.elapsedRealtime();
        long deadline = maintenanceUntil > 0L ? maintenanceUntil : recovery.deadline(now);
        if (maintenanceUntil == 0L && pendingExplicitRequest != 0)
            deadline = Math.min(deadline, explicitRequestDeadline);
        if (now >= deadline) { latchFailure(selectedPackage(), configuredMode, "ACTION_TIMEOUT"); return 0; }
        taskMaintenanceDeadline = maintenanceUntil;
        activeOperationId = ++nextTransactionId;
        operationPresentationEpoch = presentationEpoch;
        final int operation = activeOperationId;
        if (backend != null) { backend.setPresentationEpoch(presentationEpoch); backend.setDeadline(deadline); }
        operationTimeout = () -> {
            if (activeOperationId != operation || state == State.DESTROYED) return;
            // Superseding goals clear the authenticated return in desire(). A timeout
            // of the earlier operation cannot cancel a newer, still valid HOME request.
            boolean returning = pendingHomeReturn > 0 && SystemClock.elapsedRealtime() < pendingHomeReturnUntil;
            cancelActiveOperation();
            if (maintenanceUntil > 0L || returning) {
                needsValidation = true;
                needsPresentation = true;
                if (state == State.SUSPENDING) {
                    state = State.SUSPENDED;
                    overlayGate.onSettled();
                }
            } else if (!retryRequested && !fullscreenRequested)
                latchFailure(selectedPackage(), configuredMode, "ACTION_TIMEOUT");
            drainPendingWork();
        };
        activity.getWindow().getDecorView().postDelayed(operationTimeout, deadline - now);
        Log.i(TAG, "operation start transaction=" + operation + " method=" + testingProfile
                + " goal=" + (fullscreenGoal ? "fullscreen" : "compact") + " deadline=" + deadline + " task=" + activeTaskId);
        return operation;
    }
    private boolean finishOperation(int operation, NavigationHelperResult result, String pkg) {
        if (state == State.DESTROYED || operation != activeOperationId) return false;
        activeOperationId = 0;
        if (manualOperationId == operation) manualOperationId = 0;
        updateColdPolicy();
        if (operationTimeout != null) activity.getWindow().getDecorView().removeCallbacks(operationTimeout);
        operationTimeout = null;
        if (operationPresentationEpoch != presentationEpoch) {
            retainObservedTask(result, pkg);
            // A queued panel Retry supersedes the old presentation, not an already
            // admitted N2 start. Splash can stop HOME before this callback arrives.
            // Transfer only that confirmed launch to read-only task discovery.
            normalBootstrapInFlight = normalBootstrapInFlight && retryRequested
                    && desiredPresentation == Presentation.COMPACT_HOME && !automaticColdYielded
                    && explicitRequestActive() && NavigationProvider.ORGANIC_MAPS_INCAR.equals(pkg)
                    && result.launched == 1 && "N2".equals(result.method)
                    && result.userId == AndroidUserId.current() && pkg.equals(result.packageName);
            state = State.SUSPENDED; needsValidation = true; needsPresentation = true;
            pendingReconcile = desiredPresentation == Presentation.COMPACT_HOME;
            drainPendingWork();
            return false;
        }
        if (operation == yieldedOperationId) {
            yieldedOperationId = 0;
            normalBootstrapInFlight = false;
            // Completion may prove an Activity was admitted even though the user yielded.
            // Retain its verified identity before suppressing presentation or serving Retry.
            retainObservedTask(result, pkg);
            if (pendingExplicitRequest == 0) {
                state = State.SUSPENDED; needsValidation = true; needsPresentation = true;
                pendingReconcile = false;
                finishPresentationCallback(false);
                return false;
            }
        }
        long completedAt = SystemClock.elapsedRealtime();
        if (taskMaintenanceDeadline != 0L ? completedAt >= taskMaintenanceDeadline : recovery.expired(completedAt)) {
            latchFailure(selectedPackage(), configuredMode, "ACTION_TIMEOUT"); drainPendingWork(); return false;
        }
        // A queued explicit action supersedes this result, including a success from the old goal.
        if (retryRequested || fullscreenRequested) {
            drainPendingWork(); return false;
        }
        return true;
    }
    private void cancelActiveOperation() {
        manualOperationId = 0;
        yieldedOperationId = 0;
        normalBootstrapInFlight = false;
        activeOperationId = 0;
        if (operationTimeout != null) activity.getWindow().getDecorView().removeCallbacks(operationTimeout);
        operationTimeout = null;
        destroyBackendInstance();
    }
    private void drainPendingWork() {
        if (state == State.DESTROYED || activeOperationId != 0) return;
        if (pendingHomeReturn > 0) {
            int task = pendingHomeReturn;
            pendingHomeReturn = 0;
            if (SystemClock.elapsedRealtime() < pendingHomeReturnUntil
                    && NavigationProvider.ORGANIC_MAPS_INCAR.equals(selectedPackage())) {
                dispatchHomeReturn(task, pendingHomeReturnUntil);
                return;
            }
        }
        if (retryRequested) { retryRequested = false; continueRetry(true); return; }
        if (fullscreenRequested) { fullscreenRequested = false; continueFullscreen(); return; }
        if (pendingDeparture) { restoreBackgroundFullscreen(); return; }
        if (!pendingSuspendReason.isEmpty()) { String reason = pendingSuspendReason; pendingSuspendReason = ""; suspendForLauncherSurface(reason); return; }
        if (pendingReconcile) { pendingReconcile = false; reconcile(false); }
    }

    private void returnHomeFromMaps(int task) {
        if (state == State.DESTROYED || task <= 0 || !NavigationProvider.ORGANIC_MAPS_INCAR.equals(selectedPackage())) return;
        // The source may have been manually reopened after task/process loss while HOME
        // was hidden. The root owner verifies the offered live task; our cache is not proof.
        desire(Presentation.COMPACT_HOME);
        fullscreenGoal = false; fullscreenRequested = false; pendingDeparture = false;
        retryRequested = false;
        clearExplicitAdmission();
        // Start a fresh maintenance budget at authenticated receipt, even if
        // another operation is still finishing. A later goal cancels it.
        long until = SystemClock.elapsedRealtime() + TASK_MAINTENANCE_MS;
        if (activeOperationId != 0) {
            pendingHomeReturn = task;
            pendingHomeReturnUntil = until;
            return;
        }
        dispatchHomeReturn(task, until);
    }

    private void dispatchHomeReturn(int task, long until) {
        pendingReconcile = false;
        ensureNativeBackend();
        int operation = beginOperation(until);
        if (operation == 0) return;
        backend.returnHome(selectedPackage(), task, activity.getPackageName(), activity.getTaskId(), result -> {
            if (!finishOperation(operation, result, selectedPackage())) return;
            MediaEventTrace.record("navigation", "cooperative-home", result.code);
            needsValidation = true; needsPresentation = true;
            // Actual HOME visibility owns compact restoration; a dispatch alone is not visibility.
            drainPendingWork();
        });
    }
    private NavigationWindowBounds currentTarget(NavigationWindowBounds fallback) { return bounds == null ? fallback : bounds; }
    private boolean acceptWindowedResult(NavigationHelperResult result, String pkg, NavigationWindowBounds target, int expectedTask) { return acceptIdentity(result, pkg, expectedTask) && result.displayId == 0 && result.windowingMode == 5 && target.toString().equals(result.bounds); }
    private static boolean acceptIdentity(NavigationHelperResult result, String pkg, int expectedTask) { if (!result.success || result.userId != AndroidUserId.current() || result.taskId <= 0 || !pkg.equals(result.packageName)) return false; if (expectedTask > 0 && result.taskId != expectedTask) return false; return componentMatches(result.component, pkg); }
    private static boolean componentMatches(String component, String pkg) { return component != null && !component.isEmpty() && !"unknown".equals(component) && component.startsWith(pkg + "/"); }
    private void retainObservedTask(NavigationHelperResult result, String pkg) { if (result != null) Log.i(TAG, "observation attempt=" + nextTransactionId + " code=" + result.code + " phase=" + result.phase + " task=" + result.taskId + " mode=" + result.windowingMode + " visible=" + result.windowVisible + " drawn=" + result.windowDrawn); if (result == null || (!result.success && !NavigationRecoveryPolicy.recoverable(result.code))) return; if (result.userId == AndroidUserId.current() && result.taskId > 0 && pkg.equals(result.packageName) && componentMatches(result.component, pkg)) { activePackage = pkg; activeTaskId = result.taskId; if (result.success && result.displayId == 0 && result.windowingMode > 0) lastTaskFullscreen = result.windowingMode == 1; } }
    private void markWindowed(NavigationHelperResult result, String pkg, NavigationWindowBounds target) { heldUserActivityTask = -1; clearPeerMutation(); lastTaskFullscreen = false; clearExplicitAdmission(); normalBootstrapInFlight = false; if (!target.equals(bounds)) { needsValidation = true; needsPresentation = true; pendingReconcile = true; return; } activePackage = pkg; activeTaskId = result.taskId; backendMode = HomeNavigationSurfacePolicy.NATIVE_WINDOW; state = State.WINDOWED; lastHelperCode = ""; observationOnly = false; repairedObservation = ""; cancelRecovery(); recovery.reset(); appliedBounds = target; needsValidation = false; needsPresentation = false; clearFailureLatch(); reportStartupReadiness("renderer-evidence-pending"); compactStartup.refresh(); if (uiState.canPresentNavigation()) { showWindowedStatus(pkg, result.taskId, target); finishPresentationCallback(true); } Log.i(TAG, "windowed package=" + pkg + " task=" + result.taskId + " stack=" + result.stackId + " mode=" + result.windowingMode + " bounds=" + result.bounds + " launched=" + result.launched + " transaction=" + result.transactionId); }
    private static void logCapabilityEvidence(NavigationHelperResult result) { if (!result.success) Log.w(TAG, "helper failure: " + result.raw); if (result.helpExit < 0 && result.launchExit < 0) return; Log.i(TAG, "native launch evidence code=" + result.code + " helpExit=" + result.helpExit + " helpWindowingMode=" + result.helpWindowingMode + " helpDisplay=" + result.helpDisplay + " launchExit=" + result.launchExit); }
    private void showWindowedStatus(String pkg, int taskId, NavigationWindowBounds target) { // Physical visibility and touch are not inferred from Android task identity/bounds alone; exact-device qualification remains required.
        panel.showConfigured("", () -> openFullscreen(null)); }
    private void latchFailure(String pkg, String mode, String detail) {
        clearExplicitAdmission();
        normalBootstrapInFlight = false;
        fullscreenGoal = false; pendingFullscreenLocation = null;
        failureGeneration = authorityGeneration;
        failurePackage = pkg == null ? "" : pkg;
        failureMode = mode == null ? "" : mode;
        failureDetail = detail == null || detail.isEmpty() ? "UNKNOWN" : detail;
        state = State.FAILED;
        finishPresentationCallback(!hasManagedNativeTask());
        showLatchedFailure();
        if (startupListener != null) startupListener.accept(false, failureDetail);
        Log.w(TAG, "native navigation failed package=" + failurePackage + " detail=" + failureDetail
                + " generation=" + failureGeneration);
    }
    private boolean isFailureLatched() { return failureGeneration == authorityGeneration && failurePackage.equals(configuredPackage) && failureMode.equals(configuredMode); }
    private void showLatchedFailure() {
        if (!uiState.canPresentNavigation()) return;
        String detail = "BOOTSTRAP_PENDING".equals(failureDetail) ? "Maps didn’t finish starting"
                : "Navigation unavailable · " + failureDetail + " · observation " + recovery.observations();
        panel.showFailure(detail, this::retry, () -> openNormally(null));
    }
    private void clearFailureLatch() { failureGeneration = -1; failurePackage = ""; failureMode = ""; failureDetail = ""; }
    private void retry() {
        if (state == State.DESTROYED) return;
        explicitNavigation.run();
        desire(Presentation.COMPACT_HOME);
        fullscreenGoal = false; fullscreenRequested = false; pendingFullscreenLocation = null;
        pendingDeparture = false; pendingHomeReturn = 0; refusedConsentExpiry = -1L;
        clearAutomaticColdYield("retry"); waitingForHomeFocus = false;
        beginExplicitRequest();
        compactStartup.watch(true);
        MediaEventTrace.record("navigation", "retry-request", "transaction=" + activeOperationId);
        if (activeOperationId != 0) {
            retryRequested = true;
            panel.showStarting(label(selectedPackage()), "Retry queued · finishing current operation"); return;
        }
        continueRetry(false);
    }

    private void continueRetry(boolean queued) {
        if (queued && (desiredPresentation != Presentation.COMPACT_HOME || automaticColdYielded
                || (!uiState.canPresentNavigation() && !normalBootstrapInFlight))) {
            clearExplicitAdmission();
            return;
        }
        if (!explicitRequestActive()) {
            latchFailure(selectedPackage(), configuredMode, "ACTION_TIMEOUT");
            return;
        }
        pendingReconcile = false;
        beginReacquisitionGeneration();
        state = State.IDLE;
        // A timed-out or superseded attempt may have reached Android. Discover its
        // task before asking the launch gate to admit the queued manual request.
        observationOnly = queued && (activeTaskId <= 0 || normalBootstrapInFlight);
        reconcile(true);
    }
    private void ensureNativeBackend() { if (backend != null && HomeNavigationSurfacePolicy.NATIVE_WINDOW.equals(backendMode)) return; destroyBackendInstance(); backendMode = HomeNavigationSurfacePolicy.NATIVE_WINDOW; backend = new RawFreeformTaskBackend(activity); updateColdPolicy(); }
    private void destroyBackendInstance() { if (backend != null) backend.destroy(); backend = null; }
    private boolean hasManagedNativeTask() { return activeTaskId > 0 && !activePackage.isEmpty() && HomeNavigationSurfacePolicy.NATIVE_WINDOW.equals(backendMode); }
    private String resolveLaunchComponent(String pkg) { Intent launch = activity.getPackageManager().getLaunchIntentForPackage(pkg); if (launch == null) return ""; PackageManager packages = activity.getPackageManager(); ComponentName component = launch.getComponent(); ActivityInfo info = launch.resolveActivityInfo(packages, PackageManager.MATCH_DEFAULT_ONLY); if (info == null && component != null) try { info = packages.getActivityInfo(component, 0); } catch (PackageManager.NameNotFoundException ignored) { return ""; } if (info == null || !info.exported || !pkg.equals(info.packageName)) return ""; if (component == null) component = new ComponentName(info.packageName, info.name); return pkg.equals(component.getPackageName()) ? component.flattenToString() : ""; }
    private String selectedPackage() { String configured = LauncherPrefs.packageFor(activity, LauncherPrefs.KEY_NAV); if (!configured.isEmpty()) return configured; return NavigationProvider.hasLauncherActivity(activity, NavigationProvider.ORGANIC_MAPS_INCAR) ? NavigationProvider.ORGANIC_MAPS_INCAR : ""; }
    private String label(String pkg) { return pkg == null || pkg.isEmpty() ? "Navigation" : AppResolver.labelFor(activity, pkg, "Navigation"); }
}
