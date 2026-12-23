# One-time setup for a Postgres installed directly on Windows (instead of the Docker stack).
#   1. Writes deploy/dev/.env with random passwords if it does not exist (no default passwords).
#   2. Runs deploy/postgres/roles.sql as the postgres superuser. psql asks for the password you
#      chose when installing Postgres; it is not stored anywhere.
# Safe to run again. Run from any folder:
#   powershell -ExecutionPolicy Bypass -File deploy\dev\setup-windows-postgres.ps1
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$envFile = Join-Path $here '.env'

function New-Secret {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

if (-not (Test-Path $envFile)) {
    $lines = @(
        "POSTGRES_SUPERUSER_PASSWORD=$(New-Secret)",
        "REM_MIGRATOR_PASSWORD=$(New-Secret)",
        "REM_APP_PASSWORD=$(New-Secret)",
        "REM_SESSION_SECRET=$(New-Secret)"
    )
    # UTF-8 without a byte-order mark, so other tools read the first line correctly
    [IO.File]::WriteAllText($envFile, ($lines -join "`n") + "`n", (New-Object Text.UTF8Encoding $false))
    Write-Host "Wrote deploy\dev\.env"
} else {
    Write-Host "deploy\dev\.env exists, using it."
}

$values = @{}
foreach ($line in Get-Content $envFile) {
    if ($line -match '^\s*([A-Z_]+)=(.*)$') { $values[$Matches[1]] = $Matches[2] }
}

$psql = Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\psql.exe' -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending | Select-Object -First 1
if ($null -eq $psql) { throw 'psql.exe not found under C:\Program Files\PostgreSQL' }

$env:REM_MIGRATOR_PASSWORD = $values['REM_MIGRATOR_PASSWORD']
$env:REM_APP_PASSWORD = $values['REM_APP_PASSWORD']
try {
    Write-Host "Enter the password of the postgres superuser (chosen when Postgres was installed):"
    & $psql.FullName -h 127.0.0.1 -U postgres -d postgres -f (Join-Path $here '..\postgres\roles.sql')
    if ($LASTEXITCODE -ne 0) { throw "psql failed with exit code $LASTEXITCODE" }
} finally {
    Remove-Item Env:REM_MIGRATOR_PASSWORD, Env:REM_APP_PASSWORD -ErrorAction SilentlyContinue
}
Write-Host "Done. Roles rem_migrator, rem_app, rem_auth and database remfoundry are ready."
