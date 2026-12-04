#!/system/bin/sh
# Registered child of the verified Download-only collector. No input injection,
# no raw keystroke capture, no state mutation or new protected privileges.
MODDIR=${0%/*}; . "$MODDIR/lib.sh"
OUT=$1; RUN=$2
case "$OUT" in
  /storage/emulated/0/Download/TS18-Validation-v3.7.0/boot-followup-*|/sdcard/Download/TS18-Validation-v3.7.0/boot-followup-*|/mnt/user/0/primary/Download/TS18-Validation-v3.7.0/boot-followup-*) ;;
  *) exit 2;;
esac
[ -d "$OUT" ] && [ ! -L "$OUT" ] && [ -d "$OUT/.control" ] && [ ! -f "$OUT/STOP" ] || exit 2
b mkdir -p "$OUT/input-incident" || exit 2
DIR="$OUT/input-incident"
START=$(up); i=0
printf 'sample\tinput_start\tinput_end\twindow_start\twindow_end\tinput_rc\twindow_rc\n' > "$DIR/SAMPLES.tsv"
while [ "$i" -lt 12 ] && [ "$(up)" -lt $((START+90)) ] && [ ! -f "$OUT/STOP" ]; do
  i=$((i+1)); n=$(printf '%02d' "$i"); started=$(stamp)
  capture "$DIR/$n-input.txt" 2 131072 /system/bin/dumpsys input
  input_end=$(stamp)
  [ ! -f "$OUT/STOP" ] || break
  window_start=$(stamp)
  capture "$DIR/$n-windows.txt" 2 131072 /system/bin/dumpsys window windows
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$n" "$started" "$input_end" "$window_start" "$(stamp)" \
    "$(b cat "$DIR/$n-input.txt.rc" 2>/dev/null || echo UNKNOWN)" \
    "$(b cat "$DIR/$n-windows.txt.rc" 2>/dev/null || echo UNKNOWN)" >> "$DIR/SAMPLES.tsv"
  b sleep 4
done
printf 'status=OBSERVATION_ENDED samples=%s; incident-specific before/after and video/operator correlation still required\n' "$i" > "$DIR/COMPLETE.txt"

# Hash the exact installed triplet after the observation window, not during the incident.
# Same registered process group; collector stop/guard owns this bounded tail.
if [ ! -f "$OUT/STOP" ]; then
  "$BB" sh "$MODDIR/snapshots.sh" "$OUT" "$RUN" identity-only
fi
