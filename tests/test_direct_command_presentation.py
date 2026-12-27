"""Execute the Activity's M2 presentation path with a prior failed command."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_music_identity import method
from test_navigation_controller_recovery import has_java_compiler

ROOT = Path(__file__).resolve().parents[1]

@unittest.skipUnless(has_java_compiler(), "JDK required")
class DirectCommandPresentationTest(unittest.TestCase):
    def test_old_command_error_cannot_hide_live_source_metadata(self):
        activity = (ROOT / "launcher/src/main/java/com/cbkii/ts18launcher/LauncherActivity.java").read_text()
        methods = ['private void updateLabels(', 'private void applyDirectSourcePresentation(',
                   'private void updatePlaybackButton(', 'private void setMediaButtonsReady(']
        methods.append('private void setPlaybackIcon(')
        harness = '''
enum MediaSourceKey {MUSIC,RADIO} enum MediaEngine {DIRECT,LEGACY}
class MediaSourceState {int nativeState=2;long actions=4;boolean available,starting,preparing,startable,playDispatched;String packageName="com.tw.media";boolean live(){return available;}}
class MediaFeatureFacade {MediaSourceState music=new MediaSourceState(),radio=new MediaSourceState();
boolean legacyRadio;MediaEngine engine(MediaSourceKey k){return legacyRadio&&k==MediaSourceKey.RADIO?MediaEngine.LEGACY:MediaEngine.DIRECT;}MediaSourceState state(MediaSourceKey k){return k==MediaSourceKey.MUSIC?music:radio;}}
class MediaSelection {static String RADIO="radio",MUSIC="music";String displayed(){return "music";}}
class MediaEngineSelector {static MediaSourceKey keyFor(String s){return MediaSourceKey.MUSIC;}}
class DirectMediaPresentation {static boolean skipEnabled(MediaSourceState s,boolean n){return s.available;}static boolean playPauseEnabled(MediaSourceState s){return s.available;}static String absentText(MediaSourceState s){return "Source unavailable";}}
class AppResolver {static String labelFor(Object c,String p,String s){return s;}}
class ImageButton {
 int tag=-1,writes,enables;String description="";
 void setEnabled(boolean b){if(b)enables++;}
 void setTag(int n){tag=n;}Object getTag(){return tag;}
 void setImageResource(int n){writes++;}void setContentDescription(String s){description=s;}
}
class MediaListenerService {
 static int accessChecks;
 static boolean hasNotificationAccess(Object c){accessChecks++;return true;}
 static class Snapshot {int state=0;String title="",artist="",packageName="com.tw.media";}
}
class LauncherPrefs {static String MEDIA_MODE_PREFER_MUSIC="prefer";static String mediaMode(Object c){return "";}}
class RadioProvider {static String resolvePackage(Object c){return "radio";}}
class MediaCommandPolicy {static boolean usesPauseAction(int s){return s==3||s==6||s==8;}}
class MediaPlaybackPresentation {static int icon(int s){return 10+s;}static int description(int s){return 20+s;}}
class R {static class drawable{static int ic_media_connecting=1,ic_play=2,ic_media_unavailable=3;}static class string{static int media_source_radio,media_source_music,media_play_available=56,media_play_requested=57;}}
class Metadata {String status="";int submissions;void setSnapshot(Object s,String source,String p,String detail){submissions++;status=p;}}
public class Harness {
MediaListenerService.Snapshot radioSnapshot=new MediaListenerService.Snapshot(),genericSnapshot=new MediaListenerService.Snapshot();
MediaListenerService.Snapshot emptyMediaSnapshot(){return new MediaListenerService.Snapshot();}
String configuredMusicPackage(){return "com.tw.media";}
String getString(int id,String source){return id+":"+source;}void updateMediaPresentation(){}
MediaFeatureFacade facade=new MediaFeatureFacade();MediaFeatureFacade mediaFacade(){return facade;}
MediaSelection mediaSelection=new MediaSelection();ImageButton radioPlayPause=new ImageButton(),playPause=new ImageButton(),radioPrevious=new ImageButton(),mediaPrevious=new ImageButton(),radioNext=new ImageButton(),mediaNext=new ImageButton();
MediaSourceKey directFailureKey=MediaSourceKey.MUSIC;String directFailureText="Previous command refused";
Metadata mediaText=new Metadata();String getString(int id){return "Music";}boolean retainingText(MediaSourceKey key){return false;}
''' + '\n'.join(method(activity, sig) for sig in methods) + '''
static void check(boolean b){if(!b)throw new AssertionError();}
public static void main(String[] args){var h=new Harness();
h.facade.music.available=true;h.applyDirectSourcePresentation();check(h.mediaText.status.isEmpty());
h.facade.music.available=false;h.applyDirectSourcePresentation();check(h.mediaText.status.equals("Previous command refused"));
h.directFailureText="";h.applyDirectSourcePresentation();check(!h.mediaText.status.isEmpty());
h.facade.music.available=true;h.applyDirectSourcePresentation();check(h.mediaText.status.isEmpty());
var x=new Harness();
x.updateLabels();x.updateLabels();
if(x.mediaText.submissions!=2)throw new AssertionError("rendered a source separately from its status");
if(x.playPause.writes!=1||x.mediaPrevious.enables!=0||x.playPause.enables!=0)
 throw new AssertionError("unavailable direct controls temporarily enabled or repainted");
check(MediaListenerService.accessChecks==0);
x.facade.music.available=true;x.facade.music.nativeState=0;
x.updateLabels();x.updateLabels();
check(x.playPause.writes==2&&x.playPause.tag==R.drawable.ic_play&&x.playPause.description.equals("56:Music"));
x.facade.music.nativeState=3;x.updateLabels();
check(x.playPause.writes==3&&x.playPause.tag==13&&x.playPause.description.equals("23:Music"));
x.facade.legacyRadio=true;x.radioSnapshot.state=2;x.updateLabels();
check(x.radioPlayPause.tag==12&&x.radioPrevious.enables==1&&x.playPause.writes==3);
x.facade.music.available=false;x.facade.music.preparing=true;x.updateLabels();
check(x.playPause.tag==R.drawable.ic_media_connecting);
var pending=new Harness();
pending.facade.music.available=true;
pending.facade.music.starting=true;
pending.updateLabels();
if(pending.playPause.tag!=R.drawable.ic_media_connecting)
 throw new AssertionError("live source waiting for Play capability still offers Play");
pending.facade.music.starting=false;
pending.facade.music.playDispatched=true;
pending.updateLabels();
check(pending.playPause.tag==R.drawable.ic_media_connecting && pending.playPause.description.equals("57:Music"));
pending.facade.music.nativeState=6;
pending.updateLabels();
check(pending.playPause.tag==16 && pending.playPause.description.equals("26:Music"));
pending.facade.music.nativeState=2;
pending.facade.music.playDispatched=false;
pending.updateLabels();
check(pending.playPause.tag==12 && pending.playPause.description.equals("22:Music"));
System.out.println("PASS actual Activity: live metadata survives old command error; absent source remains truthful");}}
'''
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            android = root / 'android/media/session/PlaybackState.java'
            android.parent.mkdir(parents=True,exist_ok=True)
            android.write_text('package android.media.session;public class PlaybackState {public static int STATE_NONE=0;public static long ACTION_PLAY=4,ACTION_PLAY_PAUSE=512;}')
            (root / 'Harness.java').write_text(harness)
            subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '-d', str(root), str(root / 'Harness.java'), str(android)], check=True, timeout=30)
            subprocess.run(['java', '-cp', str(root), 'Harness'], check=True, timeout=10)
