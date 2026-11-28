# MediDesk AI — on-premise deployment (hospital LAN)

This guide installs MediDesk AI on one server inside a hospital network, for one outpatient
department (OPD) of roughly 300–800 patients a day. It covers hardware, network, TLS
certificates, installation, first run, upgrades, rollback and the go-live checklist.
Day-to-day running (checks, backups, incidents, key rotation) is in
[operations.md](operations.md).

> MediDesk AI is not clinically validated or approved. Installing it is **not** permission to
> use it with real patients. Complete the go-live checklist at the end first, including every
> item in `CLAUDE.md` section 15.

All commands are shown for **Windows PowerShell** (`.ps1`) and **Linux** (`.sh`). Run them from
the folder that holds the MediDesk files (the "repository root", e.g. `D:\medidesk` or
`/opt/medidesk`).

---

## 1. What runs where

| Container | Image | Purpose | Reachable from |
| --- | --- | --- | --- |
| `web` | `medidesk-web` (Caddy 2.11.9 + the built React app) | HTTPS, HTTP→HTTPS redirect, static app, proxies `/api/*` to the API, security headers | The LAN (ports 443 and 80) — **the only published service** |
| `migrate` | `medidesk-api` (same image) | One-shot: applies database migrations (`alembic upgrade head`) as the schema owner, then exits 0. Runs on every `compose up -d`; the API starts only after it succeeded. The only container with the schema owner password | — (database only) |
| `api` | `medidesk-api` (Python 3.12, FastAPI, uvicorn, 1 worker) | The application and the background AI worker. Uses only the data-only runtime login | `web` only. **No route out** (internal networks only) |
| `db` | `postgres:18.6` | The database. Archives WAL continuously for point-in-time recovery | `api`, `backup` only (no route to the LAN or internet) |
| `backup` | `postgres:18.6` | Nightly `pg_dump`, weekly base backup, encrypted off-site copies, restore checks | — |
| `backup-init` | `postgres:18.6` | One-shot: prepares the backup folder at every start | — |
| `stt` (optional) | a self-hosted speech-to-text server, compose profile `stt` | Turns voice recordings into text on the server (no audio leaves the hospital) | `api` only |
| `egress-proxy` (optional) | `medidesk-egress-proxy` (Squid 7 on Alpine 3.24), compose profile `egress` | The API's **only** way out: HTTPS to an allow-list of host names (approved hosted AI, remote speech-to-text), section 3.1 | `api` only |

Docker networks: `backend` (internal: db, api, backup, stt), `edge` (internal, fixed subnet:
web ↔ api), `egress` (internal: api ↔ egress-proxy), `public` (web only: published ports and
ACME traffic) and `outbound` (egress-proxy only, created with the `egress` profile). "Internal"
networks have no route to the LAN or the internet.

Files: `deploy/docker-compose.prod.yml` (the stack), `deploy/Caddyfile` (web server),
`deploy/.env.production` (your settings and secrets — created from
`deploy/.env.production.example`), `deploy/scripts/` (operator scripts), `backend/Dockerfile`,
`frontend/Dockerfile`, `deploy/egress-proxy/` (allow-list proxy image).

