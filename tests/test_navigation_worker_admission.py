"""Production navigation worker and helper. Android process and Binder endpoints are doubles."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_navigation_controller_recovery import SRC, has_java_compiler


@unittest.skipUnless(has_java_compiler(), "Java compiler required")
class WorkerAdmissionTests(unittest.TestCase):
    def test_queued_and_running_operations_keep_their_original_presentation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("NavigationRootHelper", "NavigationHelperResult", "NavigationSurfaceBackend",
                         "RootNavigationBackend", "RawFreeformTaskBackend", "navigation/NavigationAutomaticAdmission"):
                src = SRC / (name + ".java")
                shutil.copyfile(src, root / src.name)
            for filename, contents in ANDROID.items():
                (root / (filename + ".java")).write_text(contents)
            (root / "Harness.java").write_text(HARNESS)
            subprocess.run(["java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-d", tmp,
                            *map(str, root.glob("*.java"))], check=True, timeout=30)
            subprocess.run(["java", "-cp", tmp, "com.cbkii.ts18launcher.Harness"], check=True, timeout=20)


ANDROID = {
    "Context": """package android.content;
public class Context {
    public Context getApplicationContext(){return this;}
    public java.io.File getNoBackupFilesDir(){return new java.io.File(".");}
    public Context getAssets(){throw new AssertionError("unexpected fallback");}
    public java.io.InputStream open(String name){throw new AssertionError(name);}
}""",
    "Activity": """package android.app;
public class Activity extends android.content.Context {
    public android.content.Context getApplicationContext(){return new android.content.Context();}
    public int getTaskId(){return 7;}
}""",
    "SystemClock": "package android.os; public class SystemClock {public static long elapsedRealtime(){return 1000;}}",
    "Looper": "package android.os; public class Looper { public static Looper getMainLooper(){return null;}}",
    "Handler": """package android.os;
public class Handler {
    public Handler(Looper l){}
    public void post(Runnable r){r.run();}
    public void removeCallbacksAndMessages(Object t){}
}""",
    "Log": """package android.util; public class Log {
    public static void i(String tag,String message){}
    public static void w(String tag,String message){}
}""",
}

HARNESS = r"""
package com.cbkii.ts18launcher;
import android.content.Context;
import java.util.Arrays;
import java.util.concurrent.*;

