FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential cmake python3 python3-dev python3-numpy python3-venv pkg-config libffi-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY . /build/pyxcp
RUN python3 -m venv --system-site-packages /opt/pyxcp && /opt/pyxcp/bin/pip install /build/pyxcp

WORKDIR /tmp
ENTRYPOINT ["/opt/pyxcp/bin/python", "/build/pyxcp/pyxcp/tests/cxcp_integration/run.py"]
