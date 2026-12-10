#!/usr/bin/env bash
# Bootstrap the shared Python installer. The release build embeds its payload.
set -euo pipefail

main() {
    local payload='@INSTALLER_PAYLOAD@'
    local source="${BASH_SOURCE[0]:-}" script_dir="" checkout="" worker=""
    local remove=0
    if [[ "${1-}" == uninstall ]]; then remove=1; shift; fi
    if [[ -f "$source" ]]; then
        script_dir="$(cd -- "$(dirname -- "$source")" && pwd -P)"
        [[ "${source##*/}" != uninstall.sh ]] || remove=1
        worker="$script_dir/../apps/api/src/operad_studio/installer.py"
        if [[ -f "$worker" ]]; then
            checkout="$(cd -- "$script_dir/.." && pwd -P)"
        fi
    fi

    local python="" uv="" tmp="" target="" quoted_tmp="" version="${UV_VERSION:-0.13.6}"
    if command -v python3 >/dev/null && python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 13))'; then
        python="$(command -v python3)"
    fi
    uv="$(command -v uv || true)"
    if [[ -z "$uv" && ( "$remove" == 0 || -z "$python" ) ]]; then
        case "$(uname -sm)" in
            'Linux x86_64') target=x86_64-unknown-linux-gnu ;;
            'Linux aarch64'|'Linux arm64') target=aarch64-unknown-linux-gnu ;;
            'Darwin x86_64') target=x86_64-apple-darwin ;;
            'Darwin arm64') target=aarch64-apple-darwin ;;
            *) printf 'error: unsupported platform: %s\n' "$(uname -sm)" >&2; return 1 ;;
        esac
        [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || return 1
        tmp="$(mktemp -d)"
        # Only fixed files can be written here. Never recursively clean a
        # path from the shell, even when download or extraction fails.
        printf -v quoted_tmp '%q' "$tmp"
        # Capture the local path now; the trap runs after main's locals expire.
        # shellcheck disable=SC2064
        trap "rm -f -- $quoted_tmp/uv $quoted_tmp/uv.tar.gz; rmdir -- $quoted_tmp || true" EXIT
        printf 'Downloading uv %s\n' "$version" >&2
        local url="https://github.com/astral-sh/uv/releases/download/$version/uv-$target.tar.gz"
        local expected actual
        curl -q -fsSL "$url" -o "$tmp/uv.tar.gz"
        expected="$(curl -q -fsSL "$url.sha256")"
        if command -v sha256sum >/dev/null; then
            actual="$(sha256sum "$tmp/uv.tar.gz")"
        else
            actual="$(shasum -a 256 "$tmp/uv.tar.gz")"
        fi
        if [[ ! "${expected%%[[:space:]]*}" =~ ^[[:xdigit:]]{64}$ ||
              "${expected%%[[:space:]]*}" != "${actual%% *}" ]]; then
            printf 'error: uv download checksum mismatch\n' >&2
            return 1
        fi
        tar -xzOf "$tmp/uv.tar.gz" "uv-$target/uv" >"$tmp/uv"
        chmod 0700 "$tmp/uv"
        uv="$tmp/uv"
    fi
    if [[ -z "$python" ]]; then
        python="$("$uv" python find --no-project --system '>=3.13' || true)"
        if [[ -z "$python" ]]; then
            "$uv" python install 3.14
            python="$("$uv" python find --no-project --managed-python 3.14)"
        fi
    fi

    local -a entry options
    if [[ -n "$checkout" ]]; then
        entry=("$worker")
    else
        entry=(-c "import base64,zlib; INSTALLER_SOURCE=zlib.decompress(base64.b64decode('$payload')).decode(); exec(compile(INSTALLER_SOURCE,'operad-installer.py','exec'))")
    fi
    if [[ "$remove" == 1 ]]; then
        options=(uninstall)
    else
        options=(--uv "$uv" --checkout "$checkout")
        if [[ -n "$tmp" ]]; then options+=(--save-uv); fi
    fi
    "$python" -I "${entry[@]}" "${options[@]}" "$@"
}

# The subshell owns its EXIT trap, including when the file is piped to Bash.
(main "$@")
