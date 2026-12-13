$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Push-Location (Join-Path $Root 'core')
python -m unittest discover -s tests -t . -v
if ($LASTEXITCODE -ne 0) { throw 'Core tests failed' }
Pop-Location
Push-Location (Join-Path $Root 'knowledge')
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Knowledge tests failed' }
Pop-Location
