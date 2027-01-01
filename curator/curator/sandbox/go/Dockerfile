# The Go tier: one Go toolchain, the C compiler cgo packages need, git, and the test runner.
# Provisioning runs it with network to download modules. Compiling and test runs have none. Both work in one /build
# volume, and only compiling sees the build cache kept in the /cache volume.
# Build from the repository root:
#   docker build -f curator/curator/sandbox/go/Dockerfile -t curator-go .
FROM debian:bookworm-slim@sha256:734a72b3d6142a71993b4bc580ca01d8ca687f77a2c422d96a961d3376b179bc
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates gcc git libc6-dev python3 \
    && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91 https://go.dev/dl/go1.27.5.linux-amd64.tar.gz /tmp/go.tar.gz
RUN tar -C /usr/local -xzf /tmp/go.tar.gz && rm /tmp/go.tar.gz \
    && mkdir /build /cache /modules && chown nobody:nogroup /build /cache
ENV PATH=/usr/local/go/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    PYTHONDONTWRITEBYTECODE=1
COPY curator/curator/sandbox/go/run_tests.py curator/curator/sandbox/go/provision.py /opt/curator/
RUN chmod 0755 /opt/curator && chmod 0444 /opt/curator/*.py
WORKDIR /work
