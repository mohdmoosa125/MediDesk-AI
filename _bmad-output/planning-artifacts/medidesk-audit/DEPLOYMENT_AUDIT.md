# MediDesk AI: Deployment Audit

**Date:** 2026-11-25.

**Scope:** static review of:
- `deploy/`;
- both Dockerfiles, the root compose file and `.env.example`;
- `docs/deployment.md`, `docs/operations.md`, `docs/kiosk-machine.md`.

**Nothing was run** against a production stack. The verification status below comes from `CLAUDE.md` and the docs.

## 1. Architecture

| Item | Detail |
|---|---|
| Services | `backup-init` (one-shot), `db` (Postgres 18.6), `migrate` (one-shot, owner login), `api`, `web` (Caddy 2.11.9), `backup` (loop), optional `stt` and `egress-proxy` (Squid) |
| Networks | `backend` (internal): db, migrate, api, backup, stt. `edge` (internal): web↔api. `egress` (internal): api↔proxy. `public`: web only. `outbound`: proxy only |
| Published ports | `web` only: 443→8443 and 80→8080, bound to `0.0.0.0` by default |
| Hardening | `no-new-privileges`, `cap_drop ALL`, read-only root plus tmpfs, non-root users |
| Limits | Per-container CPU and memory limits; json-file logs at 50 MB × 10 |
| Images | Pinned by tag (not digest); multi-stage; `uv sync --frozen --no-dev` |

## 2. Controls

| Area | Assessment |
|---|---|
| TLS | Three modes: `internal` (Caddy CA, default), `files`, `acme-dns`. HSTS, CSP, mic Permissions-Policy, COOP/CORP, HTTP→HTTPS. **`acme-dns` has never been run.** With the internal CA, the root certificate must be installed by hand on every device. |
| Secrets | `generate-secrets` fills every `CHANGE_ME`; compose `${VAR:?}` aborts when one is missing; `.env.production` is git-ignored; production refuses insecure settings. Weak points: F-04, F-06, F-10. |
| DB least privilege | Superuser for backup/admin, a schema owner used only by `migrate`, and a data-only runtime login. `db-roles.sh verify` runs 19 checks; health-check fails if the API holds the owner login. Strong. |
| Backups | Nightly `pg_dump` with checksum and manifest, a weekly copy, a weekly base backup with `pg_verifybackup`, a continuous WAL archive (about 5 min RPO), GPG off-site copies, retention 14 daily / 8 weekly / 4 base. The design is strong; gaps are F-02, F-03 and F-07. |
| Restore / PITR | Restore always goes into a scratch DB first and keeps the old DB. Drills were run on a throwaway stack; **PITR was not re-run after the migrate-service change.** |
| Health checks | Container health checks plus `health-check.{ps1,sh}` (containers, HTTPS, egress probes, WAL archiver, least privilege, disk, certificate expiry). **No scheduler ships** with it. `web` waits only for `api` to start (`service_started`), not for it to be healthy. |
| Egress | No direct internet for the API; Squid allow-list only (CONNECT, exact hosts, no IP literals); health-check probes egress. Strong. |
| Logging | Caddy strips codes, cookies, headers and query strings; Postgres logging is terse; the API logs paths only; `archive-logs` keeps 400 days. Nothing is shipped off the host. |
| Kiosk scripts | Chrome/Edge `--kiosk --kiosk-printing`, relaunch loop, logon task, demo stack. Adequate for a demo; see F-08 and F-09. |

## 3. Verified versus never run

| Item | Status |
|---|---|
| Throwaway production stack: HTTPS, headers, migrations, rate limit, restore, PITR, owner rotation, upgrade, failed migrate blocks the API, egress | Verified on a throwaway stack (PITR not re-run after the migrate split) |
| `first-run.ps1` | **Not run** |
| ACME DNS-01 issuance | **Never run** |
| Real hospital server, Linux host with real client IPs, Windows Server | **Never run** |
| Local STT container | **Never run** |
| Hosted AI through the proxy against real Bedrock | **Never run** |
| Real phones over hospital Wi-Fi with internal-CA trust | **Never run** |
| Printers, `--kiosk-printing`, touch kiosk, Hindi voice, Edge kiosk, autostart and auto-login, `start-demo.ps1` on a fresh PC | **Never run** |
| Off-site copy to a NAS, log archive, scheduled health checks | Not run on a real host |
| Penetration test, hospital IT review | Not done |

