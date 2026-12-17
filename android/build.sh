#!/usr/bin/env bash
# Собирает HelixControl.apk без Gradle: aapt2 → javac → d8 → zipalign → apksigner.
# Нужны JDK 17+, Android SDK (build-tools 34.0.0 и platforms/android-34).
# SDK ищется в $ANDROID_SDK_ROOT, иначе в ~/android-sdk.
set -u
cd "$(dirname "$0")"

SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-$HOME/android-sdk}}"
BT="$SDK/build-tools/35.0.0"
PLATFORM="$SDK/platforms/android-34/android.jar"
OUT="build"
APK="HelixControl.apk"

for tool in "$BT/aapt2" "$BT/d8" "$BT/zipalign" "$BT/apksigner" "$PLATFORM"; do
  [ -e "$tool" ] || { echo "нет $tool — поставь Android SDK build-tools 34 и platform android-34"; exit 1; }
done

rm -rf "$OUT"
mkdir -p "$OUT/gen" "$OUT/classes" "$OUT/dex"

echo "1/6 ресурсы"
"$BT/aapt2" compile --dir res -o "$OUT/res.zip" || exit 1

echo "2/6 манифест"
"$BT/aapt2" link -o "$OUT/unsigned.apk" \
  -I "$PLATFORM" \
  --manifest AndroidManifest.xml \
  "$OUT/res.zip" \
  --java "$OUT/gen" \
  --min-sdk-version 23 --target-sdk-version 33 \
  --version-code 1 --version-name 1.0 || exit 1

echo "3/6 java"
javac -nowarn --release 11 -classpath "$PLATFORM" \
  -d "$OUT/classes" $(find src "$OUT/gen" -name '*.java') || exit 1

echo "4/6 dex"
"$BT/d8" --lib "$PLATFORM" --min-api 23 --release --output "$OUT/dex" \
  $(find "$OUT/classes" -name '*.class') || exit 1

echo "5/6 упаковка"
cp "$OUT/unsigned.apk" "$OUT/app.apk"
python3 - "$OUT/app.apk" "$OUT/dex/classes.dex" <<'PY' || exit 1
import sys, zipfile
apk, dex = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(apk, "a", zipfile.ZIP_DEFLATED) as z:
    z.write(dex, "classes.dex")
print("classes.dex внутри apk")
PY

"$BT/zipalign" -f -p 4 "$OUT/app.apk" "$OUT/aligned.apk" || exit 1

echo "6/6 подпись"
if [ ! -f keystore.jks ]; then
  keytool -genkeypair -keystore keystore.jks -alias helix -keyalg RSA -keysize 2048 \
    -validity 10000 -storepass helixcontrol -keypass helixcontrol \
    -dname "CN=Helix Control, O=Helix, C=RU" >/dev/null 2>&1 || exit 1
  echo "создан новый ключ подписи keystore.jks"
fi
"$BT/apksigner" sign --ks keystore.jks --ks-pass pass:helixcontrol \
  --key-pass pass:helixcontrol --out "$APK" "$OUT/aligned.apk" || exit 1
"$BT/apksigner" verify --print-certs "$APK" | head -3

ls -lh "$APK"
echo "готово: android/$APK"
