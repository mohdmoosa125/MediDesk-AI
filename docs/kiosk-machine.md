# Kiosk machine: what to buy and how to set it up

This guide covers the touch-screen machine in the waiting hall that interviews the patient and prints the A4 patient sheet. Prices are rough estimates (India, 2026), not quotes.

There are two ways to set it up:

| | **A. Demo box (one machine)** | **B. Hospital set-up (server + kiosks)** |
| --- | --- | --- |
| Purpose | Showing MediDesk; supervised trials with synthetic data | Real OPD use (only after the approvals in `CLAUDE.md` §15) |
| Machines | The kiosk PC runs everything | One server (`docs/deployment.md` §2) plus one or more kiosk PCs |
| Sign-in | Demo accounts open with one click; "Try a demo visit" on the kiosk | Real accounts, passwords and two-step sign-in; visit codes come from reception |
| HTTPS | Not needed (`http://localhost` counts as secure for the microphone) | Required (`docs/deployment.md` §4) |
| Script | `deploy\kiosk\start-demo.ps1` | `deploy\kiosk\start-kiosk.ps1 -Url https://<server>/kiosk` |

## 1. What to buy (per kiosk)

| Item | Minimum | Notes | Rough price |
| --- | --- | --- | --- |
| Touch-screen PC | All-in-one 21.5–24" touch, Windows 11 Pro, Intel i5 / Ryzen 5, **16 GB RAM**, 512 GB SSD, Wi-Fi + **wired LAN** | For the demo box (A), 16 GB RAM is needed because it runs the database and server too. An industrial floor-standing kiosk with the same specs also works. | ₹55,000–90,000 (kiosk enclosure ₹70,000–1,50,000) |
| A4 printer | Mono laser, USB or network, **driver for Windows 11**, ~20 pages/min, duplex not needed | Set it as the Windows **default printer**. Thermal receipt printers do **not** work, because the sheet is A4. | ₹10,000–18,000 |
| Audio | USB handset or headset with microphone, **or** a directional speaker + a noise-cancelling USB microphone | Questions are read aloud. A handset keeps answers private. | ₹1,500–6,000 |
| UPS | 600–1000 VA | So a power cut does not interrupt a patient half-way | ₹4,000–8,000 |
| Paper, toner | A4 70–75 gsm | About 1–2 pages per patient | running cost |
| Optional | Floor stand/enclosure with lockable printer bay; privacy side panels | Stops patients from reaching the keyboard, USB ports and the power button | — |

Before buying, check that the PC has a physical LAN port and that the printer has a Windows 11 driver.

## 2. Set up a demo box (option A), about 1 hour

On the new PC, signed in as a normal (non-administrator) Windows user where possible:

1. Install the following (store downloads and caches on a data drive if the PC has one):
   - Git
   - Docker Desktop
   - `uv` (Python)
   - Node.js 24 (the version in `frontend/Dockerfile`)
   - Google Chrome
2. Copy or clone the MediDesk folder to the PC.
3. In PowerShell, in the MediDesk folder:
   ```powershell
   Copy-Item .env.example .env        # keep DEMO_MODE=true; set the passwords
   powershell -ExecutionPolicy Bypass -File deploy\kiosk\start-demo.ps1
   ```
   The script starts the database, loads the synthetic demo data, starts the API and the web app, and then opens the kiosk full-screen.
4. To open the kiosk automatically every time Windows starts:
   ```powershell
   powershell -ExecutionPolicy Bypass -File deploy\kiosk\install-kiosk-autostart.ps1 -StartServer
   ```
   Docker Desktop must also start with Windows: Docker Desktop → Settings → General → *Start Docker Desktop when you sign in*.
5. **Printer:** in Windows Settings → Printers, set the A4 printer as the default and print a test page. Chrome prints the sheet to it without a dialog (`--kiosk-printing`).
6. **Hindi voice:** in Settings → Time & language → Speech → Add voices, add **Hindi**. Without it the kiosk shows "Voice not available — please read".
7. **Microphone:** in Settings → Privacy → Microphone, allow desktop apps, and pick the handset as the default input device.

