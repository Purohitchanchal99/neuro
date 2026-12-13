# One-command download + checksum verification for Windows. Requires: python>=3.10, `pip install pypdf`.
Set-Location (Join-Path $PSScriptRoot "..")
python scripts/download_and_verify.py @args
exit $LASTEXITCODE
