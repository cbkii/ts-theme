"""Guard API29 user-leaving versus actual input and internal preparation semantics."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "launcher/src/main/java/com/cbkii/ts18launcher"


class StartupInteractionContractTests(unittest.TestCase):
    def test_activity_user_leaving_is_not_physical_input(self):
        source = (SRC / "LauncherActivity.java").read_text()
        self.assertNotRegex(source, r"void\s+onUserInteraction\s*\(")
        for method, event in (("dispatchTouchEvent", "ACTION_DOWN"),
                              ("dispatchKeyEvent", "ACTION_DOWN"),
                              ("dispatchGenericMotionEvent", "ACTION_SCROLL")):
            body = re.search(r"public boolean " + method + r"\([^)]*\)\s*\{(.*?)\n    \}", source, re.S)
            self.assertIsNotNone(body)
            self.assertIn(event, body.group(1))
            self.assertIn("noteUserInteraction(\"", body.group(1))
            self.assertIn("return super." + method + "(event);", body.group(1))

    def test_api29_smoke_proves_user_leaving_is_not_input(self):
        smoke = (ROOT / "scripts/ci/api29-startup-boundary-smoke.sh").read_text()
        block = smoke[smoke.index("# F01:"):smoke.index("PASS API29 user-leaving")]
        no_action = block.index("am start -W -f 0x10040000 -a android.settings.SETTINGS")
        leaving = block.index("am start -W -a android.settings.SETTINGS", no_action)
        negative = block.index('!= 0 ]]; then')
        key = block.index("input keyevent KEYCODE_F1")
        positive = block.index('!= 1 ||')
        self.assertLess(no_action, leaving)
        self.assertLess(leaving, negative)
        self.assertLess(negative, key)
        self.assertLess(key, positive)
        self.assertIn("phase=home.first_input", block)
        self.assertIn("missing-process-trace", block)
        self.assertIn("assert_launcher_focus", block[leaving:negative])
        # The first-input mark is once per process, so both checks must prove the same process.
        self.assertLess(block.index('[[ $(launcher_pid) == "$input_pid" ]]'), negative)
        self.assertIn('$(launcher_pid) != "$input_pid"', block[positive:])

    def test_f01_waits_for_real_focus_before_sampling_pid(self):
        smoke = (ROOT / "scripts/ci/api29-startup-boundary-smoke.sh").read_text()
        # The AVD returned a successful am receipt for launcher3 before the
        # requested process existed. Simulate that ordering without any device.
        probe = smoke[smoke.index("launcher_pid()"):smoke.index("# Both user-leaving paths")]
        with tempfile.TemporaryDirectory() as proof:
            script = r"""
set -euo pipefail
proof=$1
adb() {
  case "$*" in
    "shell run-as "*) echo '<boolean name="offered_v1" value="true" />' ;;
    *android.settings.SETTINGS*) touch "$proof/settings" ;;
    "shell am force-stop com.cbkii.ts18launcher") test -f "$proof/settings" ;;
    "shell am force-stop app.organicmaps.incar") ;;
    "shell am start "*) echo "Activity: com.android.launcher3/.Launcher" ;;
    "shell dumpsys window displays")
      if [[ -f $proof/pending ]]; then
        touch "$proof/focused"
        echo "mCurrentFocus=Window{com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity}"
      else
        touch "$proof/pending"
        echo "mCurrentFocus=Window{com.android.launcher3/.Launcher}"
      fi ;;
    "shell pidof com.cbkii.ts18launcher") test -f "$proof/focused" && echo 123 ;;
    *) exit 99 ;;
  esac
}
""" + probe + 'test "$input_pid" = 123'
            subprocess.run(["bash", "-c", script, "probe", proof], check=True, timeout=6)

    def test_internal_staging_and_automatic_maps_flags(self):
        script = (ROOT / "launcher/src/main/assets/nav/nav-window.sh").read_text()
        self.assertIn('cold_flags=0x10000000', script)
        self.assertIn('[ "$COLD_POLICY" != automatic ] || cold_flags=0x10040000', script)
        self.assertEqual(2, script.count('-f "$cold_flags" -n "$component"'))
        self.assertEqual(2, script.count('-f 0x10040000 -n "$startup_entry"'))

    def test_discovery_consumes_pending_continuation(self):
        source = (SRC / "NavigationWindowController.java").read_text()
        body = source.split("if (!startupDiscoveryPerformed)", 1)[1].split("if (!compactResolved", 1)[0]
        self.assertIn("drainPendingWork();", body)


if __name__ == "__main__":
    unittest.main()