Using the demo:
- **Staff screens:** open `http://localhost:5173/login` in a normal browser window (or on another PC with the server's address). Click a demo account; no password is needed.
- **Kiosk:** tap **Try a demo visit**. A synthetic patient and visit are created and the interview starts. At the end the patient sheet prints.
- **Leaving kiosk mode:** press `Alt+F4`. The script reopens the kiosk after 3 seconds. To stop for good, close the minimised "MediDesk" PowerShell windows, or run `start-demo.ps1 -Stop`.

## 3. Hospital set-up (option B)

1. Install the server as described in `docs/deployment.md`:
   - Linux host, HTTPS, `DEMO_MODE=false` (the one-click demo sign-in and "Try a demo visit" then disappear);
   - backups;
   - two-step sign-in.
2. On each kiosk PC: install Chrome, then copy only the `deploy\kiosk` folder and run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File install-kiosk-autostart.ps1 -Url https://opd.hospital.lan/kiosk
   ```
   The kiosk PC must trust the server's certificate (`docs/deployment.md` §4, `export-ca`).
3. Basic hardening:
   - Use a dedicated standard Windows user with automatic sign-in. Set it with Windows Settings → Accounts or `netplwiz`, which needs an administrator.
   - Turn off sleep and the screen saver.
   - Turn off Windows Update restarts during OPD hours.
   - Cover the USB ports and the power button in the enclosure.
4. Lock the kiosk down. See the next subsection.
5. Walk through the kiosk checklist in `docs/deployment.md` §5.6.

### Lock the kiosk down (not tested)

Documentation only: none of this has been tried on real kiosk hardware. Test it on the machine you buy. Without it, a patient can reach the Windows key, Task Manager, other apps, USB drives and the browser's developer tools.

- **Windows Assigned Access (kiosk mode) or Shell Launcher.** On Windows 11 Pro, Settings → Accounts → Other users → Set up a kiosk creates a restricted account that runs one app (Edge). For Chrome, use Shell Launcher v2 (Windows Enterprise/Education) or a custom shell with the dedicated user running `start-kiosk.ps1`. Either way, use a dedicated standard (non-administrator) user and keep the administrator account for maintenance only.
- **Browser profile.** `start-kiosk.ps1` keeps the kiosk profile in `%LOCALAPPDATA%\MediDeskKiosk\profile` (not in the repository folder). Change it with `-ProfileDir`.
- **Chrome managed policies** (registry `HKLM\SOFTWARE\Policies\Google\Chrome`, or Group Policy):
  - `DeveloperToolsAvailability` = 2 (developer tools blocked);
  - `DownloadRestrictions` = 3 (all downloads blocked);
  - `IncognitoModeAvailability` = 1 (private windows disabled);
  - `URLBlocklist` = `*` with `URLAllowlist` = the MediDesk server address only (for example `https://opd.hospital.lan`);
  - optional: `PasswordManagerEnabled` = 0, `TranslateEnabled` = 0.
- **Windows.** Turn off Task Manager, Lock and Change password for this user (Group Policy: User Configuration → Administrative Templates → System → Ctrl+Alt+Del Options). Block removable storage (Computer Configuration → Administrative Templates → System → Removable Storage Access → All Removable Storage classes: Deny all access). Disable the on-screen keyboard shortcuts you do not need, and use a BIOS password with USB boot disabled.
- **Disk.** Turn on BitLocker on the kiosk PC if it holds anything beyond the browser.

## 4. Before real patients

The demo box is for demonstration only. Real patients need everything listed under "Before any real patient use" in `CLAUDE.md` §15, including:
- clinician approval of the questions, safety rules and test list;
- the legal review of the privacy notice;
- the CDSCO position;
- the hosted-AI quality runs;
- a supervised pilot.

## 5. Not tested yet

These scripts were syntax-checked and run on the development PC only. Still untested:
- a real touch-screen kiosk;
- a real A4 printer with `--kiosk-printing`;
- Microsoft Edge kiosk mode (the script uses Edge only when Chrome is missing);
- the Hindi Windows voice;
- automatic sign-in.

Test each of these on the machine you buy before showing it to patients.
