#!/usr/bin/env bash
# Install Operad Studio.
#
# Two modes, selected automatically:
#   * source  - run from a checkout: create .venv, build the UI, write a launcher
#   * release - run standalone (or with --release): download a release wheel and
#               install it into a self-contained app home using uv-managed Python
#
# The release asset with the same name is the user-facing installer.
set -euo pipefail

APP_NAME="operad-studio"
REPO="${OPERAD_STUDIO_REPO:-fstt-collabs/operad-studio}"
UV_VERSION="${UV_VERSION:-0.13.6}"
PYTHON_VERSION="${OPERAD_STUDIO_PYTHON:-3.14}"

MODE="auto"
APP_HOME="${OPERAD_STUDIO_HOME:-}"
BIN_DIR="${OPERAD_BIN_DIR:-}"
VERSION="${OPERAD_STUDIO_VERSION:-}"
WHEEL="${OPERAD_STUDIO_WHEEL:-}"
SKIP_WEB=0
SKIP_MIGRATE=0
FORCE=0
SKIP_CHECKSUM=0
RESET=0
BACKUP=0
NON_INTERACTIVE="${OPERAD_STUDIO_NONINTERACTIVE:-0}"
INCOMPATIBLE_DATABASE=3

usage() {
    cat <<'EOF'
Usage: install.sh [options]

Source checkout (default when run from this repository):
  ./scripts/install.sh [--home DIR] [--bin-dir DIR]
                       [--skip-web] [--skip-migrate | --reset] [--force]

Release install (default when run standalone):
  ./install.sh [--version VERSION] [--home DIR] [--bin-dir DIR]
               [--wheel FILE] [--skip-checksum] [--skip-migrate | --reset]

Options:
  --source          force source-checkout mode
  --release         force release-install mode
  --version VERSION install a specific version instead of the latest
  --wheel FILE      use a local wheel (useful for testing a release)
  --home DIR        app data directory (default: platform data dir)
  --bin-dir DIR     where to write the `operad` launcher (default: ~/.local/bin)
  --skip-web        do not build the web UI (source mode)
  --skip-migrate    do not apply database migrations
  --reset           rebuild the installation and delete local projects, data,
                   models and outputs
  --backup          create a .bak.zip before resetting (requires --reset)
  --non-interactive
                   do not prompt if an existing database blocks installation
  --force           rebuild the web UI even if dist/ exists (source mode)
  --skip-checksum   do not verify the downloaded wheel
  -h, --help        show this help
EOF
}

log() {
    printf '==> %s\n' "$*" >&2
}

die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}

