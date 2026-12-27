package com.cbkii.ts18launcher.media.direct;

import android.media.session.PlaybackState;

import com.cbkii.ts18launcher.media.MediaBackend;
import com.cbkii.ts18launcher.media.MediaCommandResult;
import com.cbkii.ts18launcher.media.MediaEngine;
import com.cbkii.ts18launcher.media.MediaSourceKey;
import com.cbkii.ts18launcher.media.MediaSourceState;
import com.cbkii.ts18launcher.media.MediaUserAction;

import java.util.ArrayList;
import java.util.List;

/**
 * M2 state machine for one source (Music or Radio). Framework-free and single-threaded.
 *
 * Ownership: exactly one configured package and, within it, exactly one pinned session token.
 * Every command is bound to that token and to the current generation; a reading or callback for
 * any other token, package or generation is ignored. The engine never prepares, launches or
 * foregrounds anything: with no live session it reports that truthfully and dispatches nothing.
 *
 * One tap yields at most one transport dispatch. Play and Pause are resolved to a direction at
 * tap time and then confirmed only by the owning session's own state.
 */
public final class DirectSourceEngine {
    /** Sends one operation to the session identified by a token. False when it could not be sent. */
    public interface Transport {
        boolean dispatch(Object token, DirectOperation operation);
        default boolean dispatchDeadline(Object token, long deadlineElapsedMs) { return false; }
    }

    /** Monotonic time and one-shot timers on the engine's own thread. */
    public interface Clock {
        default long nowMs() { return android.os.SystemClock.elapsedRealtime(); }
        Object schedule(long delayMs, Runnable task);
        void cancel(Object handle);
    }

    /** Driver-facing names. Capabilities come only from what the session advertises. */
    public interface Labels {
        String sourceLabel();
        String appLabel(String packageName);
    }

    /**
     * Source-owned cold start: asks a package that is not running to publish its session through
     * its own exported media service. It must never open an Activity or send a transport command.
     */
    public interface Starter {
        boolean canStart(String packageName);
        default boolean canPreparePassive(String packageName) { return true; }
        /**
         * Begin, or join, one start attempt for the package on behalf of owner. A joined attempt
         * that is still connecting is shared; one that already produced a session is replaced.
         */
        void start(Object owner, String packageName);
        /** The owner's attempt timed out: drop its claim on a connection that never completed. */
        void abandon(Object owner, String packageName);
        /** The owner no longer needs the package: drop its claim, including a live connection. */
        void release(Object owner, String packageName);
    }

    // Stock TW tuner control is limited to an already observed session. A browser
    // declaration alone cannot establish that binding or PREPARE is silent.
    private static final String STOCK_RADIO = "com.tw.radio";

    public static final long COLD_START_MS = 8000L;
    public static final long PLAY_ACK_MS = 5000L;
    public static final long PAUSE_ACK_MS = 2500L;
    public static final long SKIP_OBSERVE_MS = 2000L;
    /** After PREPARE is sent, how long the source has to show a loaded item. */
    public static final long PREPARE_OBSERVE_MS = 5000L;
    /** Primary taps closer than this are one physical press (bounce), not a new intent. */
    public static final long REPEAT_TAP_MS = 400L;
    /**
     * After the source refused a bind, the same bind is not repeated passively, and only once
     * explicitly, until a prerequisite changes (unlock, storage, wake, package) or this long passes.
     */
    public static final long REFUSED_RETRY_MS = 30000L;

    private static final class Pending {
        final long opId;
        final Object token;
        final long generation;
        final DirectOperation operation;
        SessionObservation observationAtDispatch;
        long createdMs;
        final List<MediaBackend.ResultCallback> callbacks = new ArrayList<>();
        Object timer;
        long deadlineElapsedMs;
        Pending(long opId, Object token, long generation, DirectOperation operation, SessionObservation observation) {
            this.opId = opId; this.token = token; this.generation = generation;
            this.operation = operation; this.observationAtDispatch = observation;
        }
    }

    private final MediaSourceKey key;
    private final Transport transport;
    private final Clock clock;
    private final Labels labels;
    private final Starter starter;
    private MediaBackend.StateListener listener;
    private java.util.function.BiConsumer<String, String> operationTrace = (event, detail) -> { };

    private boolean attached;
    private String packageName = "";
    private boolean access;
    private long generation;
    private Object pinnedToken;
    private SessionObservation current;
    /** Playback was positively loaded in this exact session; a paused metadata gap is still warm. */
    private boolean loadedInSession;
    private boolean liveThisEpoch;
    private MediaSourceState.Availability availability = MediaSourceState.Availability.UNCONFIGURED;
    private Pending pendingToggle;
    /** A Play tap waiting for the source's own service to publish a session. Not yet dispatched. */
    private Pending pendingStart;
    /** Deadline of an unconfirmed handover pause, and the exact session it was sent to. */
    private Object handoverPause;
    private Object handoverPauseToken;
    private long handoverPauseGeneration;
    /** Whether the configured package publishes a startable media service; read on membership. */
    private boolean startCapable;
    private boolean connectionFailed;
    /** The last failure was a refusal (not a timeout): repeating the same bind needs new evidence. */
    private boolean refused;
    private long refusedAtMs;
    private long refusedPrerequisiteEpoch;
    private int explicitRetriesSinceRefusal;
    private long prerequisiteEpoch;
    private final List<Pending> pendingSkips = new ArrayList<>();
    /** Passive readiness in progress: token null while binding, the pinned token once sent. */
    private Pending pendingPrepare;
    /** Latest epoch asked for, and the latest epoch already decided (attempted or not needed). */
    private long requestedPrepareEpoch = -1L;
    private long decidedPrepareEpoch = -1L;
    private long nextOpId;
    private MediaSourceState published;

