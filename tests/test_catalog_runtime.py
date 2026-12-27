"""Exercise the production drawer catalogue with package churn and a busy icon worker."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'launcher/src/main/java/com/cbkii/ts18launcher'
PKG = 'com/cbkii/ts18launcher/'


class DrawerCatalogRuntime(unittest.TestCase):
    def test_aliases_and_recycled_cells(self):
        files = {
            "android/annotation/SuppressLint": "public @interface SuppressLint {String value();}",
            "android/content/Context": """public class Context {
                public final android.content.pm.PackageManager pm=new android.content.pm.PackageManager();
                public Context getApplicationContext(){return this;}
                public String getPackageName(){return "home.app";}
                public android.content.pm.PackageManager getPackageManager(){return pm;}
                public int checkSelfPermission(String p){return -1;}
                public Object getResources(){return null;}
                public BroadcastReceiver listener;
                public void registerReceiver(BroadcastReceiver l,IntentFilter f){listener=l;}
            }""",
            "android/content/BroadcastReceiver": """public abstract class BroadcastReceiver {
                public abstract void onReceive(Context c, Intent i);}""",
            "android/content/IntentFilter": """public class IntentFilter {
                public void addAction(String s){} public void addDataScheme(String s){}}""",
            "android/content/Intent": """public class Intent {
                public static final String ACTION_PACKAGE_ADDED="", ACTION_PACKAGE_REMOVED="", ACTION_PACKAGE_CHANGED="",
                        ACTION_PACKAGE_REPLACED="", ACTION_MAIN="", CATEGORY_LAUNCHER="";
                String pkg; public Intent(String s){pkg=s;} public Intent addCategory(String s){return this;}
                public Intent setPackage(String s){pkg=s;return this;}
                public Intent getData(){return this;} public String getSchemeSpecificPart(){return pkg;}
            }""",
            "android/content/ComponentName": """public class ComponentName {
                final String p,n;public ComponentName(String pkg,String name){p=pkg;n=name;}
                public static ComponentName unflattenFromString(String s){
                    int slash=s.indexOf('/');if(slash<0||slash+1==s.length())return null;
                    String pkg=s.substring(0,slash),name=s.substring(slash+1);
                    return new ComponentName(pkg,name.startsWith(".")?pkg+name:name);}
                public String flattenToString(){return p+"/"+n;}
            }""",
            "android/content/pm/ActivityInfo": """public class ActivityInfo {
                public String packageName,name,permission;
                public boolean enabled=true,exported=true;
                public ActivityInfo applicationInfo=this;
            }""",
            "android/content/pm/ResolveInfo": """public class ResolveInfo {
                public ActivityInfo activityInfo=new ActivityInfo();private String label;
                public ResolveInfo(String name,String value){
                    activityInfo.packageName="demo.app";activityInfo.name=name;label=value;}
                public CharSequence loadLabel(PackageManager pm){
                    if(label==null)throw new IllegalStateException("package replaced");return label;}
            }""",
            "android/content/pm/PackageManager": """import android.graphics.drawable.Drawable;
            public class PackageManager {
                public static final int PERMISSION_GRANTED=0;
                public static class NameNotFoundException extends Exception {}
                public java.util.List<ResolveInfo> entries=new java.util.ArrayList<>(); public int reads;
                public java.util.List<ResolveInfo> queryIntentActivities(android.content.Intent i,int flags){return entries;}
                public Drawable getApplicationIcon(String pkg)throws NameNotFoundException {reads++;return new Drawable();}
                public Drawable getActivityIcon(android.content.ComponentName c)throws NameNotFoundException {
                    reads++;return new Drawable();}
            }""",
            "android/os/Looper": "public class Looper {public static Looper getMainLooper(){return null;}}",
            "android/os/Handler": """public class Handler {
                public Handler(Looper l){}
                static java.util.Queue<Runnable> todo=new java.util.concurrent.ConcurrentLinkedQueue<>();
                public void post(Runnable r){todo.add(r);}
                public static void flush(){while(!todo.isEmpty())todo.remove().run();}
            }""",
            "android/util/LruCache": """public class LruCache<K,V> {
                java.util.Map<K,V> items=new java.util.HashMap<>();
                public LruCache(int n){} protected int sizeOf(K k,V v){return 1;}
                public void evictAll(){items.clear();}
                public V get(K k){return items.get(k);} public void remove(K k){items.remove(k);}
                public void put(K k,V v){items.put(k,v);} public java.util.Map<K,V> snapshot(){return new java.util.HashMap<>(items);}
            }""",
            "android/graphics/Bitmap": """public class Bitmap {
                public enum Config { ARGB_8888 }
                public static Bitmap createBitmap(int w,int h,Config c){return new Bitmap();}
                public int getAllocationByteCount(){return 16384;}
            }""",
            "android/graphics/Canvas": "public class Canvas {public Canvas(Bitmap b){}}",
            "android/graphics/drawable/Drawable": """public class Drawable {
                public void setBounds(int a,int b,int c,int d){}public void draw(android.graphics.Canvas c){}
            }""",
            "android/graphics/drawable/BitmapDrawable": """public class BitmapDrawable extends Drawable {
                private final android.graphics.Bitmap bitmap;
                public BitmapDrawable(Object r,android.graphics.Bitmap b){bitmap=b;}
                public android.graphics.Bitmap getBitmap(){return bitmap;} }""",
            "android/widget/ImageView": """public class ImageView {
                Object tag; public int placeholders,updates;
                public void setTag(int id,Object value){tag=value;}public Object getTag(int id){return tag;}
                private android.graphics.drawable.Drawable image;
                public android.graphics.drawable.Drawable getDrawable(){return image;}
                public void setImageResource(int id){image=null;placeholders++;}
                public void setImageDrawable(android.graphics.drawable.Drawable drawable){image=drawable;updates++;}
                public android.content.res.ColorStateList tint;
                public final android.content.Context context=new android.content.Context();
                public android.content.Context getContext(){return context;}
                public void setImageTintList(android.content.res.ColorStateList t){tint=t;}
            }""",
            "android/content/res/ColorStateList": """public class ColorStateList {
                public final int color;ColorStateList(int c){color=c;}
                public static ColorStateList valueOf(int c){return new ColorStateList(c);}
            }""",
            PKG+"platform/TopwayAdapter": "public class TopwayAdapter {public static void invalidatePackages(){}}",
            PKG+"Probe": """import android.content.Context;
