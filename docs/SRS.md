# Software Requirements Specification (SRS)
## TBC Attendance Intelligence & HR Monitoring System (TBC-AIHRMS)

- **Institution:** Tanzania Broadcasting Corporation (TBC)
- **Offices Covered:** Mikocheni (Broadcasting House) & Tazara (Nyerere Road), Dar es Salaam
- **Source Biometric Platform:** ZKTeco / ZKTime Web `2.0.4.14958` (`FIRST IN LAST OUT` monthly PDF reports; extensible to punch-level transaction feeds)
- **Standards Reference:** Designed with reference to e-Government Authority (e-GA), Tanzania:
  - *Standards and Guidelines for Development, Acquisition, Operation and Maintenance of e-Government Applications* (`eGA/EXT/APA/005`, Version 3.0, February 2026)
  - *Technical Standards and Guidelines for Public Institutions' Website* (`eGA/EXT/APA/009`, Version 2.0, July 2022)
  - *Disclaimer:* Reference to e-GA standards reflects engineering alignment only; formal e-GA compliance or certification requires official assessment by e-GA and TBC ICT.

---

## 1. Purpose and Institutional Problem Statement

Prior to TBC-AIHRMS, the TBC IT Administrator manually downloaded monthly combined **First In Last Out** PDF reports from ZKTime Web covering both Mikocheni and Tazara offices, after which Human Resource officers physically collected and manually analyzed attendance sheets without automated integration of broadcast shift rosters, overnight shifts, outside broadcasting duties, regional travel, or approved leave.

TBC-AIHRMS eliminates manual distribution and ad-hoc spreadsheet analysis by providing a single centralized web platform where:
1. IT uploads the combined monthly PDF once.
2. Deterministic parsers extract, validate, reconcile, and store immutable raw biometric rows.
3. A rule-based engine evaluates attendance against each employee's active schedule, weekly shift plan, public holidays, approved official duties, and approved leaves.
4. Authorized HR officers, directors, section managers, team leads, shift coordinators, and employees access scoped information securely from any authorized workstation.

---

## 2. Core Analytical Principle

TBC-AIHRMS strictly separates three independent dimensions on every daily record:
1. **Attendance Compliance & Authorized Institutional Activity** (`ON_TIME`, `PRESENT`, `LATE`, `EARLY_DEPARTURE`, `OFFICIAL_DUTY`, `APPROVED_LEAVE`, `APPROVED_PERMISSION`, `REST_DAY`, `PUBLIC_HOLIDAY`, `NO_BIOMETRIC_RECORD`, etc.)
2. **Biometric Record Quality** (`COMPLETE`, `OVERNIGHT_PAIRED`, `IDENTICAL_TIMESTAMPS`, `MISSING_CHECK_IN`, `MISSING_CHECK_OUT`, `NO_BIOMETRIC_RECORD`, `INCONSISTENT_SEQUENCE`)
3. **HR Verification Status** (`NOT_REQUIRED`, `PENDING_HR_VERIFICATION`, `EXPLANATION_SUBMITTED`, `SUPERVISOR_VERIFIED`, `VERIFIED_RESOLVED`)

An employee lacking a normal biometric scan is **never** automatically declared absent if covered by an approved Official Duty, travel assignment, leave, or rest day. Identical check-in/check-out timestamps (`First Check In = Last Check Out`) are flagged as `IDENTICAL TIMESTAMPS – REQUIRES VERIFICATION` data-quality anomalies rather than absenteeism.

---

## 3. Stakeholder Roles & Access Matrix

