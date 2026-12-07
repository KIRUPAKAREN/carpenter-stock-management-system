$ErrorActionPreference = 'Stop'

Set-Location (Split-Path -Parent $PSScriptRoot)
$python = Join-Path $PWD 'venv\Scripts\python.exe'

& $python manage.py backup_database
if ($LASTEXITCODE -ne 0) {
    throw "Database backup failed with exit code $LASTEXITCODE"
}

Get-ChildItem -Path (Join-Path $PWD 'backups') -Filter '*.dump' |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip 30 |
    Remove-Item -Force
