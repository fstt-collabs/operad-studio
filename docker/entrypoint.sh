#!/usr/bin/env bash
# Prepare the mounted checkout, then run the requested command.
set -euo pipefail

# The image pins the Python minor version (UV_PYTHON_PREFERENCE=only-system), so
# a checkout that asks for a different minor would fail inside `uv sync` with a
# cryptic message. Fail with the fix instead.
if [[ -f /workspace/apps/api/.python-version ]]; then
    wanted="$(tr -d '[:space:]' </workspace/apps/api/.python-version)"
    wanted="${wanted#cpython-}"
    available="$(python -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
    if [[ "$wanted" != "$available" && "$wanted" != "$available".* ]]; then
        echo "==> the image runs Python ${available}, but apps/api/.python-version asks for ${wanted}" >&2
        echo "    rebuild the image with PYTHON_VERSION=${wanted}: just docker-build" >&2
        exit 1
    fi
fi

if [[ -f /workspace/apps/api/pyproject.toml && -f /workspace/apps/api/uv.lock ]]; then
    (
        cd /workspace/apps/api
        stamp="${UV_PROJECT_ENVIRONMENT}/.uv-lock.sha256"
        digest="$(sha256sum uv.lock | awk '{print $1}')"

        if [[ ! -x "${UV_PROJECT_ENVIRONMENT}/bin/operad" || ! -f "$stamp" || "$(cat "$stamp")" != "$digest" ]]; then
            echo "==> Syncing the Python environment" >&2
            uv sync --frozen
            printf '%s\n' "$digest" >"$stamp"
        fi
    )
fi

if [[ -f /workspace/apps/web/package.json && -f /workspace/apps/web/package-lock.json ]]; then
    (
        cd /workspace/apps/web
        stamp="node_modules/.operad-lock"
        digest="$(sha256sum package-lock.json | awk '{print $1}')"

        if [[ ! -f node_modules/vite/package.json || ! -f "$stamp" || "$(cat "$stamp")" != "$digest" ]]; then
            echo "==> Installing web dependencies" >&2
            npm ci --include=dev
            printf '%s\n' "$digest" >"$stamp"
        fi
    )
fi

exec "$@"
