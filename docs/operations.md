# MediDesk AI — operations runbook

For the hospital IT team running MediDesk AI on-premise. Installation, TLS, upgrades and
rollback are in [deployment.md](deployment.md). Commands are shown for Windows PowerShell; each
script has a Linux twin with the same name ending in `.sh` (options written `--like-this`).
Run them from the MediDesk folder (e.g. `D:\medidesk`, `/opt/medidesk`).

`compose.ps1` below means `.\deploy\scripts\compose.ps1` — a wrapper that always uses the right
project name (`medidesk-prod`), compose file and env file.

---

## 1. Daily, weekly and periodic checks

**Daily (5 minutes, start of OPD)**
- `.\deploy\scripts\health-check.ps1` → must end with `ALL CHECKS PASSED`. It checks: all
  containers healthy; the API answers through HTTPS; the API has no direct route to the internet,
  and — only when egress is on — the egress proxy refuses non-listed hosts and reaches the first
  allowed one (section 4a); last nightly dump < 26 h old; WAL archiving
  not failing; database logins least-privilege (the application's login owns nothing and cannot
  disable the audit trigger, see "Database logins"); database disk below 85 %; certificate and CA
  expiry.
- Alert Station is signed in, sound on, and at least one responder is online (the dashboard warns
  "no responder signed in").
- In the app as Facility Admin: System status shows `ok` (AI worker, speech-to-text, alerts).

**Weekly**
- The off-site copy ran (check the destination for the last 7 `*.dump.gpg` files).
- Audit log (Admin → Audit): repeated failed sign-ins, `auth.mfa_failed`, unexpected user changes.
- Free space on the backup disk (`health-check` prints it) and the host disks.
- Host security updates (Linux `apt upgrade`, Windows Update) — reboot outside OPD hours, then
  run the health check.

