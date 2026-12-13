$ErrorActionPreference = "Stop"

Write-Host "[1/3] Python compile check..." -ForegroundColor Cyan
python -m compileall -q .
if ($LASTEXITCODE -ne 0) { throw "Python compile check failed." }

Write-Host "[2/3] Full automated test suite..." -ForegroundColor Cyan
python -m unittest discover -s tests -t . -v
if ($LASTEXITCODE -ne 0) { throw "Automated tests failed." }

Write-Host "[3/3] Source registry status..." -ForegroundColor Cyan
python source_registry.py list
if ($LASTEXITCODE -ne 0) { throw "Source registry check failed." }

Write-Host "Step 4.2 local checks completed. This does not test browser, SMTP, live embeddings, Ollama, clinical accuracy, or production security." -ForegroundColor Green
