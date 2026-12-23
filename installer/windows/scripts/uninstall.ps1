# Removes the start at boot. Deletes the shop's data only with -DeleteData (spec 4.8:
# removal asks separately, default is to keep it). Run elevated by the uninstaller.
param([switch]$DeleteData)
$ErrorActionPreference = 'Continue'
Unregister-ScheduledTask -TaskName 'Rem Foundry' -Confirm:$false -ErrorAction SilentlyContinue
& wsl.exe --terminate RemFoundry 2>$null
if ($DeleteData) {
    & wsl.exe --unregister RemFoundry
}
exit 0