import android.content.Intent;
import android.content.pm.ResolveInfo;
import android.os.Handler;
import android.widget.ImageView;
import java.util.concurrent.*;
class R {static class id {static int catalog_icon_target;} static class drawable {static int ic_shortcut;}
    static class color {static int ui_icon=7;}}
class AutomotiveUi {static int color(Context c,int id){return id==R.color.ui_icon?0xff101820:0;}}
class RadioProvider {static void invalidate(){}}
class AppResolver {static String packagePart(String t){return t.split("/")[0];}static void invalidateLabels(){}}
public class Probe {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    static void drain(ExecutorService worker)throws Exception {
        worker.submit(()->{}).get(5,TimeUnit.SECONDS);Handler.flush();
    }
    public static void main(String[] args)throws Exception {
        Context app=new Context();
        var items=app.pm.entries;
        items.add(null);
        items.add(new ResolveInfo(null,"Malformed"));
        items.add(new ResolveInfo("Broken",null));
        items.add(new ResolveInfo("Main","Music"));
        items.add(new ResolveInfo("Alias","Music"));
        items.add(new ResolveInfo("Alias","Duplicate"));
        var privateApp=new ResolveInfo("Hidden","Hidden");privateApp.activityInfo.exported=false;items.add(privateApp);
        var limited=new ResolveInfo("Restricted","Restricted");limited.activityInfo.permission="private";items.add(limited);
        var found=AppCatalog.discover(app);
        System.out.println("visible after bad label="+found.size());
        var catalog=AppCatalog.get(app);
        var field=AppCatalog.class.getDeclaredField("worker");field.setAccessible(true);
        ExecutorService worker=(ExecutorService)field.get(catalog);
        var gate=new CountDownLatch(1);
        worker.execute(()->{try{gate.await();}catch(InterruptedException ignored){}});
        try {
            ImageView cell=new ImageView(),peer=new ImageView();
            for(int i=0;i<30;++i)catalog.bindIcon(cell,"demo.app/Old"+i,64);
            for(int i=0;i<24;++i)catalog.bindIcon(cell,"demo.app/Alias",64);
            catalog.bindIcon(peer,"demo.app/Alias",64);
            gate.countDown();drain(worker);
            System.out.println("icon reads="+app.pm.reads+" recycled view updates="+cell.updates+" peer="+peer.updates);
            check(found.size()==3,"lost apps after bad label");
            check(found.get(0).label.equals("demo.app") && found.get(1).target().equals("demo.app/Alias")
                    &&found.get(2).target().equals("demo.app/Main"), "labels or alias identity");
            check(found.get(1).matches("mus")&&found.get(1).matches(".app")
                    && !found.get(1).matches("absent"),"search keys");
            check(cell.updates==1&&peer.updates==1&&app.pm.reads==1,"stale or duplicate icon work");
            check(cell.tint==null&&peer.tint==null,"delivered app icon kept the placeholder tint");
            for(int i=0;i<100;++i)catalog.bindIcon(cell,"demo.app/Alias",64);
            check(cell.updates==1&&app.pm.reads==1,"duplicate cached drawable assignment");
            catalog.bindIcon(cell,"demo.app/Main",64);
            catalog.bindIcon(peer,"demo.app/Main",64);
            catalog.bindIcon(cell,"demo.app/Alias",64);
            drain(worker);
            check(cell.updates==2&&peer.updates==2&&app.pm.reads==2,"rebinding cancelled another cell");
            catalog.bindIcon(cell,"demo.app/Main",96);
            worker.submit(()->{}).get(5,TimeUnit.SECONDS);
            app.listener.onReceive(app,new Intent("demo.app"));
            catalog.bindIcon(cell,"demo.app/Main",96);drain(worker);
            check(cell.updates==3&&app.pm.reads==4,"package replacement retained old drawable");
            catalog.bindIcon(cell,"demo.app/Alias",96);
            cell.setTag(R.id.catalog_icon_target,null);drain(worker);
            check(cell.updates==3,"late app icon overrode role");
            catalog.bindIcon(cell,"demo.app/Main",128);
            worker.submit(()->{}).get(5,TimeUnit.SECONDS);
            catalog.invalidate();
            catalog.bindIcon(cell,"demo.app/Main",128);drain(worker);
            check(cell.updates==4,"full refresh delivered stale icon");
            ImageView waiting=new ImageView();catalog.bindIcon(waiting,"demo.app/Waiting",64);
            check(waiting.placeholders==1&&waiting.tint!=null&&waiting.tint.color==0xff101820,
                    "white placeholder was not tinted for the current appearance");
            drain(worker);
            check(waiting.tint==null&&waiting.updates==1,"delivered icon was tinted or not shown");
            ImageView reused=new ImageView();reused.tint=android.content.res.ColorStateList.valueOf(1);
            catalog.bindIcon(reused,"demo.app/Main",128);
            check(reused.tint==null&&reused.updates==1,"cached app icon inherited an earlier tint");
        } finally {gate.countDown();worker.shutdownNow();}
    }
}""",
        }
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name, text in files.items():
                path = work / (name + '.java')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('package ' + '.'.join(Path(name).parts[:-1]) + ';\n' + text)
            shutil.copyfile(SRC / 'AppCatalog.java', work / PKG / 'AppCatalog.java')
            subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '17', '-d', tmp,
                            *map(str, work.rglob('*.java'))], check=True, timeout=30)
            subprocess.run(['java', '-cp', tmp, 'com.cbkii.ts18launcher.Probe'], check=True, timeout=16)
