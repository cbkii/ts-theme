"""Exercise the panel action through the real controller, worker and task result parser."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_navigation_controller_recovery import SRC, has_java_compiler, write_controller_fixture


@unittest.skipUnless(has_java_compiler(), "Java compiler required")
class NavigationRetryIntegration(unittest.TestCase):
    def test_recovery_across_task_replacement_and_corroboration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = write_controller_fixture(root)
            for name in ("RootNavigationBackend", "RawFreeformTaskBackend"):
                shutil.copyfile(SRC / (name + ".java"), package / (name + ".java"))
            (root / "android/os/Looper.java").write_text(
                "package android.os; public class Looper {public static Looper getMainLooper(){return null;}}")
            (root / "android/os/Handler.java").write_text("""
package android.os;
import java.util.concurrent.*;
public class Handler {
    public Handler(Looper l) {}
    private static final BlockingQueue<Runnable> results = new LinkedBlockingQueue<>();
    public void post(Runnable r) { results.add(r); }
    public void removeCallbacksAndMessages(Object token) { results.clear(); }
    public static void deliver() throws Exception {
        Runnable r = results.poll(3, TimeUnit.SECONDS);
        if (r == null) throw new AssertionError("missing worker completion");
        r.run();
    }
}
""")
            (package / "Harness.java").write_text(HARNESS)
            subprocess.run(["java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-d", tmp,
                            *map(str, root.rglob("*.java"))], check=True, timeout=30)
            subprocess.run(["java", "-cp", tmp, "com.cbkii.ts18launcher.Harness"],
                           check=True, timeout=20)


HARNESS = r"""
package com.cbkii.ts18launcher;
import android.os.Handler;
import android.view.View;
import java.util.*;

class NavigationPermissionBootstrapper {
    static class Result { boolean attempted, success=true; String detail=""; }
    static Result ensureNow(android.content.Context c,String p,long until) { return new Result(); }
}
class NavigationRootHelper {
    static final String PKG="app.organicmaps.incar";
    static final List<String> calls=new ArrayList<>();
    static int live, launches;
    static boolean splash, stayHidden;
    static String top, evidence, resumeFailure;
    private String policy;
    NavigationRootHelper(android.content.Context c) {}
    void setColdLaunchPolicy(String p) { policy=p; }
    void setColdLaunchPolicy(String p,long until) { policy=p; }
    private volatile long epoch;
    void setPresentationEpoch(long e) { epoch=e; }
    long presentationEpoch() { return epoch; }
    boolean beginOperation(long d,long e) { return epoch==e; }
    NavigationHelperResult parkWindowedTask(String p,int t,String h,int ht) { throw new AssertionError(); }
    static String task(int id,String code) {
        return "OK code="+code+" user=0 task="+id+" display=0 stack=4 package="+PKG+
                " component="+PKG+"/app.organicmaps."+top+" windowingMode=5 bounds=0,100,1100,700 visible=1 drawn=1";
    }
    NavigationHelperResult run(String action,String... args) {
        if (!PKG.equals(args[0])) throw new AssertionError("unowned package");
        int hint=Integer.parseInt(args[action.equals("present-native") ? 6 :
                (action.equals("resume-windowed") || action.equals("resume-splash")) ? 5 : args.length-1]);
        calls.add(action+"/"+hint);
        if (action.equals("status-shell") && evidence!=null) return NavigationHelperResult.parse(evidence);
        if (action.equals("present-native")) {
            if (hint!=0 || live>0 || !"manual".equals(policy)) throw new AssertionError("duplicate or unauthorised start");
            launches++;
            live=83;
            return NavigationHelperResult.parse(task(live,"PRESENTED_NATIVE"));
        }
        if (live==0 || hint>0 && hint!=live) return NavigationHelperResult.parse("FAIL code=TASK_NOT_FOUND");
        if (splash) {
            if (action.startsWith("status"))
                return NavigationHelperResult.parse(task(live,"STATUS").replace("visible=1 drawn=1",
                        "visible=0 drawn=unknown method=N2 phase=task-observation"));
            if (action.equals("resume-windowed")) return NavigationHelperResult.failure("BOOTSTRAP_PENDING","");
            if (!action.equals("resume-splash") || hint!=42 || !args[8].equals("4"))
                throw new AssertionError("unexpected splash action "+calls);
            if (stayHidden) return NavigationHelperResult.failure("ROOT_TRANSACTION_UNCERTAIN","");
            splash=false; top="MwmActivity";
            return NavigationHelperResult.parse("OK code=SPLASH_FOCUSED task=42");
        }
        if (action.startsWith("status")) return NavigationHelperResult.parse(task(live,"STATUS"));
        if (!action.equals("resume-windowed") || !top.equals("MwmActivity")) throw new AssertionError(calls.toString());
        if(resumeFailure!=null) return NavigationHelperResult.failure(resumeFailure,"");
        return NavigationHelperResult.parse(task(live,"RESUMED_NATIVE"));
    }
}

