"""Count actual HOME strip style applications across repeated session callbacks."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_music_identity import SRC, method
from test_navigation_controller_recovery import has_java_compiler


@unittest.skipUnless(has_java_compiler(), "JDK required")
class MediaStripStyleTest(unittest.TestCase):
    def test_metadata_callbacks_reuse_style_until_visual_inputs_change(self):
        source = (SRC / 'LauncherActivity.java').read_text()
        fields = '\n'.join(line for line in source.splitlines() if line.startswith('    private ')
                           and 'styledMedia' in line)
        code = '''
class Control {
    void setBackground(Object o) {}
    void setImageTintList(Object o) {}
}
class Configuration {
    int width;
    Configuration() {}
    Configuration(Configuration c) { width = c.width; }
    public boolean equals(Object o) { return o instanceof Configuration c && c.width == width; }
}
class AutomotiveUi {
    static int backgrounds, buttons;
    static Object mediaGroupBackground(Object host, boolean selected, boolean right) {
        backgrounds++; return new Object();
    }
    static void styleSourcePrimaryButton(Object host, Control button, boolean active) { buttons++; }
    static int color(Object host, int id) { return id; }
    static int accentForeground(Object host) { return 1; }
}
class R { static class color { static int ui_text_secondary; } }
class ColorStateList { static Object valueOf(int color) { return null; } }
class MediaSelection {
    static final String RADIO="radio";
    String selected="music";
    String displayed(){ return selected; }
}
class LauncherPrefs { static boolean right; static boolean radioOnRight(Object host){ return right; } }
class AppearanceController { static String mode="day"; static String resolvedMode(Object host){ return mode; } }
class UiPersonalizationPrefs { static String accent="blue"; static String accentHue(Object host){ return accent; } }
public class Harness {
    final Configuration config = new Configuration();
    Harness getResources(){ return this; }
    Configuration getConfiguration(){ return config; }
    final Control radioPanel=new Control(), musicPanel=new Control(), radioRole=new Control(),
        musicRole=new Control(), radioPlayPause=new Control(), playPause=new Control();
    final MediaSelection mediaSelection = new MediaSelection();
''' + fields + method(source, 'private void updateMediaPresentation()') + '''
    void expect(int passes) {
        for (int n=0; n<100; n++) updateMediaPresentation();
        if (AutomotiveUi.backgrounds != passes*2 || AutomotiveUi.buttons != passes*2)
            throw new AssertionError("backgrounds=" + AutomotiveUi.backgrounds +
                " primary styles=" + AutomotiveUi.buttons + " expected each=" + passes*2);
    }
    public static void main(String[] args) {
        Harness h=new Harness();
        h.expect(1);
        h.mediaSelection.selected="radio"; h.expect(2);
        LauncherPrefs.right=true; h.expect(3);
        AppearanceController.mode="night"; h.expect(4);
        UiPersonalizationPrefs.accent="orange"; h.expect(5);
        h.config.width=700; h.expect(6);
        new Harness().expect(7);
    }
}
'''
        with tempfile.TemporaryDirectory() as directory:
            harness = Path(directory) / 'Harness.java'
            harness.write_text(code)
            subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', str(harness)],
                           timeout=30, check=True)
            subprocess.run(['java', '-cp', directory, 'Harness'], timeout=10, check=True)
