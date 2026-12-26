#!/usr/bin/env bash
# API29 emulator only. Execute production dumpsys/IPC and MediaSession boundaries.
set -euo pipefail
apk=${1:?debug APK required}
test_apk=${2:?instrumentation APK required}
proof=${3:?proof directory required}
mkdir -p "$proof"
[[ $(adb shell getprop ro.kernel.qemu | tr -d '\r') == 1 ]]
[[ $(adb shell getprop ro.build.version.sdk | tr -d '\r') == 29 ]]
if ! adb shell pm path com.cbkii.ts18mediafixture | grep -q '^package:'; then
  echo 'BLOCKED: install the media-fixture debug APK before this API29 probe.' >&2
  exit 2
fi
adb root
adb wait-for-device
[[ $(adb shell id -u | tr -d '\r') == 0 ]]
adb install -r "$apk"
adb install -r "$test_apk"
adb shell input keyevent KEYCODE_WAKEUP
adb shell input keyevent 82
adb shell am start -W -n com.cbkii.ts18launcher/.LauncherActivity > "$proof/start.txt"

installed=$(adb shell pm path com.cbkii.ts18launcher | tr -d '\r' | sed -n 's/^package://p')
[[ $installed =~ ^/[A-Za-z0-9_./=+-]+$ ]]
observe() {
  local action=$1 uptime deadline
  uptime=$(adb shell cat /proc/uptime | tr -d '\r')
  uptime=${uptime%%.*}
  [[ $uptime =~ ^[0-9]+$ ]]
  deadline=$((uptime * 1000 + 5000))
  printf 'EPOCH\t1\nREQUEST\t1\t%s\t1\t%s\t0\n' "$deadline" "$action" |
    adb shell "CLASSPATH=$installed /system/bin/app_process /system/bin com.cbkii.ts18launcher.NavTaskBridge serve"
}

# This runs the real production child executable, drainer, reflection and IPC.
# No substitution of ProcessBuilder, dump text or Android/Binder methods.
observe observe | tee "$proof/home-probe.txt"
grep -Eq 'TS18_RESULT 1 OK code=FOREGROUND user=0 task=[1-9][0-9]* component=com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity' "$proof/home-probe.txt"
# The cold-consent root method must reach the actual API29 PM boundary and fail
# closed because no signed Maps peer is installed in this isolated emulator.
observe compact-consent | tee "$proof/absent-peer.txt"
grep -Fq 'TS18_RESULT 1 FAIL code=CONSENT_PEER_UNAVAILABLE' "$proof/absent-peer.txt"

adb shell am instrument -w \
  com.cbkii.ts18launcher.test/com.cbkii.ts18launcher.MediaSessionApi29Instrumentation |
  tee "$proof/media-framework.txt"
grep -Fq 'PASS API29 MediaSession/controller' "$proof/media-framework.txt"
adb shell am instrument -w -e m2_browser 1 \
  com.cbkii.ts18launcher.test/com.cbkii.ts18launcher.MediaSessionApi29Instrumentation |
  tee "$proof/m2-browser-ipc.txt"
grep -Fq 'PASS API29 M2 browser starter' "$proof/m2-browser-ipc.txt"
grep -Fq 'PREPARE loads without Play' "$proof/m2-browser-ipc.txt"
grep -Fq 'retry after death' "$proof/m2-browser-ipc.txt"
adb shell am instrument -w -e m2_media3 1 \
  com.cbkii.ts18launcher.test/com.cbkii.ts18launcher.MediaSessionApi29Instrumentation | \
  tee "$proof/m2-media3-legacy-ipc.txt"
grep -Fq 'PASS API29 real Media3-only service legacy browser' "$proof/m2-media3-legacy-ipc.txt"
overlay_state=$(adb shell appops get com.cbkii.ts18launcher SYSTEM_ALERT_WINDOW | tr -d '\r')
if [[ $overlay_state == 'No operations.'* ]]; then
  previous_overlay=default
elif [[ $overlay_state =~ SYSTEM_ALERT_WINDOW:[[:space:]](allow|ignore|deny|default|foreground) ]]; then
  previous_overlay=${BASH_REMATCH[1]}
else
  echo 'BLOCKED: cannot establish prior overlay app-op.' >&2
  exit 2