## 4. Findings

| ID | Sev | Finding | Recommendation |
|---|---|---|---|
| F-01 | **High** | The production compose file does not pass `SHEET_AI_WAIT_SECONDS`, `INTERVIEW_AI_TIMEOUT_SECONDS` or `VOICE_RETAIN_HOURS` to the API, although `docs/deployment.md` presents them as tunable. Values set in `.env.production` are silently ignored. | Add them to the `api` environment and to `.env.production.example`. |
| F-02 | **High** | By default the backups sit on the same host as the database (`./backups`). The off-site copy is a manual task that copies only the GPG dumps, not the WAL or base backups. Losing the host loses the PITR data. | Make an off-host copy of all PITR material a go-live blocker; default the backup folder to a separate disk. |
| F-03 | Medium | Local dumps, base backups and WAL are **unencrypted** at rest, as are the `pgdata` and `voice_audio` volumes. Disk encryption is only a documentation line. | Make BitLocker/LUKS a go-live checklist item and check it if feasible. |
| F-04 | Medium | Secret rotation leaves plaintext `.env.production.bak-*` copies; the PowerShell script sets no ACL. | Delete the copies after a successful rotation, or set mode 600 on them; apply an ACL on Windows. |
| F-05 | Medium | The `voice_audio` volume is not backed up and is not covered by restore. | Back it up encrypted, or disable audio retention in production. |
| F-06 | Medium | The backup container holds the **Postgres superuser password**; `pg_hba` allows superuser replication. | Use a dedicated backup role (`pg_read_all_data` + `REPLICATION`). |
| F-07 | Medium | A failing WAL archive can fill `pg_wal`. There is no check on the backup disk and no shipped health-check scheduler. | Check the backup disk; ship a scheduled health check and document how alerts are delivered. |
| F-08 | Medium | Kiosk PCs are not locked down: the Windows key, Task Manager and USB stay open; auto-login is manual; the Chrome profile sits in the repo tree. | Use Windows Assigned Access or a locked policy set and Chrome managed policies; move the profile to `%LOCALAPPDATA%`. |
| F-09 | Medium | Patient phones need a trusted certificate; the internal-CA install on iOS and Android is manual and untested; the preferred `acme-dns` mode has never been run. | Test `acme-dns` on a staging domain; document phone CA installation. |
| F-10 | Low | `restore.sh` passes the runtime DB password on a command line, where the process list shows it. | Use an env file or stdin. |
| F-11 | Low | Images are pinned by tag, not digest; the STT image defaults to `latest-cpu`. | Pin digests; refuse `latest`. |
| F-12 | Low | `web` waits only for `api` to start, so staff see 502s during upgrades. | Use `service_healthy`. |
| F-13 | Low | HSTS with an internal CA can lock browsers out after a CA re-issue. | Note it in the CA-rotation runbook. |
| F-14 | Low | `MEDIDESK_BIND_ADDRESS` defaults to `0.0.0.0`, and Docker bypasses ufw. | Put the LAN IP in the example file. |
| F-15 | Low | Single uvicorn worker by design; single point of failure. | Keep; revisit after the pilot load test. |
| F-16 | Info | Docker Desktop hides client IPs, so all patients share one rate limit. | Require a Linux host. |
| F-17 | Info | The dev compose binds Postgres to `127.0.0.1:5434`. | No action. |
| F-18 | Info | `deployment.md` gives a shorter Chrome command line than `start-kiosk.ps1` uses; the kiosk doc says Node 22+ while the image uses Node 24. | Align the docs. |

## 5. Priority actions before a pilot

1. F-01: pass the missing environment variables.
2. F-02 and F-03: separate backup disk, off-host copy of all PITR material, disk encryption.
3. F-06: dedicated backup role.
4. Run everything that has never been run:
   - `first-run`;
   - `acme-dns` on a staging domain;
   - the proxy against real Bedrock;
   - a Linux host;
   - phones;
   - the printer;
   - the Hindi voice;
   - the kiosk lock-down.
5. F-07 and F-04: scheduled health checks with alerts; remove the `.bak` copies.
6. Re-run the PITR drill on the current layout.