    public DirectSourceEngine(MediaSourceKey key, Transport transport, Clock clock, Labels labels) {
        this(key, transport, clock, labels, null);
    }

    /** starter may be null: the engine then controls already-running sources only. */
    public DirectSourceEngine(MediaSourceKey key, Transport transport, Clock clock, Labels labels,
                              Starter starter) {
        this.key = key; this.transport = transport; this.clock = clock; this.labels = labels;
        this.starter = starter;
    }

    public void setListener(MediaBackend.StateListener listener) { this.listener = listener; }
    void setOperationTrace(java.util.function.BiConsumer<String, String> trace) {
        operationTrace = trace == null ? (event, detail) -> { } : trace;
    }

    private String operationDetail(Pending pending) {
        return key + " op=" + pending.opId + " generation=" + pending.generation
                + " action=" + pending.operation + " created=" + pending.createdMs;
    }

    private boolean dispatchPending(Pending pending, long deadline) {
        operationTrace.accept("operation-dispatch", operationDetail(pending) + " deadline=" + deadline);
        return dispatch(pending.token, pending.operation, deadline);
    }

    public boolean attached() { return attached; }

    public String packageName() { return attached ? packageName : ""; }

    /** Select this engine for the source with the exact configured package. */
    public void attach(String configuredPackage) {
        String next = configuredPackage == null ? "" : configuredPackage;
        if (attached && next.equals(packageName)) return;
        failAllPending(MediaCommandResult.Outcome.SOURCE_LOST, "Source changed");
        endStart(MediaCommandResult.Outcome.SOURCE_LOST, "Source changed");
        cancelPrepare();
        releaseStarter();
        attached = true;
        requestedPrepareEpoch = -1L;
        decidedPrepareEpoch = -1L;
        packageName = next;
        generation++;
        clearHandoverPause();
        pinnedToken = null; current = null; loadedInSession = false; liveThisEpoch = false; published = null;
        startCapable = false;
        connectionFailed = false;
        refused = false;
        explicitRetriesSinceRefusal = 0;
        availability = next.isEmpty() ? MediaSourceState.Availability.UNCONFIGURED
                : MediaSourceState.Availability.NO_SESSION;
    }

    /** Deselect: end pending work without dispatching and publish nothing further. */
    public void detach() {
        if (!attached) return;
        failAllPending(MediaCommandResult.Outcome.FAILED, "Media engine changed");
        endStart(MediaCommandResult.Outcome.FAILED, "Media engine changed");
        cancelPrepare();
        releaseStarter();
        attached = false;
        generation++;
        clearHandoverPause();
        pinnedToken = null; current = null; loadedInSession = false; liveThisEpoch = false; published = null;
        availability = MediaSourceState.Availability.UNCONFIGURED;
    }

    /**
     * The session service failed to answer. That proves nothing about this source: a pinned
     * session keeps working through its own callbacks; otherwise the source is reported unknown.
     */
    public void onMembershipUnknown() {
        if (!attached || packageName.isEmpty() || live() || connectionFailed) return;
        settle(MediaSourceState.Availability.SERVICE_UNAVAILABLE, null);
        tryPassivePrepare();
        publish();
    }

    /** Full membership reading: every live session the listener authority can see right now. */
    public void onSessions(boolean accessGranted, List<SessionObservation> sessions) {
        if (!attached) return;
        access = accessGranted;
        if (packageName.isEmpty()) { settle(MediaSourceState.Availability.UNCONFIGURED, null); return; }
        // One package-manager read per membership change, never per state query or tap.
        startCapable = canStartSource();
        List<SessionObservation> samePackage = new ArrayList<>();
        if (sessions != null) for (SessionObservation session : sessions) {
            if (session != null && session.token != null && packageName.equals(session.packageName)
                    && (accessGranted || session.sourceOwned))
                samePackage.add(session);
        }
        DirectSessionSelector.Selection selection = DirectSessionSelector.select(samePackage, pinnedToken);
        switch (selection.kind) {
            case ONE:
                settle(MediaSourceState.Availability.LIVE, selection.session);
                break;
            case AMBIGUOUS:
                endStart(MediaCommandResult.Outcome.FAILED,
                        labels.appLabel(packageName) + " has several sessions · open it to choose");
                settle(MediaSourceState.Availability.AMBIGUOUS_SOURCE, null);
                break;
            default:
                settle(connectionFailed ? MediaSourceState.Availability.CONNECTION_FAILED
                        : !accessGranted && !startCapable ? MediaSourceState.Availability.PERMISSION_NEEDED
                        : liveThisEpoch ? MediaSourceState.Availability.SOURCE_LOST
                        : MediaSourceState.Availability.NO_SESSION, null);
        }
        tryPassivePrepare();
    }

    /** A state or metadata event from one session. Ignored unless it is the pinned session. */
    public void onSessionChanged(SessionObservation observation) {
        if (!attached || observation == null || pinnedToken == null
                || !pinnedToken.equals(observation.token)
                || !packageName.equals(observation.packageName)) return;
        acceptObservation(observation);
        publish();
    }

