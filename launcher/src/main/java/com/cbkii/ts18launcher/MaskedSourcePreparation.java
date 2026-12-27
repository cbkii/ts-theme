package com.cbkii.ts18launcher;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import com.cbkii.ts18launcher.media.MediaSourceKey;
import com.cbkii.ts18launcher.media.MediaSourceState;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Consumer;

/** One operator-authorised, bounded closed-app transaction. No playback or tuner commands. */
final class MaskedSourcePreparation {
    private final Activity home;
    private final StartupReadinessCoordinator.LoaderUi loader;
    private final StartupReadinessCoordinator.NavigationHook navigation;
    private final Runnable released;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "ts18-source-staging"); t.setDaemon(true); return t;
    });
    private final java.util.List<Consumer<Boolean>> completions = new java.util.ArrayList<>();
    private String pkg, launchEntry, resumedEntry;
    private MediaSourceKey key;
    private long deadline;
    private int sourceTask;
    private volatile boolean ended, cancelRequested, mapParked;
    private enum Authority { AUTOMATIC, USER_JOINED, CANCELLED }
    private volatile Authority authority = Authority.USER_JOINED;
    private volatile boolean operatorInput;
    private boolean awaitingOperator;
    private boolean dispatched, restoring, launchInFlight, presentationLeased;

    MaskedSourcePreparation(Activity home, StartupReadinessCoordinator.LoaderUi loader,
            StartupReadinessCoordinator.NavigationHook navigation, Runnable released) {
        this.home = home; this.loader = loader; this.navigation = navigation; this.released = released;
    }

    /** An automatic (not user-requested) transaction: it must not take focus from a focused map. */
    void automatic() { authority = Authority.AUTOMATIC; }

    void begin(String packageName, long until, Consumer<Boolean> done) {
        completions.add(done); pkg = packageName;
        deadline = Math.min(until, SystemClock.elapsedRealtime() + 12000L);
        boolean music = "com.tw.media".equals(pkg);
        key = music ? MediaSourceKey.MUSIC : MediaSourceKey.RADIO;
        if ((!music && !"com.navimods.radio".equals(pkg)) || home.isFinishing() || home.isDestroyed()
                || !CompactStartupClient.automaticAllowed(home) || !loader.canMask()
                || deadline - SystemClock.elapsedRealtime() < 2000L) { finish(false); return; }
        try {
            // Auxio's ordinary launcher alias may autoplay. Only its capability-checked,
            // non-exported prepare-only entry is safe for this root-owned transaction.
            if (music && !AuxioPreparationContract.supported(home)) { finish(false); return; }
            Intent entry = music ? null : home.getPackageManager().getLaunchIntentForPackage(pkg);
            ComponentName component = music ? ComponentName.unflattenFromString(AuxioPreparationContract.COMPONENT)
                    : entry == null ? null : entry.getComponent();
            if (component == null) { finish(false); return; }
            ActivityInfo info = home.getPackageManager().getActivityInfo(component, 0);
            if (!info.enabled || (!music && !info.exported) || !pkg.equals(info.packageName)) { finish(false); return; }
            launchEntry = component.flattenToString();
            resumedEntry = music ? pkg + "/org.oxycblt.auxio.MainActivity"
                    : new ComponentName(pkg, info.targetActivity == null ? info.name : info.targetActivity).flattenToString();
        } catch (android.content.pm.PackageManager.NameNotFoundException | RuntimeException unavailable) {
            finish(false); return;
        }
        main.postDelayed(this::cancel, Math.max(1L, deadline - SystemClock.elapsedRealtime()));
        if (navigation != null) {
            presentationLeased = navigation.acquirePresentationLease(this);
            if (!presentationLeased) { finish(false); return; }
        }
        awaitNavigation();
    }

    private void awaitNavigation() {
        if (ended || cancelRequested) return;
        if (passiveYielded()) { awaitingOperator = true; return; }
        awaitingOperator = false;
        // Do not cancel/replay an already accepted map transaction to get a staging slot.
        if (navigation != null && navigation.busy()) {
            main.postDelayed(this::awaitNavigation, 250L); return;
        }
        loader.render(key == MediaSourceKey.MUSIC ? "Preparing Music…"
                : home.getString(R.string.startup_radio_preparing), true);
        loader.mask(true);
        loader.whenMaskDrawn(() -> {
            String drawnTitle = StartupMaskFocus.activeTitle;
            if (ended || !loader.ownsMask() || !loader.canMask() || !StartupMaskFocus.validTitle(drawnTitle)) {
                finish(false); return;
            }
            if (passiveYielded()) { deferPassiveAdmission(); return; }
            // Browser recovery may finish while the mask is drawing. Do not move a
            // task just to prepare a session that can already serve the dashboard.
            if (authority == Authority.AUTOMATIC && key == MediaSourceKey.MUSIC) {
                MediaSourceState latest = Ts18LauncherApplication.mediaFacade(home).state(key);
                if (latest.live() && pkg.equals(latest.packageName) && StartupReadinessCoordinator.ready(latest)) {
                    finish(true);
                    return;
                }
            }
            launchInFlight = true;
            io.execute(() -> {
                if (ended || cancelRequested) { postLaunchFailed(); return; }
                if (passiveYielded()) { main.post(this::deferPassiveAdmission); return; }
                NavigationHelperResult before = observe(deadline);
                if (!valid(before)) { postLaunchFailed(); return; }
                if (before.taskId != home.getTaskId()) {
                    if (navigation == null || before.taskId != navigation.taskId()
                            || !before.component.equals("app.organicmaps.incar/app.organicmaps.MwmActivity")) {
                        postLaunchFailed(); return;
                    }
                    // The driver is using the map: automatic preparation waits for a later epoch.
                    if (authority != Authority.USER_JOINED) { postLaunchFailed(); return; }
                    NavigationHelperResult parked = RootTaskSession.get(home).runCurrent(deadline,
                            "return-home", user(), "app.organicmaps.incar", Integer.toString(before.taskId),
                            home.getPackageName(), Integer.toString(home.getTaskId()));
                    if (parked == null || !parked.success) { postLaunchFailed(); return; }
                    mapParked = true;
                } else if (!homeComponent(before.component)) { postLaunchFailed(); return; }
                if (ended || cancelRequested || !drawnTitle.equals(StartupMaskFocus.activeTitle)) {
                    postLaunchFailed(); return;
                }
                if (passiveYielded()) { main.post(this::deferPassiveAdmission); return; }
                NavigationRootHelper helper = new NavigationRootHelper(home);
                helper.setDeadline(deadline);
                // Check the volatile attachment token without reading Views on the worker.
                helper.setSourceAdmission(() -> !ended && !cancelRequested && !passiveYielded()
                        && drawnTitle.equals(StartupMaskFocus.activeTitle)
                        && SystemClock.elapsedRealtime() < deadline);
                NavigationHelperResult launch = helper.run("startup-source", pkg, launchEntry,
                        home.getPackageName(), Integer.toString(home.getTaskId()));
                if ("STALE_PRESENTATION".equals(launch.code) && passiveYielded()) {
                    main.post(this::deferPassiveAdmission);
                    return;
                }
                main.post(() -> {
                    launchInFlight = false;
                    if (ended) return;
                    // An uncertain accepted launch is never replayed through another method.
                    dispatched = launch.success || "STARTUP_SOURCE_UNCERTAIN".equals(launch.code)
                            || "PHASE_TIMEOUT".equals(launch.code);
                    // A service-only Music entry may already have finished at HOME even
                    // when the shell's admission receipt timed out. Observe that one
                    // accepted/uncertain operation under its ORIGINAL deadline. Never
                    // repeat the launch or extend the driver's command budget.
                    boolean observeUncertainMusic = key == MediaSourceKey.MUSIC && dispatched
                            && SystemClock.elapsedRealtime() < deadline;
                    if (cancelRequested || (!launch.success && !observeUncertainMusic)) {
                        cleanupAfterLaunch(); return;
                    }
                    if (!launch.success)
                        MediaEventTrace.record("startup-loader", "observe-uncertain", launch.code);
                    Ts18LauncherApplication.mediaFacade(home).afterActivityPreparation(key, pkg);
                    observeSource();
                });
            });
        });
    }

    private void observeSource() {
        if (ended || restoring) return;
        if (home.isFinishing() || home.isDestroyed() || !loader.ownsMask() || !loader.canMask()
                || !pkg.equals(MediaEngineSelector.configuredPackage(home, key))) {
            cancel(); return;
        }
        Ts18LauncherApplication.mediaFacade(home).refresh();
        io.execute(() -> {
            NavigationHelperResult foreground = observe(deadline);
            main.post(() -> {
                if (ended || cancelRequested || restoring) return;
                if (valid(foreground)) {
                    boolean stillHome = foreground.taskId == home.getTaskId() && homeComponent(foreground.component);
                    if (key == MediaSourceKey.MUSIC && launchEntry.equals(foreground.component)) {
                        // A prepare-only entry may finish without opening any Music UI.
                        // Wait for its owned transition; it is not a permission screen.
                        if (SystemClock.elapsedRealtime() >= deadline) cancel();
                        else main.postDelayed(this::observeSource, 100L);
                        return;
                    }
                    if (!stillHome && !resumedEntry.equals(foreground.component)) {
                        // Preserve login/settings/permission flows instead of hiding or dismissing them.
                        finish(false); return;
                    }
                    if (!stillHome) sourceTask = foreground.taskId;
                    MediaSourceState source = Ts18LauncherApplication.mediaFacade(home).state(key);
                    if ((!stillHome || key == MediaSourceKey.MUSIC)
                            && source.live() && pkg.equals(source.packageName)
                            && (key == MediaSourceKey.MUSIC ? StartupReadinessCoordinator.ready(source)
                                : source.playing() || (source.actions & (android.media.session.PlaybackState.ACTION_PLAY
                                    | android.media.session.PlaybackState.ACTION_PLAY_PAUSE)) != 0L)) {
                        // The service-only entry can return HOME before a foreground sample.
                        // Do not require MainActivity or mutate an already-correct HOME task.
                        if (stillHome) verifyHomeSession(source);
                        else restoreHome(source);
                        return;
                    }
                }
                if (SystemClock.elapsedRealtime() >= deadline) cancel();
                else main.postDelayed(this::observeSource, 500L);
            });
        });
    }

    private void restoreHome(MediaSourceState source) {
        restoring = true;
        io.execute(() -> {
            NavigationHelperResult returned = returnHome(deadline);
            main.post(() -> {
                if (ended) return;
                if (returned == null || !returned.success) { finish(false); return; }
                verifyHomeSession(source);
            });
        });
    }

    /** Re-read HOME and the source token after source onStop/finish has settled. */
    private void verifyHomeSession(MediaSourceState source) {
        restoring = true;
        main.postDelayed(() -> io.execute(() -> {
            NavigationHelperResult focused = observe(deadline);
            main.post(() -> {
                if (ended) return;
                MediaSourceState after = Ts18LauncherApplication.mediaFacade(home).state(key);
                boolean survived = after.live() && pkg.equals(after.packageName)
                        && source.sessionIdentity != null && source.sessionIdentity.equals(after.sessionIdentity);
                finish(!cancelRequested && SystemClock.elapsedRealtime() < deadline && survived
                        && valid(focused) && focused.taskId == home.getTaskId()
                        && homeComponent(focused.component));
            });
        }), 300L);
    }

    boolean launchAdmittedOrUncertain() { return dispatched; }

    boolean serves(String packageName) { return !ended && !cancelRequested && packageName.equals(pkg); }
    // ACTION_DOWN is not an action selection. Keep the already admitted preparation
    // available for the subsequent same-source click. External navigation, dismissal,
    // screen-off and incompatible explicit source requests cancel separately.
    void noteOperatorInput() { operatorInput = true; }
    private boolean passiveYielded() { return operatorInput && authority == Authority.AUTOMATIC; }

    private void deferPassiveAdmission() {
        launchInFlight = false;
        if (ended) return;
        if (cancelRequested) { cleanupAfterLaunch(); return; }
        // No source launch was admitted. Release the opaque mask while waiting for
        // an actual same-source action; the original deadline still owns cleanup.
        loader.hide();
        awaitingOperator = true;
        if (!passiveYielded()) awaitNavigation();
    }

    void join(Consumer<Boolean> callback) {
        if (!ended && !cancelRequested) {
            authority = Authority.USER_JOINED;
            completions.add(callback);
            if (awaitingOperator) awaitNavigation();
        }
    }

    private void postLaunchFailed() { main.post(() -> { launchInFlight = false; cleanupAfterLaunch(); }); }

    void cancel() {
        if (ended) return;
        cancelRequested = true;
        authority = Authority.CANCELLED;
        // Keep the mask until an in-flight launch has reached its bounded outcome.
        if (launchInFlight) return;
        if (restoring) return;
        cleanupAfterLaunch();
    }

    private void cleanupAfterLaunch() {
        if (ended) return;
        restoring = true;
        // Cleanup may restore only the exact source task observed in this transaction.
        // A foreign/permission Activity is never moved out of the way.
        if (dispatched) {
            io.execute(() -> {
                long cleanupUntil = SystemClock.elapsedRealtime() + 1500L;
                NavigationHelperResult current = observe(cleanupUntil);
                if (valid(current) && resumedEntry.equals(current.component)) {
                    sourceTask = current.taskId;
                    returnHome(cleanupUntil);
                }
                postFinish(false);
            });
        } else finish(false);
    }

    private NavigationHelperResult returnHome(long until) {
        return RootTaskSession.get(home).runCurrent(until, "startup-home", user(), pkg, resumedEntry,
                Integer.toString(sourceTask), home.getPackageName(), Integer.toString(home.getTaskId()));
    }

    private NavigationHelperResult observe(long until) {
        return RootTaskSession.get(home).runCurrent(Math.min(until, SystemClock.elapsedRealtime() + 2000L), "observe", user());
    }

    private static boolean valid(NavigationHelperResult result) {
        return result != null && result.success && result.taskId > 0 && result.userId == AndroidUserId.current();
    }
    private static boolean homeComponent(String component) {
        return "com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity".equals(component)
                || "com.cbkii.ts18launcher/com.cbkii.ts18launcher.HomeAlias".equals(component);
    }
    private static String user() { return Integer.toString(AndroidUserId.current()); }
    private void postFinish(boolean ready) { main.post(() -> finish(ready)); }

    private void finish(boolean ready) {
        if (ended) return;
        ended = true;
        main.removeCallbacksAndMessages(null);
        loader.hide();
        // Only the acquiring transaction can release the lease. Invalidate the old
        // presentation before continuing, including a pending goal with no task yet.
        if (navigation != null && presentationLeased)
            navigation.releasePresentationLease(this, mapParked || dispatched);
        io.shutdown();
        released.run();
        MediaEventTrace.record("startup-loader", ready ? "background-ready" : "released", pkg);
        java.util.List<Consumer<Boolean>> done = new java.util.ArrayList<>(completions);
        completions.clear();
        for (Consumer<Boolean> callback : done) if (callback != null) callback.accept(ready);
    }
}
