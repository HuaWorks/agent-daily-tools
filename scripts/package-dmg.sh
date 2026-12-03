#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

output=${1:?Pass an output path for the disk image}
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
ditto 'build/Agent Daily Tools.app' "$stage/Agent Daily Tools.app"
ln -s /Applications "$stage/Applications"
mkdir -p "$(dirname "$output")"
hdiutil create -ov -format UDZO -volname 'Agent Daily Tools' -srcfolder "$stage" "$output"