    /**
     * One short line for the event trace: what a Play tap would meet right now. It changes only
     * when availability, playback state, the advertised Play action, loaded-ness, the deadline
     * capability or a pending start changes, never with position or track metadata.
     */
    String diagnostic() {
        if (!attached) return "unconfigured";
        boolean live = availability == MediaSourceState.Availability.LIVE && current != null;
        return "avail=" + availability
                + " state=" + (live ? current.nativeState : -1)
                + " play=" + (live && (current.actions & DirectOperation.PLAY.supportingActions()) != 0 ? 1 : 0)
                + " loaded=" + (live && loaded(current) ? 1 : 0)
                + " deadline=" + (live && current.deadlinePlay ? 1 : 0)
                + " owned=" + (live && current.sourceOwned ? 1 : 0)
                + " startable=" + (startable() ? 1 : 0)
                + " starting=" + (pendingStart != null ? 1 : 0)
                + " preparing=" + (pendingPrepare != null ? 1 : 0);
    }

    public MediaSourceState state() {
        if (!attached) {
            return MediaSourceState.unavailable(key, MediaEngine.DIRECT, "",
                    MediaSourceState.Availability.UNCONFIGURED, generation);
        }
        if (availability != MediaSourceState.Availability.LIVE || current == null) {
            return MediaSourceState.unavailable(key, MediaEngine.DIRECT, packageName, availability, generation)
                    .withStart(startable(), pendingStart != null, pendingPrepare != null);
        }
        return MediaSourceState.directLive(key, packageName, current.nativeState, current.actions,
                current.token, current.itemId, current.title, current.subtitle, generation,
                pendingStart != null, pendingPrepare != null,
                pendingToggle != null && pendingToggle.operation == DirectOperation.PLAY);
    }

    public boolean playing(String expectedPackage) {
        return attached && packageName.equals(expectedPackage) && live()
                && current.nativeState == PlaybackState.STATE_PLAYING;
    }

    /** Freeze the direction before handover bookkeeping or callbacks can change the session. */
    MediaUserAction resolvePrimary() {
        long now = clock.nowMs();
        if (pendingStart != null && now - pendingStart.createdMs > REPEAT_TAP_MS)
            return MediaUserAction.CANCEL_START;
        if (pendingToggle != null && pendingToggle.operation == DirectOperation.PLAY
                && now - pendingToggle.createdMs > REPEAT_TAP_MS) return MediaUserAction.PAUSE;
        return live() && DirectOperation.resolvePlayPause(current.nativeState) == DirectOperation.PAUSE
                ? MediaUserAction.PAUSE : MediaUserAction.PLAY;
    }

    public void command(String expectedPackage, MediaUserAction action, MediaBackend.ResultCallback callback) {
        commandUntil(expectedPackage, action, Long.MAX_VALUE, callback);
    }

    public void commandUntil(String expectedPackage, MediaUserAction action, long deadlineElapsedMs,
                             MediaBackend.ResultCallback callback) {
        if (deadlineElapsedMs <= clock.nowMs()) { deliver(callback, failed("Play window expired")); return; }
        if (!attached) { deliver(callback, failed("Direct engine is not selected")); return; }
        if (!packageName.equals(expectedPackage)) {
            // The caller is addressing a package this engine does not own. Never redirect.
            deliver(callback, failed(labels.sourceLabel() + " source changed"));
            return;
        }
        if (action == MediaUserAction.PLAY_PAUSE) action = resolvePrimary();
        operationTrace.accept("request", key + " action=" + action + " generation=" + generation
                + " state=" + (live() ? current.nativeState : -1) + " deadline=" + deadlineElapsedMs);
        callback = boundedCallback(callback, deadlineElapsedMs);
        // A deliberate tap supersedes passive readiness; nothing further is sent for it.
        cancelPrepare();
        // A deliberate second primary tap while a cold Play is still owed is a cancel, not a join.
        if (action == MediaUserAction.CANCEL_START) {
            if (pendingStart == null) {
                deliver(callback, failed("No pending Play"));
                return;
            }
            endStart(MediaCommandResult.Outcome.FAILED, "Cancelled by a new tap");
            deliver(callback, new MediaCommandResult(MediaCommandResult.Outcome.ACKNOWLEDGED, "", false, false));
            return;
        }
        MediaCommandResult unavailable = unavailableResult();
        if (unavailable != null) {
            if (action == MediaUserAction.PLAY && startable()) {
                if (pendingStart == null && !bindRetryAdmitted(true)) {
                    deliver(callback, MediaCommandResult.sessionUnavailable(MediaCommandResult.Outcome.FAILED,
                            labels.appLabel(packageName)
                            + " media connection is still unavailable · it will be retried after unlock, storage, wake or HOME return"));
                    return;
                }
                requestStart(callback, deadlineElapsedMs);
                return;
            }
            deliver(callback, unavailable);
            return;
        }

        DirectOperation operation = action == MediaUserAction.PLAY ? DirectOperation.PLAY
                : action == MediaUserAction.NEXT ? DirectOperation.NEXT
                : action == MediaUserAction.PREVIOUS ? DirectOperation.PREVIOUS
                : DirectOperation.PAUSE;
        if (operation == DirectOperation.PAUSE && pendingStart != null)
            endStart(MediaCommandResult.Outcome.FAILED, "Cancelled by a new tap");
        if (operation.directional() && pendingToggle != null) {
            // Repeated requests for the same direction join the one dispatch. An opposite
            // direction is a new user intent and must not be swallowed by the old ack window.
            if (pendingToggle.operation == operation) {
                if (callback != null) pendingToggle.callbacks.add(callback);
                return;
            }
            finish(pendingToggle, new MediaCommandResult(MediaCommandResult.Outcome.SENT_UNCONFIRMED,
                    "Superseded by a new playback direction", false, true));
            if (attached && operation == DirectOperation.PAUSE) publish();
        }
        if (operation == DirectOperation.PLAY && (pendingStart != null
                || !canDispatchPlay())) {
            requestStart(callback, deadlineElapsedMs);
            continueStart();
            return;
        }
        long effectiveActions = current.actions;
        if ((effectiveActions & operation.supportingActions()) == 0L) {
            deliver(callback, new MediaCommandResult(MediaCommandResult.Outcome.UNSUPPORTED,
                    labels.appLabel(packageName) + " does not offer " + describe(operation) + " right now",
                    current.nativeState == PlaybackState.STATE_PLAYING, false));
            return;
        }

        Object token = pinnedToken;
        Pending pending = new Pending(++nextOpId, token, generation, operation, current);
        pending.createdMs = clock.nowMs();
        if (callback != null) pending.callbacks.add(callback);
        long deadline = Math.min(deadlineElapsedMs, clock.nowMs() + PLAY_ACK_MS);
        if (!dispatchPending(pending, deadline)) {
            // The session vanished between observation and dispatch. Report it; do not retry.
            deliverAll(pending, new MediaCommandResult(MediaCommandResult.Outcome.SOURCE_LOST,
                    labels.appLabel(packageName) + " stopped responding", false, false));
            return;
        }
        if (operation.directional()) pendingToggle = pending; else pendingSkips.add(pending);
        long window = operation == DirectOperation.PLAY ? PLAY_ACK_MS
                : operation == DirectOperation.PAUSE ? PAUSE_ACK_MS : SKIP_OBSERVE_MS;
        pending.timer = clock.schedule(Math.min(window, Math.max(1L, deadlineElapsedMs - clock.nowMs())),
                () -> onDeadline(pending));
        if (operation == DirectOperation.PLAY) publish();
    }

