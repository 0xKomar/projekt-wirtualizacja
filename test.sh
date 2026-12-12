#!/bin/sh
# Runs all automated tests in Docker, nothing else is needed on the host.
# Usage: ./test.sh   (exit code 0 only when every suite passes)
set -e
cd "$(dirname "$0")"

echo "== Backend (pytest)"
docker build -q --target test -t iot-noise-backend-test backend >/dev/null
docker run --rm -v "$PWD":/repo -w /repo/backend iot-noise-backend-test \
  python -m pytest -q -p no:cacheprovider

echo "== Simulator (unittest)"
docker build -q -t iot-noise-simulator simulator >/dev/null
docker run --rm -v "$PWD/simulator":/app:ro iot-noise-simulator python -m unittest

echo "== Frontend (node --test)"
docker build -q --target test -t iot-noise-frontend-test frontend >/dev/null
docker run --rm iot-noise-frontend-test

echo "All tests passed."
