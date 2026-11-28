# Deployment, Environment Separation & Security Testing Guide
## TBC Attendance Intelligence & HR Monitoring System (TBC-AIHRMS)

---

## 1. Separation of Environments & Standalone Air-Gapped ZKTeco Architecture

> **Zero Live ZKTeco Server Dependency (Development & Production):** TBC-AIHRMS is intentionally architected to operate **100% standalone without any direct network, database, or API connection to the ZKTeco server** — both on local Windows Docker Desktop laptops and on the live TBC production server. Monthly combined `First In Last Out` PDF reports exported from `ZKTime Web 2.0.4.14958` are uploaded directly through the web interface over HTTPS.

| Environment | `DJANGO_ENV` | Database | Debug | Seed Sample Data | HTTPS / HSTS |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Development** | `development` | PostgreSQL (Docker) or SQLite (bare CLI) | `True` | Optional (`SEED_DEV_SAMPLE_DATA=True`) | Off (localhost) |
| **Testing** | `testing` | Isolated in-memory DB (`pytest`) | `False` | Test fixtures only | Simulated |
| **Production** | `production` | Managed PostgreSQL 16 (`postgres_data` + encrypted backups) | `False` | **Disabled** (refused by code guard) | Mandatory TLS + HSTS |

---

## 2. Production Hardening Checklist (Pre-Deployment)

Before deploying on TBC institutional infrastructure or submitting for TBC ICT / e-GA review:

1. Copy `.env.example` to `.env` and set:
   - `DJANGO_ENV=production`
   - `DJANGO_DEBUG=False`
   - `DJANGO_SECRET_KEY=<64+ character cryptographic random secret>`
   - `POSTGRES_PASSWORD=<strong database password>`
   - `SEED_DEV_SAMPLE_DATA=False`
   - `DJANGO_ALLOWED_HOSTS=aihrms.tbc.go.tz`
   - `CORS_ALLOWED_ORIGINS=https://aihrms.tbc.go.tz`
   - `CSRF_TRUSTED_ORIGINS=https://aihrms.tbc.go.tz`
2. Terminate TLS 1.2/1.3 at the institutional Nginx reverse proxy / load balancer with TBC's official SSL certificate.
3. Provision the initial System Administrator securely:
   ```bash
   docker compose exec backend python manage.py bootstrap_admin --username sys.admin --email sys.admin@tbc.go.tz
   ```
   Sign in immediately and replace the one-time temporary password.
4. Schedule daily encrypted PostgreSQL + `media_data` volume backups to off-host TBC storage according to institutional retention policy.

---

## 3. Pre-Deployment Security Testing Process

Execute the following verification protocol prior to every institutional release:

1. **Automated RBAC & Scope Boundary Suite:**
   ```bash
   docker compose exec backend pytest tests/test_phase6_security_acceptance.py
   ```
   Confirms:
   - Horizontal privilege escalation blocked (`Employee A` → `Employee B` profile returns `403`).
   - Organizational subtree isolation (`ICT Manager` → `Radio Section` returns `403`).
   - Separation of duties (`IT_ADMIN` attempting HR exception approval returns `403`).
   - Session revocation (`session_version` increment immediately invalidates active JWTs with `401`).
   - Brute-force lockout (`5` failed attempts trigger `423 Locked`).
   - Audit log immutability (`AuditLog.delete()` raises `PermissionDenied`).
2. **Malicious Upload Verification:**
   ```bash
   docker compose exec backend pytest tests/test_phase3_pdf_processing.py
   ```
   Confirms non-PDFs, oversized uploads, encrypted files, and PDFs containing `/JavaScript` or `/Launch` actions are rejected before parsing.
3. **Dependency & Secret Hygiene Check:**
   - Verify `.env`, `*.pem`, `*.key`, and runtime databases are excluded via `.gitignore` (`git status --ignored`).
   - Run `npm audit` and `pip check` during CI builds.
