# Database Design Documentation
## TBC-AIHRMS Normalized PostgreSQL Schema

TBC-AIHRMS implements **30 normalized relational tables** managed through version-controlled Django migrations (`backend/apps/*/migrations/`).

---

## 1. Core Design Principles

1. **Strict Separation of Raw vs Calculated Data:**
   - Raw ZKTeco First-In-Last-Out rows are stored verbatim in `attendance_records` (and future punch events in `raw_punch_transactions`).
   - Deterministic rule evaluations, schedule pairings, and HR review states are stored in `attendance_daily_summaries`. Re-running schedule mappings or approving an official duty recalculates `attendance_daily_summaries` without mutating `attendance_records`.
2. **Effective-Dated Historical Integrity:**
   - `employee_assignments`, `schedule_assignments`, and `organizational_relationships` carry `effective_from` and `effective_to` dates so department/office transfers and mid-month schedule changes never overwrite prior dates.
3. **Zero Double-Counting on Hierarchical Rollups:**
   - All organizational unit rollups resolve descendant `organizational_units` via breadth-first traversal and aggregate `DISTINCT employee_id`.

---

## 2. Complete Table Catalog (30 Entities)

| # | PostgreSQL Table Name | Django Model | Primary Responsibility |
| :- | :--- | :--- | :--- |
| 1 | `users` | `core.User` | Institutional accounts, password hashes, MFA, lockout & `session_version` |
| 2 | `roles` | `core.Role` | Configurable RBAC roles (`SYSTEM_ADMIN` .. `EMPLOYEE`) |
| 3 | `permissions` | `core.SystemPermission` | Granular backend permission codes (`hr.approve_exceptions`, etc.) |
| 4 | `user_roles` | `core.UserRole` | User-to-role bindings with `organizational_unit` & `office` scope |
| 5 | `offices` | `core.Office` | TBC physical offices (`MIKOCHENI`, `TAZARA`) & ZKTeco device IDs |
| 6 | `organizational_units` | `organization.OrganizationalUnit` | Unlimited-depth official organogram & operational subsections/teams |
| 7 | `organizational_positions` | `organization.OrganizationalPosition` | Institutional job positions & leadership flags |
| 8 | `organizational_relationships` | `organization.OrganizationalRelationship` | Reporting, operational subdivision, and matrix lineage |
| 9 | `employees` | `organization.Employee` | Master employee registry keyed by ZKTeco `personnel_no` |
| 10 | `employee_assignments` | `organization.EmployeeAssignment` | Effective-dated historical office, unit, and manager transfers |
| 11 | `department_aliases` | `organization.DepartmentAlias` | ZKTeco department label reconciliation & confirmation history |
| 12 | `schedules` | `schedules.WorkSchedule` | Configurable Schedule Templates A, B, C (overnight), D & custom |
| 13 | `schedule_assignments` | `schedules.ScheduleAssignment` | Effective-dated employee schedule assignments |
| 14 | `weekly_shift_plans` | `schedules.WeeklyShiftPlan` | Weekly unit shift rosters (`DRAFT`, `PENDING_APPROVAL`, `PUBLISHED`, `REVISED`) |
| 15 | `weekly_shift_assignments` | `schedules.WeeklyShiftAssignment` | Daily shift/rest assignments with per-cell JSON `change_log` |
| 16 | `holidays` | `schedules.PublicHoliday` | National & office-specific Tanzania public holidays |
| 17 | `uploaded_reports` | `biometrics.UploadedReport` | Original ZKTeco PDF metadata, `sha256_hash` uniqueness, status |
| 18 | `report_processing_jobs` | `biometrics.ReportProcessingJob` | Extraction run metrics, warnings, missing dates & error logs |
| 19 | `attendance_records` | `biometrics.ExtractedAttendanceRecord` | Immutable raw First-In-Last-Out rows extracted from ZKTeco PDF |
| 20 | `raw_punch_transactions` | `biometrics.RawPunchTransaction` | Future-ready detailed biometric scan events (`(personnel_no, punch_timestamp, device_id)`) |
| 21 | `attendance_daily_summaries` | `operations.AttendanceDailySummary` | Calculated daily status, biometric quality, HR review status & trace |
| 22 | `attendance_anomalies` | `operations.AttendanceAnomaly` | Detected data-quality, unmapped, overnight & repeated anomalies |
| 23 | `attendance_reviews` | `operations.AttendanceReview` | HR officer & supervisor verification audit decisions |
| 24 | `leave_records` | `operations.LeaveRecord` | Versioned annual, sick, compassionate, training & permission records |
| 25 | `official_duty_assignments` | `operations.OfficialDutyAssignment` | Outside broadcasting, field reporting & regional travel assignments |
| 26 | `attendance_exception_requests` | `operations.AttendanceExceptionRequest` | Self-service & on-behalf explanations and exception requests |
| 27 | `approval_workflows` | `operations.ApprovalWorkflowStep` | Multi-stage supervisor → HR approval step ledger |
| 28 | `notifications` | `core.Notification` | In-application & optional SMTP notification queue |
| 29 | `audit_logs` | `core.AuditLog` | Immutable append-only institutional audit trail |
| 30 | `system_settings` | `core.SystemSetting` | Configurable arrival windows, grace periods & retention policies |
