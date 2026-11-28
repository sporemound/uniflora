#!/usr/bin/env bash
set -euo pipefail
tools="$ANDROID_HOME/build-tools/35.0.0"
sdk="$ANDROID_HOME/cmdline-tools/latest/bin"
image='system-images;android-35;google_apis;x86_64'
# The headless Android emulator still loads Qt/X11 and ALSA shared libraries.
sudo apt-get -qq update
sudo apt-get -qq install -y libpulse0 libgl1 libnss3 libx11-xcb1 libxcb-cursor0 libxcomposite1 libxi6 libxrender1 libxtst6 libxkbcommon-x11-0 libxcb-xinerama0 libasound2t64
export ANDROID_AVD_HOME="$RUNNER_TEMP/splash-avds"
mkdir -p "$ANDROID_AVD_HOME"
if (( $(df -Pk "$ANDROID_AVD_HOME" | awk 'NR==2 {print $4}') < 13000000 )); then
  # The hosted runner's unused NDKs share the emulator data partition.
  sudo rm -rf "$ANDROID_HOME/ndk"
fi
df -h "$ANDROID_AVD_HOME"
if [[ -e /dev/kvm ]]; then sudo chmod a+rw /dev/kvm; fi
"$sdk/sdkmanager" "$image" 'emulator' 'platform-tools' 'build-tools;35.0.0'
echo no | "$sdk/avdmanager" create avd --name splash-smoke --package "$image" --force
test_apk=dist/Splash-Composer-Android.apk
(cd dist && sha256sum --check Splash-Composer-Android.sha256)
echo '3789b928bd2d1ecc136e826a05d54a353190f0ee4ee39605094d86d62481f05c  ci-fixtures/Splash-Composer-v1.apk' | sha256sum --check
"$tools/apksigner" verify --verbose "$test_apk"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
emulator="$ANDROID_HOME/emulator/emulator"
"$emulator" -list-avds
"$emulator" -accel-check
"$emulator" -version
adb start-server
"$emulator" -avd splash-smoke -no-window -no-audio -no-boot-anim -no-snapshot -gpu software -feature -Vulkan -memory 3072 -partition-size 2048 >"$RUNNER_TEMP/emulator.log" 2>&1 &
emulator_pid=$!
cleanup() {
  local result=$?
  if (( result != 0 )); then
    tail -120 "$RUNNER_TEMP/emulator.log" || true
    adb devices -l || true
    adb logcat -d -s AndroidRuntime:E chromium:E 2>/dev/null | tail -100 || true
  fi
  kill "$emulator_pid" 2>/dev/null || true
}
trap cleanup EXIT
for ((i=0;i<120;i++)); do
  if ! kill -0 "$emulator_pid" 2>/dev/null; then
    echo "Emulator terminated during boot."
    exit 1
  fi
  if [[ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == "1" ]]; then break; fi
  if (( i % 15 == 0 )); then tail -12 "$RUNNER_TEMP/emulator.log"; fi
  sleep 2
done
test "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1
adb shell wm size 1080x1920
adb shell wm density 280
adb shell settings put global hide_error_dialogs 1
adb shell settings put secure show_ime_with_hard_keyboard 0
adb shell input keyevent 82
adb shell settings put global window_animation_scale 0
adb shell settings put global transition_animation_scale 0
adb shell settings put global animator_duration_scale 0
adb install ci-fixtures/Splash-Composer-v1.apk
adb shell dumpsys package garden.uniflora.splash | awk '/versionCode|versionName/'
adb shell cmd package list packages -U garden.uniflora.splash > "$RUNNER_TEMP/pre-update-uid"
adb install -r ci-fixtures/Splash-Composer-v110.apk
adb shell dumpsys package garden.uniflora.splash | grep -F 'versionName=1.1.0'
adb install -r ci-fixtures/Splash-Composer-v111.apk
adb shell dumpsys package garden.uniflora.splash | grep -F 'versionName=1.1.1'
adb install -r "$test_apk"
adb shell cmd package list packages -U garden.uniflora.splash > "$RUNNER_TEMP/post-update-uid"
cmp "$RUNNER_TEMP/pre-update-uid" "$RUNNER_TEMP/post-update-uid"
adb shell dumpsys package garden.uniflora.splash | grep -F 'versionName=1.2.0'
for fixture in Maximum.splash.json PacketWet.splash.json PacketDry.splash.json; do
  adb push "ci-fixtures/$fixture" "/sdcard/Download/$fixture"
  adb shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d "file:///sdcard/Download/$fixture"
done
adb shell svc wifi disable
adb shell svc data disable
adb logcat -c
adb shell am start -W -n garden.uniflora.splash/.SplashActivity
python3 ci-device.py
