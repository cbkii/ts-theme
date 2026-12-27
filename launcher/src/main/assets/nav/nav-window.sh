#!/system/bin/sh
# Deterministic TS18 HOME native-navigation task controller.
# Root-only, bounded, fail-closed and read-only with respect to Topway state.

PATH=/system/bin:/system/xbin:/vendor/bin
export PATH
unset LD_PRELOAD LD_LIBRARY_PATH
umask 077

ROOT_DIR=${TS18_STATE_DIR:?launcher private runtime directory required}
SNAPSHOT="$ROOT_DIR/.activity.$$"
START_HELP="$ROOT_DIR/.am-help.$$"
LAUNCH_OUTPUT="$ROOT_DIR/.am-start.$$"
RECENTS="$ROOT_DIR/.recents.$$"
STACKS="$ROOT_DIR/.stacks.$$"
WINDOWS="$ROOT_DIR/.windows.$$"
FOCUS_AFTER="$ROOT_DIR/.focus-after.$$"
WINDOW_OWNERS="$ROOT_DIR/.window-owners.$$"
read -r start_uptime _ < /proc/uptime
DEADLINE=$(( ${start_uptime%%.*} + 10 ))
case "${TS18_DEADLINE_S:-}" in
  ''|*[!0-9]*) ;;
  *) [ "$TS18_DEADLINE_S" -lt "$DEADLINE" ] && DEADLINE=$TS18_DEADLINE_S ;;
esac
METHOD=${TS18_METHOD:-N2}
TRANSITION=${TS18_TRANSITION:-bridge}
case "$METHOD" in N0|N1|N2) ;; *) METHOD=N1 ;; esac
case "$TRANSITION" in bridge|intent) ;; *) TRANSITION=bridge ;; esac
COLD_POLICY=${TS18_COLD_POLICY:-manual}
case "$COLD_POLICY" in manual|automatic|deny) ;; *) COLD_POLICY=deny ;; esac
PHASE=admission
VISIBLE=unknown
DRAWN=unknown
IDENTITY_SOURCE=unknown
GEOMETRY=unknown
trap 'rm -f "$SNAPSHOT" "$START_HELP" "$LAUNCH_OUTPUT" "$RECENTS" "$STACKS" "$WINDOWS" "$FOCUS_AFTER" "$WINDOW_OWNERS"' EXIT HUP INT TERM

TASK_SNAPSHOT_AWK='
function digits_after_hash(line, value) {
  value=line
  sub(/^.*#/, "", value)
  sub(/[^0-9].*$/, "", value)
  return value
}
function mode_of(line, value) {
  value=line
  if (value ~ /(mWindowingMode|windowingMode)[[:space:]]*=[[:space:]]*[0-9]+/) {
    sub(/^.*(mWindowingMode|windowingMode)[[:space:]]*=[[:space:]]*/, "", value)
    sub(/[^0-9].*$/, "", value)
    return value
  }
  if (line ~ /mode=freeform([[:space:]]|$)/) return "5"
  if (line ~ /mode=fullscreen([[:space:]]|$)/) return "1"
  if (line ~ /mode=pinned([[:space:]]|$)/) return "2"
  return ""
}
function bounds_of(line, value) {
  value=line
  sub(/^.*mBounds=Rect\(/, "", value)
  sub(/\).*$/, "", value)
  gsub(/, /, ",", value)
  gsub(/ - /, ",", value)
  return value
}
function normalize_component(value, slash, owner, class_name) {
  slash=index(value, "/")
  if (slash < 2) return value
  owner=substr(value, 1, slash - 1)
  class_name=substr(value, slash + 1)
  if (substr(class_name, 1, 1) == ".") return owner "/" owner class_name
  return value
}
function activity_record_component(line, value) {
  value=line
  sub(/^.*ActivityRecord\{[^[:space:]]*[[:space:]]+u[0-9][0-9]*[[:space:]]+/, "", value)
  sub(/[[:space:]}].*$/, "", value)
  if (index(value, "/") < 2) return ""
  return normalize_component(value)
}
function finish() {
  if (!matched) return
  # Empty task records in Recents are history, not an occupied Activity task.
  if (!hist0) { matched=0; hist0=0; return }
  count++
  if (count == 1) {
    out_task=task
    out_stack=task_stack
    out_display=task_display
    out_mode=task_mode
    out_bounds=task_bounds
    out_component=task_component
    out_pip=task_pip
  }
  matched=0
  hist0=0
}
/^[[:space:]]*Display #[0-9]+/ {
  finish()
  current_display=digits_after_hash($0)
  current_stack=""
  current_mode=""
  current_stack_bounds="unknown"
  in_task=0
  next
}
/^[[:space:]]*(Stack|RootTask) #[0-9]+/ {
  finish()
  current_stack=digits_after_hash($0)
  current_mode=mode_of($0)
  current_stack_bounds="unknown"
  in_task=0
  next
}
!in_task && /mBounds=Rect\(/ {
  current_stack_bounds=bounds_of($0)
  next
}
/^[[:space:]]*Task id #[0-9]+/ {
  finish()
  task=digits_after_hash($0)
  pending_bounds="unknown"
  in_task=1
  hist0=0
  next
}
in_task && !matched && /mBounds=Rect\(/ {
  pending_bounds=bounds_of($0)
  next
}
in_task && !matched && /^[[:space:]]*\* TaskRecord\{/ && (index($0, " A=" pkg " ") || index($0, " A=" pkg "}")) && index($0, " U=" target_user " ") {
  record_task=digits_after_hash($0)
  if (record_task == "" || (hint != "0" && record_task != hint)) next
  task=record_task
  matched=1
  hist0=0
  task_stack=current_stack
  task_display=current_display
  task_mode=current_mode
  task_bounds=(pending_bounds != "unknown" ? pending_bounds : current_stack_bounds)
  task_component="unknown"
  highest_history=-1
  task_pip="unknown"
  line=$0
  if (line ~ /StackId=[0-9]+/) {
    sub(/^.*StackId=/, "", line)
    sub(/[^0-9].*$/, "", line)
    task_stack=line
  }
  explicit_mode=mode_of($0)
  if (explicit_mode != "") task_mode=explicit_mode
  next
}
# Android Q prints mActivities from the highest index down to the base.
# Still require #0 for a complete task. Never borrow a lower Activity when
# the top is unreadable or belongs to an in-task permission flow.
matched && /^[[:space:]]*\*?[[:space:]]*Hist #[0-9]+:/ {
  history=$0
  sub(/^[^#]*#/, "", history)
  sub(/:.*/, "", history)
  history+=0
  if (history == 0) hist0=1
  if (history > highest_history) {
    highest_history=history
    component=activity_record_component($0)
    task_component=(component != "" ? component : "unknown")
  }
  next
}
matched && highest_history >= 0 && history == highest_history && /mActivityComponent=/ && task_component == "unknown" {
  line=$0
  sub(/^.*mActivityComponent=/, "", line)
  sub(/[[:space:]].*$/, "", line)
  task_component=normalize_component(line)
  next
}
matched && /(mSupportsPictureInPicture|supportsPictureInPicture)=/ {
  if ($0 ~ /(mSupportsPictureInPicture|supportsPictureInPicture)=true/) task_pip="1"
  else if ($0 ~ /(mSupportsPictureInPicture|supportsPictureInPicture)=false/) task_pip="0"
  next
}
END {
  finish()
  if (count == 0) {
    print "NONE"
    exit
  }
  if (count > 1 && hint == "0") {
    print "AMBIGUOUS " count
    exit
  }
  if (out_stack == "") out_stack="unknown"
  if (out_display == "") out_display="unknown"
  if (out_mode == "") out_mode="unknown"
  if (out_bounds == "") out_bounds="unknown"
  print "FOUND " out_task " " out_stack " " out_display " " out_mode " " out_bounds " " out_component " " out_pip
}'

FOREGROUND_TASK_AWK='
function task_from_record(line, value) {
  value=line
  if (index(value, "ActivityRecord{") < 1 || index(value, " t") < 1) return ""
  sub(/^.* t/, "", value)
  sub(/[^0-9].*$/, "", value)
  return value
}
/mResumedActivity: ActivityRecord\{|topResumedActivity=ActivityRecord\{|^[[:space:]]*ResumedActivity:[[:space:]]*ActivityRecord\{/ {
  task=task_from_record($0)
  if (task != "") {
    if ($0 ~ /topResumedActivity=/) top=task
    else if ($0 ~ /^[[:space:]]*ResumedActivity:/) global=task
    else if (fallback == "") fallback=task
  }
}
END {
  if (top != "") print top
  else if (global != "") print global
  else if (fallback != "") print fallback
}'

PKG=unknown
ANDROID_USER=unknown
TASK_ID=unknown
STACK_ID=unknown
DISPLAY_ID=unknown
WINDOWING_MODE=unknown
TASK_BOUNDS=unknown
TASK_COMPONENT=unknown
SUPPORTS_PIP=unknown
LAUNCHED=0
TRANSACTION=0
HELP_EXIT=not-run
HELP_WINDOWING_MODE=0
HELP_DISPLAY=0
LAUNCH_EXIT=not-run

# Per-producer timeout plus one monotonic operation budget. Reconciliation starts a
# new bounded observation, never blindly replays a previously accepted cold launch.
check_deadline() {
  read -r current_uptime _ < /proc/uptime
  [ "${current_uptime%%.*}" -lt "$DEADLINE" ] || fail PHASE_TIMEOUT
}
bounded() {
  check_deadline
  remaining_seconds=$((DEADLINE - ${current_uptime%%.*}))
  producer_seconds=2
  [ "$remaining_seconds" -le "$producer_seconds" ] && producer_seconds=$remaining_seconds
  /system/bin/toybox timeout -k 1 "$producer_seconds" "$@"
}

log_event() {
  if command -v log >/dev/null 2>&1; then
    log -t TS18Nav "$*" 2>/dev/null || true
  fi
}

valid_package() {
  case "$1" in
    ''|*[!A-Za-z0-9._]*) return 1 ;;
    *.*) return 0 ;;
    *) return 1 ;;
  esac
}

valid_component() {
  owner="${1%%/*}"
  class_name="${1#*/}"
  [ "$owner" != "$1" ] || return 1
  valid_package "$owner" || return 1
  case "$class_name" in
    ''|*[!A-Za-z0-9_.$]*) return 1 ;;
    *) return 0 ;;
  esac
}

valid_uint() {
  case "$1" in
    ''|*[!0-9]*) return 1 ;;
    *) return 0 ;;
  esac
}

