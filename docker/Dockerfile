# syntax=docker/dockerfile:1.7

# Development-only image. It is not used in production or by the native
# installers: those ship a single wheel with the built frontend.
#
# The image provides one container with every dependency needed for HMR:
# Python 3.14, Node (with npm), uv, and the API dependencies, plus the shell
# tools used while debugging (git/ssh, jq, sqlite3, nano, file, lsof). Source is
# bind mounted at runtime; the venv and node_modules live in named volumes over
# their normal checkout paths, so host and container environments never mix.
#
# Rebuild it only when this file or a toolchain version changes: dependency
# changes are picked up at startup by docker/entrypoint.sh.

ARG PYTHON_VERSION=3.14
FROM python:${PYTHON_VERSION}-slim-bookworm

ARG NODE_VERSION=26.13.0
ARG UV_VERSION=0.13.6

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/workspace/apps/api/.venv \
    UV_PYTHON_PREFERENCE=only-system \
    UV_CACHE_DIR=/home/app/.cache/uv \
    PATH=/workspace/apps/api/.venv/bin:$PATH

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        curl \
        file \
        git \
        jq \
        less \
        lsof \
        nano \
        openssh-client \
        procps \
        sqlite3 \
        unzip \
    && rm -rf /var/lib/apt/lists/*

# Node is installed from the official binaries (which include npm) so the
# image does not depend on NodeSource repositories.
RUN set -eux; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) node_arch="x64" ;; \
        arm64) node_arch="arm64" ;; \
        *) echo "unsupported architecture: $arch" >&2; exit 1 ;; \
    esac; \
    curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${node_arch}.tar.gz" \
        -o /tmp/node.tar.gz; \
    tar -xzf /tmp/node.tar.gz -C /usr/local --strip-components=1 --no-same-owner; \
    rm /tmp/node.tar.gz; \
    node --version; \
    npm --version

RUN curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" \
        | env UV_INSTALL_DIR=/usr/local/bin sh \
    && uv --version

RUN useradd --create-home --uid 1000 --shell /bin/bash app \
    && mkdir -p \
        /workspace/apps/api/.venv \
        /workspace/apps/web/node_modules \
        /home/app/.cache/uv \
        /home/app/.npm \
        /home/app/.local/share/operad-studio \
    && chown -R app:app /workspace /home/app \
    && printf '%s\n' 'export PATH="/workspace/apps/api/.venv/bin:$PATH"' \
        > /etc/profile.d/operad.sh

WORKDIR /workspace

# Warm the dependency layers. The named volumes are initialized from these
# directories, so the first `docker compose up` does not reinstall everything.
COPY --chown=app:app apps/api/pyproject.toml apps/api/uv.lock apps/api/.python-version apps/api/README.md /workspace/apps/api/
COPY --chown=app:app apps/web/package.json apps/web/package-lock.json /workspace/apps/web/

USER app

RUN cd /workspace/apps/api && uv sync --frozen --no-install-project

RUN cd /workspace/apps/web \
    && npm ci --include=dev \
    && sha256sum package-lock.json | awk '{print $1}' > node_modules/.operad-lock \
    && npm cache clean --force

# The source is bind mounted in development. This copy makes the image useful
# for `docker run` / CI smoke tests too.
COPY --chown=app:app . /workspace

COPY --chown=app:app docker/entrypoint.sh /usr/local/bin/operad-dev-entrypoint
RUN chmod 0755 /usr/local/bin/operad-dev-entrypoint

ENTRYPOINT ["/usr/local/bin/operad-dev-entrypoint"]
CMD ["sleep", "infinity"]