# Every removal in this script goes through safe_rm_rf. An empty or "/" target
# must never reach `rm -rf`, even if a variable is malformed.
safe_rm_rf() {
    local target="${1-}"
    [[ -n "$target" ]] || die "refusing to remove an empty path"
    [[ "$target" != "/" && "$target" != "." && "$target" != ".." ]] ||
        die "refusing to remove '$target'"
    [[ "$target" == /* ]] || die "refusing to remove relative path '$target'"
    [[ "$target" != "$HOME" ]] || die "refusing to remove the home directory"
    rm -rf -- "$target"
}

# Reject directories that could make an install (or later uninstall) unsafe.
validate_target_dir() {
    local label="$1" value="$2"
    [[ -n "$value" ]] || die "$label is empty"
    [[ "$value" == /* ]] || die "$label must be an absolute path: '$value'"
    [[ "$value" != "/" && "$value" != "$HOME" ]] ||
        die "$label must not be / or $HOME: '$value'"
}

write_marker() {
    local mode="$1" version="${2-}"
    mkdir -p "$APP_HOME"
    {
        printf 'mode=%s\n' "$mode"
        [[ -z "$version" ]] || printf 'version=%s\n' "$version"
        if [[ "$mode" == release ]]; then
            printf 'bin=%s\nrepo=%s\n' "$BIN_DIR" "$REPO"
        fi
    } >"$APP_HOME/.operad-studio-install"
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --source)
                MODE="source"
                shift
                ;;
            --release)
                MODE="release"
                shift
                ;;
            --version)
                VERSION="${2:?--version needs a value}"
                shift 2
                ;;
            --wheel)
                WHEEL="${2:?--wheel needs a value}"
                shift 2
                ;;
            --home)
                APP_HOME="${2:?--home needs a value}"
                shift 2
                ;;
            --bin-dir)
                BIN_DIR="${2:?--bin-dir needs a value}"
                shift 2
                ;;
            --skip-web)
                SKIP_WEB=1
                shift
                ;;
            --skip-migrate)
                SKIP_MIGRATE=1
                shift
                ;;
            --force)
                FORCE=1
                shift
                ;;
            --skip-checksum)
                SKIP_CHECKSUM=1
                shift
                ;;
            --reset)
                RESET=1
                shift
                ;;
            --backup)
                BACKUP=1
                shift
                ;;
            --non-interactive)
                NON_INTERACTIVE=1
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
}

default_home() {
    case "$(uname -s)" in
        Darwin) printf '%s/Library/Application Support/%s\n' "$HOME" "$APP_NAME" ;;
        *) printf '%s/%s\n' "${XDG_DATA_HOME:-$HOME/.local/share}" "$APP_NAME" ;;
    esac
}

sha256() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        die "no sha256 tool found (sha256sum or shasum)"
    fi
}

detect_repo_root() {
    local source="${BASH_SOURCE[0]:-}"
    [[ -n "$source" && -f "$source" ]] || return 1
    local dir
    dir="$(cd "$(dirname "$source")" && pwd)"
    local candidate
    candidate="$(cd "$dir/.." && pwd)"
    [[ -f "$candidate/apps/api/pyproject.toml" ]] || return 1
    printf '%s\n' "$candidate"
}

ensure_uv() {
    local uv_bin
    uv_bin="$(command -v uv || true)"
    if [[ -n "$uv_bin" ]]; then
        printf '%s\n' "$uv_bin"
        return
    fi

    uv_bin="$APP_HOME/tools/uv"
    if [[ -x "$uv_bin" ]]; then
        printf '%s\n' "$uv_bin"
        return
    fi

    local os arch target
    os="$(uname -s)"
    arch="$(uname -m)"
    case "$os-$arch" in
        Linux-x86_64) target="x86_64-unknown-linux-gnu" ;;
        Linux-aarch64 | Linux-arm64) target="aarch64-unknown-linux-gnu" ;;
        Darwin-x86_64) target="x86_64-apple-darwin" ;;
        Darwin-arm64) target="aarch64-apple-darwin" ;;
        *) die "unsupported platform: $os $arch" ;;
    esac

    log "Downloading uv $UV_VERSION for $target"
    local tmp
    tmp="$(mktemp -d)"
    curl -q -fsSL \
        "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-${target}.tar.gz" \
        | tar -xz -C "$tmp" --strip-components=1
    install -m 0755 "$tmp/uv" "$uv_bin"
    safe_rm_rf "$tmp"
    printf '%s\n' "$uv_bin"
}

npm_available() {
    command -v npm >/dev/null 2>&1
}

run_npm() {
    if command -v npm >/dev/null 2>&1; then
        npm "$@"
    else
        die "Node.js/npm was not found. Install Node.js 22+ or use the Docker dev environment."
    fi
}

lock_install() {
    local python="$1" lock="$2"
    # The installer retains fd 9 after Python acquires the lock.
    exec 9>>"$lock"
    "$python" -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)' 2>/dev/null ||
        die "another installation is in progress or the install lock could not be acquired"
}

apply_migrations() {
    local python="$1" reset="$2" backup="$3"
    local args=(-m operad_studio.migrations)
    log "Applying database migrations"
    if [[ "$reset" -eq 1 ]]; then args+=(--reset-data); fi
    if [[ "$backup" -eq 1 ]]; then args+=(--backup); fi
    OPERAD_STUDIO_HOME="$APP_HOME" "$python" "${args[@]}" >/dev/null
}

confirm_reset() {
    [[ "$1" -eq "$INCOMPATIBLE_DATABASE" && "$2" -eq 0 && "$NON_INTERACTIVE" != 1 ]] ||
        return 1
    { exec 8<>/dev/tty; } 2>/dev/null || return 1
    printf '\nReset and reinstall Operad Studio in "%s"?\n' "$APP_HOME" >&8
    printf '%s\n' \
        'A reset deletes local projects, datasets, models and outputs.' \
        '  1) Create a backup ZIP, then reset and reinstall' \
        '  2) Reset and reinstall without a backup' \
        '  Enter) Keep data and stop' >&8
    printf 'Choose [1/2/Enter]: ' >&8
    local answer
    read -r answer <&8 || answer=
    exec 8>&-
    case "$answer" in
        1) printf '1\n' ;;
        2) printf '0\n' ;;
        *) return 1 ;;
    esac
}

finish_source_reset() {
    local status="$1" venv="$2" backup="$3"
    if [[ "$status" -ne 0 ]]; then
        safe_rm_rf "$venv"
        if [[ -e "$backup/venv" || -L "$backup/venv" ]]; then
            mv "$backup/venv" "$venv" ||
                die "could not restore the previous environment; it remains in $backup"
        fi
    fi
    safe_rm_rf "$backup" || log "Could not remove environment backup: $backup"
}

install_source() (
    local repo_root="$1"
    local source_reset="${2:-$RESET}" source_backup="${3:-$BACKUP}"
    local uv
    uv="$(ensure_uv)"

    export UV_PROJECT_ENVIRONMENT="$repo_root/apps/api/.venv"
    local bootstrap
    if ! bootstrap="$("$uv" python find --no-project)"; then
        "$uv" python install "$PYTHON_VERSION"
        bootstrap="$("$uv" python find --no-project "$PYTHON_VERSION")"
    fi
    lock_install "$bootstrap" "$repo_root/apps/api/.venv-install-lock"

    local venv="$UV_PROJECT_ENVIRONMENT" backup
    if [[ "$source_reset" -eq 1 ]]; then
        backup="$(mktemp -d "$repo_root/apps/api/.venv-before-reset.XXXXXX")"
        if [[ -e "$venv" || -L "$venv" ]]; then
            if ! mv "$venv" "$backup/venv"; then
                rmdir "$backup"
                die "could not move the existing environment; stop Studio and retry"
            fi
        fi
        trap 'finish_source_reset "$?" "$venv" "$backup"' EXIT
    fi

    log "Syncing the Python environment"
    (
        cd "$repo_root/apps/api"
        "$uv" sync --frozen
    )

    if [[ "$SKIP_WEB" -eq 0 ]]; then
        local dist="$repo_root/apps/web/dist"
        if [[ "$FORCE" -eq 1 || "$source_reset" -eq 1 || ! -f "$dist/index.html" ]]; then
            if [[ -n "${OPERAD_STUDIO_WEB_DIST_URL:-}" ]]; then
                log "Downloading the prebuilt web UI"
                local tmp
                tmp="$(mktemp -d)"
                curl -fsSL "$OPERAD_STUDIO_WEB_DIST_URL" -o "$tmp/web.tar.gz"
                mkdir -p "$dist"
                tar -xzf "$tmp/web.tar.gz" -C "$dist" --strip-components=1
                safe_rm_rf "$tmp"
            elif npm_available; then
                log "Installing and building the web UI"
                (
                    cd "$repo_root/apps/web"
                    run_npm ci --include=dev
                    run_npm run build
                )
            else
                die "the web UI is not built and Node.js/npm was not found. Install Node.js 22+, set OPERAD_STUDIO_WEB_DIST_URL, or use Docker."
            fi
        fi
    fi

    if [[ "$SKIP_MIGRATE" -eq 0 ]]; then
        local status=0
        apply_migrations "$venv/bin/python" "$source_reset" "$source_backup" || status=$?
        if [[ "$status" -ne 0 ]]; then
            if source_backup="$(confirm_reset "$status" "$source_reset")"; then
                exec 9>&-
                install_source "$repo_root" 1 "$source_backup"
                return
            fi
            die "database migration failed"
        fi
    fi
    if [[ "$source_reset" -eq 1 ]]; then
        finish_source_reset 0 "$venv" "$backup"
        trap - EXIT
    fi

    local launcher="$BIN_DIR/operad"
    cat >"$launcher" <<EOF
#!/usr/bin/env sh
set -eu
export OPERAD_STUDIO_HOME="\${OPERAD_STUDIO_HOME:-$APP_HOME}"
export OPERAD_STUDIO_ROOT="\${OPERAD_STUDIO_ROOT:-$repo_root}"
exec "$repo_root/apps/api/.venv/bin/python" -m operad_studio "\$@"
EOF
    chmod 0755 "$launcher"
    write_marker "source"

    print_summary "$launcher" "source checkout"
)

download_release_asset() {
    local tag="$1" asset="$2" dest="$3"
    local base="https://github.com/${REPO}/releases"
    local url="$base/latest/download/$asset"
    if [[ -n "$tag" ]]; then
        url="$base/download/$tag/$asset"
    fi
    curl -q -fsSL "$url" -o "$dest"
}

resolve_release_version() {
    if [[ -n "$VERSION" ]]; then
        VERSION="${VERSION#v}"
        return
    fi

    if [[ -n "$WHEEL" ]]; then
        local base
        base="$(basename "$WHEEL")"
        base="${base#operad_studio-}"
        VERSION="${base%-py3-none-any.whl}"
        if [[ -z "$VERSION" || "$VERSION" == "$(basename "$WHEEL")" ]]; then
            die "could not infer a version from $WHEEL; pass --version"
        fi
        if [[ "$VERSION" == *.dev0 ]]; then
            VERSION="${VERSION%.dev0}-dev"
        fi
        return
    fi

    log "Resolving the latest release"
    if ! VERSION="$(download_release_asset "" version.txt - 2>/dev/null | tr -d '[:space:]')"; then
        log "Trying the developer preview (0.0.0-dev)"
        VERSION="$(download_release_asset v0.0.0-dev version.txt - | tr -d '[:space:]')" ||
            die "could not fetch a public GitHub release for $REPO"
    fi
    [[ -n "$VERSION" ]] || die "could not resolve the latest release version"
    VERSION="${VERSION#v}"
}

install_release() (
    local release_reset="$RESET" release_backup="$BACKUP"
    resolve_release_version
    local tag="v$VERSION"
    local wheel_version="$VERSION"
    if [[ "$VERSION" == *-dev ]]; then
        wheel_version="${VERSION%-dev}.dev0"
    fi
    local wheel_name="operad_studio-${wheel_version}-py3-none-any.whl"
    local tmp fresh=""
    tmp="$(mktemp -d)"
    trap 'safe_rm_rf "$tmp"; if [[ -n "$fresh" ]]; then safe_rm_rf "$fresh"; fi' EXIT

    local wheel_path
    if [[ -n "$WHEEL" ]]; then
        wheel_path="$WHEEL"
        [[ -f "$wheel_path" ]] || die "wheel not found: $wheel_path"
    else
        wheel_path="$tmp/$wheel_name"
        log "Downloading $wheel_name"
        if [[ -n "${OPERAD_STUDIO_WHEEL_URL:-}" ]]; then
            curl -q -fsSL "$OPERAD_STUDIO_WHEEL_URL" -o "$wheel_path"
        else
            download_release_asset "$tag" "$wheel_name" "$wheel_path"
        fi
    fi

    if [[ "$SKIP_CHECKSUM" -eq 0 && -z "$WHEEL" ]]; then
        if download_release_asset "$tag" SHA256SUMS "$tmp/SHA256SUMS"; then
            local expected actual
            expected="$(awk -v name="$wheel_name" '
                {
                    file = $2
                    sub(/^\*/, "", file)
                    if (file == name) { print $1; exit }
                }
            ' "$tmp/SHA256SUMS")"
            [[ -n "$expected" ]] || die "no checksum for $wheel_name"
            actual="$(sha256 "$wheel_path")"
            [[ "$expected" == "$actual" ]] || die "checksum mismatch for $wheel_name"
        else
            die "checksums are unavailable; pass --skip-checksum to continue"
        fi
    fi

    local uv
    uv="$(ensure_uv)"

    local app_dir="$APP_HOME/app"
    local venv="$app_dir/venv" previous="$app_dir/venv.previous"
    mkdir -p "$app_dir"

    local python
    if ! python="$("$uv" python find --managed-python --no-project "$PYTHON_VERSION")"; then
        "$uv" python install "$PYTHON_VERSION"
        python="$("$uv" python find --managed-python --no-project "$PYTHON_VERSION")"
    fi
    lock_install "$python" "$app_dir/.install-lock"

    local staging
    for staging in "$app_dir"/venv.new.[[:alnum:]][[:alnum:]][[:alnum:]][[:alnum:]][[:alnum:]][[:alnum:]]; do
        if [[ -d "$staging" && ! -L "$staging" ]]; then
            safe_rm_rf "$staging" || log "Could not remove abandoned environment: $staging"
        fi
    done
    if [[ ! -e "$venv" && ! -L "$venv" && -d "$previous" && ! -L "$previous" ]]; then
        mv "$previous" "$venv"
    fi
    fresh="$(mktemp -d "$app_dir/venv.new.XXXXXX")"

    log "Creating a Python $PYTHON_VERSION environment"
    "$uv" venv --python "$PYTHON_VERSION" --python-preference only-managed --allow-existing "$fresh"

    log "Installing Operad Studio $VERSION"
    "$uv" pip install --python "$fresh/bin/python" --torch-backend cpu "$wheel_path" >/dev/null
    "$fresh/bin/python" -c "import operad_studio" >/dev/null

    if [[ -e "$venv" || -L "$venv" ]]; then
        safe_rm_rf "$previous"
        mv "$venv" "$previous"
    fi
    if ! mv "$fresh" "$venv"; then
        if [[ -e "$previous" || -L "$previous" ]]; then mv "$previous" "$venv"; fi
        die "could not activate the new app environment"
    fi
    if [[ "$SKIP_MIGRATE" -eq 0 ]]; then
        local status=0
        apply_migrations "$venv/bin/python" "$release_reset" "$release_backup" || status=$?
        if release_backup="$(confirm_reset "$status" "$release_reset")"; then
            status=0
            apply_migrations "$venv/bin/python" 1 "$release_backup" || status=$?
        fi
        if [[ "$status" -ne 0 ]]; then
            safe_rm_rf "$venv"
            if [[ -e "$previous" || -L "$previous" ]]; then mv "$previous" "$venv"; fi
            die "database migration failed"
        fi
    fi
    safe_rm_rf "$previous"
    printf '%s\n' "$VERSION" >"$app_dir/VERSION"
    write_marker "release" "$VERSION"

    local launcher="$BIN_DIR/operad"
    cat >"$launcher" <<EOF
#!/usr/bin/env sh
set -eu
export OPERAD_STUDIO_HOME="\${OPERAD_STUDIO_HOME:-$APP_HOME}"
exec "$venv/bin/python" -m operad_studio "\$@"
EOF
    chmod 0755 "$launcher"

    print_summary "$launcher" "release $VERSION"
)