validate_bounds() {
  left="$1"
  top="$2"
  right="$3"
  bottom="$4"
  valid_uint "$left" && valid_uint "$top" && valid_uint "$right" && valid_uint "$bottom" || return 1
  [ "$right" -gt "$left" ] && [ "$bottom" -gt "$top" ] || return 1
  [ "$right" -le 10000 ] && [ "$bottom" -le 10000 ]
}

sanitize_value() {
  printf '%s' "$1" | tr -d '\r\n\t ' | cut -c1-160
}

read_file_value() {
  path="$1"
  if [ -r "$path" ]; then
    sanitize_value "$(cat "$path" 2>/dev/null)"
  else
    printf unreadable
  fi
}

vendor_state_fields() {
  printf 'forcepip=%s runtime_forcepip=%s forcepip_x=%s forcepip_y=%s forcepip_w=%s forcepip_h=%s df_desktop=%s df_theme_window=%s customPipApp=%s naviName=%s' \
    "$(sanitize_value "$(getprop persist.tw.forcepip 2>/dev/null)")" \
    "$(sanitize_value "$(getprop sys.tw.forcepip 2>/dev/null)")" \
    "$(sanitize_value "$(getprop sys.tw.forcepip.x 2>/dev/null)")" \
    "$(sanitize_value "$(getprop sys.tw.forcepip.y 2>/dev/null)")" \
    "$(sanitize_value "$(getprop sys.tw.forcepip.w 2>/dev/null)")" \
    "$(sanitize_value "$(getprop sys.tw.forcepip.h 2>/dev/null)")" \
    "$(sanitize_value "$(getprop sys.df.desktop 2>/dev/null)")" \
    "$(sanitize_value "$(getprop sys.df.variety.theme.window 2>/dev/null)")" \
    "$(read_file_value /data/tw/custom_pip_app_name)" \
    "$(read_file_value /data/tw/navi_name)"
}

emit_protocol() {
  outcome="$1"
  code="$2"
  printf '%s code=%s user=%s task=%s stack=%s package=%s component=%s display=%s windowingMode=%s bounds=%s supportsPip=%s launched=%s transaction=%s helpExit=%s helpWindowingMode=%s helpDisplay=%s launchExit=%s phase=%s visible=%s drawn=%s observation=%s ' \
    "$outcome" "$code" "$ANDROID_USER" "$TASK_ID" "$STACK_ID" "$PKG" "$TASK_COMPONENT" "$DISPLAY_ID" \
    "$WINDOWING_MODE" "$TASK_BOUNDS" "$SUPPORTS_PIP" "$LAUNCHED" "$TRANSACTION" \
    "$HELP_EXIT" "$HELP_WINDOWING_MODE" "$HELP_DISPLAY" "$LAUNCH_EXIT" "$PHASE" "$VISIBLE" "$DRAWN" "$IDENTITY_SOURCE"
  # Vendor properties and files are diagnostic only. Collect them on probe.
  printf 'method=%s transition=%s geometry=%s overrideBounds=unknown\n' "$METHOD" "$TRANSITION" "$GEOMETRY"
}

fail() {
  code="$1"
  shift
  if [ -s "$LAUNCH_OUTPUT" ]; then
    printf 'command_output_begin\n'
    # Leave room for the final protocol within the Java reader's 48-line cap.
    head -c 4096 "$LAUNCH_OUTPUT" | head -n 20
    printf '\ncommand_output_end\n'
    log_event "command failure code=$code output=$(head -c 1024 "$LAUNCH_OUTPUT" | tr '\n' ' ')"
  fi
  log_event "FAIL $code $*"
  emit_protocol FAIL "$code"
  exit 1
}

capture_activity() {
  bounded dumpsys activity activities >"$SNAPSHOT" 2>/dev/null || return 1
  [ -s "$SNAPSHOT" ]
}

parse_task_snapshot() {
  pkg="$1"
  hint="$2"
  awk -v pkg="$pkg" -v hint="$hint" -v target_user="$ANDROID_USER" "$TASK_SNAPSHOT_AWK" "$SNAPSHOT"
}

parse_foreground_task_snapshot() {
  awk "$FOREGROUND_TASK_AWK" "$SNAPSHOT"
}

# Independent structured API surface, loaded from the active launcher APK. No transaction IDs.
run_bridge() {
  check_deadline
  bridge_action="$1"
  shift
  command -v app_process >/dev/null 2>&1 || return 3
  bridge_apk="$(bounded pm path --user "$ANDROID_USER" com.cbkii.ts18launcher 2>/dev/null | head -n 1)"
  bridge_apk="${bridge_apk#package:}"
  [ -r "$bridge_apk" ] || return 3
  CLASSPATH="$bridge_apk" bounded app_process /system/bin \
    com.cbkii.ts18launcher.NavTaskBridge "$bridge_action" "$ANDROID_USER" "$@"
}

# A rich dump miss is never task death by itself. Contrary package evidence on any surface
# conservatively prevents a cold launch; unavailable/malformed producers remain UNKNOWN.
corroborate_absence() {
  absence_pkg="$1"
  bounded dumpsys activity recents >"$RECENTS" 2>&1 || return 3
  grep -q 'ACTIVITY MANAGER RECENT TASKS' "$RECENTS" || return 3
  # A detached sz=0 task has no Activity. Retain all other matching/unknown records.
  awk -v pkg="$absence_pkg" '
    /TaskRecord\{/ { empty=($0 ~ /StackId=-1 sz=0[} ]/) }
    index($0, pkg) && !empty {live=1}
    END {exit live ? 0 : 1}
  ' "$RECENTS" && return 3
  bounded am stack list >"$STACKS" 2>&1 || return 3
  grep -q 'Stack id=' "$STACKS" || return 3
  grep -F "$absence_pkg" "$STACKS" >/dev/null && return 3
  # A process may own a service without any Activity task. A complete structured
  # ATM query plus clean Recents/stack misses proves task absence even then.
  # When ATM is unavailable, retain the conservative no-process fallback.
  [ "$bridge_rc" = 0 ] && [ "$bridge_record" = NONE ] && return 1
  command -v pidof >/dev/null 2>&1 || return 3
  pidof "$absence_pkg" >/dev/null 2>&1
  process_rc=$?
  [ "$process_rc" = 1 ] || return 3
  return 1
}

parse_task_record() {
  record="$1"
  kind=""; value1=""; value2=""; value3=""; value4=""; value5=""; value6=""; value7=""
  read -r kind value1 value2 value3 value4 value5 value6 value7 <<EOF_RECORD
$record
EOF_RECORD
  case "$kind" in
    NONE) return 1 ;;
    AMBIGUOUS) TASK_COUNT="${value1:-unknown}"; return 2 ;;
    FOUND)
      TASK_ID="$value1"; STACK_ID="${value2:-unknown}"; DISPLAY_ID="${value3:-unknown}"
      WINDOWING_MODE="${value4:-unknown}"; TASK_BOUNDS="${value5:-unknown}"
      TASK_COMPONENT="${value6:-unknown}"; SUPPORTS_PIP="${value7:-unknown}"
      valid_uint "$TASK_ID" || return 3
      return 0 ;;
    *) return 3 ;;
  esac
}

read_task_once() {
  observed_pkg="$1"
  observed_hint="$2"
  if capture_activity; then
    record="$(parse_task_snapshot "$observed_pkg" "$observed_hint")"
    parse_task_record "$record"
    observed_rc=$?
    case "$observed_rc" in 0|2) IDENTITY_SOURCE=activity; return "$observed_rc" ;; esac
  fi
  # Preserve bounded parser-miss context locally for the next collector.
  if [ -s "$SNAPSHOT" ]; then
    : # The bounded diagnostic collector owns exports; retain no private dump copies here.
  fi
  bridge_record="$(run_bridge status "$observed_pkg" "$observed_hint" 2>/dev/null)"
  bridge_rc=$?
  if [ "$bridge_rc" = 0 ]; then
    parse_task_record "$bridge_record"
    observed_rc=$?
    [ "$observed_rc" = 0 ] && { IDENTITY_SOURCE=ATM; log_event "task resolver recovered package=$observed_pkg task=$TASK_ID via=ATM"; return 0; }
    [ "$observed_rc" = 2 ] && return 2
  fi
  case "$bridge_record" in *TASK_AMBIGUOUS*) return 2 ;; esac
  if [ "$bridge_rc" = 0 ] && [ "$bridge_record" = NONE ] && [ "$observed_hint" -gt 0 ]; then
    # NONE for one stale ID does not prove package-wide absence.
    bridge_record="$(run_bridge status "$observed_pkg" 0 2>/dev/null)"
    bridge_rc=$?
    case "$bridge_record" in FOUND\ *|*TASK_AMBIGUOUS*) return 3 ;; esac
  fi
  corroborate_absence "$observed_pkg"
}

read_task() {
  pkg="$1"
  hint="$2"
  tries="${3:-1}"
  n=0
  rc=1
  while [ "$n" -lt "$tries" ]; do
    check_deadline
    read_task_once "$pkg" "$hint"
    rc=$?
    case "$rc" in
      0|2) return "$rc" ;;
    esac
    n=$((n + 1))
    if [ "$n" -lt "$tries" ]; then sleep 0.1; fi
  done
  return "$rc"
}