**Monthly**: check for new MediDesk releases and base-image security updates (rebuild with
`compose.ps1 up -d --build` after taking a backup); review user accounts (section 7).
Also check the pinned third-party versions, which a rebuild does **not** change by itself:
- **Caddy** (`CADDY_VERSION` in `frontend/Dockerfile`, currently 2.11.9): compare with
  https://github.com/caddyserver/caddy/releases and the security advisories
  (https://github.com/caddyserver/caddy/security/advisories). Move to every new patch release
  of the maintained line (both the `-alpine` and `-builder-alpine` tags must exist on Docker Hub),
  rebuild `web`, then compare the response headers (`curl -skI https://<site>/`) with the
  previous ones and run `health-check`.
- **Egress proxy** (only with the `egress` profile; `ALPINE_IMAGE` in
  `deploy/egress-proxy/Dockerfile`, currently `alpine:3.24.4`, Squid 7.6 from Alpine): move to
  the newest Alpine patch tag and rebuild (`compose.ps1 up -d --build egress-proxy`).
- `postgres:18.6`, `node:24-slim`, `python:3.12-slim-trixie`, `uv` (env file / Dockerfiles).

**Quarterly, and before the pilot**: restore drill (section 3.3) and record the result.
**Yearly**: rehearse a point-in-time recovery on a test server (section 3.4) and an off-site
restore on another machine; review this runbook and the incident contacts.

## 2. Logs

| What | Where | Kept |
| --- | --- | --- |
| API (requests as path + status + time, errors, AI worker) | `compose.ps1 logs api` | Docker: 10 × 50 MB per container, then archived |
| Web / Caddy access log (JSON; query strings, `/i/<code>`, cookies, intake tokens removed) | `compose.ps1 logs web` | same |
| Database (connections, errors without row values or statements) | `compose.ps1 logs db` | same |
| Backups | `compose.ps1 logs backup`, `deploy\backups\status\` | same |
| Egress proxy (only with the `egress` profile): one line per outbound tunnel — time (Unix seconds), API address, `TCP_TUNNEL/200` or `TCP_DENIED/403`, `CONNECT host:port`. No content (TLS) | `compose.ps1 logs egress-proxy` | same |
| Long-term archive | `deploy\logs\YYYY\MM\<date>-<service>.log.gz` | `LOG_RETENTION_DAYS`, default 400 days |
| Restore drills | `deploy\backups\status\restore-drill.log` | permanent |
| Application audit trail (who did what) | database table `audit_events` (Admin → Audit, CSV export) | with the database (append-only) |

**Retention rule: keep logs for at least one year, stored in India.** This covers the DPDP Rules
(one year for logs of processing) and the CERT-In directions (180 days, rolling). The daily
`archive-logs` task writes one compressed file per service per day and deletes archives older
than 400 days. Recreating containers (upgrade, `compose down`) erases their Docker logs, so
always run `archive-logs.ps1` first. Alternatively ship logs to the hospital's log server/SIEM
(in India) and keep the archive as a second copy.

By design the logs contain no patient names, answers or identifiers. Access logs do contain
client IP addresses and timestamps (needed for incident response). Treat the archive as
confidential.

## 3. Backups and recovery

### 3.1 What is backed up

| Layer | How | Schedule | Kept | Use it for |
| --- | --- | --- | --- | --- |
| **Base backup + continuous WAL archive** (primary) | `pg_basebackup` + `archive_command` (gzip) | base: Sundays (and on first start); WAL: continuously, at least every 5 min | 4 base backups and all WAL since the oldest (~4 weeks) | Point-in-time recovery to any moment (loss ≤ 5 minutes) |
| **Nightly logical dump** (second copy) | `pg_dump -Fc` + checksum + row-count manifest | 01:30 daily (`BACKUP_TIME`) | 14 daily + 8 weekly (Sunday) | Restore drills, restoring the database as of last night, moving to new hardware |
| **Encrypted off-server copy** | GPG AES-256 of every nightly dump (`BACKUP_ENCRYPTION_PASSPHRASE`) | daily, copied by `offsite-copy` | 14 on the server; set retention at the destination | Server or site loss (fire, theft, ransomware) |

All of it lives in `MEDIDESK_BACKUP_DIR` (default `deploy\backups`): `dumps\daily`,
`dumps\weekly`, `base`, `wal`, `offsite`, `status`. **Go-live blockers:** (1) put that folder on a different physical
disk from Docker's data (set `MEDIDESK_BACKUP_DIR`; not just another folder or partition), (2) encrypt that
disk and the database and `voice_audio` volumes (BitLocker / LUKS), and (3) copy ALL point-in-time-recovery
material off the host, not only `offsite\`. `offsite-copy` copies only the encrypted dumps; copy `base\` and
`wal\` too with rsync / robocopy to encrypted storage (they are not GPG-encrypted; commands in deployment.md
section 5.5). Without the off-host `base\` + `wal\`, losing the host loses point-in-time recovery. On Linux the folder belongs to uid 999 (the container's `postgres` user); use `sudo` to
read it.

Not covered by the database backups: retained voice audio (volume `voice_audio`, only if a
Facility enables retention), Caddy's local CA key (volume `caddy_data`, see deployment.md
section 4), and `deploy\.env.production` (keep it in the password safe).

Take an extra backup before any risky change: `.\deploy\scripts\backup-now.ps1 -Base`.

### 3.2 Backup verification (automatic and weekly)

- Every dump is checked when written (the archive's table of contents must be readable) and gets
  a SHA-256 checksum and a manifest (schema version + row count of every table).
- Every base backup is verified with `pg_verifybackup` against its manifest.
- `health-check` reports the age of the last dump, the base backups, WAL archiver failures and
  free space. A failing WAL archive must be fixed the same day: PostgreSQL keeps WAL until it can
  archive it and the database disk will fill up.
- Weekly: `compose.ps1 exec backup sh /opt/medidesk/backup.sh status`.

### 3.3 Restore drill (quarterly, and before the pilot)

```powershell
.\deploy\scripts\compose.ps1 exec backup sh /opt/medidesk/backup.sh list   # pick the newest dump
.\deploy\scripts\restore.ps1 -File medidesk-20261118-013000.dump
# Linux: sh deploy/scripts/restore.sh medidesk-20261118-013000.dump
```
The drill never touches live data. It: verifies the checksum, restores into the scratch database
`medidesk_restore_check` **as the schema owner** (grants are not taken from the dump: the
runtime login's data-only rights are re-applied and verified, so dumps made before the two-login
upgrade restore into the new layout too), compares every table's row count with the manifest
(the append-only `audit_events` table may only grow), checks the schema version with
`alembic current` using the release's API image and the runtime login (proving it can read the
restored data), then drops the scratch database and appends `PASSED`/`FAILED` to
`deploy\backups\status\restore-drill.log`. `WARN` lines (a few rows written while the dump ran)
are normal; any `FAIL` must be investigated.

Also test an **encrypted off-site copy** at least once a year, ideally on another machine:
`restore.ps1 -File offsite/<name>.dump.gpg` decrypts with the passphrase from the env file.
Without the container: `gpg --decrypt --output x.dump <name>.dump.gpg`, then
`pg_restore --list x.dump`.

Record each drill (date, file, result, time taken, who) in the hospital's change log.

### 3.4 Restoring for real

**A. Whole database as of a nightly dump** (e.g. new server, or damage noticed days later):
```powershell
.\deploy\scripts\restore.ps1 -File <dump> -ReplaceLive
```
It runs the drill checks first; only if they pass and you type the database name does it stop the
API, take a safety dump of the current data, swap the restored database in (the old one is kept
as `medidesk_before_restore_<time>`), verify ownership and grants of the new live database and
start the API. Drop the old database once satisfied:
`compose.ps1 exec db psql -U postgres -c 'DROP DATABASE "medidesk_before_restore_<time>"'`.

**B. Point-in-time recovery** (e.g. data deleted or corrupted at 10:42 today):
1. Stop data entry; switch the OPD to the paper procedure (section 5).
2. Choose the target moment (just before the damage, with time zone, e.g.
   `2026-11-18 10:41:00+05:30`) and the newest base backup taken **before** it
   (`backup.sh status` / folder names `base-YYYYMMDD-HHMMSS`).
3. Run:
   ```powershell
   .\deploy\scripts\pitr-restore.ps1 -Base base-20261115-013000 -Target "2026-11-18 10:41:00+05:30"
   # Linux: sh deploy/scripts/pitr-restore.sh base-20261115-013000 "2026-11-18 10:41:00+05:30"
   ```
   It stops the API, backups and database; moves the current data folder aside inside the volume
   (`/var/lib/postgresql/18/docker.before-pitr-<time>`, nothing is deleted — needs free space
   equal to the database size); unpacks the base backup; replays archived WAL up to the target;
   promotes the database (new timeline); removes the recovery settings; brings the logins back in
   line with the env file (the recovered server has the logins, passwords and grants of the
   target moment — possibly before a password rotation or before the two-login upgrade), re-applies
   ownership and grants and verifies them; starts everything and takes a fresh base backup.
   `-Target latest` replays everything (e.g. after losing the data disk but not the backup disk).
4. Check the data in the app. Everything after the target time is gone: re-enter it from paper.
5. When sure, delete the moved-aside folder:
   `compose.ps1 exec db sh -c 'rm -rf /var/lib/postgresql/18/docker.before-pitr-<time>'`.

Point-in-time recovery affects the whole database server (all Facilities). Tested in this release
on the prod-test stack: recovery to a timestamp and to `latest`, and (two-login release) recovery
to a moment before the two-login upgrade, after which the logins and grants were re-created.

## 4. Monitoring and incident detection

Schedule `health-check` hourly and alert IT when it exits non-zero (Task Scheduler "on failure"
action, cron + `logger`, or the hospital's monitoring system calling the script). Things to
watch: containers not healthy; `/api/v1/health/ready` not 200; last dump older than 26 h; WAL
archiving failing; disk > 85 %; local root CA < 365 days (re-distribute a new CA well before
expiry); hospital certificate < 21 days; ACME certificate < 10 days; the API able to reach the
internet directly (must never happen); with egress on, the proxy not refusing a non-listed host
or not reaching the approved provider.

## 4a. Outbound internet (egress)

Default: **off**. The API has no route to the internet or the LAN; only the `web` container
(Caddy) can go out (ACME certificates). Setup and design: deployment.md section 3.1.

| Task | How |
| --- | --- |
| See whether egress is on | `health-check` section "Outbound internet" (`egress ON` / `egress OFF`), or `COMPOSE_PROFILES` in the env file |
| Turn on (approved hosted AI / remote speech-to-text only) | env file: `COMPOSE_PROFILES=egress` (plus `stt` if used) and `EGRESS_ALLOWED_HOSTS=<exact host names>`; `compose.ps1 up -d --build`; `health-check` |
| Change the allow-list | edit `EGRESS_ALLOWED_HOSTS` / `EGRESS_ALLOWED_PORTS`; `compose.ps1 up -d egress-proxy` (the proxy reads them at start); `health-check` |
| Turn off (provider contract ended, incident) | save today's proxy log (`compose.ps1 logs --timestamps egress-proxy > deploy\logs\egress-proxy-<date>.log`; `archive-logs` only covers earlier days); env file: `COMPOSE_PROFILES=` (or without `egress`); `compose.ps1 --profile egress rm -sf egress-proxy`; `health-check` must show `egress OFF` without problems |
| Review outbound traffic | `compose.ps1 logs --since 24h egress-proxy`; any `TCP_DENIED/403` line means something in the API tried to reach a non-listed host — find out why (a misconfiguration, or a sign of compromise: see section 6) |

Record every allow-list change (date, hosts, approval reference) in the hospital's change log;
hosts must match the provider named in the DPA (e.g. Amazon Bedrock Mumbai:
`bedrock-runtime.ap-south-1.amazonaws.com`). In a security incident, turning egress off is a
quick containment step: it cuts the API's only path out without stopping intake (AI drafts fall
back to the Basic Draft).

If `health-check` reports "the API can reach the internet directly", the network layout has been
changed (e.g. an edited compose file or a manually connected network): treat it as a security
issue, compare `deploy/docker-compose.prod.yml` with the release, and check
`docker inspect medidesk-prod-api-1 --format "{{json .NetworkSettings.Networks}}"` — only the
`backend`, `edge` and `egress` networks may appear.

## 5. If MediDesk is down: manual OPD procedure

MediDesk is an aid, never the only path to care. When it is unavailable (staff screens show
"If MediDesk is unavailable, follow the hospital's standard OPD escalation."):

1. **Switch to paper immediately**: registration desk issues manual tokens and the printed
   paper intake form (keep 200 copies at registration, Hindi + English).
2. **Safety screening falls back to people**: Safety Alerts and the Alert Station do not work.
   The registration nurse reads every paper form on receipt for urgent warning signs and escalates
   using the hospital's standard emergency procedure. Announce in the waiting hall that patients
   who feel worse must tell staff at once.
3. Clinicians document on paper; nothing waits for MediDesk.
4. IT: run `health-check`, look at `compose.ps1 ps` and `compose.ps1 logs --tail 200 api web db`,
   restart a failed service (`compose.ps1 restart api`), check disk space and the host. If the
   database is damaged, see section 3.4.
5. When MediDesk is back: tell the OPD lead; paper forms from the outage stay the record for
   those visits (scan into the hospital record per hospital policy); do not back-enter them as
   if they were patient-entered answers.
6. Record the outage (start, end, cause, impact) in the incident log.

## 6. Security incidents and personal-data breaches

Examples: suspected unauthorised access to MediDesk or the server, ransomware, lost/stolen backup
disk or laptop with an export, staff misuse found in the audit log, a leaked password or key.

**Immediately**
1. Contain without destroying evidence: disconnect the server from the network if it is actively
   attacked (do **not** power it off or delete containers — memory and Docker logs are evidence);
   disable affected accounts (Admin → Users → deactivate, which signs them out); rotate exposed
   secrets (section 8); if egress is on, turn it off (section 4a) — first save the proxy's log,
   which shows where the API connected to and is lost when the container is removed:
   `compose.ps1 logs --timestamps egress-proxy > deploy\logs\egress-proxy-incident.log`.
2. Preserve evidence: `archive-logs.ps1 -DaysBack 30`; export the audit trail (Admin → Audit →
   CSV); take a `backup-now.ps1 -Base`; copy `deploy\logs`, the audit export and the backups
   to read-only storage; write down a timeline with times (the server clock is NTP-synced to
   NIC/NPL).
3. Inform the hospital's IT security lead, the Data Protection Officer / grievance officer and
   management (contacts below).

**Mandatory reports (the hospital, as Data Fiduciary / service provider, decides and files):**
- **CERT-In — within 6 hours** of noticing a reportable cyber security incident (CERT-In
  Directions of 28 April 2022, e.g. unauthorised access, data breach or leak, ransomware,
  compromise of critical systems). Report to `incident@cert-in.org.in` using the form on
  https://www.cert-in.org.in. Keep logs for 180 days (we keep ≥ 1 year) and provide them on request.
- **DPDP Act — personal data breach**: inform the **Data Protection Board of India** and each
  affected Data Principal without delay, and send the Board the detailed report within
  **72 hours** of becoming aware (DPDP Rules; these breach duties apply from **13 May 2027**).
  Before that date follow the hospital's policy and contracts; report anyway where it protects
  patients.
- If MediDesk is operated by a vendor (Data Processor), the vendor must tell the hospital
  immediately so the hospital can meet these deadlines.

**Afterwards**: root-cause analysis, fixes, a restore from a known-good backup if integrity is in
doubt, re-enable accounts with new passwords and MFA re-enrolment, lessons learned.

Incident contacts (fill in before go-live):

| Role | Name | Phone | Email |
| --- | --- | --- | --- |
| Hospital IT security lead | | | |
| Data Protection Officer / grievance officer | | | |
| OPD medical lead | | | |
| MediDesk support (vendor) | | | |
| CERT-In | | +91-1800-11-4949 | incident@cert-in.org.in |

## 7. User offboarding and access reviews

When a staff member leaves or changes role (same day):
1. Admin → Users → **deactivate** the account (signs out all sessions immediately; history and
   audit stay). Remove `clinician_approver` / `alert_responder` permissions from people who no
   longer need them.
2. If their phone with the authenticator app was lost: Admin → Users → reset two-step sign-in.
3. Shared devices (kiosks, Alert Station): sign out and sign in with another responder.
4. **Technical staff** with server access: remove their OS/SSH/RDP accounts and Docker group
   membership, then rotate every secret they could read (section 8): database passwords, backup
   passphrase, session secret, AI / speech API keys, DNS API token.
5. Monthly review: list active users and permissions; confirm each with the OPD lead.

## 8. Key and secret rotation

All secrets live in `deploy\.env.production`. `rotate-secret.ps1` / `.sh` keep a restricted copy
of the previous file (`.env.production.bak-<time>`; mode 600 on Linux, an icacls ACL for you and Administrators on
Windows) while they run and **delete it automatically after a successful rotation**; it is kept only if a step fails
(delete it yourself once the cause is fixed). Store the new value in the password safe.

| Secret | Command | Effect | When |
| --- | --- | --- | --- |
| `SESSION_SECRET` | `rotate-secret.ps1 -Secret session` | API restarts (~15 s). Sessions are stored server-side, so users normally stay signed in | yearly, or after exposure |
| `POSTGRES_APP_PASSWORD` (runtime login) | `rotate-secret.ps1 -Secret db-app-password` | changes the runtime login's password (sent on stdin), recreates the API (~15 s) | yearly, after staff changes |
| `POSTGRES_OWNER_PASSWORD` (schema owner) | `rotate-secret.ps1 -Secret db-owner-password` | changes the schema owner's password and re-runs the one-shot `migrate` service with it (proves it works; the API keeps running) | yearly, after staff changes |
| `POSTGRES_SUPERUSER_PASSWORD` | `rotate-secret.ps1 -Secret db-superuser-password` | used by backups; backup container restarts | yearly, after staff changes |
| `BACKUP_ENCRYPTION_PASSPHRASE` | `rotate-secret.ps1 -Secret backup-passphrase` | new off-site copies use the new passphrase; **older copies still need the old one — keep it until they expire** | yearly, after exposure |
| `MFA_ENCRYPTION_KEY` | rotate with re-encryption (the `rotate-secret` script still refuses; do it by hand): 1) set `MFA_ENCRYPTION_KEY_PREVIOUS` = old key and `MFA_ENCRYPTION_KEY` = new key in the env file, 2) `compose.ps1 up -d api`, 3) `compose.ps1 exec api python -m scripts.rotate_mfa_key` (must report 0 failed), 4) remove `MFA_ENCRYPTION_KEY_PREVIOUS`, `compose.ps1 up -d api`. Users whose secret cannot be decrypted need an admin "Reset two-step sign-in" | encrypts every enrolled TOTP secret | after exposure, or yearly |
| `AI_API_KEY`, `STT_API_KEY` | edit the env file, `compose.ps1 up -d api` | revoke the old key at the provider. If a key may have leaked from this server, also turn egress off (section 4a) until it is rotated | per provider policy |
| `MEDIDESK_ACME_DNS_API_TOKEN` | edit the env file, `compose.ps1 up -d web` | revoke the old token at the DNS provider | yearly |
| Local root CA (`tls internal`) | delete `/data/caddy/pki` in the `web` container, restart `web`, run `export-ca.ps1`, install the new CA everywhere | every device must trust the new CA | before the 10-year expiry, or after exposure of the `caddy_data` volume |

## 9. Routine commands

```powershell
.\deploy\scripts\compose.ps1 ps                          # status
.\deploy\scripts\compose.ps1 logs --tail 200 -f api      # follow API log
.\deploy\scripts\compose.ps1 restart api                 # restart one service
.\deploy\scripts\compose.ps1 exec web caddy reload --config /etc/caddy/Caddyfile   # after editing deploy\Caddyfile
.\deploy\scripts\compose.ps1 exec backup sh /opt/medidesk/backup.sh status
.\deploy\scripts\compose.ps1 exec api alembic current    # schema version (read-only)
.\deploy\scripts\compose.ps1 run --rm migrate            # apply migrations now, as the schema owner
.\deploy\scripts\compose.ps1 logs migrate                # output of the last migration run
.\deploy\scripts\compose.ps1 stop                        # stop everything (data is kept)
.\deploy\scripts\compose.ps1 up -d                       # start again (runs migrate first)
```
`compose.ps1 ps -a` lists `migrate` as `exited (0)`: that is normal (it is a one-shot service).
Migrations cannot be run from inside the `api` container (it only has the runtime login).
Never run `compose ... down -v` on the production project: `-v` deletes the database volume.


## Sign everyone out (incident response)

Rotating `SESSION_SECRET` does **not** end existing sessions (session tokens are random and stored hashed). To end them immediately:

```powershell
.\deploy\scripts\compose.ps1 exec api python -m scripts.revoke_sessions --all
.\deploy\scripts\compose.ps1 exec api python -m scripts.revoke_sessions --username <name>
```

Audited as `system.sessions_revoked`. Patients' intake sessions are not affected.

## Database logins (least privilege)

The production packaging uses three PostgreSQL logins; none of the MediDesk ones is a superuser.

| Login | Env file | Used by | Rights |
| --- | --- | --- | --- |
| `postgres` (superuser) | `POSTGRES_SUPERUSER_PASSWORD` | backup container, operator scripts | everything |
| schema owner (default `medidesk_owner`) | `POSTGRES_OWNER_USER`, `POSTGRES_OWNER_PASSWORD` | only the one-shot `migrate` service (`alembic upgrade head`, `MIGRATION_DATABASE_URL`; `compose.ps1 run --rm migrate`) and restores. **Never** given to the `api` container | owns the database, the `public` schema and every table, sequence, function and type |
| runtime login (default `medidesk`) | `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD` | the running API (`DATABASE_URL`), `exec api python -m scripts.*`, `exec api alembic current` | `CONNECT`; `USAGE` on schema `public`; `SELECT, INSERT, UPDATE, DELETE` on all tables except `alembic_version` (`SELECT` only); `USAGE, SELECT` on all sequences. **No** ownership, `CREATE` (schema or database), `TEMPORARY`, `TRUNCATE`, `REFERENCES`, `TRIGGER` or `MAINTAIN` |

What this protects: the running application (or anyone who abuses it) cannot `ALTER`, `DROP`,
`CREATE` or `TRUNCATE` tables, cannot `ALTER TABLE audit_events DISABLE TRIGGER ...` and cannot
`SET session_replication_role` — so the append-only audit trigger stays effective;
`UPDATE`/`DELETE` on `audit_events` are refused by the trigger (also for the schema owner).
It also cannot write `alembic_version`, so the recorded schema version cannot be faked (which
would make later migrations be skipped or repeated). The `api` container never receives the
schema owner password or `MIGRATION_DATABASE_URL` (not in its configuration, not in
`docker inspect`); only the one-shot `migrate` service has them, and it exits after migrating.
(Without a `migrate` service, e.g. an older compose file, the image still migrates at API start
when `MIGRATION_DATABASE_URL` is set and removes it before uvicorn starts.)

Tables and sequences created by future migrations are covered automatically
(`ALTER DEFAULT PRIVILEGES FOR ROLE <owner>`). The grants live in one place,
`deploy/scripts/container/db-roles.sh` (`logins`, `apply`, `verify`), used by the database
init hook, `upgrade-db-roles`, `restore`, `pitr-restore`, `rotate-secret` and `health-check`.

**Checks.** `health-check` section "Database logins (least privilege)" fails (`PROBLEM`) if the
runtime login owns anything (it could then alter tables or disable the trigger), has elevated
attributes or membership in the owner role, can create objects, has `TRUNCATE`/`TRIGGER`/
`REFERENCES`/`MAINTAIN`, lacks data rights on a table, can write `alembic_version`, the default
privileges are missing, the database/schema is owned by someone else, or the audit triggers are
missing or disabled. It also fails if the `api` container holds the schema owner login; the
"Containers" section fails if the last `migrate` run did not exit with 0. Grants check on its own:
```powershell
.\deploy\scripts\compose.ps1 exec -T db sh /opt/medidesk/db-roles.sh verify medidesk
```

**Repair / upgrade.** `upgrade-db-roles.ps1` (`.sh`) converts an installation from the earlier
single-login layout and repairs any drift; it is idempotent (deployment.md, section 7.1). For
drift only (e.g. after a manual change), without restarting anything:
`compose.ps1 exec -T db sh /opt/medidesk/db-roles.sh apply medidesk`.

**After restores.** Logical restores (`restore`) restore as the schema owner with
`--no-owner --no-privileges` and re-apply the grants; point-in-time recovery (`pitr-restore`)
re-sets both passwords from the env file and re-applies the grants. Both verify before the API
starts again (with `up -d`, so `migrate` runs first and applies any newer migrations).

**Manual work as the schema owner** (rarely needed, e.g. a one-off data fix; the audit trigger
applies to the owner as well): connect with
`compose.ps1 exec db psql -U medidesk_owner -h 127.0.0.1 -d medidesk` (password from the env file).
Do not create tables as `postgres`: objects owned by the superuser are reported by the check and
are not covered by the default privileges; create them through a migration.

Passwords: letters and digits only, at least 16 characters (`generate-secrets` creates 48 hex
characters). The `MEDIDESK_DB_*PASSWORD` values in the `db` container are used only when a new,
empty database volume is initialised; later changes go through `rotate-secret` / `upgrade-db-roles`.
