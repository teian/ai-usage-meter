#!/usr/bin/env bash
# Build the KDE Store upload archive.
#
# The store expects a .plasmoid/.zip whose root is the contents of
# plasmoid/package (metadata.json at the archive root), not the package
# directory itself.
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
package_dir="$project_dir/plasmoid/package"
dist_dir="$project_dir/dist"

"$project_dir/scripts/bundle.sh"

version=$(python3 -I -c '
import json, sys
with open(sys.argv[1], encoding="utf-8") as handle:
    print(json.load(handle)["KPlugin"]["Version"])
' "$package_dir/metadata.json")

out="$dist_dir/ai-usage-meter-$version.plasmoid"
mkdir -p "$dist_dir"
rm -f "$out"

(cd "$package_dir" && zip -qr "$out" . -x '*.DS_Store' -x '__pycache__/*')

echo "$out"
