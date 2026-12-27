"""Run the actual M2 state machine with delayed capabilities and deterministic time."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from test_music_identity import method

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / 'launcher/src/main/java'


class DirectReadinessRuntimeTest(unittest.TestCase):
    def test_pending_play_and_passive_restore_use_callbacks_without_duplicate_dispatch(self):
        if not shutil.which('java') or 'jdk.compiler@' not in subprocess.run(
                ['java', '--list-modules'], capture_output=True, text=True).stdout:
            self.skipTest('JDK unavailable')
        files = {
            'android/os/SystemClock.java': 'package android.os; public class SystemClock {public static long elapsedRealtime(){return 100;}}',
            'android/media/session/PlaybackState.java': '''package android.media.session;
public class PlaybackState {public static final int STATE_NONE=0,STATE_STOPPED=1,STATE_PAUSED=2,STATE_PLAYING=3,STATE_BUFFERING=6,STATE_ERROR=7,STATE_CONNECTING=8,STATE_FAST_FORWARDING=4,STATE_REWINDING=5,STATE_SKIPPING_TO_NEXT=10,STATE_SKIPPING_TO_PREVIOUS=9,STATE_SKIPPING_TO_QUEUE_ITEM=11;
public static final long ACTION_PLAY=4,ACTION_PAUSE=2,ACTION_PLAY_PAUSE=512,ACTION_SKIP_TO_NEXT=32,ACTION_SKIP_TO_PREVIOUS=16,ACTION_PREPARE=16384;}
''',
            'com/cbkii/ts18launcher/media/direct/Harness.java': '''package com.cbkii.ts18launcher.media.direct;
import android.media.session.PlaybackState;import com.cbkii.ts18launcher.media.*;import java.util.*;
public class Harness {
static class Clock implements DirectSourceEngine.Clock {long now=100;List<Runnable> timers=new ArrayList<>();public long nowMs(){return now;}public Object schedule(long d,Runnable r){timers.add(r);return r;}public void cancel(Object o){timers.remove(o);}void expire(){now+=20000;for(Runnable r:new ArrayList<>(timers)){timers.remove(r);r.run();}}}
static class Transport implements DirectSourceEngine.Transport {List<DirectOperation> sent=new ArrayList<>();long deadline;boolean accept=true;public boolean dispatch(Object t,DirectOperation o){sent.add(o);return accept;}public boolean dispatchDeadline(Object t,long d){deadline=d;return dispatch(t,DirectOperation.PLAY);}}
static class Starter implements DirectSourceEngine.Starter {int starts,checks;boolean passive=true,available=true;public boolean canStart(String p){return available;}public boolean canPreparePassive(String p){checks++;return passive;}public void start(Object o,String p){starts++;}public void abandon(Object o,String p){}public void release(Object o,String p){}}
static class Rig {int labelReads;Clock c=new Clock();Transport t=new Transport();Starter s=new Starter();List<MediaCommandResult> results=new ArrayList<>();String pkg;DirectSourceEngine e;Rig(String p){this(p,true);}Rig(String p,boolean withStarter){this(p,withStarter,MediaSourceKey.MUSIC);}Rig(String p,boolean withStarter,MediaSourceKey key){pkg=p;e=new DirectSourceEngine(key,t,c,new DirectSourceEngine.Labels(){public String sourceLabel(){return "Music";}public String appLabel(String p){labelReads++;return p;}},withStarter?s:null);e.attach(p);e.onSessions(false,Collections.emptyList());}SessionObservation state(long actions,boolean deadline,int nativeState,String item){return new SessionObservation("token",pkg,nativeState,actions,item,"cached title","",deadline,true);}void offer(SessionObservation x){e.onSessions(false,Collections.singletonList(x));}void tap(){e.command(pkg,MediaUserAction.PLAY_PAUSE,results::add);}}
static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
public static void main(String[] args){
ActivityHarness.checkFallbacks();
Rig probe=new Rig("com.tw.media");
probe.e.preparePassive(1);
check(probe.s.starts==1 && probe.s.checks==1,"duplicate passive capability checks on one cold bind");
probe.e.onStartFailed(probe.pkg,"connection failed");
probe.c.now+=29000;
probe.e.preparePassive(2);
check(probe.s.starts==1 && probe.s.checks==1,"refusal cooldown did binder work");
probe.e.onPrerequisitesChanged();
probe.e.preparePassive(3);
check(probe.s.starts==2 && probe.s.checks==2,"fresh package did not admit one passive bind");
probe.offer(probe.state(16388,true,2,"restored"));
probe.e.preparePassive(4);
check(probe.s.checks==2 && probe.t.sent.isEmpty(),"restored item was prepared or probed again");
Rig unavailable=new Rig("com.tw.media");
unavailable.s.available=false;
unavailable.e.onSessions(false,Collections.emptyList());
check(unavailable.e.state().availability==MediaSourceState.Availability.PERMISSION_NEEDED,"no browser before install");
unavailable.s.available=true;unavailable.e.onPrerequisitesChanged();
check(unavailable.e.state().startable,"newly installed browser still gated by listener permission");
unavailable.e.preparePassive(1);
check(unavailable.s.starts==1 && unavailable.e.preparing(),"new browser was never bound");
Rig restricted=new Rig("com.tw.media");
restricted.s.passive=false;
restricted.e.preparePassive(1);
check(restricted.s.checks==1 && restricted.s.starts==0,"unsafe cold start");
restricted.offer(restricted.state(16384,true,0,""));
restricted.e.preparePassive(2);
check(restricted.s.checks==2 && restricted.t.sent.isEmpty(),"unsafe live PREPARE");
// A live session can stay PAUSED between dispatch and the first state change.
// The second deliberate tap is already Pause during this interval.
for(MediaSourceKey key: MediaSourceKey.values()){
    boolean aux = key == MediaSourceKey.MUSIC;
    Rig restoring = new Rig(aux ? "com.tw.media" : "com.navimods.radio", true, key);
    List<MediaSourceState> changes = new ArrayList<>();
    restoring.e.setListener(changes::add);
    restoring.offer(restoring.state(6,aux,2,"saved"));
    MediaSourceState prior = restoring.e.state();
    changes.clear();
    restoring.tap();
    check(restoring.labelReads==0,"live success looked up an app label");
    restoring.c.now += DirectSourceEngine.REPEAT_TAP_MS + 1;
    check(restoring.e.resolvePrimary()==MediaUserAction.PAUSE,"deliberate tap no longer Pause");
    check(changes.size()==1 && !prior.samePresentation(changes.get(0)),
          key+" stayed on Play while a second tap would Pause");
    check(!restoring.e.state().playing() && restoring.e.state().nativeState==2,"predicted playback");
    restoring.e.onSessionChanged(restoring.state(6,aux,2,"saved"));
    check(changes.size()==1,"duplicate paused snapshot republished");
    restoring.c.expire();
    check(changes.size()==2 && prior.samePresentation(changes.get(1)),"pending indicator stuck after timeout");
    check(restoring.t.sent.equals(List.of(DirectOperation.PLAY)),"transport replayed");

    // A late PLAY capability can arrive on the previous playback error.
    // The snapshot that permitted dispatch cannot be the result of that Play.
    for(boolean membership : new boolean[]{false,true}){
        Rig retry = new Rig(restoring.pkg, true, key);
        retry.offer(retry.state(0,aux,PlaybackState.STATE_ERROR,"saved"));
        retry.tap();
        SessionObservation advertised = retry.state(6,aux,PlaybackState.STATE_ERROR,"saved");
        if(membership) retry.offer(advertised); else retry.e.onSessionChanged(advertised);
        check(retry.t.sent.equals(List.of(DirectOperation.PLAY)),key+" lost retry");
        check(retry.results.isEmpty() && retry.e.state().playDispatched,
                key+" used the pre-dispatch error as the result of Play");
        retry.e.onSessionChanged(retry.state(6,aux,PlaybackState.STATE_ERROR,"saved"));
        check(retry.results.isEmpty(),key+" stale metadata repetition failed Play");
        retry.e.onSessionChanged(retry.state(6,aux,PlaybackState.STATE_PLAYING,"saved"));
        check(retry.results.size()==1 && retry.results.get(0).playingObserved
                && retry.results.get(0).outcome==MediaCommandResult.Outcome.ACKNOWLEDGED,
                key+" missed recovery");
        retry.c.expire();
        check(retry.t.sent.size()==1 && retry.results.size()==1,key+" replay after recovery");
    }

    // An actual change into ERROR or a newly timestamped ERROR must still fail at once.
    Rig failed = new Rig(restoring.pkg, true, key);
    failed.offer(failed.state(6,aux,PlaybackState.STATE_PAUSED,"saved"));
    failed.tap();
    failed.e.onSessionChanged(failed.state(6,aux,PlaybackState.STATE_ERROR,"saved"));
    check(failed.results.size()==1 && failed.results.get(0).outcome==MediaCommandResult.Outcome.FAILED,
            key+" ignored new error");

    Rig repeated = new Rig(restoring.pkg, true, key);
    repeated.offer(new SessionObservation("token", repeated.pkg, PlaybackState.STATE_ERROR,
            6,"saved","title","",aux,true,"",0,90));
    repeated.tap();
    repeated.offer(new SessionObservation("token", repeated.pkg, PlaybackState.STATE_ERROR,
            6,"saved","updated","",aux,true,"",0,90));
    check(repeated.results.isEmpty(),key+" repeated error ended retry");
    repeated.offer(new SessionObservation("token", repeated.pkg, PlaybackState.STATE_ERROR,
            6,"saved","updated","",aux,true,"",0,110));
    check(repeated.results.size()==1 && repeated.results.get(0).outcome==MediaCommandResult.Outcome.FAILED,
            key+" fresh timestamped error ignored");

    Rig silent = new Rig(restoring.pkg, true, key);
    silent.offer(silent.state(6,aux,PlaybackState.STATE_ERROR,"saved"));
    silent.tap();
    silent.e.onSessionChanged(silent.state(6,aux,PlaybackState.STATE_ERROR,"saved"));
    silent.c.expire();
    check(silent.t.sent.size()==1 && silent.results.size()==1 && !silent.e.state().playDispatched
            && silent.results.get(0).outcome==MediaCommandResult.Outcome.SENT_UNCONFIRMED,
            key+" stale error removed deadline");

    Rig late = new Rig(restoring.pkg, true, key);
    late.offer(late.state(0,aux,0,"saved"));
    late.tap();
    check(late.e.state().starting && !late.e.state().playDispatched,"predicted dispatch");
    late.e.onSessionChanged(late.state(6,aux,2,"saved"));
    check(!late.e.state().starting && late.e.state().playDispatched,"lost pending Play");
    late.e.onSessionChanged(late.state(6,aux,3,"saved"));
    check(!late.e.state().playDispatched && late.e.state().playing(),"stuck after confirmation");
    check(late.t.sent.equals(List.of(DirectOperation.PLAY)),"late capability replayed Play");

    Rig cancel = new Rig(restoring.pkg, true, key);
    cancel.offer(cancel.state(6,aux,2,"saved"));
    cancel.tap();
    cancel.c.now += DirectSourceEngine.REPEAT_TAP_MS + 1;
    cancel.tap();
    check(!cancel.e.state().playDispatched && cancel.t.sent.equals(
            List.of(DirectOperation.PLAY,DirectOperation.PAUSE)),"stuck after deliberate Pause");
}

Rig loading = new Rig("com.tw.media");
loading.offer(loading.state(0,true,PlaybackState.STATE_ERROR,""));
loading.e.preparePassive(1);
loading.e.onSessionChanged(loading.state(PlaybackState.ACTION_PREPARE,true,PlaybackState.STATE_ERROR,""));
check(loading.e.preparing() && loading.t.sent.equals(List.of(DirectOperation.PREPARE)),
        "old error ended PREPARE at dispatch");
loading.offer(loading.state(6,true,PlaybackState.STATE_PAUSED,"restored"));
check(!loading.e.preparing() && loading.c.timers.isEmpty() && loading.t.sent.size()==1,
        "membership did not finish passive readiness on load");

// The stock tuner is session-only even if a new firmware or another resolver
// advertises a service. No cold bind, passive PREPARE or reconnect is safe.
Rig stock=new Rig("com.tw.radio",true,MediaSourceKey.RADIO);
stock.e.onSessions(true, Collections.emptyList());
stock.e.preparePassive(1);
check(stock.s.starts==0 && !stock.e.preparing(), "stock tuner passively bound");
stock.e.onPrerequisitesChanged();
stock.e.reconnectPrepared();
stock.tap();
check(!stock.e.state().startable && stock.s.starts==0 && stock.t.sent.isEmpty()
        && stock.results.size()==1, "cold stock Play started a service");
for(boolean withStarter : new boolean[]{true,false}) {
    Rig live=new Rig("com.tw.radio",withStarter,MediaSourceKey.RADIO);
    live.e.onSessions(true, Collections.singletonList(live.state(16388,false,2,"")));
    live.e.preparePassive(1);
    check(live.t.sent.isEmpty() && !live.e.preparing(), "live stock tuner received passive PREPARE");
    live.tap();
    check(live.t.sent.equals(Collections.singletonList(DirectOperation.PLAY)), "stock session Play lost");
    live.e.onSessionChanged(live.state(6,false,3,"station"));
    check(live.results.size()==1 && live.results.get(0).playingObserved, "stock session ACK lost");
}

Rig cached=new Rig("com.tw.media");cached.offer(cached.state(6,true,2,"raw-cached"));cached.e.commandUntil(cached.pkg,MediaUserAction.PLAY,350,cached.results::add);check(cached.t.deadline==350,"cached paused item escaped bounded HOME Play");
Rig unsupportedCached=new Rig("com.tw.media");unsupportedCached.offer(unsupportedCached.state(6,false,2,"raw-cached"));unsupportedCached.e.commandUntil(unsupportedCached.pkg,MediaUserAction.PLAY,350,unsupportedCached.results::add);check(unsupportedCached.t.sent.isEmpty(),"cached item bypassed missing HOME capability");
Rig r=new Rig("com.tw.media");r.tap();check(r.s.starts==1,"no cold bind");r.offer(r.state(0,false,0,""));check(r.results.isEmpty()&&r.t.sent.isEmpty()&&r.e.state().starting,"initial capability snapshot consumed tap");r.tap();r.e.onSessionChanged(r.state(4,false,0,""));check(r.t.sent.isEmpty(),"Auxio deadline bypassed");r.e.onSessionChanged(r.state(4,true,0,""));check(r.t.sent.equals(Collections.singletonList(DirectOperation.PLAY))&&r.t.deadline>r.c.now,"no one bounded Play");r.e.onSessionChanged(r.state(4,true,3,"song"));check(r.results.size()==2,"joined tap lost");
Rig generic=new Rig("com.navimods.radio");generic.offer(generic.state(4,false,0,""));generic.tap();check(generic.t.sent.equals(Collections.singletonList(DirectOperation.PLAY)),"generic player required Auxio action");
Rig passive=new Rig("com.tw.media");passive.e.preparePassive(1);passive.offer(passive.state(0,true,0,""));check(passive.t.sent.isEmpty()&&passive.e.preparing(),"early state ended PREPARE");passive.e.onSessionChanged(passive.state(16384,true,0,""));check(passive.t.sent.equals(Collections.singletonList(DirectOperation.PREPARE)),"delayed PREPARE absent");passive.e.onSessionChanged(passive.state(16384,true,2,"saved"));check(!passive.e.preparing(),"paused restore not observed");
Rig buffering=new Rig("com.tw.media");buffering.offer(buffering.state(16384,true,6,"saved"));buffering.e.preparePassive(1);check(buffering.t.sent.isEmpty(),"in-flight decoder restoration restarted");
Rig expired=new Rig("com.tw.media");expired.tap();expired.offer(expired.state(0,false,0,""));expired.c.expire();expired.e.onSessionChanged(expired.state(4,true,2,""));check(expired.t.sent.isEmpty()&&expired.results.size()==1,"expired tap revived");
Rig disabled=new Rig("com.navimods.radio");disabled.s.passive=false;disabled.e.preparePassive(1);check(disabled.s.starts==0,"passive Radio selected hardware");disabled.tap();check(disabled.s.starts==1,"user Radio Play could not activate");
Rig liveRadio=new Rig("com.navimods.radio");liveRadio.s.passive=false;liveRadio.offer(liveRadio.state(16384,false,2,""));liveRadio.e.preparePassive(1);check(liveRadio.t.sent.isEmpty(),"live Radio PREPARE selected hardware");
Rig original=new Rig("com.tw.media");original.e.commandUntil(original.pkg,MediaUserAction.PLAY_PAUSE,350,original.results::add);original.c.now=300;original.offer(original.state(4,true,0,""));check(original.t.deadline==350,"continuation extended original Play deadline");
Rig tooLate=new Rig("com.tw.media");tooLate.e.commandUntil(tooLate.pkg,MediaUserAction.PLAY_PAUSE,100,tooLate.results::add);check(tooLate.s.starts==0&&tooLate.t.sent.isEmpty()&&tooLate.results.size()==1,"expired continuation launched source");
Rig explicit=new Rig("com.navimods.radio");explicit.offer(explicit.state(4,false,6,"station"));explicit.e.commandUntil(explicit.pkg,MediaUserAction.PLAY,500,explicit.results::add);check(explicit.t.sent.equals(Collections.singletonList(DirectOperation.PLAY)),"buffering continuation became Pause");
Rig stopped=new Rig("com.tw.media");stopped.offer(stopped.state(4,true,1,"saved"));stopped.tap();check(stopped.t.sent.equals(Collections.singletonList(DirectOperation.PLAY))&&stopped.t.deadline>stopped.c.now,"stopped Auxio did not receive bounded Play");
Rig noStarter=new Rig("com.navimods.radio",false);noStarter.e.onSessions(true,Collections.singletonList(noStarter.state(16384,false,2,"")));noStarter.e.preparePassive(1);check(noStarter.t.sent.isEmpty(),"missing Starter bypassed Radio safety");
Rig replacement=new Rig("com.tw.media");replacement.offer(replacement.state(0,true,0,""));replacement.e.preparePassive(1);check(replacement.e.preparing(),"live capability wait absent");replacement.offer(new SessionObservation("replacement",replacement.pkg,0,16384,"","","",true,true));check(!replacement.e.preparing()&&replacement.t.sent.isEmpty(),"live prepare crossed replaced token");replacement.e.preparePassive(2);check(replacement.t.sent.equals(Collections.singletonList(DirectOperation.PREPARE)),"fresh admission could not prepare replacement");
Rig timedBind=new Rig("com.tw.media");timedBind.e.preparePassive(1);timedBind.c.expire();check(timedBind.e.state().availability==MediaSourceState.Availability.CONNECTION_FAILED&&!timedBind.e.preparing(),"silent bind timeout never offered the alternate method");
Rig unknownStart=new Rig("com.tw.media");unknownStart.e.onMembershipUnknown();check(unknownStart.e.state().startable,"global discovery failure disabled source browser");unknownStart.tap();check(unknownStart.s.starts==1,"no source-owned start while listener unavailable");
Rig refusal=new Rig("com.tw.media");refusal.e.preparePassive(1);check(refusal.e.preparing(),"missing passive bind");refusal.e.onStartFailed(refusal.pkg,"connection failed");check(!refusal.e.preparing(),"failed browser left passive readiness pending");check(refusal.e.state().availability==MediaSourceState.Availability.CONNECTION_FAILED,"browser failure not observable by recovery");refusal.e.onSessions(false,Collections.emptyList());check(refusal.e.state().availability==MediaSourceState.Availability.CONNECTION_FAILED,"membership refresh erased failed admission");refusal.e.onMembershipUnknown();check(refusal.e.state().availability==MediaSourceState.Availability.CONNECTION_FAILED,"global unknown replaced stronger failed bind");refusal.tap();check(refusal.s.starts==2,"explicit Play could not retry failed bind");
Rig interrupt=new Rig("com.tw.media");interrupt.offer(interrupt.state(6,true,2,"saved"));interrupt.tap();interrupt.e.onSessionChanged(interrupt.state(6,true,6,"saved"));interrupt.tap();check(interrupt.t.sent.equals(Arrays.asList(DirectOperation.PLAY,DirectOperation.PAUSE)),"Pause during pending buffering Play was swallowed");interrupt.e.onSessionChanged(interrupt.state(6,true,2,"saved"));check(interrupt.results.size()==2&&!interrupt.results.get(0).playingObserved,"cancelled Play was acknowledged as playback");
Rig override=new Rig("com.tw.media");override.offer(override.state(6,true,6,"saved"));override.tap();override.e.command(override.pkg,MediaUserAction.PLAY,override.results::add);check(override.t.sent.equals(Arrays.asList(DirectOperation.PAUSE,DirectOperation.PLAY)),"opposite intent lost behind pending confirmation");
DirectSessionRegistry.Source broken=new DirectSessionRegistry.Source(){public boolean accessGranted(){return true;}public List<DirectSessionRegistry.Session> activeSessions(){throw new IllegalStateException("binder died");}public void setChangeListener(Runnable x){}};
int[] memberships={0},unknowns={0},watches={0},unwatches={0};List<SessionObservation> seen=new ArrayList<>();
DirectSessionRegistry registry=new DirectSessionRegistry(broken,new DirectSessionRegistry.Sink(){public void onMembership(boolean access,List<SessionObservation> sessions){memberships[0]++;seen.clear();seen.addAll(sessions);}public void onMembershipUnknown(){unknowns[0]++;}public void onSessionChanged(SessionObservation x){}});
registry.start();registry.offer(new DirectSessionRegistry.Session(){public Object token(){return "browser";}public SessionObservation read(){return new SessionObservation("browser","com.tw.media",2,6,"saved","track","artist",true,false);}public void watch(Runnable c,Runnable e){watches[0]++;}public void unwatch(){unwatches[0]++;}public boolean dispatch(DirectOperation op){return true;}});
check(watches[0]==1&&seen.size()==1&&seen.get(0).sourceOwned&&registry.dispatch("browser",DirectOperation.PLAY),"global membership failure blocked valid browser token");registry.withdraw("browser");check(unwatches[0]==1&&seen.isEmpty()&&unknowns[0]>0,"withdrawal retained stale browser authority during discovery failure");registry.stop();
DirectSessionRegistry.Source pendingRead=new DirectSessionRegistry.Source(){public boolean accessGranted(){return true;}public List<DirectSessionRegistry.Session> activeSessions(){throw new IllegalStateException("MEMBERSHIP_READ_PENDING");}public void setChangeListener(Runnable x){}};
int[] pendingUnknowns={0};DirectSessionRegistry pendingRegistry=new DirectSessionRegistry(pendingRead,new DirectSessionRegistry.Sink(){public void onMembership(boolean access,List<SessionObservation> sessions){}public void onMembershipUnknown(){pendingUnknowns[0]++;}public void onSessionChanged(SessionObservation x){}});
pendingRegistry.start();check(pendingUnknowns[0]==0,"first in-flight membership read was reported as discovery failure");pendingRegistry.stop();
System.out.println("PASS M2 delayed actions/capability, joined tap, bounded Auxio, standard Radio, passive restore, no replay");
}}
''',
        }
        activity = (MAIN / 'com/cbkii/ts18launcher/LauncherActivity.java').read_text()
        files['com/cbkii/ts18launcher/media/direct/ActivityHarness.java'] = '''
package com.cbkii.ts18launcher.media.direct;
import com.cbkii.ts18launcher.media.*;
import android.media.session.PlaybackState;
import java.util.*;
import static com.cbkii.ts18launcher.media.direct.Harness.check;

// Exercise the real Activity completion and Direct engine together. A transport
// refusal can happen after the controller has seen a command.
class ActivityHarness {
    static class MediaListenerService {
        enum Command { PLAY_PAUSE, NEXT }
        static void refreshActiveSessions() {}
    }
    static class LegacyMediaBackend {
        static MediaUserAction userAction(MediaListenerService.Command c) { return MediaUserAction.valueOf(c.name()); }
    }
    static class ProcessMediaSessionMonitor { static void refresh(Object o) {} }
    static class AppResolver { static String labelFor(Object o,String p,String l) { return l; } }
    static class MediaEventTrace { static void record(String a,String b,String c) {} }
    boolean isDestroyed() { return false; }
    boolean isFinishing() { return false; }
    void updateLabels() {}
    int notices, repaired;
    void restorePlayingSelection() { repaired++; }
    void showMediaCommandMessage(String m) { notices++; }
    int mediaStatusGeneration=1, stages, failures;
    Harness.Rig rig = new Harness.Rig("com.tw.media");
    ActivityHarness mediaFacade() { return this; }
    MediaEngine engine(MediaSourceKey k) { return MediaEngine.DIRECT; }
    MediaUserAction resolvePrimary(MediaSourceKey k) { return rig.e.resolvePrimary(); }
    boolean playing(MediaSourceKey k,String p) { return rig.e.playing(p); }
    void commandUntil(MediaSourceKey k,String p,MediaUserAction a,long d,MediaBackend.ResultCallback cb) {
        rig.e.commandUntil(p,a,d,cb);
    }
    void command(MediaSourceKey k,String p,MediaUserAction a,MediaBackend.ResultCallback cb) { throw new AssertionError(); }
    void resumePreparedSource(MediaSourceKey k,String p,long d,MediaBackend.ResultCallback cb) {
        commandUntil(k,p,MediaUserAction.PLAY,d,cb);
    }
    boolean prepareSourceForCommand(MediaSourceKey k,String l,String p,MediaListenerService.Command c,int g,long d) {
        check(d==12100, "new deadline");
        stages++;
        return true;
    }
    void settleSourceCommandFailure(MediaSourceKey k,String l,String p,MediaListenerService.Command c,int g,String m) {
        failures++;
    }
''' + method(activity, 'private void dispatchSourceCommand(') + '''
    void tap(boolean staged) {
        dispatchSourceCommand(MediaSourceKey.MUSIC,"Music",rig.pkg,MediaListenerService.Command.PLAY_PAUSE,1,12100,staged);
    }
    static void checkFallbacks() {
        for (int state : new int[] {PlaybackState.STATE_PLAYING, PlaybackState.STATE_BUFFERING,
                                    PlaybackState.STATE_CONNECTING, PlaybackState.STATE_PAUSED}) {
            ActivityHarness lost = new ActivityHarness();
            lost.rig.offer(lost.rig.state(6,true,state,"track"));
            lost.rig.t.accept=false;
            lost.tap(false);
            DirectOperation expected = state == PlaybackState.STATE_PAUSED ? DirectOperation.PLAY : DirectOperation.PAUSE;
            check(lost.rig.t.sent.equals(Collections.singletonList(expected)), "unexpected transport");
            check(lost.stages==0 && lost.failures==1, "refused " + expected + " entered Play preparation");
        }
        for (int state : new int[] {PlaybackState.STATE_BUFFERING, PlaybackState.STATE_CONNECTING,
                                    PlaybackState.STATE_PAUSED}) {
            ActivityHarness delayed = new ActivityHarness();
            delayed.rig.offer(delayed.rig.state(6,true,state,"track"));
            delayed.tap(false);
            delayed.rig.c.expire();
            check(delayed.repaired==(state==PlaybackState.STATE_PAUSED ? 1 : 0),"wrong expiry repair");
            check(delayed.notices==(state==PlaybackState.STATE_PAUSED ? 1 : 0),
                    "unconfirmed Pause reported as a failed Play, state=" + state);
        }
        ActivityHarness stop = new ActivityHarness();
        stop.rig.offer(stop.rig.state(6,true,PlaybackState.STATE_PAUSED,"track"));
        stop.tap(false);
        stop.rig.c.now += DirectSourceEngine.REPEAT_TAP_MS + 1;
        stop.mediaStatusGeneration++;
        stop.dispatchSourceCommand(MediaSourceKey.MUSIC,"Music",stop.rig.pkg,
                MediaListenerService.Command.PLAY_PAUSE,2,12100,false);
        stop.rig.c.expire();
        check(stop.notices==0 && stop.rig.t.sent.equals(Arrays.asList(DirectOperation.PLAY,DirectOperation.PAUSE)),
                "cancel after unconfirmed Play was reported as Play failure");
        ActivityHarness cold = new ActivityHarness();
        cold.tap(false);
        cold.rig.e.onStartFailed(cold.rig.pkg,"browser refused");
        check(cold.stages==1 && cold.failures==0 && cold.rig.t.sent.isEmpty(), "cold fallback lost");
        cold.tap(true);
        cold.rig.e.onStartFailed(cold.rig.pkg,"browser still unavailable");
        check(cold.stages==1 && cold.failures==1, "staged failure retried");
        ActivityHarness cancelled = new ActivityHarness();
        cancelled.tap(false);
        cancelled.rig.e.cancelPendingStart();
        check(cancelled.stages==0 && cancelled.failures==1, "cancelled Play revived");
        ActivityHarness denied = new ActivityHarness();
        denied.rig = new Harness.Rig("com.navimods.radio",false);
        denied.tap(false);
        check(denied.stages==0 && denied.failures==1, "missing observation permission opened source");
        denied.rig.e.onSessions(true, Collections.emptyList());
        denied.tap(false);
        check(denied.stages==1 && denied.failures==1, "confirmed missing session cannot prepare");
        ActivityHarness ambiguous = new ActivityHarness();
        ambiguous.tap(false);
        ambiguous.rig.e.onSessions(true, Arrays.asList(ambiguous.rig.state(6,true,2,"one"),
                new SessionObservation("other",ambiguous.rig.pkg,2,6,"two","","",true,true)));
        check(ambiguous.stages==0 && ambiguous.failures==1, "ambiguous sessions triggered preparation");
        ActivityHarness pending = new ActivityHarness();
        pending.rig.offer(pending.rig.state(6,true,PlaybackState.STATE_PAUSED,"track"));
        pending.tap(false);
        pending.rig.c.now+=1000;
        pending.rig.t.accept=false;
        pending.tap(false);
        check(pending.rig.t.sent.equals(Arrays.asList(DirectOperation.PLAY, DirectOperation.PAUSE))
                && pending.stages==0 && pending.failures==1, "failed cancellation restarted Play");
    }
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in files.items():
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            sources = ['media/MediaBackend.java', 'media/MediaSourceKey.java', 'media/MediaEngine.java',
                       'media/MediaSourceState.java', 'media/MediaUserAction.java', 'media/MediaCommandResult.java',
                       'media/direct/DirectSourceEngine.java', 'media/direct/DirectOperation.java', 'media/direct/SessionObservation.java',
                       'media/direct/DirectSessionSelector.java', 'media/direct/DirectSessionRegistry.java']
            for name in sources:
                source = MAIN / 'com/cbkii/ts18launcher' / name
                dest = root / 'com/cbkii/ts18launcher' / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(source.read_text())
            result = subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '-d', tmp,
                                     *map(str, root.rglob('*.java'))], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run(['java', '-cp', tmp, 'com.cbkii.ts18launcher.media.direct.Harness'],
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
