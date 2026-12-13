#!/usr/bin/env sh
# One-command download + checksum verification. Requires: python>=3.10, `pip install pypdf`.
set -e
cd "$(dirname "$0")/.."
exec python3 scripts/download_and_verify.py "$@"
