"""Run the real shell scheduling and admission logic with local stand-ins."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

MODULE = Path(__file__).resolve().parents[1]
SOURCE = (MODULE / "collector.sh").read_text()


def function(name):
    start = SOURCE.index(name + "() {")
    return SOURCE[start:SOURCE.index("\n}", start) + 2]


class StartupCapture(unittest.TestCase):
    def plan(self, boot, override=None, followup="no", incident="no"):
        with TemporaryDirectory() as directory:
            if override is not None:
                (Path(directory) / "CAPTURE_MODE.conf").write_text(override)
            script = """
b() { "$@"; }
number() { case "$1" in ''|*[!0-9]*) return 1;; esac; }
MODDIR=$1 ROOT=$2 count=$3 FOLLOWUP=$4 INPUT_FOLLOWUP=$5 START=20
""" + function("capture_plan") + """
capture_plan
echo "$MODE $NEXT_VIDEO $MAX_VIDEO $LATE_SNAPSHOTS"
"""
            return subprocess.check_output(
                ["sh", "-uc", script, "plan", str(MODULE), directory, str(boot), followup, incident],
                text=True, timeout=3).strip()

    def test_all_three_starts_prioritise_recording(self):
        for boot in (1, 2, 3):
            self.assertEqual("startup 20 3 yes", self.plan(boot))
        self.assertLess(SOURCE.index("  request_video\n"), SOURCE.index('capture "$OUT/early-ring'))
        self.assertLess(SOURCE.index('download_probe "$BOOTID"'), SOURCE.index("  request_video\n"))

    def test_operator_controls_and_followup(self):
        for boot, delay in ((1, "23 7 no"), (2, "110 7 yes"), (3, "23 7 no")):
            self.assertEqual("validation " + delay, self.plan(boot, "CAPTURE_MODE=validation"))
        self.assertEqual("lean 23 0 no", self.plan(1, "CAPTURE_MODE=lean"))
        self.assertEqual("lean 23 2 no", self.plan(3, "CAPTURE_MODE=lean"))
        self.assertEqual("startup 23 2 no", self.plan(3, None, "yes", "yes"))

    def test_invalid_override_and_logs_only_never_request_pixels(self):
        for override in ("CAPTURE_MODE=logs_only", "", "CAPTURE_MODE=unknown",
                         "CAPTURE_MODE=startup\nCAPTURE_MODE=logs_only", "CAPTURE_MODE=startup\n#" + "x"*1024):
            self.assertEqual("logs_only 23 0 no", self.plan(1, override))

    def test_display_storage_and_single_recorder(self):
        script = """
bounded() { echo "$display"; }
b() { case "$1" in du) echo "$space";; *) "$@";; esac; }
number() { case "$1" in ''|*[!0-9]*) return 1;; esac; }
event() { :; }
status() { :; }
job() { echo "$2 $3 $4"; JT=active; }
register() { :; }
MODDIR=module OUT=run MAX_VIDEO=3 VIDEO='' VTRIES=0 NOW=20 NEXT_VIDEO=20
RUN_BUDGET_BYTES=32000000 VLAST=0 PROFILE=2
""" + function("request_video") + """
display=stopped space=1
request_video
[ "$VTRIES" = 0 ] || exit 1
display=running space=28000
request_video
[ "$VTRIES" = 3 ] || exit 2
VTRIES=0 space=1
request_video
request_video
[ "$VTRIES" = 1 ] || exit 3
"""
        self.assertEqual("run/video-01.mp4 45 2", subprocess.check_output(
            ["sh", "-uc", script], text=True, timeout=3).strip())
