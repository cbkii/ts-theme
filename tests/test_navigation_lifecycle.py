"""Run the production helper against stateful Android command doubles."""
import json
import concurrent.futures
import os
import shlex
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "launcher/src/main/assets/nav/nav-window.sh"

ANDROID = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
p = Path(os.environ['ANDROID_STATE'])
s = json.loads(p.read_text())
def write_state(value):
    staged = p.with_name(p.name + '.' + str(os.getpid()))
    staged.write_text(json.dumps(value))
    staged.replace(p)
cmd = Path(sys.argv[0]).name
a = sys.argv[1:]
if cmd == 'id': print(0)
elif cmd == 'getprop':
    s['prop_reads'] = s.get('prop_reads', 0) + 1
    write_state(s)
    print('value')
elif cmd == 'dumpsys':
    if a[0] == 'input':
        if s.get('missing_input'): sys.exit(0)
        component = s.get('input_component', 'app.organicmaps.incar/app.organicmaps.MwmActivity')
        if '/' not in component: component = 'app.organicmaps.incar/' + component
        frame = s.get('input_frame', '[0,0][1280,720]')
        if s.get('input_frames'):
            frame = s['input_frames'].pop(0)
            write_state(s)
        row = ("  2: name='Window{abcd u0 " + component + "}', displayId=0, portalToDisplayId=-1, "
               "paused=false, hasFocus=true, hasWallpaper=false, visible=true, canReceiveKeys=true, "
               "flags=0x81810120, type=0x00000001, layer=0, frame=" + frame + ", globalScale=1.000000")
        if s.get('unfocused_input'): row = row.replace('hasFocus=true', 'hasFocus=false')
        print(row)
        if s.get('duplicate_input'): print(row)
        sys.exit(1 if s.get('truncated_input') else 0)
    if a[0] == 'window':
        focus_component = 'com.cbkii.ts18launcher/.HomeAlias'
        if s['focus'] == 42:
            focus_component = s.get('history_top', s.get('nav_component', 'app.organicmaps.MwmActivity'))
            if '/' not in focus_component: focus_component = 'app.organicmaps.incar/' + focus_component
        if s.get('focus_component'): focus_component = s['focus_component']
        print('mCurrentFocus=Window{fake u0 ' + focus_component + '}')
        print('  Window #0 Window{fake u0 app.organicmaps.incar/app.organicmaps.MwmActivity' + ('Other' if s.get('decoy_window') else '') + '}:')
        print('    mDisplayId=0 stackId=4')
        print('    mHasSurface=true isReadyForDisplay()=true')
        print('    isOnScreen=' + ('false' if s.get('window_hidden') else 'true'))
        print('    isVisible=' + ('false' if s.get('window_hidden') else 'true'))
        print('    Surface: shown=true layer=3')
        sys.exit(0)
    if a[1] == 'recents':
        print('ACTIVITY MANAGER RECENT TASKS (dumpsys activity recents)')
        if s.get('nav_alive', True): print('TaskRecord{fake #42 A=app.organicmaps.incar U=0 StackId=4 sz=1}')
        if s.get('empty_recents'): print('TaskRecord{old #41 A=app.organicmaps.incar U=0 StackId=-1 sz=0}')
        sys.exit(0)
    print('Display #0')
    for task, pkg, component, mode, stack, bounds in [
        (42, 'app.organicmaps.incar', s.get('nav_component', 'app.organicmaps.MwmActivity'), s['mode'], 4, s['bounds']),
        (7, 'com.cbkii.ts18launcher', s.get('home_component', 'com.cbkii.ts18launcher/.HomeAlias'), 1, 0, [0,0,0,0])]:
        if task == 42 and (not s.get('nav_alive', True) or s.get('activities_miss')): continue
        if '/' not in component: component = pkg + '/' + component
        print('  Stack #%s: type=standard mode=%s' % (stack, 'freeform' if mode == 5 else 'fullscreen'))
        if not s.get('unknown_bounds'): print('  mBounds=Rect(0, 0 - 0, 0)')
        print('    Task id #%s' % task)
        if not s.get('unknown_bounds'): print('    mBounds=Rect(%s, %s - %s, %s)' % tuple(bounds))
        print('    * TaskRecord{fake #%s A=%s U=0 StackId=%s sz=1}' % (task, pkg, stack))
        if task == 42 and 'history_top' in s:
            print('      * Hist #1: ActivityRecord{fake u0 %s t42}' % s['history_top'])
        print('      * Hist #0: ActivityRecord{fake u0 %s t%s}' % (component, task))
    if s.get('second_maps'):
        print('  Stack #9: type=standard mode=fullscreen')
        print('    Task id #43')
        print('    * TaskRecord{fake #43 A=app.organicmaps.incar U=0 StackId=9 sz=1}')
        print('      * Hist #0: ActivityRecord{fake u0 app.organicmaps.incar/app.organicmaps.MwmActivity t43}')
    if s.get('second_home'):
        print('  Stack #6: type=home mode=fullscreen')
        print('    Task id #8')
        print('    * TaskRecord{fake #8 A=com.cbkii.ts18launcher U=0 StackId=6 sz=1}')
        print('      * Hist #0: ActivityRecord{fake u0 com.cbkii.ts18launcher/.HomeAlias t8}')
    pkg = 'app.organicmaps.incar/app.organicmaps.MwmActivity' if s['focus'] == 42 else 'com.cbkii.ts18launcher/.HomeAlias'
    print('  mResumedActivity: ActivityRecord{fake u0 %s t%s}' % (pkg, s['focus']))
    if 'top_focus' in s:
        print('  topResumedActivity=ActivityRecord{fake u0 %s t%s}' % (pkg, s['top_focus']))
elif cmd == 'pidof':
    if s.get('nav_alive', True) or s.get('process_only'): print('4889')
    else: sys.exit(1)
