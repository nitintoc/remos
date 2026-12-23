# Removes the start at boot. Deletes the shop's data only with -DeleteData (spec 4.8:
# removal asks separately, default is to keep it). Run elevated by the uninstaller.
param([switch]$DeleteData)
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
$ErrorActionPreference = 'Continue'
Unregister-ScheduledTask -TaskName 'Rem Foundry' -Confirm:$false -ErrorAction SilentlyContinue
$wsl = $null; try { $wsl = Get-WslExe } catch { }
if ($wsl) {
    & $wsl --terminate RemFoundry 2>$null
    if ($DeleteData) { & $wsl --unregister RemFoundry }
}
exit 0
