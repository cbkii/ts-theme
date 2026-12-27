"""Host tests for the read-only startup authority timeline. No device qualification claim."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/diagnostics/startup_authority_timeline.py'
spec = importlib.util.spec_from_file_location('startup_authority_timeline', SCRIPT)
timeline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(timeline)

ID1 = '0123abcd-0000-4000-8000-000000000001'
ID2 = '0123abcd-0000-4000-8000-000000000002'
BOOT1 = f'boot-1-{ID1}'
BOOT2 = f'boot-2-{ID2}'
LAUNCHER_PID = 2100
COMPONENT = 'com.tw.media/org.oxycblt.auxio.AuxioService'


def line(mono_ms, tag, msg, pid=LAUNCHER_PID, level='I', tid=None):
    # logcat -v threadtime -v monotonic layout
    return f'{mono_ms // 1000:>6}.{mono_ms % 1000:03d}  {pid:>5}  {tid or pid:>5} {level} {tag:<8}: {msg}'


def media(elapsed, surface, event, detail=''):
    # Mirrors MediaEventTrace.record + logInfo
    return f'{elapsed}ms {surface}/{event}' + (f' · {detail}' if detail else '') + ' uid=10080'


def m2(mono, detail, pid=LAUNCHER_PID):
    return line(mono, 'TS18Media', media(mono, 'm2', 'start-diagnostic', detail), pid=pid)


def start_proc(mono, pid, package=COMPONENT.split('/')[0]):
    return line(mono, 'ActivityManager', f'Start proc {pid}:{package}/u0a85 for service {{{COMPONENT}}}', pid=900)


def run_of(*lines):
    return timeline.analyse_run(timeline.parse_lines(['\n'.join(lines).encode()]))


# Boot 1: consent ON, fullscreen-first N2 cold launch, compacted later; input afterwards.
FIRST = '\n'.join([
    line(7990, 'TS18Startup', f'phase=process.start elapsed=7600 process=0 boot_id={ID1}'),
    line(8000, 'TS18Startup', 'phase=app.create elapsed=8000 process=400'),
    line(9000, 'TS18Startup', 'phase=home.first_draw elapsed=9000 process=1400'),
    line(9600, 'TS18Media', media(9600, 'compact-startup', 'accepted-evidence',
                                  'request=1 consent=ON lastAuthenticated=true provider=true task=-1 renderer=false '
                                  'pid=-1 activity=-1 generation=-1 sampledAt=9500')),
    line(9700, 'TS18Startup', 'phase=home.content elapsed=9700 process=2100 PRIVATE 51.5'),
])
SECOND = '\n'.join([
    # Logcat restart re-reads part of the buffer: this duplicate must be counted once.
    line(9000, 'TS18Startup', 'phase=home.first_draw elapsed=9000 process=1400'),
    line(9800, 'TS18Nav', 'operation start transaction=1 method=N2 goal=compact deadline=30000 task=-1'),
    line(9900, 'TS18Nav', 'launch-journal phase=dispatching method=N2 transaction=1 owner=3300', pid=3300),
    line(10000, 'TS18Nav', 'cold launch transaction=1 package=app.organicmaps.incar component=x/.Y display=0 mode=1',
         pid=3300),
    line(12345, 'TS18Nav', 'windowed package=app.organicmaps.incar task=41 stack=7 mode=5 '
                           'bounds=[0,0][800,480] launched=true transaction=1'),
    line(15000, 'TS18Startup', 'phase=home.first_input elapsed=15000 process=7400'),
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


class TimelineTest(unittest.TestCase):
    def write_tree(self, root):
        (root / BOOT1).mkdir()
        (root / BOOT2).mkdir()
        (root / BOOT1 / 'target-logcat-1.txt').write_text(FIRST + '\n')
        (root / BOOT1 / 'target-logcat-2.txt').write_text(SECOND + '\n')
        (root / BOOT2 / 'target-logcat-1.txt').write_text(BOOT2_LOG + '\n')

    def test_dispatch_timing_method_and_consent_age_come_from_the_launch_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write_tree(Path(tmp))
            first = timeline.analyse([Path(tmp)])['runs'][BOOT1]
        self.assertEqual(first['boot_ids'], [ID1])
        # process.start is excluded from clock samples, so no false divergence.
        self.assertEqual(first['clock_offset_ms'], dict(min=0, median=0, max=0))
        launch = first['cold_launches'][0]
        self.assertEqual((launch['method'], launch['fullscreen_first'], launch['dispatch_source']),
                         ('N2', True, 'launch-journal'))
        self.assertEqual((launch['am_start_ms'], launch['dispatch_to_windowed_ms'], launch['windowed_mode']),
                         (100, 2445, '5'))
        self.assertEqual(first['consent_at_launch'][0]['consent_age_ms'], 400)
        self.assertTrue(first['consent_at_launch'][0]['within_window'])
        self.assertEqual(first['first_dispatch_minus_first_input_ms'], -5100)
        self.assertFalse(any('diverged' in note for note in first['inference']))
        self.assertTrue(any('fullscreen-first' in note for note in first['inference']))

    def test_later_off_and_other_process_cannot_supply_readiness(self):
        run = run_of(
            line(100, 'TS18Startup', 'phase=process.start elapsed=100 process=0'),
            line(200, 'TS18Media', media(200, 'compact-startup', 'accepted-evidence', 'consent=ON sampledAt=100')),
            line(300, 'TS18Media', media(300, 'compact-startup', 'accepted-evidence', 'consent=OFF sampledAt=290')),
            line(400, 'TS18Nav', 'cold launch transaction=2 package=p component=c display=0 mode=5'),
            line(500, 'TS18Startup', 'phase=home.first_draw elapsed=500 process=20', pid=9999))
        self.assertNotIn('home.first_draw', run['phases'])
        self.assertIsNone(run['consent_at_launch'][0]['consent_age_ms'])

    def test_option_fallback_is_reported_as_n2_fullscreen_first_despite_logged_mode(self):
        run = run_of(
            line(1000, 'TS18Nav', 'launch-journal phase=dispatching method=N1 transaction=2 owner=1', pid=3300),
            line(1300, 'TS18Nav', 'launch-journal phase=dispatching method=N2 transaction=2 owner=1', pid=3300),
            line(1500, 'TS18Nav', 'cold launch transaction=2 package=p component=c display=0 mode=5', pid=3300),
        )
        launch = run['cold_launches'][0]
        self.assertEqual((launch['method'], launch['logged_mode'], launch['fullscreen_first'], launch['am_start_ms']),
                         ('N2', '5', True, 200))

    def test_reused_transaction_ids_do_not_pair_across_operations(self):
        run = run_of(
            line(10000, 'TS18Nav', 'cold launch transaction=1 package=p component=c display=0 mode=1', pid=3300),
            line(200000, 'TS18Nav', 'operation start transaction=1 method=N2 goal=compact deadline=1 task=-1'),
            line(201000, 'TS18Nav', 'windowed package=p task=9 stack=1 mode=5 bounds=b launched=true transaction=1'),
        )
        self.assertIsNone(run['cold_launches'][0]['dispatch_to_windowed_ms'])

    def test_consent_window_is_exclusive_at_eight_seconds(self):
        run = run_of(
            line(1000, 'TS18Media', media(1000, 'compact-startup', 'accepted-evidence', 'consent=ON sampledAt=900')),
            line(8900, 'TS18Nav', 'cold launch transaction=4 package=p component=c display=0 mode=5'),
        )
        self.assertEqual(run['consent_at_launch'][0]['consent_age_ms'], 8000)
        self.assertFalse(run['consent_at_launch'][0]['within_window'])
        self.assertTrue(any('outside the 8 s consent window' in n for n in run['inference']))

    def test_traced_yield_is_reported_and_untraced_case_keeps_alternative_explanations(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write_tree(Path(tmp))
            second = timeline.analyse([Path(tmp)])['runs'][BOOT2]
        self.assertEqual(second['cold_launches'], [])
        self.assertEqual(second['yields'], [dict(elapsed_ms=8001, event='automatic-cold-yield', cause='touch',
                                                 affects_cold_start='true')])
        self.assertTrue(any('yielded to input (cause=touch)' in n for n in second['inference']))
        untraced = run_of(*[l for l in BOOT2_LOG.splitlines() if 'automatic-cold-yield' not in l])
        self.assertTrue(any('builds that do not trace yields' in n and 'alternative explanation' in n
                            for n in untraced['inference']))

    def test_duplicates_from_logcat_restart_are_counted_once_even_after_a_clock_step(self):
        events = timeline.parse_lines([FIRST.encode(), SECOND.encode()])
        self.assertEqual(len([e for e in events if 'home.first_draw' in e['msg']]), 1)
        self.assertFalse(any(e['tag'] == 'OrganicMaps' for e in events))
        request = m2(9000, 'com.tw.media phase=connect-request attempt=1 component=c/.S')
        replay = request.replace('     9.000', '    24.000', 1)
        self.assertNotEqual(request, replay)
        run = timeline.analyse_run(timeline.parse_lines([request.encode(), replay.encode()]))
        self.assertEqual(len(run['browser_binds']), 1)

    def test_clock_divergence_is_flagged(self):
        run = run_of(
            line(1000, 'TS18Startup', 'phase=app.create elapsed=1000 process=1'),
            line(2000, 'TS18Startup', 'phase=home.create elapsed=7000 process=2'),
        )
        self.assertTrue(any('diverged by 5000 ms' in n for n in run['inference']))

    def test_archive_input_and_private_lines_never_reach_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'evidence.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                folder = tarfile.TarInfo(BOOT2)
                folder.type = tarfile.DIRTYPE
                tar.addfile(folder)
                for name, text in ((f'./{BOOT1}/target-logcat-1.txt', FIRST), (f'{BOOT1}/target-logcat-2.txt', SECOND),
                                   (f'{BOOT2}/target-logcat-1.txt', BOOT2_LOG)):
                    data = text.encode()
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
            report = timeline.analyse([archive])
            rendered = timeline.markdown(report) + json.dumps(report)
        self.assertEqual(sorted(report['runs']), [BOOT1, BOOT2])
        self.assertEqual(report['input_errors'], [])
        self.assertNotIn('PRIVATE', rendered)
        self.assertNotIn('51.5', rendered)
        self.assertIn('| 1 | N2 | True | 100 | 2445 | 5 | 400 | True |', rendered)

    def test_followup_folders_and_a_single_boot_folder_keep_their_identity(self):
        a = f'boot-followup-120-{ID1}'
        b = f'boot-followup-95-{ID2}'
        with tempfile.TemporaryDirectory() as tmp:
            for name in (a, b):
                (Path(tmp) / name).mkdir()
                (Path(tmp) / name / 'target-logcat-1.txt').write_text(BOOT2_LOG + '\n')
            self.assertEqual(sorted(timeline.analyse([Path(tmp)])['runs']), [a, b])
            self.assertEqual(list(timeline.analyse([Path(tmp) / a])['runs']), [a])

    def test_unscoped_logs_from_two_boots_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            for index, ident in enumerate((ID1, ID2)):
                (Path(tmp) / f'target-logcat-{index}.txt').write_text(
                    line(1000 + index, 'TS18Startup', f'phase=process.start elapsed=1 process=0 boot_id={ident}') + '\n')
            with self.assertRaises(ValueError):
                timeline.analyse(sorted(Path(tmp).glob('*.txt')))

    def test_unsafe_archive_entry_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'bad.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                info = tarfile.TarInfo('../target-logcat-1.txt')
                info.size = 0
                tar.addfile(info, io.BytesIO(b''))
            with self.assertRaises(ValueError):
                timeline.analyse([archive])

    def test_truncated_or_foreign_inputs_are_reported_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'evidence.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                data = (FIRST + '\n') .encode() * 50
                info = tarfile.TarInfo(f'{BOOT1}/target-logcat-1.txt')
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            whole = archive.read_bytes()
            part = Path(tmp) / 'evidence.tar.gz.part-aa'
            part.write_bytes(whole[: len(whole) // 2])
            notes = Path(tmp) / 'notes.txt'
            notes.write_text('not a log\n')
            report = timeline.analyse([part, notes])
        self.assertEqual(sorted(e['input'] for e in report['input_errors']), ['evidence.tar.gz.part-aa', 'notes.txt'])
        malformed = run_of(line(1000, 'TS18Media', '1000ms m2/start-diagnostic ·   uid=10080'))
        self.assertEqual(malformed['browser_binds'], [])

    def test_output_path_ending_in_json_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, '-I', str(SCRIPT), tmp, '--output', str(Path(tmp) / 'x.json')],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('must not end in .json', result.stderr)


class BrowserBindTest(unittest.TestCase):
    def test_cold_bind_sequence_is_ordered_and_attributed_by_pid(self):
        framework = [
            start_proc(20400, 4100),
            line(20401, 'ActivityManager', 'Start proc 4300:com.example.private/u0a99 for activity {x/.Y}', pid=900),
            line(20690, 'MediaBrowser', f'onConnectFailed for ComponentInfo{{{COMPONENT}}}', level='E'),
            line(20695, 'ActivityManager', 'Displayed com.example.private/.Secret: +1s', pid=900),
        ]
        target = [
            m2(20000, f'com.tw.media phase=connect-request attempt=3 component={COMPONENT} '
                      f'callerUid=10080 callerPid={LAUNCHER_PID}'),
            line(20420, 'TS18Browser', 'phase=create service=org.oxycblt.auxio.AuxioService', pid=4100),
            line(20421, 'TS18Browser', 'phase=create service=other.Service', pid=4200),  # not the package's pid
            line(20600, 'TS18Browser', 'phase=token ready=true', pid=4100),
            line(20610, 'TS18Browser', 'phase=bind service=org.oxycblt.auxio.AuxioService '
                                       'action=android.media.browse.MediaBrowserService binder=true token=true', pid=4100),
            line(20650, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=true', pid=4100),
            m2(20700, f'com.tw.media outcome=failed elapsedMs=700 phase=connection-callback attempt=3 '
                      f'class=unknown-bind-or-root component={COMPONENT} unlocked=true'),
            line(23000, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=true', pid=4100),
            m2(25000, f'com.tw.media phase=connect-request attempt=4 component={COMPONENT}'),
            m2(25300, 'com.tw.media outcome=connected phase=session-token attempt=4 elapsedMs=300'),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / BOOT1).mkdir()
            (Path(tmp) / BOOT1 / 'target-logcat-1.txt').write_text('\n'.join(target) + '\n')
            (Path(tmp) / BOOT1 / 'framework-admission-1.txt').write_text('\n'.join(framework) + '\n')
            report = timeline.analyse([Path(tmp)])
        first, second = report['runs'][BOOT1]['browser_binds']
        self.assertEqual(first['server_pids'], [4100])
        self.assertEqual(first['outcome'], dict(result='failed', phase='connection-callback', reason=None,
                                                elapsed_ms='700', at_ms=700))
        # The root line at +3000 ms is past outcome + slack and is not attributed to attempt 3.
        self.assertEqual([s['step'] for s in first['steps']], [
            'framework:start-proc pid=4100 for=service', 'server:create', 'server:token ready=true',
            'server:bind binder=true token=true', 'server:root token=true', 'client:onConnectFailed'])
        self.assertIn('onGetRoot returned null', first['inference'])
        self.assertEqual((second['outcome']['result'], second['inference']), ('connected', ''))
        rendered = timeline.markdown(report) + json.dumps(report)
        self.assertNotIn('com.example.private', rendered)
        self.assertIn('+400 ms framework:start-proc pid=4100 for=service', rendered)

    def test_other_clients_lines_are_not_blamed_on_the_launcher(self):
        run = run_of(
            start_proc(500, 4100),
            m2(1000, 'com.tw.media phase=connect-request attempt=1 component=c/.S'),
            line(1200, 'MediaBrowser', f'onConnectFailed for ComponentInfo{{{COMPONENT}}}', pid=1500, level='E'),
            line(1250, 'TS18Browser', 'phase=root client=com.android.bluetooth uid=1002 token=false', pid=4100),
            line(1260, 'TS18Browser', 'phase=bind service=s action=other.Action binder=true token=true', pid=4100),
            line(1270, 'MediaBrowserService', 'No root for client com.other.client from service x.Y', pid=4100),
            line(1280, 'ActivityManager', 'Process com.tw.media2 (pid 4800) has died', pid=900),
            m2(1300, 'com.tw.media outcome=failed elapsedMs=300 phase=connection-callback attempt=1'),
        )
        bind = run['browser_binds'][0]
        self.assertEqual(bind['steps'], [])
        self.assertIn('bindService returning false', bind['inference'])

    def test_concurrent_packages_keep_their_own_windows_and_server_lines(self):
        run = run_of(
            start_proc(500, 4100),
            m2(1000, 'com.tw.media phase=connect-request attempt=1 component=c/.S'),
            m2(1050, 'com.navimods.radio phase=connect-request attempt=2 component=r/.S'),
            line(1400, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=true', pid=4100),
            m2(1500, 'com.tw.media outcome=failed elapsedMs=500 phase=connection-callback attempt=1'),
        )
        music, radio = run['browser_binds']
        self.assertEqual([s['step'] for s in music['steps']], ['server:root token=true'])
        self.assertEqual(radio['steps'], [])

    def test_warm_server_without_visible_start_is_unattributed(self):
        run = run_of(
            m2(1000, 'com.tw.media phase=connect-request attempt=1 component=c/.S'),
            line(1100, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=true', pid=4100),
            m2(1200, 'com.tw.media outcome=failed elapsedMs=200 phase=connection-callback attempt=1'),
        )
        bind = run['browser_binds'][0]
        self.assertEqual([s['step'] for s in bind['steps']], ['unattributed-server:root token=true'])
        self.assertIn('Unattributed server lines exist', bind['inference'])

    def test_outcomes_without_attempt_are_kept_separately(self):
        run = run_of(
            m2(1000, 'com.tw.media phase=connect-request attempt=1 component=c/.S'),
            m2(60000, 'com.tw.media outcome=deferred reason=user-locked'),
        )
        self.assertIsNone(run['browser_binds'][0]['outcome'])
        self.assertEqual(run['browser_outcomes_without_attempt'][0]['result'], 'deferred')
        self.assertEqual(run['browser_outcomes_without_attempt'][0]['reason'], 'user-locked')

    def test_server_refusal_and_unset_session_wait_are_classified(self):
        run = run_of(
            start_proc(500, 4100),
            m2(1000, 'com.tw.media phase=connect-request attempt=1 component=c/.S'),
            line(1100, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=true', pid=4100),
            line(1101, 'MediaBrowserService', 'No root for client com.cbkii.ts18launcher from service '
                                              'androidx.media.MediaBrowserServiceCompat$X', pid=4100),
            line(1102, 'MediaBrowserService', 'No root for client com.cbkii.ts18launcher from service x.Y', pid=4700),
            m2(1150, 'com.tw.media outcome=failed elapsedMs=150 phase=connection-callback attempt=1'),
            m2(5000, 'com.tw.media phase=connect-request attempt=2 component=c/.S'),
            line(5100, 'TS18Browser', 'phase=root client=com.cbkii.ts18launcher uid=10080 token=false', pid=4100),
        )
        refused, waiting = run['browser_binds']
        self.assertEqual([s['step'] for s in refused['steps']], ['server:root token=true', 'server:no-root'])
        self.assertIn('onGetRoot returned null', refused['inference'])
        self.assertIsNone(waiting['outcome'])
        self.assertIn('session is unset, so the client waits', waiting['inference'])



MASK_A = 'TS18Ready_10080_' + 'a' * 32
MASK_B = 'TS18Ready_10080_' + 'b' * 32
MASK_C = 'TS18Ready_10080_' + 'c' * 32


class RootWorkTest(unittest.TestCase):
    def test_counts_broker_and_helper_work_per_action_and_minute(self):
        r = run_of(
            line(1000, 'TS18Startup', 'phase=process.start elapsed=1000 process=0'),
            line(1100, 'TS18Startup', 'phase=app.create elapsed=1100 process=100'),
            line(2000, 'TS18Media', media(2000, 'root-broker', 'request', 'id=1 action=observe epoch=1')),
            line(2040, 'TS18Media', media(2040, 'root-broker', 'result', 'id=1 action=observe elapsedMs=40 code=FOREGROUND')),
            line(3000, 'TS18Media', media(3000, 'root-broker', 'request', 'id=2 action=observe epoch=1')),
            line(5000, 'TS18Media', media(5000, 'root-broker', 'unconfirmed', 'id=2 action=observe')),
            line(4000, 'TS18Nav', 'helper action=startup-source deadline=9000 method=M2/N2 elapsedMs=310 exit=0'),
            # 61.5 s is minute 1 from process.start (1.0 s) but minute 0 from the first root event (2.0 s).
            line(61500, 'TS18Nav', 'helper action=startup-source deadline=70000 method=M2/N2 elapsedMs=90 exit=1'),
            line(65000, 'TS18Media', media(65000, 'root-broker', 'request', 'id=3 action=return-home epoch=2')),
            line(65200, 'TS18Media', media(65200, 'root-broker', 'result', 'id=3 action=return-home elapsedMs=200 code=OK')),
        )
        work = r['root_work']
        self.assertEqual('process.start', work['origin'])
        self.assertEqual(dict(requests=2, results=1, unconfirmed=1, max_result_ms=40, codes={'FOREGROUND': 1}),
                         work['broker']['observe'])
        self.assertEqual(1, work['broker']['return-home']['requests'])
        self.assertEqual(dict(runs=2, nonzero_exit=1, total_ms=400, max_ms=310), work['helper']['startup-source'])
        # Minute 0 holds the two observe requests and the first helper run; minute 1 the rest.
        self.assertEqual([dict(minute=0, broker=2, helper=1), dict(minute=1, broker=1, helper=1)], work['per_minute'])
        self.assertIn('| broker | `observe` | 2 | 1 | 40 | FOREGROUND:1 |', timeline.markdown(
            dict(note='n', input_errors=[], runs={'r': r})))

    def test_no_root_work_falls_back_quietly(self):
        work = run_of(line(1000, 'TS18Startup', 'phase=app.create elapsed=1000 process=0'))['root_work']
        self.assertEqual(dict(origin='first-root-event', broker={}, helper={}, per_minute=[]), work)


class MaskIncidentTest(unittest.TestCase):
    def trace(self):
        return '\n'.join([
            line(5000, 'TS18Media', media(5000, 'startup-loader', 'mask-attached',
                                          f'{MASK_A} bounds=Rect(96, 0 - 1024, 512)')),
            line(6500, 'TS18Media', media(6500, 'startup-loader', 'mask-removed', MASK_A)),
            line(7000, 'TS18Media', media(7000, 'startup-loader', 'mask-attached',
                                          f'{MASK_B} bounds=Rect(96, 0 - 1024, 512)')),
            line(9000, 'TS18Media', media(9000, 'startup-loader', 'mask-removal-unconfirmed',
                                          f'{MASK_B} attached=true type=IllegalArgumentException')),
        ])

    def incident(self, root):
        folder = root / f'boot-followup-120-{ID1}'
        (folder / 'input-incident').mkdir(parents=True)
        (folder / 'target-logcat-1.txt').write_text(self.trace() + '\n')
        (folder / 'input-incident' / 'SAMPLES.tsv').write_text(
            'sample\tinput_start\tinput_end\twindow_start\twindow_end\tinput_rc\twindow_rc\n'
            '01\t6.000\t6.200\t6.300\t6.400\t0\t0\n'
            '02\t10.000\t10.200\t10.300\t10.400\t0\t0\n')
        (folder / 'input-incident' / '01-input.txt').write_text(
            f"    5: name='1a2b3c {MASK_A}', displayId=0, hasFocus=true\n    6: name='PRIVATE.notification'\n")
        (folder / 'input-incident' / '01-windows.txt').write_text(f'  Window #5 Window{{1a2b3c u0 {MASK_A}}}:\n')
        (folder / 'input-incident' / '02-input.txt').write_text(
            f"    5: name='1a2b3c {MASK_A}', displayId=0\n    7: name='9f9f9f {MASK_C}'\n")
        (folder / 'input-incident' / '02-windows.txt').write_text(f'  Window #5 Window{{4d4d4d u0 {MASK_B}}}:\n')
        return folder.name

    def test_mask_intervals_pair_attach_and_removal(self):
        run = timeline.analyse_run(timeline.parse_lines([self.trace().encode()]))
        first, second = run['masks']
        self.assertEqual((first['hold_ms'], first['removal'], first['bounds']), (1500, 'removed', 'Rect(96, 0 - 1024, 512)'))
        self.assertEqual(second['removal'], 'unconfirmed attached=true type=IllegalArgumentException')
        self.assertTrue(any('removal unconfirmed' in n for n in run['inference']))

    def test_nonzero_or_missing_dump_result_is_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            name = self.incident(Path(tmp))
            table = Path(tmp) / name / 'input-incident' / 'SAMPLES.tsv'
            table.write_text(table.read_text().replace('6.400\t0\t0', '6.400\t1'))
            report = timeline.analyse([Path(tmp)])
            one = report['runs'][name]['input_incident_samples'][0]
            self.assertFalse(one['mask_windows'])
            self.assertEqual(len(one['incomplete']), 2)
            self.assertIn('incomplete', timeline.markdown(report))

    def test_incident_dumps_are_compared_with_the_launcher_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            name = self.incident(Path(tmp))
            report = timeline.analyse([Path(tmp)])
            rendered = timeline.markdown(report) + json.dumps(report)
        one, two = report['runs'][name]['input_incident_samples']
        self.assertEqual([(w['source'], w['trace_state']) for w in one['mask_windows']],
                         [('dumpsys input', 'attached-per-trace'), ('dumpsys window', 'attached-per-trace')])
        states = {(w['source'], w['title']): (w['trace_state'], w['since_removed_ms']) for w in two['mask_windows']}
        self.assertEqual(states[('dumpsys input', MASK_A)], ('removed-before-dump', 3500))
        self.assertEqual(states[('dumpsys input', MASK_C)], ('unknown-to-trace', None))
        self.assertEqual(states[('dumpsys window', MASK_B)], ('listed-after-unconfirmed-removal', 1300))
        self.assertTrue(any('could not confirm' in n for n in report['runs'][name]['inference']))
        inference = report['runs'][name]['inference']
        self.assertTrue(any('stale-mask hypothesis (F13)' in n and 'sample 02' in n for n in inference))
        self.assertTrue(any('not in the captured launcher trace' in n for n in inference))
        self.assertNotIn('PRIVATE', rendered)
        self.assertNotIn('notification', rendered)

    def test_incident_files_outside_an_incident_folder_are_ignored(self):
        self.assertIsNone(timeline.file_key(['boot-1-x', 'SAMPLES.tsv']))
        self.assertEqual(timeline.file_key(['b', 'input-incident', '03-windows.txt']), ('incident', '03-windows.txt'))


if __name__ == '__main__':
    unittest.main()