public class Harness extends NavigationRootHelper {
    Harness(){super(null);}
    static void check(boolean value,String msg){ if(!value)throw new AssertionError(msg+" "+calls); }
    static void runCase(int replacement,String nextTop,String contrary) throws Exception {
        View.jobs.clear(); calls.clear(); launches=0; live=42; top="MwmActivity"; evidence=null;
        android.os.SystemClock.now=1000;
        TestingProfiles.nav="N2";
        NativeNavigationPanel panel=new NativeNavigationPanel();
        var c=new NavigationWindowController(new android.app.Activity(),panel);
        c.onHomeVisible();
        Handler.deliver(); // discover the already running map without launching
        CompactStartupClient.next=CompactStartupClient.Snapshot.known();
        CompactStartupClient.deliver();
        Handler.deliver();
        check(c.startupNavigationReady() && launches==0,"warm discovery failed");
        calls.clear();
        top=nextTop;live=replacement;evidence=contrary;
        c.cancelAutomaticColdStart("touch");
        panel.retry.run();
        Handler.deliver(); // old task has disappeared, independently inspect live stacks
        check(launches==0,"one stale hint authorised a launch");
        View.next();
        Handler.deliver(); // status of replacement, confirmed absence, or continued uncertainty
        if(contrary!=null) {
            check(calls.contains("status/42") && !calls.contains("status/83") && !calls.contains("status/0")
                    && calls.stream().noneMatch(a->a.equals("resume-windowed/83") || a.startsWith("present-native")),
                    "invalid shell evidence admitted a change");
        } else if (!top.equals("MwmActivity")) {
            check(panel.starting.contains("Open in Maps") && !calls.contains("resume-windowed/83"),
                    "settings task was repaired or latched");
        } else {
            check(calls.contains("status/"+replacement),"stale task survived independent discovery");
            Handler.deliver(); // one resume or one authorised cold start
            check(!c.startupNavigationReady(),"old renderer qualified a replacement");
            CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,true,83);
            CompactStartupClient.deliver();
            check(c.startupNavigationReady() && c.startupTaskId()==83,"missing new renderer");
            check(launches==(replacement==0 ? 1 : 0),"wrong cold launch count");
            check(Collections.frequency(calls,"resume-windowed/83")== (replacement==0 ? 0 : 1),"wrong resume count");
        }
        c.destroy();
    }
    static void hiddenStartup(boolean uncertain) throws Exception {
        View.jobs.clear(); calls.clear(); launches=0; live=42; evidence=null;
        top="DownloadResourcesActivity"; splash=true; stayHidden=uncertain;
        android.os.SystemClock.now=1000;
        TestingProfiles.nav="N2";
        NativeNavigationPanel panel=new NativeNavigationPanel();
        var c=new NavigationWindowController(new android.app.Activity(),panel);
        c.onHomeVisible();
        Handler.deliver(); // live task discovered
        CompactStartupClient.next=new CompactStartupClient.Snapshot(true,true,false,-1);
        CompactStartupClient.deliver();
        Handler.deliver(); // ordinary warm resume refuses bootstrap
        View.next();
        Handler.deliver(); // read back exact hidden task
        check(!c.startupNavigationReady(),"splash marked ready");
        Handler.deliver(); // one focus-only continuation
        check(Collections.frequency(calls,"resume-splash/42")==1 && launches==0,"missing focus-only continuation");
        check(!c.startupNavigationReady(),"focus alone marked ready");
        if (uncertain) {
            for (int i=0; i<10 && !View.jobs.isEmpty(); i++) {
                View.next();
                Handler.deliver();
            }
            check(Collections.frequency(calls,"resume-splash/42")==1 && launches==0,"replayed uncertain focus");
            check(!c.startupNavigationReady() && panel.error.contains("Maps didn’t finish starting"),"unknown claimed ready");
        } else {
            View.next();
            Handler.deliver(); // MwmActivity observed
            Handler.deliver(); // verify normal compact presentation
            check(!c.startupNavigationReady(),"map without renderer marked ready");
            CompactStartupClient.next=CompactStartupClient.Snapshot.known();
            CompactStartupClient.deliver();
            check(c.startupNavigationReady() && c.startupTaskId()==42 && launches==0,"failed to reuse the splash task");
        }
        c.destroy(); splash=false;
    }
    static void guardedFailure(String code)throws Exception {
        View.jobs.clear();calls.clear();launches=0;live=42;top="MwmActivity";evidence=null;
        android.os.SystemClock.now=1000;
        TestingProfiles.nav="N2";
        var panel=new NativeNavigationPanel();
        var c=new NavigationWindowController(new android.app.Activity(),panel);
        c.onHomeVisible();
        Handler.deliver();
        CompactStartupClient.next=CompactStartupClient.Snapshot.known();
        CompactStartupClient.deliver();
        Handler.deliver();
        check(c.startupNavigationReady(),"warm startup failed");
        calls.clear();resumeFailure=code;
        c.cancelAutomaticColdStart("touch");panel.retry.run();
        Handler.deliver();
        View.drain();
        check(calls.equals(List.of("resume-windowed/42"))&&!c.startupNavigationReady(),
                "guard refusal granted a weaker repair "+code);
        c.destroy();resumeFailure=null;
    }
    public static void main(String[] args)throws Exception {
        for (String code:List.of("STARTUP_FOCUS_UNKNOWN","HOME_STATE_CHANGED",
                "TASK_AUTHORITY_CHANGED","ROOT_TRANSACTION_UNCERTAIN","FOCUS_FAILED"))
            guardedFailure(code);
        hiddenStartup(false);
        hiddenStartup(true);
        runCase(83,"MwmActivity",null);
        runCase(83,"SettingsActivity",null);
        runCase(0,"MwmActivity",null);
        for(String bad:List.of("FAIL code=TASK_AMBIGUOUS","FAIL code=NO_RESPONSE",
                task(83,"STATUS").replace("user=0","user=10"),task(83,"STATUS").replace("display=0","display=2"),
                task(83,"STATUS").replace(PKG,"com.other")))
            runCase(0,"MwmActivity",bad);
        System.out.println("PASS real controller and backend Retry, replaced/absent/foreign tasks, user activity and fresh frames");
    }
}
"""
