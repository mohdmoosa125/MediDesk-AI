# MediDesk AI: Security Audit

**Date:** 2026-11-25

**Scope:**
- `backend/app`, `frontend/src`, `deploy/`;
- `docs/threat-model.md`;
- `CLAUDE.md` §2, §10, §12.

**Method:** static reading of the code; no live probes. "Verified" means the line was read. "Claimed" means only the documentation says so.

## 1. Control-by-control verification

| Area | Evidence | Status | Residual risk |
|---|---|---|---|
| Password hashing | scrypt N=2^15, r=8, p=1, 16-byte salt, constant-time compare (`core/security.py:7-11,31-46`); policy ≥10 characters, mixed case, digit | Verified | Low (no breached-password check) |
| Login timing | Dummy-hash check for unknown users (`api/routes/auth.py:182`) | Verified | Low |
| Sessions | Opaque token stored as SHA-256; idle, absolute and pending-MFA expiry (`deps.py:73-111`) | Verified | Low. Alert Station sessions last 24 h with no idle limit, but are path-limited. |
| Background polls | `X-Background-Request` does not extend the idle timer (`deps.py:101-107`) | Verified | Low |
| Cookies | HttpOnly, SameSite=Strict; production refuses insecure cookies (`config.py:147`) | Verified | Low |
| Lockout | 5 per username per device, 50 per username, 30 per device (in memory) | Verified | Medium. Limits are per IP; NAT and Docker Desktop hide the real client IP. |
| TOTP | RFC 6238, replay protection, MultiFernet encryption, row lock (`services/mfa.py`) | Verified | Low |
| Recovery codes | 8 single-use codes stored as **unsalted SHA-256** (`mfa.py:216-217`) | Verified, weak | Low–Medium: offline brute force after a database leak |
| WebAuthn | Single-use 5-minute challenge, sign-count check, origin check; `require_user_verification=False` | Verified | Low as a second factor. Must become True if keys are ever used without a password. |
| Approval step-up | Code within 10 min, re-authentication within 120 min (`report_service.py:881-925,969-971`) | Verified | **Medium.** Skipped when the approver has no MFA; production does not force `mfa_required`; 120 min is long. |
| Server-side role checks | All 60+ mapped routes | Verified | Low. No route was found missing a check. |
| Facility isolation | `get_owned` plus per-route `clinic_id` checks | Verified on the spot-checked routes | Low. Isolation is per route; there is no row-level security. |
| Department scoping | `department_ids` is stored but never used for authorisation | **Not implemented** | Medium (see F-04) |
| CSRF | Custom header, SameSite=Strict, CORS allow-list; production refuses `*` | Verified | Low |
| Security headers | API: nosniff, DENY, no-referrer, no-store. Caddy: HSTS, CSP, Permissions-Policy. | Verified | Low. HSTS and CSP come only from the edge. |
| Intake token | Code + birth year → hashed device token; identity lock after 5 tries; 20 failures per 10 min per IP | Verified | Low–Medium (6 characters from 25 letters; per-IP limiting is weak behind NAT) |
| Sheet token | Single use, 10 min, hashed, row-locked, failures counted | Verified | Low |
| Logging / PII | Path-only logs; validation errors drop values; Caddy strips cookie, intake token and query string | Partly verified | **Medium:** see F-02 |
| Audit details | Denylist of keys (`services/audit.py:10-28`) | Verified, weak | Low: `body`, `reason`, `note`, `transcript` and `name` are not blocked |
| Audit append-only | DB trigger refuses UPDATE, DELETE and TRUNCATE | Verified | Low (a database owner could drop it) |
| Clinical record immutability | App code only; the runtime login holds UPDATE/DELETE on every table (`db-roles.sh:111,116`) | **App-level only** | Medium (see F-03) |
| DB least privilege | Separate owner and runtime logins; same user refused | Verified (script) | Low–Medium |
| Secrets | Production refuses: weak `SESSION_SECRET`, missing MFA key, `DEMO_MODE` on, mock AI/STT, insecure cookies, non-India AI | Verified | Low |
| AI egress / residency | India-only Bedrock, re-checked on every run; internal network plus Squid allow-list | Verified in config, not run live | Low–Medium |
| De-identification before AI | Name tokens, phone, Aadhaar, email and long digit runs removed; age replaces birth year | Verified | **Medium for hosted AI:** relatives' names, addresses, places and alphanumeric IDs pass through |
| Browser storage | None; no `innerHTML` / `dangerouslySetInnerHTML` | Verified (grep) | Low |
| Demo quick access | 404 unless demo flags are on, the environment is not production, and the request targets the demo Facility | Verified | **Medium–High:** see F-01 |
| API docs | Off in production | Verified | Low |
| `/health` | Unauthenticated; returns version and `demo_mode` | Verified | Low |

