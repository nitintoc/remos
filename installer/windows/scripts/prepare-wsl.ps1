# Makes sure WSL 2 is ready, offline (spec 4.6). Run elevated by the installer.
#   -WslMsi  path to the bundled WSL installer (from github.com/microsoft/WSL releases, MIT)
# Exit code: 0 ready, 3 Windows must restart first, 1 failed (message in -Out).
# UNTESTED: trial question 6 checks whether this works with no network.
param([Parameter(Mandatory)][string]$WslMsi, [Parameter(Mandatory)][string]$Out)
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
$ErrorActionPreference = 'Stop'
function Write-Result([string]$text, [int]$code) {
    [IO.File]::WriteAllText($Out, $text, (New-Object Text.UTF8Encoding $false)); exit $code
}

try {
    $restart = $false
    foreach ($feature in 'VirtualMachinePlatform', 'Microsoft-Windows-Subsystem-Linux') {
        $state = (Get-WindowsOptionalFeature -Online -FeatureName $feature).State
        if ($state -eq 'EnablePending') {
            # Switched on earlier (for example by a setup run that stopped), but Windows has not
            # restarted since: WSL 2 cannot work until it does.
            $restart = $true
        } elseif ($state -ne 'Enabled') {
            # Same as: dism.exe /online /enable-feature /featurename:<feature> /all /norestart
            $r = Enable-WindowsOptionalFeature -Online -FeatureName $feature -All -NoRestart
            if ($r.RestartNeeded) { $restart = $true }
        }
    }

    # The WSL app itself, from the bundled installer, so nothing is downloaded. Detected by its
    # files, not by running wsl.exe: on a fresh PC only a stub exists, or nothing at all.
    $wslApp = (Test-Path -LiteralPath "$env:ProgramFiles\WSL\wsl.exe") -or
        [bool](Get-AppxPackage -AllUsers -Name 'MicrosoftCorporationII.WindowsSubsystemForLinux' -ErrorAction SilentlyContinue)
    if (-not $wslApp) {
        $p = Start-Process msiexec.exe -ArgumentList '/i', "`"$WslMsi`"", '/qn', '/norestart' -Wait -PassThru
        if ($p.ExitCode -eq 3010) { $restart = $true }
        elseif ($p.ExitCode -ne 0) { Write-Result "Preparing Windows failed (WSL installer code $($p.ExitCode))." 1 }
    }

    if ($restart) { Write-Result "Windows needs to restart to finish preparing." 3 }
    Write-Result "Windows is ready." 0
} catch {
    Write-Result "Preparing Windows failed: $($_.Exception.Message)" 1
}
