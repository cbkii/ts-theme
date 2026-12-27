"""Execute the production controller with deterministic Android/backend doubles."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

def has_java_compiler():
    try:
        return subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '-version'],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'launcher/src/main/java/com/cbkii/ts18launcher'


def write_controller_fixture(root):
    android = {
        'android/content/Context.java': 'package android.content; public class Context {public Context getApplicationContext(){return this;}}',
        'android/app/Activity.java': '''package android.app;
public class Activity extends android.content.Context { public android.view.Window getWindow(){return new android.view.Window();}
public String getPackageName(){return "com.cbkii.ts18launcher";} public int getTaskId(){return 7;}
public static boolean focused=true; public boolean hasWindowFocus(){return focused;} public android.content.pm.PackageManager getPackageManager(){return new android.content.pm.PackageManager();} }''',
        'android/view/Window.java': 'package android.view; public class Window {public View getDecorView(){return View.INSTANCE;}}',
        'android/view/View.java': '''package android.view; public class View {
public static final View INSTANCE=new View();
public record Job(Runnable action,long due){} public static final java.util.ArrayDeque<Job> jobs=new java.util.ArrayDeque<>();
public boolean postDelayed(Runnable r,long d){jobs.add(new Job(r,android.os.SystemClock.now+d));return true;}
public boolean removeCallbacks(Runnable r){return jobs.removeIf(j->j.action()==r);}
public static void drain(){int n=0;while(!jobs.isEmpty()){if(++n>30)throw new AssertionError("unbounded retry");next();}}
public static void next(){Job j=jobs.stream().min(java.util.Comparator.comparingLong(Job::due)).orElseThrow();
jobs.remove(j);android.os.SystemClock.now=Math.max(android.os.SystemClock.now,j.due());j.action().run();}
}''',
        'android/content/ComponentName.java': '''package android.content; public class ComponentName { final String p,c;
public ComponentName(String p,String c){this.p=p;this.c=c;} public String getPackageName(){return p;}
public String flattenToString(){return p+"/"+c;} }''',
        'android/content/Intent.java': '''package android.content; public class Intent {
public ComponentName getComponent(){return new ComponentName("app.organicmaps.incar","app.organicmaps.SplashActivity");}
public android.content.pm.ActivityInfo resolveActivityInfo(android.content.pm.PackageManager p,int f){return new android.content.pm.ActivityInfo();}}''',
        'android/content/pm/ActivityInfo.java': '''package android.content.pm; public class ActivityInfo {
public boolean exported=true;public String packageName="app.organicmaps.incar",name="app.organicmaps.SplashActivity";}''',
        'android/content/pm/PackageManager.java': '''package android.content.pm; public class PackageManager {
public static final int MATCH_DEFAULT_ONLY=1;public static class NameNotFoundException extends Exception{}
public android.content.Intent getLaunchIntentForPackage(String p){return new android.content.Intent();}
public ActivityInfo getActivityInfo(android.content.ComponentName c,int f)throws NameNotFoundException{return new ActivityInfo();}}''',
        'android/location/Location.java': 'package android.location; public class Location {}',
        'android/os/SystemClock.java': 'package android.os; public class SystemClock {public static long now=1000;public static long elapsedRealtime(){return now;}}',
        'android/util/Log.java': 'package android.util; public class Log {public static int i(String t,String s){return 0;}public static int w(String t,String s){return 0;}}',
    }
    for path, content in android.items():
        file = root / path; file.parent.mkdir(parents=True, exist_ok=True); file.write_text(content)
    package = root / 'com/cbkii/ts18launcher'; package.mkdir(parents=True)
    for name in ('NavigationWindowController', 'NavigationRecoveryPolicy', 'NavigationHelperResult',
                 'NavigationSurfaceBackend', 'NavigationWindowUiState', 'NavigationOverlayGate',
                 'NavigationTaskStage'):
        shutil.copyfile(SRC / (name + '.java'), package / (name + '.java'))
    (package / 'Doubles.java').write_text(r'''package com.cbkii.ts18launcher;
class NavigationWindowBounds {public int left=0,top=100,right=1100,bottom=700;public String toString(){return "0,100,1100,700";}
public boolean equals(Object o){return o instanceof NavigationWindowBounds;} public int hashCode(){return 1;}}
class NativeNavigationPanel {int configured;String error="",starting="";Runnable retry,fullscreen;
interface BoundsListener{void onBoundsChanged(NavigationWindowBounds b);} void setBoundsListener(BoundsListener l){}
NavigationWindowBounds currentBounds(){return new NavigationWindowBounds();} void setAction(String l,Runnable r){fullscreen=r;}
void setRecoveryActions(Runnable r,Runnable f){retry=r;} void showStartupUnavailable(Runnable action){error="STARTUP_UNAVAILABLE";retry=action;}void showStarting(String l,String b){starting=b;} void showConfigured(String d,Runnable r){configured++;fullscreen=r;}
void showFailure(String d,Runnable r,Runnable f){error=d;retry=r;fullscreen=f;} void showUnavailable(String d,Runnable r){}
void showFullscreenOnly(String d,Runnable r){starting="FSONLY:"+d;} }
class CompactStartupClient {static void suppressForBoot(android.app.Activity a){} static boolean automaticAllowed(android.app.Activity a){return true;}
static CompactStartupClient latest;static Snapshot next=Snapshot.known();int admissions,suspensions;
static final class Snapshot {final boolean compatible,enabled,rendererReady,consentKnown,providerAvailable;boolean acquisitionEnded;final int task;final int pid=1;int activityInstance=1;static boolean fresh=true;
Snapshot(boolean c,boolean e,boolean r,int t){compatible=c;consentKnown=c;providerAvailable=c;enabled=e;rendererReady=r;task=t;acquisitionEnded=false;}
final long expiry=android.os.SystemClock.now+8000;long automaticExpiry(){return consentKnown&&enabled&&!acquisitionEnded?expiry:-1L;}boolean allowsAutomatic(long now){return now>=expiry-8000&&now<automaticExpiry();}boolean surfaceMatches(int w,int h){return rendererReady;} boolean freshFor(Snapshot prior,long at,boolean resized){return at<0||fresh;} static Snapshot unknown(){return new Snapshot(false,false,false,-1);}static Snapshot known(){return new Snapshot(true,true,true,42);}}
private final java.util.function.Consumer<Snapshot> callback;
CompactStartupClient(android.app.Activity a,java.util.function.Consumer<Snapshot> c){callback=c;latest=this;}
java.util.function.IntConsumer homeReturn;static void back(int task){latest.homeReturn.accept(task);}
static void deliver(){if(next!=null)latest.callback.accept(next);}void setHomeReturnCallback(java.util.function.IntConsumer cb){homeReturn=cb;} void watch(){}void watch(boolean newAdmission){if(newAdmission)admissions++;}void refresh(){}void suspendPolling(){suspensions++;}void close(){}
}
class HomeNavigationSurfacePolicy {static final String NATIVE_WINDOW="native",FULLSCREEN="full";
static String mode(android.app.Activity a){return NATIVE_WINDOW;}}
class LauncherPrefs {static final String KEY_NAV="nav";static String packageFor(android.app.Activity a,String k){return "app.organicmaps.incar";}}
class AppResolver {static String labelFor(android.app.Activity a,String p,String f){return p;}}
class AndroidUserId {static int current(){return 0;}}
class MediaEventTrace {static final java.util.List<String> events=new java.util.ArrayList<>();
static void record(String a,String b,String... c){events.add(a+" "+b+(c.length>0?" "+c[0]:""));}
static boolean has(String s){return events.stream().anyMatch(e->e.contains(s));}
static long count(String s){return events.stream().filter(e->e.contains(s)).count();}}
class TestingProfiles {static String nav="N1";static String navigation(android.app.Activity a){return nav;}
static String transition(android.app.Activity a){return "bridge";}static boolean retainCompact(android.app.Activity a){return false;}}
class NavigationProvider {static final String ORGANIC_MAPS_INCAR="app.organicmaps.incar";static int launches;
static boolean hasLauncherActivity(android.app.Activity a,String p){return true;}
static boolean open(android.app.Activity a,String p,android.location.Location l){launches++;return true;}}
''')
    return package


@unittest.skipUnless(has_java_compiler(), 'Java compiler module required')
class ControllerRecoveryTests(unittest.TestCase):
    def test_recovery_without_more_lifecycle_callbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = write_controller_fixture(root)
            (package / 'FakeBackend.java').write_text(r'''package com.cbkii.ts18launcher;
class RawFreeformTaskBackend implements NavigationSurfaceBackend {
static boolean pendingThenReady;static String coldPolicy="";public void setColdLaunchPolicy(String p){coldPolicy=p;}
static int presents,resumes,verifies,fullscreens,statuses,departures,suspends,homeReturns,returnedTask;static long deadline;static boolean externalGuard,delayed,holdFullscreen,peerResume,peerVerify,holdStatus;static Callback held,heldStatus;static String fullscreenCode="ROOT_UNAVAILABLE";static long workMs;static String first="TASK_OBSERVATION_UNCERTAIN";static boolean resumeMiss,alwaysMiss,bootstrapMode,statusAbsentOnce,resumeUserActivity,verifyHidden;static String statusTop;
RawFreeformTaskBackend(android.app.Activity a){}public void setDeadline(long d){deadline=d;}public String label(){return "fake";}
static NavigationHelperResult good(){return NavigationHelperResult.parse("OK code=RESUMED_NATIVE user=0 task=42 stack=4 package=app.organicmaps.incar component=app.organicmaps.incar/app.organicmaps.MwmActivity display=0 windowingMode=5 bounds=0,100,1100,700 visible=1 drawn=1");}
public void present(String p,String c,NavigationWindowBounds b,int t,int id,Callback cb){presents++;if(delayed){held=cb;return;}android.os.SystemClock.now=Math.min(deadline,android.os.SystemClock.now+workMs);
if(alwaysMiss||presents==1){
 if("BOOTSTRAP_PENDING".equals(first))cb.onResult(NavigationHelperResult.withCode(good(),first,""));
 else if("USER_ACTIVITY".equals(first))cb.onResult(NavigationHelperResult.withCode(
   NavigationHelperResult.parse(good().raw.replace("MwmActivity","settings.SettingsActivity")),first,""));
 else if("INVISIBLE".equals(first))cb.onResult(NavigationHelperResult.parse(good().raw.replace("visible=1","visible=0")));
 else if("UNDRAWN".equals(first))cb.onResult(NavigationHelperResult.parse(good().raw.replace("drawn=1","drawn=0")));
 else if("HIDDEN".equals(first))cb.onResult(NavigationHelperResult.parse(good().raw.replace("visible=1 drawn=1","visible=unknown drawn=unknown")));
 else cb.onResult(NavigationHelperResult.failure(first,""));
}else cb.onResult(good());}
public void verify(String p,NavigationWindowBounds b,int t,Callback cb){verifies++;if(verifyHidden){cb.onResult(NavigationHelperResult.parse(good().raw.replace("visible=1 drawn=1","visible=0 drawn=unknown")));return;}cb.onResult(bootstrapMode?NavigationHelperResult.withCode(good(),"WINDOWING_MODE_MISMATCH",""):peerVerify?NavigationHelperResult.parse(good().raw.replace("visible=1 drawn=1","visible=unknown drawn=unknown method=N2 phase=task-observation")):good());}
public void resume(String p,NavigationWindowBounds b,int t,String h,int ht,Callback cb){resumes++;if(delayed){held=cb;return;}if(resumeUserActivity){cb.onResult(NavigationHelperResult.failure("USER_ACTIVITY",""));return;}
if(verifyHidden&&"INVISIBLE".equals(first)){cb.onResult(NavigationHelperResult.parse(good().raw.replace("visible=1","visible=0")));return;}
if(resumeMiss){resumeMiss=false;cb.onResult(NavigationHelperResult.failure("FOREGROUND_CHANGED",""));}else cb.onResult(peerResume?NavigationHelperResult.parse(good().raw.replace("visible=1 drawn=1","visible=unknown drawn=unknown phase=peer-surface")):good());}
public void status(String p,int t,Callback cb){statuses++;if(holdStatus){heldStatus=cb;return;}if(presents==0){cb.onResult(NavigationHelperResult.failure("TASK_NOT_FOUND",""));return;}if(statusAbsentOnce){statusAbsentOnce=false;cb.onResult(NavigationHelperResult.failure("TASK_NOT_FOUND",""));return;}android.os.SystemClock.now=Math.min(deadline,android.os.SystemClock.now+workMs);if(statusTop!=null&&!alwaysMiss&&!bootstrapMode){cb.onResult(NavigationHelperResult.parse(good().raw.replace("app.organicmaps.incar/app.organicmaps.MwmActivity",statusTop)));return;}cb.onResult(alwaysMiss?NavigationHelperResult.failure(first,""):bootstrapMode?NavigationHelperResult.parse(good().raw.replace("windowingMode=5","windowingMode=1").replace("bounds=0,100,1100,700","bounds=0,0,0,0")):good());}
public void fullscreen(String p,String c,int t,Callback cb){fullscreens++;if(pendingThenReady){if(fullscreens==1){cb.onResult(NavigationHelperResult.failure("LAUNCH_PENDING",""));return;}if(!"manual".equals(coldPolicy)){cb.onResult(NavigationHelperResult.failure("AUTOSTART_DISABLED_OR_UNAVAILABLE",""));return;}fullscreenCode="SUCCESS";}if(holdFullscreen){held=cb;return;}cb.onResult(("SUCCESS".equals(fullscreenCode)||"BAD_BOUNDS".equals(fullscreenCode))?NavigationHelperResult.parse(good().raw.replace("windowingMode=5","windowingMode=1").replace("bounds=0,100,1100,700","BAD_BOUNDS".equals(fullscreenCode)?"bounds=0,100,1100,700":"bounds=0,0,1280,720 geometry=fullscreen")):NavigationHelperResult.failure(fullscreenCode,""));}
public void returnHome(String p,int task,String h,int ht,Callback cb){homeReturns++;returnedTask=task;cb.onResult(NavigationHelperResult.failure("RETURN_HOME_REFUSED","platform boundary"));}
public void backgroundFullscreen(String p,int t,String h,int ht,boolean e,Callback cb){departures++;externalGuard=e;cb.onResult(good());}
public void suspend(String p,int t,String h,int ht,Callback cb){suspends++;if(delayed){held=cb;return;}cb.onResult(good());}public void destroy(){}
static void reset(){android.os.SystemClock.now=1000;pendingThenReady=false;CompactStartupClient.Snapshot.fresh=true;CompactStartupClient.next=CompactStartupClient.Snapshot.known();coldPolicy="";presents=resumes=verifies=fullscreens=statuses=departures=suspends=homeReturns=returnedTask=0;externalGuard=delayed=holdFullscreen=peerResume=peerVerify=holdStatus=false;held=heldStatus=null;TestingProfiles.nav="N1";fullscreenCode="ROOT_UNAVAILABLE";android.app.Activity.focused=true;alwaysMiss=resumeMiss=bootstrapMode=statusAbsentOnce=resumeUserActivity=verifyHidden=false;statusTop=null;first="TASK_OBSERVATION_UNCERTAIN";
NavigationProvider.launches=0;MediaEventTrace.events.clear();workMs=0;android.view.View.jobs.clear();}}
''')
            (package / 'Harness.java').write_text(r'''package com.cbkii.ts18launcher;
public class Harness {
static void check(boolean b,String m){if(!b)throw new AssertionError(m+" presents="+RawFreeformTaskBackend.presents+" resumes="+RawFreeformTaskBackend.resumes+" verifies="+RawFreeformTaskBackend.verifies+" statuses="+RawFreeformTaskBackend.statuses+" configured="+ (m.isEmpty()?"": "see phase"));}
static NavigationWindowController start(NativeNavigationPanel p){NavigationWindowController c=new NavigationWindowController(new android.app.Activity(),p);c.onHomeVisible();CompactStartupClient.deliver();return c;}
static void recoveryEdge(String edge) {
 RawFreeformTaskBackend.reset();
 NativeNavigationPanel p=new NativeNavigationPanel();
 NavigationWindowController c;
 switch (edge) {
 case "touch-retry":
   TestingProfiles.nav="N2";CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();
   c=start(p);RawFreeformTaskBackend.delayed=true;p.retry.run();
   check(RawFreeformTaskBackend.held!=null,"Retry not in flight");
   c.cancelAutomaticColdStart("touch");
   RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
   check(!"manual".equals(RawFreeformTaskBackend.coldPolicy),"superseded Retry retained manual launch admission");
   android.os.SystemClock.now+=90000;
   CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();
   c.onHomeVisible(true);android.view.View.drain();
   check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"HOME lost late Retry task "+p.error);
   break;
 case "drawer":
 case "return":
   TestingProfiles.nav="N2";RawFreeformTaskBackend.first="BOOTSTRAP_PENDING";
   CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();
   c=start(p);p.retry.run();
   check(RawFreeformTaskBackend.presents==1&&p.starting.startsWith("Starting Maps"),"Retry not observing bootstrap");
   c.cancelAutomaticColdStart("touch");
   android.os.SystemClock.now+=90000;
   if ("drawer".equals(edge)) {
     int[] opened={0};c.openLauncherOverlay(()->opened[0]++);
     check(opened[0]==1&&RawFreeformTaskBackend.suspends==1,"drawer inherited cancelled Retry "+p.error);
   } else {
     CompactStartupClient.next=CompactStartupClient.Snapshot.known();
     CompactStartupClient.deliver();
     c.onHomeVisible(true);android.view.View.drain();
     check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"explicit HOME inherited cancelled Retry "+p.error);
   }
   check(!"manual".equals(RawFreeformTaskBackend.coldPolicy),"manual admission survived input yield");
   break;
 case "new-host":
   CompactStartupClient.Snapshot.fresh=false;RawFreeformTaskBackend.first="HIDDEN";
   c=start(p);
   check(!c.startupNavigationReady(),"stale host was ready");
   CompactStartupClient.Snapshot.fresh=true;CompactStartupClient.next=CompactStartupClient.Snapshot.known();
   CompactStartupClient.next.activityInstance=2;
   CompactStartupClient.deliver();
   check(c.startupNavigationReady()&&p.configured==1,"new host invalidated its own fresh presentation");
   android.view.View.drain();
   check(RawFreeformTaskBackend.verifies==0&&RawFreeformTaskBackend.presents==1,"new host caused duplicate task work");
   break;
 case "timeout-back":
   c=start(p);android.view.View.drain();
   RawFreeformTaskBackend.delayed=true;c.restorePresentationAfterStaging();
   check(RawFreeformTaskBackend.held!=null,"missing maintenance callback before timeout");
   android.os.SystemClock.now=RawFreeformTaskBackend.deadline-500;
   long receipt=android.os.SystemClock.now;
   CompactStartupClient.back(42);
   RawFreeformTaskBackend.delayed=false;android.view.View.drain();
   check(RawFreeformTaskBackend.homeReturns==1&&RawFreeformTaskBackend.deadline==receipt+12000,
         "timeout dropped current BACK or extended its deadline");
   break;
 case "superseded-back":
 case "expired-back":
 case "queued-back":
   c=start(p);android.view.View.drain();
   RawFreeformTaskBackend.delayed=true;c.restorePresentationAfterStaging();
   long backTime=android.os.SystemClock.now;
   CompactStartupClient.back(42);
   if ("superseded-back".equals(edge)) c.launchAfterSuspension(()->{});
   android.os.SystemClock.now+=("expired-back".equals(edge)?12001:500);
   RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
   if ("queued-back".equals(edge))
     check(RawFreeformTaskBackend.homeReturns==1&&RawFreeformTaskBackend.deadline==backTime+12000,"queued BACK reset its deadline");
   else
     check(RawFreeformTaskBackend.homeReturns==0,"obsolete BACK reached the worker");
   break;
 case "hidden":
   c=start(p);android.view.View.drain();
   RawFreeformTaskBackend.delayed=true;
   c.restorePresentationAfterStaging();
   check(RawFreeformTaskBackend.held!=null,"warm resume missing");
   c.onHomeStopped();
   RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
   check(CompactStartupClient.latest.suspensions==1,"hidden warm resume kept polling");
   break;
 default:
   c=start(p);android.view.View.drain();RawFreeformTaskBackend.fullscreenCode=edge;
   c.openFullscreen(null);c.onHomeStopped();
   check(NavigationProvider.launches==1,"no ordinary fallback");
   android.os.SystemClock.now+=90000;
   CompactStartupClient.back(42);
   check(RawFreeformTaskBackend.homeReturns==1&&RawFreeformTaskBackend.returnedTask==42,"BACK lost to old presentation budget "+p.error);
   check(RawFreeformTaskBackend.deadline==android.os.SystemClock.now+12000&&!"manual".equals(RawFreeformTaskBackend.coldPolicy),
         "BACK enlarged cold admission");
   check(!c.startupNavigationReady(),"rejected BACK fabricated a presentation");
 }
 c.destroy();
}
public static void main(String[] args)throws Exception{
 if(args.length>0){recoveryEdge(args[0]);return;}
 RawFreeformTaskBackend.reset();NativeNavigationPanel p=new NativeNavigationPanel();start(p);android.view.View.drain();
 check(p.configured==1&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.statuses==2,"transient acquisition never recovered");
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="COMPONENT_UNKNOWN";p=new NativeNavigationPanel();start(p);android.view.View.drain();
 check(p.configured==1&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.statuses==2,"missing top Activity never recovered");
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="BOOTSTRAP_PENDING";p=new NativeNavigationPanel();start(p);android.view.View.drain();
 check(p.configured==1&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes==1,"bootstrap duplicated launch");
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="BOOTSTRAP_PENDING";RawFreeformTaskBackend.resumeMiss=true;p=new NativeNavigationPanel();start(p);android.view.View.drain();
 check(p.configured==1&&RawFreeformTaskBackend.resumes==1,"foreground mismatch had no follow-up");
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="HIDDEN";CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);p=new NativeNavigationPanel();start(p);
 check(p.configured==0,"geometry incorrectly claimed visibility");CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();check(p.configured==1&&RawFreeformTaskBackend.presents==1,"surface recovery relaunched task");
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.alwaysMiss=true;p=new NativeNavigationPanel();start(p);android.view.View.drain();
 check(RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.statuses==4&&p.error.contains("TASK_OBSERVATION_UNCERTAIN"),"recovery budget not enforced");
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.alwaysMiss=true;RawFreeformTaskBackend.workMs=20000;p=new NativeNavigationPanel();start(p);android.view.View.drain();
 check(android.os.SystemClock.now<=46000&&RawFreeformTaskBackend.presents==1&&p.error.contains("ACTION_TIMEOUT"),"elapsed recovery deadline ignored");
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();NavigationWindowController c=start(p);c.onHomeStopped();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==1,"recovery ran after HOME stopped");c.onHomeVisible();android.view.View.drain();check(p.configured==1,"real HOME return failed to recover");
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="ROOT_UNAVAILABLE";p=new NativeNavigationPanel();start(p);android.view.View.drain();p.fullscreen.run();
 check(NavigationProvider.launches==1&&RawFreeformTaskBackend.fullscreens==0,"explicit fallback depended on failed root");
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="ROOT_UNAVAILABLE";p=new NativeNavigationPanel();c=start(p);p.retry.run();android.view.View.drain();c.openFullscreen(null);
 check(RawFreeformTaskBackend.fullscreens==1,"successful recovery retained stale root failure");
 check(!NavigationRecoveryPolicy.ordinaryFullscreenAllowed("FULLSCREEN_POLICY_BLOCKED"),"permission policy bypassed");
 check(!NavigationRecoveryPolicy.ordinaryFullscreenAllowed("TASK_OBSERVATION_UNCERTAIN")&&!NavigationRecoveryPolicy.ordinaryFullscreenAllowed("NO_RESPONSE"),"uncertain native result replayed via fallback");
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);c.destroy();android.view.View.drain();check(RawFreeformTaskBackend.presents==1,"destroyed session retried");
 // Fullscreen uncertainty must remain fullscreen across read-only follow-ups.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="ROOT_UNAVAILABLE";p=new NativeNavigationPanel();c=start(p);
 RawFreeformTaskBackend.first="TASK_OBSERVATION_UNCERTAIN";p.retry.run();android.view.View.drain();
 RawFreeformTaskBackend.fullscreenCode="TASK_OBSERVATION_UNCERTAIN";int before=RawFreeformTaskBackend.presents;
 c.openFullscreen(null);android.view.View.drain();check(RawFreeformTaskBackend.presents==before&&RawFreeformTaskBackend.fullscreens==2,"fullscreen goal became compact or repeated unchanged mutation");
 // A genuine HOME return supersedes even an unresolved fullscreen intent.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 RawFreeformTaskBackend.fullscreenCode="TASK_OBSERVATION_UNCERTAIN";before=RawFreeformTaskBackend.presents;
 c.openFullscreen(null);long goalDeadline=RawFreeformTaskBackend.deadline;c.onHomeStopped();c.onHomeVisible();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==before&&RawFreeformTaskBackend.fullscreens==1&&p.configured>0,"HOME return replayed obsolete fullscreen intent");
 // False focus triggers guarded departure; an overlay still appears and parks the map.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 android.app.Activity.focused=false;c.onHomeFocusLost();android.view.View.drain();
 check(RawFreeformTaskBackend.departures==1,"focus loss failed to request guarded departure");
 int[] drawer={0};c.openLauncherOverlay(()->drawer[0]++);android.view.View.drain();
 check(drawer[0]==1&&RawFreeformTaskBackend.suspends==1,"unfocused drawer failed to park map");
 // HOME View focus cannot prove that a foreign task is behind the drawer.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 int[] focusedDrawer={0};c.openLauncherOverlay(()->focusedDrawer[0]++);
 check(focusedDrawer[0]==1&&RawFreeformTaskBackend.suspends==1,"focused drawer left foreign map unparked");
 // Show immediately even while acquiring; park exactly once after adopting the late task.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 int[] earlyDrawer={0};c.openLauncherOverlay(()->earlyDrawer[0]++);
 check(earlyDrawer[0]==1&&RawFreeformTaskBackend.suspends==0,"drawer blocked on admitted acquisition");
 RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());android.view.View.drain();
 check(earlyDrawer[0]==1&&RawFreeformTaskBackend.suspends==1&&RawFreeformTaskBackend.presents==1&&p.configured==0,"late task covered drawer or restarted presentation");c.destroy();
 // A newer external app intent cancels queued parking so it cannot focus HOME later.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 c.openLauncherOverlay(()->{});int[] external={0};c.launchAfterSuspension(()->external[0]++);
 RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());android.view.View.drain();
 check(external[0]==1&&RawFreeformTaskBackend.suspends==0&&p.configured==0,"obsolete drawer parking stole external app focus");c.destroy();
 // The drawer parking watchdog can expire after HOME stopped. No replay or null backend.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 RawFreeformTaskBackend.delayed=true;c.openLauncherOverlay(()->{});c.onHomeStopped();android.view.View.drain();
 RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 check(RawFreeformTaskBackend.suspends==1&&RawFreeformTaskBackend.departures==0,"uncertain parking replayed after timeout");c.destroy();
 // A stronger HOME stop supersedes the delayed focus-loss check.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 android.app.Activity.focused=false;c.onHomeFocusLost();c.onHomeStopped();android.view.View.drain();
 check(RawFreeformTaskBackend.departures==1,"focus timer duplicated HOME departure");c.destroy();
 // Recents can replace HOME directly after a touch yields an in-flight cold
 // request. No launcher shortcut runs launchAfterSuspension on this path.
 for(boolean returnedFirst:new boolean[]{true,false}){
   RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;
   p=new NativeNavigationPanel();c=start(p);c.cancelAutomaticColdStart("touch");
   c.onHomeStopped();
   if(returnedFirst)c.onHomeVisible();
   RawFreeformTaskBackend.delayed=false;
   RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());android.view.View.drain();
   if(!returnedFirst){
     check(RawFreeformTaskBackend.departures==1&&RawFreeformTaskBackend.externalGuard
           &&p.configured==0,"yielded compact map had no external foreground guard");
     c.onHomeVisible();android.view.View.drain();
   }
   check(c.startupNavigationReady()&&RawFreeformTaskBackend.resumes==1
         &&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.departures==(returnedFirst?0:1),
         "Recents return after yield stranded the map or replayed the cold start, returnedFirst="+returnedFirst);
   c.destroy();
 }
 // An external app can win focus before an already admitted N2 callback identifies Maps.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;
 p=new NativeNavigationPanel();c=start(p);c.launchAfterSuspension(()->{});c.onHomeStopped();
 RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());android.view.View.drain();
 check(RawFreeformTaskBackend.departures==1&&RawFreeformTaskBackend.externalGuard&&RawFreeformTaskBackend.suspends==0&&p.configured==0,"late compact task left over external app");c.destroy();
 for(String invalid:new String[]{"settings.SettingsActivity","UnknownActivity","SplashActivity"}){
   RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;
   p=new NativeNavigationPanel();c=start(p);c.launchAfterSuspension(()->{});c.onHomeStopped();
   RawFreeformTaskBackend.held.onResult(NavigationHelperResult.parse(RawFreeformTaskBackend.good().raw.replace("MwmActivity",invalid)));
   android.view.View.drain();check(RawFreeformTaskBackend.departures==0,"external departure touched "+invalid);c.destroy();
 }
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;
 p=new NativeNavigationPanel();c=start(p);c.launchAfterSuspension(()->{});c.onHomeStopped();c.onHomeVisible(true);
 RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());android.view.View.drain();
 check(RawFreeformTaskBackend.departures==0,"late callback expanded Maps after HOME returned");c.destroy();
 // A successful fullscreen goal is complete; a resumed HOME without onStop may compact again.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 RawFreeformTaskBackend.fullscreenCode="SUCCESS";c.openFullscreen(null);c.onHomeVisible(true);android.view.View.drain();
 check(RawFreeformTaskBackend.fullscreens==1&&p.configured==2,"completed fullscreen goal stole HOME again");
 // A mode-only fullscreen result with old compact bounds must remain a failure.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 RawFreeformTaskBackend.fullscreenCode="BAD_BOUNDS";c.openFullscreen(null);
 check(p.error.contains("Fullscreen unavailable"),"compact bounds accepted as fullscreen");
 // N2 owns only its bounded normal bootstrap across HOME stopping.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.first="BOOTSTRAP_PENDING";RawFreeformTaskBackend.bootstrapMode=true;
 p=new NativeNavigationPanel();c=start(p);c.onHomeStopped();android.view.View.drain();
 check(RawFreeformTaskBackend.statuses==2&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes==1&&RawFreeformTaskBackend.departures==0,"normal bootstrap observation/repair lost at HOME stop");
 // An authenticated renderer edge may end the bootstrap delay, not verify the task.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.first="BOOTSTRAP_PENDING";
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,-1);
 p=new NativeNavigationPanel();c=start(p);
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,true,83);CompactStartupClient.deliver();
 check(RawFreeformTaskBackend.statuses==1&&RawFreeformTaskBackend.resumes==0,"foreign renderer consumed the bootstrap delay");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();
 check(RawFreeformTaskBackend.statuses==2&&RawFreeformTaskBackend.resumes==1&&c.startupNavigationReady(),
       "fresh map was held behind a bootstrap timer");
 android.view.View.drain();check(RawFreeformTaskBackend.statuses==2&&RawFreeformTaskBackend.presents==1,
       "timed observation replayed after the renderer edge");c.destroy();
 // HOME input during the read-only wait must not leave a stale "recovering" claim.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.first="BOOTSTRAP_PENDING";
 p=new NativeNavigationPanel();c=start(p);
 check(!p.error.contains("BOOTSTRAP_PENDING")&&p.starting.equals("Starting Maps…"),"diagnostic codes leaked into the map panel");
 c.cancelAutomaticColdStart("touch");android.view.View.drain();
 check(p.starting.startsWith("Map start paused")&&RawFreeformTaskBackend.statuses==1
       &&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes==0,"cancelled bootstrap still advertised recovery");
 p.retry.run();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"panel tap did not restore the accepted task");c.destroy();
 // A new singleTask HOME intent after a user yield may arrive much later without an onStop.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.first="BOOTSTRAP_PENDING";
 p=new NativeNavigationPanel();c=start(p);c.cancelAutomaticColdStart("touch");
 android.os.SystemClock.now+=90000;c.onHomeVisible();android.view.View.drain();
 check(RawFreeformTaskBackend.statuses==1&&RawFreeformTaskBackend.resumes==0,"ordinary visibility undid a yield");
 c.onHomeVisible(true);android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes==1,
       "late explicit HOME inherited an expired bootstrap budget: "+p.error);c.destroy();
 // Retry can arrive after am start, before HOME stops under Splash, and before
 // the controller receives the worker result. Only a proven N2 launch may continue.
 for(boolean delayedTask:new boolean[]{false,true}){
   RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;
   p=new NativeNavigationPanel();c=start(p);
   c.cancelAutomaticColdStart("touch");p.retry.run();c.onHomeStopped();
   RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.statusAbsentOnce=delayedTask;
   String launch="FAIL method=N2 launched=1 user=0 package=app.organicmaps.incar ";
   RawFreeformTaskBackend.held.onResult(NavigationHelperResult.parse(launch+(delayedTask
       ? "code=TASK_NOT_FOUND" : "code=BOOTSTRAP_PENDING display=0 task=42 windowingMode=1 component=app.organicmaps.incar/app.organicmaps.SplashActivity")));
   android.view.View.drain();
   check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes==1
         &&RawFreeformTaskBackend.departures==0,"Retry lost admitted N2 bootstrap while HOME stopped");
   c.destroy();
 }
 for(String rejected:new String[]{"method=N2 launched=0 user=0","method=N2 launched=1 user=10","method=N1 launched=1 user=0"}){
   RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;
   p=new NativeNavigationPanel();c=start(p);c.cancelAutomaticColdStart("touch");p.retry.run();c.onHomeStopped();
   RawFreeformTaskBackend.held.onResult(NavigationHelperResult.parse("FAIL code=TASK_NOT_FOUND package=app.organicmaps.incar "+rejected));
   android.view.View.drain();
   check(!c.startupNavigationBusy()&&RawFreeformTaskBackend.statuses==1&&RawFreeformTaskBackend.presents==1
         &&RawFreeformTaskBackend.resumes==0,"unproven launch took over while HOME stopped");c.destroy();
 }
 // Switching out of an active N2 transaction revokes its HOME-stop exception.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;
 p=new NativeNavigationPanel();c=start(p);TestingProfiles.nav="N1";c.onHomeVisible();
 java.lang.reflect.Field bootstrap=NavigationWindowController.class.getDeclaredField("normalBootstrapInFlight");bootstrap.setAccessible(true);
 check(!bootstrap.getBoolean(c),"cancelled N2 retained HOME-stop exception");c.destroy();android.view.View.drain();
 // In-flight Retry is acknowledged/coalesced and older results cannot win.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 java.lang.reflect.Method retry=NavigationWindowController.class.getDeclaredMethod("retry");retry.setAccessible(true);
 retry.invoke(c);retry.invoke(c);RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 android.view.View.drain();check(p.configured==1&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes==1,"queued Retry failed to reuse the admitted task once");
 // Queued Retry must run once within the original tap budget, even behind a slow worker.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 int[] manualRequests={0};c.setExplicitNavigationListener(()->manualRequests[0]++);
 android.os.SystemClock.now=4000;p.retry.run();android.os.SystemClock.now=27000;
 RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 check(manualRequests[0]==1 && RawFreeformTaskBackend.deadline==49000,"queued Retry replayed the action or extended its deadline");
 check(CompactStartupClient.latest.admissions==2,"Retry did not renew bounded peer observation");c.destroy();
 // A side-rail tap behind a slow acquisition must also preserve its original deadline.
 for(boolean expired:new boolean[]{false,true}){
   RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;RawFreeformTaskBackend.fullscreenCode="SUCCESS";
   p=new NativeNavigationPanel();c=start(p);manualRequests[0]=0;c.setExplicitNavigationListener(()->manualRequests[0]++);
   android.os.SystemClock.now=4000;c.openFullscreen(null);android.os.SystemClock.now=expired?50000:27000;
   RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
   check(manualRequests[0]==1&&RawFreeformTaskBackend.fullscreens==(expired?0:1)
         &&(expired?p.error.contains("ACTION_TIMEOUT"):RawFreeformTaskBackend.deadline==49000),
         "queued side-rail action was replayed or renewed");
   CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();CompactStartupClient.deliver();
   check(RawFreeformTaskBackend.fullscreens==(expired?0:1),"late peer replayed a finished side-rail request");c.destroy();
 }
 // Watchdog expiry is an ambiguous result. Find any task admitted by the old operation first.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 android.os.SystemClock.now=21000;p.retry.run();RawFreeformTaskBackend.delayed=false;
 android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes==1
       &&RawFreeformTaskBackend.deadline==66000,"queued Retry blindly launched after watchdog expiry");
 RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 check(p.configured==1,"late result undid watchdog recovery");c.destroy();
 // A matching renderer cannot override a known hidden or undrawn window.
 for(String issue:new String[]{"INVISIBLE","UNDRAWN"}){
   RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first=issue;p=new NativeNavigationPanel();c=start(p);
   check(!c.startupNavigationReady() && p.configured==0,"invisible map immediately declared ready: "+issue);
   android.view.View.drain();
   check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes==1,
         "did not recover hidden task in place: "+issue);c.destroy();
 }
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="INVISIBLE";RawFreeformTaskBackend.verifyHidden=true;
 p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 check(!c.startupNavigationReady() && p.configured==0 && p.error.contains("PRESENTATION_UNCONFIRMED")
       && RawFreeformTaskBackend.presents==1 && RawFreeformTaskBackend.resumes<=3,
       "persistent hidden stack escaped recovery budget");c.destroy();
 // Expired HOME receipts should not latch every subsequent HOME in the same launcher instance.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.alwaysMiss=true;p=new NativeNavigationPanel();c=start(p);
 android.view.View.drain();int failedAttempts=RawFreeformTaskBackend.presents;
 android.os.SystemClock.now+=60000;RawFreeformTaskBackend.alwaysMiss=false;
 c.onHomeVisible();check(RawFreeformTaskBackend.presents==failedAttempts,"layout revived a failed request");
 c.onHomeVisible(true);android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==failedAttempts,"warm HOME stranded behind the old failure");c.destroy();
 // Retry can land on the app's settings. A long stay must not retain the old launch deadline.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 RawFreeformTaskBackend.resumeUserActivity=true;p.retry.run();
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);CompactStartupClient.deliver();
 android.os.SystemClock.now+=90000;RawFreeformTaskBackend.resumeUserActivity=false;
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"old Retry timed out after Maps settings closed");c.destroy();
 // A pre-dispatch refusal while reading cold preferences must require a new enabled receipt.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.first="AUTOSTART_DISABLED_OR_UNAVAILABLE";
 p=new NativeNavigationPanel();c=start(p);
 check(!c.startupNavigationBusy(),"undispatched work retained bootstrap authority");
 RawFreeformTaskBackend.statusAbsentOnce=true;
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,false,false,-1);CompactStartupClient.deliver();
 check(RawFreeformTaskBackend.presents==1,"disabled consent relaunched Maps");
 android.os.SystemClock.now+=500;CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==2,"fresh enabled receipt failed to recover");c.destroy();
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="AUTOSTART_DISABLED_OR_UNAVAILABLE";
 p=new NativeNavigationPanel();c=start(p);
 check(RawFreeformTaskBackend.presents==1,"refusal retried without new evidence");
 CompactStartupClient.deliver();check(RawFreeformTaskBackend.presents==1,"stale receipt rearmed a refusal");
 android.os.SystemClock.now+=500;CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==2,"same-value fresh receipt was ignored");c.destroy();
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="AUTOSTART_DISABLED_OR_UNAVAILABLE";
 RawFreeformTaskBackend.alwaysMiss=true;p=new NativeNavigationPanel();c=start(p);
 for(int i=0;i<30;i++){android.os.SystemClock.now+=500;CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();}
 check(RawFreeformTaskBackend.presents==2,"repeated refusals escaped single consent refresh");c.destroy();
 // A task may appear with Settings already in front between discovery and cold admission.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.first="USER_ACTIVITY";
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);p=new NativeNavigationPanel();c=start(p);
 check(c.startupTaskId()==42&&!c.startupNavigationBusy()&&p.starting.contains("Open in Maps")&&p.error.isEmpty(),
       "initial Maps settings became a terminal launch failure");
 android.os.SystemClock.now+=90000;CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();
 android.view.View.drain();check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"settings return duplicated launch");c.destroy();
 // Repeated HOME visibility is not a new HOME admission after real input.
 RawFreeformTaskBackend.reset();CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();p=new NativeNavigationPanel();c=start(p);
 c.cancelAutomaticColdStart();c.onHomeVisible();CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==0,"duplicate visibility erased genuine input yield");
 c.onHomeVisible(true);android.view.View.drain();check(RawFreeformTaskBackend.presents==1,"explicit HOME did not rearm");c.destroy();
 // User interaction cancels an unfinished automatic operation; a late result cannot win.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 c.cancelAutomaticColdStart();check(c.startupNavigationBusy(),"in-flight ownership discarded on yield");RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 android.view.View.drain();check(p.configured==0&&!c.startupNavigationBusy(),"late automatic result won after user interaction");
 int yieldedPresents=RawFreeformTaskBackend.presents;c.onHomeVisible();CompactStartupClient.deliver();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==yieldedPresents,"HOME/peer callback replayed yielded admission");c.destroy();
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();check(p.configured>0,"initial warm task missing");
 c.cancelAutomaticColdStart();check(c.startupNavigationReady(),"HOME input revoked an already presented healthy map");
 c.onHomeStopped();c.onHomeVisible();android.view.View.drain();
 check(c.startupNavigationReady(),"user yield prevented healthy warm-task HOME reuse");c.destroy();
 // Yielded N2 completion must release bootstrap ownership and adopt the accepted task.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 check(bootstrap.getBoolean(c),"N2 bootstrap not entered");c.cancelAutomaticColdStart();RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 java.lang.reflect.Field adopted=NavigationWindowController.class.getDeclaredField("activeTaskId");adopted.setAccessible(true);
 check(!bootstrap.getBoolean(c)&&!c.startupNavigationBusy()&&p.configured==0,"yielded N2 kept bootstrap or presented");
 check(adopted.getInt(c)==42,"yielded admission lost its accepted task identity");
 RawFreeformTaskBackend.delayed=false;c.onHomeStopped();c.onHomeVisible();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==1&&c.startupNavigationReady(),"yielded N2 did not reuse the same task");c.destroy();
 // A user can open the drawer long after automatic N2 yielded its admitted task.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 c.cancelAutomaticColdStart();RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 android.os.SystemClock.now+=150000;
 int[] lateDrawer={0};c.openLauncherOverlay(()->lateDrawer[0]++);android.view.View.drain();
 check(lateDrawer[0]==1&&RawFreeformTaskBackend.suspends==1&&p.error.isEmpty(),
       "old bootstrap deadline blocked drawer parking: "+p.error);
 check(RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.fullscreens==0&&"deny".equals(RawFreeformTaskBackend.coldPolicy),
       "drawer renewed automatic launch authority");c.destroy();
 // Manual authority expires with its explicit dispatch, including successful warm fullscreen.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.fullscreenCode="SUCCESS";p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 c.openFullscreen(null);CompactStartupClient.next=new CompactStartupClient.Snapshot(true,false,true,42);CompactStartupClient.deliver();
 c.onHomeStopped();c.onHomeVisible();android.view.View.drain();
 check("deny".equals(RawFreeformTaskBackend.coldPolicy),"completed explicit action leaked manual cold authority after opt-out");c.destroy();
 // Captured LAUNCH_PENDING continuation retains user authority and reacquires the same task.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.fullscreenCode="SUCCESS";p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 RawFreeformTaskBackend.pendingThenReady=true;int navigationLaunches=NavigationProvider.launches;
 c.openFullscreen(null);android.view.View.drain();
 check(RawFreeformTaskBackend.fullscreens==2&&NavigationProvider.launches==navigationLaunches,"pending fullscreen lost its user request or opened a second task");
 check(!"manual".equals(RawFreeformTaskBackend.coldPolicy),"settled request leaked manual authority");c.destroy();
 // Source icons remain independent; superseded map callback cannot change the new action.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);
 int[] opened={0};c.launchAfterSuspension(()->opened[0]++);check(opened[0]==1,"source icon waits for callback");RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 android.view.View.drain();check(opened[0]==1&&p.configured==0,"source icon lost or old callback accepted");
 // A source tap is synchronous, survives HOME stop and does not request map parking.
 check(opened[0]==1&&RawFreeformTaskBackend.suspends==0,"source still waits for map parking");
 c.onHomeStopped();android.view.View.drain();check(opened[0]==1,"source intent duplicated at HOME stop");
 // N2 absent-task recovery must reacquire, rather than observe the same absence forever.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.statusAbsentOnce=true;RawFreeformTaskBackend.first="TASK_NOT_FOUND";p=new NativeNavigationPanel();start(p);android.view.View.drain();
 check(p.configured==1&&RawFreeformTaskBackend.presents==2,"confirmed N2 absence did not reacquire");
 // No stale queued launch after HOME stops; returning HOME requires a fresh user tap.
 NavigationOverlayGate gate=new NavigationOverlayGate();gate.onVisible();gate.request(()->opened[0]++);gate.onStopped();gate.onSettled();gate.onVisible();check(opened[0]==1,"stale launch delivered on return");
 // An unresponsive backend terminates at the admission deadline, with no callback needed.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.delayed=true;p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 check(android.os.SystemClock.now==46000&&p.error.contains("ACTION_TIMEOUT"),"watchdog failed");
 RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());check(p.configured==0,"timed-out callback accepted");
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N0";p=new NativeNavigationPanel();c=start(p);c.openFullscreen(null);android.view.View.drain();
 check(RawFreeformTaskBackend.presents==0&&RawFreeformTaskBackend.fullscreens==0&&NavigationProvider.launches==1,"N0 depends on root");
 // Unresolved preference is fail-closed; opt-out is passed to the sole helper owner.
 RawFreeformTaskBackend.reset();CompactStartupClient.next=null;p=new NativeNavigationPanel();c=start(p);
 check(RawFreeformTaskBackend.presents==0&&!c.startupNavigationReady(),"unresolved preference admitted navigation");
 CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();CompactStartupClient.next.acquisitionEnded=true;CompactStartupClient.deliver();
 check("STARTUP_UNAVAILABLE".equals(p.error)&&p.retry!=null,"exhausted acquisition still shows waiting");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady(),"late authenticated evidence failed to recover on first HOME");c.destroy();
 RawFreeformTaskBackend.reset();CompactStartupClient.next=new CompactStartupClient.Snapshot(true,false,false,-1);p=new NativeNavigationPanel();c=start(p);
 check("deny".equals(RawFreeformTaskBackend.coldPolicy),"disabled preference admitted automatic cold launch");c.destroy();
 RawFreeformTaskBackend.reset();CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,true,99);p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 check(!c.startupNavigationReady(),"wrong renderer task was ready");c.destroy();
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();boolean[] ready={false};c=new NavigationWindowController(new android.app.Activity(),p);c.setStartupListener((ok,why)->ready[0]=ok);c.onHomeVisible();CompactStartupClient.deliver();android.view.View.drain();
 check(ready[0],"known renderer not ready");CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);CompactStartupClient.deliver();
 check(!ready[0]&&!c.startupNavigationReady(),"renderer readiness loss was not reported");c.destroy();
 // P0: initial pixels then a transient renderer gap must recover through read-only
 // N2 task verification plus fresh peer pixels, without another resize/focus/launch.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 RawFreeformTaskBackend.peerVerify=true;
 int renderedPresents=RawFreeformTaskBackend.presents,renderedResumes=RawFreeformTaskBackend.resumes;
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);CompactStartupClient.deliver();
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady(),"fresh peer pixels rejected after successful map presentation");
 check(RawFreeformTaskBackend.presents==renderedPresents&&RawFreeformTaskBackend.resumes==renderedResumes,"renderer observation gap mutated a healthy task");c.destroy();
 // A manually recreated Maps task is offered to the root verifier despite stale cache.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();c.onHomeStopped();
 CompactStartupClient.back(43);check(RawFreeformTaskBackend.homeReturns==1&&RawFreeformTaskBackend.returnedTask==43,"stale task cache swallowed authenticated BACK");
 check(!c.startupNavigationReady(),"refused root return fabricated compact readiness");c.destroy();
 // Typed bridge completion needs current renderer evidence, never invented drawn flags.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 int priorResumes=RawFreeformTaskBackend.resumes;c.onHomeStopped();RawFreeformTaskBackend.peerResume=true;
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);CompactStartupClient.deliver();c.onHomeVisible();
 check(!c.startupNavigationReady(),"typed task result invented renderer readiness");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.resumes==priorResumes+1,"current peer surface did not complete typed resume");c.destroy();
 // A stopped peer cannot publish the missing frame until HOME restores its task.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 c.onHomeStopped();RawFreeformTaskBackend.peerResume=true;
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);CompactStartupClient.deliver();
 c.onHomeVisible(true);int pendingResume=RawFreeformTaskBackend.resumes;
 check(!c.startupNavigationReady(),"renderer absent on first return");
 c.onHomeVisible();check(RawFreeformTaskBackend.resumes==pendingResume,"duplicate layout repeated task work");
 c.onHomeStopped();
 check(android.view.View.jobs.isEmpty(),"stopped HOME retained renderer timer");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();
 check(!c.startupNavigationReady(),"late peer frame certified a hidden map");
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);CompactStartupClient.deliver();
 c.onHomeVisible(true);
 check(RawFreeformTaskBackend.resumes==pendingResume+1,"stale frame wait prevented real HOME return");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"fresh warm HOME did not recover");c.destroy();
 // A late reply must not create a new frame wait after stop either.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 c.onHomeStopped();RawFreeformTaskBackend.delayed=true;
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);CompactStartupClient.deliver();
 c.onHomeVisible(true);pendingResume=RawFreeformTaskBackend.resumes;c.onHomeStopped();
 RawFreeformTaskBackend.delayed=false;RawFreeformTaskBackend.held.onResult(RawFreeformTaskBackend.good());
 c.onHomeVisible(true);
 check(RawFreeformTaskBackend.resumes==pendingResume+1,"late warm callback recreated hidden frame wait");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"late response replayed cold start");c.destroy();
 // HOME arriving during accepted fullscreen work supersedes its late result.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 RawFreeformTaskBackend.fullscreenCode="SUCCESS";RawFreeformTaskBackend.holdFullscreen=true;c.openFullscreen(null);
 check(RawFreeformTaskBackend.held!=null,"fullscreen operation was not held");
 c.onHomeVisible(true);RawFreeformTaskBackend.held.onResult(NavigationHelperResult.parse(RawFreeformTaskBackend.good().raw.replace("windowingMode=5","windowingMode=1").replace("bounds=0,100,1100,700","bounds=0,0,0,0")));android.view.View.drain();
 check(RawFreeformTaskBackend.fullscreens==1&&c.startupNavigationReady(),"late fullscreen replayed after HOME");c.destroy();
 // Explicit OFF still allows discovery and adoption of a manually created task.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.presents=1;CompactStartupClient.next=new CompactStartupClient.Snapshot(true,false,true,42);p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 check(RawFreeformTaskBackend.presents==1&&c.startupNavigationReady(),"opt-out blocked warm task adoption");c.destroy();
 check("N1".equals(NavigationHelperResult.parse("OK method=N1 naviName=foo_method=N2").method),"vendor metadata overrode exact method token");
 // HOME input while an already-presented task awaits renderer evidence releases the startup lane
 // but keeps observing: the late frame verifies the map without any further task mutation.
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.first="HIDDEN";
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);p=new NativeNavigationPanel();c=start(p);
 int presentsBeforeYield=RawFreeformTaskBackend.presents,resumesBeforeYield=RawFreeformTaskBackend.resumes;
 c.cancelAutomaticColdStart();check(!c.startupNavigationBusy(),"renderer wait held the startup lane after HOME input");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();
 check(c.startupNavigationReady(),"late frame of an already-presented map was discarded after HOME input");
 check(RawFreeformTaskBackend.presents==presentsBeforeYield&&RawFreeformTaskBackend.resumes==resumesBeforeYield,"accepting renderer evidence mutated the task");c.destroy();
 // Explicit Retry replaces a renderer wait rather than waiting on its stale epoch.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="HIDDEN";
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);p=new NativeNavigationPanel();c=start(p);
 retry.invoke(c);check(RawFreeformTaskBackend.resumes==1,"Retry remained stuck behind a renderer wait");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"Retry duplicated the task or failed to accept fresh renderer evidence");c.destroy();
 // A definite pre-dispatch focus refusal recovers when the same HOME becomes eligible.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="STARTUP_FOCUS_CHANGED";p=new NativeNavigationPanel();c=start(p);
 android.view.View.drain();check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==2,"focus refusal stayed terminal");c.destroy();
 // An unrelated foreground owner suppresses retry until an explicit safe HOME focus event.
 RawFreeformTaskBackend.reset();RawFreeformTaskBackend.first="STARTUP_FOCUS_CHANGED";android.app.Activity.focused=false;p=new NativeNavigationPanel();c=start(p);
 android.view.View.drain();check(RawFreeformTaskBackend.presents==1,"focus refusal retried over another owner");
 android.app.Activity.focused=true;c.onHomeFocusAvailable();android.view.View.drain();check(c.startupNavigationReady(),"safe focus did not rearm compact request");c.destroy();
 // First HOME must survive cosmetic expiry in either provider/media ordering.
 for(boolean peerFirst:new boolean[]{true,false}) {
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N2";RawFreeformTaskBackend.first="HIDDEN";
 CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();p=new NativeNavigationPanel();c=start(p);
 c.deferAutomaticStartupPresentation(true);c.finishLoaderPresentation();
 if(peerFirst){CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();}
 check(RawFreeformTaskBackend.presents==0,"media reservation ignored");
 c.deferAutomaticStartupPresentation(false);
 if(!peerFirst){CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();}
 android.view.View.drain();check(RawFreeformTaskBackend.presents==1&&c.startupNavigationReady(),"first HOME needed re-entry after loader expiry / media release");c.destroy();
 }
 // Affirmative consent can arrive while initial read-only discovery is in flight.
 RawFreeformTaskBackend.reset();CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();RawFreeformTaskBackend.holdStatus=true;p=new NativeNavigationPanel();c=start(p);
 check(RawFreeformTaskBackend.statuses==1&&RawFreeformTaskBackend.presents==0,"initial discovery not held");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();
 RawFreeformTaskBackend.holdStatus=false;RawFreeformTaskBackend.heldStatus.onResult(NavigationHelperResult.failure("TASK_NOT_FOUND",""));
 android.view.View.drain();check(RawFreeformTaskBackend.presents==1&&c.startupNavigationReady(),"consent arriving during discovery stranded acquisition");c.destroy();
 // Actual media lease must survive a pause/resume without onHomeVisible, reject stale
 // releases, and resume a consent-authorised acquisition with no existing task.
 RawFreeformTaskBackend.reset();CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();p=new NativeNavigationPanel();c=start(p);
 Object owner=new Object();check(c.acquireStartupPresentationLease(owner),"lease not acquired");
 check(!c.acquireStartupPresentationLease(new Object()),"two staging owners admitted");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();
 c.releaseStartupPresentationLease(new Object(),true);
 check(RawFreeformTaskBackend.presents==0,"wrong owner released presentation");
 c.releaseStartupPresentationLease(owner,true);android.view.View.drain();
 check(RawFreeformTaskBackend.presents==1&&c.startupNavigationReady(),"absent-task goal stranded after media lease");c.destroy();
 // Genuine input during staging must not be undone by an internal HOME onStart.
 RawFreeformTaskBackend.reset();CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();p=new NativeNavigationPanel();c=start(p);
 owner=new Object();check(c.acquireStartupPresentationLease(owner),"lease not acquired");
 c.cancelAutomaticColdStart();c.onHomeVisible();CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();
 c.releaseStartupPresentationLease(owner,true);android.view.View.drain();
 check(RawFreeformTaskBackend.presents==0,"internal HOME edge erased operator yield");c.destroy();
 // An explicit media tap yields cold acquisition but must restore a parked, already healthy map.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 c.cancelAutomaticColdStart();owner=new Object();check(c.acquireStartupPresentationLease(owner),"warm lease not acquired");
 int oldResumes=RawFreeformTaskBackend.resumes;c.releaseStartupPresentationLease(owner,true);android.view.View.drain();
 check(RawFreeformTaskBackend.presents==1&&RawFreeformTaskBackend.resumes>oldResumes&&c.startupNavigationReady(),"cold yield prevented warm-map restoration");c.destroy();
 // Review F6: Maps' own Settings on top of a healthy task is held, never repaired or latched.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();check(p.configured==1,"baseline compact map");
 RawFreeformTaskBackend.statusTop="app.organicmaps.incar/app.organicmaps.settings.SettingsActivity";RawFreeformTaskBackend.resumeUserActivity=true;
 CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,42);CompactStartupClient.deliver();
 android.view.View.drain();
 int heldOps=RawFreeformTaskBackend.statuses+RawFreeformTaskBackend.resumes+RawFreeformTaskBackend.verifies;
 for(int i=0;i<40;i++){android.os.SystemClock.now+=5000;CompactStartupClient.deliver();android.view.View.drain();c.onHomeVisible();}
 check(heldOps==RawFreeformTaskBackend.statuses+RawFreeformTaskBackend.resumes+RawFreeformTaskBackend.verifies,"unchanged legitimate screen churned task operations");
 check(!p.error.contains("Navigation unavailable")&&!p.error.contains("BOOTSTRAP_PENDING"),"Maps settings latched navigation failure: "+p.error);
 check(RawFreeformTaskBackend.presents==1,"Maps settings caused a relaunch/repair");
 RawFreeformTaskBackend.statusTop=null;RawFreeformTaskBackend.resumeUserActivity=false;
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(p.configured>=2&&RawFreeformTaskBackend.presents==1,"returning to the map did not restore it");c.destroy();
 // Verified task geometry alone must not consume an old peer frame receipt.
 RawFreeformTaskBackend.reset();CompactStartupClient.Snapshot.fresh=false;RawFreeformTaskBackend.first="HIDDEN";p=new NativeNavigationPanel();c=start(p);
 check(!c.startupNavigationReady(),"pre-mutation peer sample qualified new geometry");
 android.os.SystemClock.now+=4000L;
 check(RawFreeformTaskBackend.presents==1,"late renderer observation replayed cold acquisition");
 CompactStartupClient.Snapshot.fresh=true;CompactStartupClient.deliver();android.view.View.drain();
 check(c.startupNavigationReady()&&RawFreeformTaskBackend.presents==1,"fresh peer sample did not complete presentation");c.destroy();
 // Review F7: verified geometry with a stack the platform reports not visible is re-presented.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 int resumesBefore=RawFreeformTaskBackend.resumes;RawFreeformTaskBackend.verifyHidden=true;
 c.restorePresentationAfterStaging();android.view.View.drain();
 check(RawFreeformTaskBackend.resumes>resumesBefore&&RawFreeformTaskBackend.presents==1,"hidden/staged map was not re-presented");
 RawFreeformTaskBackend.verifyHidden=false;c.destroy();
 // Finding A (2026-12-06): genuine input blocks NEW automatic cold acquisition (N2 cold admission is
 // fullscreen before compaction). The yield is traced once per edge with its first cause, the panel
 // states the real blocker, and only the panel action or a real HOME return re-arms it.
 RawFreeformTaskBackend.reset();CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 c.cancelAutomaticColdStart("music");c.cancelAutomaticColdStart("touch");
 CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==0&&"deny".equals(RawFreeformTaskBackend.coldPolicy),"yielded HOME admitted an automatic cold launch");
 check(MediaEventTrace.count("automatic-cold-yield")==1&&MediaEventTrace.has("automatic-cold-yield cause=music")
         &&MediaEventTrace.has("affectsColdStart=true"),"yield edge not traced once with its first cause: "+MediaEventTrace.events);
 check(p.starting.startsWith("Map start paused after input"),"yielded panel status misreports its blocker: "+p.starting);
 retry.invoke(c);android.view.View.drain();
 check(RawFreeformTaskBackend.presents==1&&MediaEventTrace.has("automatic-cold-rearm cause=retry"),"panel action did not start the yielded map");c.destroy();
 RawFreeformTaskBackend.reset();CompactStartupClient.next=CompactStartupClient.Snapshot.unknown();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 c.cancelAutomaticColdStart("key:87");CompactStartupClient.next=CompactStartupClient.Snapshot.known();CompactStartupClient.deliver();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==0,"key yield ignored");
 c.onHomeVisible();CompactStartupClient.deliver();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==0&&!MediaEventTrace.has("automatic-cold-rearm"),"duplicate HOME visibility re-armed a yield");
 c.onHomeStopped();c.onHomeVisible();CompactStartupClient.deliver();android.view.View.drain();
 check(RawFreeformTaskBackend.presents==1&&MediaEventTrace.has("automatic-cold-rearm cause=home-return"),"real HOME return did not re-arm automatic acquisition");c.destroy();
 // The yield-edge status must not replace an N0 fullscreen-only panel (or its action).
 RawFreeformTaskBackend.reset();TestingProfiles.nav="N0";p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 check(p.starting.startsWith("FSONLY:"),"N0 baseline panel: "+p.starting);
 c.cancelAutomaticColdStart("touch");check(p.starting.startsWith("FSONLY:"),"yield status replaced the N0 fullscreen-only panel: "+p.starting);c.destroy();
 // A yield over an already presented healthy map is not a cold-start blocker.
 RawFreeformTaskBackend.reset();p=new NativeNavigationPanel();c=start(p);android.view.View.drain();
 c.cancelAutomaticColdStart("touch");check(c.startupNavigationReady()&&MediaEventTrace.has("affectsColdStart=false"),"healthy-map yield misclassified");c.destroy();
 System.out.println("PASS controller acquisition/bootstrap/focus/visibility/budget/lifecycle/fallback");
}}
''')
            (root / 'classes').mkdir()
            subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '-d', str(root / 'classes'),
                            *map(str, root.rglob('*.java'))], check=True, text=True)
            result = subprocess.run(['java', '-cp', str(root / 'classes'),
                                     'com.cbkii.ts18launcher.Harness'], check=True, text=True)
            self.assertEqual(0, result.returncode)
            for edge in ('drawer', 'return', 'new-host', 'hidden', 'ROOT_UNAVAILABLE', 'USER_ACTIVITY',
                         'superseded-back', 'expired-back', 'queued-back', 'timeout-back', 'touch-retry'):
                with self.subTest(edge=edge):
                    subprocess.run(['java', '-cp', str(root / 'classes'),
                                    'com.cbkii.ts18launcher.Harness', edge], check=True, text=True)
