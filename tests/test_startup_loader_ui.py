"""Execute the production loader against a window/focus/permission boundary model."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class StartupLoaderUiTest(unittest.TestCase):
    def test_real_loader_geometry_permissions_dismissal_and_window_cleanup(self):
        if not shutil.which('java'):
            self.skipTest('JDK unavailable')
        files = {
            'android/os/Process.java': 'package android.os;public class Process {public static int myUid(){return 10211;}}',
            'android/view/KeyEvent.java': 'package android.view;public class KeyEvent {public static int KEYCODE_BACK=4,ACTION_DOWN=0,ACTION_UP=1;int action;public KeyEvent(int a){action=a;}public int getKeyCode(){return 4;}public int getAction(){return action;}public boolean isCanceled(){return false;}}',

            'android/content/Context.java': 'package android.content;public class Context {public static String WINDOW_SERVICE="window";public Context getApplicationContext(){return this;}public Object getSystemService(String s){return android.view.WindowManager.shared;}}',
            'android/app/Activity.java': 'package android.app;public class Activity extends android.content.Context {}',
            'android/util/DisplayMetrics.java': 'package android.util;public class DisplayMetrics {public int widthPixels,heightPixels;}',
            'android/view/Display.java': 'package android.view;public class Display {public void getRealMetrics(android.util.DisplayMetrics d){d.widthPixels=1280;d.heightPixels=720;}}',
            'android/graphics/Canvas.java': 'package android.graphics; public class Canvas {}',
            'android/graphics/PixelFormat.java': 'package android.graphics;public class PixelFormat {public static int TRANSLUCENT=-3,OPAQUE=-1;}',
            'android/graphics/Rect.java': '''package android.graphics;public class Rect {public int left,top,right,bottom;public Rect(){}public Rect(int l,int t,int r,int b){left=l;top=t;right=r;bottom=b;}public int width(){return right-left;}public int height(){return bottom-top;}public boolean isEmpty(){return width()<=0||height()<=0;}public void set(int l,int t,int r,int b){left=l;top=t;right=r;bottom=b;}public void set(Rect r){left=r.left;top=r.top;right=r.right;bottom=r.bottom;}public boolean equals(Object o){if(!(o instanceof Rect))return false;Rect r=(Rect)o;return left==r.left&&top==r.top&&right==r.right&&bottom==r.bottom;}}''',
            'android/provider/Settings.java': 'package android.provider;public class Settings {public static boolean allowed;public static boolean canDrawOverlays(android.content.Context c){return allowed;}}',
            'android/view/Gravity.java': 'package android.view;public class Gravity {public static int CENTER=1,TOP=2,LEFT=4,BOTTOM=8,CENTER_HORIZONTAL=16;}',
            'android/view/View.java': '''package android.view;public class View {public static int GONE=8,VISIBLE=0,ACCESSIBILITY_LIVE_REGION_POLITE=1;public int visibility=VISIBLE,pl,pt,pr,pb,bg;public Object parent,layout;public interface Click{void onClick(View v);}public Click click;public void setOnClickListener(Click c){click=c;}public void performClick(){if(click!=null)click.onClick(this);}public void setVisibility(int v){visibility=v;}public int getVisibility(){return visibility;}public boolean windowAttached;public boolean isAttachedToWindow(){return windowAttached||android.view.WindowManager.shared.added==this;}public void setFocusableInTouchMode(boolean b){}public void setClickable(boolean b){}public static boolean focusThrows;public boolean requestFocus(){if(focusThrows)throw new IllegalStateException();return true;}public boolean dispatchKeyEvent(KeyEvent e){return false;}public void setBackgroundColor(int c){bg=c;}public void setBackground(Object o){}public void setAccessibilityLiveRegion(int n){}public void setPadding(int l,int t,int r,int b){pl=l;pt=t;pr=r;pb=b;}public int writes;public void setLayoutParams(Object p){layout=p;writes++;}public Object getLayoutParams(){return layout;}public Object getParent(){return parent;}public int sx=20,sy=30;public void getLocationOnScreen(int[] p){p[0]=sx;p[1]=sy;}public void bringToFront(){}public void postOnAnimation(Runnable r){r.run();}public void invalidate(){}}''',
            'android/view/WindowManager.java': '''package android.view;public class WindowManager {public static WindowManager shared=new WindowManager();public int adds,removes;public boolean deny;public View added;public LayoutParams params;
public static class LayoutParams {public static int TYPE_APPLICATION_OVERLAY=2038,FLAG_NOT_FOCUSABLE=8,FLAG_NOT_TOUCH_MODAL=32,FLAG_LAYOUT_IN_SCREEN=256;public int width,height,type,flags,gravity,x,y;public LayoutParams(int w,int h,int t,int f,int p){width=w;height=h;type=t;flags=f;}public void setTitle(String s){}}
public Display getDefaultDisplay(){return new Display();}public void addView(View v,LayoutParams p){adds++;if(deny)throw new SecurityException();if(added!=null)throw new AssertionError("duplicate overlay");added=v;params=p;}public void removeViewImmediate(View v){if(v!=added)throw new AssertionError("wrong overlay");removes++;added=null;}}''',
            'android/widget/FrameLayout.java': '''package android.widget;public class FrameLayout extends android.view.View {public java.util.List<android.view.View> children=new java.util.ArrayList<>();public FrameLayout(android.app.Activity c){}protected void dispatchDraw(android.graphics.Canvas c){}public static class LayoutParams {public static int WRAP_CONTENT=-2;public int width,height,leftMargin,topMargin;public LayoutParams(int w,int h){width=w;height=h;}public LayoutParams(int w,int h,int g){this(w,h);}}public void addView(android.view.View v){children.add(v);v.parent=this;}public void addView(android.view.View v,LayoutParams p){addView(v);v.layout=p;}public void removeView(android.view.View v){children.remove(v);v.parent=null;}}''',
            'android/widget/LinearLayout.java': '''package android.widget;public class LinearLayout extends android.view.View {public static int VERTICAL=1;java.util.List<android.view.View> children=new java.util.ArrayList<>();public LinearLayout(android.app.Activity c){}public static class LayoutParams{public int topMargin,bottomMargin;public LayoutParams(int w,int h){}}public void setOrientation(int i){}public void setGravity(int i){}public void addView(android.view.View v){children.add(v);v.parent=this;}public void addView(android.view.View v,LayoutParams p){addView(v);}public android.view.View getChildAt(int i){return children.get(i);}}''',
            'android/widget/TextView.java': 'package android.widget;public class TextView extends android.view.View {CharSequence text="";public TextView(android.app.Activity c){}public void setText(int i){text="resource";}public void setText(CharSequence s){text=s;}public CharSequence getText(){return text;}public void setTextSize(int i){}public void setTextColor(int c){}public void setGravity(int g){}}',
            'android/widget/Button.java': 'package android.widget;public class Button extends TextView{public Button(android.app.Activity c){super(c);}public void setAllCaps(boolean b){}}',
            'android/widget/ProgressBar.java': 'package android.widget;public class ProgressBar extends android.view.View{public static int created;public ProgressBar(android.app.Activity c){created++;}public void setIndeterminate(boolean b){}}',
            'com/cbkii/ts18launcher/Support.java': '''package com.cbkii.ts18launcher;class AutomotiveUi {static Object interactiveBackground(Object c,boolean accent){return null;}static int color(Object c,int i){return i;}static int dimen(Object c,int i){return 16;}}class R{static class color{static int ui_black=1,ui_text=2;}static class dimen{static int driver_gap=1,driver_target_min=2;}static class string{static int startup_loader_title=1,startup_loader_dismiss=2;}}class MediaEventTrace{static void record(String a,String b,String c){}}''',
            'com/cbkii/ts18launcher/Harness.java': '''package com.cbkii.ts18launcher;
import android.app.*;import android.widget.*;import android.view.*;import android.provider.*;
public class Harness {static void check(boolean b,String s){if(!b)throw new AssertionError(s);}public static void main(String[] a){
Activity activity=new Activity();FrameLayout root=new FrameLayout(activity);int[] clicks={0};StartupReadinessLoader l=new StartupReadinessLoader(activity,root,()->clicks[0]++);
l.geometry(96,88,1000,600);l.hide();
System.out.println("HOME before staging: spinners="+ProgressBar.created+" panels="+root.children.size());
check(root.children.isEmpty()&&ProgressBar.created==0,"built loading UI on ordinary HOME");
l.show("Music: preparing",true);
check(root.children.size()==1&&ProgressBar.created==2,"both loader views required before staging");
FrameLayout.LayoutParams inHome=(FrameLayout.LayoutParams)root.children.get(0).getLayoutParams();
check(inHome.leftMargin==96&&inHome.topMargin==88&&inHome.width==1000&&inHome.height==600,"initial panel geometry");
View home=root.children.get(0);int geometryWrites=home.writes;for(int i=0;i<40;i++)l.geometry(96,88,1000,600);check(home.writes==geometryWrites,"duplicate geometry requested layout");
try {java.lang.reflect.Field f=StartupReadinessLoader.class.getDeclaredField("statuses");f.setAccessible(true);java.util.List<?> labels=(java.util.List<?>)f.get(l);check(labels.size()==2,"both presentations need a label");for(Object label:labels)check("Music: preparing".contentEquals(((TextView)label).getText()),"status text discarded");}catch(Exception e){throw new AssertionError(e);}
l.showMask();check(WindowManager.shared.adds==0&&!l.canMask(),"permission denial mutated WMS");
Settings.allowed=true;l.showMask();check(WindowManager.shared.adds==0,"detached HOME authorized a mask");
root.windowAttached=true;root.sx=45;root.sy=24;l.showMask();WindowManager.LayoutParams p=WindowManager.shared.params;
check(p.width==1000&&p.height==600&&p.x==141&&p.y==112,"opaque window used the old HOME origin");View mask=WindowManager.shared.added;check(mask.pl==0&&mask.pt==0&&mask.pr==0&&mask.pb==0,"safe area subtracted twice");check(mask.bg==0xff000000,"mask is not opaque");
check(p.type==2038&&(p.flags&8)==0&&(p.flags&32)!=0,"mask must receive BACK while preserving outside system areas");l.showMask();check(WindowManager.shared.adds==1,"duplicate mask");
int[] drawn={0};l.whenMaskDrawn(()->drawn[0]++);check(drawn[0]==0,"launch before draw");try{java.lang.reflect.Method draw=WindowManager.shared.added.getClass().getDeclaredMethod("dispatchDraw",android.graphics.Canvas.class);draw.setAccessible(true);draw.invoke(WindowManager.shared.added,new android.graphics.Canvas());}catch(Exception e){throw new AssertionError(e);}check(drawn[0]==1,"draw barrier never completed");
WindowManager.shared.added.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN));check(clicks[0]==0,"BACK down dismissed twice");WindowManager.shared.added.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP));check(clicks[0]==1,"owning-window BACK not wired");
String firstTitle=StartupMaskFocus.activeTitle;
l.hide();check(WindowManager.shared.added==null&&WindowManager.shared.removes==1,"dismiss leaked window");
l.show("Music: ready",false);l.showMask();
check(l.ownsMask()&&!firstTitle.equals(StartupMaskFocus.activeTitle),"reused old attachment title");
l.whenMaskDrawn(()->drawn[0]++);root.sx=20;root.sy=30;l.geometry(96,88,900,600);check(WindowManager.shared.added==null&&drawn[0]==2,"geometry teardown dropped draw completion");
l.showMask();check(WindowManager.shared.params.width==900&&WindowManager.shared.params.x==116,"safe-area resize ignored");check(ProgressBar.created==2,"rebuilt the mask on reuse");
root.sx++;l.geometry(96,88,900,600);
check(WindowManager.shared.added==null&&!l.ownsMask(),"screen movement retained a stale overlay");
l.destroy();l.destroy();l.show("late",true);l.showMask();check(!l.canMask(),"destroyed loader eligible");
check(root.children.isEmpty()&&WindowManager.shared.added==null,"destroy leaked Activity/window");
StartupReadinessLoader unused=new StartupReadinessLoader(activity,root,()->{});
unused.hide();unused.geometry(20,20,100,80);check(unused.canMask(),"staging admission depends on inflation");
unused.destroy();unused.destroy();check(ProgressBar.created==2&&root.children.isEmpty(),"unused cleanup inflated loader");
StartupReadinessLoader failed=new StartupReadinessLoader(activity,root,()->{});
failed.geometry(0,0,100,100);failed.show("preparing",true);
View.focusThrows=true;failed.showMask();View.focusThrows=false;
check(WindowManager.shared.added==null&&!failed.canMask()&&!failed.ownsMask(),"focus exception stranded overlay");
failed.destroy();
StartupReadinessLoader invalid=new StartupReadinessLoader(activity,root,()->{});
invalid.geometry(10,15,0,40);check(!invalid.canMask(),"empty safe area admitted an overlay");
invalid.geometry(10,15,80,40);invalid.show("preparing",true);invalid.showMask();
check(invalid.ownsMask(),"valid geometry never recovered");
invalid.geometry(10,15,80,-10);check(WindowManager.shared.added==null&&!invalid.canMask(),"invalid resize");
invalid.destroy();
StartupReadinessLoader denied=new StartupReadinessLoader(activity,root,()->{});denied.geometry(0,0,100,100);denied.show("preparing",true);WindowManager.shared.deny=true;int before=WindowManager.shared.adds;
denied.showMask();denied.showMask();int[] failedDraw={0};denied.whenMaskDrawn(()->failedDraw[0]++);check(failedDraw[0]==1,"failed admission dropped draw completion");check(WindowManager.shared.adds==before+1&&!denied.canMask(),"repeated failed WMS admission");denied.destroy();
System.out.println("PASS actual loader permission/focus/geometry/click/resize/destruction/fail-open");}}
'''
        }
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            for name, text in files.items():
                p = out / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            name = 'com/cbkii/ts18launcher/StartupReadinessLoader.java'
            shutil.copyfile(ROOT / 'launcher/src/main/java' / name, out / name)
            focus = 'com/cbkii/ts18launcher/StartupMaskFocus.java'
            shutil.copyfile(ROOT / 'launcher/src/main/java' / focus, out / focus)
            subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '-d', str(out),
                            *map(str, out.rglob('*.java'))], check=True)
            subprocess.run(['java', '-cp', str(out), 'com.cbkii.ts18launcher.Harness'], check=True)
