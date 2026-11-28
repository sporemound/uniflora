#!/usr/bin/env bash
set -euo pipefail
: "${ANDROID_HOME:?Android SDK is required}"
sdk=35
tools="$ANDROID_HOME/build-tools/35.0.0"
platform="$ANDROID_HOME/platforms/android-$sdk/android.jar"
if [[ ! -x "$tools/aapt2" || ! -f "$platform" ]]; then
  "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" "platforms;android-$sdk" 'build-tools;35.0.0'
fi
mkdir -p build/classes build/dex build/assets out
python3 - <<'PY'
from pathlib import Path
manifest=Path('android/src/main/AndroidManifest.xml').read_text()
if 'package=' not in manifest.partition('>')[2].split('>',1)[0]:
    manifest=manifest.replace('<manifest ', '<manifest package="garden.uniflora.splash" ',1)
Path('build/manifest.xml').write_text(manifest)
PY
cp dist/Splash-Composer.html build/assets/
"$tools/aapt2" compile --dir android/src/main/res -o build/resources.zip
"$tools/aapt2" link --manifest build/manifest.xml -I "$platform" --min-sdk-version 26 --target-sdk-version 35 --version-code 4 --version-name 1.2.0 -A build/assets -o build/package.apk build/resources.zip
mapfile -t sources < <(find android/src/main/java -name '*.java')
javac --release 8 -classpath "$platform" -d build/classes "${sources[@]}"
jar cf build/host.jar -C build/classes .
"$tools/d8" --release --min-api 26 --lib "$platform" --output build/dex build/host.jar
(cd build/dex && zip -q -0 ../package.apk classes.dex)
"$tools/zipalign" -f 4 build/package.apk out/Splash-Composer-unsigned.apk
"$tools/zipalign" -c 4 out/Splash-Composer-unsigned.apk
"$tools/aapt" dump badging out/Splash-Composer-unsigned.apk | awk '/^package:|^sdkVersion:|^targetSdkVersion:|^launchable-activity:|^uses-permission:/'
unzip -tq out/Splash-Composer-unsigned.apk
sha256sum out/Splash-Composer-unsigned.apk
