package com.cbkii.ts18launcher.media.direct;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import android.media.session.PlaybackState;
import com.cbkii.ts18launcher.media.MediaCommandResult;
import com.cbkii.ts18launcher.media.MediaCommandResult.Outcome;
import com.cbkii.ts18launcher.media.MediaSourceKey;
import com.cbkii.ts18launcher.media.MediaUserAction;
import com.cbkii.ts18launcher.media.direct.DirectTestKit.FakeSession;
import com.cbkii.ts18launcher.media.direct.DirectTestKit.FakeSource;
import com.cbkii.ts18launcher.media.direct.DirectTestKit.ManualClock;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import org.junit.Before;
import org.junit.Test;

/**
 * F11 transport acknowledgement contract. An ACKNOWLEDGED skip means the owning session was
 * observed to commit the requested kind of change; it is observational, not proof of causation,
 * and it only settles pending state: it never authorises another dispatch.
 */
public class DirectTransportAcknowledgementTest {
    private static final String AUXIO = "com.tw.media";

    private FakeSource source;
    private ManualClock clock;
    private DirectSourceMediaBackend backend;
    private FakeSession music;

    @Before public void setUp() {
        source = new FakeSource();
        clock = new ManualClock();
        backend = new DirectSourceMediaBackend(source, clock, new DirectSourceMediaBackend.Host() {
            @Override public String appLabel(String packageName) { return packageName; }
            @Override public void trace(String event, String detail) { }
        });
        music = new FakeSession("t1", AUXIO).state(PlaybackState.STATE_PLAYING).item("a", "A", "Artist");
        source.sessions.add(music);
    }

    private List<MediaCommandResult> tap(MediaUserAction action) {
        List<MediaCommandResult> results = new ArrayList<>();
        backend.command(MediaSourceKey.MUSIC, AUXIO, action, results::add);
        return results;
    }

    @Test public void thirtySequentialNextsEachDispatchOnceAndAreEachAcknowledgedByTheirOwnChange() {
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        for (int i = 1; i <= 30; i++) {
            List<MediaCommandResult> results = tap(MediaUserAction.NEXT);
            music.item("item-" + i, "Song " + i, "Artist").emit();
            assertEquals(1, results.size());
            assertEquals(Outcome.ACKNOWLEDGED, results.get(0).outcome);
        }
        assertEquals(30, music.dispatched.size());
        assertEquals("Song 30", backend.state(MediaSourceKey.MUSIC).title);
    }

    @Test public void nextThenPreviousAreSettledInDispatchOrder() {
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        List<MediaCommandResult> next = tap(MediaUserAction.NEXT);
        List<MediaCommandResult> previous = tap(MediaUserAction.PREVIOUS);
        assertEquals(Arrays.asList(DirectOperation.NEXT, DirectOperation.PREVIOUS), music.dispatched);

        music.item("b", "B", "Artist").emit();
        assertEquals("the first observed replacement settles the oldest skip only", 1, next.size());
        assertTrue(previous.isEmpty());

        music.item("a", "A", "Artist").emit();
        assertEquals(Outcome.ACKNOWLEDGED, next.get(0).outcome);
        assertEquals(Outcome.ACKNOWLEDGED, previous.get(0).outcome);
        assertEquals(2, music.dispatched.size());
    }

    @Test public void naturalTrackChangeDuringNextIsAcknowledgedObservationallyAndNeverReplayed() {
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        List<MediaCommandResult> results = tap(MediaUserAction.NEXT);
        // The track ends naturally before the source acts on Next: the launcher cannot tell the
        // difference and records the observed commit, but nothing is dispatched again.
        music.item("b", "B", "Artist").emit();
        music.item("c", "C", "Artist").emit();
        assertEquals(1, results.size());
        assertEquals(Outcome.ACKNOWLEDGED, results.get(0).outcome);
        assertTrue(results.get(0).dispatched);
        assertEquals(Arrays.asList(DirectOperation.NEXT), music.dispatched);
        assertEquals("C", backend.state(MediaSourceKey.MUSIC).title);
    }

    @Test public void metadataPublicationGapIsNotAPrematureAcknowledgement() {
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        List<MediaCommandResult> results = tap(MediaUserAction.NEXT);
        music.item("", "", "").emit();
        assertTrue("no item identity is not a committed item", results.isEmpty());
        music.state(PlaybackState.STATE_BUFFERING).item("b", "", "").emit();
        assertTrue("a buffering item is not yet loaded", results.isEmpty());
        music.state(PlaybackState.STATE_PLAYING).emit();
        assertEquals(Outcome.ACKNOWLEDGED, results.get(0).outcome);
    }

