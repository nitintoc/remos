# Checks whether this PC is suitable (spec 4.4 step 2). Writes plain sentences to -Out.
# Exit code: 0 suitable, 1 suitable with warnings, 2 not suitable.
# UNTESTED on other PCs; run by the trial installer.
param([Parameter(Mandatory)][string]$Out)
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
$problems = New-Object System.Collections.Generic.List[string]
$warnings = New-Object System.Collections.Generic.List[string]

$os = Get-CimInstance Win32_OperatingSystem
if ([int]$os.BuildNumber -lt 22000) { $problems.Add("Rem Foundry needs Windows 11. This PC has $($os.Caption).") }
if (-not [Environment]::Is64BitOperatingSystem) { $problems.Add("Rem Foundry needs 64-bit Windows.") }

$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$cs = Get-CimInstance Win32_ComputerSystem
if ($cpu.Architecture -ne 9) { $problems.Add("Rem Foundry needs an Intel or AMD 64-bit processor.") }
$virtualOk = $cs.HypervisorPresent -or $cpu.VirtualizationFirmwareEnabled
if (-not $virtualOk) {
    $problems.Add("Virtualisation is switched off in this PC's firmware (BIOS/UEFI). Ask whoever looks after the PC to switch it on, then start setup again.")
}

$ramGb = [math]::Round($cs.TotalPhysicalMemory / 1GB)
if ($ramGb -lt 8) { $problems.Add("This PC has $ramGb GB of memory. Rem Foundry needs at least 8 GB.") }
elseif ($ramGb -lt 16) { $warnings.Add("This PC has $ramGb GB of memory. It works, but AI will be slow. 16 GB or more is recommended.") }

$drive = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$($env:SystemDrive)'"
$freeGb = [math]::Floor($drive.FreeSpace / 1GB)
if ($freeGb -lt 30) { $problems.Add("Drive $($env:SystemDrive) has $freeGb GB free. Rem Foundry needs at least 30 GB.") }

$gpus = @(Get-CimInstance Win32_VideoController | Where-Object { $_.Name -match 'NVIDIA|Radeon|AMD|Intel|Arc' })
$dedicated = @($gpus | Where-Object { $_.Name -match 'NVIDIA|Radeon RX|Radeon Pro|Arc A|Arc B' })
if ($dedicated.Count -eq 0) {
    $warnings.Add("This PC has no separate graphics card. Everything works, but AI answers will be slow and limited.")
}

$lines = @()
if ($problems.Count -gt 0) {
    $lines += "This PC is not suitable for Rem Foundry yet:"
    $lines += $problems | ForEach-Object { "- $_" }
    $code = 2
} else {
    $lines += "This PC is suitable for Rem Foundry."
    $code = 0
}
if ($warnings.Count -gt 0) {
    $lines += ""
    $lines += $warnings | ForEach-Object { "- $_" }
    if ($code -eq 0) { $code = 1 }
}
[IO.File]::WriteAllText($Out, ($lines -join "`r`n"), (New-Object Text.UTF8Encoding $false))
exit $code
