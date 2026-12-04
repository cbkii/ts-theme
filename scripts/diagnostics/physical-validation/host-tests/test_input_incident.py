"""Host contract checks for the bounded incident follow-up and quiet comparison."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class IncidentTests(unittest.TestCase):
    def test_incident_has_bounded_read_only_paired_observations(self):
        source = (ROOT / "input-incident.sh").read_text()
        for required in ('"$i" -lt 12', 'START+90', 'dumpsys input',
                         'dumpsys window windows', 'SAMPLES.tsv', 'STOP',
                         'boot-followup-', 'UNKNOWN'):
            self.assertIn(required, source)
        for forbidden in ('input keyevent', 'input tap', 'settings put', 'am start',
                          'setenforce', 'pm clear'):
            self.assertNotIn(forbidden, source)

    def test_child_registered_and_stopped_before_manifest(self):
        source = (ROOT / "collector.sh").read_text()
        self.assertIn('register input "$JT"', source)
        self.assertIn('"$INPUTJOB"; do signal_job', source)
        self.assertIn('"$INPUTJOB"; do stop_job', source)
        self.assertIn('RUN_SECONDS=145', source)
        self.assertIn('NEXT_VIDEO=$((START+90))', source)
        self.assertIn('QUIET_END', source)
        self.assertLess(source.index('stop_observers\n'), source.index('if [ "$live" = no ]; then seal'))

if __name__ == "__main__":
    unittest.main()
