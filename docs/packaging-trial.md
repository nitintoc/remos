# Packaging trial (M0, spec 4.6): plan and results

Status: **installer and image scripts written; image not built, installer not run, trial not run.** Results are filled in as each test is done. The decision goes into `docs/decisions/` at the end.

## What the trial installer does
1. Checks Windows 11, processor, memory, disk and graphics, and says in plain words whether the PC is suitable.
2. Switches on WSL 2 (the Virtual Machine Platform feature). It continues by itself if Windows needs a restart.
3. Imports the Rem Foundry image (`.wsl` format, Debian based) as its own WSL distribution.
4. Inside the image: Docker Engine running Postgres 18.7, the API, the web app and `llama-server` with a small model (the sandbox runtime follows in M2). Passwords are created randomly on first start; migrations run.
5. Registers the start at boot, creates a desktop icon and opens the browser on the start screen.

Design: docs/decisions/0006. Only the one address (127.0.0.1:3000) can be reached from outside the image, and only on this PC (spec 4.5).

## Files and how to build
| File | What it does | Checked so far |
|---|---|---|
| `installer/build-image.sh` | On Linux with Docker: builds the containers, saves them, builds the image, writes `dist/remfoundry-<version>.wsl` and `dist/versions-<version>.txt` | `bash -n` only |
| `installer/containers/*.Dockerfile` | API (Python 3.12 from uv.lock) and web (Next.js standalone) containers | web standalone build works on Windows; containers not built |
| `installer/image/` | Debian trixie + systemd + Docker; `wsl.conf`, `wsl-distribution.conf`, `remfoundry.service`, `start.sh`, product `compose.yaml` | `bash -n` only |
| `installer/windows/remfoundry.iss` | Inno Setup script | compiles with Inno Setup 7.1.1 (placeholder payload) |
| `installer/windows/scripts/check-pc.ps1` | Plain-words suitability check | ran on the dev PC: "suitable", warns no graphics card |
| `installer/windows/scripts/prepare-wsl.ps1`, `install-distro.ps1`, `uninstall.ps1` | WSL features and offline WSL install; import, model, start at boot, wait for health; removal | parse check only |

Build: `bash installer/build-image.sh` (Linux), then
`ISCC.exe /DVersion=<v> /DImage=dist\remfoundry-<v>.wsl /DWslMsi=<wsl msi> /DModel=<model.gguf> installer\windows\remfoundry.iss`.
Output: `dist\RemFoundrySetup-<v>.exe` and its `.bin` parts, kept together.

## Open points found in the documentation (23 Dec 2026)
- Microsoft does not document starting a distribution **before anyone logs in**; the S4U scheduled task is an experiment (question 1).
- WSL distributions appear to be registered **per Windows user**. If a different account approves the installer's admin prompt, the distribution belongs to that account. Test with a standard user.
- The **offline WSL `.msi`** file name on the WSL GitHub releases page was not confirmed; pick and pin it when building (question 6).
- `wsl --import` is used with the gzip `.wsl` file; Microsoft documents `wsl --install --from-file` for `.wsl`. Check that import accepts it, otherwise switch.
- **Graphics in WSL**: the pages read say nothing about CUDA, Vulkan or Intel (question 2).
- The image file is copied to Program Files and then imported, so it briefly needs twice its size on disk.

## Decisions
| Question | Options | Recommendation |
|---|---|---|
| Installer tool | Decided: Inno Setup 7.1.1 (decision 0006) | |
| Signing certificate | Decided for the trial: unsigned. Decide before M5 | Certificate or Azure Trusted Signing |
| Local proxy program | Not chosen; the web app's rewrite is the one address for now | Decide before M5 (HTTPS for other PCs, spec 4.7) |
| Small trial model | Any small GGUF model whose licence allows redistribution | Pick in the trial; the M2 model choice is separate |

## Questions, tests and results
| # | Question (must work) | How it is tested | Result |
|---|---|---|---|
| 1 | Starts after a restart, before anybody logs in, and stays running | Scheduled task "at system start" runs the distribution. Restart, do not log in, open the app from a second device or check the health endpoint through a log. Leave it running 24 h | not run |
| 2 | Local AI uses the NVIDIA card | On a PC with NVIDIA: llama-server with CUDA in WSL (`/dev/dxg`), compare tokens per second with CPU. **Also** Intel/AMD integrated graphics through Vulkan in WSL, since most pilot PCs have no card (product-owner answer 2) | not run |
| 3 | gVisor runs inside WSL 2 | Run `runsc` in the image; the sandbox start-up self-test from spec 9.5 must pass. If not, user scripts stay off on Windows | not run |
| 4 | Common antivirus and company settings, on at least two real PCs | Windows Defender with default and strict settings; one other common antivirus; a PC whose antivirus inspects HTTPS traffic (seen on the dev PC); Smart App Control on (it blocked tools on the dev PC) | not run |
| 5 | Survives sleep, a power cut and a Windows update | Sleep and wake; pull the plug while writing to the database, then check the data; install a Windows cumulative update and a WSL update | not run |
| 6 | WSL 2 set up completely offline, and its files may be included | Install from USB on a PC with no network. Check that the WSL package and the Windows feature can be enabled offline, and read the WSL licence for redistribution | not run |
| 7 | The browser on Windows reaches the application reliably | Edge and Chrome at `http://localhost`, after restart, sleep, VPN on, and a company proxy setting. Measure the first-load time after boot | not run |

Also measured: install time, disk use, memory use when idle and while the AI answers, and whether the PC stays usable.

## Test PCs
| PC | Windows | Graphics | Antivirus | Notes |
|---|---|---|---|---|
| Clean Windows 11 (VM or spare PC) | | | | Needed for "done when", clean install without typing a command |
| Real PC 1 | | | | |
| Real PC 2 | | | | |
| PC with NVIDIA, if available | | | | |

## If a required answer is no
If it cannot be fixed within the trial: stop and recommend the prepared computer (the same image on a small Linux workstation), as spec 4.6 says.
