$ErrorActionPreference = 'Stop'

Set-Location (Split-Path -Parent $PSScriptRoot)
$python = Join-Path $PWD 'venv\Scripts\python.exe'
$waitress = Join-Path $PWD 'venv\Scripts\waitress-serve.exe'

& $python manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { throw 'Database migrations failed.' }

& $python manage.py collectstatic --noinput
if ($LASTEXITCODE -ne 0) { throw 'Static collection failed.' }

& $python manage.py check --deploy
if ($LASTEXITCODE -ne 0) { throw 'Django deployment checks failed.' }

& $waitress --host=0.0.0.0 --port=8000 carpenter_stock_management.wsgi:application
