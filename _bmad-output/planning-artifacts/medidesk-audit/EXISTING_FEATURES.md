# MediDesk AI: Existing Features (verified 2026-11-25)

Columns:
- **FE / BE / DB:** frontend, backend and database model exist.
- **Perm:** server-side permission is enforced.
- **Tests:** automated tests exist and passed on 2026-11-25 (backend 1139, frontend 428).
- **Provider:** "mock" means no real provider has been called.
- **HW:** tested on real hardware.
- **Prod-safe:** safe for production use with real patients.

**No feature is cleared for real patients.** Clinical, legal and regulatory approvals are outstanding (`CLINICAL_SAFETY_AUDIT.md`, PRD §11.2).

| Feature | FE | BE | DB | Perm | Tests | Provider | HW | Prod-safe |
|---|---|---|---|---|---|---|---|---|
| Staff sign-in, sessions, lockout, re-authentication | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Yes, after the pen test |
| Two-step sign-in: TOTP, recovery codes, security keys/passkeys | ✓ | ✓ | ✓ | ✓ | ✓ | software authenticator | no physical key | Yes (recovery-code hashing weak: Security F-08) |
| Roles: Facility Admin, Registration Staff, Clinician, Technical Admin; permissions Clinician Approver, Alert Responder | ✓ | ✓ | ✓ (JSONB) | ✓ | ✓ | n/a | — | Yes; no department scoping (F-04) |
| User management (create, roles, reset, unlock) | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Single-admin reset risk (F-05) |
| Facility settings, departments, AI / voice / MFA / kiosk-interview switches | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Yes |
| Patient registration, search, edit, duplicate warning (never merges) | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Weak matching; no demographic history (D5, D7) |
| Visit (Encounter) creation with automatic or manual token, intake code, QR, printed token slip | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | slip printer untested | Walk-in only |
| OPD queue (date, department, status filters; 15 s refresh) and today's dashboard | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Yes |
| Visit status changes: manual intake, back to waiting, cancel | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Yes |
| Privacy notice versions and consent (intake and voice scopes) | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Needs legal text |
| Questionnaires: versions, four-eyes approval, publish, branching | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Needs clinical approval |
| Patient intake: kiosk, phone (QR), staff-assisted; one question per screen; Don't know / Prefer not / Needs help; review and change; confirm critical answers; submit | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | no real kiosk | Yes, pending approvals |
| Chat view (scripted) | ✓ | ✓ | — | ✓ | ✓ | n/a | — | Yes |
| Voice answers (consent, confirm before saving, discard) and clinician dictation | ✓ | ✓ | ✓ | ✓ | ✓ | **mock STT** | Chromium fake mic only | **No:** benchmark not run |
| Kiosk read-aloud (browser TTS, `hi-IN` / `en-IN`) | ✓ | — | — | — | ✓ (stub) | browser | **no Hindi voice tested** | No, until tested |
| Kiosk AI interview: guarded follow-ups, 4 s fallback, 3-failure stop, bounded pool | ✓ | ✓ | ✓ | ✓ | ✓ | **mock AI** | — | **No:** no hosted quality run; CDSCO question open |
| Deterministic safety rules and alerts, Alert Station, manual alerts | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | **No:** H-02 and H-03 Open-Blocker; placeholder rules only |
| Free-text danger-word rules (EN/HI/romanised) | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Placeholder list |
| Basic Draft (no AI) and AI Draft with provenance validation and banned terms | ✓ | ✓ | ✓ | ✓ | ✓ | **mock AI** | — | AI: no (no hosted run, no DPA); Basic: yes |
| Background AI jobs; hosted Claude adapters (Bedrock India, direct) | — | ✓ | ✓ | ✓ | ✓ | **mocked HTTP only** | — | No (DPA and quality run outstanding) |
| AI quality suite (41 drafting + 28 interview cases) | ✓ | ✓ | ✓ | ✓ | ✓ | mock | — | Gate works |
| Test catalogue with four-eyes approval | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Needs a clinician-approved list |
| Suggested tests in the draft (catalogue-only, drop rules) | read-only | ✓ | ✓ | ✓ | ✓ | mock | — | **No:** CDSCO opinion (OQ30), clinical-safety C-01 |
| Patient Sheet (A4, unapproved, labels, sheet token, silent print, staff reprint) | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | **no printer** | No: label weakness (C-03, C-04), printer untested |
| Clinician review: side-by-side answers, edit, versions, Approve / Reject / Request staff follow-up, re-review on answer change | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Approval assurance gaps (C-05) |
| Approval hardening: identity, content check, alert acknowledgement, step-up, SHA-256 fingerprint, verify | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Yes |
| Approved report PDF ("approved electronically", Hindi shaping) | link | ✓ | — | ✓ | ✓ | n/a | no printer | Yes, after approvals |
| Care-team messages (immutable, polling) | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Yes |
| Audit log (DB-enforced append-only), CSV export | ✓ | ✓ | ✓ | ✓ | ✓ | n/a | — | Yes |
| System status (DB, AI, worker, STT, alert delivery, kiosk interview) | ✓ | ✓ | — | ✓ | ✓ | n/a | — | Yes |
| Demo Mode, demo seed, demo quick access | ✓ | ✓ | — | flag-gated | ✓ | n/a | — | **Fix the defaults first (Security F-01)** |
| On-premise packaging: Docker, Caddy TLS, least-privilege DB, egress proxy, backups, PITR, health check | — | ✓ | — | — | manual drills | n/a | throwaway stack only | Gaps: Deployment F-01 to F-09 |
| Kiosk machine kit (scripts and guide) | — | — | — | — | syntax only | n/a | **never run** | No |
