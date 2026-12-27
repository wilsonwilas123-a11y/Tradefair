#!/usr/bin/env bash
# Cold-start benchmark: stock vs TF_OBFUSCATE release builds of Tradefair.
#
# Why: obfuscation (frontend/metro/obfuscate-bundle.js) adds a string-array
# rotation pass at startup, lazy RC4 decode on first access per string, and
# control-flow-flattening dispatch overhead (shipped setting). CI machines
# cannot measure that — only a device can. Run this on a low-end device or
# emulator profile against both variants and compare medians before keeping
# obfuscation in production (see docs/SECURITY_AND_SCALING.md §6).
#
# Build the two variants (from frontend/):
#   stock:       unset TF_OBFUSCATE; npx expo export --platform android
#                (or an EAS build from a profile without TF_OBFUSCATE=1)
#   obfuscated:  TF_OBFUSCATE=1 npx expo export --platform android
# Install each release build in turn, then:
#   ./scripts/benchmark-cold-start.sh com.wilson10k.tradefair .MainActivity stock
#   ./scripts/benchmark-cold-start.sh com.wilson10k.tradefair .MainActivity obfuscated
#
# Method: N cold starts via `am start -W` after force-stop; reports the
# activity manager's TotalTime (process start → activity displayed) median,
# min, mean and max. For less noise, disable animations first:
#   adb shell settings put global window_animation_scale 0
#   adb shell settings put global transition_animation_scale 0
#   adb shell settings put global animator_duration_scale 0
# Warm up with 2-3 discarded runs after install (first launch includes
# dex/layout extraction noise on some devices).

set -u

PACKAGE="${1:?usage: benchmark-cold-start.sh <package> [activity] [label] [runs]}"
ACTIVITY="${2:-.MainActivity}"
LABEL="${3:-run}"
RUNS="${4:-15}"

command -v adb >/dev/null || { echo "error: adb not found in PATH" >&2; exit 1; }
adb get-state >/dev/null 2>&1 || { echo "error: no adb device/emulator connected" >&2; exit 1; }

MODEL=$(adb shell getprop ro.product.model | tr -d '\r')
ANDROID=$(adb shell getprop ro.build.version.release | tr -d '\r')
echo "device: $MODEL (Android $ANDROID)  package: $PACKAGE$ACTIVITY  label: $LABEL  runs: $RUNS"

TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT

for _ in $(seq 1 "$RUNS"); do
  adb shell am force-stop "$PACKAGE" >/dev/null 2>&1
  OUT=$(adb shell am start -W -n "$PACKAGE/$ACTIVITY" 2>/dev/null)
  MS=$(printf '%s' "$OUT" | sed -n 's/.*TotalTime: \([0-9][0-9]*\).*/\1/p' | head -1)
  if [ -n "$MS" ]; then
    echo "$MS" >> "$TMP"
  else
    echo "warning: no TotalTime parsed (start failed?)" >&2
  fi
  adb shell input keyevent HOME >/dev/null 2>&1
  sleep 1
done

awk -v label="$LABEL" '
  { v[NR] = $1; s += $1 }
  END {
    n = NR
    if (n == 0) { print "no successful starts"; exit 1 }
    for (i = 1; i <= n; i++)
      for (j = i + 1; j <= n; j++)
        if (v[j] < v[i]) { t = v[i]; v[i] = v[j]; v[j] = t }
    med = (n % 2) ? v[(n + 1) / 2] : (v[n / 2] + v[n / 2 + 1]) / 2
    printf "%s: n=%d median=%dms min=%dms mean=%dms max=%dms\n", label, n, med, v[1], s / n, v[n]
  }' "$TMP"
echo "raw (ms): $(paste -sd' ' "$TMP")"
