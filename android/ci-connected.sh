#!/usr/bin/env bash
set -uo pipefail
# Only synthetic content is exercised; no real model key is passed to this job.
adb logcat -c
adb logcat -v threadtime > android-logcat.txt 2>&1 &
log_pid=$!
cleanup() {
  mkdir -p android/app/build/reports/androidTests/synthetic-diagnostics
  adb pull /sdcard/Android/data/org.jevchat.mobile/files/synthetic-diagnostics/. android/app/build/reports/androidTests/synthetic-diagnostics/ || true
  adb shell dumpsys media_projection > android-device-state.txt 2>&1 || true
  adb shell dumpsys activity services org.jevchat.mobile >> android-device-state.txt 2>&1 || true
  kill "$log_pid" 2>/dev/null || true
}
trap cleanup EXIT
gradle -p android --no-daemon --stacktrace :app:connectedDebugAndroidTest 2>&1 | tee android-device.log
result=${PIPESTATUS[0]}
exit "$result"