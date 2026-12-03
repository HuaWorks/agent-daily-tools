#!/bin/zsh
set -eu
cd "${0:A:h}"

app="build/Agent Daily Tools.app"
target="$(uname -m)-apple-macos13.0"
mkdir -p build/module-cache
clang -O2 -target "$target" -c Vendor/zstd/zstddeclib.c -o build/zstddeclib.o
swiftc -swift-version 5 -O -target "$target" -module-cache-path "$PWD/build/module-cache" \
    -I Sources/CZstd -Xcc "-I$PWD/Vendor/zstd" Sources/**/*.swift build/zstddeclib.o -o build/QuotaBoard.new

bundle="$app/Contents"
mkdir -p "$bundle/MacOS" "$bundle/Resources"
mv build/QuotaBoard.new "$bundle/MacOS/QuotaBoard"
cp Vendor/zstd/LICENSE "$bundle/Resources/zstd-LICENSE.txt"
cp Info.plist "$bundle/Info.plist"
codesign --force --sign - "$app"
