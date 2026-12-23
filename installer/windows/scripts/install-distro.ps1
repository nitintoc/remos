# Imports the Rem Foundry image, adds the model, registers the start at boot, and waits until
# the app answers. Run elevated by the installer. Safe to run again (repair).
# Exit code: 0 ready, 1 failed (message in -Out).
# UNTESTED: trial questions 1, 5 and 7 test the start-at-boot and keep-running parts.
param(
    [Parameter(Mandatory)][string]$Image,
    [string]$Model = '',
    [Parameter(Mandatory)][string]$DataDir,
    [Parameter(Mandatory)][string]$Out
)
$ErrorActionPreference = 'Stop'
$name = 'RemFoundry'
function Write-Result([string]$text, [int]$code) {
    [IO.File]::WriteAllText($Out, $text, (New-Object Text.UTF8Encoding $false)); exit $code
}
function Invoke-Wsl([string[]]$wslArgs) {
    & wsl.exe @wslArgs
    if ($LASTEXITCODE -ne 0) { throw "wsl $($wslArgs -join ' ') failed with code $LASTEXITCODE" }
}

try {
    # 1. Import, unless this is a repair of an existing installation (its data is kept).
    $existing = (& wsl.exe --list --quiet) -replace "`0", '' | Where-Object { $_.Trim() -eq $name }
    if (-not $existing) {
        New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
        Invoke-Wsl @('--import', $name, $DataDir, $Image, '--version', '2')
    }

    # 2. Model file (optional: without it everything except AI works, spec 4.9).
    if ($Model -and (Test-Path $Model)) {
        Invoke-Wsl @('-d', $name, '-u', 'root', '--exec', 'mkdir', '-p', '/var/lib/remfoundry/models')
        Copy-Item -LiteralPath $Model -Destination "\\wsl.localhost\$name\var\lib\remfoundry\models\model.gguf" -Force
    }

    # 3. Start at boot and keep running: an open session keeps the distribution from idling out.
    #    Runs as the installing user, also when nobody is logged in (S4U). Trial question 1.
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\wsl.exe" `
        -Argument "-d $name -u root --exec /bin/sleep infinity"
    $triggers = @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -AtLogOn -User $user))
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
        -MultipleInstances IgnoreNew -StartWhenAvailable
    Register-ScheduledTask -TaskName 'Rem Foundry' -Action $action -Trigger $triggers -Principal $principal `
        -Settings $settings -Force | Out-Null
    Start-ScheduledTask -TaskName 'Rem Foundry'

    # 4. (Re)start the app so it picks up the model, then wait until it answers.
    Invoke-Wsl @('-d', $name, '-u', 'root', '--exec', 'systemctl', 'restart', 'remfoundry.service')
    $deadline = (Get-Date).AddMinutes(15)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://localhost:3000/api/health'
            if ($r.StatusCode -eq 200) { Write-Result 'Rem Foundry is ready.' 0 }
        } catch { Start-Sleep -Seconds 5 }
    }
    Write-Result 'Rem Foundry did not start within 15 minutes. Restart the computer, then start setup again to repair.' 1
} catch {
    Write-Result "Setting up Rem Foundry failed: $($_.Exception.Message)" 1
}
