# Package SyncFlow AWS Lambda deployment ZIP with POSIX '/' entry paths (PowerShell)
# Usage: .\aws\package_lambda.ps1
# Produces dist/syncflow-lambda.zip containing aws/ and backend/ (no tests, frontend, or .venv).

param(
    [string]$OutputPath = "dist\syncflow-lambda.zip"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$TargetZip = Join-Path $RepoRoot $OutputPath
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) { $PythonExe = "python" }

New-Item -ItemType Directory -Path (Split-Path -Parent $TargetZip) -Force | Out-Null
if (Test-Path $TargetZip) { Remove-Item -Path $TargetZip -Force }

& $PythonExe -c @"
import zipfile
from pathlib import Path

root = Path(r'$RepoRoot')
out_zip = Path(r'$TargetZip')
exclude_dirs = {'__pycache__', 'infrastructure'}
exclude_files = {'deployment_notes.md', 'package_lambda.ps1', 'package_lambda.sh'}

with zipfile.ZipFile(out_zip, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
    for top in ('aws', 'backend'):
        for path in sorted((root / top).rglob('*')):
            if path.is_dir():
                continue
            rel = path.relative_to(root)
            if any(part in exclude_dirs for part in rel.parts):
                continue
            if rel.name in exclude_files or rel.suffix == '.pyc':
                continue
            zf.write(path, arcname=rel.as_posix())
"@

Write-Host "Created Lambda deployment package: $TargetZip"
