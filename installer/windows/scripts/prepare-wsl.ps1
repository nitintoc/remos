# Makes sure WSL 2 is ready, offline (spec 4.6). Run elevated by the installer.
#   -WslMsi  path to the bundled WSL installer (from github.com/microsoft/WSL releases, MIT)
# Exit code: 0 ready, 3 Windows must restart first, 1 failed (message in -Out).
# UNTESTED: trial question 6 checks whether this works with no network.
param([Parameter(Mandatory)][string]$WslMsi, [Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = 'Stop'
function Write-Result([string]$text, [int]$code) {
    [IO.File]::WriteAllText($Out, $text, (New-Object Text.UTF8Encoding $false)); exit $code
}

try {
    $restart = $false
    foreach ($feature in 'VirtualMachinePlatform', 'Microsoft-Windows-Subsystem-Linux') {
        $state = (Get-WindowsOptionalFeature -Online -FeatureName $feature).State
        if ($state -ne 'Enabled') {
            # Same as: dism.exe /online /enable-feature /featurename:<feature> /all /norestart
            $r = Enable-WindowsOptionalFeature -Online -FeatureName $feature -All -NoRestart
            if ($r.RestartNeeded) { $restart = $true }
        }
    }

    # The WSL app itself, from the bundled installer, so nothing is downloaded.
    & wsl.exe --version *> $null
    if ($LASTEXITCODE -ne 0) {
        $p = Start-Process msiexec.exe -ArgumentList '/i', "`"$WslMsi`"", '/qn', '/norestart' -Wait -PassThru
        if ($p.ExitCode -eq 3010) { $restart = $true }
        elseif ($p.ExitCode -ne 0) { Write-Result "Preparing Windows failed (WSL installer code $($p.ExitCode))." 1 }
    }

    if ($restart) { Write-Result "Windows needs to restart to finish preparing." 3 }
    Write-Result "Windows is ready." 0
} catch {
    Write-Result "Preparing Windows failed: $($_.Exception.Message)" 1
}
