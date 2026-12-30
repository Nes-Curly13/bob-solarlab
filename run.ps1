# Rebuilds everything: site data, models, checks, shading, renders and pages.
# Stages can be named:  .\run.ps1 models shade
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    py -3.12 -m venv (Join-Path $PSScriptRoot '.venv')
    & $python -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
}
& $python (Join-Path $PSScriptRoot 'scripts\build.py') @args
exit $LASTEXITCODE
