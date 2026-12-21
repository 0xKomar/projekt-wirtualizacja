#!/bin/sh
# Runs all automated tests in Docker, nothing else is needed on the host.
# Usage: ./test.sh   (exit code 0 only when every suite passes)
set -e
cd "$(dirname "$0")"

# Image names are unique to this run and removed at the end,
# so the script never replaces or leaves behind other images.
run="noise-test-$$"
trap 'docker rmi -f "$run-backend" "$run-simulator" "$run-frontend" >/dev/null 2>&1 || true' EXIT

echo "== Backend (pytest)"
docker build -q --target test -t "$run-backend" backend >/dev/null
docker run --rm -v "$PWD":/repo -w /repo/backend "$run-backend" \
  python -m pytest -q -p no:cacheprovider

echo "== Simulator (unittest)"
docker build -q -t "$run-simulator" simulator >/dev/null
docker run --rm -v "$PWD/simulator":/app:ro "$run-simulator" python -m unittest

echo "== Load test script (unittest)"
docker run --rm -v "$PWD/demo":/app:ro "$run-simulator" python -m unittest test_load_test

echo "== Frontend (node --test)"
docker build -q --target test -t "$run-frontend" frontend >/dev/null
docker run --rm "$run-frontend"

echo "All tests passed."
