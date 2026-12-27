package com.cbkii.ts18launcher;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.media.session.PlaybackState;
import android.provider.Settings;
import com.cbkii.ts18launcher.StartupReadinessPolicy.*;
import com.cbkii.ts18launcher.media.MediaSourceKey;
import com.cbkii.ts18launcher.media.MediaSourceState;

/** Application readiness owner. Maps is admitted first; media progresses independently.
 * Retries are bounded, and only the operator-authorised closed-app fallback leases the mask. */
final class StartupReadinessCoordinator {
    interface NavigationHook {
        boolean ready();
        boolean busy();
        void reconcile();
        default void deferAutomaticPresentation(boolean defer) { }
        default boolean acquirePresentationLease(Object owner) {
            deferAutomaticPresentation(true); return true;
        }
        default void releasePresentationLease(Object owner, boolean changedTaskPresentation) {
            if (changedTaskPresentation) restorePresentationAfterStaging();
            deferAutomaticPresentation(false);
        }
        default int taskId() { return -1; }
        default void refreshEvidence() { }
        default void watchEvidence() { refreshEvidence(); }
        default void cancelAutomaticColdStart() { }
        /** Same yield with the input/action that caused it, for causal diagnostics only. */
        default void cancelAutomaticColdStart(String cause) { cancelAutomaticColdStart(); }
        default void finishLoaderPresentation() { }
        /** Masked media staging moved task focus/z-order: re-verify and re-present the map. */
        default void restorePresentationAfterStaging() { }
    }
    interface LoaderUi {
        void render(String status, boolean homeVisible);
        void mask(boolean show);
        void hide();
        default boolean canMask() { return false; }
        default boolean ownsMask() { return false; }
        default void whenMaskDrawn(Runnable ready) { }
        default void incomplete() { }
    }

    @android.annotation.SuppressLint("StaticFieldLeak") // Application context only.
    private static StartupReadinessCoordinator instance;
    static synchronized StartupReadinessCoordinator get(Context context) {
        if (instance == null) instance = new StartupReadinessCoordinator(context.getApplicationContext());
        return instance;
    }
    private final Context context;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final StartupReadinessPolicy policy = new StartupReadinessPolicy();
    private NavigationHook navigation;
    private LoaderUi loaderUi;
    private long epoch;
    private boolean homeResumed, yielded, destroyed, internalHomePause;
    private final java.util.Map<MediaSourceKey, String> configured = new java.util.EnumMap<>(MediaSourceKey.class);
    private final java.util.Map<MediaSourceKey, MediaSourceState> readySessions = new java.util.EnumMap<>(MediaSourceKey.class);
    private final java.util.Map<MediaSourceKey, Runnable> recovery = new java.util.EnumMap<>(MediaSourceKey.class);
    private boolean screenOff;
    private boolean initialGraceUsed;
    private Runnable initialAdmission;
    private MaskedSourcePreparation staging;
    private java.lang.ref.WeakReference<Activity> homeHost = new java.lang.ref.WeakReference<>(null);
    private boolean automaticMusicAttempted;
    private boolean mapGraceUsed, waitingForMap;
    private final Runnable reconsiderMusic = () -> {
        waitingForMap = false;
        tryAutomaticMusicRecovery();
    };
    private String navigationBoundary = "not observed";

    private StartupReadinessCoordinator(Context context) { this.context = context; }