    /** Cancel only an undispatched user Play; keep healthy browser/session observation intact. */
    public void cancelPendingStart() {
        endStart(MediaCommandResult.Outcome.FAILED, "Superseded by another source");
    }

    /** Source switch: pause once, only when this source is observed playing. */
    public void pauseForHandover() {
        if (!attached || !live() || current.nativeState != PlaybackState.STATE_PLAYING) return;
        if (handoverPause != null && handoverPauseToken == pinnedToken && handoverPauseGeneration == generation) {
            // A handover pause to this exact session is already in flight; never send another.
            return;
        }
        if (pendingToggle != null && pendingToggle.operation == DirectOperation.PAUSE
                && pendingToggle.generation == generation && pendingToggle.token.equals(pinnedToken)) {
            // Preserve the original tap's deadline and acknowledgement.
            return;
        }
        long effectiveActions = current.actions;
        if ((effectiveActions & DirectOperation.PAUSE.supportingActions()) == 0L) return;
        if (pendingToggle != null) {
            finish(pendingToggle, new MediaCommandResult(MediaCommandResult.Outcome.SENT_UNCONFIRMED,
                    "Superseded by a source switch", false, true));
        }
        if (!transport.dispatch(pinnedToken, DirectOperation.PAUSE)) return;
        handoverPauseToken = pinnedToken;
        handoverPauseGeneration = generation;
        Object[] holder = new Object[1];
        holder[0] = clock.schedule(PAUSE_ACK_MS, () -> {
            if (handoverPause == holder[0]) clearHandoverPause();
        });
        handoverPause = holder[0];
    }

    private boolean dispatch(Object token, DirectOperation operation, long deadline) {
        // A source that advertises the bounded protocol receives every launcher Play through it,
        // loaded or not, so no launcher Play can ever start audio after its window.
        if (operation == DirectOperation.PLAY && current.deadlinePlay) {
            return deadline > clock.nowMs() && transport.dispatchDeadline(token, deadline);
        }
        if (operation == DirectOperation.PLAY && !loaded(current) && boundedSource()) return false;
        return transport.dispatch(token, operation);
    }

    private boolean boundedSource() { return "com.tw.media".equals(packageName); }

    private boolean canDispatchPlay() {
        return live() && (current.actions & DirectOperation.PLAY.supportingActions()) != 0L
                && (!boundedSource() || current.deadlinePlay);
    }

    private void clearHandoverPause() {
        if (handoverPause != null) clock.cancel(handoverPause);
        handoverPause = null;
        handoverPauseToken = null;
    }

    private boolean live() {
        return availability == MediaSourceState.Availability.LIVE && current != null && pinnedToken != null;
    }

    private void settle(MediaSourceState.Availability next, SessionObservation session) {
        Object nextToken = session == null ? null : session.token;
        boolean tokenChanged = pinnedToken == null ? nextToken != null : !pinnedToken.equals(nextToken);
        if (tokenChanged) {
            loadedInSession = false;
            // A different (or no) session: nothing in flight may be confirmed by it.
            generation++;
            clearHandoverPause();
            if (pendingToggle != null || !pendingSkips.isEmpty())
                failAllPending(MediaCommandResult.Outcome.SOURCE_LOST,
                        labels.appLabel(packageName) + " session ended");
            if (pendingPrepare != null && (pendingPrepare.token != null || pinnedToken != null)) cancelPrepare();
        }
        pinnedToken = nextToken;
        availability = next;
        if (session != null) {
            connectionFailed = false;
            refused = false;
            liveThisEpoch = true;
        }
        acceptObservation(session);
        publish();
    }