elif cmd == 'pm': print('package:' + str(p))
elif cmd == 'app_process':
    a=a[a.index('com.cbkii.ts18launcher.NavTaskBridge')+1:]
    if not s.get('bridge_available'):
        print('UNKNOWN SecurityException permission_denied'); sys.exit(1)
    if s.get('ambiguous') and a[3] == '0':
        print('UNKNOWN IllegalStateException TASK_AMBIGUOUS'); sys.exit(1)
    if a[0] == 'recent-task':
        if 'recent_reply' in s: print(s['recent_reply']); sys.exit(s.get('recent_rc', 0))
        if s.get('nav_alive', True): print('FOUND 42 4 0 %s %s unknown unknown' % (s['mode'], ','.join(map(str,s['bounds'])))); sys.exit(0)
        retained = s.get('retained_recent', 0)
        if retained and a[3] in ('0', str(retained)): print('RECENT %s' % retained)
        else: print('NONE')
        sys.exit(0)
    if a[0] == 'reacquire-recent':
        s['commands'].append(['bridge', *a])
        if s.get('reacquire_refused'):
            write_state(s); print(s.get('refusal', 'REFUSED start=-91')); sys.exit(5)
        assert a[3] == str(s.get('retained_recent')), a
        s.update(nav_alive=True, mode=int(a[4]), bounds=[0,0,1280,720], focus=42,
                 nav_component=s.get('reacquired_component', 'app.organicmaps.MwmActivity'))
        s.pop('retained_recent', None); s['empty_recents'] = False
        write_state(s)
        print('FOUND 42 4 0 %s 0,0,1280,720 app.organicmaps.incar/%s unknown' % (s['mode'], s['nav_component']))
        sys.exit(0)
    if not s.get('nav_alive', True): print('NONE'); sys.exit(0)
    if a[0] != 'status':
        if a[0] == 'mode' and s.get('mode_method_absent'):
            print('UNSUPPORTED MODE_METHOD'); sys.exit(4)
        if s.get('bridge_top_missing'):
            print('UNKNOWN IllegalStateException TOP_ACTIVITY_UNOBSERVED'); sys.exit(1)
        if s.get('foreign_top'):
            print('UNKNOWN IllegalStateException LEGITIMATE_FOREIGN_ACTIVITY'); sys.exit(1)
        if s.get('shared_stack'):
            print('UNKNOWN IllegalStateException TASK_STACK_NOT_EXCLUSIVE'); sys.exit(1)
        s['commands'].append(['bridge', *a])
        s['mode'] = int(a[4]) if a[0] == 'mode' else s['mode']
        if a[0] == 'clear-fullscreen-bounds':
            if s.get('reject_clear_bounds'): print('UNKNOWN SecurityException resize_denied'); sys.exit(1)
            if not s.get('retain_compact_bounds'): s['bounds'] = [0,0,1280,720]
        if a[5] == '1': s['focus'] = 42
        write_state(s)
        if a[0] == 'mode' and 'lost_mode_reply' in s:
            # The binder accepted the mutation but the caller lost the reply.
            print(s.get('mode_output', ''))
            sys.exit(s['lost_mode_reply'])
    component = 'unknown' if s.get('unknown_top') else 'app.organicmaps.incar/app.organicmaps.MwmActivity'
    if a[0] == 'verify-fullscreen' and (s['mode'] != 1 or s['bounds'] != [0,0,1280,720]):
        print('UNKNOWN IllegalStateException GEOMETRY_NOT_VERIFIED'); sys.exit(1)
    print('FOUND 42 4 0 %s %s %s unknown' % (s['mode'], ','.join(map(str,s['bounds'])), component))