fi
restore_emulator_state() {
  local result=$?
  trap - EXIT
  if [[ -n ${previous_home:-} ]]; then
    adb shell cmd package set-home-activity --user 0 "$previous_home" || result=1
    adb shell pm default-state --user 0 "$alias_component" || result=1
    [[ $(resolve_home) == "$previous_home" ]] || result=1
  fi
  if ! adb shell appops set com.cbkii.ts18launcher SYSTEM_ALERT_WINDOW "$previous_overlay"; then
    echo 'Failed to restore prior overlay app-op.' >&2
    result=1
  fi
  exit "$result"
}
previous_home=''
trap restore_emulator_state EXIT
adb shell appops set com.cbkii.ts18launcher SYSTEM_ALERT_WINDOW allow
adb shell am instrument -w -e readiness_overlay 1 \
  com.cbkii.ts18launcher.test/com.cbkii.ts18launcher.MediaSessionApi29Instrumentation | \
  tee "$proof/readiness-overlay.txt"
if ! adb pull /sdcard/Android/data/com.cbkii.ts18launcher/files/readiness-overlay "$proof/readiness-overlay"; then
  echo 'Overlay probe did not export its evidence directory.' >&2
  exit 1
fi
grep -Fq 'PASS API29 opaque draw before cross-UID splash' "$proof/readiness-overlay.txt"
adb shell am start -W -a android.settings.SETTINGS > "$proof/settings-start.txt"
observe observe | tee "$proof/foreign-probe.txt"
grep -Eq 'TS18_RESULT 1 OK code=FOREGROUND .*component=com.android.settings/' "$proof/foreign-probe.txt"
# Generated, non-distributable fixture: no app code and a fresh CI-only signer.
# The root reader exercises real API29 PM/process/Os/XML boundaries. The ordinary
# launcher must reject its untrusted signer, despite its correct package/capability.
sdk=${ANDROID_SDK_ROOT:?Android SDK required}
build_tools="$sdk/build-tools/36.0.0"
"$build_tools/aapt2" link --manifest tests/fixtures/cold-maps-peer/AndroidManifest.xml \
  -I "$sdk/platforms/android-29/android.jar" --version-code 1 --version-name ci-fixture \
  -o "$proof/cold-peer-unsigned.apk"
keytool -genkeypair -noprompt -alias fixture -keyalg RSA -keysize 2048 -validity 1 \
  -keystore "$proof/fixture.jks" -storepass ci-fixture-only -keypass ci-fixture-only \
  -dname 'CN=Non-distributable cold peer fixture' > /dev/null 2>&1
"$build_tools/apksigner" sign --ks "$proof/fixture.jks" --ks-key-alias fixture \
  --ks-pass pass:ci-fixture-only --key-pass pass:ci-fixture-only \
  --out "$proof/cold-peer.apk" "$proof/cold-peer-unsigned.apk"
adb install "$proof/cold-peer.apk"
observe compact-consent | tee "$proof/unset-consent.txt"
grep -Fq 'OK code=COMPACT_CONSENT_ENABLED user=0 package=app.organicmaps.incar' "$proof/unset-consent.txt"
peer_uid=$(adb shell cmd package list packages -U app.organicmaps.incar | tr -d '\r' | sed -n 's/^package:app.organicmaps.incar uid:\([0-9]*\)$/\1/p')
[[ $peer_uid =~ ^[0-9]+$ && $peer_uid -ge 10000 ]]
prefs=/data/user/0/app.organicmaps.incar/shared_prefs
adb shell "mkdir -p $prefs; chown $peer_uid:$peer_uid $prefs; chmod 700 $prefs"
printf '<map><boolean name="InCarCompactStartup" value="false"/></map>\n' |
  adb shell "cat > $prefs/OrganicMapsPrefs.xml; chown $peer_uid:$peer_uid $prefs/OrganicMapsPrefs.xml; chmod 600 $prefs/OrganicMapsPrefs.xml"