    /** State callbacks and membership snapshots carry the same evidence. */
    private void acceptObservation(SessionObservation observation) {
        SessionObservation before = current;
        current = observation;
        observeSessionOwnership(observation);
        if (observation == null) return;

        // Metadata callbacks can repeat an earlier playback error. A retry has
        // failed only on a transition to ERROR or a later playback timestamp.
        boolean newError = observation.nativeState == PlaybackState.STATE_ERROR
                && (before == null || before.nativeState != PlaybackState.STATE_ERROR
                || (observation.stateUpdatedMs > 0L && observation.stateUpdatedMs > before.stateUpdatedMs));
        if (handoverPause != null && observation.nativeState != PlaybackState.STATE_PLAYING)
            clearHandoverPause();
        Pending prepare = pendingPrepare;
        if (prepare != null && prepare.token != null && prepare.generation == generation
                && prepare.token.equals(observation.token) && (loaded(observation) || newError))
            cancelPrepare();
        // Finish only operations already in flight. A capability first seen in
        // this reading may release a command, but cannot confirm its outcome.
        resolvePending(observation, newError);
        if (current != observation || !live()) return;
        continueStart();
        if (current == observation) continuePrepare();
    }

    /** The source's own service could not publish a session. Ends the waiting Play truthfully. */
    public void onStartFailed(String failedPackage, String reason) {
        if (!attached || !packageName.equals(failedPackage) || live()) return;
        startFailed(reason, true);
    }

    /**
     * Something that can make a refused bind succeed has changed (user unlock, storage mount,
     * wake, package change). Re-read start capability and admit one fresh bind.
     */
    public void onPrerequisitesChanged() {
        if (!attached || packageName.isEmpty()) return;
        prerequisiteEpoch++;
        explicitRetriesSinceRefusal = 0;
        // Live tokens stay authoritative. Membership loss re-reads browser eligibility.
        if (live()) return;
        startCapable = canStartSource();
        // Installing or enabling a browser need not change listener membership. Reconcile
        // that one boundary without erasing a refusal, an ambiguity or a pinned token.
        if (startCapable && availability == MediaSourceState.Availability.PERMISSION_NEEDED)
            availability = liveThisEpoch ? MediaSourceState.Availability.SOURCE_LOST
                    : MediaSourceState.Availability.NO_SESSION;
        else if (!access && !startCapable && availability == MediaSourceState.Availability.NO_SESSION)
            availability = MediaSourceState.Availability.PERMISSION_NEEDED;
        publish();
    }

    /** The readiness scheduler and the bind gate must use the same refusal and clock. */
    public long passiveRetryDelayMs() {
        if (!refused || availability != MediaSourceState.Availability.CONNECTION_FAILED
                || prerequisiteEpoch != refusedPrerequisiteEpoch) return 0L;
        return Math.max(0L, REFUSED_RETRY_MS - (clock.nowMs() - refusedAtMs));
    }

    private boolean bindRetryAdmitted(boolean explicit) {
        if (passiveRetryDelayMs() == 0L) return true;
        if (!explicit || explicitRetriesSinceRefusal > 0) return false;
        explicitRetriesSinceRefusal++;
        return true;
    }

    private void startFailed(String reason, boolean refusal) {
        if (refusal) {
            if (!refused || prerequisiteEpoch != refusedPrerequisiteEpoch) explicitRetriesSinceRefusal = 0;
            refused = true;
            refusedAtMs = clock.nowMs();
            refusedPrerequisiteEpoch = prerequisiteEpoch;
        } else refused = false;
        connectionFailed = true;
        cancelPrepare();
        availability = MediaSourceState.Availability.CONNECTION_FAILED;
        endStart(MediaCommandResult.sessionUnavailable(MediaCommandResult.Outcome.FAILED,
                labels.appLabel(packageName) + " " + reason));
        publish();
    }

    /** True while a Play tap is waiting for the source to publish a session. */
    public boolean starting() { return pendingStart != null; }

    private boolean canStartSource() {
        return !STOCK_RADIO.equals(packageName) && starter != null && starter.canStart(packageName);
    }

    private boolean startable() {
        return startCapable
                && (availability == MediaSourceState.Availability.NO_SESSION
                        || availability == MediaSourceState.Availability.SOURCE_LOST
                        || availability == MediaSourceState.Availability.CONNECTION_FAILED
                        || availability == MediaSourceState.Availability.SERVICE_UNAVAILABLE);
    }

    private void requestStart(MediaBackend.ResultCallback callback, long deadlineElapsedMs) {
        if (pendingStart != null) {
            // Further taps join the one attempt; the source is asked once.
            if (callback != null) pendingStart.callbacks.add(callback);
            return;
        }
        Pending start = new Pending(++nextOpId, null, generation, DirectOperation.PLAY, null);
        start.createdMs = clock.nowMs();
        if (callback != null) start.callbacks.add(callback);
        start.deadlineElapsedMs = Math.min(deadlineElapsedMs, clock.nowMs() + COLD_START_MS);
        pendingStart = start;
        start.timer = clock.schedule(Math.max(1L, start.deadlineElapsedMs - clock.nowMs()), () -> {
            if (pendingStart != start) return;
            start.timer = null;
            // Tear down this owner's claim on the stalled connection so a later tap is a fresh,
            // bounded attempt rather than a wait on the same one.
            if (starter != null) starter.abandon(key, packageName);
            if (!live()) startFailed("media service did not answer in time", false);
            else endStart(MediaCommandResult.Outcome.FAILED,
                    labels.appLabel(packageName) + " did not become ready in time");
        });
        publish();
        if (!live() && starter != null) starter.start(key, packageName);
    }

