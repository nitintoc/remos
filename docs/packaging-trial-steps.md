# Packaging trial: steps on a test PC

For the person running the M0 trial. Write each result in the table in `docs/packaging-trial.md`
(or send screenshots). Takes about half a day per PC, most of it waiting.

## What you need
- A Windows 11 PC, or a Windows 11 virtual machine (see "Testing in a virtual machine" below).
  64-bit, at least 8 GB memory (16 GB better), 30 GB free on drive C:, and an account with
  administrator rights.
- No other WSL distribution that runs Docker (for example Docker inside an Ubuntu distribution).
  All WSL distributions share one network: when the other Docker starts, Rem Foundry's containers
  can lose their connection to each other and the app stops answering until Rem Foundry restarts
  (decision 0028). Docker Desktop was not checked.
- A USB drive (8 GB or more) with both files from `dist\`, side by side:
  `RemFoundrySetup-0.1.0-m1b.exe` and `RemFoundrySetup-0.1.0-m1b-1.bin` (M1 version).
- A phone to take photos of anything unexpected, and a clock to note times.

Note before you start: Windows version (Settings â†’ System â†’ About), memory, graphics card, and the
antivirus in use. These go into the "Test PCs" table.

## Test 1: install (questions 6 and 7)
1. For the offline test: unplug the network cable and switch off Wi-Fi first. (On a second PC, test with
   the network on.)
2. Copy both files from the USB drive to the desktop. Double-click the `.exe`.
3. Windows warns "Windows protected your PC" because the trial is not signed: choose
   **More info â†’ Run anyway**. Approve the administrator prompt.
4. Note what the suitability check says.
5. If it says Windows must restart: let it restart, log in with the **same account**. Setup should
   continue by itself. Note whether it did.
6. Wait for "Preparing Rem Foundry and your AI". Note how long it takes.
7. At the end, "Open Rem Foundry" should open the browser on the start screen. A desktop icon
   "Rem Foundry" should exist.

**Pass:** the start screen opens without typing any command. **Note:** total time, every message shown.

## Test 2: use it (question 7)
1. Create a shop (New user, 4 questions, account). Log out, log in.
2. Open it in a second browser (Edge and Chrome) via the desktop icon.

3. M1 checks, in **Assets**:
   - Machines: **Edit** a machine, enter `18000` as max rpm and `95,50` as € per hour, **Save**.
     Open **History**: version 2 and version 1 are both there, version 1 still says "Missing".
   - Consumable tools: **Paste from Excel**, paste two rows copied from Excel with a header row
     (for example `Name`, `Diameter`, `In stock`, `Reorder at`). Put a word in one number cell:
     **Check rows** must name that row and column. Fix it, check again, save.
   - Documents: drop a PDF on the drop area. It appears in the table as "Not read yet · M2".
   - People: as owner, **Show wages** is there.

**Pass:** all of it works. Write down the email and password you used: you need them later.

## Test 3: restart, before anybody logs in (question 1)
1. Restart the PC. **Do not log in.** Wait 5 minutes.
2. Log in. Within 10 seconds open PowerShell (no administrator needed) and run:
   ```
   wsl -d RemFoundry -u root --exec uptime -s
   Get-ScheduledTaskInfo -TaskName "Rem Foundry" | Select LastRunTime, LastTaskResult
   ```
3. Open the desktop icon.

**Pass:** the time from `uptime -s` is **before** you logged in, and the app opens at once with your shop.
If `uptime -s` shows a time after you logged in, it only starts at login: note it, the trial continues.

## Test 4: keeps running (question 1)
Leave the PC on and logged in for a day (or a night). Open the app afterwards.
**Pass:** it opens at once and your shop is there.

## Test 5: sleep, power cut, Windows update (question 5)
1. **Sleep:** Start â†’ Power â†’ Sleep. Wake it after 10 minutes. Open the app.
2. **Power cut:** while the app is open, create something (log out and in is enough), then pull the
   power plug (laptop: hold the power button 10 seconds). Start again, log in, open the app.
3. **Windows update:** Settings â†’ Windows Update â†’ install what is offered, restart. Open the app.

**Pass:** after each, the app opens and the shop and login still work.

## Test 6: antivirus and company settings (question 4)
Run tests 1 to 3 on **two real PCs** with different antivirus programs (for example Windows Defender
only, and one other common product). Note the antivirus name, and every warning or blocked file.
If a PC belongs to a company network, note that too.

## Test 7: graphics card (question 2), only on a PC with an NVIDIA card
After installing, run in PowerShell:
```
wsl -d RemFoundry -u root --exec docker logs remfoundry-local-ai-1
```
Take a photo of the first 30 lines. They show whether the graphics card was found.

## Test 8: repair and remove
1. Run the same setup file again. **Pass:** it finishes and your shop is still there.
2. Settings â†’ Apps â†’ Rem Foundry â†’ Uninstall. Answer **No** to deleting the shop's data.
   Install again. **Pass:** your shop is still there.
3. Uninstall again and answer **Yes**. **Pass:** `wsl -l` no longer lists RemFoundry.

## Testing in a virtual machine
A Hyper-V virtual machine on a Windows 11 Pro laptop can run tests 1 to 5 and 8. It cannot answer
test 6 (real antivirus and company settings) or test 7 (graphics card): those need real PCs.
Rem Foundry runs WSL inside the virtual machine, so the machine needs **nested virtualization**.

1. Switch on Hyper-V: Start → "Turn Windows features on or off" → tick **Hyper-V** → restart.
2. Download the Windows 11 ISO from microsoft.com/software-download/windows11 ("Download Windows 11
   Disk Image (ISO) for x64 devices").
3. Hyper-V Manager → New → Virtual Machine: name `RemTest`, **Generation 2**, memory **8192 MB** with
   "Use Dynamic Memory" **unticked**, network "Default Switch", new disk **80 GB**, install from the ISO.
4. Before starting it: Settings → Security → tick **Enable Trusted Platform Module**; Processor → **4**
   virtual processors.
5. Allow WSL inside it. PowerShell **as administrator** on the laptop, with the VM switched off:
   `Set-VMProcessor -VMName RemTest -ExposeVirtualizationExtensions $true`
6. Start the VM, install Windows 11 (an unactivated copy is fine for testing). Create a local account.
7. Hyper-V Manager → right-click the VM → **Checkpoint**, name it "Clean Windows". To test again from
   scratch later: right-click the checkpoint → **Apply**.
8. Copy both setup files into the VM: in the VM window, View → **Enhanced session**, then copy in
   Explorer on the laptop and paste on the VM's desktop.
9. For the offline test: VM Settings → Network Adapter → Virtual switch **Not connected**.
10. Run the tests above.

Expected in a fresh Windows: **Smart App Control** may block the unsigned setup file. Note it (it is a
finding for signing), then in the VM switch it off: Windows Security → App & browser control → Smart App
Control → Off.

## If something fails
Take a photo of the message. Then run in PowerShell and save the output:
```
Get-Content "C:\Program Files\Rem Foundry\install-result.txt"
wsl -l -v
wsl -d RemFoundry -u root --exec systemctl status remfoundry --no-pager
wsl -d RemFoundry -u root --exec journalctl -u remfoundry --no-pager -n 50
```
These outputs contain no passwords. Do not send the file `/var/lib/remfoundry/.env`.