observe compact-consent | tee "$proof/off-consent.txt"
grep -Fq 'OK code=COMPACT_CONSENT_DISABLED user=0 package=app.organicmaps.incar' "$proof/off-consent.txt"
adb shell "cp $prefs/OrganicMapsPrefs.xml $prefs/OrganicMapsPrefs.xml.bak"
observe compact-consent | tee "$proof/backup-consent.txt"
grep -Fq 'FAIL code=CONSENT_FILE_UNSTABLE' "$proof/backup-consent.txt"
adb shell "rm $prefs/OrganicMapsPrefs.xml.bak"
adb shell am start -W -n app.organicmaps.incar/android.app.Activity > "$proof/live-peer-start.txt"
observe compact-consent | tee "$proof/live-consent.txt"
grep -Fq 'FAIL code=CONSENT_PEER_RUNNING' "$proof/live-consent.txt"
adb shell am instrument -w -e cold_consent 1 \
  com.cbkii.ts18launcher.test/com.cbkii.ts18launcher.MediaSessionApi29Instrumentation |
  tee "$proof/untrusted-peer.txt"
grep -Fq 'PASS untrusted cold-consent peer rejected' "$proof/untrusted-peer.txt"
# Ephemeral fixture signing material and APKs are never uploaded as evidence.
rm "$proof/fixture.jks" "$proof/cold-peer-unsigned.apk" "$proof/cold-peer.apk"
# F01: only real input dispatch is driver input. AOSP 10 ActivityStarter sets userLeaving for
# every launch without FLAG_ACTIVITY_NO_USER_ACTION, and Activity.performUserLeaving() then
# calls onUserInteraction() on HOME. Neither launch kind may record home.first_input in one
# launcher process; a real key press must.
launcher_pid() { adb shell pidof com.cbkii.ts18launcher | tr -d '\r'; }
first_input() {
  adb shell logcat -d --pid="$1" -s 'TS18Startup:I' | tr -d '\r' |
    awk '/phase=process.start / {started=1} /phase=home.first_input / {count++}
         END {if (started) print count+0; else print "missing-process-trace"}'
}
assert_launcher_focus() {
  local focus
  for _ in $(seq 1 20); do
    focus=$(adb shell dumpsys window displays | tr -d '\r' | awk '/mCurrentFocus=/ && !found++ {print}')
    if [[ $focus == *'com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity}'* ]]; then
      echo "$focus" >> "$proof/input-boundary.txt"
      return 0
    fi
    sleep 0.1
  done
  echo "F01: launcher input focus unavailable: $focus" >&2
  return 1
}
# Establish a returning-user process for F01. On a clean AVD the delayed first-run
# offer can take focus between the last dumpsys and F1. Let the actual app record
# its offer in a separate process. Never inject a dismissal or edit preferences.
setup_offered() {
  adb shell run-as com.cbkii.ts18launcher cat shared_prefs/setup.xml 2>/dev/null |
    grep -F 'name="offered_v1" value="true"' >/dev/null
}
adb shell am force-stop app.organicmaps.incar
if ! setup_offered; then
  adb shell am force-stop com.cbkii.ts18launcher
  adb shell am start -W -n com.cbkii.ts18launcher/.LauncherActivity > "$proof/first-run.txt"
  for _ in $(seq 1 40); do
    setup_offered && break
    sleep 0.2
  done
  setup_offered || { echo 'F01: first-run offer never persisted on the disposable AVD.' >&2; exit 1; }
fi
# Stopping the foreground setup task brings launcher3 forward. Its draw can
# satisfy the next am -W before our process even exists. Park in Settings
# first and prove the requested window has focus before sampling its PID.
adb shell am start -W -a android.settings.SETTINGS -f 0x10040000 > "$proof/before-input.txt"
adb shell am force-stop com.cbkii.ts18launcher
adb shell am start -W -n com.cbkii.ts18launcher/.LauncherActivity > "$proof/input-boundary.txt"
assert_launcher_focus
input_pid=$(launcher_pid)
[[ $input_pid =~ ^[0-9]+$ ]]
# Both user-leaving paths must run in that same process.
{
  adb shell am start -W -f 0x10040000 -a android.settings.SETTINGS
  adb shell am start -W -n com.cbkii.ts18launcher/.LauncherActivity
  adb shell am start -W -a android.settings.SETTINGS
  adb shell am start -W -n com.cbkii.ts18launcher/.LauncherActivity
} >> "$proof/input-boundary.txt"
assert_launcher_focus
[[ $(launcher_pid) == "$input_pid" ]] || { echo 'F01: launcher process changed; input proof is void.' >&2; exit 1; }
if [[ $(first_input "$input_pid") != 0 ]]; then
  echo 'F01: an Activity launch was recorded as driver input.' >&2; exit 1