    /** The awaited session is now pinned: send the one Play the driver asked for. */
    private void continueStart() {
        Pending start = pendingStart;
        if (start == null || !live()) return;
        if (!DirectOperation.PLAY.acknowledgedBy(current.nativeState) && !canDispatchPlay()) return;
        pendingStart = null;
        if (start.timer != null) { clock.cancel(start.timer); start.timer = null; }
        if (DirectOperation.PLAY.acknowledgedBy(current.nativeState)) {
            // The source resumed by itself; there is nothing left to send.
            deliverAll(start, new MediaCommandResult(MediaCommandResult.Outcome.ACKNOWLEDGED, "", true, false));
            return;
        }
        long now = clock.nowMs();
        long deadline = Math.min(start.deadlineElapsedMs, now + PLAY_ACK_MS);
        long remaining = deadline - now;
        if (remaining <= 0L) {
            deliverAll(start, failed("Play window expired · tap again"));
            return;
        }
        Pending play = new Pending(++nextOpId, pinnedToken, generation, DirectOperation.PLAY,
                current);
        play.createdMs = start.createdMs;
        play.callbacks.addAll(start.callbacks);
        if (!dispatchPending(play, deadline)) {
            deliverAll(play, new MediaCommandResult(MediaCommandResult.Outcome.SOURCE_LOST,
                    labels.appLabel(packageName) + " stopped responding", false, false));
            return;
        }
        pendingToggle = play;
        play.timer = clock.schedule(remaining, () -> onDeadline(play));
    }

    /**
     * Passive readiness for one epoch. Uses only the source's own contract: bind its exported
     * media browser if it is not running, then send PREPARE once if it advertises it and has no
     * loaded item. Never Play, never an Activity, never audio focus. One attempt per epoch.
     */
    public void preparePassive(long epoch) {
        if (!attached || epoch <= decidedPrepareEpoch) return;
        requestedPrepareEpoch = Math.max(requestedPrepareEpoch, epoch);
        tryPassivePrepare();
    }

    private void tryPassivePrepare() {
        long epoch = requestedPrepareEpoch;
        if (!attached || epoch <= decidedPrepareEpoch || packageName.isEmpty()) return;
        // Membership and access must be known before anything is decided for this epoch.
        if (!access && !startCapable) return;
        if (pendingStart != null || pendingPrepare != null || pendingToggle != null || !pendingSkips.isEmpty()) return;
        if (availability == MediaSourceState.Availability.AMBIGUOUS_SOURCE
                || availability == MediaSourceState.Availability.SERVICE_UNAVAILABLE && !startCapable) return;
        decidedPrepareEpoch = epoch;
        // A live Radio token does not make PREPARE's tuner/focus side effects safe.
        if (STOCK_RADIO.equals(packageName) || "com.navimods.radio".equals(packageName)) return;
        if (live()) {
            if (loadedInSession || loaded(current) || MediaSourceState.transitioning(current.nativeState)) return;
            if (starter != null && !starter.canPreparePassive(packageName)) return;
            pendingPrepare = new Pending(++nextOpId, null, generation, DirectOperation.PREPARE, null);
            continuePrepare();
            publish();
            return;
        }
        // Check the local refusal deadline before querying the package and unlock state.
        if (!bindRetryAdmitted(false)) return;
        if (!startable() || starter == null || !starter.canPreparePassive(packageName)) return;
        beginPrepareBind();
    }

    /** A different, admitted preparation method has started this app. Retry its browser once. */
    public void reconnectPrepared() {
        if (!attached || live() || starter == null || !startCapable
                || pendingStart != null || pendingPrepare != null) return;
        beginPrepareBind();
    }

    private void beginPrepareBind() {
        Pending prepare = new Pending(++nextOpId, null, generation, DirectOperation.PREPARE, null);
        pendingPrepare = prepare;
        prepare.timer = clock.schedule(COLD_START_MS, () -> {
            if (pendingPrepare != prepare) return;
            prepare.timer = null;
            if (pendingStart == null && starter != null) starter.abandon(key, packageName);
            if (!live()) startFailed("media service did not answer in time", false);
            else endPrepare();
        });
        publish();
        starter.start(key, packageName);
    }

    /** The session is pinned: finish if it is already loaded, else send PREPARE once. */
    private void continuePrepare() {
        Pending prepare = pendingPrepare;
        if (prepare == null || !live() || prepare.token != null) return;
        // Radio was explicitly Activity-prepared; reconnecting may observe it but must not
        // issue PREPARE, which can select the hardware source on this player.
        if ("com.navimods.radio".equals(packageName)) { endPrepare(); return; }
        if (loaded(current) || MediaSourceState.transitioning(current.nativeState)
                || pendingToggle != null || !pendingSkips.isEmpty()) { endPrepare(); return; }
        // Preserve the original timer while a newly published session initialises its actions.
        if (!advertisesPrepare(current)) {
            if (prepare.timer == null) prepare.timer = clock.schedule(PREPARE_OBSERVE_MS, () -> {
                if (pendingPrepare == prepare) endPrepare();
            });
            return;
        }
        if (prepare.timer != null) { clock.cancel(prepare.timer); prepare.timer = null; }
        Pending sent = new Pending(++nextOpId, pinnedToken, generation, DirectOperation.PREPARE, null);
        pendingPrepare = sent;
        if (!transport.dispatch(pinnedToken, DirectOperation.PREPARE)) { endPrepare(); return; }
        sent.timer = clock.schedule(PREPARE_OBSERVE_MS, () -> {
            if (pendingPrepare != sent) return;
            sent.timer = null;
            endPrepare();
        });
    }

