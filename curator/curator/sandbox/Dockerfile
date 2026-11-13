# The probe sandbox: one CPython and the evidence harness, run by a non-root user with no network.
# Build from the repository root so the harness is in the context:
#   docker build -f curator/curator/sandbox/Dockerfile -t curator-sandbox .
FROM python:3.12.16-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
RUN useradd --system --no-create-home --shell /usr/sbin/nologin probes
COPY app/evidence_harness.py /opt/curator/evidence_harness.py
COPY curator/curator/sandbox/run_probes.py /opt/curator/run_probes.py
RUN chmod 0755 /opt/curator && chmod 0444 /opt/curator/evidence_harness.py /opt/curator/run_probes.py
USER probes
WORKDIR /opt/curator
ENTRYPOINT ["python", "-I", "-B", "/opt/curator/run_probes.py"]
