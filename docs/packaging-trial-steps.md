# Packaging trial: steps on a test PC

For the person running the M0 trial. Write each result in the table in `docs/packaging-trial.md`
(or send screenshots). Takes about half a day per PC, most of it waiting.

## What you need
- A Windows 11 PC (or a Windows 11 virtual machine, see the Hyper-V notes in the chat history).
  64-bit, at least 8 GB memory (16 GB better), 30 GB free on drive C:, and an account with
  administrator rights.
- A USB drive (8 GB or more) with both files from `dist\`, side by side:
  `RemFoundrySetup-0.0.1-trial5.exe` and `RemFoundrySetup-0.0.1-trial5-1.bin`.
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

**Pass:** both work. Write down the email and password you used: you need them later.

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

## If something fails
Take a photo of the message. Then run in PowerShell and save the output:
```
Get-Content "C:\Program Files\Rem Foundry\install-result.txt"
wsl -l -v
wsl -d RemFoundry -u root --exec systemctl status remfoundry --no-pager
wsl -d RemFoundry -u root --exec journalctl -u remfoundry --no-pager -n 50
```
These outputs contain no passwords. Do not send the file `/var/lib/remfoundry/.env`.