    @Test public void lateChangeAfterExpiryIsAPassiveStateUpdateOnly() {
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        List<MediaCommandResult> results = tap(MediaUserAction.NEXT);
        clock.advanceTo(clock.now + DirectSourceEngine.SKIP_OBSERVE_MS);
        assertEquals(Outcome.SENT_UNCONFIRMED, results.get(0).outcome);

        music.item("b", "B", "Artist").emit();
        assertEquals("no second result for a settled command", 1, results.size());
        assertEquals("never replayed", Arrays.asList(DirectOperation.NEXT), music.dispatched);
        assertEquals("B", backend.state(MediaSourceKey.MUSIC).title);
    }

    @Test public void tokenReplacementRejectsTheOldPendingSkip() {
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        List<MediaCommandResult> results = tap(MediaUserAction.NEXT);
        source.sessions.clear();
        FakeSession replacement = new FakeSession("t2", AUXIO).state(PlaybackState.STATE_PLAYING).item("b", "B", "");
        source.sessions.add(replacement);
        source.changed();
        replacement.emit();
        assertEquals(1, results.size());
        assertTrue(results.get(0).outcome != Outcome.ACKNOWLEDGED);
        assertEquals(Arrays.asList(DirectOperation.NEXT), music.dispatched);
        assertTrue(replacement.dispatched.isEmpty());
    }

    // ---- Previous that restarts the same item --------------------------------------------
    // The launcher acknowledges a same-item Previous only when the item restarts (published
    // position <= 1000 ms, a newer PlaybackState) and the position dropped by >= 1500 ms from
    // the position estimated at dispatch. The source's own 3 s restart-or-previous threshold
    // decides which of the two happens; a different item is acknowledged as a replacement.

    private List<MediaCommandResult> previousAt(long positionAtDispatch, long restartedPosition) {
        music.position(positionAtDispatch, clock.now);
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        List<MediaCommandResult> results = tap(MediaUserAction.PREVIOUS);
        music.position(restartedPosition, clock.now + 100L).emit();
        return results;
    }

    @Test public void previousRestartIsAcknowledgedAtTheDropBoundary() {
        List<MediaCommandResult> results = previousAt(1700L, 200L);
        assertEquals(Outcome.ACKNOWLEDGED, results.get(0).outcome);
    }

    @Test public void previousRestartBelowTheDropBoundaryIsNotAcknowledged() {
        List<MediaCommandResult> results = previousAt(1699L, 200L);
        assertTrue(results.isEmpty());
        clock.expireAll();
        assertEquals(Outcome.SENT_UNCONFIRMED, results.get(0).outcome);
    }

    @Test public void previousToAPositionPastOneSecondIsNotARestart() {
        List<MediaCommandResult> results = previousAt(5000L, 1001L);
        assertTrue(results.isEmpty());
    }

    @Test public void previousAtThreeSecondsRestartingTheItemIsAcknowledged() {
        assertEquals(Outcome.ACKNOWLEDGED, previousAt(3000L, 0L).get(0).outcome);
    }

    @Test public void previousAtThreeSecondsMovingToTheEarlierItemIsAcknowledgedAsAReplacement() {
        music.position(2999L, clock.now);
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        List<MediaCommandResult> results = tap(MediaUserAction.PREVIOUS);
        music.item("z", "Z", "Artist").position(0L, clock.now + 100L).emit();
        assertEquals(Outcome.ACKNOWLEDGED, results.get(0).outcome);
    }

    @Test public void auxioPositionIsExtrapolatedToTheDispatchTime() {
        // Published once at 1000 ms into the track; Previous is tapped 2 s later while playing.
        music.position(1000L, clock.now);
        backend.attach(MediaSourceKey.MUSIC, AUXIO);
        clock.advanceTo(clock.now + 2000L);
        List<MediaCommandResult> results = tap(MediaUserAction.PREVIOUS);
        music.position(100L, clock.now + 100L).emit();
        assertEquals("estimated 3000 ms at dispatch, restarted to 100 ms", Outcome.ACKNOWLEDGED,
                results.get(0).outcome);
    }
}
