package com.cbkii.ts18launcher;

import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.Settings;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.TimeUnit;

/** Preference/evidence observation only. NavigationWindowController retains task authority. */
final class CompactStartupClient {
    private static final Uri URI = Uri.parse("content://app.organicmaps.incar.compact.startup/status");
    static final class Snapshot {
        // A cold preference receipt can authorise acquisition, but is never live
        // provider, task or renderer evidence. Keep compatible for V1 cadence/tests.
        final boolean compatible, enabled, rendererReady, acquisitionEnded, consentOnly;
        final boolean consentKnown, providerAvailable;
        final int task;
        final int width, height;
        final int pid, activityInstance;
        final long sampledAt, presentationGeneration;
        final boolean presentationRequired, presented;
        Snapshot(boolean compatible, boolean enabled, boolean ready, int task) {
            this(compatible, enabled, ready, task, -1, -1);
        }
        Snapshot(boolean compatible, boolean enabled, boolean ready, int task, int width, int height) {
            this(compatible, enabled, ready, task, width, height, -1, -1, -1L, false, false, -1L);
        }
        Snapshot(boolean compatible, boolean enabled, boolean ready, int task, int width, int height,
                int pid, int activityInstance, long sampledAt, boolean required, boolean presented, long generation) {
            this(compatible, enabled, ready, task, width, height, false, false, compatible,
                    pid, activityInstance, sampledAt, required, presented, generation);
        }
        private Snapshot(boolean compatible, boolean enabled, boolean ready, int task, int width, int height,
                boolean ended, boolean consentOnly, boolean known, int pid, int activityInstance, long sampledAt,
                boolean required, boolean presented, long generation) {
            this.compatible = compatible; this.enabled = enabled; rendererReady = ready; this.task = task;
            this.width = width; this.height = height; this.acquisitionEnded = ended; this.consentOnly = consentOnly;
            consentKnown = known;
            providerAvailable = compatible && !consentOnly;
            this.pid = pid; this.activityInstance = activityInstance; this.sampledAt = sampledAt;
            presentationRequired = required; this.presented = presented; presentationGeneration = generation;
        }
        boolean surfaceMatches(int width, int height) {
            // Maps reports its content area, excluding any task caption/insets. A stale
            // fullscreen surface must not qualify a newly compacted task.
            return providerAvailable && rendererReady && this.width > 0 && this.height > 0
                    && this.width <= width && this.height <= height
                    && (!presentationRequired || presented && presentationGeneration >= 0);
        }

        long automaticExpiry() {
            return consentKnown && enabled && !acquisitionEnded && sampledAt >= 0L
                    ? sampledAt + 8000L : -1L;
        }
        boolean allowsAutomatic(long now) { return sampledAt <= now && now < automaticExpiry(); }

        boolean sameHost(Snapshot other) {
            return other != null && pid > 0 && other.pid == pid
                    && activityInstance != -1 && other.activityInstance == activityInstance;
        }