    private void endPrepare() {
        if (pendingPrepare == null) return;
        cancelPrepare();
        if (attached) publish();
    }

    /** Stop waiting without sending anything further. The browser link stays with its owners. */
    private void cancelPrepare() {
        Pending prepare = pendingPrepare;
        if (prepare == null) return;
        pendingPrepare = null;
        if (prepare.timer != null) { clock.cancel(prepare.timer); prepare.timer = null; }
    }

    /** True while passive readiness is in progress. */
    public boolean preparing() { return pendingPrepare != null; }

    /** A playable item is loaded: the source's own current item, not just a process or token. */
    static boolean loaded(SessionObservation observation) {
        return observation != null && !observation.itemId.isEmpty()
                && (observation.nativeState == PlaybackState.STATE_PAUSED
                    || observation.nativeState == PlaybackState.STATE_PLAYING);
    }

    private void observeSessionOwnership(SessionObservation observation) {
        if (observation == null || observation.nativeState == PlaybackState.STATE_NONE
                || observation.nativeState == PlaybackState.STATE_STOPPED
                || observation.nativeState == PlaybackState.STATE_ERROR) loadedInSession = false;
        else if (loaded(observation)) loadedInSession = true;
    }

    private static boolean advertisesPrepare(SessionObservation observation) {
        return observation != null && (observation.actions & PlaybackState.ACTION_PREPARE) != 0L;
    }

    private void endStart(MediaCommandResult.Outcome outcome, String message) {
        endStart(new MediaCommandResult(outcome, message, false, false));
    }

    private void endStart(MediaCommandResult result) {
        Pending start = pendingStart;
        if (start == null) return;
        pendingStart = null;
        if (start.timer != null) { clock.cancel(start.timer); start.timer = null; }
        deliverAll(start, result);
        if (attached) publish();
    }

    /** A joining caller owns its deadline, without narrowing an earlier, independently owed Play. */
    private MediaBackend.ResultCallback boundedCallback(MediaBackend.ResultCallback callback, long until) {
        if (callback == null || until == Long.MAX_VALUE) return callback;
        boolean[] delivered = { false };
        Object[] timer = { null };
        MediaBackend.ResultCallback[] relay = { null };
        relay[0] = result -> {
            if (delivered[0]) return;
            delivered[0] = true;
            if (timer[0] != null) clock.cancel(timer[0]);
            if (clock.nowMs() >= until) {
                boolean sent = result.dispatched || pendingToggle != null && pendingToggle.callbacks.contains(relay[0]);
                for (Pending skip : pendingSkips) if (skip.callbacks.contains(relay[0])) sent = true;
                deliver(callback, sent ? new MediaCommandResult(MediaCommandResult.Outcome.SENT_UNCONFIRMED,
                        "Play window expired", false, true) : failed("Play window expired"));
            } else deliver(callback, result);
        };
        timer[0] = clock.schedule(Math.max(1L, until - clock.nowMs()),
                () -> relay[0].onResult(failed("Play window expired")));
        return relay[0];
    }

    private void releaseStarter() {
        if (starter != null && attached && !packageName.isEmpty()) starter.release(key, packageName);
    }

    private void resolvePending(SessionObservation observation, boolean newError) {
        Pending toggle = pendingToggle;
        if (toggle != null && toggle.generation == generation && toggle.token.equals(observation.token)) {
            if (toggle.operation.acknowledgedBy(observation.nativeState)) {
                finish(toggle, new MediaCommandResult(MediaCommandResult.Outcome.ACKNOWLEDGED, "",
                        observation.nativeState == PlaybackState.STATE_PLAYING, true));
            } else if (toggle.operation == DirectOperation.PLAY && newError) {
                finish(toggle, new MediaCommandResult(MediaCommandResult.Outcome.FAILED,
                        labels.appLabel(packageName) + " reported a playback error", false, true));
            }
        }
        if (pendingSkips.isEmpty()) return;
        String item = itemIdentity(observation);
        if (item.isEmpty() || !loaded(observation)) return;
        for (Pending skip : new ArrayList<>(pendingSkips)) {
            if (skip.generation == generation && skip.token.equals(observation.token)
                    && (replacementObserved(skip.observationAtDispatch, observation)
                        || previousRewound(skip, observation))) {
                finish(skip, new MediaCommandResult(MediaCommandResult.Outcome.ACKNOWLEDGED, "",
                        observation.nativeState == PlaybackState.STATE_PLAYING, true));
                // One observed commit cannot acknowledge several rapid dispatches.
                for (Pending later : pendingSkips) {
                    later.observationAtDispatch = observation;
                }
                break;
            }
        }
    }

    private void onDeadline(Pending pending) {
        pending.timer = null;
        if (pending != pendingToggle && !pendingSkips.contains(pending)) return;
        // Sent once and not confirmed in time. Truthful, and never a reason to send again.
        finish(pending, new MediaCommandResult(MediaCommandResult.Outcome.SENT_UNCONFIRMED, "",
                false, true));
        if (attached && pending.operation == DirectOperation.PLAY) publish();
    }

    private void finish(Pending pending, MediaCommandResult result) {
        if (pending == pendingToggle) pendingToggle = null;
        pendingSkips.remove(pending);
        if (pending.timer != null) { clock.cancel(pending.timer); pending.timer = null; }
        deliverAll(pending, result);
    }

