# Test Cases & Acceptance Verification Matrix
## TBC-AIHRMS Automated & Functional Quality Assurance

Automated tests are located in:
- **Backend (`pytest`):** `backend/tests/test_phase1_foundation.py` through `backend/tests/test_phase6_security_acceptance.py`
- **Frontend (`vitest`):** `frontend/src/__tests__/app.test.tsx`

---

## 1. Automated Test Matrix

| Test ID | Domain | Scenario Tested | Expected Deterministic Outcome | Automated Test Location |
| :--- | :--- | :--- | :--- | :--- |
| **TC-01** | Organization | Seed TBC official organogram + create 6-level operational sub-teams beneath `SEC-ICT` | Unlimited depth supported; `is_official_organogram=False` preserves official chart | `test_phase1_foundation.py` |
| **TC-02** | Auth & Accounts | Provision two employees named `John Doe` | Normalized usernames `john.doe` & `john.doe2`; distinct random temp passwords; `403 PASSWORD_CHANGE_REQUIRED` until changed | `test_phase1_foundation.py` |
| **TC-03** | Employee Transfers | Transfer employee from Mikocheni ICT to Tazara Radio mid-month + Excel `.xlsx` import | Previous `EmployeeAssignment` closed at `effective_from - 1d`; new active record opened | `test_phase1_foundation.py` |
| **TC-04** | Schedules | Change employee schedule effective Wednesday Nov 11 | Monday Nov 9 & Tuesday Nov 10 still resolve to original Schedule D | `test_phase2_schedules.py` |
| **TC-05** | Weekly Shifts | Revise Wednesday shift to Overnight C, then attempt Thursday 06:00 Morning Shift A | Mon/Tue unchanged; Thursday returns `409 Conflict` requiring confirmation | `test_phase2_schedules.py` |
| **TC-06** | ZKTeco PDF | Upload combined Mikocheni & Tazara PDF with numeric `First Name: 15` (`000000015`), unknown `000000999`, unknown dept `EXTERNAL ARCHIVES` | `000000015` matches accurately; unknown dept left `UNMAPPED`; identical timestamps flagged for verification; duplicate upload blocked (`409`); malicious `/JavaScript` PDF blocked (`400`) | `test_phase3_pdf_processing.py` |
| **TC-07** | Overnight Shift | Employee checks in `21:58` Day 1 and checks out `06:03` Day 2 on Schedule C (`22:00–06:00`) | Day 1 paired (`OVERNIGHT_PAIRED`, `ON_TIME`); Day 2 evaluated as `REST_DAY` with zero false absence | `test_phase4_attendance_operations.py` |
| **TC-08** | Official Duty | Record regional assignment (with morning office scan on Day 1), extend period, then record early `actual_return_date` | Covered days = `OFFICIAL_DUTY` while preserving `07:45–09:10` scan; post-early-return days revert to normal schedule evaluation | `test_phase4_attendance_operations.py` |
| **TC-09** | Exceptions | Employee submits explanation (`SUBMITTED`) → HR approves (`APPROVED`) | Unapproved submission keeps status unapproved (`EXPLANATION_SUBMITTED`); HR approval updates to `PRESENT` & `VERIFIED_RESOLVED` | `test_phase4_attendance_operations.py` |
| **TC-10** | Analytics & Reports | Aggregate Directorate containing nested sections & teams; export all 17 reports in JSON, PDF, XLSX, CSV | Zero double-counting (`COUNT(DISTINCT)`); valid `%PDF-`, OOXML `.xlsx`, and UTF-8 CSV outputs | `test_phase5_analytics_reports.py` |
| **TC-11** | Security & RBAC | Employee views peer profile; Section Manager views other section or edits peer shift; IT Admin attempts HR approval; password reset session revocation; 5 failed logins | All unauthorized requests return `403`; old JWT returns `401`; 6th login returns `423 Locked`; `AuditLog.delete()` raises `PermissionDenied` | `test_phase6_security_acceptance.py` |
| **TC-12** | Frontend UI | Role-aware navigation filtering, Sign-In screen, Mandatory Password Change gate, status chip semantics | Standard employee sees only self-service items; `IDENTICAL_TIMESTAMPS` rendered as warning verification chip | `frontend/src/__tests__/app.test.tsx` |