    void onTrigger(Trigger trigger) {
        if (Looper.myLooper() != Looper.getMainLooper()) { main.post(() -> onTrigger(trigger)); return; }
        if (destroyed) return;
        long now = SystemClock.elapsedRealtime();
        long boot = bootCount();
        SharedPreferences journal = context.getSharedPreferences("startup_readiness", Context.MODE_PRIVATE);
        long seen = journal.getLong("boot_count", -1L);
        Kind kind = StartupReadinessPolicy.classify(trigger, boot, seen);
        if (boot >= 0L && boot != seen) {
            policy.resetForBoot(); journal.edit().putLong("boot_count", boot).apply();
        }
        boolean waking = screenOff && (trigger == Trigger.HOME_RESUME || trigger == Trigger.SCREEN_ON
                || trigger == Trigger.ACC_ON);
        if (trigger == Trigger.HOME_RESUME || trigger == Trigger.SCREEN_ON || trigger == Trigger.ACC_ON) {
            // A media-owned pause/resume is not a new operator HOME epoch.
            // Preserve an actual input/external-navigation yield until the lease settles.
            if (waking) yielded = false;
            if (screenOff) {
                screenOff = false;
                for (MediaSourceKey key : MediaSourceKey.values()) policy.configurationChanged(source(key));
            }
        }
        if (waking) automaticMusicAttempted = false;
        // Evidence that a refused source bind may now succeed. Never a launch on its own.
        // HOME_RESUME is included: TS18 capture 2026-11-14 showed binds refused while Auxio's
        // process was absent and accepted in 18 ms after the driver had opened Auxio and returned.
        if (waking || trigger == Trigger.USER_UNLOCKED || trigger == Trigger.STORAGE_MOUNT
                || trigger == Trigger.ACC_ON || trigger == Trigger.BOOT || trigger == Trigger.HOME_RESUME)
            Ts18LauncherApplication.mediaFacade(context).prerequisitesChanged();
        if (!policy.acceptTrigger(trigger, now) && !waking) return;
        if (trigger == Trigger.HOME_RESUME) {
            journal.edit().remove("pending_boot_v1").apply();
        }
        StartupTimeline.mark("startup.kind", "trigger=" + trigger + " kind=" + kind);
        // A media failure cannot reserve a focus lane or delay Maps.
        if (navigation != null && homeResumed && !yielded && staging == null) {
            navigation.deferAutomaticPresentation(false);
            navigation.watchEvidence();
            if (!navigation.busy()) navigation.reconcile();
        }
        if ((!directPrepareTrigger(trigger) && trigger != Trigger.SESSION_LOST
                && trigger != Trigger.READINESS_CHANGED) || screenOff
                || !UiPersonalizationPrefs.mediaStartupWarmup(context)) return;
        // Application.onCreate precedes the Maps Activity host. Give its first frame a bounded
        // admission grace; an unavailable host must not indefinitely block safe media readiness.
        if (initialAdmission != null) return;
        if (!initialGraceUsed && navigation == null
                && (trigger == Trigger.RESTART || trigger == Trigger.BOOT)) {
            initialGraceUsed = true;
            initialAdmission = () -> {
                initialAdmission = null;
                for (MediaSourceKey key : MediaSourceKey.values())
                    reconcileSource(key, trigger, SystemClock.elapsedRealtime());
            };
            main.postDelayed(initialAdmission, 750L);
            return;
        }
        // Every source has independent admission/recovery. A boot journal is never a success receipt.
        for (MediaSourceKey key : MediaSourceKey.values()) reconcileSource(key, trigger, now);
        tryAutomaticMusicRecovery();
    }

    private static Source source(MediaSourceKey key) { return key == MediaSourceKey.MUSIC ? Source.MUSIC : Source.RADIO; }