| Role Code | Role Name | Key Permitted Capabilities | Explicit Restrictions |
| :--- | :--- | :--- | :--- |
| `SYSTEM_ADMIN` | System Administrator | Users, RBAC roles, system settings, audit logs, backups | Does not fabricate biometric punches |
| `IT_ADMIN` | IT Administrator | Upload ZKTeco PDFs, inspect jobs, reprocess, manage aliases, view logs | **Cannot** approve HR attendance exceptions |
| `HR_ADMIN` | HR Administrator | Employees, official organogram, schedules, duties, leaves, exceptions, all 17 reports | Password hashes never exposed |
| `HR_OFFICER` | HR Officer | Analyze attendance, investigate anomalies, decide exceptions, export permitted reports | Cannot alter system security settings |
| `DIRECTOR` | Directorate Director / Unit Head | Scoped directorate/unit analytics, operational subdivisions, duty management, reports | Restricted to assigned unit subtree |
| `SECTION_MANAGER` | Section Manager | Scoped section analytics, operational teams, weekly shifts, supervisor verification | Cannot access unrelated sections |
| `TEAM_LEAD` | Team Lead | Scoped team attendance, draft/submit weekly shift plans, submit verification notes | Must submit shift plans for coordinator/manager publish |
| `SHIFT_COORDINATOR` | Shift Coordinator | Prepare, copy, bulk-assign, and publish weekly shift rosters within scope | Restricted to authorized organizational scope |
| `EMPLOYEE` | Employee | View personal profile, schedule, shifts, notifications; submit leave/anomaly explanations | Strictly blocked (`403`) from viewing other employees |

---

## 4. Functional Requirements Summary

- **FR-01 Organizational Hierarchy:** Reproduce TBC's official organogram (`Board of Directors` → `Director General` → 9 direct units/directorates + 5 core operational directorates + official sections) while supporting unlimited-depth operational subsections and teams (`is_official_organogram = False`) without altering the official organogram.
- **FR-02 Employee Registry:** Unique `personnel_no` primary matching key, normalized `firstname.lastname` account provisioning, unique random one-time initial password, mandatory password change on first login, Excel template import, and effective-dated inter-office/inter-unit transfers.
- **FR-03 Working Schedules & Shifts:** Configurable Schedule Templates A (`06:00–14:00`), B (`14:00–23:00`), C (`22:00–06:00` crossing midnight), and D (`08:00–17:00` Mon–Fri with configurable earliest arrival and grace period); weekly shift calendar, bulk assignment, turnaround conflict detection requiring confirmation, copy-week, publishing, and full revision history.
- **FR-04 ZKTeco PDF Ingestion:** Validate `%PDF-` signature, file size, and absence of active `/JavaScript` or `/Launch` payloads; compute SHA-256 hash to prevent duplicate uploads; extract rows via `pdfplumber` + `PyMuPDF` with `pytesseract` OCR fallback; match by `personnel_no`; reconcile ZKTeco department labels via `department_aliases`; resolve Mikocheni vs Tazara office without guessing.
- **FR-05 Official Duty & Leave:** Date-range management (single day to multi-month), amendments (extend, shorten, early `actual_return_date`, destination update, cancel, reopen) with versioned audit history; preserves biometric punches if recorded on duty days.
- **FR-06 Exceptions & Multi-Level Workflow:** Employee self-service and officer-on-behalf explanations (`DRAFT`, `SUBMITTED`, `PENDING_REVIEW`, `ADDITIONAL_INFO_REQUIRED`, `APPROVED`, `REJECTED`, `CANCELLED`, `AMENDED`); unapproved requests never alter compliance status.
- **FR-07 Organizational Analytics & 17 Institutional Reports:** Distinct employee rollups (`COUNT(DISTINCT employee_id)`) preventing double-counting; Mikocheni vs Tazara comparisons; PDF, Excel (`.xlsx`), and CSV exports for all 17 institutional reports.

---

## 5. Non-Functional Requirements

- **Security:** PBKDF2-SHA256 password hashing, JWT `session_version` instant revocation on password change/reset, 5-attempt account lockout, optional RFC 6238 TOTP MFA, CSRF/CORS controls, append-only `audit_logs`.
- **Portability:** OS-independent Docker Compose stack runnable locally on Windows laptops via Docker Desktop and on Linux institutional servers.
- **Maintainability:** Deterministic Python calculation engine with full automated `pytest` and `vitest` suites.
