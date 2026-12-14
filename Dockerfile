# LLMWikiNG – Copyright (C) 2026 ZeroDot1
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0-or-later).
# SPDX-License-Identifier: AGPL-3.0-or-later
FROM debian:trixie-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    iptables \
    iproute2 \
    git \
    ripgrep \
    jq \
    sqlite3 \
    poppler-utils \
    && curl -fsSL https://tailscale.com/install.sh | sh \
    && rm -rf /var/lib/apt/lists/*

# uv installs the explicit free-threaded CPython distribution (the regular
# python:3.15 image is a GIL-enabled build).
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python
RUN uv python install 3.15.2+freethreaded \
    && uv venv --seed --python 3.15.2+freethreaded /opt/llmwiking-venv

WORKDIR /app


COPY requirements.txt .

RUN uv pip install --python /opt/llmwiking-venv/bin/python -r requirements.txt \
    && rm -rf /var/lib/apt/lists/*


COPY . .

RUN mkdir -p data/matrix data raw output_docs wikis/main /var/lib/tailscale /config/tailscale

RUN chmod +x run.py clean_release.sh start.sh wiki.sh update.sh bootstrap_free_threaded.sh docker/entrypoint.sh 2>/dev/null || true

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUTF8=1
ENV PORT=8080
ENV HOST=0.0.0.0
ENV TS_STATE_DIR=/var/lib/tailscale
ENV TS_SERVE_CONFIG=/config/tailscale/serve.json
ENV LLMWIKI_PYTHON=/opt/llmwiking-venv/bin/python
ENV LLMWIKI_REQUIRE_FREE_THREADING=1
ENV PATH=/opt/llmwiking-venv/bin:${PATH}

# Fail the image build if the installed native extensions or application
# imports enable the GIL. Runtime checks alone would catch this only at start.
RUN PYTHONPATH=/app/backend:/app /opt/llmwiking-venv/bin/python -c 'import sys,sysconfig; assert sys.version_info >= (3, 15); assert sysconfig.get_config_var("Py_GIL_DISABLED") == 1; assert not sys._is_gil_enabled(); import httpx; import main; import api.routes.pages, api.routes.auth, api.routes.api, api.routes.register, api.routes.matrix, api.routes.mcp; assert not sys._is_gil_enabled(), "an application import enabled the GIL"'

EXPOSE 8080

VOLUME ["/app/data", "/app/wikis", "/app/raw", "/app/output_docs", "/var/lib/tailscale", "/config/tailscale"]

HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
  CMD curl -fsS http://localhost:8080/LLMWikiNG/login >/dev/null || exit 1

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["/opt/llmwiking-venv/bin/python", "run.py", "--port", "8080", "--host", "0.0.0.0"]
