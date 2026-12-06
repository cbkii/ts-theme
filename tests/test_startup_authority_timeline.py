"""Host tests for the read-only startup authority timeline. No device qualification claim."""
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/diagnostics/startup_authority_timeline.py'
spec = importlib.util.spec_from_file_location('startup_authority_timeline', SCRIPT)
timeline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(timeline)

BOOT1 = 'boot-1-0123abcd-0000-4000-8000-000000000001'
BOOT2 = 'boot-2-0123abcd-0000-4000-8000-000000000002'


def line(mono_ms, tag, msg, pid=2100, level='I'):
    # logcat -v threadtime -v monotonic layout
    return f'{mono_ms // 1000:>6}.{mono_ms % 1000:03d}  {pid:>5}  {pid:>5} {level} {tag:<8}: {msg}'


def media(elapsed, surface, event, detail=''):
    # Mirrors MediaEventTrace.record + logInfo
    return f'{elapsed}ms {surface}/{event}' + (f' · {detail}' if detail else '') + ' uid=10080'


# Boot 1: consent ON, fullscreen-first N2 cold launch, compacted 2345 ms later; input afterwards.
FIRST = '\n'.join([
    line(8000, 'TS18Startup', 'phase=process.start elapsed=8000 process=0 boot_id=0123abcd-0000-4000-8000-000000000001'),
    line(9000, 'TS18Startup', 'phase=home.first_draw elapsed=9000 process=1000'),
    line(9600, 'TS18Media', media(9600, 'compact-startup', 'accepted-evidence',
                                  'request=1 consent=ON lastAuthenticated=true provider=true task=-1 renderer=false '
                                  'pid=-1 activity=-1 generation=-1 sampledAt=9500')),
    line(9700, 'OrganicMaps', 'PRIVATE lat=51.5 lon=-0.1 should never be reported'),
])
SECOND = '\n'.join([
    # Logcat restart re-reads part of the buffer: this duplicate must be counted once.
    line(9000, 'TS18Startup', 'phase=home.first_draw elapsed=9000 process=1000'),
    line(9800, 'TS18Nav', 'operation start transaction=1 method=N2 goal=compact deadline=30000 task=-1'),
    line(10000, 'TS18Nav', 'cold launch transaction=1 package=app.organicmaps.incar component=x/.Y display=0 mode=1',
         pid=3300),
    line(12345, 'TS18Nav', 'windowed package=app.organicmaps.incar task=41 stack=7 mode=5 '
                           'bounds=[0,0][800,480] launched=true transaction=1'),
    line(15000, 'TS18Startup', 'phase=home.first_input elapsed=15000 process=7000'),
])
# Boot 2: input before any launch; consent ON but no helper cold launch; yield traced.
BOOT2_LOG = '\n'.join([
    line(7000, 'TS18Startup', 'phase=home.first_draw elapsed=7000 process=900'),
    line(7400, 'TS18Media', media(7400, 'compact-startup', 'accepted-evidence', 'request=1 consent=ON sampledAt=7300')),
    line(8000, 'TS18Startup', 'phase=home.first_input elapsed=8000 process=1900'),
    line(8001, 'TS18Media', media(8001, 'navigation', 'automatic-cold-yield',
                                  'cause=touch state=IDLE task=-1 operation=0 bootstrap=false consent=ON '
                                  'affectsColdStart=true')),
    line(8200, 'TS18Nav', 'FAIL STARTUP_FOCUS_UNKNOWN', pid=3301),
])