    private void reconcileSource(MediaSourceKey key, Trigger trigger, long now) {
        if (destroyed || screenOff || initialAdmission != null
                || !UiPersonalizationPrefs.mediaStartupWarmup(context)) return;
        String pkg = MediaEngineSelector.configuredPackage(context, key);
        if (pkg == null || pkg.isEmpty()) return;
        MediaSourceState state = Ts18LauncherApplication.mediaFacade(context).state(key);
        String identity = pkg + ":" + state.engine;
        if (!identity.equals(configured.put(key, identity))) {
            policy.configurationChanged(source(key));
            if (key == MediaSourceKey.MUSIC) automaticMusicAttempted = false;
        }
        if (ready(state)) {
            readySessions.put(key, state);
            cancelRecovery(key);
            recordObservedReady(key, now);
            if (state.playing()) policy.active(source(key), now);
            return;
        }
        if (retainsReadiness(state)) return;
        StartupReadinessPolicy.Record record = policy.record(source(key));
        if (record.state == State.READY || record.state == State.ACTIVE) policy.sessionLost(source(key));
        if (!policy.admit(source(key), trigger, now)) return;
        int generation = policy.begin(source(key), trigger, Method.BROWSER, now);
        if (Ts18LauncherApplication.legacyMediaEngineOwns(context, key == MediaSourceKey.RADIO))
            Ts18LauncherApplication.mediaSources(context).warm(pkg);
        else Ts18LauncherApplication.prepareDirectSource(context, key, ++epoch);
        cancelRecovery(key);
        Runnable check = () -> {
            recovery.remove(key);
            if (destroyed || screenOff || policy.record(source(key)).generation != generation) return;
            MediaSourceState latest = Ts18LauncherApplication.mediaFacade(context).state(key);
            if (ready(latest)) { recordObservedReady(key, SystemClock.elapsedRealtime()); return; }
            policy.fail(source(key), generation, "readiness not observed", SystemClock.elapsedRealtime());
            // At most three attempts in this session. Later wake/config/source recovery rearms it.
            if (policy.record(source(key)).attempts < StartupReadinessPolicy.MAX_ATTEMPTS_PER_BOOT) {
                Runnable retry = () -> { recovery.remove(key); reconcileSource(key, Trigger.READINESS_CHANGED, SystemClock.elapsedRealtime()); };
                recovery.put(key, retry);
                long gate = latest.availability == MediaSourceState.Availability.CONNECTION_FAILED
                        ? Ts18LauncherApplication.mediaFacade(context).passiveRetryDelayMs(key) : 0L;
                main.postDelayed(retry, Math.max(StartupReadinessPolicy.FAILED_RETRY_SPACING_MS, gate));
            }
        };
        recovery.put(key, check);
        main.postDelayed(check, 14000L);
        MediaEventTrace.record("startup", "prepare", key + " epoch=" + epoch + " generation=" + generation);
    }

    static boolean ready(MediaSourceState state) {
        return state != null && state.live() && !state.preparing && !state.starting
                && (state.playing() || state.nativeState == PlaybackState.STATE_PAUSED && !state.itemId.isEmpty()
                    && (state.actions & (PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PLAY_PAUSE)) != 0L);
    }

    private boolean retainsReadiness(MediaSourceState state) {
        MediaSourceState previous = state == null ? null : readySessions.get(state.key);
        return previous != null && state.live() && state.generation == previous.generation
                && state.engine == previous.engine && state.packageName.equals(previous.packageName)
                && previous.sessionIdentity != null && previous.sessionIdentity.equals(state.sessionIdentity)
                && (state.ownsPlaybackWork() || state.nativeState == PlaybackState.STATE_PAUSED);
    }

    void onSourcePackageChanged(MediaSourceKey key, String pkg, boolean installed) {
        if (destroyed || !pkg.equals(MediaEngineSelector.configuredPackage(context, key))) return;
        MediaSourceState before = Ts18LauncherApplication.mediaFacade(context).state(key);
        if (before.engine != com.cbkii.ts18launcher.media.MediaEngine.DIRECT) return;
        Ts18LauncherApplication.mediaFacade(context).sourcePackageChanged(key);
        if (key != MediaSourceKey.MUSIC || screenOff || initialAdmission != null || staging != null
                || !UiPersonalizationPrefs.mediaStartupWarmup(context)) return;
        MediaSourceState state = Ts18LauncherApplication.mediaFacade(context).state(key);
        // A component change is fresh evidence only if the browser just became eligible.
        // Do not turn a replacement into Play, an Activity launch or a second in-flight request.
        if (!pkg.equals(state.packageName) || !state.startable || state.starting || state.preparing
                || !installed && before.startable || !policy.rearmBrowser(source(key))) return;
        cancelRecovery(key);
        reconcileSource(key, Trigger.READINESS_CHANGED, SystemClock.elapsedRealtime());
    }