        /** A query sampled before the verified task mutation is not evidence of its result.
         * For a known resize, a previously presented generation from the same renderer
         * host must not qualify the new surface. Legacy V1 still supplies elapsed_ms. */
        boolean freshFor(Snapshot before, long notBefore, boolean resized) {
            if (notBefore >= 0 && sampledAt < notBefore) return false;
            if (before == null || !resized || before.task != task
                    || !before.presentationRequired || before.presentationGeneration < 0) return true;
            // An established extended peer cannot silently downgrade its proof.
            if (!presentationRequired || presentationGeneration < 0 || pid <= 0 || activityInstance == -1) return false;
            return !sameHost(before) || presentationGeneration > before.presentationGeneration;
        }
        Snapshot withoutConsent() {
            // Retain the last live observation independently of launch consent.
            // A cold-only receipt has no live observation to preserve.
            return providerAvailable
                    ? new Snapshot(compatible, enabled, rendererReady, task, width, height, acquisitionEnded, false, false,
                        pid, activityInstance, sampledAt, presentationRequired, presented, presentationGeneration)
                    : unknown();
        }
        Snapshot ended() { return new Snapshot(compatible, enabled, rendererReady, task, width, height, true, consentOnly, consentKnown,
                pid, activityInstance, sampledAt, presentationRequired, presented, presentationGeneration); }
        static Snapshot consent(boolean enabled) { return new Snapshot(true, enabled, false, -1, -1, -1, false, true, true,
                -1, -1, SystemClock.elapsedRealtime(), false, false, -1L); }
        static Snapshot unknown() { return new Snapshot(false, false, false, -1); }
    }
    private final Context context;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = new java.util.concurrent.ThreadPoolExecutor(
            0, 2, 15L, TimeUnit.SECONDS, new java.util.concurrent.SynchronousQueue<>(), r -> {
                Thread t = new Thread(r, "compact-startup-query"); t.setDaemon(true); return t;
            });
    // A stuck provider Binder call cannot consume the independent cold-consent
    // budget or saturate its executor. No queued root work and no unbounded workers.
    private final ExecutorService coldWorker = new java.util.concurrent.ThreadPoolExecutor(
            0, 1, 15L, TimeUnit.SECONDS, new java.util.concurrent.SynchronousQueue<>(), r -> {
                Thread t = new Thread(r, "compact-startup-consent"); t.setDaemon(true); return t;
            });
    private final java.util.function.Consumer<Snapshot> callback;
    private final android.os.Messenger messenger;
    private java.util.function.IntConsumer homeReturn = task -> { };
    void setHomeReturnCallback(java.util.function.IntConsumer callback) { homeReturn = callback; }
    private boolean busy, closed, dirty, suspended;
    private boolean providerPending, peerInvalidated;
    private Boolean lastAuthenticatedConsent;
    /**
     * UID whose last notification was authenticated. A repeat notification from it only schedules
     * the single-flight refresh, which re-authenticates the peer and provider before reading, so
     * bursts no longer saturate the trust workers (TS18 capture: 7 dropped peer notifications).
     */
    private volatile int trustedPeerUid = -1;
    private int failures;
    private String lastQueryFailure = "";
    private int request;
    private long until;
    private CancellationSignal cancel;
    private Snapshot lastSnapshot = Snapshot.unknown();
    private final Runnable poll = this::pollEvidence;
    private void pollEvidence() {
        if (closed || suspended) return;
        if (SystemClock.elapsedRealtime() < until) refresh();
        else { lastSnapshot = lastSnapshot.ended(); callback.accept(lastSnapshot); }
    }

    CompactStartupClient(Context context, java.util.function.Consumer<Snapshot> callback) {
        this.context = context.getApplicationContext(); this.callback = callback;
        messenger = new android.os.Messenger(new PeerHandler(this));
    }
    private static final class PeerHandler extends Handler {
        private final java.lang.ref.WeakReference<CompactStartupClient> owner;
        PeerHandler(CompactStartupClient client) { super(Looper.getMainLooper()); owner = new java.lang.ref.WeakReference<>(client); }
        @Override public void handleMessage(android.os.Message message) {
            CompactStartupClient client = owner.get();
            if (client != null && !client.closed && message.what == 1)
                client.refreshFromPeer(message.sendingUid);
            else if (client != null && !client.closed && message.what == 2)
                client.returnHomeFromPeer(message.sendingUid, message.arg1, message.arg2);
        }
    }

    private void returnHomeFromPeer(int uid, int task, int boot) {
        if (closed || task <= 0 || boot < 0) return;
        try {
            worker.execute(() -> {
                boolean trusted = CompactStartupPeer.trusted(context, uid)
                        && boot == Settings.Global.getInt(context.getContentResolver(), Settings.Global.BOOT_COUNT, -1);
                if (trusted) main.post(() -> { if (!closed) homeReturn.accept(task); });
            });
        } catch (java.util.concurrent.RejectedExecutionException unavailable) {
            MediaEventTrace.record("compact-startup", "return-auth-unavailable");
        }
    }

    private void refreshFromPeer(int uid) {
        if (closed) return;
        if (uid >= 0 && uid == trustedPeerUid) { peerChanged(); return; }
        try {
            worker.execute(() -> {
                boolean trusted = CompactStartupPeer.trusted(context, uid);
                trustedPeerUid = trusted ? uid : -1;
                if (trusted) main.post(() -> { if (!closed) peerChanged(); });
            });
        } catch (java.util.concurrent.RejectedExecutionException full) {
            MediaEventTrace.record("compact-startup", "peer-auth-saturated");
        }
    }

