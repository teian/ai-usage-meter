#!/usr/bin/env bash
# Bundle the Python backend into the plasmoid so the applet is self-contained.
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
package_dir="$project_dir/plasmoid/package"

rm -rf "$package_dir/contents/lib" "$package_dir/contents/bin"
mkdir -p "$package_dir/contents/lib" "$package_dir/contents/bin"

cp -R "$project_dir/src/ai_usage_meter" "$package_dir/contents/lib/"
find "$package_dir/contents/lib" -name '__pycache__' -type d -prune -exec rm -rf {} +

cat > "$package_dir/contents/bin/aum" <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec python3 -I -c 'import sys; sys.path.insert(0, sys.argv.pop(1)); from ai_usage_meter.cli import main; raise SystemExit(main(sys.argv[1:]))' "$here/../lib" "$@"
LAUNCHER
chmod 755 "$package_dir/contents/bin/aum"

echo "Bundled backend into $package_dir/contents"
