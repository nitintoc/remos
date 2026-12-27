# Checks whether another version of Rem Foundry is installed (M2 step 10). Writes plain sentences
# to -Out. Exit code: 0 nothing installed or the same version (setup repairs it), 2 another version
# is installed: setup stops. Updating with the shop's data kept needs backup and update (M5);
# until then setup must not keep the old version and report success, as the M1 trial did.
param(
    [Parameter(Mandatory)][string]$Version,
    [Parameter(Mandatory)][string]$Out
)
# Setup may start a 32-bit PowerShell, which cannot see WSL: restart as 64-bit if so.
if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    $relaunch = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $PSCommandPath)
    foreach ($p in $PSBoundParameters.GetEnumerator()) {
        $relaunch += "-$($p.Key)"; $relaunch += [string]$p.Value
    }
    $native = "$env:windir\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    if (-not (Test-Path -LiteralPath $native)) { $native = "$env:windir\System32\WindowsPowerShell\v1.0\powershell.exe" }
    & $native @relaunch
    exit $LASTEXITCODE
}
$ErrorActionPreference = 'Stop'
$name = 'RemFoundry'
function Write-Result([string]$text, [int]$code) {
    [IO.File]::WriteAllText($Out, $text, (New-Object Text.UTF8Encoding $false)); exit $code
}
$steps = 'To install this version: open "Installed apps" in Windows settings, uninstall Rem Foundry, ' +
    'answer Yes when asked whether to delete its data, restart the computer and start this setup again.'

$wsl = $null
foreach ($p in "$env:ProgramFiles\WSL\wsl.exe", "$env:windir\System32\wsl.exe") {
    if (Test-Path -LiteralPath $p) { $wsl = $p; break }
}
if (-not $wsl) { Write-Result '' 0 }  # no WSL yet: nothing can be installed

$env:WSL_UTF8 = '1'
$ErrorActionPreference = 'Continue'
$listed = (& $wsl --list --quiet 2>$null) -replace "`0", '' | Where-Object { $_.Trim() -eq $name }
if (-not $listed) { Write-Result '' 0 }

$installed = ((& $wsl -d $name -u root --exec cat /opt/remfoundry/VERSION 2>$null) -join '').Trim()
$ErrorActionPreference = 'Stop'
if ($installed -eq $Version) { Write-Result '' 0 }  # repair of this version: its data is kept

if (-not $installed) {
    Write-Result ("An earlier Rem Foundry installation was found, but its version could not be read. " +
        "This setup cannot replace it yet.`r`n`r`n$steps") 2
}
Write-Result ("Rem Foundry $installed is installed. This setup installs $Version and cannot replace " +
    "another version yet: updating with your data kept comes in a later version.`r`n`r`n$steps") 2