## 2. Findings

| ID | Sev | Finding | Recommendation |
|---|---|---|---|
| F-01 | **High** (Medium when the packaged production compose is used) | **Demo quick access is on by default.** `demo_mode=True`, `demo_quick_access=True`, and `app_env` defaults to `development` (`config.py:20,90,93`). Any install that does not set `APP_ENV=production` offers passwordless sign-in as every demo account, including Facility Admin and Clinician Approver. That sign-in also sets `authenticated_at=now`, so it satisfies the approval re-authentication gate. `/demo/kiosk-visit` creates patients anonymously with no rate limit. The reach is limited to the demo Facility, and the production compose sets `APP_ENV=production` and `DEMO_MODE=false`. *Introduced 2026-11-19 (FR-100).* | Default both flags to False and require an explicit opt-in. Refuse demo routes from non-loopback clients, or whenever a non-demo Facility exists (the dev DB has "MediDesk Hospital OPD"). Exclude admin and approver accounts from one-click sign-in. Rate-limit `kiosk-visit`. |
| F-02 | **Medium** | Patient data can reach the logs. `logger.exception` on database errors includes SQLAlchemy's `[parameters: …]` because `hide_parameters` is not set (`db/session.py:43-51`; `core/errors.py:81`; `intake.py:699,710,819`; `patient_sheet.py:363`). | Set `create_engine(..., hide_parameters=True)`. Add a test that triggers an IntegrityError and greps the logs. |
| F-03 | **Medium** | Clinical immutability is app-level only. The runtime login can UPDATE/DELETE answers, report versions, reviews, messages, printed sheets and interview answers. | Add a migration with BEFORE UPDATE/DELETE triggers (allow only the supersede/void columns), or revoke UPDATE/DELETE per table. |
| F-04 | **Medium** | No department-level authorisation: every clinician or receptionist can open every patient in the Facility. | Decide a need-to-know policy (DPDP purpose limitation). Add department filters and audited break-the-glass access. **Prerequisite for HOD.** |
| F-05 | **Medium** | One Facility Admin can reset a clinician's password and MFA and act as them (PRD OQ26). | Require a second admin or an out-of-band confirmation; alert on resets; hold approvals for 24 h after a reset. |
| F-06 | **Medium** | Approval assurance relies on optional MFA, and the re-authentication window is 120 min. | Refuse approvals from clinicians without MFA in production; cut the window to 15–30 min. |
| F-07 | **Medium** (hosted AI only) | De-identification is best-effort. | Keep AI off or in shadow mode until the DPA is signed; add address, place and UHID patterns; measure redaction recall. |
| F-08 | Low–Medium | Recovery codes use an unsalted fast hash. | Use HMAC with a server key, or scrypt with a salt. |
| F-09 | Low–Medium | Limiters are in memory and per IP. Shared patient Wi-Fi NAT can lock everyone out; a restart resets the counts. | Use a Linux host; separate patient Wi-Fi from staff traffic; consider DB-backed counters. |
| F-10 | Low | The audit-detail filter is a denylist. | Switch to a per-action allowlist. |
| F-11 | Low | `/health` reveals the version and `demo_mode`. | Return only the status. |
| F-12 | Low | Facility isolation is per route, without row-level security. | Add a route-sweep test with IDs from another Facility; consider Postgres RLS. |
| F-13 | Low | The API sends no HSTS or CSP (the edge does). | Document that Caddy is mandatory. |
| F-14 | Info | The demo kiosk kit binds to 127.0.0.1 and refuses `DEMO_MODE=false`. | Never bind a demo `.env` to `0.0.0.0`. |

## 3. Still needed before a pilot

| Item | Status |
|---|---|
| HTTPS with a trusted certificate on kiosks and phones | Packaging exists; the ACME DNS build is untested |
| Independent penetration test (code and token guessing, patient Wi-Fi to staff API, demo routes) | Not done |
| Hospital IT review; network separation of patient Wi-Fi | Not done |
| `mfa_required` enforced; security keys issued | Switch exists, not enforced |
| Fix F-01, F-02, F-03 before any real data | Open |
| DPAs (Bedrock, STT); egress profile verified on the pilot server | Open |
| Backup key custody, restore and PITR drills on the pilot host | Throwaway stacks only |
| CERT-In 6 h / DPDP 72 h tabletop with named contacts | Open |
| Linux production host | Open |
| Log review for PII (uvicorn, Caddy, Postgres `log_min_error_statement`) | Not verified |
| Secret-rotation runbook exercised | Scripts exist, not exercised |