class StartupAuthorityTimelineTest(unittest.TestCase):
    def write_tree(self, root):
        (root / BOOT1).mkdir()
        (root / BOOT2).mkdir()
        (root / BOOT1 / 'target-logcat-1.txt').write_text(FIRST + '\n')
        (root / BOOT1 / 'target-logcat-2.txt').write_text(SECOND + '\n')
        (root / BOOT2 / 'target-logcat-1.txt').write_text(BOOT2_LOG + '\n')

    def test_directory_timeline_measures_fullscreen_phase_and_consent_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write_tree(Path(tmp))
            report = timeline.analyse([Path(tmp)])
        first = report['runs'][BOOT1]
        self.assertEqual(first['boot_ids'], ['0123abcd-0000-4000-8000-000000000001'])
        self.assertEqual(first['clock_offset_ms'], dict(min=0, median=0, max=0))
        self.assertEqual(first['cold_launches'], [dict(transaction='1', cold_mode='1', windowed_mode='5',
                                                       fullscreen_phase_ms=2345)])
        self.assertEqual(first['consent_at_launch'][0]['consent_age_ms'], 500)
        self.assertTrue(first['consent_at_launch'][0]['within_window'])
        self.assertEqual(first['operations'][0]['method'], 'N2')
        self.assertEqual(first['first_launch_minus_first_input_ms'], -5000)
        self.assertTrue(any('fullscreen-first' in note for note in first['inference']))
        self.assertFalse(any('HOME input preceded' in note for note in first['inference']))

    def test_input_without_launch_is_reported_as_inference_not_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write_tree(Path(tmp))
            second = timeline.analyse([Path(tmp)])['runs'][BOOT2]
        self.assertEqual(second['cold_launches'], [])
        self.assertEqual(second['yields'], [dict(elapsed_ms=8001, event='automatic-cold-yield', cause='touch',
                                                 affects_cold_start='true')])
        self.assertEqual(second['failures'], [dict(mono_ms=8200, source='helper', code='STARTUP_FOCUS_UNKNOWN')])
        self.assertTrue(any('consistent with the HOME-input automatic yield' in n
                            and 'alternative explanation' in n for n in second['inference']))

    def test_duplicate_lines_from_logcat_restart_are_counted_once(self):
        events = timeline.parse_lines([FIRST.encode(), SECOND.encode()])
        draws = [e for e in events if 'home.first_draw' in e['msg']]
        self.assertEqual(len(draws), 1)
        self.assertFalse(any(e['tag'] == 'OrganicMaps' for e in events))

    def test_archive_input_and_private_lines_never_reach_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'evidence.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                for name, text in ((f'{BOOT1}/target-logcat-1.txt', FIRST), (f'{BOOT1}/target-logcat-2.txt', SECOND),
                                   (f'{BOOT2}/target-logcat-1.txt', BOOT2_LOG)):
                    data = text.encode()
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
            report = timeline.analyse([archive])
            rendered = timeline.markdown(report) + json.dumps(report)
        self.assertEqual(sorted(report['runs']), [BOOT1, BOOT2])
        self.assertNotIn('PRIVATE', rendered)
        self.assertNotIn('51.5', rendered)
        self.assertIn('| 1 | 1 | 5 | 2345 | 500 | True |', rendered)

    def test_unsafe_archive_entry_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'bad.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                info = tarfile.TarInfo('../target-logcat-1.txt')
                info.size = 0
                tar.addfile(info, io.BytesIO(b''))
            with self.assertRaises(ValueError):
                timeline.analyse([archive])

    def test_consent_outside_window_is_flagged(self):
        late = '\n'.join([
            line(1000, 'TS18Media', media(1000, 'compact-startup', 'accepted-evidence', 'consent=ON sampledAt=900')),
            line(9901, 'TS18Nav', 'cold launch transaction=4 package=p component=c display=0 mode=5'),
        ])
        run = timeline.analyse_run(timeline.parse_lines([late.encode()]))
        self.assertEqual(run['consent_at_launch'][0]['consent_age_ms'], 9001)
        self.assertFalse(run['consent_at_launch'][0]['within_window'])
        self.assertTrue(any('outside the 8 s consent window' in n for n in run['inference']))

    def test_cold_browser_bind_sequence_is_ordered_across_launcher_framework_and_server(self):
        component = 'com.tw.media/org.oxycblt.auxio.AuxioService'
        target = '\n'.join([
            line(20000, 'TS18Media', media(20000, 'm2', 'start-diagnostic',
                                           f'com.tw.media phase=connect-request attempt=3 component={component} '
                                           'caller=uid10080')),
            line(20420, 'TS18Browser', 'phase=create service=org.oxycblt.auxio.AuxioService', pid=4100),
            line(20421, 'TS18Browser', 'phase=create service=other.Service', pid=4200),  # foreign pid
            line(20600, 'TS18Browser', 'phase=token ready=true', pid=4100),
            line(20610, 'TS18Browser', 'phase=bind service=org.oxycblt.auxio.AuxioService '
                                       'action=android.media.browse.MediaBrowserService binder=true token=true',
                 pid=4100),
            line(20650, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=true', pid=4100),
            line(20700, 'TS18Media', media(20700, 'm2', 'start-diagnostic',
                                           'com.tw.media outcome=failed elapsedMs=700 phase=connection-callback '
                                           f'attempt=3 class=unknown-bind-or-root component={component} '
                                           'unlocked=true')),
            line(25000, 'TS18Media', media(25000, 'm2', 'start-diagnostic',
                                           f'com.tw.media phase=connect-request attempt=4 component={component}')),
            line(25300, 'TS18Media', media(25300, 'm2', 'start-diagnostic',
                                           'com.tw.media outcome=connected phase=session-token attempt=4 '
                                           'elapsedMs=300')),
        ])
        framework = '\n'.join([
            line(20400, 'ActivityManager', f'Start proc 4100:com.tw.media/u0a85 for service {{{component}}}', pid=900),
            line(20401, 'ActivityManager', 'Start proc 4300:com.example.private/u0a99 for activity {x/.Y}', pid=900),
            line(20690, 'MediaBrowser', f'onConnectFailed for ComponentInfo{{{component}}}', pid=2100, level='E'),
            line(20695, 'ActivityManager', 'Displayed com.example.private/.Secret: +1s', pid=900),
        ])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / BOOT1).mkdir()
            (Path(tmp) / BOOT1 / 'target-logcat-1.txt').write_text(target + '\n')
            (Path(tmp) / BOOT1 / 'framework-admission-1.txt').write_text(framework + '\n')
            report = timeline.analyse([Path(tmp)])
        run = report['runs'][BOOT1]
        first, second = run['browser_binds']
        self.assertEqual(first['server_pid'], 4100)
        self.assertEqual(first['outcome'], dict(result='failed', phase='connection-callback', elapsed_ms='700',
                                                at_ms=700))
        self.assertEqual([s['step'] for s in first['steps']], [
            'framework:start-proc pid=4100 for=service', 'server:create', 'server:token ready=true',
            'server:bind binder=true token=true', 'server:root token=true', 'client:onConnectFailed'])
        self.assertEqual(first['steps'][0]['at_ms'], 400)
        self.assertIn('onGetRoot returned null', first['inference'])
        self.assertEqual(second['outcome']['result'], 'connected')
        self.assertEqual(second['inference'], '')
        rendered = timeline.markdown(report) + json.dumps(report)
        self.assertNotIn('com.example.private', rendered)
        self.assertIn('+400 ms framework:start-proc pid=4100 for=service', rendered)

    def test_failed_bind_without_server_evidence_is_not_blamed_on_the_service(self):
        target = '\n'.join([
            line(1000, 'TS18Media', media(1000, 'm2', 'start-diagnostic',
                                          'com.tw.media phase=connect-request attempt=1 component=c/.S')),
            line(1200, 'TS18Media', media(1200, 'm2', 'start-diagnostic',
                                          'com.tw.media outcome=failed elapsedMs=200 phase=connection-callback '
                                          'attempt=1')),
        ])
        bind = timeline.analyse_run(timeline.parse_lines([target.encode()]))['browser_binds'][0]
        self.assertEqual(bind['steps'], [])
        self.assertIn('bindService returning false', bind['inference'])

    def test_framework_service_no_root_line_and_unset_token_wait_are_classified(self):
        target = '\n'.join([
            line(1000, 'TS18Media', media(1000, 'm2', 'start-diagnostic',
                                          'com.tw.media phase=connect-request attempt=1 component=c/.S')),
            line(1100, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=true', pid=4100),
            line(1101, 'MediaBrowserService', 'No root for client com.cbkii.ts18launcher from service '
                                              'androidx.media.MediaBrowserServiceCompat$X', pid=4100),
            line(1102, 'MediaBrowserService', 'No root for client com.other.client from service x.Y', pid=4700),
            line(1150, 'TS18Media', media(1150, 'm2', 'start-diagnostic',
                                          'com.tw.media outcome=failed elapsedMs=150 phase=connection-callback '
                                          'attempt=1')),
            line(5000, 'TS18Media', media(5000, 'm2', 'start-diagnostic',
                                          'com.tw.media phase=connect-request attempt=2 component=c/.S')),
            line(5100, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=false', pid=4100),
        ])
        refused, waiting = timeline.analyse_run(timeline.parse_lines([target.encode()]))['browser_binds']
        self.assertEqual([s['step'] for s in refused['steps']], ['server:root token=true', 'server:no-root'])
        self.assertIn('onGetRoot returned null', refused['inference'])
        self.assertIsNone(waiting['outcome'])
        self.assertIn('session is unset, so the client waits', waiting['inference'])


if __name__ == '__main__':
    unittest.main()