elif cmd == 'am':
    if a == ['help']:
        print('start' if s.get('no_direct_options') else 'start --windowingMode --display'); sys.exit(s.get('help_exit', 0))
    if a[:2] == ['stack', 'list']:
        print('Stack id=4 bounds=[0,0][1280,720] displayId=0 userId=0')
        if s.get('nav_alive', True): print('taskId=42: app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity')
        sys.exit(0)
    if a[0] == 'start':
        # Independent append receipts reveal duplicate dispatch even if state
        # snapshots race. One O_APPEND write, no read-modify-write counter.
        receipt = os.open(str(p.with_name('start-dispatches.jsonl')), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.write(receipt, json.dumps(a).encode() + bytes([10]))
        os.close(receipt)
    s['commands'].append(a)
    write_state(s)
    if a[0] == 'start':
        if s.get('exception_launch'):
            print('Exception occurred while executing start'); sys.exit(1)
        if s.get('reject_launch'):
            print('Error type 3: activity does not exist'); sys.exit(1)
        if '--task' in a: assert a[a.index('--task')+1] == '42', a
        else:
            s['nav_alive'] = not s.get('delayed_task')
            s['nav_component'] = s.get('cold_component', 'app.organicmaps.SplashActivity')
        s['mode'] = int(a[a.index('--windowingMode')+1]) if '--windowingMode' in a else 1; s['focus'] = 7 if s.get('delayed_task') else 42
    elif a[:2] == ['task', 'focus']:
        s['focus'] = int(a[2])
        if s.get('lost_on_focus'): s['nav_alive'] = False
        if s.get('resized_on_focus'): s['bounds'] = [0,0,1280,720]
        if s.get('transition_component_on_home_focus') and s['focus'] == 7:
            s['nav_component'] = 'app.organicmaps.incar/app.organicmaps.MwmActivity'
    elif a[:2] == ['task', 'resize']:
        if s['mode'] != 5 or s.get('reject_resize'):
            print('IllegalArgumentException: resizeTask not allowed on task=42', file=sys.stderr)
            if s.get('long_error'): print('stack trace line\n' * 60, file=sys.stderr)
            sys.exit(1)
        s['bounds'] = list(map(int, a[3:]))
    write_state(s)
'''


class NavigationLifecycleTest(unittest.TestCase):
    def run_helper(self, args, **overrides):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            bin_dir = work / 'bin'
            bin_dir.mkdir()
            for name in ('awk', 'sed', 'cat', 'cut', 'grep', 'head', 'rm', 'sleep', 'tr', 'python3', 'timeout', 'mkdir', 'rmdir', 'mv'):
                resolved = shutil.which(name) or (shutil.which('gtimeout') if name == 'timeout' else None)
                if resolved is None and name == 'timeout':
                    self.skipTest('GNU timeout required for bounded Android command doubles')
                (bin_dir / name).symlink_to(resolved)
            if overrides.get('boot_unavailable'):
                fake_cat = bin_dir / 'cat'; fake_cat.unlink()
                fake_cat.write_text('#!/bin/sh\nif [ "$1" = /proc/sys/kernel/random/boot_id ]; then exit 1; fi\nexec '
                                    + shlex.quote(shutil.which('cat')) + ' "$@"\n')
                fake_cat.chmod(0o700)
            for name in ('id', 'getprop', 'dumpsys', 'am', 'pm', 'pidof', 'app_process'):
                path = bin_dir / name
                path.write_text(ANDROID.replace('app.organicmaps.incar', overrides.get('nav_package', 'app.organicmaps.incar')))
                path.chmod(0o700)
            cold_policy = overrides.pop("cold_policy", "manual")
            consent_seconds = overrides.pop("consent_seconds", 8)
            method = overrides.pop("method", "N1")
            transition = overrides.pop("transition", "intent")
            replays = overrides.pop("replays", 1)
            parallel = overrides.pop("parallel", False)
            seed_claim = overrides.pop("seed_claim", False)
            previous_owner = overrides.pop("previous_owner", None)
            reject_once = overrides.pop("reject_once", False)
            legacy_claim = overrides.pop("legacy_claim", "")
            close_after_first = overrides.pop("close_after_first", False)
            reveal_after_first = overrides.pop("reveal_after_first", False)
            disable_claim = overrides.pop("disable_claim", False)
            state = dict(mode=5, bounds=[0,141,1131,702], focus=42, commands=[])
            state.update(overrides)
            if reject_once:
                state['reject_launch'] = True
            state_path = work / 'state.json'
            state_path.write_text(json.dumps(state))
            source = HELPER.read_text().replace('PATH=/system/bin:/system/xbin:/vendor/bin', f'PATH={bin_dir}', 1)
            source = source.replace('/proc/$$/stat', '/proc/self/stat')
            source = source.replace('/data/adb/ts18-launcher/', str(work / 'legacy') + '/')
            source = source.replace('/system/bin/toybox timeout -k 1', 'timeout -k 1')
            source = source.replace('ROOT_DIR=${TS18_STATE_DIR:?launcher private runtime directory required}', f'ROOT_DIR={work}', 1)
            if disable_claim:
                source = source.replace('mkdir "$launch_marker" 2>/dev/null || fail LAUNCH_PENDING', 'mkdir -p "$launch_marker"', 1)
            script = work / 'helper.sh'
            script.write_text(source)
            if previous_owner:
                boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
                automatic = work / ('auto-v1-0-app.organicmaps.incar-' + boot)
                automatic.mkdir()
                (automatic / 'identity').write_text('version=1 boot=' + boot + ' user=0 package=app.organicmaps.incar generation=1\n')
                (automatic / 'ready-owner').write_text(previous_owner + '\n')
                (automatic / 'recovered-123-456').mkdir()
            if seed_claim:
                boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
                claim = work / ('launch-0-' + overrides.get('nav_package', 'app.organicmaps.incar') + '-' + boot)
                claim.mkdir()
                if isinstance(seed_claim, str): (claim / 'state').write_text(seed_claim + '\n')
                os.utime(claim, (1, 1))
            if legacy_claim:
                boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
                (work / 'legacy' / (legacy_claim + '-0-app.organicmaps.incar-' + boot)).mkdir(parents=True)
            def invoke():
                env = {**os.environ, 'ANDROID_STATE': str(state_path), 'TS18_METHOD': method,
                       'TS18_TRANSITION': transition, 'TS18_COLD_POLICY': cold_policy}
                env.pop('TS18_HOME_TASK', None)
                if 'caller_home' in overrides:
                    env['TS18_HOME_TASK'] = str(overrides['caller_home'])
                if consent_seconds is not None:
                    now_ms = int(float(Path('/proc/uptime').read_text().split()[0]) * 1000)
                    env['TS18_CONSENT_UNTIL_MS'] = str(now_ms + consent_seconds * 1000)
                else:
                    env.pop('TS18_CONSENT_UNTIL_MS', None)
                return subprocess.run(['/bin/sh', str(script), *args], capture_output=True, text=True,
                                      env=env, timeout=12)
            if parallel:
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(lambda _: invoke(), range(2)))
                result = next((r for r in results if 'LAUNCH_PENDING' in r.stdout), results[-1])
            else:
                for iteration in range(replays):
                    result = invoke()
                    if reject_once and iteration == 0:
                        state = json.loads(state_path.read_text())
                        state['reject_launch'] = False
                        state_path.write_text(json.dumps(state))
                    if close_after_first and iteration == 0:
                        state = json.loads(state_path.read_text())
                        state.update(nav_alive=False, focus=7)
                        state_path.write_text(json.dumps(state))
                    if reveal_after_first and iteration == 0:
                        state = json.loads(state_path.read_text())
                        state.update(nav_alive=True, nav_component='app.organicmaps.MwmActivity', focus=overrides.get('reveal_focus', 7))
                        state_path.write_text(json.dumps(state))
            final_state = json.loads(state_path.read_text())
            if previous_owner:
                final_state['recoveries'] = sorted(p.name for p in automatic.glob('recovered-*'))
                final_state['has_identity'] = (automatic / 'identity').is_file()
            final_state['claims_remaining'] = len(list(work.glob('launch-*')))
            final_state['claim_states'] = [c.joinpath('state').read_text().strip() for c in work.glob('launch-*') if c.joinpath('state').exists()]
            final_state['automatic_claims'] = len(list(work.glob('auto-v1-*')))
            receipt = work / 'start-dispatches.jsonl'
            final_state['start_dispatches'] = len(receipt.read_text().splitlines()) if receipt.exists() else 0
            return result, final_state

    def test_opt_out_blocks_new_cold_admission_but_adopts_warm_task(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1']
        result, state = self.run_helper(args, nav_alive=False, focus=7, cold_policy='deny')
        self.assertIn('AUTOSTART_DISABLED_OR_UNAVAILABLE', result.stdout)
        self.assertEqual(0, state['start_dispatches'])
        result, state = self.run_helper(args, cold_policy='deny')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(0, state['start_dispatches'])

    def test_automatic_receipt_is_decimal_and_conservative_at_boot(self):
        code = HELPER.read_text().split('automatic_receipt_current() {', 1)[1].split('\n}', 1)[0]
        code = code.replace('read -r consent_uptime _ < /proc/uptime', 'consent_uptime=$1')
        script = 'COLD_POLICY=automatic; TS18_CONSENT_UNTIL_MS=$2; check_receipt() {' + code + '\n}\ncheck_receipt "$1"'
        for uptime, upper in [('0.00', 9), ('0.08', 89), ('0.09', 99), ('12.34', 12349)]:
            for deadline, expected in [(upper, 1), (upper + 1, 0)]:
                with self.subTest(uptime=uptime, deadline=deadline):
                    result = subprocess.run(['/bin/sh', '-c', script, 'test', uptime, str(deadline)],
                                            capture_output=True, text=True, timeout=2)
                    self.assertEqual(expected, result.returncode, result.stderr)

    def test_expired_or_missing_consent_refuses_cold_dispatch_without_journal(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1']
        for seconds in (0, None):
            with self.subTest(seconds=seconds):
                result, state = self.run_helper(args, nav_alive=False, focus=7,
                                                cold_policy='automatic', consent_seconds=seconds)
                self.assertIn('AUTOSTART_DISABLED_OR_UNAVAILABLE', result.stdout)
                self.assertEqual(0, state['start_dispatches'])
                self.assertEqual(0, state['claims_remaining'])
                self.assertEqual(0, state['automatic_claims'])
                result, state = self.run_helper(args, cold_policy='automatic', consent_seconds=seconds)
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                self.assertEqual(0, state['start_dispatches'])

    def test_automatic_claim_survives_ready_task_and_process_loss(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1']
        result, state = self.run_helper(args, nav_alive=False, focus=7, cold_policy='automatic',
                cold_component='app.organicmaps.MwmActivity', replays=2, close_after_first=True)
        self.assertIn('AUTOSTART_ALREADY_CLAIMED', result.stdout)
        self.assertEqual(1, state['start_dispatches'])
        self.assertEqual(1, state['automatic_claims'])

    def test_refused_recovery_does_not_consume_dead_owner_admission(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity', '0', '141', '1131', '702', '0', '1']
        recovery = dict(nav_alive=False, focus=7, cold_policy='automatic', method='N2',
                        transition='bridge', bridge_available=True, previous_owner='2147483647 777 42',
                        cold_component='app.organicmaps.MwmActivity')
        result, state = self.run_helper(args, reject_once=True, **recovery)
        self.assertNotEqual(0, result.returncode)
        self.assertEqual(1, state['start_dispatches'])
        self.assertEqual(0, state['claims_remaining'])
        self.assertEqual(['recovered-123-456'], state['recoveries'])
        self.assertTrue(state['has_identity'])
        # A new eligible request can retry a confirmed parser refusal.
        result, state = self.run_helper(args, reject_once=True, replays=2, **recovery)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(2, state['start_dispatches'])
        self.assertEqual(5, state['mode'])
        self.assertEqual(['recovered-123-456', 'recovered-2147483647-777'], state['recoveries'])

    def test_recovery_distinguishes_live_process_from_reused_pid(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity', '0', '141', '1131', '702', '0', '1']
        pid = os.getpid()
        start = int(Path('/proc/self/stat').read_text().rsplit(') ', 1)[1].split()[19])
        for ticks in (start, start + 1):
            with self.subTest(same_lifetime=ticks == start):
                result, state = self.run_helper(args, nav_alive=False, focus=7, cold_policy='automatic',
                    previous_owner=f'{pid} {ticks} 42', cold_component='app.organicmaps.MwmActivity')
                if ticks == start:
                    self.assertIn('AUTOSTART_ALREADY_CLAIMED', result.stdout)
                    self.assertEqual(0, state['start_dispatches'])
                else:
                    self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                    self.assertEqual(1, state['start_dispatches'])

    def test_dead_owner_recovery_keeps_uncertain_and_accepted_claims(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity', '0', '141', '1131', '702', '0', '1']
        for uncertain in (True, False):
            with self.subTest(uncertain=uncertain):
                result, state = self.run_helper(args, nav_alive=False, focus=7, cold_policy='automatic',
                    previous_owner='2147483647 777 42', replays=2, exception_launch=uncertain,
                    cold_component='app.organicmaps.MwmActivity', close_after_first=True)
                self.assertIn('AUTOSTART_ALREADY_CLAIMED', result.stdout)
                self.assertEqual(1, state['start_dispatches'])
                self.assertEqual(['recovered-123-456', 'recovered-2147483647-777'], state['recoveries'])
                self.assertEqual(int(uncertain), state['claims_remaining'])

    def test_runtime_storage_upgrade_preserves_legacy_current_boot_claims(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1']
        for marker, policy, code in [('launch', 'manual', 'LAUNCH_PENDING'),
                                     ('launch', 'automatic', 'LAUNCH_PENDING'),
                                     ('auto-v1', 'automatic', 'AUTOSTART_ALREADY_CLAIMED')]:
            with self.subTest(marker=marker, policy=policy):
                result, state = self.run_helper(args, nav_alive=False, focus=7,
                                                cold_policy=policy, legacy_claim=marker)
                self.assertIn(code, result.stdout)
                self.assertEqual(0, state['start_dispatches'])

    def test_legacy_claim_never_prevents_warm_task_adoption(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1']
        for marker in ('launch', 'auto-v1'):
            result, state = self.run_helper(args, cold_policy='automatic', legacy_claim=marker)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertEqual(0, state['start_dispatches'])

    def test_uncertain_automatic_launch_is_never_replayed(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1']
        result, state = self.run_helper(args, nav_alive=False, focus=7, cold_policy='automatic',
                exception_launch=True, replays=2)
        self.assertEqual(1, state['start_dispatches'])
        self.assertEqual(1, state['automatic_claims'])

    def test_inconclusive_help_never_selects_an_activity_method(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1']
        result, state = self.run_helper(args, nav_alive=False, focus=7, cold_policy='automatic', help_exit=1, no_direct_options=True)
        self.assertIn('LAUNCH_CAPABILITY_UNCERTAIN', result.stdout)
        self.assertEqual(0, state['start_dispatches'])

    def test_missing_direct_options_uses_one_normal_n2_admission(self):
        args = ['present-native', '0', 'app.organicmaps.incar',
                'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1']
        result, state = self.run_helper(args, nav_alive=False, focus=7, cold_policy='automatic',
                no_direct_options=True, bridge_available=True, cold_component='app.organicmaps.MwmActivity')
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(1, state['start_dispatches'])
        launch = next(c for c in state['commands'] if c[0] == 'start')
        self.assertNotIn('--windowingMode', launch)
        self.assertEqual(5, state['mode'])

    def test_n2_cold_bootstraps_normally_once_before_compact(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, bridge_available=True, focus=7, method='N2', replays=2,
            empty_recents=True, process_only=True)
        self.assertIn('BOOTSTRAP_PENDING', result.stdout)
        self.assertEqual(1, state['start_dispatches'])
        launch = next(c for c in state['commands'] if c[0] == 'start')
        self.assertEqual('1', launch[launch.index('--windowingMode') + 1])

    def test_n2_fullscreen_cold_launches_once(self):
        result, state = self.run_helper(['fullscreen', '0', 'app.organicmaps.incar', '0',
            'app.organicmaps.incar/app.organicmaps.SplashActivity'],
            nav_alive=False, bridge_available=True, focus=7, method='N2')
        self.assertIn('code=FULLSCREEN', result.stdout)
        self.assertEqual(1, state['start_dispatches'])
        self.assertEqual([0,0,1280,720], state['bounds'])

    def test_n2_normal_task_converts_then_restores_same_home_before_map(self):
        result, state = self.run_helper(['present-native','0','app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity','0','141','1131','702','0','1'],
            nav_alive=False, focus=7, bridge_available=True, method='N2', transition='bridge',
            replays=2, reveal_after_first=True, reveal_focus=42)
        self.assertEqual(0, result.returncode, result.stdout)
        focuses = [c for c in state['commands'] if c[:2] == ['task','focus']]
        self.assertEqual([['task','focus','7'],['task','focus','42']], focuses)
        self.assertEqual(1, state['start_dispatches'])

    def test_n2_delayed_task_adopts_original_claim_without_relaunch(self):
        result, state = self.run_helper(['present-native','0','app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity','0','141','1131','702','0','1'],
            nav_alive=False, delayed_task=True, focus=7, bridge_available=True,
            method='N2', transition='bridge', replays=2, reveal_after_first=True, reveal_focus=42)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual([['task','focus','7'], ['task','focus','42']],
                         [c for c in state['commands'] if c[:2] == ['task','focus']])
        self.assertEqual(1, state['start_dispatches'])
        self.assertEqual(0, state['claims_remaining'])

    def test_n2_bootstrap_yields_to_unrelated_foreground(self):
        result, state = self.run_helper(['present-native','0','app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity','0','141','1131','702','42','1'],
            mode=1, bridge_available=True, method='N2', transition='bridge', focus=99)
        self.assertIn('FOREGROUND_CHANGED', result.stdout)
        self.assertEqual([], state['commands'])

    def test_broker_observed_map_uses_the_shared_shell_claim_completion(self):
        result, state = self.run_helper(['reconcile-claim', '0', 'app.organicmaps.incar', '42'], seed_claim=self.RUN2_CLAIM)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual(0, state['claims_remaining'])
        self.assertEqual([], state['commands'])

    # Run 2 (v3.4.1): accepted bootstrap task 9235 lost its Activities while Maps' process stayed
    # alive; Recents kept the empty task. Explicit Fullscreen alternated LAUNCH_PENDING and
    # AUTOSTART_DISABLED until the operator resumed the SAME task from Recents.
    RUN2_CLAIM = 'observed 16847 900 method=N2 transaction=2 uptime=124 task=42'
    FULLSCREEN = ['fullscreen', '0', 'app.organicmaps.incar', '0', 'app.organicmaps.incar/app.organicmaps.SplashActivity']

    def run2(self, **overrides):
        values = dict(nav_alive=False, process_only=True, empty_recents=True, retained_recent=42,
                      bridge_available=True, focus=7, method='N2')
        values.update(overrides)
        return self.run_helper(self.FULLSCREEN, **values)

    def test_run2_explicit_fullscreen_resumes_same_retained_task_under_its_claim(self):
        result, state = self.run2(seed_claim=self.RUN2_CLAIM)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertIn('code=FULLSCREEN', result.stdout)
        self.assertIn(' task=42 ', result.stdout)
        self.assertEqual(0, state['start_dispatches'], 'ordinary launcher intent would create a second task')
        self.assertEqual([['bridge', 'reacquire-recent', '0', 'app.organicmaps.incar', '42', '1']],
                         [c for c in state['commands'] if c[:2] == ['bridge', 'reacquire-recent']])
        self.assertEqual(0, state['claims_remaining'], 'observed map did not settle the original claim')

    def test_explicit_fullscreen_without_claim_takes_one_claim_for_reacquisition(self):
        result, state = self.run2()
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual(0, state['start_dispatches'])
        self.assertEqual(0, state['claims_remaining'])

    def test_reacquired_bootstrap_keeps_claim_until_map_is_observed(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, process_only=True, empty_recents=True, retained_recent=42,
            bridge_available=True, focus=7, method='N2', transition='bridge', seed_claim=self.RUN2_CLAIM,
            reacquired_component='app.organicmaps.SplashActivity')
        self.assertIn('BOOTSTRAP_PENDING', result.stdout)
        self.assertEqual(0, state['start_dispatches'])
        self.assertEqual(1, state['claims_remaining'])
        self.assertRegex(state['claim_states'][0], r'^observed .*method=N2 .*task=42$')

    def test_uncertain_or_unbound_claim_is_never_reacquired(self):
        for claim in ('uncertain 16847 900 method=N2 transaction=2 uptime=124 task=42',
                      'accepted 16847 900 method=N2 transaction=2 uptime=124 task=unknown',
                      'dispatching 16847 900 method=N2 transaction=2 uptime=124 task=42'):
            result, state = self.run2(seed_claim=claim)
            self.assertIn('LAUNCH_PENDING', result.stdout, claim)
            self.assertEqual(0, state['start_dispatches'], claim)
            self.assertFalse([c for c in state['commands'] if c[:2] == ['bridge', 'reacquire-recent']], claim)

    def test_claim_bound_to_another_task_is_not_reacquired(self):
        result, state = self.run2(seed_claim=self.RUN2_CLAIM.replace('task=42', 'task=41'))
        self.assertIn('LAUNCH_PENDING', result.stdout)
        self.assertFalse([c for c in state['commands'] if c[:2] == ['bridge', 'reacquire-recent']])

    def test_automatic_policy_never_resumes_from_recents(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, process_only=True, empty_recents=True, retained_recent=42,
            bridge_available=True, focus=7, method='N2', cold_policy='automatic', seed_claim=self.RUN2_CLAIM)
        self.assertNotEqual(0, result.returncode, result.stdout)
        self.assertFalse([c for c in state['commands'] if c[:1] == ['bridge'] and 'recent' in c[1]])
        self.assertEqual(0, state['start_dispatches'])

    def test_explicit_compact_retry_resumes_same_task_then_windows_it(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, process_only=True, empty_recents=True, retained_recent=42,
            bridge_available=True, focus=7, method='N2', transition='bridge', seed_claim=self.RUN2_CLAIM)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual(0, state['start_dispatches'])
        self.assertEqual(5, state['mode'])
        self.assertEqual(0, state['claims_remaining'])

    def test_framework_refusal_restores_the_original_claim_exactly(self):
        result, state = self.run2(seed_claim=self.RUN2_CLAIM, reacquire_refused=True)
        self.assertIn('REACQUIRE_REFUSED', result.stdout)
        self.assertEqual(0, state['start_dispatches'])
        self.assertEqual([self.RUN2_CLAIM], state['claim_states'])

    def test_manual_retained_refusal_cannot_fall_through_to_a_new_task(self):
        result, state = self.run2(reacquire_refused=True)
        self.assertEqual(0, state['start_dispatches'], result.stdout)
        self.assertIn('REACQUIRE_REFUSED', result.stdout)
        self.assertEqual(0, state['claims_remaining'])
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, process_only=True, empty_recents=True, retained_recent=42,
            bridge_available=True, focus=7, method='N2', transition='bridge',
            reacquire_refused=True, refusal='REFUSED FOREGROUND_NOT_VERIFIED')
        self.assertIn('FOREGROUND_CHANGED', result.stdout)
        self.assertEqual(0, state['start_dispatches'])
        self.assertEqual(0, state['claims_remaining'])

    def test_inconsistent_recents_never_authorize_a_cold_start(self):
        for reply, rc in (('FOUND 42 4 0 1 0,0,1280,720 unknown unknown', 0),
                          ('NONE', 1), ('UNKNOWN', 1), ('RECENT x', 0)):
            with self.subTest(reply=reply):
                result, state = self.run2(recent_reply=reply, recent_rc=rc)
                self.assertEqual(0, state['start_dispatches'], result.stdout)
                self.assertNotEqual(0, result.returncode)
                self.assertEqual(0, state['claims_remaining'])

    def test_claim_reconciliation_requires_stable_unique_renderer(self):
        for phase in ('reserved', 'dispatching', 'reacquiring', 'other', 'malformed', 'empty', 'competing'):
            claim = self.RUN2_CLAIM
            if phase == 'other': claim = claim.replace('task=42', 'task=41')
            elif phase == 'malformed': claim = 'observed method=N2 bad task=42'
            elif phase == 'empty': claim = True
            elif phase != 'competing': claim = claim.replace('observed', phase)
            with self.subTest(phase=phase):
                result, state = self.run_helper(['reconcile-claim', '0', 'app.organicmaps.incar', '42'],
                                                seed_claim=claim, second_maps=phase == 'competing')
                self.assertEqual(1, state['claims_remaining'], result.stdout)
                self.assertEqual([] if claim is True else [claim], state['claim_states'])
                self.assertEqual([], state['commands'])

    def test_vendor_probe_is_explicit_only(self):
        for action, pkg in [('status', 'app.organicmaps.incar'), ('reconcile-claim', 'app.organicmaps.incar'),
                            ('status', '?'), ('probe', 'app.organicmaps.incar')]:
            with self.subTest(action=action, pkg=pkg):
                result, state = self.run_helper([action, '0', pkg, '42'])
                self.assertEqual(8 if action == 'probe' else 0, state.get('prop_reads', 0))
                self.assertEqual(action == 'probe', 'forcepip=value' in result.stdout)

    def test_home_task_identity_survives_a_second_launcher_record(self):
        for focus in (7, 42):
            with self.subTest(focus=focus):
                result, state = self.run_helper(self.FULLSCREEN, focus=focus, second_home=True,
                    caller_home=7, bridge_available=True)
                self.assertEqual(0, result.returncode, result.stdout)
                self.assertEqual(42, state['focus'])
                self.assertEqual(0, state['start_dispatches'])
        for caller in (0, 8, 99, "x"):
            result, state = self.run_helper(self.FULLSCREEN, focus=7, second_home=True,
                caller_home=caller, bridge_available=True)
            self.assertNotEqual(0, result.returncode)
            self.assertEqual([], state['commands'])
        for component in ('com.cbkii.ts18launcher/.AppDrawerActivity', 'other.app/.Other'):
            result, state = self.run_helper(self.FULLSCREEN, focus=7, home_component=component,
                caller_home=7, bridge_available=True)
            self.assertNotEqual(0, result.returncode)
            self.assertEqual([], state['commands'])

    def test_n2_only_restores_the_caller_home_after_replacement(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            focus=7, nav_alive=False, second_home=True, caller_home=7, bridge_available=True,
            cold_component='app.organicmaps.MwmActivity', method='N2', transition='bridge')
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual(1, state['start_dispatches'])
        self.assertEqual(['7','42'], [c[2] for c in state['commands'] if c[:2]==['task','focus']])

    def test_fullscreen_requires_home_or_same_map_foreground_before_dispatch(self):
        dialog = 'com.android.permissioncontroller/.GrantPermissionsActivity'
        for overrides in (dict(focus=99), dict(focus=7, top_focus=99), dict(focus=7, focus_component=dialog),
                          dict(focus=42, focus_component=dialog)):
            for mode in (1, 5, 0):
                if mode == 0 and overrides['focus'] == 42:
                    continue
                with self.subTest(mode=mode, **overrides):
                    result, state = self.run_helper(self.FULLSCREEN, bridge_available=True,
                        mode=mode or 1, nav_alive=mode!=0, method='N2', **overrides)
                    self.assertEqual([], state['commands'], result.stdout)
                    self.assertEqual(0, state['start_dispatches'])
                    self.assertEqual(0, state['claims_remaining'])
                    self.assertRegex(result.stdout, 'FAIL code=(FOREGROUND_CHANGED|STARTUP_FOCUS_CHANGED)')

    def test_fullscreen_accepts_only_the_real_splash_for_the_entry_alias(self):
        for active, expected in (('SplashActivity', True), ('DownloadResourcesLegacyActivity', False)):
            with self.subTest(active=active):
                result, state = self.run_helper(self.FULLSCREEN, bridge_available=True, mode=1, focus=42,
                    nav_component='app.organicmaps.DownloadResourcesActivity',
                    focus_component='app.organicmaps.incar/app.organicmaps.' + active)
                self.assertEqual(expected, result.returncode == 0, result.stdout)
                self.assertEqual(0, state['start_dispatches'])
                if not expected:
                    self.assertEqual([], state['commands'])

    def test_already_focused_fullscreen_skips_redundant_focus(self):
        result, state = self.run_helper(self.FULLSCREEN, bridge_available=True,
            mode=1, focus=42, bounds=[0,0,1280,720])
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertNotIn(['task', 'focus', '42'], state['commands'])
        self.assertEqual(0, state['start_dispatches'])

    def test_fullscreen_clears_compact_override_bounds(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'], bridge_available=True)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual([0,0,1280,720], state['bounds'])

    def test_fullscreen_never_redelivers_after_an_uncertain_mode_change(self):
        for code, output in ((124, ''), (1, 'UNKNOWN RemoteException failed'),
                             (1, 'UNSUPPORTED MODE_METHOD'), (4, 'other'),
                             (0, 'NONE'), (0, 'FOUND 98 4 0 1 0,0,1280,720 other/.Map unknown')):
            with self.subTest(code=code, output=output):
                result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'],
                    bridge_available=True, lost_mode_reply=code, mode_output=output)
                self.assertEqual(1, state['mode'])
                self.assertEqual(0, state['start_dispatches'])
                self.assertEqual([['bridge', 'mode']], [c[:2] for c in state['commands']])
                self.assertIn('FAIL code=FULLSCREEN_MODE_UNCONFIRMED', result.stdout)

    def test_fullscreen_refusal_never_dispatches_an_activity(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'])
        self.assertEqual(0, state['start_dispatches'])
        self.assertIn('FAIL code=FULLSCREEN_MODE_UNCONFIRMED', result.stdout)

    def test_fullscreen_compatibility_requires_positive_pre_dispatch_evidence(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'],
            bridge_available=True, mode_method_absent=True)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual(1, state['start_dispatches'])
        self.assertIn('--task',state['commands'][0])
        self.assertIn('OK code=FULLSCREEN', result.stdout)

    def test_fullscreen_rejects_stale_input_after_task_and_window_expand(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'],
            bridge_available=True, input_frame='[0,0][1131,561]')
        self.assertEqual([0,0,1280,720], state['bounds'])
        self.assertIn('FAIL code=FULLSCREEN_INPUT_MISMATCH', result.stdout)
        self.assertNotIn('geometry=fullscreen', result.stdout)
        self.assertEqual(0, state['start_dispatches'])
        self.assertEqual(1, sum(c[:2] == ['bridge','mode'] for c in state['commands']))

    def test_fullscreen_waits_for_new_input_without_repeating_mode_or_launch(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'],
            bridge_available=True, input_frames=['[0,0][1131,561]', '[0,0][1280,720]'])
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertIn('OK code=FULLSCREEN', result.stdout)
        self.assertEqual([], state['input_frames'])
        self.assertEqual(0, state['start_dispatches'])
        self.assertEqual(1, sum(c[:2] == ['bridge','mode'] for c in state['commands']))

    def test_foreground_fullscreen_requires_one_complete_focused_input_record(self):
        for extra in (dict(missing_input=True), dict(unfocused_input=True),
                      dict(duplicate_input=True), dict(truncated_input=True),
                      dict(input_component='other.app/.Activity')):
            with self.subTest(extra=extra):
                result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'],
                    bridge_available=True, **extra)
                self.assertIn('FAIL code=FULLSCREEN_INPUT_UNCONFIRMED', result.stdout)
                self.assertEqual(0, state['start_dispatches'])

    def test_fullscreen_rejects_mode_only_success_with_compact_bounds(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'],
            bridge_available=True, retain_compact_bounds=True)
        self.assertIn('FAIL code=FULLSCREEN_GEOMETRY_UNCONFIRMED', result.stdout)

    def test_fullscreen_clear_bounds_refusal_is_not_suppressed(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42'],
            bridge_available=True, reject_clear_bounds=True)
        self.assertIn('FAIL code=FULLSCREEN_GEOMETRY_UNCONFIRMED', result.stdout)

    def test_n2_converts_same_task_without_activity_intent(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '42', '1'],
            mode=1, focus=7, bridge_available=True, method='N2', transition='bridge')
        self.assertIn('PRESENTED_NATIVE', result.stdout)
        self.assertEqual(0, state['start_dispatches'])
        self.assertTrue(any(c[:2] == ['bridge', 'mode'] for c in state['commands']))

    def test_bridge_refusal_does_not_switch_to_intent_method(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '42', '1'],
            mode=1, focus=7, transition='bridge')
        self.assertIn('TASK_MODE_METHOD_BLOCKED', result.stdout)
        self.assertEqual(0, state['start_dispatches'])

    def test_history_top_guards_compact_transition_above_renderer(self):
        for top, reason in [('app.organicmaps.incar/app.organicmaps.SettingsActivity', 'USER_ACTIVITY'),
                            ('com.android.permissioncontroller/.Grant', 'COMPONENT_MISMATCH'),
                            ('unreadable', 'COMPONENT_UNKNOWN')]:
            with self.subTest(top=top):
                result, state = self.run_helper(
                    ['present-native', '0', 'app.organicmaps.incar',
                     'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '42', '1'],
                    history_top=top, mode=1, focus=7, bridge_available=True)
                self.assertIn('code=' + reason, result.stdout)
                self.assertEqual([], state['commands'])

    def test_history_top_renderer_can_finish_fullscreen_above_bootstrap(self):
        result, state = self.run_helper(['fullscreen', '0', 'app.organicmaps.incar', '42'],
            nav_component='app.organicmaps.DownloadResourcesActivity',
            history_top='app.organicmaps.incar/app.organicmaps.MwmActivity', bridge_available=True)
        self.assertIn('code=FULLSCREEN ', result.stdout)
        self.assertEqual(0, state['start_dispatches'])

    def test_bootstrap_is_observed_without_focus_resize_or_redelivery(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_component='app.organicmaps.SplashActivity', focus=42)
        self.assertIn('code=BOOTSTRAP_PENDING', result.stdout)
        self.assertIn('task=42', result.stdout)
        self.assertEqual([], state['commands'])

    def test_process_without_task_can_launch_after_structured_absence(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, process_only=True, bridge_available=True, focus=7)
        self.assertIn('code=BOOTSTRAP_PENDING', result.stdout)
        self.assertEqual(1, len(state['commands']))
        self.assertEqual('start', state['commands'][0][0])
        self.assertNotIn('--task', state['commands'][0])

    def test_accepted_launch_with_delayed_task_is_not_dispatched_twice(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, delayed_task=True, bridge_available=True, focus=7, replays=2)
        self.assertIn('code=LAUNCH_PENDING', result.stdout)
        self.assertEqual(1, len(state['commands']))

    def test_delayed_task_appears_and_is_adopted_without_second_launch(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, delayed_task=True, bridge_available=True, focus=7,
            replays=2, reveal_after_first=True)
        self.assertIn('code=PRESENTED_NATIVE', result.stdout)
        self.assertIn('task=42', result.stdout)
        self.assertEqual(1, sum(c[0] == 'start' for c in state['commands']))

    def test_concurrent_acquisition_has_one_atomic_launch_claim(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, delayed_task=True, bridge_available=True, focus=7, parallel=True)
        self.assertIn('code=LAUNCH_PENDING', result.stdout)
        self.assertEqual(1, state['start_dispatches'])
        self.assertEqual(1, len(state['commands']))

    def test_dispatch_oracle_detects_duplicates_when_claim_is_disabled(self):
        _, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, delayed_task=True, bridge_available=True, focus=7,
            parallel=True, disable_claim=True)
        self.assertEqual(2, state['start_dispatches'])

    def test_old_same_boot_claim_does_not_expire(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, bridge_available=True, focus=7, seed_claim=True)
        self.assertIn('code=LAUNCH_PENDING', result.stdout)
        self.assertEqual([], state['commands'])

    def test_definite_launch_rejection_releases_claim_for_retry(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, bridge_available=True, focus=7, reject_launch=True, replays=2)
        self.assertIn('code=FREEFORM_LAUNCH_FAILED', result.stdout)
        self.assertEqual(2, len(state['commands']))

    def test_unclassified_dispatch_exception_preserves_claim(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, bridge_available=True, focus=7, exception_launch=True, replays=2)
        self.assertIn('code=LAUNCH_PENDING', result.stdout)
        self.assertEqual(1, len(state['commands']))

    def test_other_package_claim_clears_after_validated_activity(self):
        result, state = self.run_helper(
            ['present-native', '0', 'other.navigation',
             'other.navigation/app.organicmaps.MwmActivity', '0', '141', '1131', '702', '0', '1'],
            nav_package='other.navigation', nav_alive=False, bridge_available=True,
            cold_component='app.organicmaps.MwmActivity', focus=7, replays=2, close_after_first=True)
        self.assertIn('code=PRESENTED_NATIVE', result.stdout)
        self.assertEqual(2, sum(c[0] == 'start' and '--task' not in c for c in state['commands']))

    def test_fullscreen_delayed_cold_launch_blocks_following_native_replay(self):
        result, state = self.run_helper(
            ['fullscreen', '0', 'app.organicmaps.incar', '0',
             'app.organicmaps.incar/app.organicmaps.SplashActivity'],
            nav_alive=False, delayed_task=True, bridge_available=True, focus=7, replays=2)
        self.assertIn('code=LAUNCH_PENDING', result.stdout)
        self.assertEqual(1, len(state['commands']))
        self.assertEqual(1, state['claims_remaining'])

    def test_unknown_other_package_component_cannot_resolve_claim(self):
        result, state = self.run_helper(
            ['present-native', '0', 'other.navigation', 'other.navigation/.Main',
             '0', '141', '1131', '702', '0', '1'],
            nav_package='other.navigation', activities_miss=True, bridge_available=True,
            unknown_top=True, seed_claim=True, focus=7)
        self.assertIn('code=COMPONENT_UNKNOWN', result.stdout)
        self.assertEqual(1, state['claims_remaining'])
        self.assertEqual([], state['commands'])

    def test_unobserved_bridge_top_cannot_redeliver_fullscreen_activity(self):
        result, state = self.run_helper(
            ['fullscreen', '0', 'app.organicmaps.incar', '42',
             'app.organicmaps.incar/app.organicmaps.MwmActivity'],
            bridge_available=True, bridge_top_missing=True)
        self.assertIn('code=FULLSCREEN_POLICY_BLOCKED', result.stdout)
        self.assertEqual([], state['commands'])

    def test_proven_warm_fullscreen_does_not_depend_on_boot_metadata_cleanup(self):
        result, state = self.run_helper(
            ['fullscreen', '0', 'app.organicmaps.incar', '42',
             'app.organicmaps.incar/app.organicmaps.MwmActivity'],
            bridge_available=True, boot_unavailable=True)
        self.assertIn('code=FULLSCREEN', result.stdout)
        self.assertEqual(0, state['start_dispatches'])

    def test_cold_launch_requires_boot_metadata_before_dispatch(self):
        result, state = self.run_helper(
            ['present-native', '0', 'app.organicmaps.incar',
             'app.organicmaps.incar/app.organicmaps.SplashActivity', '0', '141', '1131', '702', '0', '1'],
            nav_alive=False, bridge_available=True, boot_unavailable=True, focus=7)
        self.assertIn('code=LAUNCH_MARKER_FAILED', result.stdout)
        self.assertEqual(0, state['start_dispatches'])

    def test_window_visibility_is_independent_of_valid_task_geometry(self):
        args = ['verify-native', '0', 'app.organicmaps.incar', '0', '141', '1131', '702', '42']
        result, state = self.run_helper(args)
        self.assertIn('visible=1 drawn=1', result.stdout)
        hidden, state = self.run_helper(args, window_hidden=True)
        self.assertIn('visible=unknown drawn=unknown', hidden.stdout)
        decoy, _ = self.run_helper(args, decoy_window=True)
        self.assertIn('visible=unknown drawn=unknown', decoy.stdout)
        self.assertEqual([], state['commands'])

    def test_read_only_verify_preserves_same_package_non_map_flow(self):
        result, state = self.run_helper(
            ['verify-native', '0', 'app.organicmaps.incar', '0', '141', '1131', '702', '42'],
            nav_component='app.organicmaps.settings.SettingsActivity')
        self.assertIn('code=VERIFIED_NATIVE', result.stdout)
        self.assertNotIn('code=BOOTSTRAP_PENDING', result.stdout)
        self.assertEqual([], state['commands'])

    def test_warm_park_validates_home_and_preserves_freeform_task(self):
        result, state = self.run_helper(
            ['park-windowed', '0', 'app.organicmaps.incar', '42', 'com.cbkii.ts18launcher', '7'])
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn('OK code=SUSPENDED user=0 task=42', result.stdout)
        self.assertIn('user=0', result.stdout)
        self.assertEqual(5, state['mode'])
        self.assertEqual(7, state['focus'])
        self.assertEqual([['task', 'focus', '7']], state['commands'])

    def test_invalid_home_fails_before_mutating_navigation(self):
        result, state = self.run_helper(
            ['park-windowed', '0', 'app.organicmaps.incar', '42', 'com.cbkii.ts18launcher', '7'],
            home_component='other.package/.Activity')
        self.assertIn('COMPONENT_MISMATCH', result.stdout)
        self.assertEqual([], state['commands'])

    def test_park_accepts_same_task_package_activity_transition(self):
        result, state = self.run_helper(
            ['park-windowed', '0', 'app.organicmaps.incar', '42', 'com.cbkii.ts18launcher', '7'],
            nav_component='app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity',
            transition_component_on_home_focus=True)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn('OK code=SUSPENDED user=0 task=42', result.stdout)
        self.assertEqual(7, state['focus'])
        self.assertEqual([['task', 'focus', '7']], state['commands'])

    def test_park_rejects_transition_outside_owned_package(self):
        result, state = self.run_helper(
            ['park-windowed', '0', 'app.organicmaps.incar', '42', 'com.cbkii.ts18launcher', '7'],
            nav_component='other.package/.Activity')
        self.assertIn('COMPONENT_MISMATCH', result.stdout)
        self.assertEqual([], state['commands'])

    def test_suspension_does_not_steal_focus_from_unrelated_app(self):
        result, state = self.run_helper(
            ['park-windowed', '0', 'app.organicmaps.incar', '42', 'com.cbkii.ts18launcher', '7'],
            focus=99)
        self.assertIn('FOREGROUND_CHANGED', result.stdout)
        self.assertEqual([], state['commands'])

    def test_warm_park_rejects_fullscreen_task_without_activity_transaction(self):
        result, state = self.run_helper(
            ['park-windowed', '0', 'app.organicmaps.incar', '42', 'com.cbkii.ts18launcher', '7'],
            mode=1, focus=7)
        self.assertIn('SUSPEND_MODE_MISMATCH', result.stdout)
        self.assertEqual([], state['commands'])

    def test_warm_park_rejects_unknown_bounds_without_activity_transaction(self):
        result, state = self.run_helper(
            ['park-windowed', '0', 'app.organicmaps.incar', '42', 'com.cbkii.ts18launcher', '7'],
            unknown_bounds=True)
        self.assertIn('BOUNDS_UNKNOWN', result.stdout)
        self.assertEqual([], state['commands'])

    def test_top_resumed_overrides_stale_per_stack_resumed_task(self):
        result, state = self.run_helper(
            ['park-windowed', '0', 'app.organicmaps.incar', '42', 'com.cbkii.ts18launcher', '7'],
            top_focus=99)
        self.assertIn('FOREGROUND_CHANGED', result.stdout)
        self.assertEqual([], state['commands'])

    def test_existing_fullscreen_task_enters_mode5_before_resize(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity', '0', '141', '1131', '702', '42', '1'], mode=1, focus=7)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual('start', state['commands'][0][0])
        self.assertEqual(1, sum(c[0] == 'start' for c in state['commands']))
        self.assertIn('task=42', result.stdout)
        self.assertIn('windowingMode=5', result.stdout)
        self.assertIn('launched=0', result.stdout)

    def test_post_focus_miss_or_resize_does_not_report_a_pre_dispatch_miss(self):
        for lost in ('lost_on_focus', 'resized_on_focus'):
            with self.subTest(lost=lost):
                result, state = self.run_helper(['resume-windowed', '0', 'app.organicmaps.incar',
                    '0', '141', '1131', '702', '42', 'com.cbkii.ts18launcher', '7'], focus=7,
                    bridge_available=True, **{lost: True})
                self.assertEqual([['task', 'focus', '42']], state['commands'])
                self.assertIn('FAIL code=ROOT_TRANSACTION_UNCERTAIN', result.stdout)
                self.assertEqual(0, state['start_dispatches'])

    def test_existing_freeform_task_is_focused_without_relaunch(self):
        result, state = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity', '0', '141', '1131', '702', '42', '1'], focus=7)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertFalse(any(c[0] == 'start' for c in state['commands']))
        self.assertEqual(42, state['focus'])

    def test_resize_failure_retains_actual_command_error(self):
        result, _ = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity', '0', '141', '1131', '702', '42', '1'], reject_resize=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn('RESIZE_FAILED', result.stdout)
        self.assertIn('IllegalArgumentException: resizeTask not allowed', result.stdout)

    def test_long_command_error_does_not_hide_protocol_from_java_reader(self):
        result, _ = self.run_helper(['present-native', '0', 'app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity', '0', '141', '1131', '702', '42', '1'],
            reject_resize=True, long_error=True)
        self.assertIn('FAIL code=RESIZE_FAILED', '\n'.join(result.stdout.splitlines()[:48]))

    def test_activities_miss_recovers_via_structured_atm(self):
        result, state = self.run_helper(['status','0','app.organicmaps.incar','42'], activities_miss=True, bridge_available=True)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertIn('task=42', result.stdout)
        self.assertEqual([], state['commands'])

    def test_same_parser_miss_with_live_task_stays_uncertain(self):
        result, state = self.run_helper(['status','0','app.organicmaps.incar','42'], activities_miss=True)
        self.assertIn('TASK_OBSERVATION_UNCERTAIN', result.stdout)
        self.assertEqual([], state['commands'])

    def test_only_confirmed_absence_returns_not_found(self):
        result, state = self.run_helper(['status','0','app.organicmaps.incar','42'], nav_alive=False)
        self.assertIn('TASK_NOT_FOUND', result.stdout)
        self.assertEqual([], state['commands'])

    def test_fullscreen_reacquires_warm_task_without_launcher_activity(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','0',
             'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity'], bridge_available=True)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual(1, state['mode'])
        self.assertEqual(42, state['focus'])
        self.assertFalse(any(c[0]=='start' for c in state['commands']))

    def test_departure_preserves_unrelated_foreground(self):
        result, state = self.run_helper(['background-fullscreen','0','app.organicmaps.incar','42',
             'com.cbkii.ts18launcher','7','0'], bridge_available=True, focus=99)
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual(1, state['mode'])
        self.assertEqual(99, state['focus'])
        self.assertEqual('0', state['commands'][0][-1])
        self.assertFalse(any(c[0]=='start' or c[:2]==['task','focus'] for c in state['commands']))

    def test_departure_rechecks_the_current_maps_activity(self):
        for top, expected in [('settings.SettingsActivity', 'USER_ACTIVITY'),
                              ('SplashActivity', 'BOOTSTRAP_PENDING')]:
            with self.subTest(top=top):
                result, state = self.run_helper(
                    ['background-fullscreen', '0', 'app.organicmaps.incar', '42',
                     'com.cbkii.ts18launcher', '7', '1'],
                    bridge_available=True, focus=99, nav_component='app.organicmaps.' + top)
                self.assertIn(expected, result.stdout)
                self.assertEqual([], state['commands'])

    def test_home_return_cancels_stale_departure(self):
        result, state = self.run_helper(['background-fullscreen','0','app.organicmaps.incar','42',
             'com.cbkii.ts18launcher','7','0'], bridge_available=True, focus=7)
        self.assertIn('FOREGROUND_CHANGED', result.stdout)
        self.assertEqual(5, state['mode'])
        self.assertEqual([], state['commands'])

    def test_native_focus_loss_is_not_home_departure(self):
        result, state = self.run_helper(['background-fullscreen','0','app.organicmaps.incar','42',
             'com.cbkii.ts18launcher','7','1'], bridge_available=True, focus=42)
        self.assertIn('FOREGROUND_CHANGED', result.stdout)
        self.assertEqual([], state['commands'])

    def test_unsupported_background_mode_has_no_focus_or_activity_fallback(self):
        result, state = self.run_helper(['background-fullscreen','0','app.organicmaps.incar','42',
             'com.cbkii.ts18launcher','7','0'], focus=99)
        self.assertIn('BACKGROUND_MODE_UNSUPPORTED', result.stdout)
        self.assertEqual([], state['commands'])

    def test_fullscreen_does_not_redeliver_over_foreign_permission_flow(self):
        result, state = self.run_helper(['fullscreen','0','app.organicmaps.incar','42',
             'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity'], bridge_available=True, foreign_top=True)
        self.assertIn('FULLSCREEN_POLICY_BLOCKED', result.stdout)
        self.assertEqual([], state['commands'])

    def test_transient_home_visibility_cannot_rewindow_foreground_fullscreen_maps(self):
        result, state = self.run_helper(['present-native','0','app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity','0','141','1131','702','42','1'], mode=1, focus=42)
        self.assertIn('FOREGROUND_CHANGED', result.stdout)
        self.assertEqual(1, state['mode'])
        self.assertEqual([], state['commands'])

    def test_present_refuses_foreground_theft_from_external_app(self):
        result, state = self.run_helper(['present-native','0','app.organicmaps.incar',
            'app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity','0','141','1131','702','42','1'], focus=99)
        self.assertIn('FOREGROUND_CHANGED', result.stdout)
        self.assertEqual([], state['commands'])