**Caddy version.** The web image pins an exact Caddy patch release (`CADDY_VERSION` in
`frontend/Dockerfile`; the DNS flavour uses the matching `caddy:<version>-builder-alpine`). It
was moved from 2.10 to **2.11.9** (released 2026-11-05) because the 2.10 line receives no fixes
and the 2.11.x releases fix advisories that touch features this configuration uses: path and
file matcher bypasses (CVE-2026-27585, CVE-2026-27587, GHSA-25cw-38mq-q7m6), an unbounded
request-body buffer (CVE-2026-77281), hop-by-hop headers leaking through `reverse_proxy`
(CVE-2026-55458), cross-origin config loading through the admin API (CVE-2026-27589; our admin
API listens on the container's loopback only), and Go runtime CVEs. Response headers, CSP, body limits and access-log redaction were compared
before and after the upgrade and are unchanged. Check for new patch releases monthly
(operations.md section 1).

Security built into the stack: the API and database are never published; the API has no route
to the internet or the LAN unless the `egress` profile is turned on, and then only to the
allow-listed host names (section 3.1); containers run as
unprivileged users with all Linux capabilities dropped, read-only file systems and
`no-new-privileges` (except the one-shot folder setup and the database itself); the database
has **two logins, neither a superuser**: a schema owner (`POSTGRES_OWNER_USER`) used only by
the one-shot `migrate` service and for restores (the `api` container never receives its
password), and the runtime login of the application (`POSTGRES_APP_USER`) with data-only
rights — it cannot alter, create, drop or truncate tables, cannot disable the append-only audit
trigger and can only read the schema version table `alembic_version` (operations.md, "Database
logins"; checked by `health-check`); the API refuses to start with unsafe
settings (demo mode, mock AI or speech providers, weak secrets, insecure cookies); access logs
remove query strings, intake codes (`/i/<code>`) and credential headers; database logs omit row
values (`log_error_verbosity=terse`) and failing statements.

## 2. Hardware sizing

Estimates for one OPD with 300–800 registrations a day, most activity between 08:00 and 14:00.
A load test (2026-11-18, `docs/performance.md`) confirmed the text-intake column: one API
process carried 120 patients + 40 staff screens with no errors at ~⅓ of a CPU core. Repeat it on
the pilot server with the real AI provider during pilot preparation. Measured idle use of the whole stack is about 170 MB of memory.

| | Text intake only (no local speech-to-text) | With local speech-to-text on CPU | With local speech-to-text on GPU (recommended for Hindi voice) |
| --- | --- | --- | --- |
| CPU | 4 cores (x86-64) | 12–16 cores | 8 cores |
| Memory | 8 GB | 32 GB | 32 GB |
| GPU | — | — | NVIDIA, 8–16 GB VRAM (e.g. T4, L4, RTX 4000 class) |
| System + Docker disk | 2 × 256 GB SSD, mirrored (RAID 1) | 2 × 512 GB SSD, mirrored (models are several GB) | 2 × 512 GB SSD, mirrored |
| Backup disk | 1–2 TB, **separate physical disk** (or NAS), encrypted | same | same |
| Network | 1 Gbit/s wired, static IP | same | same |
| Power | UPS with at least 15 minutes and automatic clean shutdown | same | same |

Notes:
- **Database growth** (rough): 50–100 KB per visit including answers, report versions and the
  audit trail → up to about 30 GB a year at 800 visits/day. Archived WAL is compressed; budget
  a few GB per week. Nightly dumps are much smaller than the database.
- **Speech-to-text**: voice clips are at most 30 seconds. Small Whisper models run on CPU at
  roughly a third of real time per clip on 4 cores, but their Hindi accuracy is weak; the
  medium / large-v3 models give much better Hindi and need a GPU to answer within a few seconds.
  Expect a peak of a few recordings per minute. The `stt` container is limited to 4 CPUs / 6 GB by
  default (`STT_CPUS`, `STT_MEMORY`).
- **Host operating system**: Linux is the recommended host (Ubuntu Server 24.04 LTS or Debian 13
  with Docker Engine). On **Windows Server**, run MediDesk inside a Linux virtual machine
  (Hyper-V) and follow the Linux instructions in that VM: the images are Linux images, and Docker
  Desktop is not meant for servers. Docker Desktop on a Windows 10/11 Pro machine works for a
  test or a short supervised pilot, but **it does not pass the patient's real IP address to the
  containers** — every phone then appears as the same client and the intake-code guessing limit
  (20 failed attempts per address per 10 minutes) is shared by everyone. A Linux host keeps real
  addresses.

## 3. Network, Wi-Fi and time

- Give the server a **static IP** and a **DNS name** on the hospital DNS, e.g. `opd.hospital.lan`
  (or a real domain, see TLS below). Use the name everywhere; IP addresses work but complicate
  certificates.
- Open **TCP 443** (and TCP 80, which only redirects to HTTPS) from the staff network, the kiosk
  network and the patient Wi-Fi to the server. Nothing else needs to reach the server from the
  LAN. Administrators reach the server over SSH / RDP from the IT network only.
  - Windows (inside a Windows host running Docker Desktop):
    `New-NetFirewallRule -DisplayName "MediDesk HTTPS" -Direction Inbound -Protocol TCP -LocalPort 443,80 -Action Allow`
  - Linux: Docker publishes ports past `ufw`/`firewalld`. Restrict exposure with
    `MEDIDESK_BIND_ADDRESS=<server LAN IP>` in the env file and, if needed, rules in the
    `DOCKER-USER` iptables chain.
- **Patient Wi-Fi**: a separate guest VLAN with client isolation; it must resolve the MediDesk
  name and reach the server on 443 only. Captive portals must allow the MediDesk address, or
  patients get stuck at the portal. Test with several common Android and iPhone models.
- **Microphone needs HTTPS**: browsers allow voice recording only on HTTPS pages with a
  certificate the device trusts. Personal phones cannot reasonably be asked to install a
  hospital CA — for voice on patient phones use a publicly trusted certificate (TLS option A).
- **Outbound internet**: not needed for normal running. Only needed for building images, for an
  approved hosted AI provider or a remote speech-to-text engine (only through the egress proxy,
  section 3.1), for ACME certificates (option A, the `web` container) and for a one-time speech
  model download (section 6). A hospital firewall rule allowing the server only these
  destinations is a good second layer.
- **Time synchronisation** (audit trail, CERT-In and log correlation all depend on it): sync
  the host with the Indian national time servers. Containers use the host clock.
  - Windows (host or the Hyper-V host):
    ```powershell
    w32tm /config /manualpeerlist:"samay1.nic.in time.nplindia.org" /syncfromflags:manual /reliable:yes /update
    Restart-Service w32time; w32tm /resync; w32tm /query /status
    ```
  - Linux (chrony): in `/etc/chrony/chrony.conf` replace the `pool` lines with
    `server samay1.nic.in iburst` and `server time.nplindia.org iburst`, then
    `sudo systemctl restart chrony && chronyc sources -v`.
  If the hospital has its own NTP server that follows these, use it instead.

### 3.1 Outbound internet (egress): off by default, allow-list only

The `api` container sits only on internal Docker networks: it reaches the database, Caddy and
the optional local `stt` container, but **nothing on the LAN or the internet** (no route, no
external DNS). This is the default and is right for `AI_PROVIDER=disabled` and for local
speech-to-text. `health-check` proves it every hour (section "Outbound internet": direct
connections to 1.1.1.1, 8.8.8.8 and example.com must fail).

Turn egress on **only** after the hospital has approved a hosted AI provider (Amazon Bedrock in
Mumbai, `AI_PROVIDER=anthropic_bedrock`) or a remote speech-to-text engine:

1. In `deploy/.env.production`:
   ```
   COMPOSE_PROFILES=egress                 # with local speech-to-text too: egress,stt
   EGRESS_ALLOWED_HOSTS=bedrock-runtime.ap-south-1.amazonaws.com
   EGRESS_ALLOWED_PORTS=443
   ```
   `EGRESS_ALLOWED_HOSTS` is a comma-separated list of exact host names. Bedrock:
   `bedrock-runtime.<AWS_REGION>.amazonaws.com` (`AWS_REGION` is `ap-south-1` by default, or
   `ap-south-2`). A remote speech-to-text engine must use HTTPS (`STT_BASE_URL=https://<host>`):
   add `<host>` (and its port to `EGRESS_ALLOWED_PORTS` if it is not 443). A leading dot
   (`.example.org`) allows a whole domain — do not use it for cloud domains such as
   `.amazonaws.com`. IP addresses and wildcards are ignored (logged at start).
2. `compose.ps1 up -d --build` (builds the small `medidesk-egress-proxy` image and recreates
   the API), then `health-check.ps1`: it must report `egress ON`, "egress-proxy refuses hosts
   that are not allow-listed" and "egress-proxy reaches <first allowed host>:443", and it warns
   if `AI_PROVIDER` / `AWS_REGION` / `STT_BASE_URL` do not match the allow-list.

How it works: the `egress-proxy` container (Squid, unprivileged, read-only, no capabilities) is
the only container on both the internal `egress` network and the `outbound` network. The API
always has `HTTPS_PROXY=http://egress-proxy:3128` and
`NO_PROXY=localhost,127.0.0.1,::1,db,api,web,stt,egress-proxy`; the Anthropic SDK and the
speech-to-text client (both `httpx`) follow these variables, so local services are reached
directly and everything else goes through the proxy. The proxy accepts only `CONNECT`
(HTTPS tunnels) to allow-listed names on allowed ports, checks the name **before** any DNS
lookup, refuses loopback and link-local (cloud metadata) destinations and IP literals, and
never sees the content (TLS is end to end). Each tunnel is logged (`compose.ps1 logs
egress-proxy`: time, destination host:port, allowed or `TCP_DENIED/403`). Without the profile
the proxy does not exist, so a hosted AI call fails at once and the intake falls back to the
Basic Draft.

Turn egress off again: set `COMPOSE_PROFILES=` (empty, or remove `egress`), then
`compose.ps1 --profile egress rm -sf egress-proxy` (a plain `up -d` leaves a running proxy in
place; `health-check` reports a leftover proxy as a problem).

Not covered by the proxy: the `web` container keeps its own outbound route on the `public`
network (needed for ACME certificates, option A below); off-site backup copies are made by the
host (`offsite-copy`), not by a container; image builds use the host's internet access.

## 4. TLS certificates

Set `MEDIDESK_TLS_MODE` in `deploy/.env.production`. Every name/IP that devices use must be in
`MEDIDESK_SITE_ADDRESSES`; `PUBLIC_BASE_URL` (QR codes) and `ALLOWED_ORIGINS` must use the same
`https://` address. HSTS is sent for one year (without `includeSubDomains`), so once a browser
has used MediDesk over HTTPS it will refuse an untrusted certificate — install trust first.

### Option A (preferred for patient phones): real domain + ACME DNS-01, `acme-dns`

Use a sub-domain the hospital owns, e.g. `opd.cityhospital.in`, with **split-horizon DNS**: the
hospital's internal DNS answers with the server's LAN IP; the public DNS zone only needs to allow
the ACME DNS challenge (no public A record is required, the server stays unreachable from the
internet). Caddy obtains and renews a publicly trusted certificate automatically, so every phone
trusts it and voice works. Public certificate lifetimes are getting shorter (towards ~45 days by
2028); renewal is automatic, the health check warns if it stops.

1. Choose a DNS provider with an API supported by a Caddy DNS plugin (list:
   https://github.com/caddy-dns). Create an API token limited to that zone's DNS records.
2. In the env file: `MEDIDESK_TLS_MODE=acme-dns`, `MEDIDESK_CADDY_FLAVOR=dns`,
   `MEDIDESK_CADDY_DNS_MODULE=github.com/caddy-dns/<provider>`, `MEDIDESK_ACME_DNS_PROVIDER=<provider>`,
   `MEDIDESK_ACME_DNS_API_TOKEN=<token>`, `MEDIDESK_ACME_EMAIL=<it-contact@hospital>`.
   Providers that need more than one credential need their own lines in the `(tls-acme-dns)`
   block of `deploy/Caddyfile` (see the plugin's README).
3. Rebuild the web image: `compose.ps1 up -d --build web` (the DNS build downloads the plugin;
   issuing a real certificate is **not tested in this release** — test it on a staging server
   first).
4. The web container needs outbound HTTPS to the ACME CA and the DNS provider API (it has its
   own route on the `public` network; the API's egress setting does not affect it). The DNS
   build was checked in this release (Caddy 2.11.9 with `github.com/caddy-dns/cloudflare`
   compiles and lists the module), but certificate issuance itself is still untested.

### Option B (fallback): Caddy's internal CA, `internal` (default)

Works without internet. Caddy creates its own root CA (valid 10 years) and short-lived server
certificates that renew automatically. Every device must trust the root CA:

1. After the first start: `.\deploy\scripts\export-ca.ps1` (or `export-ca.sh`) writes
   `deploy/ca-export/medidesk-root-ca.crt` and prints its SHA-256 fingerprint.
2. Install it on staff PCs and kiosks (managed devices):
   - Windows (one PC, as administrator):
     `Import-Certificate -FilePath .\medidesk-root-ca.crt -CertStoreLocation Cert:\LocalMachine\Root`
   - Many Windows PCs: Group Policy → Computer Configuration → Policies → Windows Settings →
     Security Settings → Public Key Policies → Trusted Root Certification Authorities → Import.
   - Linux kiosks: copy to `/usr/local/share/ca-certificates/medidesk-root-ca.crt`, run
     `sudo update-ca-certificates`; Firefox may also need its policy `ImportEnterpriseRoots`.
   - Managed Android / iOS tablets: push the CA with the MDM profile (Android user-installed
     CAs are ignored by many apps but Chrome accepts them; iOS needs "Full Trust" enabled in
     Settings → General → About → Certificate Trust Settings).
3. Compare the fingerprint on each device with the one printed by the script.
4. Patient phones will show a certificate warning and voice will not work reliably — use
   option A for phones, or let patients use the kiosk / staff-assisted intake.

The CA's private key lives in the `caddy_data` volume. If that volume is lost, Caddy creates a
**new** CA and every device must trust it again. Keep a protected copy (it is a secret — store
it like the env file): `.\deploy\scripts\compose.ps1 cp web:/data/caddy/pki .\ca-key-backup`.

### Option C: certificate from the hospital CA or a purchased certificate, `files`

Put `fullchain.pem` and `privkey.pem` in `deploy/certs/` (see `deploy/certs/README.md`), set
`MEDIDESK_TLS_MODE=files`, start or reload (`compose.ps1 exec web caddy reload --config /etc/caddy/Caddyfile`).
You must renew it yourself; the health check warns 21 days before expiry. A hospital-CA
certificate has the same phone limitation as option B.

### Devices that use the IP address

Clients that open `https://<IP>` send no server name. List the IP in
`MEDIDESK_SITE_ADDRESSES` and set `MEDIDESK_DEFAULT_SNI=<IP>` (option B or C only — public CAs do
not issue certificates for private IPs).

### 4.1 Security keys and passkeys (two-step sign-in)

Staff can use a security key (for example a YubiKey) or a phone/computer passkey as their second sign-in step, instead of or as well as an authenticator app. Keys are tied to the address staff type in the browser. Leave `WEBAUTHN_RP_ID` / `WEBAUTHN_ORIGINS` empty to use the host of `PUBLIC_BASE_URL`, or set them explicitly (`WEBAUTHN_RP_ID=opd.hospital.lan`, `WEBAUTHN_ORIGINS=https://opd.hospital.lan`). It must be a **real domain name with HTTPS** — staff who open MediDesk by IP address cannot use keys (the key endpoints answer 503 `webauthn_not_configured` when production is not set up this way). Changing the domain later makes existing keys unusable; staff then sign in with their authenticator app or recovery code (or an admin resets two-step sign-in) and add their key again.

## 5. Install

### 5.1 Prerequisites

- Linux host: Docker Engine 27+ with the compose plugin (https://docs.docker.com/engine/install/),
  `curl`, `openssl` (for the scripts). Add the admin user to the `docker` group or use `sudo`.
- Windows 10/11 Pro test host: Docker Desktop with the WSL 2 backend; keep Docker's data on a
  large drive (Settings → Resources → Disk image location).
- Building the images needs internet (base images, npm and PyPI packages). For an offline server,
  build on another machine and transfer:
  `docker save medidesk-api:1.0.0 medidesk-web:1.0.0 postgres:18.6 -o medidesk-1.0.0.tar`, copy,
  then `docker load -i medidesk-1.0.0.tar` (about 96 + 38 MB compressed for the MediDesk images).
  With the egress profile add `medidesk-egress-proxy:1.0.0` (about 11 MB compressed).

### 5.2 Configure

```powershell
# Windows                                              # Linux: same steps with the .sh scripts
Copy-Item deploy\.env.production.example deploy\.env.production
.\deploy\scripts\generate-secrets.ps1 -Fill            # sh deploy/scripts/generate-secrets.sh --fill
notepad deploy\.env.production                         # set the addresses, TLS mode, backup folder
```
Edit at least: `MEDIDESK_SITE_ADDRESSES`, `MEDIDESK_DEFAULT_SNI`, `PUBLIC_BASE_URL`,
`ALLOWED_ORIGINS`, `MEDIDESK_TLS_MODE`, `MEDIDESK_BACKUP_DIR` (a different physical disk),
`MEDIDESK_VERSION` (your release tag, e.g. `1.0.0`). Leave `AI_PROVIDER=disabled` and
`STT_PROVIDER=disabled` until the hospital approves a provider.

Protect the file: Linux `chmod 600 deploy/.env.production`; Windows: remove inherited
permissions so only Administrators can read it. Store a copy in the hospital's password safe.

### 5.3 Start

```powershell
.\deploy\scripts\compose.ps1 up -d --build      # sh deploy/scripts/compose.sh up -d --build
.\deploy\scripts\compose.ps1 ps                 # all services "running (healthy)" after ~1 minute
```
On first start the database creates the two logins (schema owner and runtime login) and the
database, the `migrate` service applies all migrations and exits (`compose.ps1 ps -a` shows it as
`exited (0)`), then the API starts, and the backup service takes its first dump and base backup.

### 5.4 First run

```powershell
.\deploy\scripts\first-run.ps1 -FacilityName "City Hospital OPD"
# sh deploy/scripts/first-run.sh "City Hospital OPD"
```
This runs `python -m scripts.setup_facility` inside the API container: it creates the Facility,
the first Facility Admin (username `admin`) and prints a **temporary password once** (must be
changed at first sign-in), plus the sample questionnaire (draft), sample privacy notice and the
placeholder safety rules (inactive until a Clinician Approver approves them). It also exports
the local root CA. Then, in the app: create staff accounts, give one clinician the
`clinician_approver` permission, turn on "Two-step sign-in required" for admins/approvers,
approve and publish the questionnaire, review/approve the safety rules.

Then run the health check (`health-check.ps1` / `.sh`, all checks must pass) and schedule the
recurring tasks below.

### 5.5 Scheduled tasks

| Task | When | Command |
| --- | --- | --- |
| Health check | hourly (alert IT on non-zero exit) | `health-check.ps1` / `health-check.sh` |
| Archive logs (≥ 1 year retention) | daily 00:30 | `archive-logs.ps1` / `archive-logs.sh` |
| Copy encrypted backups off the server | daily 03:00 | `offsite-copy.ps1 -Destination \\nas\medidesk` / `offsite-copy.sh /mnt/nas/medidesk` |
| Restore drill | before the pilot, then quarterly (manual) | `restore.ps1 -File <latest dump>` |
| Intake / voice / sign-in cleanup — **only if `AI_WORKER_ENABLED=false`** (the worker does it every 10 min) | every 10–15 min | `compose.ps1 exec -T api python -m scripts.voice_cleanup` (`compose.sh` on Linux): closes abandoned intake sessions, discards unconfirmed transcripts, deletes expired retained audio and sign-in sessions that ended over 30 days ago |

The nightly dump (01:30) and weekly base backup (Sunday) run inside the `backup` container; no
host task is needed for them.

**`offsite-copy` copies only the encrypted dumps** (`offsite/*.gpg` and their checksums). It does **not** copy the base backups (`base/`) or the WAL archive (`wal/`), which are what point-in-time recovery needs. If the host is lost, those are lost too. Copy them off the host as well, to storage that is encrypted at rest or over an encrypted link, for example:
```
# Linux (daily, after the offsite-copy task); --dry-run first
rsync -rt --delete /srv/medidesk-backups/base/ /mnt/nas/medidesk-pitr/base/
rsync -rt /srv/medidesk-backups/wal/ /mnt/nas/medidesk-pitr/wal/      # no --delete: keep every WAL file
# Windows (robocopy; /MIR on base, no purge on wal)
robocopy D:\medidesk-backups\base \\nas\medidesk-pitr\base /MIR /R:2 /W:5
robocopy D:\medidesk-backups\wal  \\nas\medidesk-pitr\wal  /E /R:2 /W:5
```
`base/` and `wal/` are **not** GPG-encrypted by the scripts, so the destination must be an encrypted disk or share (BitLocker / LUKS / an encrypted NAS volume), or the files must be encrypted before they leave. Run the copy often enough to match the recovery target (WAL: at least hourly). Verify one off-host copy with a PITR rehearsal (operations.md section 3.3).

Windows Task Scheduler example (run as an administrator account, whether logged on or not):
```powershell
$a = New-ScheduledTaskAction -Execute powershell.exe -Argument '-NoProfile -ExecutionPolicy Bypass -File "D:\medidesk\deploy\scripts\archive-logs.ps1"' -WorkingDirectory 'D:\medidesk'
Register-ScheduledTask -TaskName 'MediDesk archive logs' -Action $a -Trigger (New-ScheduledTaskTrigger -Daily -At 00:30) -RunLevel Highest -User 'SYSTEM'
```
Linux cron (`sudo crontab -e`):
```
30 0 * * *  cd /opt/medidesk && sh deploy/scripts/archive-logs.sh >> /var/log/medidesk-tasks.log 2>&1
0  3 * * *  cd /opt/medidesk && sh deploy/scripts/offsite-copy.sh /mnt/nas/medidesk >> /var/log/medidesk-tasks.log 2>&1
5  * * * *  cd /opt/medidesk && sh deploy/scripts/health-check.sh > /var/log/medidesk-health.log 2>&1 || logger -p user.err "MediDesk health check failed"
```

## 5.6 Kiosk AI interview and printed patient sheet

**Switch it on:** go to Admin → Facility, turn on `kiosk_interview_enabled`, and keep the follow-up cap at 8 unless the clinical lead asks otherwise. Then check:
- **Test list:** a Clinician Approver (not the person who added each entry) approves the list under Admin → Test catalogue. Without approved entries, sheets print "No test suggestions".
- **Hosted AI:** a passing quality run is needed for both prompts, `intake-draft-v3` (`scripts.ai_quality_suite`) and `kiosk-interview-v1` (`--suite interview`). Without one, the kiosk silently uses the fixed questions and the Basic sheet.

**Kiosk PC:**
- **Start the kiosk with the script:** run `deploy\kiosk\start-kiosk.ps1 -Url https://<server>/kiosk` (or `install-kiosk-autostart.ps1` for sign-in start). It starts Chrome/Edge with `--kiosk --kiosk-printing` and the other flags it needs, and restarts the browser if it closes; see `docs/kiosk-machine.md`. Do not copy a shorter command line by hand.  `chrome.exe --kiosk --kiosk-printing https://<server>/kiosk`
  Set the A4 printer as the Windows default printer, with margins left at the default.
- **HTTPS:** the server must use HTTPS with a certificate the kiosk trusts. Microphone and text-to-speech need a secure context.
- **Hindi voice:** install a Hindi Windows voice (Settings → Time & language → Speech → Add voices → Hindi). Without it the kiosk shows "Voice not available — please read" and continues silently.
- **Privacy:** use headphones or a directional speaker; questions are spoken aloud.

**Behaviour:**
- After submit, the kiosk fetches the sheet once using a 10-minute single-use token. The server waits up to `SHEET_AI_WAIT_SECONDS` (default 25) for the AI draft, then prints the Basic version.
- The kiosk resets only after printing has settled.
- If printing fails, staff use **Print sheet / Reprint sheet** on the visit page.

**Paper:** the sheet is A4, 1–2 pages, black and white.

**Not tested yet:** real printers, `--kiosk-printing` on the target hardware, and Hindi voices on the target kiosk. Test these before the pilot.

## 6. Optional: local speech-to-text (voice)

Not started by default; **not tested in this release** (the models are several GB). Any server
with an OpenAI-compatible `POST /v1/audio/transcriptions` works (for example a faster-whisper
based server such as Speaches).

1. Choose and **pin** the image in the env file: `STT_IMAGE=<image>:<exact version>` (avoid
   `latest`). Set `STT_CPUS` / `STT_MEMORY`; for a GPU add a `deploy.resources.reservations.devices`
   entry for the `stt` service (NVIDIA Container Toolkit required).
2. Start it: `compose.ps1 --profile stt up -d stt`.
3. Download the model once. The `stt` container has no internet (internal network). Give it a
   temporary network of its own, download using the server's own instructions, then remove it:
   ```
   docker network create medidesk-stt-download
   docker network connect medidesk-stt-download medidesk-prod-stt-1
   # ... download the model (e.g. Systran/faster-whisper-medium) as the server's docs describe ...
   docker network disconnect medidesk-stt-download medidesk-prod-stt-1
   docker network rm medidesk-stt-download
   ```
   The model is kept in the `stt_models` volume. (Earlier releases used the `edge` network for
   this; `edge` is now internal and has no internet.) For an offline server, copy the model
   files into the volume instead.
4. In the env file: `STT_PROVIDER=openai_compatible`, `STT_BASE_URL=http://stt:8000`,
   `STT_MODEL=<model id>`; apply with `compose.ps1 up -d api`. The API reaches the local `stt`
   container directly (it is in `NO_PROXY`); no egress is needed. To keep the `stt` service
   started by every `compose.ps1 up -d`, put `stt` in `COMPOSE_PROFILES` (e.g. `stt` or
   `egress,stt`). A **remote** engine on another server instead needs HTTPS and the egress
   profile (section 3.1).
5. In the app (Facility Admin): turn voice on. Record a 10-second test answer in Hindi and in
   English on a kiosk and on a phone; check the transcript and the time it takes.
   Audio is deleted after transcription unless a Facility enables retention; retained audio is
   stored in the `voice_audio` volume (not included in the database backups — see operations).
   Voice clips are limited to 30 seconds / 4 MB; Caddy accepts up to 8 MB on the voice upload
   paths and 2 MB on all other API requests.

## 7. Upgrade

1. Read the release notes (new settings, migrations). Tell the OPD; choose a quiet time.
2. Save logs and take a backup:
   `archive-logs.ps1` then `backup-now.ps1 -Base` (`archive-logs.sh`, `backup-now.sh --base`).
3. Note the current version: `MEDIDESK_VERSION` in the env file and `docker images medidesk-*`.
4. Put the new release files in place (keep `deploy/.env.production`, `deploy/backups`,
   `deploy/certs`, `deploy/ca-export`, `deploy/logs`). Compare `.env.production.example` with
   your env file and add new settings.
5. Set `MEDIDESK_VERSION=<new version>` and run `compose.ps1 up -d --build`. The one-shot
   `migrate` service applies new migrations (`alembic upgrade head`, as the schema owner login)
   and the API starts only after it finished successfully. If `migrate` fails, the API is not
   started: read `compose.ps1 logs migrate`, fix the cause, run `compose.ps1 up -d` again
   (or only the migrations: `compose.ps1 run --rm migrate`).
   **First upgrade to the release with the `migrate` service** (your compose file still passed
   `MIGRATION_DATABASE_URL` to `api`): after this step run `upgrade-db-roles` once (section 7.1;
   idempotent, about a minute of downtime). It makes `alembic_version` read-only for the
   runtime login; until then `health-check` reports it. Tested on a running stack.
   **First upgrade to the two-login release** (your env file has no `POSTGRES_OWNER_PASSWORD`
   line yet): do section 7.1 instead of this step — compose refuses to start without it.
   **First upgrade to the egress-restricted release** (Caddy 2.11.9, internal `edge` network):
   nothing to do by hand — compose removes and re-creates the `edge` network as internal and
   recreates `api` and `web` (about a minute of downtime; tested on a running stack). If the
   hospital already uses a hosted AI provider or a remote speech-to-text engine, add the
   section 3.1 settings to the env file **before** this step, or those calls stop working
   (AI falls back to the Basic Draft).
6. Check: `compose.ps1 ps` (healthy), `health-check`, sign in, run one synthetic intake end to end.

### 7.1 Once: upgrade to two database logins

Earlier releases used **one** database login that owned every table, so the running API could
have altered tables or disabled the append-only audit trigger. From this release the runtime
login has data-only rights and a separate **schema owner** login applies migrations (details:
operations.md, "Database logins"). Existing installations convert once (about a minute of
downtime; the data is not touched, only ownership and permissions):

```powershell
.\deploy\scripts\backup-now.ps1 -Base          # if not already done in step 2
.\deploy\scripts\compose.ps1 build             # new images (offline servers: docker load)
.\deploy\scripts\upgrade-db-roles.ps1          # sh deploy/scripts/upgrade-db-roles.sh
.\deploy\scripts\health-check.ps1              # "Database logins (least privilege)" must be ok
```

`upgrade-db-roles` is idempotent (safe to run again) and:
1. adds `POSTGRES_OWNER_USER=medidesk_owner` and a new random `POSTGRES_OWNER_PASSWORD` to
   `deploy/.env.production` if they are missing (a copy of the old file is kept as
   `.env.production.bak-<time>`);
2. stops the API and the backup service and restarts the database with the new settings;
3. creates the schema owner login and sets both logins' passwords from the env file (passed on
   stdin, never on a command line);
4. in one transaction: makes the schema owner own the database, the `public` schema and every
   table, sequence, function and type (`REASSIGN OWNED`), gives the runtime login `CONNECT`,
   `USAGE` on the schema, `SELECT/INSERT/UPDATE/DELETE` on all tables (only `SELECT` on
   `alembic_version`), `USAGE/SELECT` on all sequences, and default privileges so tables created
   by future migrations are covered;
5. verifies the result (`db-roles.sh verify`), starts everything (the `migrate` service applies
   migrations as the schema owner, then the API starts) and prints `alembic current`.

Then store the updated env file in the password safe and delete the `.bak-<time>` copy.
The database login names stay as they were (`POSTGRES_APP_USER`, default `medidesk`, becomes the
runtime login), so `DATABASE_URL` does not change.

If it stops with `FAILED`, nothing was half-applied (step 4 is one transaction): read the
message, fix the cause, run it again. A later rollback (section 8) does not need to undo the
two-login layout: restores always re-create it, and older images only run migrations that are
already applied. (After a rollback to a release without the `migrate` service, that release's
`health-check` reports `alembic_version` as lacking write rights for the runtime login; this is
harmless, or run that release's `upgrade-db-roles` once.)

## 8. Rollback

- **No new migrations in the release** (release notes say so, or `alembic current` is unchanged):
  set `MEDIDESK_VERSION` back to the previous version and run `compose.ps1 up -d`. The previous
  images are still on the server unless you removed them (`docker images medidesk-*`).
- **New migrations were applied**: old code may not work with the new schema. Do **not** run
  Alembic downgrades on live data. Restore the dump taken in upgrade step 2 and start the old
  version: set `MEDIDESK_VERSION` to the previous version, then
  `restore.ps1 -File <pre-upgrade dump> -ReplaceLive` (it stops the API, keeps the current
  database as `<db>_before_restore_<time>`, swaps in the restored one and starts the API).
  Anything entered after the upgrade must be re-entered from paper — record what time you rolled
  back.
- Rolling back is a clinical-operations event: inform the OPD lead and log it.

## 9. Go-live checklist

Technical (this document):
- [ ] Hardware, UPS and RAID as in section 2.
- [ ] **Blocker:** `MEDIDESK_BACKUP_DIR` is on a separate physical disk from the database/Docker data (not another folder or partition on the same disk).
- [ ] **Blocker:** ALL PITR material (`base/` and `wal/`, not only the GPG dumps) is copied off the host to encrypted storage (section 5.5), and a copy was used in a recovery rehearsal.
- [ ] **Blocker:** host disk encryption (BitLocker on Windows, LUKS on Linux) is on for the database volume, the backup disk and the `voice_audio` volume. Local dumps, base backups, WAL and `pgdata` are not encrypted by MediDesk. This is a reasonable-security-safeguard item for DPDP and SPDI (personal health data); check `manage-bde -status` / `lsblk -f` and record the result.
- [ ] Static IP, DNS name (split-horizon for option A), firewall: only 443/80 from the LAN.
- [ ] Host time synced to NIC/NPL (section 3); `w32tm /query /status` or `chronyc tracking` OK.
- [ ] TLS: certificate trusted on every staff PC, kiosk and (for voice) patient phone models tested.
- [ ] `deploy/.env.production` complete, permissions restricted (the scripts apply mode 600 / an icacls ACL), copy in the password safe; no `.env.production.bak-*` files left over.
- [ ] Optional tuning present in the env file if changed: `SHEET_AI_WAIT_SECONDS`, `INTERVIEW_AI_TIMEOUT_SECONDS`, `VOICE_RETAIN_HOURS` (passed to the API since this release).
- [ ] `health-check` passes (including "Database logins (least privilege)" and "Outbound
      internet": no direct route from the API; egress off unless a hosted provider is approved,
      and then only the approved host names); scheduled tasks created (health, logs, off-site copy).
- [ ] Restore drill passed (`restore.ps1 -File <latest>`), and one point-in-time recovery
      rehearsed on a test server (operations.md); results recorded.
- [ ] Off-site encrypted copy verified: decrypt one copy on another machine (operations.md).
- [ ] Demo accounts absent (production database never seeded); `DEMO_MODE=false` (enforced).
- [ ] Two-step sign-in required for Facility Admins and Clinician Approvers (Admin → Facility).
- [ ] Alert Station signed in on a dedicated screen with sound; responders trained.
- [ ] Paper fallback forms printed and the manual OPD escalation procedure posted (operations.md).
- [ ] Incident contacts filled in (operations.md section 6).

Clinical, legal and governance — **all items in `CLAUDE.md` section 15 "Before any real patient
use"**, including: clinician approval of questionnaires, safety rules, patient instructions and
translations; privacy notice and consent review; DPDP Act review; CDSCO scope determination;
hospital IT security review and penetration test; backup/recovery verification; access-control
verification with real staff roles; supervised pilot plan with go/no-go and stop criteria; ethics
committee decision. Development completion is not clinical or regulatory approval.
