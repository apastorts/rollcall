#!/bin/sh
# Runs on the emulator: the tests, then the finished APK as a person would open it.
set -e
gradle --no-daemon connectedDebugAndroidTest
adb install -r app/build/outputs/apk/release/app-release.apk
adb shell am start -W -n au.thegoodson.rollcall/.MainActivity --ez demo true
sleep 25
adb exec-out screencap -p > window-android.png
adb shell pidof au.thegoodson.rollcall
