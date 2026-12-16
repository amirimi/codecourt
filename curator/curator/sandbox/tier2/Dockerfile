# The tier-2 sandbox: uv, five pinned CPython builds, and the test runner with its trace plugin.
# Provisioning runs it with network to resolve and install wheels. Test runs run it with none.
# git is there for the projects whose own tests run it, such as Sphinx.
# Build from the repository root:
#   docker build -f curator/curator/sandbox/tier2/Dockerfile -t curator-tier2 .
FROM ghcr.io/astral-sh/uv:0.13.6@sha256:af22a52f5eafef3d78e551599d405c02df61919d18028f0cea8eda93bc9986d0 AS uv
FROM debian:bookworm-slim@sha256:734a72b3d6142a71993b4bc580ca01d8ca687f77a2c422d96a961d3376b179bc
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_NO_CONFIG=1 \
    PYTHONDONTWRITEBYTECODE=1
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && UV_PYTHON_DOWNLOADS=automatic uv python install 3.8.20 3.9.25 3.10.22 3.11.18 3.12.16 \
    && chmod -R a+rX /opt/python
RUN apt-get update \
    && apt-get install --yes --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY curator/curator/sandbox/tier2/curator_trace.py curator/curator/sandbox/tier2/run_tests.py curator/curator/sandbox/tier2/provision.py /opt/curator/
RUN chmod 0755 /opt/curator && chmod 0444 /opt/curator/*.py \
    && ln -s "$(uv python find 3.12.16)" /opt/curator/python
WORKDIR /work