    private void peerChanged() {
        // Invalidate a cold receipt that raced a newly serving peer or changed
        // preference. An authenticated notification is not itself an ON/OFF answer.
        if (busy) peerInvalidated = true;
        if (lastSnapshot.consentKnown) publish(lastSnapshot.withoutConsent());
        refresh();
    }

    static boolean automaticAllowed(Context context) {
        try {
            android.os.PowerManager power = (android.os.PowerManager) context.getSystemService(Context.POWER_SERVICE);
            android.app.KeyguardManager keyguard = (android.app.KeyguardManager) context.getSystemService(Context.KEYGUARD_SERVICE);
            android.media.AudioManager audio = (android.media.AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
            android.os.UserManager users = (android.os.UserManager) context.getSystemService(Context.USER_SERVICE);
            return android.os.Build.VERSION.SDK_INT == 29 && HomeMode.isDefaultHome(context)
                    && power != null && power.isInteractive() && keyguard != null && !keyguard.isKeyguardLocked()
                    && users != null && users.isUserUnlocked() && audio != null && audio.getMode() == android.media.AudioManager.MODE_NORMAL;
        } catch (RuntimeException unavailable) { return false; }
    }

    void watch() { watch(false); }
    void watch(boolean newAdmission) {
        if (closed) return;
        boolean wasSuspended = suspended;
        suspended = false;
        long now = SystemClock.elapsedRealtime();
        // Visibility/readiness refreshes cannot renew an expired acquisition window.
        if (until == 0L || newAdmission && now >= until) {
            until = now + 45000L;
            failures = 0;
            refresh();
        } else if ((newAdmission || wasSuspended) && now < until) refresh();
    }
    void refresh() {
        if (closed) return;
        if (busy) { dirty = true; return; }
        dirty = false;
        peerInvalidated = false;
        busy = true;
        providerPending = true;
        int token = ++request;
        CancellationSignal signal = new CancellationSignal(); cancel = signal;
        Runnable timeout = () -> {
            if (!closed && busy && request == token && providerPending) {
                MediaEventTrace.record("compact-startup", "query-unavailable", "phase=binder reason=PROBE_TIMEOUT");
                // Drop the provider phase, not the independent cold preference read.
                workerCancel(signal);
                finishProvider(token, Snapshot.unknown());
            }
        };
        main.postDelayed(timeout, 2000L);
        try { worker.execute(() -> {
            Snapshot result = Snapshot.unknown();
            String phase = "package";
            try {
                int uid = context.getPackageManager().getApplicationInfo(CompactStartupPeer.PACKAGE, 0).uid;
                int boot = Settings.Global.getInt(context.getContentResolver(), Settings.Global.BOOT_COUNT, -1);
                boolean peerTrusted = CompactStartupPeer.trusted(context, uid);
                if (!peerTrusted) trustedPeerUid = -1;
                if (peerTrusted && boot >= 0
                        && CompactStartupPeer.ownsProvider(context, "app.organicmaps.incar.compact.startup")) {
                    Uri uri = URI.buildUpon().appendQueryParameter("v", "1")
                            .appendQueryParameter("boot", Integer.toString(boot)).build();
                    android.os.Bundle observation = new android.os.Bundle();
                    observation.putInt("boot", boot);
                    observation.putBinder("observer", messenger.getBinder());
                    MediaEventTrace.record("compact-startup", "acquire", "boot=" + boot
                            + " callerUid=" + android.os.Process.myUid() + " peerUid=" + uid
                            + " user=" + AndroidUserId.current() + " pmAuthority=verified");
                    phase = "observe";
                    try {
                        android.os.Bundle subscribed = context.getContentResolver().call(URI, "observe", "1", observation);
                        if (subscribed == null) MediaEventTrace.record("compact-startup", "observe-null", "provider not acquired");
                    } catch (IllegalArgumentException observerUnavailable) {
                        // Subscription failure is not a consent answer. A separately
                        // authenticated query can still establish the read-only preference.
                        traceFailure(phase, observerUnavailable);
                    }
                    phase = "query";
                    try (Cursor c = context.getContentResolver().query(uri, null, null, null, null, signal)) {
                        if (c == null) MediaEventTrace.record("compact-startup", "cursor-null", "provider not acquired");
                        if (c != null && c.moveToFirst() && number(c, "protocol") == 1
                                && CompactStartupPeer.PACKAGE.equals(c.getString(c.getColumnIndexOrThrow("package")))
                                && number(c, "boot") == boot && number(c, "user") == AndroidUserId.current()
                                && (boot + ":" + AndroidUserId.current() + ":1").equals(c.getString(c.getColumnIndexOrThrow("generation")))) {
                            MediaEventTrace.record("compact-startup", "evidence", "boot=" + boot
                                    + " compatible=1 enabled=" + number(c, "enabled")
                                    + " task=" + number(c, "task") + " stage=" + c.getString(c.getColumnIndexOrThrow("stage"))
                                    + " native=" + number(c, "native") + " attached=" + number(c, "attached")
                                    + " size=" + number(c, "width") + "x" + number(c, "height")
                                    + " resumed=" + number(c, "resumed") + " renderer=" + number(c, "renderer_ready")
                                    + " at=" + SystemClock.elapsedRealtime());
                            result = new Snapshot(true, number(c, "enabled") == 1,
                                    number(c, "renderer_ready") == 1, number(c, "task"), number(c, "width"), number(c, "height"),
                                    number(c, "pid"), optionalInt(c, "activity_instance"), c.getLong(c.getColumnIndexOrThrow("elapsed_ms")),
                                    optionalInt(c, "presentation_required") == 1, optionalInt(c, "presented") == 1,
                                    optionalLong(c, "presentation_generation"));
                        }
                    }
                }
            } catch (android.content.pm.PackageManager.NameNotFoundException | RuntimeException unavailable) {
                traceFailure(phase, unavailable);
            }
            final Snapshot snapshot = signal.isCanceled() ? Snapshot.unknown() : result;
            main.post(() -> {
                main.removeCallbacks(timeout);
                finishProvider(token, snapshot);
            });
        }); } catch (java.util.concurrent.RejectedExecutionException full) {
            main.removeCallbacks(timeout);
            finishProvider(token, Snapshot.unknown());
        }
    }

    private void finishProvider(int token, Snapshot snapshot) {
        if (closed || !busy || request != token || !providerPending) return;
        providerPending = false;
        if (snapshot.providerAvailable) {
            lastQueryFailure = "";
            finishRead(token, peerInvalidated ? snapshot.withoutConsent() : snapshot);
            return;
        }
        // Until a fresh independently authenticated receipt is accepted, no new
        // cold launch is authorised. A prior ON is diagnostic history only.
        if (lastSnapshot.consentKnown || lastSnapshot.rendererReady)
            publish(Snapshot.unknown());
        if (peerInvalidated || SystemClock.elapsedRealtime() >= until) {
            finishRead(token, Snapshot.unknown());
            return;
        }
        Runnable timeout = () -> {
            if (!closed && busy && request == token) {
                MediaEventTrace.record("compact-startup", "cold-consent-unavailable", "phase=consent reason=PROBE_TIMEOUT");
                finishRead(token, Snapshot.unknown());
            }
        };
        main.postDelayed(timeout, Math.min(1500L, until - SystemClock.elapsedRealtime()));
        try {
            coldWorker.execute(() -> {
                Boolean consent = automaticAllowed(context) ? CompactStartupConsent.read(context) : null;
                main.post(() -> {
                    main.removeCallbacks(timeout);
                    if (closed || !busy || request != token) return;
                    finishRead(token, consent != null && !peerInvalidated && SystemClock.elapsedRealtime() < until
                            ? Snapshot.consent(consent) : Snapshot.unknown());
                });
            });
        } catch (java.util.concurrent.RejectedExecutionException full) {
            main.removeCallbacks(timeout);
            finishRead(token, Snapshot.unknown());
        }
    }

    private void finishRead(int token, Snapshot snapshot) {
        if (closed || !busy || request != token) return;
        busy = false;
        publish(snapshot);
        scheduleNext(snapshot);
    }

    private void publish(Snapshot snapshot) {
        if (snapshot.consentKnown) lastAuthenticatedConsent = snapshot.enabled;
        lastSnapshot = SystemClock.elapsedRealtime() >= until ? snapshot.ended() : snapshot;
        MediaEventTrace.record("compact-startup", "accepted-evidence",
                "request=" + request + " consent=" + (snapshot.consentKnown ? (snapshot.enabled ? "ON" : "OFF") : "UNKNOWN")
                + " lastAuthenticated=" + lastAuthenticatedConsent + " provider=" + snapshot.providerAvailable
                + " task=" + snapshot.task + " renderer=" + snapshot.rendererReady
                + " pid=" + snapshot.pid + " activity=" + snapshot.activityInstance
                + " generation=" + snapshot.presentationGeneration + " sampledAt=" + snapshot.sampledAt);
        callback.accept(lastSnapshot);
    }
    private void scheduleNext(Snapshot snapshot) {
        main.removeCallbacks(poll);
        // A consent-only answer means the Maps provider is not serving yet: back off like a
        // failure instead of re-reading consent every 500 ms (TS18 capture: 13 root reads in 8 s).
        failures = snapshot.compatible && !snapshot.consentOnly ? 0 : failures + 1;
        long delay = CompactStartupPollPolicy.delayMs(snapshot.compatible, snapshot.consentOnly, snapshot.rendererReady, failures);
        // The time limit bounds automatic polling. Authenticated lifecycle/preference
        // invalidations remain live after it so disabling startup or losing a surface is seen.
        if (dirty && !suspended) main.post(this::refresh);
        else if (!suspended && delay >= 0L && SystemClock.elapsedRealtime() < until)
            main.postDelayed(poll, Math.min(until - SystemClock.elapsedRealtime(), delay));
    }

    /**
     * HOME is stopped and the navigation owner has nothing outstanding: stop periodic reads.
     * Authenticated peer notifications and explicit refreshes still run; watch() resumes polling.
     */
    void suspendPolling() {
        suspended = true;
        main.removeCallbacks(poll);
    }
    // Cancellation may itself cross Binder; do not block HOME's main thread.
    private void workerCancel(CancellationSignal signal) {
        Thread thread = new Thread(signal::cancel, "compact-query-cancel"); thread.setDaemon(true); thread.start();
    }
    private static int number(Cursor c, String key) { return c.getInt(c.getColumnIndexOrThrow(key)); }
    private static int optionalInt(Cursor c, String key) {
        int column = c.getColumnIndex(key); return column < 0 ? -1 : c.getInt(column);
    }
    private static long optionalLong(Cursor c, String key) {
        int column = c.getColumnIndex(key); return column < 0 || c.isNull(column) ? -1L : c.getLong(column);
    }
    private void traceFailure(String phase, Exception error) {
        String reason = error.getMessage();
        if (reason == null || !reason.matches("AUTH_MISMATCH|PROTOCOL_MISMATCH|BOOT_UNAVAILABLE|BOOT_MISMATCH|USER_LOCKED|OBSERVER_REQUIRED"))
            reason = error instanceof SecurityException ? "AUTH_MISMATCH" : "PROVIDER_UNAVAILABLE";
        String failure = "phase=" + phase + " reason=" + reason + " type=" + error.getClass().getSimpleName();
        if (!failure.equals(lastQueryFailure)) {
            lastQueryFailure = failure;
            MediaEventTrace.record("compact-startup", "query-unavailable", failure);
        }
    }
    void close() {
        if (closed) return;
        closed = true; request++; main.removeCallbacksAndMessages(null);
        if (cancel != null) workerCancel(cancel);
        try { worker.execute(() -> {
            try {
                if (CompactStartupPeer.ownsProvider(context, "app.organicmaps.incar.compact.startup")) {
                    android.os.Bundle observation = new android.os.Bundle();
                    observation.putInt("boot", Settings.Global.getInt(context.getContentResolver(), Settings.Global.BOOT_COUNT, -1));
                    observation.putBinder("observer", messenger.getBinder());
                    context.getContentResolver().call(URI, "unobserve", "1", observation);
                }
            } catch (RuntimeException unavailable) { MediaEventTrace.record("compact-startup", "unsubscribe-unavailable"); }
        }); } catch (java.util.concurrent.RejectedExecutionException full) {
            // The peer holds only a Binder to a weak handler. Cleanup must not block HOME.
            MediaEventTrace.record("compact-startup", "unsubscribe-saturated");
        }
        worker.shutdown();
        coldWorker.shutdown();
    }
}
