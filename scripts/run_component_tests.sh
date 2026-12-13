#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
(cd "$ROOT/core" && python -m unittest discover -s tests -t . -v)
(cd "$ROOT/knowledge" && python -m unittest discover -s tests -v)
