"""Exercise the real client against blocked Binder and lifecycle boundaries."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_navigation_controller_recovery import has_java_compiler

ROOT = Path(__file__).resolve().parents[1]

@unittest.skipUnless(has_java_compiler(), 'Java compiler required')
class CompactClientTests(unittest.TestCase):
    def test_timeout_replacement_saturation_auth_and_idempotent_close(self):
        files = {
            'android/os/Looper.java': 'package android.os; public class Looper {public static Looper getMainLooper(){return new Looper();}}',
            'android/os/SystemClock.java': 'package android.os; public class SystemClock {public static long now;public static long elapsedRealtime(){return now;}}',
            'android/os/Handler.java': '''package android.os; public class Handler {
record Job(Handler h,Runnable r,long due){}static java.util.List<Job> jobs=new java.util.ArrayList<>();
public Handler(Looper l){} public void handleMessage(Message m){}
public boolean post(Runnable r){return postDelayed(r,0);}public boolean postDelayed(Runnable r,long d){synchronized(jobs){jobs.add(new Job(this,r,SystemClock.now+d));}return true;}
public void removeCallbacks(Runnable r){synchronized(jobs){jobs.removeIf(j->j.h()==this&&j.r()==r);}}
public void removeCallbacksAndMessages(Object o){synchronized(jobs){jobs.removeIf(j->j.h()==this);}}
public static void until(long time){for(int n=0;;n++){Job next;synchronized(jobs){next=jobs.stream().filter(j->j.due()<=time).min(java.util.Comparator.comparingLong(Job::due)).orElse(null);if(next==null)break;jobs.remove(next);}if(n>100)throw new AssertionError("unbounded jobs");SystemClock.now=Math.max(SystemClock.now,next.due());next.r().run();}SystemClock.now=time;}}
''',
            'android/os/Message.java': 'package android.os; public class Message {public int what,sendingUid,arg1,arg2;}',
            'android/os/IBinder.java': 'package android.os; public interface IBinder {}',
            'android/os/Messenger.java': 'package android.os; public class Messenger {public static Handler handler;public Messenger(Handler h){handler=h;}public IBinder getBinder(){return null;}}',
            'android/os/Bundle.java': 'package android.os; public class Bundle {public void putInt(String k,int v){}public void putBinder(String k,IBinder b){}}',
            'android/os/CancellationSignal.java': 'package android.os; public class CancellationSignal {volatile boolean stopped;public void cancel(){stopped=true;}public boolean isCanceled(){return stopped;}}',
            'android/os/Process.java': 'package android.os;public class Process{public static int myUid(){return 10223;}}',
            'android/os/Build.java': 'package android.os;public class Build{public static class VERSION{public static int SDK_INT=29;}}',
            'android/os/PowerManager.java': 'package android.os;public class PowerManager{public boolean isInteractive(){return true;}}',
            'android/os/UserManager.java': 'package android.os;public class UserManager{public boolean isUserUnlocked(){return true;}}',
            'android/app/KeyguardManager.java': 'package android.app;public class KeyguardManager{public boolean isKeyguardLocked(){return false;}}',
            'android/media/AudioManager.java': 'package android.media;public class AudioManager{public static int MODE_NORMAL=0;public int getMode(){return 0;}}',
            'android/provider/Settings.java': 'package android.provider;public class Settings{public static class Global{public static String BOOT_COUNT="boot";public static int getInt(Object r,String k,int d){return 7;}}}',
            'android/net/Uri.java': 'package android.net;public class Uri{public static Uri parse(String s){return new Uri();}public Uri buildUpon(){return this;}public Uri appendQueryParameter(String k,String v){return this;}public Uri build(){return this;}}',
            'android/database/Cursor.java': 'package android.database;public interface Cursor extends AutoCloseable{boolean moveToFirst();boolean isNull(int c);int getInt(int c);long getLong(int c);String getString(int c);int getColumnIndex(String k);int getColumnIndexOrThrow(String k);void close();}',
            'android/content/pm/ApplicationInfo.java': 'package android.content.pm;public class ApplicationInfo{public int uid=24000;}',
            'android/content/pm/PackageManager.java': 'package android.content.pm;public class PackageManager{public static class NameNotFoundException extends Exception{}public ApplicationInfo getApplicationInfo(String p,int f)throws NameNotFoundException{return new ApplicationInfo();}}',
            'android/content/SharedPreferences.java': 'package android.content;public class SharedPreferences{public int getInt(String k,int d){return d;}public SharedPreferences edit(){return this;}public SharedPreferences putInt(String k,int v){return this;}public void apply(){}}',
            'android/content/Context.java': '''package android.content;public class Context{public static String POWER_SERVICE="p",KEYGUARD_SERVICE="k",AUDIO_SERVICE="a",USER_SERVICE="u";public static int MODE_PRIVATE=0;public Context getApplicationContext(){return this;}public Object getSystemService(String k){return k.equals(POWER_SERVICE)?new android.os.PowerManager():k.equals(KEYGUARD_SERVICE)?new android.app.KeyguardManager():k.equals(AUDIO_SERVICE)?new android.media.AudioManager():new android.os.UserManager();}public SharedPreferences getSharedPreferences(String k,int f){return new SharedPreferences();}public android.content.pm.PackageManager getPackageManager(){return new android.content.pm.PackageManager();}public ContentResolver getContentResolver(){return new ContentResolver();}}''',
            'android/content/ContentResolver.java': '''package android.content;public class ContentResolver{
public static final java.util.concurrent.atomic.AtomicInteger observes=new java.util.concurrent.atomic.AtomicInteger();public static volatile boolean block;public static java.util.concurrent.CountDownLatch release=new java.util.concurrent.CountDownLatch(1);
public android.os.Bundle call(android.net.Uri u,String m,String a,android.os.Bundle b){if(m.equals("observe")){observes.incrementAndGet();if(block)try{release.await();}catch(InterruptedException e){Thread.currentThread().interrupt();}}return null;}
public android.database.Cursor query(android.net.Uri u,String[] p,String s,String[] a,String o,android.os.CancellationSignal c){return null;}}
''',
            'Doubles.java': '''package com.cbkii.ts18launcher;
class CompactStartupPeer{static String PACKAGE="app.organicmaps.incar";static java.util.concurrent.atomic.AtomicInteger auth=new java.util.concurrent.atomic.AtomicInteger();static boolean trusted(android.content.Context c,int uid){if(Thread.currentThread().getName().equals("main"))throw new AssertionError("PM on main");auth.incrementAndGet();return uid==24000;}static boolean ownsProvider(android.content.Context c,String a){return true;}}
class CompactStartupConsent{static Boolean next;static Boolean read(android.content.Context c){return next;}}
class AndroidUserId{static int current(){return 0;}}class HomeMode{static boolean isDefaultHome(android.content.Context c){return true;}}class MediaEventTrace{static void record(String a,String b,String... c){}}
''',
            'Harness.java': '''package com.cbkii.ts18launcher;
import android.os.*;import android.content.*;import java.util.concurrent.*;
public class Harness{
static void check(boolean b){if(!b)throw new AssertionError();}
static void waitFor(java.util.function.BooleanSupplier condition)throws Exception{long end=System.nanoTime()+TimeUnit.SECONDS.toNanos(3);while(!condition.getAsBoolean()){if(System.nanoTime()>end)throw new AssertionError("worker did not run");Thread.sleep(1);}}
static void pumpUntil(java.util.function.BooleanSupplier condition)throws Exception{waitFor(()->{Handler.until(SystemClock.now);return condition.getAsBoolean();});}
public static void main(String[] args)throws Exception{
var sized=new CompactStartupClient.Snapshot(true,true,true,42,600,300);
check(sized.surfaceMatches(640,360));check(!sized.surfaceMatches(500,360));
check(!new CompactStartupClient.Snapshot(true,true,true,42,0,0).surfaceMatches(640,360));
var prior=new CompactStartupClient.Snapshot(true,true,true,42,600,300,7,81,100,true,true,4);
var stale=new CompactStartupClient.Snapshot(true,true,true,42,600,300,7,81,101,true,true,4);
var newFrame=new CompactStartupClient.Snapshot(true,true,true,42,600,300,7,81,120,true,true,5);
var newHost=new CompactStartupClient.Snapshot(true,true,true,42,600,300,7,82,120,true,true,1);
check(!prior.freshFor(prior,101,false));check(prior.allowsAutomatic(100));check(!prior.allowsAutomatic(8100));check(!prior.ended().allowsAutomatic(101));check(!prior.withoutConsent().allowsAutomatic(101));
check(!stale.freshFor(prior,101,true));check(stale.freshFor(prior,101,false));
check(newFrame.freshFor(prior,101,true));check(newHost.freshFor(prior,101,true));
var invalidated=prior.withoutConsent();check(!invalidated.consentKnown&&invalidated.providerAvailable&&invalidated.surfaceMatches(640,360));
check(!invalidated.ended().consentKnown);check(!CompactStartupClient.Snapshot.consent(true).withoutConsent().consentKnown);
check(!new CompactStartupClient.Snapshot(true,true,true,42,600,300,7,81,120,true,false,5).surfaceMatches(640,360));
check(!new CompactStartupClient.Snapshot(true,true,true,42,600,300,7,81,120,false,false,-1).freshFor(prior,101,true));
int[] callbacks={0};CompactStartupClient c=new CompactStartupClient(new Context(),s->{check(!s.compatible);callbacks[0]++;});
ContentResolver.block=true;c.watch();waitFor(()->ContentResolver.observes.get()==1);
Handler.until(2000);pumpUntil(()->callbacks[0]==1);Handler.until(2500);waitFor(()->ContentResolver.observes.get()==2);
Handler.until(4500);pumpUntil(()->callbacks[0]==2);Handler.until(5500);pumpUntil(()->callbacks[0]==3);check(ContentResolver.observes.get()==2);
// Both timed-out calls may recover after several failures. Observation must resume
// inside the boot window rather than stopping permanently after the third refusal.
ContentResolver.block=false;ContentResolver.release.countDown();
var field=CompactStartupClient.class.getDeclaredField("worker");field.setAccessible(true);
var pool=(java.util.concurrent.ThreadPoolExecutor)field.get(c);waitFor(()->pool.getActiveCount()==0);
// getActiveCount()==0 does not prove SynchronousQueue workers have begun waiting.
// A transient rejection is permitted; require recovery inside the bounded window.
var busy=CompactStartupClient.class.getDeclaredField("busy");busy.setAccessible(true);
for(int retry=0;retry<5&&ContentResolver.observes.get()<3;retry++){
 Handler.until(7000+retry*3000);
 waitFor(()->{try{return ContentResolver.observes.get()>=3||!busy.getBoolean(c);}catch(Exception e){throw new AssertionError(e);}});
}
check(ContentResolver.observes.get()==3);waitFor(()->pool.getActiveCount()==0);pumpUntil(()->callbacks[0]>=4);
int completedCallbacks=callbacks[0];long checkpoint=SystemClock.now+500;
// Saturated cleanup is harmless, as is canonical HOME redirect followed by onDestroy.
c.close();c.close();ContentResolver.release.countDown();Thread.sleep(20);Handler.until(checkpoint);check(callbacks[0]==completedCallbacks);
// Invalidation authentication must leave the main looper and ignore untrusted UIDs.
ContentResolver.block=false;int initial=CompactStartupPeer.auth.get();CompactStartupClient d=new CompactStartupClient(new Context(),s->{});
Message m=new Message();m.what=1;m.sendingUid=123;Messenger.handler.handleMessage(m);waitFor(()->CompactStartupPeer.auth.get()>initial);
Handler.until(checkpoint);check(ContentResolver.observes.get()==3);
// A timer scheduled just before expiry cannot initiate a query after the window.
var until=CompactStartupClient.class.getDeclaredField("until");until.setAccessible(true);until.setLong(d,checkpoint+2500);
var schedule=CompactStartupClient.class.getDeclaredMethod("scheduleNext",CompactStartupClient.Snapshot.class);schedule.setAccessible(true);
SystemClock.now=checkpoint+2499;schedule.invoke(d,CompactStartupClient.Snapshot.unknown());Handler.until(checkpoint+3500);
Thread.sleep(10);check(ContentResolver.observes.get()==3);
// Genuine authenticated events remain observable after the periodic window expires.
m=new Message();m.what=1;m.sendingUid=24000;Messenger.handler.handleMessage(m);
var dpool=(java.util.concurrent.ThreadPoolExecutor)field.get(d);
// The executor can report idle before the auth worker starts. Pump the looper
// until actual provider admission rather than relying on a one-shot idle check.
pumpUntil(()->ContentResolver.observes.get()==4);waitFor(()->dpool.getActiveCount()==0);Handler.until(checkpoint+3500);
// Root BACK requests require the current boot and authenticated sender.
int[] returns={0};d.setHomeReturnCallback(task->{check(task==42);returns[0]++;});
for(int n=0;n<3;n++){
 Message back=new Message();back.what=2;back.arg1=42;back.arg2=n==1?6:7;back.sendingUid=n==0?123:24000;
 int beforeAuth=CompactStartupPeer.auth.get();Messenger.handler.handleMessage(back);
 waitFor(()->CompactStartupPeer.auth.get()>beforeAuth);waitFor(()->dpool.getActiveCount()==0);
 if(n==2)pumpUntil(()->returns[0]==1);else Handler.until(checkpoint+3500);
 check(returns[0]==(n==2?1:0));
}
// The actual client must publish a finite terminal state, even with no more lifecycle events.
Handler originalHandler=Messenger.handler;boolean[] ended={false};CompactStartupClient terminal=new CompactStartupClient(new Context(),s->ended[0]=s.acquisitionEnded);
var terminalUntil=CompactStartupClient.class.getDeclaredField("until");terminalUntil.setAccessible(true);terminalUntil.setLong(terminal,SystemClock.now+1);
schedule.invoke(terminal,CompactStartupClient.Snapshot.unknown());Handler.until(SystemClock.now+2);check(ended[0]);long expiredWindow=terminalUntil.getLong(terminal);terminal.watch();check(terminalUntil.getLong(terminal)==expiredWindow);terminal.close();Messenger.handler=originalHandler;
d.close();d.close();
// Real client: registered provider returns no cursor, authenticated cold preference
// can admit one launch but supplies neither a task nor a renderer; OFF remains OFF.
for(Boolean consent:new Boolean[]{true,false,null}) {
 CompactStartupConsent.next=consent;boolean[] got={false};
 CompactStartupClient cold=new CompactStartupClient(new Context(),s->{
  check(!s.rendererReady&&s.task<0);check(s.compatible==(consent!=null));
  if(consent!=null)check(s.consentOnly&&s.consentKnown&&!s.providerAvailable&&s.enabled==consent);got[0]=true;
 });
 int previous=ContentResolver.observes.get();cold.watch();waitFor(()->ContentResolver.observes.get()>previous);
 var coldPool=(java.util.concurrent.ThreadPoolExecutor)field.get(cold);waitFor(()->coldPool.getActiveCount()==0);
 pumpUntil(()->got[0]);cold.close();
}
// A valid cold receipt must not cause another root probe a half-second later.
// A real invalidation still takes effect immediately, even during the quiet period.
CompactStartupConsent.next=true;
var receipts=new java.util.ArrayList<CompactStartupClient.Snapshot>();
var quiet=new CompactStartupClient(new Context(),receipts::add);
quiet.watch();pumpUntil(()->!receipts.isEmpty());check(receipts.get(0).consentOnly);
long at=SystemClock.now;
Handler.until(at+2000);
if(busy.getBoolean(quiet)||receipts.size()!=1)throw new AssertionError("redundant cold probe before Maps admission");
CompactStartupConsent.next=false;
Message changed=new Message();changed.what=1;changed.sendingUid=24000;
Messenger.handler.handleMessage(changed);
pumpUntil(()->receipts.stream().anyMatch(s->s.consentKnown&&!s.enabled));
check(!receipts.get(1).consentKnown);quiet.close();
// A genuinely stuck provider must not starve independently authenticated cold consent.
CompactStartupConsent.next=true;ContentResolver.block=true;ContentResolver.release=new CountDownLatch(1);
boolean[] accepted={false};CompactStartupClient blocked=new CompactStartupClient(new Context(),s->{
 if(s.consentOnly){check(s.consentKnown&&!s.providerAvailable&&s.enabled&&!s.rendererReady);accepted[0]=true;}
});
int beforeBlocked=ContentResolver.observes.get();blocked.watch();waitFor(()->ContentResolver.observes.get()>beforeBlocked);
Handler.until(SystemClock.now+2000);pumpUntil(()->accepted[0]);blocked.close();
ContentResolver.block=false;ContentResolver.release.countDown();CompactStartupConsent.next=null;
System.out.println("PASS actual client timeout/replacement/saturation/off-main-auth/double-close/independent cold consent");}}
''',
        }
        files['CompactStartupClient.java'] = (ROOT / 'launcher/src/main/java/com/cbkii/ts18launcher/CompactStartupClient.java').read_text()
        files['CompactStartupPollPolicy.java'] = (ROOT / 'launcher/src/main/java/com/cbkii/ts18launcher/CompactStartupPollPolicy.java').read_text()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, source in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source)
            subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '-d', str(root), *map(str, root.rglob('*.java'))], check=True, timeout=30)
            subprocess.run(['java', '-cp', str(root), 'com.cbkii.ts18launcher.Harness'], check=True, timeout=15)
