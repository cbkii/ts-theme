"""Exercise a queued hide/show with the real directory loader and bounded Android doubles."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'launcher/src/main/java/com/cbkii/ts18launcher'
ASSETS = ROOT / 'launcher/src/main/assets'


class RadioResolverRuntime(unittest.TestCase):
    def test_queued_updates_only_resolve_the_visible_region(self):
        stubs = {
            'android/Manifest': 'public class Manifest {public static class permission {public static String ACCESS_FINE_LOCATION="fine";}}',
            'android/content/pm/PackageManager': 'public class PackageManager {public static int PERMISSION_GRANTED=0;}',
            'android/content/Context': """
import java.io.*;
public class Context {
    public static String LOCATION_SERVICE="location";
    public boolean allowed=true;
    public int reads;
    public int checkSelfPermission(String p){return allowed?0:-1;}
    public Object getSystemService(String s){return new android.location.LocationManager();}
    public Context getApplicationContext(){return this;}
    public Context getAssets(){return this;}
    public InputStream open(String name)throws IOException{
        reads++;
        return new FileInputStream(new File(System.getProperty("assets"),name));
    }
}""",
            'android/os/SystemClock': """public class SystemClock {
    public static long time=1000000000000L;
    public static long elapsedRealtimeNanos(){return time;}
}""",
            'android/os/Looper': 'public class Looper {public static Looper getMainLooper(){return new Looper();}}',
            'android/os/Handler': """
import java.util.concurrent.*;
public class Handler {
    static ConcurrentLinkedQueue<Runnable> now=new ConcurrentLinkedQueue<>(),later=new ConcurrentLinkedQueue<>();
    public Handler(Looper l){}
    public boolean post(Runnable r){return now.add(r);}
    public boolean postDelayed(Runnable r,long ms){return later.add(r);}
    public void removeCallbacks(Runnable r){later.remove(r);}
    public void removeCallbacksAndMessages(Object t){now.clear();later.clear();}
    public static void drain(){while(!now.isEmpty())now.remove().run();}
    public static void expire(){later.remove().run();}
}""",
            'android/location/Location': """
public class Location {
    final long t;
    public Location(long time){t=time;}
    public Location(Location l){this(l.t);}
    public boolean hasAccuracy(){return true;}
    public float getAccuracy(){return 50;}
    public double getLatitude(){return -37.81;}
    public double getLongitude(){return 144.96;}
    public long getElapsedRealtimeNanos(){return t;}
}""",
            'android/location/LocationManager': """
public class LocationManager {
    public static String PASSIVE_PROVIDER="passive", GPS_PROVIDER="gps", NETWORK_PROVIDER="network";
    public static int probes;
    public Location getLastKnownLocation(String provider){
        probes++;
        if(provider.equals("passive"))throw new IllegalArgumentException();
        if(provider.equals("network"))return null;
        return new Location(android.os.SystemClock.elapsedRealtimeNanos());
    }
}""",
            'com/cbkii/ts18launcher/Probe': """
import java.util.concurrent.*;
import android.location.LocationManager;
import android.os.Handler;
class MediaEventTrace {static void record(String a,String b,String c){}}
class MediaListenerService {
    static class Snapshot {
        String packageName=RadioFrequency.NAVRADIO, title, artist="";
        RadioFrequency radioFrequency;
        Snapshot(String name){title=name;radioFrequency=RadioFrequency.observed(packageName,title);}
    }
}
public class Probe {
    static void check(boolean ok,String why){if(!ok)throw new AssertionError(why);}
    public static void main(String[] args)throws Exception{
        var ctx=new android.content.Context();
        var station=new MediaListenerService.Snapshot("2CA");
        var observed=new MediaListenerService.Snapshot("105.9 FM");
        var conflict=new MediaListenerService.Snapshot("105.9 FM / 106.3 FM");
        int[] updates={0};
        var resolver=new RadioMetadataResolver(ctx,()->updates[0]++);
        var field=RadioMetadataResolver.class.getDeclaredField("LOADER");
        field.setAccessible(true);
        var worker=(ExecutorService)field.get(null);
        var gate=new CountDownLatch(1);
        try {
            worker.submit(()->{gate.await(10,TimeUnit.SECONDS);return null;});
            for(int i=0;i<4;i++){resolver.start();resolver.stop();}
            resolver.start();resolver.start();gate.countDown();
            worker.submit(()->{}).get(10,TimeUnit.SECONDS);
            System.out.println("asset opens="+ctx.reads+" provider reads="+LocationManager.probes);
            check(ctx.reads==2&&LocationManager.probes==3,"obsolete lookups still ran");
            check(resolver.frequency(station).isEmpty(),"premature default before region publication");
            Handler.drain();
            check(updates[0]==1&&resolver.frequency(station).isEmpty(),"wrong region while current fix is valid");
            check(resolver.frequency(observed).equals("105.9 FM"),"observed frequency replaced");
            check(resolver.frequency(conflict).isEmpty(),"conflict replaced");
            android.os.SystemClock.time+=901000000000L;
            Handler.expire();
            check(updates[0]==2&&resolver.frequency(station).equals("1053 AM (reference)"),"expired region retained");
            resolver.stop();ctx.allowed=false;resolver.start();
            worker.submit(()->{}).get(10,TimeUnit.SECONDS);
            Handler.drain();
            check(LocationManager.probes==3&&ctx.reads==2,"read after permission loss or reloaded directory");
            check(updates[0]==3&&resolver.frequency(station).equals("1053 AM (reference)"),"missing fallback");
            resolver.stop();resolver.start();
            worker.submit(()->{}).get(10,TimeUnit.SECONDS);
            resolver.stop();Handler.drain();
            check(updates[0]==3,"hidden result reached UI");
        }finally{gate.countDown();worker.shutdownNow();}
    }
}""",
        }
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name, text in stubs.items():
                path = work / (name + '.java')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('package ' + '.'.join(Path(name).parts[:-1]) + ';\n' + text)
            for name in ('RadioFrequency', 'RadioMetadataResolver', 'AustralianRadioDirectory'):
                shutil.copyfile(SRC / (name + '.java'), work / 'com/cbkii/ts18launcher' / (name + '.java'))
            subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '-d', tmp,
                            *map(str, work.rglob('*.java'))], check=True, timeout=30)
            subprocess.run(['java', '-Dassets=' + str(ASSETS), '-cp', tmp, 'com.cbkii.ts18launcher.Probe'],
                           check=True, timeout=20)
