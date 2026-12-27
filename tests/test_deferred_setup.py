"""Run the first-run offer and real input hooks against a delayed callback queue."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


from test_navigation_controller_recovery import has_java_compiler


@unittest.skipUnless(has_java_compiler(), "JDK required")
class DeferredSetupTest(unittest.TestCase):
    def test_offer_survives_only_undisturbed_first_home(self):
        src = (ROOT / 'launcher/src/main/java/com/cbkii/ts18launcher/LauncherActivity.java').read_text()
        offer = src.split('// A genuinely new install', 1)[1].split('\n', 1)[1].split('\n        });', 1)[0]
        handlers = src[src.index('    @Override public boolean dispatchTouchEvent'):
                       src.index('    @Override protected void onDestroy()')]
        pause = src.split('    @Override protected void onPause() {', 1)
        pause = pause[1].split('\n    }', 1)[0] if len(pause) == 2 else 'super.onPause();'
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'MotionEvent.java').write_text('''package android.view;
public class MotionEvent {
 public static final int ACTION_DOWN=0,ACTION_SCROLL=8,ACTION_BUTTON_PRESS=11;
 private int action; public MotionEvent(int a){action=a;}public int getActionMasked(){return action;}
}''')
            (tmp / 'KeyEvent.java').write_text('''package android.view;
public class KeyEvent {
 public static final int ACTION_DOWN=0;
 public int getAction(){return 0;}public int getKeyCode(){return 131;}public int getRepeatCount(){return 0;}
}''')
            (tmp / 'Home.java').write_text('''import android.view.*;
class Activity {
 protected void onPause(){}
 public boolean dispatchTouchEvent(MotionEvent e){return false;}
 public boolean dispatchKeyEvent(KeyEvent e){return false;}
 public boolean dispatchGenericMotionEvent(MotionEvent e){return false;}
}
public class Home extends Activity {
 boolean setupDeferred,configured,focused=true;
 int offers,inputs;
 Home root=this;
 Runnable scheduled;
 void postDelayed(Runnable r,long delay){scheduled=r;}
 boolean hasWindowFocus(){return focused;}
 boolean isFinishing(){return false;}
 static class LauncherPrefs {
   static int KEY_MUSIC,KEY_RADIO,KEY_NAV;
   static String packageFor(Home h,int key){return h.configured?"source":"";}
 }
 static class SetupActivity{static void offerOnce(Home home){home.offers++;}}
 static class StartupReadinessCoordinator{
   static Home get(Home h){return h;}
 }
 void noteUserInteraction(String what){inputs++;}
 void firstDraw(){
''' + offer + '''
 }
 @Override protected void onPause(){
''' + pause + '''
 }
''' + handlers + '''
 public static void main(String[] args) {
   for(int scenario=0;scenario<8;scenario++){
     Home h=new Home(); h.configured=scenario==6;
     if(scenario==7)h.dispatchKeyEvent(new KeyEvent());
     h.firstDraw();
     switch(scenario){
       case 1: h.onPause(); h.focused=true; break;
       case 2: h.dispatchTouchEvent(new MotionEvent(0)); break;
       case 3: h.dispatchKeyEvent(new KeyEvent()); break;
       case 4: h.dispatchGenericMotionEvent(new MotionEvent(8)); break;
       case 5: h.focused=false;break;
     }
     if(h.scheduled!=null)h.scheduled.run();
     if(h.offers!=(scenario==0?1:0))throw new AssertionError("setup interrupted scenario "+scenario);
     if(h.inputs!=((scenario>=2&&scenario<=4)||scenario==7?1:0))throw new AssertionError("input "+scenario);
   }
 }
}''')
            subprocess.run(['java','-m','jdk.compiler/com.sun.tools.javac.Main','--release','17',
                            '-d',tmp,*tmp.glob('*.java')],check=True,timeout=30)
            subprocess.run(['java','-cp',tmp,'Home'],check=True,timeout=10)
