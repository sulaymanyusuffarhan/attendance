# TBC Attendance Intelligence & HR Monitoring System (TBC-AIHRMS)

Centralized institutional biometric attendance reconciliation, flexible organizational management, broadcast shift scheduling, official duty tracking, deterministic anomaly detection, HR verification, and reporting platform for the **Tanzania Broadcasting Corporation (TBC)** covering **Mikocheni** and **Tazara** offices.

> **Standards Alignment Note:** Designed with reference to e-Government Authority (e-GA) Tanzania guidelines `eGA/EXT/APA/005` (Version 3.0, Feb 2026) and `eGA/EXT/APA/009` (Version 2.0, July 2022). Reference to these standards indicates architectural alignment and does not constitute formal e-GA certification prior to official institutional assessment.

---

## Key Capabilities

- **100% Standalone / Offline Operation (Both Windows Laptop & Live Production — Zero ZKTeco Server Access Required):** Neither local Windows Docker Desktop evaluation nor live TBC institutional deployment requires network, database, or SDK connectivity to the ZKTeco biometric server. IT Administrators simply export the monthly combined **First In Last Out** PDF from `ZKTime Web 2.0.4.14958` (Mikocheni + Tazara) and upload it via the browser. Files are validated, SHA-256 hashed against duplicates, extracted via `pdfplumber` + `PyMuPDF` (`Tesseract OCR` fallback), matched deterministically by `Personnel No.`, reconciled via `department_aliases`, and stored separately from calculated summaries.
- **Official Organogram + Flexible Operational Subdivisions:** Reproduces the official TBC Organogram (`Board of Directors` → `Director General` → all 14 Directorates & Direct Units → Official Sections) while allowing unlimited-depth operational subsections and teams (e.g. `Network and Security Team`, `Broadcasting Systems Team`) without modifying the official chart.
- **Broadcast Shifts & Overnight Pairing:** Configurable Schedule Templates **A** (`06:00–14:00`), **B** (`14:00–23:00`), **C** (`22:00–06:00` crossing midnight — automatically pairing next-morning check-out!), and **D** (`08:00–17:00` Mon–Fri with configurable grace period), weekly shift planning, conflict confirmation dialogs, and full revision history.
- **Official Duty, Travel, Leave & Exceptions:** Date-range assignments (Outside Broadcasting, field reporting, regional travel, technical installations), versioned amendments (extend, shorten, early actual return date, cancel), employee self-service anomaly explanations, and multi-level supervisor → HR approval workflows.
- **Strict Analytical Separation:** Separates **(1) Attendance Compliance & Approved Activity**, **(2) Biometric Record Quality** (flagging `First Check In = Last Check Out` as `IDENTICAL TIMESTAMPS – REQUIRES VERIFICATION`, never proof of absenteeism), and **(3) HR Verification Status**.
- **All 17 Institutional Reports:** Exportable in **PDF**, **Excel (`.xlsx`)**, and **CSV** formats, alongside interactive drill-down analytics from Institution → Directorate/Unit → Section → Team → Individual Employee without double-counting.

---

## Quick Start on Windows Laptop (Docker Desktop)

### Prerequisites
1. Install **Docker Desktop for Windows** (ensure WSL 2 backend is enabled and Docker Desktop is running).
2. Install **Git for Windows**.

### 1. Clone the Repository & Configure Environment
Open **PowerShell** or **Command Prompt**:

```powershell
git clone https://github.com/sulaymanyusuffarhan/attendance.git
cd attendance
copy .env.example .env
```

*(Note: `.gitattributes` enforces LF line endings automatically so Linux container entrypoints run cleanly on Windows without CRLF issues.)*

### 2. Start the Complete Stack
```powershell
docker compose up --build
```

Docker Compose builds and starts 6 persistent services (`postgres`, `redis`, `backend`, `celery_worker`, `frontend`, `nginx`) with named volumes (`postgres_data`, `redis_data`, `media_data`, `static_data`).

### 3. Access URLs

| Service | Local URL | Purpose |
| :--- | :--- | :--- |
| **Web Application (Next.js UI)** | `http://localhost:3000` | Primary desktop & mobile institutional interface |
| **Nginx Unified Gateway** | `http://localhost:8080` | Reverse-proxied frontend + backend gateway |
| **Backend REST API Health** | `http://localhost:8000/api/health/` | Django REST Framework API & status check |
| **Django Admin Console** | `http://localhost:8000/admin/` | Low-level system administration |

---

## Initial Administrator Setup & Development Sample Accounts

### Production / Clean Database Bootstrap
When `SEED_DEV_SAMPLE_DATA=False` (or in production), no demo accounts are created. Run:

