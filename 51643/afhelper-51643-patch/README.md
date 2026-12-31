# af-helper patch for JODU51643

The Sercomm 51643 exposes GATT service `ca77` with `ca78`/`ca7a` but **no 0x2902 CCCD**
on `ca7a`. Stock af-helper treats the missing descriptor as fatal ("missing characteristics").
This patch drops that requirement and falls back to af-helper's own direct-read path.

Apply:

    git clone https://github.com/wpfyorg/af-helper
    cd af-helper
    git apply /path/to/OduBleSession.java.patch   # or apply the two edits by hand
    echo "sdk.dir=$ANDROID_HOME" > local.properties
    ./gradlew :bleapp:assembleDebug

Install: uninstall the release APK first (`adb uninstall io.github.wpfyorg.afhelper`),
then `adb install bleapp/build/outputs/apk/debug/bleapp-debug.apk`.

Built and verified working 2026-12-07 — full flow completes: pair, PAN read, WebUI enable.
