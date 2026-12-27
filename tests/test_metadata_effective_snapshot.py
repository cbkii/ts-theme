"""Execute the actual ticker View using reconciled snapshots without a listener instance."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "launcher/src/main/java/com/cbkii/ts18launcher"


class EffectiveTickerTest(unittest.TestCase):
    def test_process_snapshot_renders_and_diagnostics_cannot_erase_it(self):
        if not shutil.which("java"):
            self.skipTest("Java unavailable")
        stubs = {
            "android/content/Context.java": "package android.content;public class Context {public android.content.res.Resources getResources(){return new android.content.res.Resources();}}",
            "android/content/res/Resources.java": "package android.content.res;public class Resources{public float getDimension(int d){return 18;}}",
            "android/graphics/Typeface.java": "package android.graphics;public class Typeface{public static int NORMAL=0;public static Typeface create(String s,int n){return null;}}",
            "android/text/TextUtils.java": "package android.text;public class TextUtils{public enum TruncateAt{END}}",
            "android/util/TypedValue.java": "package android.util;public class TypedValue{public static int COMPLEX_UNIT_PX=0;}",
            "android/view/Gravity.java": "package android.view;public class Gravity{public static int CENTER_VERTICAL=1,BOTTOM=2,TOP=3;}",
            "android/view/View.java": "package android.view;public class View{public static int GONE=8,VISIBLE=0;public void setVisibility(int v){}protected void onAttachedToWindow(){}protected void onDetachedFromWindow(){}protected void onWindowVisibilityChanged(int v){}public boolean isAttachedToWindow(){return true;}public int windowVisibility=0;public boolean shown=true;public int getWindowVisibility(){return windowVisibility;}public void changeVisibility(int n){shown=n==VISIBLE;onVisibilityChanged(this,n);}protected void onVisibilityChanged(View changed,int visibility){}public boolean isShown(){return shown;}public void invalidate(){}public boolean post(Runnable r){r.run();return true;}}",
            "android/widget/TextView.java": '''package android.widget;public class TextView extends android.view.View {
public String text="";public TextView(android.content.Context c){}public void setText(String s){text=s;}public void setTextColor(int c){}
public void setTextSize(int u,float s){}public void setTypeface(android.graphics.Typeface t){}public void setSingleLine(boolean b){}
public void setHorizontallyScrolling(boolean b){}public void setEllipsize(android.text.TextUtils.TruncateAt t){}public void setGravity(int g){}}''',
            "android/widget/LinearLayout.java": '''package android.widget;public class LinearLayout extends android.view.View {
android.content.Context c;public LinearLayout(android.content.Context c){this.c=c;}public static int VERTICAL=1;
public android.content.Context getContext(){return c;}public void setOrientation(int o){}public void setGravity(int g){}
public void setPadding(int a,int b,int c,int d){}public void addView(android.view.View v,LayoutParams l){}
public static class LayoutParams{public static int MATCH_PARENT=-1;public LayoutParams(int a,int b,float f){}}}''',
            "com/cbkii/ts18launcher/SlowMarqueeTextView.java": """package com.cbkii.ts18launcher;
