"""Exercise actual Activity admission after an observed source-browser refusal."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_music_identity import method
from test_navigation_controller_recovery import has_java_compiler

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(has_java_compiler(), "JDK required")
class RefusedSourceStagingTest(unittest.TestCase):
    def test_source_tap_budget_staging_and_failed_switch_presentation(self):
        source = (ROOT / "launcher/src/main/java/com/cbkii/ts18launcher/LauncherActivity.java").read_text()
        methods = '\n'.join(method(source, sig) for sig in (
            'private void radioCommand(', 'private void musicCommand(',
            'private boolean prepareSourceForCommand(', 'private void runSourceCommand(', 'private void restorePlayingSelection(', 'private void settleSourceCommandFailure('))
        selection = (ROOT / 'launcher/src/main/java/com/cbkii/ts18launcher/MediaSelection.java').read_text()
        code = selection.split('package com.cbkii.ts18launcher;')[1] + '''
enum MediaSourceKey {MUSIC,RADIO} enum MediaEngine {DIRECT,LEGACY}
class MediaSourceState {enum Availability {LIVE,CONNECTION_FAILED} Availability availability=Availability.CONNECTION_FAILED;
String packageName="radio.package";Object sessionIdentity=new Object();boolean active;
boolean playing(){return availability==Availability.LIVE&&active;}}
class MediaListenerService {enum Command {PLAY_PAUSE,NEXT}}
class Snapshot {boolean playing;}
class LauncherPrefs {static String KEY_RADIO="radio", KEY_MUSIC="music"; static void rememberMusic(Object o,String p){}}
class RadioProvider {static String resolvePackage(Object o){return "radio.package";}}
class MediaEventTrace {static void record(String a,String b,String c){}}
class MediaFeatureFacade {boolean legacyOwnsHandover(MediaSourceKey key){return false;}MediaEngine selected=MediaEngine.DIRECT;MediaSourceState value=new MediaSourceState();MediaEngine engine(MediaSourceKey k){return selected;}MediaSourceState music=new MediaSourceState();MediaSourceState state(MediaSourceKey k){return k==MediaSourceKey.RADIO?value:music;}}
class AppResolver {static String labelFor(Object c,String p,String l){return l;}}
class StartupReadinessCoordinator {static StartupReadinessCoordinator get(Object o){return new StartupReadinessCoordinator();}void onExplicitSource(String p){}
boolean prepareInteractively(Harness h,String pkg,long d,java.util.function.Consumer<Boolean> callback){
 h.staging++;h.until=d;h.completion=callback;return h.admitted;
}
void noteUserInteraction(String name){android.os.SystemClock.now+=70;}}
class Metadata {void setMetadata(String a,String b){}}
public class Harness {
int mediaStatusGeneration;MediaSourceKey directFailureKey;String directFailureText;
Metadata mediaText=new Metadata();MediaFeatureFacade facade=new MediaFeatureFacade();MediaFeatureFacade mediaFacade(){return facade;}
static final long TAP_BUDGET_MS=22000, MEDIA_STATUS_MS=1800;
final MediaSelection mediaSelection=new MediaSelection(MediaSelection.MUSIC);
final Snapshot radioSnapshot=new Snapshot(),genericSnapshot=new Snapshot();
String rendered;int paints;Runnable pending;
final Harness mediaRefreshHandler=this,mediaBootstrapper=this;
void postDelayed(Runnable action,long delay){pending=action;}
void showMediaCommandMessage(String message){}
void updateLabels(){paints++;rendered=mediaSelection.displayed();}
long setupMs=150;
void reconcileMediaConfiguration(){android.os.SystemClock.now+=setupMs;}
void selectSource(String source){mediaSelection.select(source);updateLabels();}
String musicControlPackage(){return "music.package";}
boolean isPlaying(String p){return false;} void pausePackage(String p){throw new AssertionError();}
void openPicker(String key){throw new AssertionError();}
void tap(MediaSourceKey key,MediaListenerService.Command command){
 android.os.SystemClock.now=1000;
 if(key==MediaSourceKey.RADIO)radioCommand(command);else musicCommand(command);
}
int staging,dispatches;long until;boolean admitted=true;
java.util.function.Consumer<Boolean> completion;
boolean isFinishing(){return false;}boolean isDestroyed(){return false;}
void dispatchSourceCommand(MediaSourceKey k,String l,String p,MediaListenerService.Command c,int g,long d,boolean staged){dispatches++;until=d;}
''' + methods + '''
static void check(boolean value,String why){if(!value)throw new AssertionError(why);}
public static void main(String[] args){
for(MediaSourceKey key:MediaSourceKey.values()){
Harness h=new Harness();h.tap(key,MediaListenerService.Command.PLAY_PAUSE);
check(h.staging==1&&h.dispatches==0,"refused source retried the same browser method");
boolean radio=key==MediaSourceKey.RADIO;
// Rendered snapshots still show the attempted source. Only live state has changed.
h.genericSnapshot.playing=!radio;h.radioSnapshot.playing=radio;
h.facade.music.availability=h.facade.value.availability=MediaSourceState.Availability.LIVE;
h.facade.music.active=radio;h.facade.value.active=!radio;
h.settleSourceCommandFailure(key,"source","configured",MediaListenerService.Command.PLAY_PAUSE,
    h.mediaStatusGeneration,"unavailable");
check(h.rendered.equals(radio?MediaSelection.MUSIC:MediaSelection.RADIO),
      "wrong source rendered until the delayed failure cleanup");
check(h.until==1000+TAP_BUDGET_MS,"staging reset the original tap deadline");
}
// The radio can start itself before a post-restore focus probe becomes inconclusive.
for(String outcome:new String[]{"playing","unavailable","foreign","no-token","paused","stale","ready"}){
 Harness x=new Harness();x.tap(MediaSourceKey.RADIO,MediaListenerService.Command.PLAY_PAUSE);
 MediaSourceState current=x.facade.value;
 if(!outcome.equals("unavailable"))current.availability=MediaSourceState.Availability.LIVE;
 current.active=!outcome.equals("paused");
 if(outcome.equals("foreign"))current.packageName="other";
 if(outcome.equals("no-token"))current.sessionIdentity=null;
 if(outcome.equals("stale"))x.mediaStatusGeneration++;
 int before=x.paints;
 x.completion.accept(outcome.equals("ready"));
 if(outcome.equals("playing")){
  check(x.pending==null&&x.paints==before+1&&x.directFailureKey==null,
        "already-playing session was reported as a permission failure");
 }else if(outcome.equals("stale"))check(x.paints==before&&x.pending==null&&x.directFailureKey==null,"old callback changed current UI");
 else if(!outcome.equals("ready"))check(x.directFailureKey==MediaSourceKey.RADIO,"unverified source accepted: "+outcome);
 check(x.dispatches==(outcome.equals("ready")?1:0),"unexpected transport after "+outcome);
}
Harness live=new Harness();live.facade.value.availability=MediaSourceState.Availability.LIVE;
live.tap(MediaSourceKey.RADIO,MediaListenerService.Command.PLAY_PAUSE);
check(live.staging==0&&live.dispatches==1,"healthy Radio was staged");
check(live.until==1000+TAP_BUDGET_MS,"dispatch reset the original tap deadline");
Harness expired=new Harness();expired.setupMs=TAP_BUDGET_MS-70;
expired.tap(MediaSourceKey.MUSIC,MediaListenerService.Command.PLAY_PAUSE);
check(expired.staging==0&&expired.dispatches==0&&expired.pending!=null,"expired admission sent a command");
Harness legacy=new Harness();legacy.facade.selected=MediaEngine.LEGACY;
legacy.tap(MediaSourceKey.RADIO,MediaListenerService.Command.PLAY_PAUSE);
check(legacy.staging==0&&legacy.dispatches==1,"Legacy source crossed into Direct staging");
Harness skip=new Harness();skip.tap(MediaSourceKey.RADIO,MediaListenerService.Command.NEXT);
check(skip.staging==0&&skip.dispatches==1,"Next activated the source UI");
Harness denied=new Harness();denied.admitted=false;denied.tap(MediaSourceKey.RADIO,MediaListenerService.Command.PLAY_PAUSE);
check(denied.staging==1&&denied.dispatches==1,"denied staging consumed normal source handling");
}}
'''
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'Harness.java').write_text(code)
            clock = root / 'android/os/SystemClock.java'
            clock.parent.mkdir(parents=True)
            clock.write_text('package android.os;public class SystemClock {public static long now;public static long elapsedRealtime(){return now;}}')
            result = subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main',
                                     '-d', directory, str(root / 'Harness.java'), str(clock)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(0, result.returncode, result.stderr)
            result = subprocess.run(['java', '-cp', directory, 'Harness'],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(0, result.returncode, result.stderr)