validate_observed_component() {
  case "$TASK_COMPONENT" in
    unknown|'') return 0 ;;
    "${1:-$PKG}"/*) return 0 ;;
    *) fail COMPONENT_MISMATCH ;;
  esac
}

require_task() {
  pkg="$1"
  hint="$2"
  tries="${3:-1}"
  read_task "$pkg" "$hint" "$tries"
  rc=$?
  case "$rc" in
    0) ;;
    1) fail TASK_NOT_FOUND ;;
    2) fail TASK_AMBIGUOUS "count=${TASK_COUNT:-unknown}" ;;
    *) fail TASK_OBSERVATION_UNCERTAIN ;;
  esac
  validate_observed_component "$pkg"
}

wait_state() {
  pkg="$1"
  task="$2"
  mode="$3"
  expected_bounds="$4"
  tries=0
  while [ "$tries" -lt 30 ]; do
    check_deadline
    if read_task_once "$pkg" "$task"; then
      validate_observed_component "$pkg"
      if [ "$DISPLAY_ID" = 0 ] && [ "$WINDOWING_MODE" = "$mode" ]; then
        if [ "$expected_bounds" = any ] || [ "$TASK_BOUNDS" = "$expected_bounds" ]; then
          return 0
        fi
      fi
    fi
    tries=$((tries + 1))
    sleep 0.1
  done
  return 1
}

wait_foreground_task() {
  expected_task="$1"
  tries=0
  while [ "$tries" -lt 30 ]; do
    check_deadline
    capture_activity || return 1
    focused_task="$(parse_foreground_task_snapshot)"
    if [ "$focused_task" = "$expected_task" ]; then
      return 0
    fi
    tries=$((tries + 1))
    sleep 0.1
  done
  return 1
}

require_foreground_task() {
  expected_task="$1"
  code="$2"
  wait_foreground_task "$expected_task" || fail "$code"
}

require_handoff_foreground() {
  # Never restore HOME over an unrelated app selected during a transaction.
  capture_activity || fail TASK_STATE_UNREADABLE
  foreground_task="$(parse_foreground_task_snapshot)"
  [ "$foreground_task" = "$1" ] || [ "$foreground_task" = "$2" ] || fail FOREGROUND_CHANGED
}

require_home_presentation() {
  allowed_navigation="$1"
  capture_activity || fail TASK_OBSERVATION_UNCERTAIN
  # A replaced launcher may have a stale HOME record. Use the initiating
  # Activity's ID and verify its live top. Never pick the most recent task.
  home_hint=0
  if [ -n "${TS18_HOME_TASK+x}" ]; then
    home_hint="$TS18_HOME_TASK"
    if ! valid_uint "$home_hint" || [ "$home_hint" -le 0 ]; then fail FOREGROUND_CHANGED; fi
  fi
  home_identity="$(parse_task_snapshot com.cbkii.ts18launcher "$home_hint")"
  read -r home_kind home_identity_task _ home_display home_mode _ home_top _ <<EOF_HOME
$home_identity
EOF_HOME
  if [ "$home_kind" != FOUND ] || [ "$home_display" != 0 ] || [ "$home_mode" != 1 ]; then fail FOREGROUND_CHANGED; fi
  case "$home_top" in
    com.cbkii.ts18launcher/com.cbkii.ts18launcher.HomeAlias|com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity) ;;
    *) fail FOREGROUND_CHANGED ;;
  esac
  presentation_foreground="$(parse_foreground_task_snapshot)"
  [ "$presentation_foreground" = "$home_identity_task" ] && return 0
  [ "$allowed_navigation" -gt 0 ] && [ "$presentation_foreground" = "$allowed_navigation" ] && return 0
  fail FOREGROUND_CHANGED
}

verify_state() {
  expected_mode="$1"
  expected_bounds="$2"
  [ "$DISPLAY_ID" = 0 ] || fail DISPLAY_MISMATCH
  case "$WINDOWING_MODE" in 1|5) ;; *) fail TASK_OBSERVATION_UNCERTAIN ;; esac
  [ "$WINDOWING_MODE" = "$expected_mode" ] || fail WINDOWING_MODE_MISMATCH
  if [ "$expected_bounds" != any ]; then
    [ "$TASK_BOUNDS" != unknown ] || fail TASK_OBSERVATION_UNCERTAIN
    [ "$TASK_BOUNDS" = "$expected_bounds" ] || fail BOUNDS_MISMATCH
  fi
}

native_launch_supported() {
  bounded am help >"$START_HELP" 2>&1
  HELP_EXIT=$?
  HELP_WINDOWING_MODE=0
  HELP_DISPLAY=0
  if grep -q -- '--windowingMode' "$START_HELP"; then HELP_WINDOWING_MODE=1; fi
  if grep -q -- '--display' "$START_HELP"; then HELP_DISPLAY=1; fi
  [ "$HELP_WINDOWING_MODE" = 1 ] && [ "$HELP_DISPLAY" = 1 ]
}

launch_freeform_once() {
  component="$1"
  valid_component "$component" || fail BAD_COMPONENT
  case "$component" in
    "$PKG"/*) ;;
    *) fail COMPONENT_PACKAGE_MISMATCH ;;
  esac
  PHASE=launch
  # Unsupported direct launch options are a pre-admission refusal: compare N2 once,
  # using ordinary Activity admission followed by the existing same-task bridge.
  direct_options=1
  if ! native_launch_supported; then
    [ "$HELP_EXIT" = 0 ] || fail LAUNCH_CAPABILITY_UNCERTAIN
    METHOD=N2
    TRANSITION=bridge
    direct_options=0
  fi
  claim_cold_launch
  journal_launch dispatching
  cold_mode=5
  [ "$METHOD" != N2 ] || cold_mode=1
  # Only automatic acquisition is a no-user-action Activity admission. Manual
  # dashboard/fullscreen requests retain the original explicit-user flags.
  cold_flags=0x10000000
  [ "$COLD_POLICY" != automatic ] || cold_flags=0x10040000
  if [ "$direct_options" = 1 ]; then
    check_automatic_dispatch
    bounded am start --user "$ANDROID_USER" --display 0 --windowingMode "$cold_mode" \
      -a android.intent.action.MAIN -c android.intent.category.LAUNCHER \
      -f "$cold_flags" -n "$component" >"$LAUNCH_OUTPUT" 2>&1
    LAUNCH_EXIT=$?
    if grep -q -i -E 'Unknown option.*(--windowingMode|--display)' "$LAUNCH_OUTPUT"; then
      # Framework parser refusal proves the first command did not admit an Activity.
      METHOD=N2
      TRANSITION=bridge
      direct_options=0
      journal_launch dispatching
    fi
  fi
  if [ "$direct_options" = 0 ]; then
    check_automatic_dispatch
    bounded am start --user "$ANDROID_USER" \
      -a android.intent.action.MAIN -c android.intent.category.LAUNCHER \
      -f "$cold_flags" -n "$component" >"$LAUNCH_OUTPUT" 2>&1
    LAUNCH_EXIT=$?
  fi
  check_cold_launch_result FREEFORM_LAUNCH_FAILED FREEFORM_LAUNCH_UNSUPPORTED
  LAUNCHED=1
  PHASE=bootstrap
  log_event "cold launch transaction=$TRANSACTION package=$PKG component=$component display=0 mode=$cold_mode"
}

launch_claim_path() {
  current_boot=$(cat /proc/sys/kernel/random/boot_id) || return 1
  case "$current_boot" in ''|*[!a-f0-9-]*) return 1 ;; esac
  launch_marker="$ROOT_DIR/launch-$ANDROID_USER-$PKG-$current_boot"
}

automatic_receipt_current() {
  [ "$COLD_POLICY" = automatic ] || return 0
  case "${TS18_CONSENT_UNTIL_MS:-}" in ''|*[!0-9]*) return 1;; esac
  read -r consent_uptime _ < /proc/uptime || return 1
  case "$consent_uptime" in *.[0-9][0-9]) ;; *) return 1;; esac
  consent_cs=${consent_uptime%.*}${consent_uptime#*.}
  # Avoid octal shell arithmetic for e.g. 0.08 seconds.
  while [ "${consent_cs#0}" != "$consent_cs" ]; do consent_cs=${consent_cs#0}; done
  consent_cs=${consent_cs:-0}
  # /proc/uptime truncates to centiseconds. Use the upper bound of that interval.
  [ "$((consent_cs * 10 + 9))" -lt "$TS18_CONSENT_UNTIL_MS" ]
}

check_automatic_dispatch() {
  if ! automatic_receipt_current; then
    clear_launch_claim
    clear_automatic_refusal
    fail AUTOSTART_DISABLED_OR_UNAVAILABLE "consent_expired_before_dispatch"
  fi
}

# Any earlier accepted or uncertain launch also guards Recents reacquisition.
check_legacy_claim() {
  legacy_launch="/data/adb/ts18-launcher/launch-$ANDROID_USER-$PKG-$current_boot"
  if [ -e "$legacy_launch" ] || [ -L "$legacy_launch" ]; then fail LAUNCH_PENDING; fi
}

claim_cold_launch() {
  automatic_receipt_current || fail AUTOSTART_DISABLED_OR_UNAVAILABLE "consent_expired_before_claim"
  [ "$COLD_POLICY" != deny ] || fail AUTOSTART_DISABLED_OR_UNAVAILABLE
  launch_claim_path || fail LAUNCH_MARKER_FAILED
  check_legacy_claim
  automatic_marker="$ROOT_DIR/auto-v1-$ANDROID_USER-$PKG-$current_boot"
  automatic_recovery=""
  if [ "$COLD_POLICY" = automatic ]; then
    legacy_auto="/data/adb/ts18-launcher/auto-v1-$ANDROID_USER-$PKG-$current_boot"
    if [ -e "$legacy_auto" ] || [ -L "$legacy_auto" ]; then fail AUTOSTART_ALREADY_CLAIMED; fi
    require_startup_window_focus com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity
    # Accepted/uncertain startup never repeats. A previously verified MwmActivity owner
    # may recover only after its exact PID/start-time lifetime has ended AND the caller
    # has already proved complete task absence. Closing a task in a live process is not
    # sufficient. Each dead lifetime has one atomic recovery admission.
    if ! mkdir "$automatic_marker" 2>/dev/null; then
      [ -f "$automatic_marker/ready-owner" ] || fail AUTOSTART_ALREADY_CLAIMED
      read -r ready_pid ready_ticks ready_task < "$automatic_marker/ready-owner"
      if ! valid_uint "$ready_pid" || ! valid_uint "$ready_ticks" || ! valid_uint "$ready_task"; then fail AUTOSTART_ALREADY_CLAIMED; fi
      if [ "$ready_pid" -le 0 ] || [ "$ready_task" -le 0 ]; then fail AUTOSTART_ALREADY_CLAIMED; fi
      live_ticks=$(awk '{sub(/^.*\) /, ""); print $20}' "/proc/$ready_pid/stat" 2>/dev/null)
      if [ -d "/proc/$ready_pid" ]; then
        valid_uint "$live_ticks" || fail AUTOSTART_ALREADY_CLAIMED
        [ "$live_ticks" != "$ready_ticks" ] || fail AUTOSTART_ALREADY_CLAIMED
      fi
      automatic_recovery="$automatic_marker/recovered-$ready_pid-$ready_ticks"
      mkdir "$automatic_recovery" 2>/dev/null || fail AUTOSTART_ALREADY_CLAIMED
    else
      printf 'version=1 boot=%s user=%s package=%s generation=1\n' "$current_boot" "$ANDROID_USER" "$PKG" > "$automatic_marker/identity" || {
        clear_automatic_refusal
        fail LAUNCH_JOURNAL_FAILED
      }
    fi
  fi
  # Atomic across every cold-launch path and helper process. Time alone cannot
  # resolve an accepted/uncertain dispatch, including an explicit fullscreen one.
  mkdir "$launch_marker" 2>/dev/null || fail LAUNCH_PENDING
  journal_launch reserved
}

journal_launch() {
  owner_ticks=$(awk '{sub(/^.*\) /, ""); print $20}' /proc/$$/stat) || fail LAUNCH_JOURNAL_FAILED
  printf '%s %s %s method=%s transaction=%s uptime=%s task=%s\n' "$1" "$$" "$owner_ticks" "$METHOD" "$TRANSACTION" "$start_uptime" "$TASK_ID" \
    > "$launch_marker/state.$$" || fail LAUNCH_JOURNAL_FAILED
  mv "$launch_marker/state.$$" "$launch_marker/state" || fail LAUNCH_JOURNAL_FAILED
  log_event "launch-journal phase=$1 method=$METHOD transaction=$TRANSACTION owner=$$"
}

clear_launch_claim() {
  rm -f "$launch_marker/state" "$launch_marker/state.$$"
  rmdir "$launch_marker" 2>/dev/null || true
}

clear_automatic_refusal() {
  [ "$COLD_POLICY" = automatic ] || return 0
  # A proven pre-dispatch refusal owns only its current reservation. Preserve
  # the boot identity, ready owner and all previously spent recovery attempts.
  if [ -n "$automatic_recovery" ]; then
    rmdir "$automatic_recovery" 2>/dev/null || true
    return 0
  fi
  rm -f "$automatic_marker/identity"
  rmdir "$automatic_marker" 2>/dev/null || true
}

check_cold_launch_result() {
  failure_code="$1"
  unsupported_code="$2"
  if grep -q -i -E 'Unknown option.*(--windowingMode|--display)' "$LAUNCH_OUTPUT"; then
    clear_launch_claim
    clear_automatic_refusal
    fail "$unsupported_code"
  fi
  if [ "$LAUNCH_EXIT" -ne 0 ] || grep -Eq '^(Error:|Error type|Exception|Security exception:)' "$LAUNCH_OUTPUT"; then
    # Timeout/signal or an unclassified exception can occur after acceptance.
    # Retain that claim. Only an explicit pre-dispatch rejection may retry;
    # a nonzero producer exit alone does not prove server-side cancellation.
    if grep -Eq '^(Error type|Error: Activity not started|Error: [Uu]nable to resolve Intent|Security exception:|Permission Denial:)' "$LAUNCH_OUTPUT"; then
      clear_launch_claim
      clear_automatic_refusal
      fail "$failure_code"
    fi
    journal_launch uncertain
    fail "$failure_code"
  fi
  journal_launch accepted
}

# Match the whole current-boot journal, including a single complete record. Never
# treat a substring, a damaged write or a reservation as evidence of dispatch.
settled_claim() {
  [ -f "$launch_marker/state" ] && [ ! -L "$launch_marker/state" ] || return 1
  awk '
    NR == 1 && NF == 7 && $1 ~ /^(accepted|uncertain|observed)$/ &&
      $2 ~ /^[1-9][0-9]*$/ && $3 ~ /^[0-9]+$/ && $4 ~ /^method=N[12]$/ &&
      $5 ~ /^transaction=[0-9]+$/ && $6 ~ /^uptime=[0-9]+([.][0-9]+)?$/ &&
      $7 ~ /^task=(unknown|[1-9][0-9]*)$/ {record=$0}
    END {if (NR!=1 || record=="") exit 1; print record}' "$launch_marker/state"
}

# A hinted lookup can hide a competing task. Reuse the full snapshot and
# require exactly the same active renderer on the default display.
claim_task_unique() {
  if [ "$IDENTITY_SOURCE" = activity ]; then
    claim_task=$(parse_task_snapshot "$PKG" 0) || return 1
  else
    claim_task=$(run_bridge status "$PKG" 0 2>/dev/null) || return 1
  fi
  read -r claim_kind claim_id claim_stack claim_display _ _ claim_top _ <<EOF_CLAIM
$claim_task
EOF_CLAIM
  [ "$claim_kind" = FOUND ] && [ "$claim_id" = "$TASK_ID" ] && [ "$claim_display" = 0 ] &&
    [ "$claim_stack" = "$STACK_ID" ] && [ "$claim_top" = "$TASK_COMPONENT" ]
}

# Explicit-user recovery of the exact task Recents retains after its Activities finished
# (Android 10 Back, or an app finish, while the process may stay alive). Resuming that task ID
# cannot create a second Maps task; an ordinary LAUNCHER intent would. One atomic claim still
# covers the start. An accepted/observed claim bound to the same task is that launch's own
# continuation; reserved, dispatching, uncertain or unbound claims stay protected
# (LAUNCH_PENDING via the ordinary path). Automatic/passive policy never reaches this.
# Manual requests may fall through to an ordinary start only after a definite NONE.
reacquire_retained_task() {
  [ "$COLD_POLICY" = manual ] || return 1
  launch_claim_path || fail LAUNCH_MARKER_FAILED
  check_legacy_claim
  retained_hint=0
  retained_state=""
  if [ -d "$launch_marker" ]; then
    retained_state=$(settled_claim) || fail LAUNCH_PENDING
    case "$retained_state" in accepted\ *|observed\ *) ;; *) return 1 ;; esac
    retained_hint=${retained_state##*task=}
    valid_uint "$retained_hint" || return 1
    [ "$retained_hint" -gt 0 ] || return 1
  fi
  recent_record=$(run_bridge recent-task "$PKG" "$retained_hint" 2>/dev/null) || fail TASK_OBSERVATION_UNCERTAIN
  case "$recent_record" in
    NONE) return 1 ;;
    RECENT\ *) ;;
    *) fail TASK_OBSERVATION_UNCERTAIN ;;
  esac
  recent_task=${recent_record#RECENT }
  valid_uint "$recent_task" || fail TASK_OBSERVATION_UNCERTAIN
  [ "$recent_task" -gt 0 ] || fail TASK_OBSERVATION_UNCERTAIN
  [ "$retained_hint" = 0 ] || [ "$recent_task" = "$retained_hint" ] || fail TASK_REPLACED
  [ -n "$retained_state" ] || claim_cold_launch
  PHASE=reacquire
  TASK_ID="$recent_task"
  journal_launch reacquiring
  reacquired=$(run_bridge reacquire-recent "$PKG" "$recent_task" "$1" 2>/dev/null)
  case "$?:$reacquired" in
    0:FOUND\ *) ;;
    5:REFUSED\ *)
      case "$reacquired" in
        "REFUSED FOREGROUND_NOT_VERIFIED"|"REFUSED SecurityException"|"REFUSED IllegalArgumentException") ;;
        "REFUSED start=-"*) valid_uint "${reacquired#REFUSED start=-}" || { journal_launch uncertain; fail REACQUIRE_UNCONFIRMED; } ;;
        *) journal_launch uncertain; fail REACQUIRE_UNCONFIRMED ;;
      esac
      # Restore only the earlier claim. Do not fall through to a second launch.
      if [ -n "$retained_state" ]; then
        printf '%s\n' "$retained_state" > "$launch_marker/state.$$" || fail LAUNCH_JOURNAL_FAILED
        mv "$launch_marker/state.$$" "$launch_marker/state" || fail LAUNCH_JOURNAL_FAILED
      else
        clear_launch_claim
        clear_automatic_refusal
      fi
      log_event "retained task reacquire refused package=$PKG task=$recent_task detail=$reacquired"
      [ "$reacquired" != "REFUSED FOREGROUND_NOT_VERIFIED" ] || fail FOREGROUND_CHANGED
      fail REACQUIRE_REFUSED ;;
    *) journal_launch uncertain; fail REACQUIRE_UNCONFIRMED "task=$recent_task" ;;
  esac
  parse_task_record "$reacquired" || { journal_launch uncertain; fail TASK_OBSERVATION_UNCERTAIN; }
  [ "$TASK_ID" = "$recent_task" ] || { journal_launch uncertain; fail TASK_REPLACED "expectedTask=$recent_task"; }
  LAUNCHED=1
  journal_launch accepted
  log_event "reacquired retained task=$TASK_ID package=$PKG transaction=$TRANSACTION mode=$1"
  return 0
}

resolve_launch_claim_if_ready() {
  [ "$DISPLAY_ID" = 0 ] || return 0
  [ "$TASK_COMPONENT" != unknown ] || return 0
  case "$TASK_COMPONENT" in "$PKG"/*) ;; *) return 0 ;; esac
  case "$PKG:$TASK_COMPONENT" in
    app.organicmaps.incar:app.organicmaps.incar/app.organicmaps.MwmActivity) ;;
    app.organicmaps.incar:*) return 0 ;;
  esac
  # Cleanup is optional on a proven warm task; metadata refusal must not
  # invalidate an already verified fullscreen/windowed transition.
  launch_claim_path || return 0
  [ -d "$launch_marker" ] || return 0
  claim=$(settled_claim) || return 1
  case "${claim##*task=}" in "$TASK_ID"|unknown) ;; *) return 1 ;; esac
  claim_task_unique || return 1
  ready_marker="$ROOT_DIR/auto-v1-$ANDROID_USER-$PKG-$current_boot"
  if [ "$PKG" = app.organicmaps.incar ] && [ -d "$ready_marker" ] && command -v pidof >/dev/null 2>&1; then
    ready_source=$(pidof "$PKG" 2>/dev/null)
    if valid_uint "$ready_source" && [ "$ready_source" -gt 0 ]; then
      ready_command=$(tr '\000' '\n' < "/proc/$ready_source/cmdline" 2>/dev/null | head -n 1)
      if [ "$ready_command" = "$PKG" ]; then
        ready_start=$(awk '{sub(/^.*\) /, ""); print $20}' "/proc/$ready_source/stat" 2>/dev/null)
        if valid_uint "$ready_start"; then
          printf '%s %s %s\n' "$ready_source" "$ready_start" "$TASK_ID" > "$ready_marker/ready-owner.$$" \
            && mv "$ready_marker/ready-owner.$$" "$ready_marker/ready-owner"
        fi
      fi
    fi
  fi
  [ "$(settled_claim)" = "$claim" ] || return 1
  clear_launch_claim
}

require_map_activity() {
  [ "$DISPLAY_ID" = 0 ] || fail DISPLAY_MISMATCH
  [ "$TASK_COMPONENT" != unknown ] || fail COMPONENT_UNKNOWN
  case "$PKG:$TASK_COMPONENT" in
    app.organicmaps.incar:app.organicmaps.incar/app.organicmaps.MwmActivity) ;;
    app.organicmaps.incar:app.organicmaps.incar/app.organicmaps.SplashActivity|\
    app.organicmaps.incar:app.organicmaps.incar/app.organicmaps.DownloadResources*) PHASE=bootstrap; fail BOOTSTRAP_PENDING ;;
    # Any other Organic Maps screen (settings, downloader, bookmarks, ...) is the driver
    # using a healthy task: report it distinctly so it is never repaired or latched.
    app.organicmaps.incar:*) PHASE=user-activity; fail USER_ACTIVITY ;;
  esac
}

require_bootstrap_ready() {
  require_map_activity
  # Every supported package resolves its accepted-launch claim on validated task
  # identity; Organic Maps must additionally have advanced past bootstrap.
  if ! resolve_launch_claim_if_ready && [ "$action" = reconcile-claim ]; then fail LAUNCH_PENDING; fi
}

observe_window() {
  VISIBLE=unknown; DRAWN=unknown
  bounded dumpsys window windows > "$WINDOWS" 2>/dev/null || return 0
  window_record=$(awk -v component="$TASK_COMPONENT" -v user="$ANDROID_USER" -v stack="$STACK_ID" '
    function finish() {
      if (matched && valid_stack && display && surface == 1 && onscreen == 1 && visible == 1) {
        positive++; if (drawn == 1) drawn_positive++
      }
    }
    /^[[:space:]]*Window #[0-9]+ Window\{/ {
      finish(); matched=(index($0, " u" user " ") && index($0, component "}"));
      valid_stack=0; display=0; surface=0; onscreen=0; visible=0; drawn=0
    }
    matched && /mDisplayId=0([[:space:]]|$)/ {display=1}
    matched && $0 ~ ("stackId=" stack "([[:space:]]|$)") {valid_stack=1}
    matched && /mHasSurface=true/ {surface=1}
    matched && /isOnScreen=true/ {onscreen=1}
    matched && /isVisible=true/ {visible=1}
    matched && /Surface: shown=true|mDrawState=HAS_DRAWN/ {drawn=1}
    END {finish(); if (positive == 1) print "1 " (drawn_positive == 1 ? "1" : "unknown"); else print "unknown unknown"}
  ' "$WINDOWS")
  read -r VISIBLE DRAWN <<EOF_WINDOW
$window_record
EOF_WINDOW
  [ -n "$VISIBLE" ] || VISIBLE=unknown
  [ -n "$DRAWN" ] || DRAWN=unknown
}

# A rail tap can wait behind another operation. Verify the selected task and
# focused window again. A permission dialog can cover a still-resumed Activity.
require_fullscreen_foreground() {
  require_home_presentation "$1"
  if [ "$presentation_foreground" = "$home_identity_task" ]; then
    require_startup_window_focus com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity
  else
    require_startup_window_focus "$TASK_COMPONENT"
  fi
}

move_task_fullscreen() {
  pkg="$1"
  task="$2"
  require_task "$pkg" "$task" 1
  wanted_task="$TASK_ID"
  component="$TASK_COMPONENT"
  [ "$component" != unknown ] || fail COMPONENT_UNKNOWN
  require_fullscreen_foreground "$wanted_task"
  if [ "$WINDOWING_MODE" != 1 ]; then
    PHASE=fullscreen-mode
    run_bridge mode "$pkg" "$wanted_task" 1 1 >"$LAUNCH_OUTPUT" 2>/dev/null
    mode_exit=$?
    if [ "$mode_exit" = 0 ]; then
      # The bridge can also exit successfully with NONE. Never clear bounds on
      # a missing, replaced or unconfirmed task after a lost mode reply.
      awk -v id="$wanted_task" -v top="$component" '
        NR == 1 && NF == 8 && $1 == "FOUND" && $2 == id && $3 ~ /^[0-9]+$/ &&
          $4 == "0" && $5 == "1" && $7 == top {valid=1}
        END {exit !(valid && NR == 1)}' "$LAUNCH_OUTPUT" || fail FULLSCREEN_MODE_UNCONFIRMED
    elif [ "$mode_exit" = 4 ] && [ "$(cat "$LAUNCH_OUTPUT")" = "UNSUPPORTED MODE_METHOD" ]; then
      # Exact API absence was established before invocation. Recheck task,
      # component and foreground before the only Activity delivery.
      require_task "$pkg" "$wanted_task" 1
      if [ "$TASK_COMPONENT" != "$component" ] || [ "$WINDOWING_MODE" != 5 ] || [ "$DISPLAY_ID" != 0 ]; then
        fail FULLSCREEN_POLICY_BLOCKED
      fi
      require_fullscreen_foreground "$wanted_task"
      bounded am start --user "$ANDROID_USER" --display 0 --windowingMode 1 --task "$wanted_task" \
        -f 0x20000000 -n "$component" >"$LAUNCH_OUTPUT" 2>&1 || fail FULLSCREEN_FAILED
    elif grep -q -E 'LEGITIMATE_FOREIGN_ACTIVITY|TASK_STACK_NOT_EXCLUSIVE|MODE_NOT_VERIFIED|TOP_ACTIVITY_UNOBSERVED' "$LAUNCH_OUTPUT"; then
      fail FULLSCREEN_POLICY_BLOCKED
    else
      fail FULLSCREEN_MODE_UNCONFIRMED
    fi
  elif [ "$presentation_foreground" != "$wanted_task" ]; then
    PHASE=focus
    bounded am task focus "$wanted_task" >"$LAUNCH_OUTPUT" 2>&1 || fail FOCUS_FAILED
  fi
  PHASE=geometry
  require_task "$pkg" "$wanted_task" 1
  run_bridge clear-fullscreen-bounds "$pkg" "$wanted_task" 1 0 >"$LAUNCH_OUTPUT" 2>&1 || fail FULLSCREEN_GEOMETRY_UNCONFIRMED
  require_foreground_task "$wanted_task" FULLSCREEN_NOT_FOREGROUND
  verify_fullscreen_geometry "$pkg" "$wanted_task"
  if [ "$pkg" = app.organicmaps.incar ] && [ "$TASK_COMPONENT" = app.organicmaps.incar/app.organicmaps.MwmActivity ]; then
    verify_fullscreen_input
  fi
}

# API 29 can report a full task and WMS frame after a relaunch while InputDispatcher
# still has the compact frame at (0,0). Only the foreground map needs input focus.
# Consume the complete dump in memory. Never save other windows or input history.
verify_fullscreen_input() {
  GEOMETRY=unknown
  PHASE=fullscreen-input
  input_attempt=0
  while [ "$input_attempt" -lt 3 ]; do
    check_deadline
    input_result=$(
      { bounded dumpsys input 2>/dev/null && printf '\nTS18_INPUT_COMPLETE\n'; } |
        awk -v user="$ANDROID_USER" -v component="$TASK_COMPONENT" -v bounds="$TASK_BOUNDS" '
          BEGIN {
            split(bounds, b, ",")
            expected = "frame=[" b[1] "," b[2] "][" b[3] "," b[4] "],"
            owner = " u" user " " component "}\047,"
          }
          /name=\047Window\{/ && /, displayId=0,/ && /, hasFocus=true,/ {
            focused++
            if (!index($0, owner) || !index($0, ", visible=true,") ||
                !index($0, ", canReceiveKeys=true,") || !index($0, ", paused=false,")) next
            if ($0 !~ /, frame=\[-?[0-9]+,-?[0-9]+\]\[-?[0-9]+,-?[0-9]+\],/) next
            valid++
            if (index($0, ", " expected)) matches++
          }
          /^TS18_INPUT_COMPLETE$/ {complete=1}
          END {
            if (!complete || focused != 1 || valid != 1) print "unknown"
            else print (matches == 1 ? "ready" : "mismatch")
          }'
    )
    case "$input_result" in
      ready)
        require_foreground_task "$fullscreen_task" FULLSCREEN_NOT_FOREGROUND
        GEOMETRY=fullscreen
        return 0 ;;
      mismatch) ;;
      *) fail FULLSCREEN_INPUT_UNCONFIRMED ;;
    esac
    # Give an in-flight surface replacement time to publish its new input handle.
    # No second mode request, focus mutation, Activity start or route delivery.
    input_attempt=$((input_attempt + 1))
    [ "$input_attempt" -ge 3 ] || sleep 0.15
  done
  fail FULLSCREEN_INPUT_MISMATCH
}

verify_fullscreen_geometry() {
  fullscreen_pkg="$1"; fullscreen_task="$2"; fullscreen_try=0
  while [ "$fullscreen_try" -lt 3 ]; do
    if fullscreen_record=$(run_bridge verify-fullscreen "$fullscreen_pkg" "$fullscreen_task" 1 0 2>/dev/null) \
        && parse_task_record "$fullscreen_record" && [ "$TASK_ID" = "$fullscreen_task" ] \
        && [ "$DISPLAY_ID" = 0 ] && [ "$WINDOWING_MODE" = 1 ] \
        && printf '%s\n' "$TASK_BOUNDS" | awk -F, 'NF==4 && $1==0 && $2==0 && $3>0 && $4>0 {ok=1} END {exit !ok}'; then
      GEOMETRY=fullscreen
      return 0
    fi
    fullscreen_try=$((fullscreen_try + 1))
    sleep 0.1
  done
  fail FULLSCREEN_GEOMETRY_UNCONFIRMED
}

# Exact foreground ownership for media staging; no mode/geometry or vendor mutations.
require_startup_window_focus() {
  focus_expected="$1"
  mask_title="${TS18_MASK_TITLE:-}"
  mask_uid=$(printf '%s' "$mask_title" | sed -n 's/^TS18Ready_\([0-9][0-9]*\)_[a-f0-9]\{32\}$/\1/p')
  # TS18 puts focus in displays, not windows. Window ownership is a separate
  # surface; never switch away from display focus merely because a mask exists.
  focus_after="${FOCUS_AFTER:-$WINDOWS.after}"
  window_owners="${WINDOW_OWNERS:-$WINDOWS.owners}"
  focus_started=$(awk '{printf "%.0f", $1 * 1000}' /proc/uptime)
  bounded dumpsys window displays >"$WINDOWS" 2>/dev/null || fail STARTUP_FOCUS_UNKNOWN
  focus_before=$(awk '/mCurrentFocus=/ {n++; v=$0; sub(/^.*mCurrentFocus=/, "", v); sub(/[[:space:]]+$/,"",v); sub(/:$/,"",v); value=v} END {if(n==1) print value}' "$WINDOWS")
  case "$focus_before" in Window\{*\}) ;; *) log_event 'focus reason=FOCUS_MISSING'; fail STARTUP_FOCUS_UNKNOWN ;; esac
  if [ "${TS18_REQUIRE_MASK:-0}" = 1 ]; then
    [ -n "$mask_uid" ] || fail STARTUP_MASK_REQUIRED
    printf '%s\n' "$focus_before" | grep -F " $mask_title}" >/dev/null || fail STARTUP_MASK_REQUIRED
  fi
  : >"$window_owners"
  if [ -n "$mask_uid" ] && printf '%s\n' "$focus_before" | grep -F " $mask_title}" >/dev/null; then
    bounded dumpsys window windows >"$window_owners" 2>/dev/null || fail STARTUP_FOCUS_UNKNOWN
  fi
  bounded dumpsys window displays >"$focus_after" 2>/dev/null || fail STARTUP_FOCUS_UNKNOWN
  focus_latest=$(awk '/mCurrentFocus=/ {n++; v=$0; sub(/^.*mCurrentFocus=/, "", v); sub(/[[:space:]]+$/,"",v); sub(/:$/,"",v); value=v} END {if(n==1) print value}' "$focus_after")
  [ "$focus_before" = "$focus_latest" ] || { log_event 'focus reason=WINDOW_TOKEN_MISMATCH'; fail STARTUP_FOCUS_UNKNOWN; }
  focus_finished=$(awk '{printf "%.0f", $1 * 1000}' /proc/uptime)
  [ $((focus_finished - focus_started)) -le 2000 ] || { log_event 'focus reason=FOCUS_STALE'; fail STARTUP_FOCUS_UNKNOWN; }
  check_deadline
  focus_component=$(awk -v user="$ANDROID_USER" -v mask="$mask_title" -v uid="$mask_uid" -v expected="$focus_expected" '
    function normalise(c, a) {
      split(c,a,"/"); if (substr(a[2],1,1)==".") c=a[1] "/" a[1] a[2]
      if(c=="com.cbkii.ts18launcher/com.cbkii.ts18launcher.HomeAlias") c="com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity"
      return c
    }
    /Window #[0-9]+ Window\{/ {
      owned=0; block=$0; sub(/^.*Window\{/,"",block); sub(/ .*$/, "", block)
      if (uid!="" && index($0," u" user " " mask "}")) owned=1
    }
    owned && $0 ~ ("mOwnerUid=" uid "([[:space:]]|$)") {owner[block]=1}
    owned && $0 ~ ("ty=(2038|APPLICATION_OVERLAY)([[:space:]}]|$)") {overlay[block]=1}
    FILENAME==ARGV[1] && /mCurrentFocus=/ {
      if ($0 !~ (" u" user " ")) {bad=1; next}
      v=$0; sub(/^.* u[0-9]+ /,"",v); sub(/[}[:space:]].*$/,"",v)
      count++; focus_id=$0; sub(/^.*Window\{/,"",focus_id); sub(/ .*$/, "", focus_id)
      if(uid!="" && v==mask) {masked=1; next}
      if(index(v,"/")<2) {bad=1; next}
      component=normalise(v)
    }
    END {if(count==1 && !bad) {
      if(masked && owner[focus_id] && overlay[focus_id] && int(uid/100000)==user && uid%100000>=10000) print expected
      else if(!masked) print component
    }}
  ' "$WINDOWS" "$window_owners")
  [ -n "$focus_component" ] || { log_event 'focus reason=MASK_OWNER_MISMATCH'; fail STARTUP_FOCUS_UNKNOWN; }
  # The InCar launcher alias and its target name the same Activity. Do not
  # treat a resource chooser or other in-app screen as that entry.
  if [ "$focus_expected" = app.organicmaps.incar/app.organicmaps.DownloadResourcesActivity ] &&
     [ "$focus_component" = app.organicmaps.incar/app.organicmaps.SplashActivity ]; then return 0; fi
  [ "$focus_component" = "$focus_expected" ] || { log_event 'focus reason=FOREIGN_FOCUS'; fail STARTUP_FOCUS_CHANGED; }
}

validate_startup_source() {
  case "$PKG" in com.tw.media|com.navimods.radio) ;; *) fail STARTUP_PACKAGE_BLOCKED ;; esac
  valid_component "$startup_entry" || fail BAD_COMPONENT
  case "$startup_entry" in "$PKG"/*) ;; *) fail COMPONENT_MISMATCH ;; esac
  startup_entry=$(printf '%s\n' "$startup_entry" | awk ' {split($0,a,"/"); if(substr(a[2],1,1)==".") print a[1] "/" a[1] a[2]; else print $0}')
  [ "$HOME_PKG" = com.cbkii.ts18launcher ] || fail BAD_HOME_PACKAGE
  valid_uint "$home_task" || fail BAD_HOME_TASK
  [ "$home_task" -gt 0 ] || fail HOME_TASK_AUTHORITY_REQUIRED
}

require_startup_home() {
  require_task "$HOME_PKG" "$home_task" 2
  [ "$DISPLAY_ID" = 0 ] || fail HOME_STATE_CHANGED
  [ "$WINDOWING_MODE" = 1 ] || fail HOME_STATE_CHANGED
  case "$TASK_COMPONENT" in
    com.cbkii.ts18launcher/com.cbkii.ts18launcher.HomeAlias|com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity) ;;
    *) fail HOME_COMPONENT_CHANGED ;;
  esac
  # Hist #0 can be a base Activity rather than the actual top. A HOME task with
  # settings/permission history is not authority to focus its launcher Activity.
  awk -v task="$home_task" '
    /^[[:space:]]*(Display|Stack|RootTask) #/ {target=0}
    /^[[:space:]]*Task id #[0-9]+/ {v=$0; sub(/^.*#/,"",v); sub(/[^0-9].*$/,"",v); target=(v==task)}
    target && /Hist #[0-9]+:/ {count++}
    END {exit count==1 ? 0 : 1}
  ' "$SNAPSHOT" || fail HOME_ACTIVITY_HISTORY_UNCERTAIN
}

[ "$(id -u 2>/dev/null)" = 0 ] || fail ROOT_REQUIRED
for required in am dumpsys awk grep tr cut cat head; do
  command -v "$required" >/dev/null 2>&1 || fail "${required}_MISSING"
done

action="${1:-}"
ANDROID_USER="${2:-}"
valid_uint "$ANDROID_USER" || fail BAD_ANDROID_USER
case "$action" in
  probe)
    command -v getprop >/dev/null 2>&1 || fail getprop_MISSING
    native_launch=0
    if native_launch_supported; then native_launch=1; fi
    bridge_query=unknown
    probe_pkg="${3:-}"
    if valid_package "$probe_pkg"; then
      probe_record=$(run_bridge status "$probe_pkg" 0 2>/dev/null)
      probe_rc=$?
      case "$probe_record" in
        NONE|FOUND\ *) [ "$probe_rc" = 0 ] && bridge_query=1 ;;
        UNKNOWN\ *) bridge_query=0 ;;
      esac
    fi
    printf 'OK code=READY uid=0 bridgeQuery=%s modeMutation=not-run nativeLaunch=%s helpExit=%s helpWindowingMode=%s helpDisplay=%s '  \
      "$bridge_query" "$native_launch" "$HELP_EXIT" "$HELP_WINDOWING_MODE" "$HELP_DISPLAY"
    printf 'method=%s transition=%s ' "$METHOD" "$TRANSITION"
    vendor_state_fields
    printf '\n'
    ;;

  status|status-shell|reconcile-claim)
    PKG="${3:-}"
    hint="${4:-0}"
    valid_package "$PKG" || fail BAD_PACKAGE
    valid_uint "$hint" || fail BAD_TASK
    if [ "$action" = reconcile-claim ]; then
      launch_claim_path || fail LAUNCH_MARKER_FAILED
      # No receipt means no claim to settle. The broker owns the earlier
      # observation, so there is no reason to repeat the Activity dump.
      if [ ! -e "$launch_marker" ] && [ ! -L "$launch_marker" ]; then
        emit_protocol OK NO_CLAIM
        exit 0
      fi
    fi
    require_task "$PKG" "$hint" 1
    if [ "$action" = reconcile-claim ]; then require_bootstrap_ready; fi
    emit_protocol OK STATUS
    ;;

  present-native)
    PKG="${3:-}"
    launch_component="${4:-}"
    left="${5:-}"
    top="${6:-}"
    right="${7:-}"
    bottom="${8:-}"
    hint="${9:-0}"
    TRANSACTION="${10:-0}"
    valid_package "$PKG" || fail BAD_PACKAGE
    valid_component "$launch_component" || fail BAD_COMPONENT
    valid_uint "$hint" || fail BAD_TASK
    valid_uint "$TRANSACTION" || fail BAD_TRANSACTION
    validate_bounds "$left" "$top" "$right" "$bottom" || fail BAD_BOUNDS
    expected="$left,$top,$right,$bottom"

    if [ "$hint" -gt 0 ]; then
      require_task "$PKG" "$hint" 1
    else
      read_task_once "$PKG" 0
      rc=$?
      case "$rc" in
        0) validate_observed_component ;;
        1)
          [ "$METHOD" != N0 ] || fail NORMAL_OPEN_REQUIRED
          require_home_presentation 0
          if reacquire_retained_task 1; then
            # Same-task resumption follows the N2 fullscreen-then-window bridge path.
            METHOD=N2
            TRANSITION=bridge
            journal_launch accepted
            PHASE=bootstrap
            require_task "$PKG" "$TASK_ID" 1
          else
            launch_freeform_once "$launch_component"
            PHASE=bootstrap
            require_task "$PKG" 0 1
          fi
          journal_launch observed
          ;;
        2) fail TASK_AMBIGUOUS "count=${TASK_COUNT:-unknown}" ;;
        *) fail TASK_OBSERVATION_UNCERTAIN ;;
      esac
    fi

    wanted_task="$TASK_ID"
    restore_home=0
    if launch_claim_path && n2_claim=$(settled_claim) && [ "${n2_claim#* method=N2 }" != "$n2_claim" ]; then
      METHOD=N2
      TRANSITION=bridge
      # A delayed launch may first become visible in this invocation. Preserve the
      # original admission identity while adopting its unique current-user renderer.
      # Reserved/dispatching or different-task claims never grant HOME restoration.
      if [ "$DISPLAY_ID" = 0 ] && [ "$TASK_COMPONENT" = "$PKG/app.organicmaps.MwmActivity" ]; then
        case "${n2_claim##*task=}" in
          "$wanted_task"|unknown) claim_task_unique && restore_home=1 ;;
        esac
      fi
    fi
    require_bootstrap_ready
    PHASE=mode
    [ "$DISPLAY_ID" = 0 ] || fail DISPLAY_MISMATCH
    [ "$TASK_COMPONENT" != unknown ] || fail COMPONENT_UNKNOWN
    # Android Q may reject resizeTask on a fullscreen configuration even when
    # resizeable=2. Establish mode 5 on this exact task before applying bounds.
    if [ "$WINDOWING_MODE" != 5 ]; then
      if [ "$restore_home" = 1 ]; then require_home_presentation "$wanted_task"
      else require_home_presentation 0; fi
      [ "$TASK_COMPONENT" != unknown ] || fail COMPONENT_UNKNOWN
      if [ "$TRANSITION" = bridge ]; then
        run_bridge mode "$PKG" "$wanted_task" 5 1 >"$LAUNCH_OUTPUT" 2>&1 || fail TASK_MODE_METHOD_BLOCKED
      else
        [ "$METHOD" != N2 ] || fail METHOD_COMBINATION_BLOCKED
        bounded am start --user "$ANDROID_USER" --display 0 --windowingMode 5 --task "$wanted_task" \
          -f 0x20000000 -n "$TASK_COMPONENT" >"$LAUNCH_OUTPUT" 2>&1 || fail FREEFORM_TRANSITION_FAILED
      fi
      wait_state "$PKG" "$wanted_task" 5 any || fail FREEFORM_TRANSITION_REJECTED
    fi
    require_home_presentation "$wanted_task"
    PHASE=resize
    bounded am task resizeable "$wanted_task" 2 >"$LAUNCH_OUTPUT" 2>&1 || fail RESIZEABLE_FAILED
    bounded am task resize "$wanted_task" "$left" "$top" "$right" "$bottom" \
      >"$LAUNCH_OUTPUT" 2>&1 || fail RESIZE_FAILED
    if ! wait_state "$PKG" "$wanted_task" 5 "$expected"; then
      require_task "$PKG" "$wanted_task" 1
      verify_state 5 "$expected"
    fi
    require_task "$PKG" "$wanted_task" 1
    verify_state 5 "$expected"
    require_home_presentation "$wanted_task"
    PHASE=focus
    if [ "$restore_home" = 1 ]; then
      # Complete the owned normal bootstrap behind the same HOME before presenting mode 5.
      # Recheck focus immediately; never restore over another app or permission Activity.
      require_handoff_foreground "$wanted_task" "$home_identity_task"
      bounded am task focus "$home_identity_task" >"$LAUNCH_OUTPUT" 2>&1 || fail HOME_FOCUS_FAILED
      require_foreground_task "$home_identity_task" HOME_NOT_FOREGROUND
    fi
    bounded am task focus "$wanted_task" >"$LAUNCH_OUTPUT" 2>&1 || fail FOCUS_FAILED
    require_foreground_task "$wanted_task" NATIVE_NOT_FOREGROUND
    require_task "$PKG" "$wanted_task" 1
    verify_state 5 "$expected"
    PHASE=visibility
    observe_window
    emit_protocol OK PRESENTED_NATIVE
    log_event "OK native transaction=$TRANSACTION package=$PKG task=$TASK_ID display=$DISPLAY_ID mode=$WINDOWING_MODE bounds=$TASK_BOUNDS launched=$LAUNCHED component=$TASK_COMPONENT"
    ;;

  verify-native)
    PKG="${3:-}"
    left="${4:-}"
    top="${5:-}"
    right="${6:-}"
    bottom="${7:-}"
    hint="${8:-0}"
    valid_package "$PKG" || fail BAD_PACKAGE
    valid_uint "$hint" || fail BAD_TASK
    [ "$hint" -gt 0 ] || fail TASK_AUTHORITY_REQUIRED
    validate_bounds "$left" "$top" "$right" "$bottom" || fail BAD_BOUNDS
    require_task "$PKG" "$hint" 1
    verify_state 5 "$left,$top,$right,$bottom"
    PHASE=visibility
    observe_window
    emit_protocol OK VERIFIED_NATIVE
    ;;

  resume-windowed)
    PKG="${3:-}"
    left="${4:-}"
    top="${5:-}"
    right="${6:-}"
    bottom="${7:-}"
    hint="${8:-0}"
    home_pkg="${9:-}"
    home_task="${10:-0}"
    valid_package "$PKG" || fail BAD_PACKAGE
    valid_package "$home_pkg" || fail BAD_HOME_PACKAGE
    valid_uint "$hint" || fail TASK_AUTHORITY_REQUIRED
    [ "$hint" -gt 0 ] || fail TASK_AUTHORITY_REQUIRED
    valid_uint "$home_task" || fail HOME_TASK_AUTHORITY_REQUIRED
    [ "$home_task" -gt 0 ] || fail HOME_TASK_AUTHORITY_REQUIRED
    validate_bounds "$left" "$top" "$right" "$bottom" || fail BAD_BOUNDS
    expected="$left,$top,$right,$bottom"
    require_task "$PKG" "$hint" 1
    verify_state 5 "$expected"
    require_bootstrap_ready
    # The navigation/Home/foreground check consumes the SAME pre-operation dump.
    # Do not multiply snapshots while the server is reparenting/stopping Activities.
    foreground_task="$(parse_foreground_task_snapshot)"
    [ "$foreground_task" = "$home_task" ] || [ "$foreground_task" = "$hint" ] || fail FOREGROUND_CHANGED
    home_record="$(parse_task_snapshot "$home_pkg" "$home_task")"
    parse_task_record "$home_record" || fail TASK_OBSERVATION_UNCERTAIN
    validate_observed_component "$home_pkg"
    [ "$DISPLAY_ID" = 0 ] || fail HOME_DISPLAY_MISMATCH
    [ "$WINDOWING_MODE" = 1 ] || fail HOME_MODE_MISMATCH
    bounded am task focus "$hint" >"$LAUNCH_OUTPUT" 2>&1 || fail FOCUS_FAILED
    require_foreground_task "$hint" NATIVE_NOT_FOREGROUND
    # Focus already dispatched. A late miss or mode change must never be
    # returned as a pre-dispatch miss eligible for a second focus or resize.
    PHASE=focus-readback
    read_task_once "$PKG" "$hint" || fail ROOT_TRANSACTION_UNCERTAIN
    if [ "$TASK_ID" != "$hint" ] || [ "$DISPLAY_ID" != 0 ] || [ "$WINDOWING_MODE" != 5 ] ||
       [ "$TASK_BOUNDS" != "$expected" ]; then
      fail ROOT_TRANSACTION_UNCERTAIN
    fi
    require_map_activity
    TRANSACTION=1
    PHASE=visibility
    observe_window
    emit_protocol OK RESUMED_NATIVE
    ;;

  fullscreen)
    PKG="${3:-}"
    hint="${4:-0}"
    valid_package "$PKG" || fail BAD_PACKAGE
    valid_uint "$hint" || fail BAD_TASK
    cold_component="${5:-}"
    read_task_once "$PKG" "$hint"
    resolve_rc=$?
    case "$resolve_rc" in
      0) hint="$TASK_ID" ;;
      1)
        # Read-only resolution has proved absence across recents, stacks and process.
        [ "$METHOD" != N0 ] || fail NORMAL_OPEN_REQUIRED
        valid_component "$cold_component" || fail COMPONENT_UNKNOWN
        case "$cold_component" in "$PKG"/*) ;; *) fail COMPONENT_PACKAGE_MISMATCH ;; esac
        if reacquire_retained_task 1; then
          PHASE=bootstrap
          require_task "$PKG" "$TASK_ID" 30
          hint="$TASK_ID"
        else
          PHASE=launch
          native_launch_supported || fail FULLSCREEN_LAUNCH_UNSUPPORTED
          # The automatic policy already verifies HOME focus inside its claim.
          if [ "$COLD_POLICY" = manual ]; then require_fullscreen_foreground 0; fi
          claim_cold_launch
          journal_launch dispatching
          check_automatic_dispatch
          bounded am start --user "$ANDROID_USER" --display 0 --windowingMode 1 \
            -a android.intent.action.MAIN -c android.intent.category.LAUNCHER \
            -f 0x10000000 -n "$cold_component" >"$LAUNCH_OUTPUT" 2>&1
          LAUNCH_EXIT=$?
          check_cold_launch_result FULLSCREEN_FAILED FULLSCREEN_LAUNCH_UNSUPPORTED
          LAUNCHED=1
          PHASE=bootstrap
          require_task "$PKG" 0 30
          hint="$TASK_ID"
        fi
        ;;
      2) fail TASK_AMBIGUOUS ;;
      *) fail TASK_OBSERVATION_UNCERTAIN ;;
    esac
    move_task_fullscreen "$PKG" "$hint"
    resolve_launch_claim_if_ready
    emit_protocol OK FULLSCREEN
    ;;

  background-fullscreen|probe-task-mode)
    PKG="${3:-}"
    hint="${4:-0}"
    valid_package "$PKG" || fail BAD_PACKAGE
    valid_uint "$hint" || fail BAD_TASK
    require_task "$PKG" "$hint" 1
    wanted_task="$TASK_ID"
    [ "$DISPLAY_ID" = 0 ] || fail DISPLAY_MISMATCH
    if [ "$action" = background-fullscreen ]; then
      # A late HOME callback may name a task that has since opened Settings.
      # Do not consume a cold-launch claim while checking a departure.
      if [ "$PKG" = app.organicmaps.incar ]; then require_map_activity; fi
      home_pkg="${5:-}"
      home_task="${6:-0}"
      external_only="${7:-0}"
      valid_package "$home_pkg" || fail BAD_HOME_PACKAGE
      valid_uint "$home_task" || fail BAD_HOME_TASK
      # Same raw snapshot as task lookup; a HOME return cancels stale departure work.
      foreground_task="$(parse_foreground_task_snapshot)"
      valid_uint "$foreground_task" || fail FOREGROUND_CHANGED
      [ "$foreground_task" != "$home_task" ] || fail FOREGROUND_CHANGED
      if [ "$external_only" = 1 ] && [ "$foreground_task" = "$wanted_task" ]; then
        fail FOREGROUND_CHANGED
      fi
    fi
    if [ "$action" = probe-task-mode ]; then
      run_bridge probe-mode "$PKG" "$wanted_task" "$WINDOWING_MODE" 0 >"$LAUNCH_OUTPUT" 2>&1 || fail BACKGROUND_MODE_UNSUPPORTED
      emit_protocol OK MODE_CAPABILITY
    else
      if [ "$WINDOWING_MODE" != 1 ]; then
        # There is deliberately no Activity/focus fallback when HOME leaves.
        run_bridge mode "$PKG" "$wanted_task" 1 0 >"$LAUNCH_OUTPUT" 2>&1 || fail BACKGROUND_MODE_UNSUPPORTED
      fi
      wait_state "$PKG" "$wanted_task" 1 any || fail FULLSCREEN_REJECTED
      run_bridge clear-fullscreen-bounds "$PKG" "$wanted_task" 1 0 >"$LAUNCH_OUTPUT" 2>&1 || fail FULLSCREEN_GEOMETRY_UNCONFIRMED
      verify_fullscreen_geometry "$PKG" "$wanted_task"
      emit_protocol OK BACKGROUND_FULLSCREEN
    fi
    ;;

  startup-source)
    PKG="${3:-}"; startup_entry="${4:-}"; HOME_PKG="${5:-}"; home_task="${6:-0}"
    validate_startup_source
    if [ "$PKG" = com.tw.media ]; then
      [ "$startup_entry" = com.tw.media/org.oxycblt.auxio.headunit.LauncherPreparationActivity ] || fail UNSAFE_MUSIC_ENTRY
    fi
    require_startup_home
    require_handoff_foreground "$home_task" "$home_task"
    TS18_REQUIRE_MASK=1
    require_startup_window_focus com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity
    PHASE=dispatch
    if [ "$PKG" = com.tw.media ]; then
      prepare_until="${TS18_STAGE_UNTIL:-0}"
      valid_uint "$prepare_until" || fail BAD_DEADLINE
      bounded am start --user "$ANDROID_USER" --display 0 -a android.intent.action.MAIN \
        -c android.intent.category.LAUNCHER -f 0x10040000 -n "$startup_entry" \
        --el org.oxycblt.auxio.extra.PREPARE_UNTIL "$prepare_until" >"$LAUNCH_OUTPUT" 2>&1
    else
      bounded am start --user "$ANDROID_USER" --display 0 -a android.intent.action.MAIN \
        -c android.intent.category.LAUNCHER -f 0x10040000 -n "$startup_entry" >"$LAUNCH_OUTPUT" 2>&1
    fi
    startup_rc=$?
    if [ "$startup_rc" != 0 ] || grep -q -E 'Error:|Error type|Exception|Permission Denial:' "$LAUNCH_OUTPUT"; then
      # Timeout or a generic exception can occur after admission. Never call it rejected.
      if [ "$startup_rc" != 124 ] && [ "$startup_rc" != 137 ] && grep -q -E 'SecurityException|Security exception:|Permission Denial:|Error type 3|Error: Activity class .* does not exist' "$LAUNCH_OUTPUT"; then
        fail STARTUP_SOURCE_REJECTED
      fi
      fail STARTUP_SOURCE_UNCERTAIN
    fi
    TASK_ID=unknown; TASK_COMPONENT="$startup_entry"; PKG="${3:-}"
    emit_protocol OK STARTUP_SOURCE_DISPATCHED
    ;;

  return-home)
    PKG="${3:-}"; startup_task="${4:-0}"; HOME_PKG="${5:-}"; home_task="${6:-0}"
    [ "$PKG" = app.organicmaps.incar ] || fail STARTUP_PACKAGE_BLOCKED
    [ "$HOME_PKG" = com.cbkii.ts18launcher ] || fail BAD_HOME_PACKAGE
    valid_uint "$startup_task" || fail BAD_TASK
    [ "$startup_task" -gt 0 ] || fail TASK_AUTHORITY_REQUIRED
    valid_uint "$home_task" || fail BAD_HOME_TASK
    [ "$home_task" -gt 0 ] || fail HOME_TASK_AUTHORITY_REQUIRED
    require_startup_home
    require_task "$PKG" "$startup_task" 2
    [ "$DISPLAY_ID" = 0 ] || fail DISPLAY_MISMATCH
    [ "$TASK_COMPONENT" = app.organicmaps.incar/app.organicmaps.MwmActivity ] || fail COMPONENT_MISMATCH
    require_handoff_foreground "$startup_task" "$startup_task"
    require_startup_window_focus app.organicmaps.incar/app.organicmaps.MwmActivity
    PHASE=focus
    bounded am task focus "$home_task" >"$LAUNCH_OUTPUT" 2>&1 || fail HOME_FOCUS_FAILED
    require_foreground_task "$home_task" HOME_NOT_FOREGROUND
    emit_protocol OK HOME_RETURNED
    ;;

  startup-home)
    PKG="${3:-}"; startup_entry="${4:-}"; startup_task="${5:-0}"
    HOME_PKG="${6:-}"; home_task="${7:-0}"
    validate_startup_source
    valid_uint "$startup_task" || fail BAD_TASK
    [ "$startup_task" -gt 0 ] || fail BAD_TASK
    [ "$startup_task" != "$home_task" ] || fail BAD_TASK
    require_startup_home
    require_task "$PKG" "$startup_task" 2
    [ "$DISPLAY_ID" = 0 ] || fail STARTUP_SOURCE_STATE_CHANGED
    [ "$WINDOWING_MODE" = 1 ] || fail STARTUP_SOURCE_STATE_CHANGED
    [ "$TASK_COMPONENT" = "$startup_entry" ] || fail STARTUP_SOURCE_COMPONENT_CHANGED
    require_handoff_foreground "$startup_task" "$startup_task"
    require_startup_window_focus "$startup_entry"
    PHASE=focus
    bounded am task focus "$home_task" >"$LAUNCH_OUTPUT" 2>&1 || fail HOME_FOCUS_FAILED
    require_foreground_task "$home_task" HOME_NOT_FOREGROUND
    require_startup_home
    require_startup_window_focus com.cbkii.ts18launcher/com.cbkii.ts18launcher.LauncherActivity
    PKG="$HOME_PKG"
    emit_protocol OK STARTUP_HOME_RESTORED
    ;;

  park-windowed)
    PKG="${3:-}"
    hint="${4:-0}"
    HOME_PKG="${5:-}"
    home_task="${6:-0}"
    valid_package "$PKG" || fail BAD_PACKAGE
    valid_uint "$hint" || fail BAD_TASK
    valid_package "$HOME_PKG" || fail BAD_HOME_PACKAGE
    valid_uint "$home_task" || fail BAD_HOME_TASK
    [ "$hint" -gt 0 ] || fail TASK_AUTHORITY_REQUIRED
    [ "$home_task" -gt 0 ] || fail HOME_TASK_AUTHORITY_REQUIRED

    # Routine parking must preserve the exact freeform navigation task; mode changes are separate
    # explicit transactions because Android Q may require Activity re-delivery for those changes.
    navigation_task="$hint"
    require_task "$PKG" "$navigation_task" 1
    [ "$DISPLAY_ID" = 0 ] || fail DISPLAY_MISMATCH
    [ "$WINDOWING_MODE" = 5 ] || fail SUSPEND_MODE_MISMATCH
    [ "$TASK_BOUNDS" != unknown ] || fail BOUNDS_UNKNOWN
    navigation_bounds="$TASK_BOUNDS"
    require_task "$HOME_PKG" "$home_task" 1
    [ "$DISPLAY_ID" = 0 ] || fail HOME_DISPLAY_MISMATCH
    [ "$WINDOWING_MODE" = 1 ] || fail HOME_MODE_MISMATCH
    require_handoff_foreground "$home_task" "$navigation_task"
    bounded am task focus "$home_task" >"$LAUNCH_OUTPUT" 2>&1 || fail HOME_FOCUS_FAILED
    require_foreground_task "$home_task" HOME_NOT_FOREGROUND
    require_task "$HOME_PKG" "$home_task" 1
    [ "$DISPLAY_ID" = 0 ] || fail HOME_DISPLAY_MISMATCH
    [ "$WINDOWING_MODE" = 1 ] || fail HOME_MODE_MISMATCH
    PKG="${3:-}"
    require_task "$PKG" "$navigation_task" 1
    [ "$DISPLAY_ID" = 0 ] || fail DISPLAY_MISMATCH
    [ "$WINDOWING_MODE" = 5 ] || fail SUSPEND_STATE_CHANGED
    [ "$TASK_BOUNDS" = "$navigation_bounds" ] || fail SUSPEND_STATE_CHANGED
    # A navigation task can replace its top Activity during this handoff. require_task
    # already verifies that the observed component still belongs to the same package.
    emit_protocol OK SUSPENDED
    ;;

  *) fail BAD_ACTION ;;
esac
