#!/usr/bin/env bash
set -euo pipefail
tools="$ANDROID_HOME/build-tools/35.0.0"
sdk="$ANDROID_HOME/cmdline-tools/latest/bin"
image='system-images;android-35;google_apis;x86_64'
if [[ -e /dev/kvm ]]; then sudo chmod a+rw /dev/kvm; fi
"$sdk/sdkmanager" "$image" 'emulator' 'platform-tools' 'build-tools;35.0.0'
echo no | "$sdk/avdmanager" create avd --name splash-smoke --package "$image" --force
test_apk=dist/Splash-Composer-Android.apk
echo '3789b928bd2d1ecc136e826a05d54a353190f0ee4ee39605094d86d62481f05c  dist/Splash-Composer-Android.apk' | sha256sum --check
"$tools/apksigner" verify --verbose "$test_apk"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
"$ANDROID_HOME/emulator/emulator" -avd splash-smoke -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect -memory 2048 >"$RUNNER_TEMP/emulator.log" 2>&1 &
emulator_pid=$!
trap 'kill "$emulator_pid" 2>/dev/null || true' EXIT
timeout 240 adb wait-for-device
for ((i=0;i<90;i++)); do
  if [[ "$(adb shell getprop sys.boot_completed | tr -d '\r')" == "1" ]]; then break; fi
  sleep 2
done
adb shell wm size 1080x2200
adb shell wm density 280
adb shell input keyevent 82
adb shell settings put global window_animation_scale 0
adb shell settings put global transition_animation_scale 0
adb shell settings put global animator_duration_scale 0
adb install -r "$test_apk"
adb shell svc wifi disable
adb shell svc data disable
adb logcat -c
adb shell am start -W -n garden.uniflora.splash/.SplashActivity
python3 ci-device.py