print_summary() {
    local launcher="$1"
    local kind="$2"
    cat <<EOF

Installed Operad Studio ($kind).

  app data  $APP_HOME
  command   $launcher

Next:
  operad start    # serve the app on http://127.0.0.1:8000

EOF
    case ":$PATH:" in
        *":$BIN_DIR:"*) ;;
        *) printf 'note: add %s to PATH to run operad from anywhere.\n\n' "$BIN_DIR" ;;
    esac
}

main() {
    parse_args "$@"

    local repo_root=""
    repo_root="$(detect_repo_root || true)"

    if [[ "$MODE" == "auto" ]]; then
        if [[ -n "$repo_root" ]]; then
            MODE="source"
        else
            MODE="release"
        fi
    fi
    if [[ "$RESET" -eq 1 && "$SKIP_MIGRATE" -eq 1 ]]; then
        die "--reset requires migrations to be enabled"
    fi
    if [[ "$BACKUP" -eq 1 && "$RESET" -eq 0 ]]; then
        die "--backup requires --reset"
    fi

    if [[ -z "$APP_HOME" ]]; then
        APP_HOME="$(default_home)"
    fi
    if [[ -z "$BIN_DIR" ]]; then
        BIN_DIR="$HOME/.local/bin"
    fi

    validate_target_dir "app home" "$APP_HOME"
    validate_target_dir "bin directory" "$BIN_DIR"
    export UV_PYTHON_INSTALL_DIR="$APP_HOME/tools/python"
    export UV_CACHE_DIR="$APP_HOME/cache/uv"

    mkdir -p \
        "$APP_HOME"/{data,projects,models,outputs,cache,logs,config,tools} \
        "$BIN_DIR"

    command -v curl >/dev/null 2>&1 || die "curl is required"
    command -v tar >/dev/null 2>&1 || die "tar is required"

    case "$MODE" in
        source)
            [[ -n "$repo_root" ]] || die "source mode needs a checkout of $APP_NAME"
            install_source "$repo_root"
            ;;
        release)
            install_release
            ;;
        *)
            die "unknown mode: $MODE"
            ;;
    esac
}

main "$@"
