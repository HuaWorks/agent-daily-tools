#!/bin/zsh
set -eu
cd "${0:A:h}"

app="build/Agent Daily Tools.app"
bundle="$app/Contents"
architectures=("$(uname -m)")
if [[ ${DAILYTOOLS_UNIVERSAL:-0} == 1 ]]; then
    architectures=(arm64 x86_64)
fi

sparkle="${DAILYTOOLS_SPARKLE_DIR:-}"
identity="${DAILYTOOLS_SIGNING_IDENTITY:--}"
swift_flags=()
if [[ -n "$sparkle" ]]; then
    : "${DAILYTOOLS_SPARKLE_PUBLIC_KEY:?Missing Sparkle public key}"
    frameworks="$sparkle/Sparkle.xcframework/macos-arm64_x86_64"
    test -d "$frameworks/Sparkle.framework"
    swift_flags=(-F "$frameworks" -Xlinker -rpath -Xlinker @executable_path/../Frameworks)
fi

mkdir -p build/module-cache
executables=()
for arch in "${architectures[@]}"; do
    target="$arch-apple-macos13.0"
    clang -O2 -target "$target" -c Vendor/zstd/zstddeclib.c -o "build/zstddeclib-$arch.o"
    executable="build/QuotaBoard-$arch"
    swiftc -swift-version 5 -O -target "$target" -module-cache-path "$PWD/build/module-cache" \
        -I Sources/CZstd -Xcc "-I$PWD/Vendor/zstd" "${swift_flags[@]}" \
        Sources/**/*.swift "build/zstddeclib-$arch.o" -o "$executable"
    executables+=("$executable")
done

mkdir -p "$bundle/MacOS" "$bundle/Resources"
lipo -create "${executables[@]}" -output "$bundle/MacOS/QuotaBoard"
cp Vendor/zstd/LICENSE "$bundle/Resources/zstd-LICENSE.txt"
cp LICENSE "$bundle/Resources/LICENSE.txt"
plist="$bundle/Info.plist"
cp Info.plist "$plist"
if [[ -n ${DAILYTOOLS_VERSION:-} ]]; then
    plutil -replace CFBundleVersion -string "$DAILYTOOLS_VERSION" "$plist"
    plutil -replace CFBundleShortVersionString -string "$DAILYTOOLS_VERSION" "$plist"
fi

sign_flags=()
if [[ "$identity" != - ]]; then
    sign_flags=(--options runtime --timestamp)
fi
sign() {
    codesign --force --sign "$identity" "${sign_flags[@]}" "$1"
}

rm -rf "$bundle/Frameworks"
rm -f "$bundle/Resources/Sparkle-LICENSE.txt"
if [[ -n "$sparkle" ]]; then
    framework="$bundle/Frameworks/Sparkle.framework"
    ditto "$frameworks/Sparkle.framework" "$framework"
    cp "$sparkle/LICENSE" "$bundle/Resources/Sparkle-LICENSE.txt"
    plutil -insert SUFeedURL -string 'https://github.com/HuaWorks/agent-daily-tools/releases/latest/download/appcast.xml' "$plist"
    plutil -insert SUPublicEDKey -string "$DAILYTOOLS_SPARKLE_PUBLIC_KEY" "$plist"
    plutil -insert SURequireSignedFeed -bool true "$plist"
    plutil -insert SUEnableAutomaticChecks -bool false "$plist"
    version="$framework/Versions/Current"
    sign "$version/Autoupdate"
    sign "$version/Updater.app"
    for service in "$version"/XPCServices/*.xpc; do
        sign "$service"
    done
    sign "$framework"
fi
sign "$app"
codesign --verify --deep --strict "$app"