class AndroidUserId { static int current(){return 0;} }
class NavigationWindowBounds {int left=0,top=100,right=1050,bottom=650;}
class NavigationPermissionBootstrapper {
    static class Result {boolean attempted,success; String detail;}
    static Result ensureNow(Context c,String p,long until){throw new AssertionError("permission work on warm task");}
}
class StartupMaskFocus {static String activeTitle="";}
class TestingProfiles {
    static String navigation(Context c){return "N2";}
    static String transition(Context c){return "bridge";}
    static String summary(Context c){return "";}
}
class MediaEventTrace {static void record(String a,String b,String... c){}}
class RootShell {
    static class Result {int exitCode;String output;boolean completed;}
    static boolean allow;
    static int calls, reconciles;
    static boolean refuse;
    static Runnable beforeStart;
    static Result runWithin(String c,long d,java.util.function.BooleanSupplier gate){
        if(beforeStart!=null){beforeStart.run();beforeStart=null;}
        if(gate.getAsBoolean())return runWithin(c,d);
        Result r=new Result();r.completed=true;r.exitCode=-1;r.output="FAIL code=STALE_PRESENTATION";return r;
    }
    static Result runWithin(String c,long d){
        if (c.contains(" reconcile-claim ")) {
            if(!c.contains(" TS18_COLD_POLICY=deny ")) throw new AssertionError("claim cleanup took launch authority");
            reconciles++;
            Result r=new Result();r.completed=true;
            r.output=refuse?"FAIL code=BOOTSTRAP_PENDING":"OK code=STATUS";return r;
        }
        if(!allow || !c.contains(" TS18_HOME_TASK=7 ") || !c.contains(" fullscreen 0 "))
            throw new AssertionError("unexpected shell or lost HOME task");
        calls++;
        Result r=new Result(); r.completed=true; r.output="OK code=FULLSCREEN";return r;
    }
}
class CompactStartupClient {
    static boolean allowed=true;
    static CountDownLatch started=new CountDownLatch(1), proceed=new CountDownLatch(1);
    static boolean automaticAllowed(Context context) {
        started.countDown();
        try {return proceed.await(3,TimeUnit.SECONDS) && allowed;}
        catch (InterruptedException e) {throw new AssertionError(e);}
    }
}
class RootTaskSession {
    static final RootTaskSession session=new RootTaskSession();
    static RootTaskSession get(Context c){return session;}
    volatile long current; int accepted;
    String reply;
    void epoch(long e){current=e;}
    NavigationHelperResult runCurrent(long d,String... fields){throw new AssertionError("lost original epoch");}
    NavigationHelperResult run(long e,long deadline,String... fields){
        if (current!=e) return NavigationHelperResult.failure("STALE_PRESENTATION","");
        if(reply!=null) return NavigationHelperResult.parse(reply);
        if (fields[0].equals("resume-splash")) {
            if(!Arrays.equals(fields,new String[]{"resume-splash","0",Harness.MAPS,"0","100","1050","650","42",Harness.HOME,"7","4"}))
                throw new AssertionError(Arrays.toString(fields));
            if(deadline!=4500) throw new AssertionError("consent expiry lost");
        } else if (!fields[0].equals("resume-windowed")) throw new AssertionError(Arrays.toString(fields));
        accepted++;
        return NavigationHelperResult.parse("OK code=ACCEPTED");
    }
}
public class Harness {
    static String MAPS="app.organicmaps.incar", HOME="com.cbkii.ts18launcher";
    static BlockingQueue<NavigationHelperResult> results=new LinkedBlockingQueue<>();
    static void expect(String code) throws Exception {
        NavigationHelperResult r=results.poll(3,TimeUnit.SECONDS);
        if(r==null || !code.equals(r.code))throw new AssertionError("expected "+code+", got "+(r==null?"timeout":r.code));
    }
    public static void main(String[] args) throws Exception {
        var b=new RawFreeformTaskBackend(new Context());
        var bounds=new NavigationWindowBounds();
        try {
            b.setPresentationEpoch(1);
            b.setDeadline(18000);
            b.setColdLaunchPolicy("automatic",4500);
            b.resumeSplash(MAPS,bounds,42,4,HOME,7,results::add);
            if (!CompactStartupClient.started.await(3,TimeUnit.SECONDS)) throw new AssertionError("admission missing");
            b.resume(MAPS,bounds,42,HOME,7,results::add);
            b.setPresentationEpoch(2);
            CompactStartupClient.proceed.countDown();
            expect("STALE_PRESENTATION");
            expect("STALE_PRESENTATION");
            if (RootTaskSession.session.accepted!=0) throw new AssertionError("stale mutation");
            b.resumeSplash(MAPS,bounds,42,4,HOME,7,results::add);
            expect("ACCEPTED");
            b.setColdLaunchPolicy("automatic",1000);
            b.resumeSplash(MAPS,bounds,42,4,HOME,7,results::add);
            expect("SPLASH_ADMISSION_DENIED");
            b.setColdLaunchPolicy("deny",8000);
            b.resumeSplash(MAPS,bounds,42,4,HOME,7,results::add);
            expect("SPLASH_ADMISSION_DENIED");
            CompactStartupClient.allowed=false;
            b.setColdLaunchPolicy("manual");
            b.resumeSplash(MAPS,bounds,42,4,HOME,7,results::add);
            expect("SPLASH_ADMISSION_DENIED");
            if (RootTaskSession.session.accepted!=1) throw new AssertionError("unexpected extra command");
        } finally {b.destroy();}
        var helper=new NavigationRootHelper(new android.app.Activity());
        var installed=NavigationRootHelper.class.getDeclaredField("installedThisProcess");
        installed.setAccessible(true);installed.set(helper,true);
        helper.setPresentationEpoch(3);
        if (!helper.beginOperation(15000,3)) throw new AssertionError("denied current generation");
        RootShell.allow=true;
        if(!helper.run("fullscreen",MAPS,"42").success) throw new AssertionError("missing shell dispatch");
        RootShell.beforeStart=()->helper.setPresentationEpoch(4);
        if(!helper.run("fullscreen",MAPS,"42").code.equals("STALE_PRESENTATION") || RootShell.calls!=1)
            throw new AssertionError("epoch changed during command preparation");
        if(!helper.run("fullscreen",MAPS,"42").code.equals("STALE_PRESENTATION") || RootShell.calls!=1)
            throw new AssertionError("replayed superseded shell command");
        if(!helper.beginOperation(15000,4)) throw new AssertionError();
        helper.setColdLaunchPolicy("automatic",4000);
        helper.admission=c->{throw new AssertionError("read-only cleanup consumed consent");};
        var session=RootTaskSession.session;
        String map=" user=0 package="+MAPS+" task=42 stack=4 component="+MAPS+
                   "/app.organicmaps.MwmActivity display=0 windowingMode=5 bounds=0,100,1050,650";
        session.reply="OK code=BACKGROUND_FULLSCREEN"+map.replace("windowingMode=5","windowingMode=1");
        helper.run("background-fullscreen",MAPS,"42",HOME,"7","0");
        session.reply="OK code=PARKED"+map;
        helper.run("park-windowed",MAPS,"42",HOME,"7");
        session.reply="OK code=STATUS"+map.replace("package="+MAPS,"package=com.other");
        helper.run("status",MAPS,"42");
        session.reply="OK code=STATUS"+map;
        helper.run("status",MAPS,"43");
        if(RootShell.reconciles!=0)throw new AssertionError("unrelated result touched claims");
        RootShell.refuse=true;
        helper.run("status",MAPS,"42");
        helper.run("status",MAPS,"42");
        if(RootShell.reconciles!=1)throw new AssertionError("repeated failed claim");
        RootShell.refuse=false;
        session.reply="OK code=RESUMED_NATIVE"+map;
        helper.run("resume-windowed",MAPS,"0","100","1050","650","42",HOME,"7");
        session.reply="OK code=STATUS"+map;
        helper.run("status",MAPS,"42");
        if(RootShell.reconciles!=2)throw new AssertionError("claim lost or repeated after adoption");
    }
}
"""
