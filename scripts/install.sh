#!/usr/bin/env bash
# Install or upgrade the applet for the current user.
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
package_dir="$project_dir/plasmoid/package"

"$project_dir/scripts/bundle.sh"

kpackagetool6 --type Plasma/Applet --upgrade "$package_dir" 2>/dev/null || \
  kpackagetool6 --type Plasma/Applet --install "$package_dir"

echo "Installed AI Usage Meter. Add it from Plasma's widget picker."