fi
# A directional key can be consumed by ViewRootImpl when leaving touch mode.
# F1 is a non-navigation key and reaches the focused Activity without activating a control.
adb shell input keyevent KEYCODE_F1
for _ in $(seq 1 25); do
  [[ $(first_input "$input_pid") == 1 ]] && break
  sleep 0.2
done
if [[ $(first_input "$input_pid") != 1 || $(launcher_pid) != "$input_pid" ]]; then
  adb shell logcat -d --pid="$input_pid" -s 'TS18Startup:I' | tail -40 >&2
  adb shell dumpsys window displays | grep 'mCurrentFocus=' >&2 || true
  echo 'F01: a real key press was not recorded as driver input.' >&2; exit 1
fi
adb shell logcat -d --pid="$input_pid" -s 'TS18Startup:I' 'TS18Media:I' >> "$proof/input-boundary.txt"
printf 'PASS API29 user-leaving launches are not input; key dispatch is\n' | tee -a "$proof/input-boundary.txt"
# Only the disposable Validate AVD may exercise the HOME role. The TS18's selected
# alias and the ordinary app entry share a singleTask target. A successful start
# receipt alone did not prove the dashboard survived delivery of its own intent.
if [[ ${GITHUB_ACTIONS:-} == true && ${ANDROID_AVD_HOME:-} == "${RUNNER_TEMP:?}/startup-avd" ]]; then
  resolve_home() {
    adb shell cmd package resolve-activity --brief --user 0 -a android.intent.action.MAIN \
      -c android.intent.category.HOME | tr -d '\r' | tail -1
  }
  original=$(resolve_home)
  [[ $original == */* && $original != android/* ]]
  alias_component=com.cbkii.ts18launcher/.HomeAlias
  previous_home=$original
  adb shell am start -W -a android.settings.SETTINGS > "$proof/home-reentry.txt"
  adb shell am force-stop com.cbkii.ts18launcher
  adb shell pm enable --user 0 "$alias_component"
  adb shell cmd package set-home-activity --user 0 "$alias_component"
  [[ $(resolve_home) == "$alias_component" ]]
  adb shell am start -W -f 0x10000000 -a android.intent.action.MAIN -c android.intent.category.LAUNCHER \
    -n com.cbkii.ts18launcher/.LauncherActivity >> "$proof/home-reentry.txt"
  assert_launcher_focus
  entry_pid=$(launcher_pid)
  [[ $entry_pid =~ ^[0-9]+$ ]]
  observe observe | tee "$proof/direct-entry.txt"
  grep -Eq 'OK code=FOREGROUND .*component=com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity' "$proof/direct-entry.txt"
  adb shell am start -W -f 0x10000000 -a android.intent.action.MAIN -c android.intent.category.LAUNCHER \
    -n "$alias_component" >> "$proof/home-reentry.txt"
  observe observe | tee "$proof/alias-entry.txt"
  grep -Eq 'OK code=FOREGROUND .*component=com.cbkii.ts18launcher/com.cbkii.ts18launcher.(LauncherActivity|HomeAlias)' "$proof/alias-entry.txt"
  entry_task=$(grep -Eo 'task=[1-9][0-9]*' "$proof/direct-entry.txt")
  [[ $(grep -Eo 'task=[1-9][0-9]*' "$proof/alias-entry.txt") == "$entry_task" ]]
  [[ $(launcher_pid) == "$entry_pid" && $(resolve_home) == "$alias_component" ]]
  adb shell logcat -d --pid="$entry_pid" -s 'TS18Startup:I' >> "$proof/home-reentry.txt"
  grep -Fq 'phase=home.first_draw ' "$proof/home-reentry.txt"
  echo 'PASS API29 default HOME survives cold app entry and warm alias delivery'
fi
adb shell logcat -d -v brief -s 'TS18Nav:*' > "$proof/probe-log.txt"
printf 'PASS real API29 broker/dumpsys/HOME/foreign ownership/cold consent/untrusted peer/MediaSession IPC/M2 browser IPC/input boundary\n'
