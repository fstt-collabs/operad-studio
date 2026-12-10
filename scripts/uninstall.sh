#!/usr/bin/env bash
# Source checkout entry point. The release builder embeds the same worker here.
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
exec bash "$script_dir/install.sh" uninstall "$@"
