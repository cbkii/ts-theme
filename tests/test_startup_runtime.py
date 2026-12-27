"""Execute the production background orchestrator against hand-driven source/task boundaries."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'launcher/src/main/java/com/cbkii/ts18launcher'

class StartupRuntimeTests(unittest.TestCase):
    def test_independent_background_readiness_boot_dedup_and_focus_yield(self):
        if not shutil.which('java'): self.skipTest('JDK unavailable')
        stubs = {
          'android/annotation/SuppressLint.java': 'package android.annotation;public @interface SuppressLint {String[] value();}',
          'android/app/Activity.java': 'package android.app;public class Activity {public boolean focused=true;public boolean hasWindowFocus(){return focused;}public boolean isFinishing(){return false;}public boolean isDestroyed(){return false;}}',
          'android/media/session/PlaybackState.java':'package android.media.session;public class PlaybackState {public static int STATE_PAUSED=2;public static long ACTION_PLAY=4,ACTION_PLAY_PAUSE=512;}',
          'android/os/Looper.java': 'package android.os;public class Looper {static Looper main=new Looper();public static Looper getMainLooper(){return main;}public static Looper myLooper(){return main;}}',
          'android/os/Handler.java': '''package android.os;public class Handler {static class Item {Runnable r;long at;Item(Runnable r,long at){this.r=r;this.at=at;}}static java.util.List<Item> q=new java.util.ArrayList<>();public Handler(Looper l){}public void post(Runnable r){r.run();}public void postDelayed(Runnable r,long d){q.add(new Item(r,SystemClock.now+d));}public void removeCallbacks(Runnable r){q.removeIf(i->i.r==r);}public void removeCallbacksAndMessages(Object o){q.clear();}public static void advance(long ms){long end=SystemClock.now+ms;while(!q.isEmpty()){q.sort((a,b)->Long.compare(a.at,b.at));if(q.get(0).at>end)break;Item item=q.remove(0);SystemClock.now=item.at;item.r.run();}SystemClock.now=end;}}''',
          'android/os/SystemClock.java': 'package android.os;public class SystemClock {public static long now=100;public static long elapsedRealtime(){return now;}}',
          'android/content/Context.java': 'package android.content;public class Context {public static int MODE_PRIVATE=0;SharedPreferences p=new SharedPreferences();public Context getApplicationContext(){return this;}public Object getContentResolver(){return null;}public SharedPreferences getSharedPreferences(String s,int m){return p;}}',
          'android/content/SharedPreferences.java': 'package android.content;public class SharedPreferences {long boot=-1;public long getLong(String k,long d){return boot;}public Editor edit(){return new Editor();}public class Editor {public Editor putLong(String k,long b){boot=b;return this;}public Editor remove(String k){return this;}public void apply(){}}}',
          'android/provider/Settings.java': 'package android.provider;public class Settings {public static class Global {public static String BOOT_COUNT="boot";public static int getInt(Object c,String k,int d){return 5;}}}',
          'com/cbkii/ts18launcher/media/MediaSourceKey.java': 'package com.cbkii.ts18launcher.media;public enum MediaSourceKey {MUSIC,RADIO}',
          'com/cbkii/ts18launcher/Doubles.java': '''package com.cbkii.ts18launcher;
class Ts18LauncherApplication {static int prepares;static java.util.List<com.cbkii.ts18launcher.media.MediaSourceKey> calls=new java.util.ArrayList<>();static void prepareDirectSource(android.content.Context c,com.cbkii.ts18launcher.media.MediaSourceKey k,long e){prepares++;calls.add(k);}static boolean legacyMediaEngineOwns(android.content.Context c,boolean radio){return Facade.engine==com.cbkii.ts18launcher.media.MediaEngine.LEGACY;}static MediaSourceBootstrapper mediaSources(android.content.Context c){if(Facade.engine!=com.cbkii.ts18launcher.media.MediaEngine.LEGACY)throw new AssertionError("unused legacy owner created");return new MediaSourceBootstrapper();}static Facade mediaFacade(android.content.Context c){return new Facade();}}
class Facade {
 void sourcePackageChanged(com.cbkii.ts18launcher.media.MediaSourceKey key){}
 long passiveRetryDelayMs(com.cbkii.ts18launcher.media.MediaSourceKey key){return 0L;}
 static String pkg="source";static com.cbkii.ts18launcher.media.MediaSourceState.Availability unavailable=com.cbkii.ts18launcher.media.MediaSourceState.Availability.NO_SESSION;static boolean live=false;static int nativeState=2;static long actions=4;static com.cbkii.ts18launcher.media.MediaEngine engine=com.cbkii.ts18launcher.media.MediaEngine.DIRECT;static int prerequisiteChanges;void prerequisitesChanged(){prerequisiteChanges++;}com.cbkii.ts18launcher.media.MediaSourceState state(com.cbkii.ts18launcher.media.MediaSourceKey k){return live?new com.cbkii.ts18launcher.media.MediaSourceState(k,engine,pkg,com.cbkii.ts18launcher.media.MediaSourceState.Availability.LIVE,nativeState,actions,"token","saved","title","",1):com.cbkii.ts18launcher.media.MediaSourceState.unavailable(k,engine,pkg,unavailable,0);}}
class AuxioPreparationContract {static boolean capability=false;static boolean supported(android.content.Context c){return capability;}}
class MaskedSourcePreparation {static int begins,joins,automatics;void automatic(){automatics++;}static MaskedSourcePreparation last;Runnable release;String pkg;java.util.List<java.util.function.Consumer<Boolean>> done=new java.util.ArrayList<>();boolean launchAdmittedOrUncertain(){return true;}MaskedSourcePreparation(android.app.Activity a,StartupReadinessCoordinator.LoaderUi u,StartupReadinessCoordinator.NavigationHook n,Runnable r){release=r;}boolean serves(String p){return p.equals(pkg);}void join(java.util.function.Consumer<Boolean> c){joins++;done.add(c);}void begin(String p,long d,java.util.function.Consumer<Boolean> c){begins++;pkg=p;done.add(c);last=this;}void complete(boolean ready){release.run();for(var c:done)c.accept(ready);}void cancel(){complete(false);}void noteOperatorInput(){}}
class MediaEngineSelector {static String configuredPackage(android.content.Context c,com.cbkii.ts18launcher.media.MediaSourceKey k){return Facade.pkg;}}
class MediaSourceBootstrapper {static int warms;void warm(String p){warms++;}}
class UiPersonalizationPrefs {static boolean mediaStartupWarmup(android.content.Context c){return true;}}
class StartupTimeline {static void mark(String a,String... b){}}
class MediaEventTrace {static void record(String a,String b,String... c){}}
''',
          'com/cbkii/ts18launcher/Harness.java': '''package com.cbkii.ts18launcher;
import com.cbkii.ts18launcher.StartupReadinessPolicy.Trigger;
public class Harness {static int reconciles;static boolean deferred;static void check(boolean b){if(!b)throw new AssertionError();}static void counts(int music,int radio){check(java.util.Collections.frequency(Ts18LauncherApplication.calls,com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC)==music);check(java.util.Collections.frequency(Ts18LauncherApplication.calls,com.cbkii.ts18launcher.media.MediaSourceKey.RADIO)==radio);}
public static void main(String[] x)throws Exception {var constructor=StartupReadinessCoordinator.class.getDeclaredConstructor(android.content.Context.class);constructor.setAccessible(true);var c=constructor.newInstance(new android.content.Context());
var homeHook=new StartupReadinessCoordinator.NavigationHook(){public boolean ready(){return false;}public boolean busy(){return false;}public void reconcile(){reconciles++;}public void deferAutomaticPresentation(boolean d){deferred=d;}};
var resumedHome=new android.app.Activity();c.onHomeResumed(resumedHome,homeHook,null);check(reconciles==1&&!deferred);check(Ts18LauncherApplication.prepares==2);counts(1,1);
c.onTrigger(Trigger.BOOT);check(Ts18LauncherApplication.prepares==2);
android.os.SystemClock.now=20000;c.onTrigger(Trigger.READINESS_CHANGED);check(Ts18LauncherApplication.prepares==2&&reconciles>=2);
c.noteExternalNavigation();int before=reconciles;c.onTrigger(Trigger.SESSION_LOST);check(reconciles==before);
c.onHomePaused(resumedHome);c.onScreenOff();android.os.SystemClock.now=40000;c.onTrigger(Trigger.SCREEN_ON);check(Ts18LauncherApplication.prepares==4&&reconciles==before);
c.onHomeResumed(resumedHome,homeHook,null);check(reconciles>before&&!deferred);
c.onScreenOff();before=reconciles;android.os.SystemClock.now=60000;c.onTrigger(Trigger.SCREEN_ON);check(reconciles>before);
c.onScreenOff();before=reconciles;android.os.SystemClock.now=80000;c.onTrigger(Trigger.ACC_ON);check(reconciles>before);c.destroy();int count=Ts18LauncherApplication.prepares;c.onTrigger(Trigger.RESTART);check(Ts18LauncherApplication.prepares==count);
Ts18LauncherApplication.prepares=0;Ts18LauncherApplication.calls.clear();var retry=constructor.newInstance(new android.content.Context());retry.onHomeResumed(new android.app.Activity(),null,null);check(Ts18LauncherApplication.prepares==2);android.os.Handler.advance(100000);check(Ts18LauncherApplication.prepares==6);counts(3,3);retry.onScreenOff();retry.onTrigger(Trigger.SCREEN_ON);check(Ts18LauncherApplication.prepares==8);retry.onScreenOff();retry.onTrigger(Trigger.SCREEN_ON);check(Ts18LauncherApplication.prepares==10);counts(5,5);Facade.engine=com.cbkii.ts18launcher.media.MediaEngine.LEGACY;retry.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));check(Ts18LauncherApplication.prepares==10&&MediaSourceBootstrapper.warms==1);retry.destroy();Facade.engine=com.cbkii.ts18launcher.media.MediaEngine.DIRECT;android.os.Handler.advance(100000);check(Ts18LauncherApplication.prepares==10&&MediaSourceBootstrapper.warms==1);
Ts18LauncherApplication.prepares=0;Ts18LauncherApplication.calls.clear();var cold=constructor.newInstance(new android.content.Context());cold.onTrigger(Trigger.RESTART);check(Ts18LauncherApplication.prepares==0);android.os.Handler.advance(749);check(Ts18LauncherApplication.prepares==0);cold.onHomeResumed(new android.app.Activity(),new StartupReadinessCoordinator.NavigationHook(){public boolean ready(){return false;}public boolean busy(){return false;}public void reconcile(){check(Ts18LauncherApplication.prepares==0);}},null);check(Ts18LauncherApplication.prepares==2);cold.destroy();
Ts18LauncherApplication.prepares=0;Ts18LauncherApplication.calls.clear();var headless=constructor.newInstance(new android.content.Context());headless.onTrigger(Trigger.RESTART);android.os.Handler.advance(751);check(Ts18LauncherApplication.prepares==2);headless.destroy();
Ts18LauncherApplication.prepares=0;Ts18LauncherApplication.calls.clear();var observe=constructor.newInstance(new android.content.Context());observe.onHomeResumed(new android.app.Activity(),null,null);check(Ts18LauncherApplication.prepares==2);Facade.live=true;Facade.actions=0;check(!StartupReadinessCoordinator.ready(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC)));Facade.actions=4;observe.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));Facade.nativeState=6;observe.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));check(Ts18LauncherApplication.prepares==2);counts(1,1);observe.destroy();Facade.live=false;Facade.nativeState=2;
Facade.pkg="com.tw.media";Facade.unavailable=com.cbkii.ts18launcher.media.MediaSourceState.Availability.NO_SESSION;AuxioPreparationContract.capability=true;var recover=constructor.newInstance(new android.content.Context());recover.onHomeResumed(new android.app.Activity(),null,new StartupReadinessCoordinator.LoaderUi(){public void render(String s,boolean b){}public void mask(boolean b){}public void hide(){}public boolean canMask(){return true;}});check(MaskedSourcePreparation.begins==0);Facade.unavailable=com.cbkii.ts18launcher.media.MediaSourceState.Availability.CONNECTION_FAILED;recover.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));check(MaskedSourcePreparation.begins==1);recover.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));check(MaskedSourcePreparation.begins==1);recover.noteUserInteraction();check(recover.prepareInteractively(new android.app.Activity(),"com.tw.media",android.os.SystemClock.now+3000,r->{}));check(MaskedSourcePreparation.joins==1);MaskedSourcePreparation.last.complete(false);recover.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));check(MaskedSourcePreparation.begins==1);
var policyField=StartupReadinessCoordinator.class.getDeclaredField("policy");policyField.setAccessible(true);
var ledger=(StartupReadinessPolicy)policyField.get(recover);
check(ledger.record(StartupReadinessPolicy.Source.MUSIC).state==StartupReadinessPolicy.State.UNCERTAIN);
Facade.live=true;recover.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));
check(ledger.record(StartupReadinessPolicy.Source.MUSIC).state==StartupReadinessPolicy.State.READY&&MaskedSourcePreparation.begins==1);
Facade.live=false;recover.destroy();
// Browser refusal before measured geometry or window focus. No new session event follows.
for(boolean layoutFirst:new boolean[]{true,false}){
 int starts=MaskedSourcePreparation.begins;
 var host=new android.app.Activity();host.focused=false;
 var late=constructor.newInstance(new android.content.Context());
 var loading=new StartupReadinessCoordinator.LoaderUi(){
  boolean measured;public void render(String s,boolean b){}public void mask(boolean b){}
  public void hide(){}public boolean canMask(){return measured;}
 };
 late.onHomeResumed(host,null,loading);
 late.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));
 int binds=Ts18LauncherApplication.prepares;
 loading.measured=layoutFirst;host.focused=!layoutFirst;
 late.onHomePresentationAvailable(host);
 check(MaskedSourcePreparation.begins==starts);
 loading.measured=true;host.focused=true;
 late.onHomePresentationAvailable(new android.app.Activity());
 check(MaskedSourcePreparation.begins==starts);
 late.onHomePresentationAvailable(host);check(MaskedSourcePreparation.begins==starts+1);
 MaskedSourcePreparation.last.complete(false);
 late.onHomePresentationAvailable(host);
 check(MaskedSourcePreparation.begins==starts+1&&Ts18LauncherApplication.prepares==binds);
 late.destroy();
}
// Boot 1 had a browser refusal just before the Maps consent callback.
// Only automatic Activity staging must wait. Both service preparations remain independent.
for(int scenario=0;scenario<5;scenario++){
 int starts=MaskedSourcePreparation.begins, services=Ts18LauncherApplication.prepares;
 var host=new android.app.Activity();
 var priority=constructor.newInstance(new android.content.Context());
 var nav=new StartupReadinessCoordinator.NavigationHook(){
  boolean running,visible;
  public boolean busy(){return running;}
  public boolean ready(){return visible;}
  public void reconcile(){}
 };
 priority.onHomeResumed(host,nav,new StartupReadinessCoordinator.LoaderUi(){
  public void render(String s,boolean b){}public void mask(boolean b){}
  public void hide(){}public boolean canMask(){return true;}
 });
 check(Ts18LauncherApplication.prepares==services+2);
 priority.onHomePresentationAvailable(host);
 if(MaskedSourcePreparation.begins!=starts)throw new AssertionError("automatic mask preempted Maps consent");
 android.os.Handler.advance(135);
 nav.running=scenario==0;
 if(scenario==1)priority.noteUserInteraction();
 if(scenario==2)priority.onScreenOff();
 if(scenario==3)priority.onHomePaused(host);
 priority.onHomePresentationAvailable(host);
 android.os.Handler.advance(615);
 check(MaskedSourcePreparation.begins==starts+(scenario==4?1:0));
 if(scenario==0){
  nav.running=false;nav.visible=true;
  priority.reportNavigation(nav,true,"ready");
  check(MaskedSourcePreparation.begins==starts+1);
 }
 priority.destroy();
}
// Ready metadata must never reach WindowManager's overlay permission check.
Facade.live=true;Facade.nativeState=2;
var quiet=constructor.newInstance(new android.content.Context());
var probe=new StartupReadinessCoordinator.LoaderUi(){
 int probes;
 public void render(String s,boolean b){}public void mask(boolean b){}public void hide(){}
 public boolean canMask(){probes++;return true;}
};
quiet.onHomeResumed(new android.app.Activity(),null,probe);
for(int i=0;i<50;i++){
 quiet.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));
 quiet.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.RADIO));
}
if(probe.probes!=0)throw new AssertionError("queried overlay permission for healthy media "+probe.probes+" times");
quiet.destroy();Facade.live=false;
int beforeYield=MaskedSourcePreparation.begins;
var yield=constructor.newInstance(new android.content.Context());Facade.unavailable=com.cbkii.ts18launcher.media.MediaSourceState.Availability.NO_SESSION;var yieldedHost=new android.app.Activity();yield.onHomeResumed(yieldedHost,null,new StartupReadinessCoordinator.LoaderUi(){public void render(String s,boolean b){}public void mask(boolean b){}public void hide(){}public boolean canMask(){return true;}});yield.noteUserInteraction();yield.onTrigger(Trigger.HOME_RESUME);yield.onTrigger(Trigger.READINESS_CHANGED);Facade.unavailable=com.cbkii.ts18launcher.media.MediaSourceState.Availability.CONNECTION_FAILED;yield.onMediaStateChanged(new Facade().state(com.cbkii.ts18launcher.media.MediaSourceKey.MUSIC));yield.onHomePresentationAvailable(yieldedHost);check(MaskedSourcePreparation.begins==beforeYield);yield.destroy();
{
 var owners=constructor.newInstance(new android.content.Context());
 var firstHome=new android.app.Activity();var otherHome=new android.app.Activity();
 class Nav implements StartupReadinessCoordinator.NavigationHook {
  int input;
  public boolean ready(){return true;}
  public boolean busy(){return false;}
  public void reconcile(){}
  public void cancelAutomaticColdStart(String cause){input++;}
 }
 class Loader implements StartupReadinessCoordinator.LoaderUi {
  int hides;
  public void render(String text,boolean visible){}
  public void mask(boolean visible){}
  public void hide(){hides++;}
 }
 var firstNav=new Nav();var otherNav=new Nav();var firstUi=new Loader();var otherUi=new Loader();
 owners.onHomeResumed(firstHome,firstNav,firstUi);
 owners.onHomeResumed(otherHome,otherNav,otherUi);
 owners.onHomePaused(firstHome);owners.onHomeDestroyed(firstHome);
 owners.reportNavigation(firstNav,false,"obsolete");
 check(owners.isHomeResumed()&&!owners.summary().contains("obsolete"));
 int oldHides=otherUi.hides;
 owners.onHomeResumed(otherHome,otherNav,otherUi);
 check(otherUi.hides==oldHides);
 owners.noteUserInteraction();check(firstNav.input==0&&otherNav.input==1);
 owners.onHomePaused(otherHome);check(!owners.isHomeResumed());
 owners.onHomeDestroyed(otherHome);
 owners.onHomeResumed(firstHome,firstNav,firstUi);
 int hides=firstUi.hides;
 owners.noteUserInteraction();owners.dismissLoader();
 if(firstNav.input!=1||firstUi.hides!=hides+1) throw new AssertionError("resumed instance lost navigation or loader");
 owners.onHomeDestroyed(firstHome);owners.noteUserInteraction();
 check(!owners.isHomeResumed()&&firstNav.input==1);
 owners.destroy();
}
System.out.println("PASS observed failure -> one Auxio alternate method / joins explicit Play / user yield / late actions / live readiness loss / Maps first at process creation / bounded missing-host grace / bounded retries / wake rearm / independent background sources / no legacy construction / late boot / task yield / wake / destruction");}}
'''}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name,text in stubs.items():
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
            for name in ('StartupReadinessCoordinator.java','StartupReadinessPolicy.java','media/MediaSourceState.java','media/MediaEngine.java'):
                target=root/'com/cbkii/ts18launcher'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_text((SRC/name).read_text())
            compiled=subprocess.run(['java','-m','jdk.compiler/com.sun.tools.javac.Main','-d',tmp,*map(str,root.rglob('*.java'))],capture_output=True,text=True)
            self.assertEqual(0,compiled.returncode,compiled.stderr)
            subprocess.run(['java','-cp',tmp,'com.cbkii.ts18launcher.Harness'],check=True,timeout=5)