    void onMediaStateChanged(MediaSourceState state) {
        // Publisher callbacks may be synchronous during facade construction or reconciliation.
        main.post(() -> {
            if (destroyed || screenOff) return;
            MediaSourceState latest = state == null ? null : Ts18LauncherApplication.mediaFacade(context).state(state.key);
            if (state != null && !(latest.packageName + ":" + latest.engine).equals(configured.get(state.key))) {
                reconcileSource(state.key, Trigger.READINESS_CHANGED, SystemClock.elapsedRealtime()); return;
            }
            if (state != null && ready(latest)) {
                readySessions.put(state.key, latest);
                cancelRecovery(state.key);
                recordObservedReady(state.key, SystemClock.elapsedRealtime());
            } else if (state != null && !retainsReadiness(latest)
                    && (latest.availability == MediaSourceState.Availability.SOURCE_LOST
                    || policy.record(source(state.key)).state == State.READY
                    || policy.record(source(state.key)).state == State.ACTIVE)) {
                policy.sessionLost(source(state.key));
                reconcileSource(state.key, Trigger.SESSION_LOST, SystemClock.elapsedRealtime());
            }
            if (latest != null && latest.key == MediaSourceKey.MUSIC)
                tryAutomaticMusicRecovery(latest);
        });
    }

    private void recordObservedReady(MediaSourceKey key, long now) {
        StartupReadinessPolicy.Record prior = policy.record(source(key));
        boolean late = prior.state == State.UNCERTAIN && prior.method == Method.ACTIVITY_BOOTSTRAP;
        long previousCompletion = prior.finishedMs;
        if (policy.observedReady(source(key), now) && late)
            MediaEventTrace.record("startup", "late-source-ready",
                    key + " generation=" + prior.generation + " afterCompletionMs="
                    + Math.max(0L, now - previousCompletion) + " transportAuthority=none");
    }

    private void cancelRecovery(MediaSourceKey key) {
        Runnable pending = recovery.remove(key);
        if (pending != null) main.removeCallbacks(pending);
    }

    boolean prepareInteractively(Activity activity, String pkg, long deadline, java.util.function.Consumer<Boolean> done) {
        if (staging != null && staging.serves(pkg)) { staging.join(done); return true; }
        if (destroyed || screenOff || staging != null || loaderUi == null || !loaderUi.canMask()
                || !("com.navimods.radio".equals(pkg)
                    || "com.tw.media".equals(pkg) && AuxioPreparationContract.supported(context))) {
            MediaEventTrace.record("readiness", "staging-not-admitted", "package=" + pkg
                    + " destroyed=" + destroyed + " screenOff=" + screenOff
                    + " occupied=" + (staging != null) + " loader=" + (loaderUi != null)
                    + " mask=" + (loaderUi != null && loaderUi.canMask())
                    + " auxioPrepare=" + ("com.tw.media".equals(pkg) && AuxioPreparationContract.supported(context)));
            return false;
        }
        staging = new MaskedSourcePreparation(activity, loaderUi, navigation, () -> staging = null);
        staging.begin(pkg, deadline, done);
        return true;
    }

    /** One alternate method after an observed failed browser admission; never a blind boot launch. */
    private void tryAutomaticMusicRecovery() {
        if (destroyed || screenOff || !homeResumed || yielded || staging != null || loaderUi == null) return;
        tryAutomaticMusicRecovery(Ts18LauncherApplication.mediaFacade(context).state(MediaSourceKey.MUSIC));
    }

