#!/bin/bash
# Usage: ./build.sh test | test-duo | store      Needs a Mac with Xcode and XcodeGen.
set -euo pipefail
cd "$(dirname "$0")"
PYTHON=3.14-b14
if [ ! -d Python.xcframework ]; then
  curl --fail --silent --show-error --location --retry 3 "https://github.com/beeware/Python-Apple-support/releases/download/$PYTHON/Python-${PYTHON%-*}-iOS-support.${PYTHON#*-}.tar.gz" | tar xz Python.xcframework
fi
# Python labels each of its parts as an app. Apple's upload tools can then mistake one for Rollcall and show no icon.
for LABEL in Python.xcframework/build/*-dylib-Info-template.plist; do plutil -replace CFBundlePackageType -string FMWK "$LABEL"; done
# Python's _ssl and _hashlib contain OpenSSL, and Apple wants OpenSSL's privacy file next to each of them.
for MODULES in Python.xcframework/*/lib-*/python3.*/lib-dynload; do
  for MODULE in _ssl _hashlib; do cp openssl.xcprivacy "$MODULES/$MODULE.xcprivacy"; done
done
python3 ../prepare.py
ROLLCALL_VERSION=$(python3 -c "import json; print(json.load(open('../../desktop/package.json'))['version'])")
export ROLLCALL_VERSION ROLLCALL_BUILD=$(date -u +%Y%m%d%H%M) APPLE_TEAM_ID=${APPLE_TEAM_ID:-}
xcodegen generate --quiet
case "$1" in
  test|test-duo)
    NAME="iPhone 1" TESTS=-skip-testing:RollcallTests/FoldTest
    if [ "$1" = test-duo ]; then
      NAME="iPhone Duo" TESTS=-only-testing:RollcallTests/FoldTest
      # Tests can fold the phone from iOS 27.3 on
      xcrun simctl list runtimes | grep -q "iOS 27\.[3-9]" || xcodebuild -downloadPlatform iOS | tail -1
      RUNTIME=$(xcrun simctl list runtimes -j | python3 -c "import json,sys; print([r['identifier'] for r in json.load(sys.stdin)['runtimes'] if r['isAvailable'] and any(d['name'] == 'iPhone Duo' for d in r['supportedDeviceTypes'])][-1])")
      xcrun simctl list devices "$RUNTIME" 2>/dev/null | grep -q "iPhone Duo" || xcrun simctl create "iPhone Duo" "iPhone Duo" "$RUNTIME"
    fi
    PHONE=$(xcrun simctl list devices available -j | python3 -c "import json,sys; print([d['udid'] for r,l in sorted(json.load(sys.stdin)['devices'].items()) if 'iOS' in r for d in l if d['name'].startswith('$NAME')][-1])")
    xcrun simctl list devices | grep "$PHONE"
    xcrun simctl bootstatus "$PHONE" -b >/dev/null # the first start takes minutes, longer than a test waits
    rm -rf build/test.xcresult
    TEST_RUNNER_SHOT="$PWD/build/window-ios" xcodebuild test -quiet -project Rollcall.xcodeproj -scheme Rollcall -derivedDataPath build/dd -resultBundlePath build/test.xcresult -destination "id=$PHONE" "$TESTS" ARCHS="$(uname -m)" ONLY_ACTIVE_ARCH=YES || {
      xcrun xcresulttool get test-results tests --path build/test.xcresult | grep -B2 -A6 "Failure Message" | cut -c1-6000 || true
      cat build/window-ios-notes.txt 2>/dev/null || true
      echo "--- what the app said"
      xcrun simctl spawn "$PHONE" log show --last 30m --style compact --predicate 'process == "Rollcall" AND (eventMessage CONTAINS[c] "python" OR eventMessage CONTAINS[c] "Traceback" OR eventMessage CONTAINS "Error" OR subsystem == "")' | cut -c1-400 | tail -150 || true
      exit 1
    }
    cat build/window-ios-notes.txt 2>/dev/null || true
    xcrun simctl shutdown all ;; # it would slow down the packaging a lot
  store) # signed with your Apple account, ready for App Store Connect
    : "${APPLE_KEY_FILE:?}" "${APPLE_KEY_ID:?}" "${APPLE_ISSUER_ID:?}" "${APPLE_TEAM_ID:?}"
    # The archive is left unsigned: signing it here would need a registered test phone. The export signs everything.
    xcodebuild archive -quiet -project Rollcall.xcodeproj -scheme Rollcall -destination generic/platform=iOS -derivedDataPath build/dd -archivePath build/Rollcall.xcarchive CODE_SIGNING_ALLOWED=NO
    cat > build/export.plist <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
  <key>method</key><string>app-store-connect</string>
  <key>destination</key><string>export</string>
  <key>signingStyle</key><string>automatic</string>
  <key>teamID</key><string>$APPLE_TEAM_ID</string>
  <key>manageAppVersionAndBuildNumber</key><false/>
</dict></plist>
PLIST
    for TRY in 1 2 3 4; do # Apple's server is slow and sometimes does not answer
      rm -rf build/store
      if xcodebuild -exportArchive -archivePath build/Rollcall.xcarchive -exportOptionsPlist build/export.plist -exportPath build/store \
        -allowProvisioningUpdates -authenticationKeyPath "$APPLE_KEY_FILE" -authenticationKeyID "$APPLE_KEY_ID" -authenticationKeyIssuerID "$APPLE_ISSUER_ID"; then break; fi
      [ "$TRY" -lt 4 ] || exit 1
      echo "Try $TRY did not work, trying again"; sleep 60
    done
    mv build/store/*.ipa "build/store/Rollcall-$ROLLCALL_VERSION-app-store.ipa"
    # Look inside, then let Apple check it the way App Store Connect does.
    rm -rf build/look && unzip -q build/store/*.ipa -d build/look
    PLIST=build/look/Payload/Rollcall.app/Info.plist
    for MODULE in _ssl _hashlib; do plutil -lint "build/look/Payload/Rollcall.app/Frameworks/$MODULE.framework/PrivacyInfo.xcprivacy"; done # Apple's check below misses this one
    echo "SDK $(plutil -extract DTSDKName raw "$PLIST"), icon $(plutil -extract CFBundleIcons.CFBundlePrimaryIcon.CFBundleIconName raw "$PLIST"), build $(plutil -extract CFBundleVersion raw "$PLIST")"
    mkdir -p ~/.appstoreconnect/private_keys && cp "$APPLE_KEY_FILE" ~/.appstoreconnect/private_keys/"AuthKey_$APPLE_KEY_ID.p8"
    xcrun altool --validate-app -f build/store/*.ipa -t ios --apiKey "$APPLE_KEY_ID" --apiIssuer "$APPLE_ISSUER_ID" 2>&1 | tee build/apple.txt
    grep -q "VERIFY SUCCEEDED" build/apple.txt || exit 1 # altool can fail without an error code, and log harmless errors when it works
    if [ "${SEND_TO_APPLE:-}" = true ]; then
      xcrun altool --upload-app -f build/store/*.ipa -t ios --apiKey "$APPLE_KEY_ID" --apiIssuer "$APPLE_ISSUER_ID" 2>&1 | tee build/apple.txt
      grep -q "UPLOAD SUCCEEDED" build/apple.txt || exit 1
    fi ;;
esac
