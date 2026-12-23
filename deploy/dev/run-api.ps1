# Development: migrates the database and starts the API with the passwords from deploy/dev/.env.
#   powershell -ExecutionPolicy Bypass -File deploy\dev\run-api.ps1
# Then, in another window: cd apps\web; npm run dev   ->  http://localhost:3000
$ErrorActionPreference = 'Stop'
$values = @{}
foreach ($line in Get-Content (Join-Path $PSScriptRoot '.env')) {
    if ($line -match '^\s*([A-Z_]+)=(.*)$') { $values[$Matches[1]] = $Matches[2] }
}
$db = '127.0.0.1:5432/remfoundry'
$env:REM_MIGRATOR_DATABASE_URL = "postgresql+psycopg://rem_migrator:$($values['REM_MIGRATOR_PASSWORD'])@$db"
$env:REM_APP_DATABASE_URL = "postgresql+psycopg://rem_app:$($values['REM_APP_PASSWORD'])@$db"
Set-Location (Join-Path $PSScriptRoot '..\..\backend')
& .venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }
Remove-Item Env:REM_MIGRATOR_DATABASE_URL   # the API itself never gets the migrator password
& .venv\Scripts\python.exe -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000