    private void tryAutomaticMusicRecovery(MediaSourceState state) {
        // Healthy session updates are frequent. Neither overlay permission nor the prepare-only
        // Activity contract is relevant until a real browser attempt has finished unsuccessfully.
        if (destroyed || screenOff || !homeResumed || yielded || staging != null || loaderUi == null
                || state.availability != MediaSourceState.Availability.CONNECTION_FAILED
                || state.starting || state.preparing) return;
        Activity home = homeHost.get();
        // On API 29 the freeform map and HOME can BOTH be resumed. Do not spend the
        // alternate attempt or put a mask over a map, permission sheet or other owner.
        // The task broker still verifies exact foreground ownership before dispatch.
        if (home == null || home.isFinishing() || home.isDestroyed() || !home.hasWindowFocus()) return;
        if (automaticMusicAttempted || state.engine != com.cbkii.ts18launcher.media.MediaEngine.DIRECT
                || !"com.tw.media".equals(state.packageName) || waitingForMap
                || !UiPersonalizationPrefs.mediaStartupWarmup(context) || !loaderUi.canMask()
                || !AuxioPreparationContract.supported(context)) return;
        // A refused browser can beat the first Maps consent result by milliseconds.
        // Only the automatic Activity fallback competes for the window. Give Maps
        // one admission turn, without blocking either browser or an explicit tap.
        if (navigation != null && !navigation.ready() && !mapGraceUsed) {
            mapGraceUsed = true;
            waitingForMap = true;
            main.postDelayed(reconsiderMusic, 750L);
            return;
        }
        if (navigation != null && navigation.busy()) return;
        int generation = policy.beginAlternate(Source.MUSIC, SystemClock.elapsedRealtime());
        if (generation < 0) return;
        String identity = state.packageName + ":" + state.engine;
        automaticMusicAttempted = true;
        cancelRecovery(MediaSourceKey.MUSIC);
        MaskedSourcePreparation transaction = new MaskedSourcePreparation(home, loaderUi, navigation,
                () -> staging = null);
        staging = transaction;
        // Automatic recovery never takes focus from a driver who is using the map right now.
        transaction.automatic();
        transaction.begin(state.packageName, SystemClock.elapsedRealtime() + 12000L, ready -> {
            if (destroyed) return;
            long now = SystemClock.elapsedRealtime();
            if (ready) policy.ready(Source.MUSIC, generation, now);
            else if (transaction.launchAdmittedOrUncertain()) {
                policy.uncertain(Source.MUSIC, generation, "Activity admitted; readiness not observed", now);
                // A committed session may already be visible when the staging receipt
                // expires. Adopt only the current configured source, without Play or
                // reopening the expired operator window.
                MediaSourceState latest = Ts18LauncherApplication.mediaFacade(context).state(MediaSourceKey.MUSIC);
                if (!screenOff && policy.record(Source.MUSIC).generation == generation
                        && identity.equals(latest.packageName + ":" + latest.engine) && ready(latest))
                    recordObservedReady(MediaSourceKey.MUSIC, now);
            } else policy.rejectAlternate(Source.MUSIC, generation, now);
        });
    }

