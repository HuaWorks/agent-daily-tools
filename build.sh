#!/bin/zsh
set -eu
cd "${0:A:h}"

app="build/Perch.app"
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
helpers=()
for arch in "${architectures[@]}"; do
    target="$arch-apple-macos13.0"
    goarch="$arch"
    [[ "$arch" != x86_64 ]] || goarch=amd64
    helper="build/usage-core-$arch"
    python3 scripts/build-usage-core.py darwin "$goarch" "$helper" build/usage-core-LICENSE.txt
    helpers+=("$helper")
    executable="build/QuotaBoard-$arch"
    swiftc -swift-version 5 -O -target "$target" -module-cache-path "$PWD/build/module-cache" \
        "${swift_flags[@]}" \
        Sources/**/*.swift -o "$executable"
    executables+=("$executable")
done

mkdir -p "$bundle/MacOS" "$bundle/Resources"
lipo -create "${executables[@]}" -output "$bundle/MacOS/QuotaBoard"
lipo -create "${helpers[@]}" -output "$bundle/MacOS/usage-core"
cp build/usage-core-LICENSE.txt "$bundle/Resources/usage-core-LICENSE.txt"
rm -f "$bundle/Resources/zstd-LICENSE.txt"
cp LICENSE "$bundle/Resources/LICENSE.txt"
cp shared/brand/perch.icns shared/brand/perch-menu.png shared/brand/perch.png "$bundle/Resources/"
mkdir -p "$bundle/Resources/ToolIcons"
cp shared/tool-icons/dark/*.png "$bundle/Resources/ToolIcons/"
cp shared/tool-icons/LobeIcons-LICENSE.txt "$bundle/Resources/"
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
    plutil -insert SUVerifyUpdateBeforeExtraction -bool true "$plist"
    plutil -insert SUEnableAutomaticChecks -bool true "$plist"
    plutil -insert SUAutomaticallyUpdate -bool true "$plist"
    version="$framework/Versions/Current"
    sign "$version/Autoupdate"
    sign "$version/Updater.app"
    for service in "$version"/XPCServices/*.xpc; do
        sign "$service"
    done
    sign "$framework"
fi
sign "$bundle/MacOS/usage-core"
sign "$app"
codesign --verify --deep --strict "$app"
