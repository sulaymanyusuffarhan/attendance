# Institutional User Manual
## TBC Attendance Intelligence & HR Monitoring System (TBC-AIHRMS)

---

## 1. Signing In & First-Time Account Activation

1. Open TBC-AIHRMS in your browser (`http://localhost:3000` or `http://localhost:8080`).
2. Sign in using your normalized TBC institutional username (`firstname.lastname`, e.g., `neema.mwakasege`) and your one-time temporary password.
3. **First Login:** You will be prompted on the **Mandatory First-Login Password Update** screen to set a personal password of at least 10 characters. Operational screens remain locked until this step completes.
4. **Optional MFA:** Users may enable 6-digit Authenticator App TOTP verification via `/api/auth/mfa/` or account security settings.

---

## 2. IT Administrator Guide

- **Uploading Monthly ZKTeco Reports:**
  1. Navigate to **2. Report Upload & Processing**.
  2. Select the monthly combined **First In Last Out** PDF exported from `ZKTime Web 2.0.4.14958` and click **Upload & Process Report**.
  3. Review the extraction summary: extracted rows, matched employees, unmapped personnel numbers, unmapped ZKTeco department labels, and SHA-256 hash.
- **Reconciling ZKTeco Department Labels:**
  1. Scroll to **ZKTeco Department Name Reconciliation**.
  2. Map any `UNMAPPED` source label (e.g., `EXTERNAL ARCHIVES`) to its official TBC unit and click **Reprocess** on the report.
  3. Once extraction warnings are addressed, click **Approve for HR**. *(Note: IT Administrators cannot approve HR employee attendance exceptions.)*

---

## 3. HR Administrator & HR Officer Guide

- **Managing Organizational Structure & Teams:**
  - Open **3. Organizational Structure** to explore the official TBC Organogram (`Board` → `Director General` → Directorates, Units & Sections) or create flexible **Operational Subsections / Teams** beneath any section without altering the official organogram.
- **Registering, Importing & Transferring Employees:**
  - Open **4. Employee Management** to register staff (recording ZKTeco `Personnel No.`), copy the generated one-time temporary password securely, import employees using the downloadable `.xlsx` template, or transfer employees across sections/offices with effective dates.
- **Reviewing Anomalies & Approving Exceptions:**
  - Open **9. Anomaly Detection** and **10. HR Review Centre** to inspect `IDENTICAL TIMESTAMPS – REQUIRES VERIFICATION`, missing check-ins/outs, and employee explanations. Approve, reject, or request additional information.
- **Generating Institutional Reports:**
  - Open **11. Reports & Exports**, choose any of the **17 required TBC reports**, filter by Year, Month, Office (`Mikocheni` / `Tazara`), or Organizational Unit, preview on screen, and export as **PDF**, **Excel (`.xlsx`)**, or **CSV**.

---

## 4. Directors, Section Managers, Team Leads & Shift Coordinators

- **Preparing & Publishing Weekly Broadcast Shifts:**
  1. Open **5. Schedule & Shift Management**.
  2. Select the target Monday week start and your Section or Team.
  3. Assign `Schedule A (06:00–14:00)`, `Schedule B (14:00–23:00)`, `Schedule C (22:00–06:00 Overnight)`, `Rest Day`, or copy a previous week's schedule.
  4. If an overnight turnaround conflict is detected (e.g., 06:00 morning shift immediately after a 22:00–06:00 night shift), review the warning dialog before confirming or choosing another shift.
  5. Team Leads click **Submit** for approval; Shift Coordinators / Section Managers click **Publish** to notify assigned staff.
- **Recording Official Duty & Travel:**
  - Open **6. Official Duty & Travel** to record Outside Broadcasting (OB), field reporting, or regional travel date ranges, or use **Amend / Return** to extend dates or record an early `Actual Return Date`.

---

## 5. Individual Employee Guide

- **Viewing Your Attendance & Shifts:**
  - **1. Dashboard** and **5. Schedule & Shift Management** show your personal daily attendance classifications, biometric timestamps, and published weekly shifts.
- **Submitting Explanations or Leave Requests:**
  - Open **7. Leave & Attendance Exceptions** or **9. Anomaly Detection** → **Explain** to explain a missing scan, identical timestamp, or biometric device issue. Track approval progress under your request list and **13. Notifications**.
