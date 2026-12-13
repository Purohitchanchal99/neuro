#!/usr/bin/env bash
set -euo pipefail
python -m compileall -q .
python -m unittest discover -s tests -t . -v
python source_registry.py list
printf '\nStep 4.3 local checks completed. Browser, SMTP, live embeddings, Ollama, clinical accuracy, and production security remain unverified.\n'
