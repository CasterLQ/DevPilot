#!/bin/sh
# Run only in the dedicated M0 directory after source/model archives were extracted.
set -eu
cd "$(dirname "$0")"
test -d source/tests/probes
test -f runtime/connection.json
test -d model-cache
docker network inspect devpilot-m0-20261116_default >/dev/null
docker run --rm --name devpilot-m0-linux-probes --label devpilot.stage=M0 \
  --network devpilot-m0-20261116_default --memory=2560m --cpus=2 \
  -e UV_LINK_MODE=copy \
  -v "$PWD/source:/workspace:ro" -v "$PWD/runtime:/m0-private:ro" \
  -v "$PWD/model-cache:/m0-model-cache" \
  -v devpilot-m0-20261116_uv_cache:/root/.cache/uv \
  -w /workspace \
  python@sha256:b685a4fa58bb19d1814d78a1ec0f0208f351452724f78b20212c984d6e124a34 \
  sh -c 'pip install --quiet uv==0.12.15 && UV_PROJECT_ENVIRONMENT=/opt/probe-venv uv run --project tests/probes --locked --python /usr/local/bin/python python tests/probes/linux_runner.py'