class SlowMarqueeTextView extends android.widget.TextView{SlowMarqueeTextView(android.content.Context c){super(c);}static int schedules;
public void setText(String s){if(!s.equals(text))schedules++;super.setText(s);}
void restartForItem(){schedules++;}}
""",
            "com/cbkii/ts18launcher/Doubles.java": '''package com.cbkii.ts18launcher;
class MetadataFadeRow extends android.view.View {static int redraws;public void invalidate(){redraws++;}MetadataFadeRow(android.content.Context c,android.widget.TextView t){}}
class RadioMetadataResolver {
static boolean started;static int reads;
RadioMetadataResolver(android.content.Context c,Runnable r){}void start(){started=true;}void stop(){started=false;}
String frequency(MediaListenerService.Snapshot s){reads++;return "";}}
class R{static class dimen{static int ui_metadata_padding_horizontal,driver_gap,ui_metadata_text,ui_metadata_secondary_text;}static class color{static int ui_text,ui_text_secondary;}}
class AutomotiveUi{static int dimen(android.content.Context c,int n){return 1;}static int color(android.content.Context c,int n){return 1;}}
class MediaSelection{static String MUSIC="music",RADIO="radio";}
class MediaListenerService {interface Observer {void onMediaStateChanged(Snapshot m,Snapshot r);}static void addObserver(Observer o){}static void removeObserver(Observer o){}
static class Snapshot {long queueItemId,observationGeneration;String mediaId="";Object sessionIdentity;boolean itemVerified;
String trackIdentity(){return packageName+":"+mediaId+":"+queueItemId+":"+observationGeneration;}
String packageName,title,artist;Snapshot(String p,String t,String a){packageName=p;title=t;artist=a;}Snapshot(String p,String t,String a,boolean playing){this(p,t,a);}}}
class AppResolver{static int labels;static String labelFor(android.content.Context c,String p,String f){labels++;return p.equals("com.tw.media")?"Auxio":"NavRadio+";}}
class RadioProvider{static String resolvePackage(android.content.Context c){return "com.navimods.radio";}}
class LauncherPrefs {static String lastSource(android.content.Context c){return "music";}static String KEY_MUSIC="music";static String lastMusicPackage(android.content.Context c){return "com.tw.media";}
static String packageFor(android.content.Context c,String k){return "com.tw.media";}}
''',
            "com/cbkii/ts18launcher/Harness.java": '''package com.cbkii.ts18launcher;
public class Harness{static String primary(MediaMetadataView v)throws Exception{java.lang.reflect.Field f=MediaMetadataView.class.getDeclaredField("primary");f.setAccessible(true);return ((android.widget.TextView)f.get(v)).text;}
static void check(boolean b){if(!b)throw new AssertionError("effective ticker pipeline");}
static void feed(MediaMetadataView v,MediaListenerService.Snapshot s,String source)throws Exception{
v.setSnapshot(s,source,"","");}
public static void main(String[] a)throws Exception{
MediaMetadataView v=new MediaMetadataView(new android.content.Context());
feed(v,new MediaListenerService.Snapshot("com.tw.media","Track","Artist"),"music");check(primary(v).equals("Track"));
int before=SlowMarqueeTextView.schedules;
int masks=MetadataFadeRow.redraws;
var next=new MediaListenerService.Snapshot("com.tw.media","Next","Another");
feed(v,next,"music");
if(SlowMarqueeTextView.schedules!=before+1)throw new AssertionError("changed title scheduled twice");
if(MetadataFadeRow.redraws!=masks+2)throw new AssertionError("both metadata masks must follow new text");
masks=MetadataFadeRow.redraws;
int beforeLabels=AppResolver.labels;
for(int i=0;i<100;i++)feed(v,new MediaListenerService.Snapshot("com.tw.media","Next","Another",i%2==0),"music");
if(AppResolver.labels!=beforeLabels)throw new AssertionError("reformatted "+(AppResolver.labels-beforeLabels)+" unchanged rows");
check(SlowMarqueeTextView.schedules==before+1&&MetadataFadeRow.redraws==masks);
next=new MediaListenerService.Snapshot("com.tw.media","Next","Another");
next.queueItemId++;
feed(v,next,"music");
check(SlowMarqueeTextView.schedules==before+2&&MetadataFadeRow.redraws==masks);
feed(v,new MediaListenerService.Snapshot("com.tw.media","Track","Artist"),"music");
check(RadioMetadataResolver.reads==0);
var song=new MediaListenerService.Snapshot("com.tw.media","Music","Artist");
song.mediaId="track-11";song.itemVerified=true;
feed(v,song,"music");if(!primary(v).equals("Music"))throw new AssertionError("verified Auxio song lost its title");
for(String absent:new String[]{"","queue:19"}) {
 var unknown=new MediaListenerService.Snapshot("com.tw.media","Music","Artist");
 unknown.mediaId=absent;unknown.itemVerified=true;feed(v,unknown,"music");check(primary(v).equals("Artist"));
}
var unverified=new MediaListenerService.Snapshot("com.tw.media","Music","Artist");
unverified.mediaId="track-11";feed(v,unverified,"music");check(primary(v).equals("Artist"));
feed(v,new MediaListenerService.Snapshot("com.tw.media","Track","Artist"),"music");
int labels=AppResolver.labels;
var available=new MediaListenerService.Snapshot("com.tw.media","Track","Artist");
v.setSnapshot(available,"music","Unavailable","Retry");check(primary(v).equals("Unavailable")&&AppResolver.labels==labels);
feed(v,available,"music");check(primary(v).equals("Track"));
feed(v,new MediaListenerService.Snapshot("com.navimods.radio","Radio","FM"),"radio");check(primary(v).equals("FM"));
check(RadioMetadataResolver.started);
int lookup=RadioMetadataResolver.reads;
for (int i=0;i<50;i++)feed(v,new MediaListenerService.Snapshot("com.navimods.radio","Radio","FM"),"radio");
if(RadioMetadataResolver.reads!=lookup)throw new AssertionError("repeated station lookup");
v.windowVisibility=8;v.onWindowVisibilityChanged(8);check(!RadioMetadataResolver.started);
int reads=RadioMetadataResolver.reads;
for(int i=0;i<30;i++) feed(v,new MediaListenerService.Snapshot("com.navimods.radio","Station "+i,""),"radio");
if(RadioMetadataResolver.started||RadioMetadataResolver.reads!=reads)throw new AssertionError("hidden window restarted radio metadata work");
v.windowVisibility=0;v.onWindowVisibilityChanged(0);
check(RadioMetadataResolver.started&&primary(v).equals("Station 29"));
v.changeVisibility(8);check(!RadioMetadataResolver.started);
feed(v,new MediaListenerService.Snapshot("com.tw.media","New track","Artist"),"music");
v.changeVisibility(0);check(!RadioMetadataResolver.started&&primary(v).equals("New track"));
feed(v,new MediaListenerService.Snapshot("","",""),"radio");check(primary(v).isEmpty());
System.out.println("PASS process ticker/source switch/session removal");}}
''',
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, text in stubs.items():
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            for name in ("MediaMetadataView", "MediaTickerPolicy", "MediaMetadataPolicy", "RadioFrequency"):
                shutil.copyfile(SRC / (name + ".java"), root / "com/cbkii/ts18launcher" / (name + ".java"))
            subprocess.run(["java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-d", str(root),
                            *map(str, root.rglob("*.java"))], check=True)
            subprocess.run(["java", "-cp", str(root), "com.cbkii.ts18launcher.Harness"], check=True)
