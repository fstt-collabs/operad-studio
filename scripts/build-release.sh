#!/usr/bin/env bash
# Build the native release assets.
#
# The frontend is compiled into the Python package so a release is a single
# pure-Python wheel: no Node.js on the user's machine, no separate web server.
#
#   dist/
#     operad_studio-<version>-py3-none-any.whl
#     version.txt
#     SHA256SUMS
#     install.sh
#     install.ps1
#     uninstall.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="$ROOT/dist"
SKIP_WEB=0
SKIP_CHECK=0
PYTHON="${PYTHON:-python3}"
UV="${UV:-uv}"

usage() {
    cat <<'EOF'
Usage: scripts/build-release.sh [options]

Options:
  --skip-web      reuse apps/web/dist instead of rebuilding the frontend
  --skip-check    skip the wheel content assertions
  --out-dir DIR   write release assets to DIR (default: dist)
  -h, --help      show this help
EOF
}

log() {
    printf '==> %s\n' "$*" >&2
}

die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --skip-web) SKIP_WEB=1; shift ;;
        --skip-check) SKIP_CHECK=1; shift ;;
        --out-dir)
            OUT_DIR="${2:?--out-dir needs a value}"
            shift 2
            ;;
        -h | --help)
            usage
            exit 0
            ;;
        *)
            die "unknown option: $1"
            ;;
    esac
done

command -v "$UV" >/dev/null 2>&1 || die "uv was not found. Install uv (https://docs.astral.sh/uv/) or run scripts/install.sh first."
command -v "$PYTHON" >/dev/null 2>&1 || die "$PYTHON was not found"

VERSION="$(
    sed -n 's/^__version__ = "\(.*\)"$/\1/p' \
        "$ROOT/apps/api/src/operad_studio/__init__.py"
)"
[[ -n "$VERSION" ]] || die "could not read __version__ from operad_studio/__init__.py"

run_npm() {
    if command -v npm >/dev/null 2>&1; then
        npm "$@"
    else
        die "Node.js/npm was not found. Install Node.js 22+ or use --skip-web with an existing apps/web/dist."
    fi
}

WEB_DIST="$ROOT/apps/web/dist"
STATIC_DIR="$ROOT/apps/api/src/operad_studio/static"
API_DIST="$ROOT/apps/api/dist"

rm -rf "$STATIC_DIR" "$API_DIST"

if [[ "$SKIP_WEB" -eq 0 ]]; then
    log "Installing web dependencies"
    (
        cd "$ROOT/apps/web"
        run_npm ci --include=dev
    )

    log "Building the web UI"
    (
        cd "$ROOT/apps/web"
        run_npm run build
    )
fi

[[ -f "$WEB_DIST/index.html" ]] || die "apps/web/dist/index.html is missing; run without --skip-web"

log "Bundling the web UI into the Python package"
mkdir -p "$STATIC_DIR"
cp -R "$WEB_DIST/." "$STATIC_DIR/"

log "Building the wheel"
(
    cd "$ROOT/apps/api"
    "$UV" build --wheel --out-dir "$API_DIST"
)

WHEEL_COUNT="$(find "$API_DIST" -maxdepth 1 -name 'operad_studio-*.whl' -print | wc -l | tr -d '[:space:]')"
[[ "$WHEEL_COUNT" == "1" ]] || die "expected one wheel in $API_DIST, found $WHEEL_COUNT"
WHEEL="$(find "$API_DIST" -maxdepth 1 -name 'operad_studio-*.whl' -print -quit)"
WHEEL_NAME="$(basename "$WHEEL")"
EXPECTED_NAME="operad_studio-${VERSION}-py3-none-any.whl"
[[ "$WHEEL_NAME" == "$EXPECTED_NAME" ]] ||
    die "unexpected wheel name: $WHEEL_NAME (installers expect $EXPECTED_NAME)"

if [[ "$SKIP_CHECK" -eq 0 ]]; then
    log "Checking the wheel contents"
    "$PYTHON" - "$WHEEL" "$ROOT/apps/api/src/operad_studio" <<'PY'
import sys
import zipfile
from pathlib import Path

wheel = sys.argv[1]
package = Path(sys.argv[2])
with zipfile.ZipFile(wheel) as archive:
    names = set(archive.namelist())

    required = [
        "operad_studio/api/main.py",
        "operad_studio/cli/main.py",
        "operad_studio/migrations/env.py",
        "operad_studio/migrations/versions/0010_baseline.py",
        "operad_studio/migrations/legacy/0001_initial.py",
        "operad_studio/migrations/legacy/0010_normalize_pipeline_fk.py",
        "operad_studio/static/index.html",
    ]
    required.extend(
        f"operad_studio/{revision.relative_to(package).as_posix()}"
        for directory in ("versions", "legacy")
        for revision in sorted((package / "migrations" / directory).glob("*.py"))
    )
    missing = sorted(set(required) - names)
    if missing:
        sys.exit(f"wheel is missing: {', '.join(missing)}")

    entry = next((name for name in names if name.endswith(".dist-info/entry_points.txt")), None)
    if entry is None:
        sys.exit("wheel is missing entry_points.txt")
    if "operad = operad_studio.cli:main" not in archive.read(entry).decode():
        sys.exit("wheel does not expose the operad console script")
PY
fi

log "Writing release assets"
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"
cp "$WHEEL" "$OUT_DIR/$WHEEL_NAME"
printf '%s\n' "$VERSION" >"$OUT_DIR/version.txt"
cp "$ROOT/scripts/install.sh" "$OUT_DIR/install.sh"
cp "$ROOT/scripts/install.ps1" "$OUT_DIR/install.ps1"
cp "$ROOT/scripts/uninstall.sh" "$OUT_DIR/uninstall.sh"
chmod 0755 "$OUT_DIR/install.sh" "$OUT_DIR/uninstall.sh"

sha256() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        die "no sha256 tool found (sha256sum or shasum)"
    fi
}

(
    cd "$OUT_DIR"
    : >SHA256SUMS
    for asset in "$WHEEL_NAME" version.txt install.sh install.ps1 uninstall.sh; do
        printf '%s  %s\n' "$(sha256 "$asset")" "$asset" >>SHA256SUMS
    done
)

rm -rf "$STATIC_DIR" "$API_DIST"

log "Release $VERSION is ready"
printf '\n'
ls -lh "$OUT_DIR"
printf '\n'
printf 'version  %s\n' "$VERSION"
printf 'wheel    %s\n' "$OUT_DIR/$WHEEL_NAME"
printf 'sums     %s\n' "$OUT_DIR/SHA256SUMS"
