#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

output=${1:?Pass an output path for the disk image}
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
ditto 'build/Perch.app' "$stage/Perch.app"
ln -s /Applications "$stage/Applications"
mkdir -p "$(dirname "$output")"
hdiutil create -ov -format UDZO -volname '栖台 Perch' -srcfolder "$stage" "$output"