    static boolean directPrepareTrigger(Trigger trigger) {
        return trigger == Trigger.BOOT || trigger == Trigger.RESTART || trigger == Trigger.USER_UNLOCKED
                || trigger == Trigger.SCREEN_ON || trigger == Trigger.ACC_ON || trigger == Trigger.HOME_RESUME
                || trigger == Trigger.STORAGE_MOUNT;
    }
    private long bootCount() {
        try { return Settings.Global.getInt(context.getContentResolver(), Settings.Global.BOOT_COUNT, -1); }
        catch (RuntimeException unavailable) { return -1L; }
    }
    // Legacy command fallback remains background-only and keeps its original caller deadline.
    void prepareForPlay(String pkg, long deadlineElapsedMs) {
        if (!destroyed && deadlineElapsedMs > SystemClock.elapsedRealtime()
                && pkg.equals(MediaEngineSelector.configuredPackage(context, MediaSourceKey.MUSIC)))
            Ts18LauncherApplication.mediaSources(context).warm(pkg);
    }
    void onExplicitSource(String pkg) { if (staging != null && !staging.serves(pkg)) staging.cancel(); }
    // Android can briefly keep two HOME Activities. The resumed one owns the
    // controller and mask as a pair. A late pause or destroy must not unbind it.
    void onHomeResumed(Activity activity, NavigationHook hook, LoaderUi ui) {
        if (destroyed) return;
        boolean changed = homeHost.get() != activity || navigation != hook || loaderUi != ui;
        boolean newHomeResume = !homeResumed || changed;
        if (changed) {
            detachHome();
            homeHost = new java.lang.ref.WeakReference<>(activity);
            navigation = hook;
            loaderUi = ui;
            if (loaderUi != null) loaderUi.hide();
            navigationBoundary = "not observed";
        }
        if (newHomeResume && staging == null && !internalHomePause) {
            yielded = false;
            if (!policy.record(Source.MUSIC).activityLaunchAccepted) automaticMusicAttempted = false;
        }
        internalHomePause = false;
        homeResumed = true;
        if (initialAdmission != null) { main.removeCallbacks(initialAdmission); initialAdmission = null; }
        onTrigger(Trigger.HOME_RESUME);
    }
    private void resetMapGrace() {
        main.removeCallbacks(reconsiderMusic);
        mapGraceUsed = false;
        waitingForMap = false;
    }
    boolean isHomeResumed() { return homeResumed; }
    void onHomePaused(Activity host) {
        if (homeHost.get() != host) return;
        resetMapGrace();
        internalHomePause = staging != null;
        homeResumed = false;
    }
    void onHomeDestroyed(Activity host) {
        if (homeHost.get() == host) detachHome();
    }
    private void detachHome() {
        homeResumed = false;
        internalHomePause = false;
        homeHost.clear();
        resetMapGrace();
        if (staging != null) staging.cancel();
        if (loaderUi != null) loaderUi.hide();
        loaderUi = null;
        navigation = null;
    }
    // A refused browser connection can precede either first layout or window focus.
    // Neither transition publishes another media state. Reconsider only the current
    // host, without clearing input yield, re-binding, or resetting the attempt budget.
    void onHomePresentationAvailable(Activity host) {
        if (homeHost.get() != host || !homeResumed || destroyed) return;
        main.post(() -> {
            if (homeHost.get() == host) tryAutomaticMusicRecovery();
        });
    }
    void onScreenOff() {
        resetMapGrace();
        yielded = true; screenOff = true;
        if (initialAdmission != null) { main.removeCallbacks(initialAdmission); initialAdmission = null; }
        for (MediaSourceKey key : MediaSourceKey.values()) cancelRecovery(key);
        if (staging != null) staging.cancel();
    }
    void noteUserInteraction() { noteUserInteraction("unspecified"); }
    /** cause names the input boundary (touch, key:CODE, back, music, ...); diagnostics only. */
    void noteUserInteraction(String cause) {
        // Only actual input dispatch or an explicit UI action reaches this method.
        yielded = true;
        if (navigation != null) navigation.cancelAutomaticColdStart(cause);
        // Do not cancel the existing service-only transaction on ACTION_DOWN;
        // the click may join it. Suspend only an unadmitted passive launch.
        if (staging != null) staging.noteOperatorInput();
        StartupTimeline.mark("home.first_input");
    }
    void noteExternalNavigation() { noteExternalNavigation("external"); }
    void noteExternalNavigation(String cause) {
        yielded = true;
        if (staging != null) staging.cancel();
        if (navigation != null) navigation.cancelAutomaticColdStart(cause);
    }
    void reportNavigation(NavigationHook owner, boolean success, String boundary) {
        if (destroyed || owner == null || navigation != owner) return;
        navigationBoundary = boundary;
        if (success) StartupTimeline.mark("nav.window.verified", boundary);
        // Navigation reports from inside its own transition. Re-check the live
        // Activity, focus and current session after the controller returns.
        if (mapGraceUsed && !automaticMusicAttempted && !destroyed) {
            main.removeCallbacks(reconsiderMusic);
            main.post(reconsiderMusic);
        }
    }
    String summary() {
        return "Background startup epoch=" + epoch + " navigation=" + navigationBoundary
                + "\n" + Ts18LauncherApplication.mediaFacade(context).state(MediaSourceKey.MUSIC).availability
                + " / " + Ts18LauncherApplication.mediaFacade(context).state(MediaSourceKey.RADIO).availability;
    }
    Mode mode() { return Mode.AUTOMATIC_FALLBACK; }
    boolean dismissLoader() { if (staging != null) { staging.cancel(); return true; } if (loaderUi != null) loaderUi.hide(); return false; }
    void destroy() { destroyed = true; detachHome(); main.removeCallbacksAndMessages(null); }
}
