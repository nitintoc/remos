# Imports the Rem Foundry image, adds the model, registers the start at boot, and waits until
# the app answers. Run elevated by the installer. Safe to run again (repair).
# Exit code: 0 ready, 1 failed (message in -Out).
# UNTESTED: trial questions 1, 5 and 7 test the start-at-boot and keep-running parts.
param(
    [Parameter(Mandatory)][string]$Image,
    [string]$Model = '',
    [string]$Mmproj = '',
    [Parameter(Mandatory)][string]$DataDir,
    [Parameter(Mandatory)][string]$Out
)
# Setup may start a 32-bit PowerShell, which cannot see WSL: restart as 64-bit if so.
if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    $relaunch = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $PSCommandPath)
    foreach ($p in $PSBoundParameters.GetEnumerator()) {
        if ($p.Value -is [System.Management.Automation.SwitchParameter]) { if ($p.Value) { $relaunch += "-$($p.Key)" } }
        else { $relaunch += "-$($p.Key)"; $relaunch += [string]$p.Value }
    }
    # Sysnative exists only for 32-bit programs with redirection on; otherwise System32 is native.
    $native = "$env:windir\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    if (-not (Test-Path -LiteralPath $native)) { $native = "$env:windir\System32\WindowsPowerShell\v1.0\powershell.exe" }
    & $native @relaunch
    exit $LASTEXITCODE
}
# wsl.exe from the WSL app (Program Files) or the Windows stub (System32).
function Get-WslExe {
    foreach ($p in "$env:ProgramFiles\WSL\wsl.exe", "$env:windir\System32\wsl.exe") {
        if (Test-Path -LiteralPath $p) { return $p }
    }
    throw 'WSL is not installed on this PC.'
}
$ErrorActionPreference = 'Stop'
$name = 'RemFoundry'
function Write-Result([string]$text, [int]$code) {
    [IO.File]::WriteAllText($Out, $text, (New-Object Text.UTF8Encoding $false)); exit $code
}
function Invoke-Wsl([string[]]$wslArgs) {
    # Keep WSL's own message: it says why something failed. WSL_UTF8 makes it readable text.
    $env:WSL_UTF8 = '1'
    $ErrorActionPreference = 'Continue'   # stderr lines must not abort before the exit code is read
    $output = (& $wsl @wslArgs 2>&1 | ForEach-Object { "$_" }) -join ' '
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($code -ne 0) {
        throw "wsl $($wslArgs -join ' ') failed with code ${code}: $($output.Trim())"
    }
}

try {
    $wsl = Get-WslExe
    # 1. Import, unless this is a repair of an existing installation (its data is kept).
    $existing = (& $wsl --list --quiet) -replace "`0", '' | Where-Object { $_.Trim() -eq $name }
    if (-not $existing) {
        New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
        Invoke-Wsl @('--import', $name, $DataDir, $Image, '--version', '2')
    }

    # 2. Model file (optional: without it everything except AI works, spec 4.9).
    if ($Model -and (Test-Path $Model)) {
        Invoke-Wsl @('-d', $name, '-u', 'root', '--exec', 'mkdir', '-p', '/var/lib/remfoundry/models')
        Copy-Item -LiteralPath $Model -Destination "\\wsl.localhost\$name\var\lib\remfoundry\models\model.gguf" -Force
    }
    # The model's image reader, so drawings can be read (M2 step 10).
    if ($Mmproj -and (Test-Path $Mmproj)) {
        Copy-Item -LiteralPath $Mmproj -Destination "\\wsl.localhost\$name\var\lib\remfoundry\models\mmproj.gguf" -Force
    }

    # 3. Start at boot and keep running: an open session keeps the distribution from idling out.
    #    Runs as the installing user, also when nobody is logged in (S4U). Trial question 1.
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute $wsl `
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
    Write-Result ("Setting up Rem Foundry failed: $($_.Exception.Message)`r`n`r`n" +
        'Restart the computer, then start setup again. It continues where it stopped.') 1
}
