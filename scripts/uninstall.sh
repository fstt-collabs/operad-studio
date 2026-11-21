#!/usr/bin/env bash
# Remove an Operad Studio release install.
#
# Only paths recorded in the install marker and the launcher are touched.
# User data is kept unless --data is passed.
set -euo pipefail

APP_NAME="operad-studio"
APP_HOME="${OPERAD_STUDIO_HOME:-}"
BIN_DIR="${OPERAD_BIN_DIR:-}"
PURGE_DATA=0
YES=0
DRY_RUN=0

usage() {
    cat <<'EOF'
Usage: uninstall.sh [options]

  --home DIR     app home to remove (default: OPERAD_STUDIO_HOME or platform data dir)
  --bin-dir DIR  launcher directory (default: OPERAD_BIN_DIR or ~/.local/bin)
  --data         also remove local data (projects, models, outputs, logs, config)
  --yes          skip the confirmation prompt
  --dry-run      print what would be removed and exit
  -h, --help     show this help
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
        --home)
            APP_HOME="${2:?--home needs a value}"
            shift 2
            ;;
        --bin-dir)
            BIN_DIR="${2:?--bin-dir needs a value}"
            shift 2
            ;;
        --data)
            PURGE_DATA=1
            shift
            ;;
        --yes)
            YES=1
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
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

default_home() {
    case "$(uname -s)" in
        Darwin) printf '%s/Library/Application Support/%s\n' "$HOME" "$APP_NAME" ;;
        *) printf '%s/%s\n' "${XDG_DATA_HOME:-$HOME/.local/share}" "$APP_NAME" ;;
    esac
}

[[ -n "$APP_HOME" ]] || APP_HOME="$(default_home)"
[[ -n "$BIN_DIR" ]] || BIN_DIR="$HOME/.local/bin"

# Refuse anything that is not a concrete subdirectory. Resolve symlinks so a
# symlinked home cannot redirect a removal somewhere else.
[[ "$APP_HOME" == /* ]] || die "app home must be an absolute path: '$APP_HOME'"
[[ "$APP_HOME" != "/" && "$APP_HOME" != "$HOME" ]] ||
    die "refusing to use / or $HOME as the app home"
[[ -d "$APP_HOME" ]] || die "no app home at $APP_HOME"
APP_HOME="$(cd -P -- "$APP_HOME" && pwd)"
[[ "$BIN_DIR" != "/" && "$BIN_DIR" != "$HOME" ]] ||
    die "refusing to use / or $HOME as the launcher directory"
[[ -d "$BIN_DIR" ]] || die "no launcher directory at $BIN_DIR"
BIN_DIR="$(cd -P -- "$BIN_DIR" && pwd)"

marker="$APP_HOME/.operad-studio-install"
[[ -f "$marker" ]] || die "no install marker at $marker; refusing to remove $APP_HOME"
mode="$(sed -n 's/^mode=//p' "$marker" | head -n 1)"

launcher="$BIN_DIR/operad"
if [[ -f "$launcher" ]] && grep -Fq "$APP_HOME" "$launcher"; then
    launcher_exists=1
else
    launcher_exists=0
fi

if [[ "$mode" != "release" ]]; then
    if [[ "$launcher_exists" -eq 1 ]]; then
        log "Removing source-checkout launcher $launcher"
        [[ "$DRY_RUN" -eq 1 ]] || rm -f -- "$launcher"
    fi
    cat <<EOF

This is a source-checkout install. The checkout and its .venv were left alone.
Remove the checkout and run 'just down -v' yourself if you no longer need them.
EOF
    exit 0
fi

# Every removal is an exact, known child of the validated app home.
safe_remove() {
    local target="$1"
    [[ "$target" == "$APP_HOME/"* ]] ||
        die "refusing to remove a path outside the app home: '$target'"
    [[ -n "${target#"$APP_HOME/"}" ]] ||
        die "refusing to remove the app home itself"
    if [[ "$DRY_RUN" -eq 1 ]]; then
        printf 'would remove %s\n' "$target"
    else
        log "Removing $target"
        rm -rf -- "$target"
    fi
}

targets=("$APP_HOME/app" "$APP_HOME/tools" "$APP_HOME/cache")
if [[ "$PURGE_DATA" -eq 1 ]]; then
    targets+=(
        "$APP_HOME/data"
        "$APP_HOME/projects"
        "$APP_HOME/models"
        "$APP_HOME/outputs"
        "$APP_HOME/logs"
        "$APP_HOME/config"
    )
fi

printf 'Operad Studio install at %s\n' "$APP_HOME"
printf '  %s\n' "${targets[@]}"
if [[ "$launcher_exists" -eq 1 ]]; then
    printf '  %s\n' "$launcher"
fi
if [[ "$PURGE_DATA" -eq 0 ]]; then
    printf '(local data is kept; pass --data to remove it)\n'
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
    exit 0
fi

if [[ "$YES" -eq 0 ]]; then
    [[ -t 0 ]] || die "not a terminal; pass --yes to confirm"
    read -r -p "Remove these paths? [y/N] " reply
    [[ "$reply" == "y" || "$reply" == "Y" ]] || die "aborted"
fi

for target in "${targets[@]}"; do
    if [[ -e "$target" || -L "$target" ]]; then
        safe_remove "$target"
    fi
done

if [[ "$launcher_exists" -eq 1 ]]; then
    log "Removing $launcher"
    rm -f -- "$launcher"
fi

rm -f -- "$marker"
rmdir -- "$APP_HOME" 2>/dev/null || true

cat <<EOF

Operad Studio uninstalled.
EOF