```powershell
docker compose exec backend python manage.py bootstrap_admin --username sys.admin --email sys.admin@tbc.go.tz
```
A unique cryptographic **one-time temporary password** is printed once to the terminal and must be changed immediately on first login.

### Local Development Mode (`SEED_DEV_SAMPLE_DATA=True`)
In local development mode ONLY, anonymized TBC sample data and a real processed ZKTeco PDF (`backend/samples/zkteco_filo_november_2026.pdf`) are loaded automatically. You can sign in using the quick-fill buttons on the login page (Dev password: `TbcDev@2026!`):

- **HR Administrator:** `neema.mwakasege`
- **IT Administrator:** `baraka.kileo`
- **System Administrator:** `sys.admin`
- **Director (Technical Services):** `juma.nchimbi`
- **Section Manager (ICT Services):** `halima.kassim`
- **Shift Coordinator & Team Lead:** `kelvin.mushi`
- **Employee (Tazara Radio — Self-Service):** `salma.bakari`

### How to Create New Employees & Users
1. Sign in as **HR Administrator** (`neema.mwakasege`).
2. Open **4. Employee Management** → **Register Employee** (or download the `.xlsx` Excel Template and click **Import Excel**).
3. Enter the employee's ZKTeco `Personnel No.`, names, office (`Mikocheni` or `Tazara`), unit/team, and default schedule.
4. The system automatically generates a normalized `firstname.lastname` username and displays a **unique one-time temporary password** that the employee must change on first login.
5. To grant additional roles (e.g., `SECTION_MANAGER` or `SHIFT_COORDINATOR`), sign in as **System Administrator** (`sys.admin`) and open **12. User Management** → **+ Assign Role**.

### How to Upload & Test a Sample ZKTeco PDF
1. Sign in as **IT Administrator** (`baraka.kileo`).
2. Open **2. Report Upload & Processing**.
3. Click **Download Sample ZKTeco PDF (Nov 16–27)** to save a fresh multi-page combined Mikocheni & Tazara `ZKTime Web 2.0.4.14958` PDF to your laptop (or use `backend/samples/zkteco_filo_november_2026.pdf`).
4. Select the PDF file and click **Upload & Process Report**.

---

## Running Automated Tests

### Backend Test Suite (`pytest` — Phases 1 to 6)
```powershell
docker compose exec backend pytest
```
*(Or locally in a Python 3.11 virtual environment: `cd backend && pytest`)*

### Frontend Test Suite (`vitest` + TypeScript Production Build)
```powershell
cd frontend
npm test
npm run build
```

---

## Stopping the Application & Database Backup / Restore

### Stop Containers (Preserving Database & Uploaded PDFs)
```powershell
docker compose down
```
*(Avoid `-v` unless you intentionally want to wipe local volumes.)*

### Back Up & Restore PostgreSQL on Windows PowerShell
```powershell
# Create SQL backup in .\backups\
.\scripts\backup_restore.ps1 -Action backup

# Restore from a backup file
.\scripts\backup_restore.ps1 -Action restore -BackupFile .\backups\tbc_aihrms_20261128_120000.sql
```
*(Linux/macOS administrators can use `./scripts/backup_restore.sh backup` and `./scripts/backup_restore.sh restore <file.sql.gz>`.)*

---

## Troubleshooting Guide (Windows Laptop)

1. **Port `3000`, `8000`, `8080`, or `5432` already in use:**
   Check running local services (`netstat -ano | findstr :3000`) or stop conflicting local PostgreSQL/Node processes before running `docker compose up --build`.
2. **Docker Desktop WSL 2 not running:**
   Start Docker Desktop from the Windows Start Menu and wait until the bottom-left engine indicator turns green.
3. **Duplicate PDF upload message (`HTTP 409 Conflict`):**
   TBC-AIHRMS computes a SHA-256 hash of every uploaded PDF to prevent accidental double imports. To re-run extraction after updating department aliases, click **Reprocess** next to the existing report in **Report Upload & Processing**.

---

## Documentation Index (`docs/`)

- [`docs/SRS.md`](docs/SRS.md) — Software Requirements Specification
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — Technical Architecture Documentation
- [`docs/DATABASE.md`](docs/DATABASE.md) — Normalized 30-Table PostgreSQL Schema Reference
- [`docs/TEST_CASES.md`](docs/TEST_CASES.md) — Test Cases & Acceptance Verification Matrix
- [`docs/USER_MANUAL.md`](docs/USER_MANUAL.md) — Role-by-Role Institutional User Manual
- [`docs/DEPLOYMENT_AND_SECURITY.md`](docs/DEPLOYMENT_AND_SECURITY.md) — Environment Separation, Hardening & Security Testing
