"""Run the production row against a scrolling line and inspect its drawn mask."""
from pathlib import Path
from test_navigation_controller_recovery import has_java_compiler
import shutil
import subprocess
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / "launcher/src/main/java/com/cbkii/ts18launcher"


class MetadataFadeRuntime(unittest.TestCase):
    @unittest.skipUnless(has_java_compiler(), "JDK required")
    def test_end_hold_is_readable_and_only_the_clipped_edge_fades(self):
        files = {
            "android/annotation/SuppressLint.java": "public @interface SuppressLint {String value();}",
            "android/content/Context.java": "public class Context {}",
            "android/graphics/Shader.java": "public class Shader {public enum TileMode {CLAMP}}",
            "android/graphics/LinearGradient.java": """public class LinearGradient extends Shader {
                public LinearGradient(float x,float y,float r,float b,int a,int z,TileMode m) {
                    if(x!=92||y!=0||r!=120||b!=0||a!=0||z!=0xff000000||m!=TileMode.CLAMP)
                        throw new AssertionError("wrong trailing gradient");
                } }""",
            "android/graphics/Paint.java": """public class Paint {
                int alpha=255;Shader shader;public void setShader(Shader s){shader=s;}public void setAlpha(int n){alpha=n;}}""",
            "android/graphics/Canvas.java": """public class Canvas {public int mask;
                public void drawRect(float l,float t,float r,float b,Paint p){
                    if(l!=92||r!=120||t!=0||b!=44)throw new AssertionError("mask outside trailing edge");
                    if(!(p.shader instanceof LinearGradient))throw new AssertionError("missing fade shader");
                    mask=p.alpha;}}""",
            "android/view/View.java": """public class View {
                public static final int VISIBLE=0,IMPORTANT_FOR_ACCESSIBILITY_NO=2;
                public boolean dirty; public int getWidth(){return 120;} public int getHeight(){return 44;}
                public int getVisibility(){return VISIBLE;} public void invalidate(){dirty=true;}
                public interface OnScrollChangeListener{void onScrollChange(View v,int x,int y,int oldX,int oldY);}
            }""",
            "android/widget/FrameLayout.java": """public class FrameLayout extends android.view.View {
                public FrameLayout(android.content.Context c){} public android.content.Context getContext(){return null;}
                public void setClipChildren(boolean b){} public void setImportantForAccessibility(int i){}
                public void addView(android.view.View v,LayoutParams p){} protected void dispatchDraw(android.graphics.Canvas c){}
                public static class LayoutParams{public static final int MATCH_PARENT=-1;public LayoutParams(int w,int h){}}
            }""",
            "android/widget/TextView.java": """public class TextView extends android.view.View {
                OnScrollChangeListener listener; public void setOnScrollChangeListener(OnScrollChangeListener l){listener=l;}
                public void setHorizontalFadingEdgeEnabled(boolean enabled){}
                public int getPaddingLeft(){return 5;} public int getPaddingRight(){return 5;}
                public TextView getLayout(){return this;} public int getLineCount(){return 1;}
                public float length=209.4f; public int measures; public float getLineWidth(int i){measures++;return length;}
                int x;public int getScrollX(){return x;}public void scroll(int next){
                    int old=x;x=next;if(listener!=null)listener.onScrollChange(this,next,0,old,0);}
            }""",
            "com/cbkii/ts18launcher/Probe.java": """
class R {static class dimen {static int ui_metadata_fade_width;}static class color {static int ui_black;}}
class AutomotiveUi {static int dimen(android.content.Context c,int d){return 28;}
    static int color(android.content.Context c,int d){return 0xff000000;}}
public class Probe {
    static int draw(MetadataFadeRow row){
        var canvas=new android.graphics.Canvas();row.dirty=false;row.dispatchDraw(canvas);return canvas.mask;
    }
    public static void main(String[] args){
        var line=new android.widget.TextView();
        var row=new MetadataFadeRow(new android.content.Context(),line);
        if(draw(row)!=255)throw new AssertionError("overflow missing fade");
        for(int x=1;x<=72;x++) line.scroll(x);
        if(row.dirty||line.measures!=1)throw new AssertionError("opaque fade measured "+line.measures+" times");
        line.scroll(100);
        if(draw(row)!=0)throw new AssertionError("end of title obscured throughout the final hold");
        line.scroll(86);
        if(!row.dirty||draw(row)!=128)throw new AssertionError("fade did not track remaining width");
        line.scroll(0);
        if(!row.dirty||draw(row)!=255)throw new AssertionError("restart lost fade");
        line.scroll(10);
        if(row.dirty)throw new AssertionError("unchanged mask invalidated on every tick");
        line.length=110;line.scroll(0);
        if(draw(row)!=0)throw new AssertionError("short title covered");
    }
}""",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, source in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                package = ".".join(Path(name).parts[:-1])
                path.write_text(f"package {package};\n" + source)
            shutil.copyfile(SRC / "MetadataFadeRow.java", root / "com/cbkii/ts18launcher/MetadataFadeRow.java")
            subprocess.run(["java", "-m", "jdk.compiler/com.sun.tools.javac.Main", "-d", tmp,
                            *map(str, root.rglob("*.java"))], check=True, timeout=30)
            subprocess.run(["java", "-cp", tmp, "com.cbkii.ts18launcher.Probe"], check=True, timeout=10)