    private void failAllPending(MediaCommandResult.Outcome outcome, String message) {
        List<Pending> all = new ArrayList<>(pendingSkips);
        if (pendingToggle != null) all.add(0, pendingToggle);
        for (Pending pending : all) finish(pending, new MediaCommandResult(outcome, message, false, true));
    }

    private MediaCommandResult unavailableResult() {
        // App labels may need a PackageManager read. Successful live commands need no error text.
        if (live()) return null;
        String app = labels.appLabel(packageName);
        switch (availability) {
            case LIVE:
                return failed(app + " has no active session");
            case UNCONFIGURED:
                return failed("No " + labels.sourceLabel().toLowerCase(java.util.Locale.ROOT) + " app configured");
            case PERMISSION_NEEDED:
                return failed("Notification access needed");
            case AMBIGUOUS_SOURCE:
                return failed(app + " has several sessions · open it to choose");
            case CONNECTION_FAILED:
                return MediaCommandResult.sessionUnavailable(MediaCommandResult.Outcome.FAILED,
                        app + " media service connection failed");
            case SOURCE_LOST:
                return MediaCommandResult.sessionUnavailable(MediaCommandResult.Outcome.SOURCE_LOST,
                        app + " playback service stopped");
            case NO_SESSION:
                return MediaCommandResult.sessionUnavailable(MediaCommandResult.Outcome.FAILED,
                        app + " has no connected playback service");
            case SERVICE_UNAVAILABLE:
                return failed("Media service not answering · try again");
            default:
                return failed(app + " has no connected playback service");
        }
    }

    private void publish() {
        MediaSourceState next = state();
        if (published != null && next.samePresentation(published)) return;
        published = next;
        if (listener != null) listener.onMediaSourceStateChanged(next);
    }

    private static String itemIdentity(SessionObservation observation) {
        if (observation == null) return "";
        if (!observation.mediaUri.isEmpty()) return "u:" + observation.mediaUri;
        if (observation.itemId.isEmpty() && observation.title.isEmpty()) return "";
        return observation.itemId.isEmpty()
                ? "t:" + observation.title + "\u0000" + observation.subtitle : "i:" + observation.itemId;
    }

    private static boolean replacementObserved(SessionObservation before, SessionObservation after) {
        if (before == null || itemIdentity(before).isEmpty()) return false;
        if (!before.mediaUri.isEmpty() && !after.mediaUri.isEmpty())
            return !before.mediaUri.equals(after.mediaUri);
        if (!before.itemId.isEmpty() && before.itemId.equals(after.itemId)) return false;
        if (before.mediaUri.isEmpty() != after.mediaUri.isEmpty()) return false;
        // URI/canonical/queue-index promotion and delayed tags are not a different source.
        if (!before.title.isEmpty() && before.title.equals(after.title)
                && before.subtitle.equals(after.subtitle)) return false;
        if (before.itemId.startsWith("queue:") || after.itemId.startsWith("queue:"))
            return !before.title.isEmpty() && !after.title.isEmpty() && !before.title.equals(after.title);
        return !itemIdentity(before).equals(itemIdentity(after));
    }

    private static boolean previousRewound(Pending skip, SessionObservation after) {
        SessionObservation before = skip.observationAtDispatch;
        if (skip.operation != DirectOperation.PREVIOUS || before == null
                || itemIdentity(before).isEmpty() || !itemIdentity(before).equals(itemIdentity(after))
                || after.positionMs < 0L || after.positionMs > 1000L
                || after.stateUpdatedMs <= before.stateUpdatedMs) return false;
        // PlaybackState.position is the position at its last update, not now. A playing source
        // normally publishes once near the start of a track, so extrapolate to the dispatch time.
        long dispatched = estimatedPosition(before, skip.createdMs);
        return dispatched >= 0L && dispatched - after.positionMs >= 1500L;
    }

    /** Matched Auxio 1x position extrapolated to elapsedRealtime; other rates stay unassumed. */
    static long estimatedPosition(SessionObservation observation, long atElapsedMs) {
        if (observation == null || observation.positionMs < 0L) return -1L;
        if (!"com.tw.media".equals(observation.packageName)
                && !"com.tw.media.debug".equals(observation.packageName)) return observation.positionMs;
        if (observation.nativeState != PlaybackState.STATE_PLAYING || observation.stateUpdatedMs <= 0L
                || atElapsedMs <= observation.stateUpdatedMs) return observation.positionMs;
        return observation.positionMs + (atElapsedMs - observation.stateUpdatedMs);
    }

    private static String describe(DirectOperation operation) {
        switch (operation) {
            case PLAY: return "Play";
            case PAUSE: return "Pause";
            case NEXT: return "Next";
            case PREVIOUS: return "Previous";
            default: return "Prepare";
        }
    }

    private static MediaCommandResult failed(String message) {
        return new MediaCommandResult(MediaCommandResult.Outcome.FAILED, message, false, false);
    }

    private static void deliver(MediaBackend.ResultCallback callback, MediaCommandResult result) {
        if (callback != null) callback.onResult(result);
    }

    private void deliverAll(Pending pending, MediaCommandResult result) {
        operationTrace.accept("operation-result", operationDetail(pending)
                + " result=" + result.outcome + " dispatched=" + result.dispatched
                + " elapsed=" + Math.max(0L, clock.nowMs() - pending.createdMs));
        for (MediaBackend.ResultCallback callback : new ArrayList<>(pending.callbacks)) callback.onResult(result);
    }
}
