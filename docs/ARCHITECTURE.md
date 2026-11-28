# Technical Architecture Documentation
## TBC Attendance Intelligence & HR Monitoring System (TBC-AIHRMS)

---

## 1. Architectural Overview

TBC-AIHRMS follows a modular, layered enterprise web architecture:

```
┌───────────────────────────────────────────────────────────────────────────┐
│                        Client Browser (Desktop / Mobile)                  │
└─────────────────────────────────────┬─────────────────────────────────────┘
                                      │ HTTP / HTTPS
┌─────────────────────────────────────▼─────────────────────────────────────┐
│          Nginx Reverse Proxy (:8080 / :443) or Next.js Edge Rewrite       │
│        Routes /api/* & /media/* -> Django Backend | /* -> Next.js UI      │
└──────────────────┬──────────────────────────────────────┬─────────────────┘
                   │                                      │
┌──────────────────▼──────────────────┐  ┌────────────────▼─────────────────┐
│   Frontend: Next.js 14 (TypeScript) │  │ Backend: Django 5.1 + DRF + JWT  │
│ - React 18 App Router               │  │ - RBAC & Subtree Scope Guards    │
│ - Material Design 3 TBC Theme       │  │ - Deterministic Attendance Engine│
│ - Recharts Interactive Analytics    │  │ - PDF/Excel/CSV Report Renderer  │
│ - 15 Permission-Aware Modules       │  │ - Append-Only Audit Logger       │
└─────────────────────────────────────┘  └────────┬───────────────┬─────────┘
                                                  │               │
                                  ┌───────────────▼───┐   ┌───────▼─────────┐
                                  │ PostgreSQL 16 DB  │   │  Redis 7 Broker │
                                  │ (30 Normalized    │   └───────┬─────────┘
                                  │  Domain Tables)   │           │
                                  └───────────────▲───┘   ┌───────▼─────────┐
                                                  │       │  Celery Worker  │
                                                  └───────┴─ PDF Extraction │
                                                            & Recalculation │
                                                            (PyMuPDF,       │
                                                             pdfplumber,    │
                                                             Tesseract OCR) │
                                                          └─────────────────┘
```

---

## 2. Backend Domain Modules (`backend/apps/`)

1. **`apps.core` (Identity, Security & Governance)**
   - Custom `User` model with `session_version` revocation, account lockout (`failed_login_attempts`, `locked_until`), `must_change_password` first-login gate, and RFC 6238 TOTP MFA.
   - Configurable `Role`, `SystemPermission`, and `UserRole` (supporting both organizational unit scope and office scope).
   - `Office` registry (`MIKOCHENI`, `TAZARA`), `SystemSetting`, `Notification`, and immutable `AuditLog`.
2. **`apps.organization` (Institutional Hierarchy & Employee Lifecycle)**
   - `OrganizationalUnit` supporting unlimited parent-child depth via BFS subtree traversal (`get_descendant_ids_for_many`), cleanly separating official TBC organogram units (`is_official_organogram=True`) from operational teams (`is_official_organogram=False`).
   - `Employee`, `EmployeeAssignment` (historical transfer ledger), `OrganizationalPosition`, `OrganizationalRelationship`, and `DepartmentAlias` (ZKTeco department reconciliation).
3. **`apps.schedules` (Schedules, Broadcast Shifts & Holidays)**
   - `WorkSchedule` (Templates A, B, C, D + custom), effective-dated `ScheduleAssignment`, `WeeklyShiftPlan`, `WeeklyShiftAssignment` (with per-change JSON revision log and turnaround conflict detector), and `PublicHoliday`.
4. **`apps.biometrics` (ZKTeco PDF Ingestion & Raw Storage)**
   - `UploadedReport`, `ReportProcessingJob`, `ExtractedAttendanceRecord` (`attendance_records`), and future-ready `RawPunchTransaction`.
   - Security validator rejects non-PDFs, oversized uploads, encrypted files, and malicious `/JavaScript` or `/Launch` PDF objects before parsing.
5. **`apps.operations` (Official Duty, Leave, Exceptions & Deterministic Engine)**
   - `OfficialDutyAssignment`, `LeaveRecord`, `AttendanceExceptionRequest`, `ApprovalWorkflowStep`, `AttendanceDailySummary`, `AttendanceAnomaly`, and `AttendanceReview`.
   - `engine.py` deterministically pairs overnight shifts (`22:00` Day N with `06:00` Day N+1), preserves biometric scans on official duty days, respects `actual_return_date` early returns, and separates compliance, biometric quality, and HR verification status.
6. **`apps.analytics` (Hierarchical Aggregation & 17 Institutional Reports)**
   - Distinct employee set aggregation (`COUNT(DISTINCT employee_id)`) across organizational subtrees, consolidated Mikocheni vs Tazara comparison, and `ReportLab` PDF / `OpenPyXL` Excel / CSV report exporters.

---

## 3. Environment Separation

Configuration is cleanly separated across:
- `config.settings.development` — Local development & Docker Desktop evaluation (`DEBUG=True`, optional anonymized sample dataset seeding).
- `config.settings.testing` — Automated `pytest` test suite using isolated in-memory database and eager Celery execution.
- `config.settings.production` — Hardened institutional deployment (`DEBUG=False`, mandatory external `DJANGO_SECRET_KEY`, `SECURE_SSL_REDIRECT`, HSTS, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `X_FRAME_OPTIONS="DENY"`).
