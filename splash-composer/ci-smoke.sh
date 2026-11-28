#!/usr/bin/env bash
set -euo pipefail
tools="$ANDROID_HOME/build-tools/35.0.0"
sdk="$ANDROID_HOME/cmdline-tools/latest/bin"
image='system-images;android-35;google_apis;x86_64'
if [[ -e /dev/kvm ]]; then sudo chmod a+rw /dev/kvm; fi
"$sdk/sdkmanager" "$image" 'emulator' 'platform-tools' 'build-tools;35.0.0'
echo no | "$sdk/avdmanager" create avd --name splash-smoke --package "$image" --force
keytool -genkeypair -keystore "$RUNNER_TEMP/test.p12" -storetype PKCS12   -storepass android -keypass android -alias test -keyalg RSA -keysize 2048 -validity 30   -dname "CN=Ephemeral unattended device smoke test"
"$tools/apksigner" sign --ks "$RUNNER_TEMP/test.p12" --ks-pass pass:android --out "$RUNNER_TEMP/test.apk" out/Splash-Composer-unsigned.apk
"$tools/apksigner" verify --verbose "$RUNNER_TEMP/test.apk"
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
adb install -r "$RUNNER_TEMP/test.apk"
adb shell svc wifi disable
adb shell svc data disable
adb logcat -c
adb shell am start -W -n garden.uniflora.splash/.SplashActivity
for ((i=0;i<18;i++)); do
  adb shell uiautomator dump /sdcard/splash.xml >/dev/null
  adb pull /sdcard/splash.xml "$RUNNER_TEMP/ui.xml" >/dev/null
  if python3 - "$RUNNER_TEMP/ui.xml" "$RUNNER_TEMP/tap" <<'PY'
import re, sys, xml.etree.ElementTree as E
root=E.parse(sys.argv[1])
def strings(n):
    return (n.get('text','')+' '+n.get('content-desc','')).lower()
labels=' '.join(strings(n) for n in root.iter())
if 'phosphor wake' not in labels: sys.exit(1)
for n in root.iter():
    if 'download wav' in strings(n) and n.get('enabled')=='true':
        coords=list(map(int,re.findall(r'\d+',n.get('bounds',''))))
        if len(coords)==4 and coords[2]>coords[0] and coords[3]>coords[1]:
            open(sys.argv[2],'w').write(f'{(coords[2]+coords[0])//2} {(coords[1]+coords[3])//2}')
            print('PASS: Phosphor Wake rendered with WAV download enabled while offline.')
            break
else: sys.exit(1)
PY
  then break; fi
  sleep 2
done
test -s "$RUNNER_TEMP/tap"
read -r x y < <(cat "$RUNNER_TEMP/tap"; echo)
adb shell input tap "$x" "$y"
for ((i=0;i<10;i++)); do
  if adb shell dumpsys activity activities | grep -iE 'mResumedActivity|topResumedActivity' | grep -i documentsui; then
    printf '%s\n' 'PASS: native document save picker opened from the offline composer.'
    adb shell input keyevent 4
    exit 0
  fi
  sleep 1
done
adb shell dumpsys activity activities | grep -iE 'mResumedActivity|topResumedActivity' || true
adb logcat -d -s AndroidRuntime:E chromium:E | tail -60
exit 1
