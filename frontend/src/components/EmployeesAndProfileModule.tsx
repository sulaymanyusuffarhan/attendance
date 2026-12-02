"use client";

import React, { useEffect, useState } from "react";
import {
  UserPlus,
  ArrowRightLeft,
  Download,
  Upload,
  Eye,
  History,
  Edit3,
  Trash2,
  Sparkles,
  CheckSquare,
} from "lucide-react";
import { apiDownloadFile, apiFetch, unwrapList } from "@/lib/api";
import { EmployeeRecord, UserProfile } from "@/lib/types";
import { TablePagination } from "@/components/TablePagination";
import {
  EmployeePerformanceProfileCard,
  ProfileRangeQuery,
} from "@/components/EmployeePerformanceProfileCard";

interface Props {
  user: UserProfile;
  focusedEmployeeId: number | null;
  onClearFocusedEmployee: () => void;
}

export function EmployeesAndProfileModule({
  user,
  focusedEmployeeId,
  onClearFocusedEmployee,
}: Props) {
  const canManageEmployees =
    user.permissions.includes("hr.manage_employees") ||
    user.permissions.includes("system.configure");
  const canTransferTeam =
    canManageEmployees || user.permissions.includes("org.manage_operational_subdivisions");

  const [employees, setEmployees] = useState<EmployeeRecord[]>([]);
  const [totalEmployees, setTotalEmployees] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [offices, setOffices] = useState<any[]>([]);
  const [units, setUnits] = useState<any[]>([]);
  const [schedules, setSchedules] = useState<any[]>([]);

  const [search, setSearch] = useState("");
  const [officeFilter, setOfficeFilter] = useState("");
  const [unitFilter, setUnitFilter] = useState("");

  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [bulkOffice, setBulkOffice] = useState("");
  const [bulkUnit, setBulkUnit] = useState("");
  const [bulkSchedule, setBulkSchedule] = useState("");
  const [excelOnlyMissing, setExcelOnlyMissing] = useState(true);

  const [profileData, setProfileData] = useState<any | null>(null);
  const [availablePeriods, setAvailablePeriods] = useState<any[]>([]);
  const [profileRange, setProfileRange] = useState<ProfileRangeQuery>({
    mode: "month",
    year: 2026,
    month: 11,
    startDate: "2026-11-01",
    endDate: "2026-11-30",
  });
  const [assignmentHistory, setAssignmentHistory] = useState<any[] | null>(null);

  const [showCreateModal, setShowCreateModal] = useState(false);
  const [provisionedCreds, setProvisionedCreds] = useState<any | null>(null);
  const [transferTarget, setTransferTarget] = useState<EmployeeRecord | null>(null);
  const [editTarget, setEditTarget] = useState<EmployeeRecord | null>(null);
  const [showPurgeSampleModal, setShowPurgeSampleModal] = useState(false);
  const [autoBackfillOnPurge, setAutoBackfillOnPurge] = useState(false);
  const [busyAction, setBusyAction] = useState(false);

  const [form, setForm] = useState({
    personnel_no: "",
    first_name: "",
    middle_name: "",
    surname: "",
    official_email: "",
    phone_number: "",
    office: "",
    primary_unit: "",
    job_title: "",
    default_schedule: "",
    assignment_effective_date: "2026-11-01",
  });

  const [editForm, setEditForm] = useState({
    first_name: "",
    middle_name: "",
    surname: "",
    official_email: "",
    phone_number: "",
    office: "",
    primary_unit: "",
    job_title: "",
    default_schedule: "",
    employment_status: "ACTIVE",
    sync_existing_attendance: true,
  });

  const [transferForm, setTransferForm] = useState({
    office: "",
    primary_unit: "",
    job_title: "",
    effective_from: "2026-11-16",
    change_reason: "Department / Team operational assignment",
  });

  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadReferenceLists() {
    try {
      const [offRes, unitRes, schedRes, periodRes] = await Promise.all([
        apiFetch("/api/core/offices/"),
        apiFetch("/api/organization/units/?page_size=250"),
        apiFetch("/api/schedules/templates/"),
        apiFetch("/api/biometrics/reports/periods/"),
      ]);
      setOffices(unwrapList(offRes));
      setUnits(unwrapList(unitRes));
      setSchedules(unwrapList(schedRes));
      if (periodRes?.periods) {
        setAvailablePeriods(periodRes.periods);
      }
      if (periodRes?.latest) {
        const y = periodRes.latest.year;
        const m = periodRes.latest.month;
        const lastDay = new Date(y, m, 0).getDate();
        const mm = String(m).padStart(2, "0");
        setProfileRange({
          mode: "month",
          year: y,
          month: m,
          startDate: `${y}-${mm}-01`,
          endDate: `${y}-${mm}-${String(lastDay).padStart(2, "0")}`,
        });
      }
    } catch {
      // Handled by loadDirectory if primary connection fails
    }
  }

  async function loadDirectory(targetPage = page, targetPageSize = pageSize) {
    try {
      const params = new URLSearchParams({
        page: String(targetPage),
        page_size: String(targetPageSize),
      });
      if (search.trim()) params.set("search", search.trim());
      if (officeFilter) params.set("office", officeFilter);
      if (unitFilter) params.set("unit_subtree", unitFilter);

      const empRes = await apiFetch(`/api/organization/employees/?${params.toString()}`);
      const list = unwrapList<EmployeeRecord>(empRes);
      setEmployees(list);
      setTotalEmployees(typeof empRes?.count === "number" ? empRes.count : list.length);
      setSelectedIds((prev) => prev.filter((id) => list.some((e) => e.id === id)));
    } catch (err: any) {
      setError(err?.message || "Failed to load employee directory.");
    }
  }

  useEffect(() => {
    loadReferenceLists();
  }, []);

  useEffect(() => {
    loadDirectory(page, pageSize);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, pageSize, search, officeFilter, unitFilter]);

  async function loadEmployeeProfile(empId: number, rq: ProfileRangeQuery = profileRange) {
    setError(null);
    try {
      const qs =
        rq.mode === "range" && rq.startDate && rq.endDate
          ? `start_date=${encodeURIComponent(rq.startDate)}&end_date=${encodeURIComponent(rq.endDate)}`
          : `year=${rq.year}&month=${rq.month}`;
      const data = await apiFetch(`/api/operations/employee-profile/${empId}/?${qs}`);
      setProfileData(data);
    } catch (err: any) {
      setError(err?.message || "Unable to open employee attendance profile.");
    }
  }

  useEffect(() => {
    if (focusedEmployeeId) {
      loadEmployeeProfile(focusedEmployeeId, profileRange);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusedEmployeeId]);

  function openEditModal(emp: EmployeeRecord) {
    setEditTarget(emp);
    setEditForm({
      first_name: emp.first_name || "",
      middle_name: emp.middle_name || "",
      surname: emp.surname || "",
      official_email: emp.official_email || "",
      phone_number: emp.phone_number || "",
      office: String(emp.office || ""),
      primary_unit: String(emp.primary_unit || ""),
      job_title: emp.job_title || "",
      default_schedule: emp.default_schedule ? String(emp.default_schedule) : "",
      employment_status: emp.employment_status || "ACTIVE",
      sync_existing_attendance: true,
    });
  }

  async function handleEditSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!editTarget) return;
    setError(null);
    setBusyAction(true);
    try {
      await apiFetch(`/api/organization/employees/${editTarget.id}/`, {
        method: "PATCH",
        body: JSON.stringify({
          first_name: editForm.first_name,
          middle_name: editForm.middle_name,
          surname: editForm.surname,
          official_email: editForm.official_email,
          phone_number: editForm.phone_number,
          office: Number(editForm.office),
          primary_unit: Number(editForm.primary_unit),
          job_title: editForm.job_title,
          default_schedule: editForm.default_schedule ? Number(editForm.default_schedule) : null,
          employment_status: editForm.employment_status,
          sync_existing_attendance: editForm.sync_existing_attendance,
        }),
      });
      const editedId = editTarget.id;
      setEditTarget(null);
      setMessage(
        `Updated ${editForm.first_name} ${editForm.surname}'s profile & office assignment${
          editForm.sync_existing_attendance ? " (synced across existing attendance records)" : ""
        }.`
      );
      await loadDirectory();
      if (profileData?.employee?.id === editedId) {
        await loadEmployeeProfile(editedId, profileRange);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to update employee profile.");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleDeleteEmployee(emp: EmployeeRecord) {
    if (
      !window.confirm(
        `Delete employee '${emp.full_name}' (Personnel No. ${emp.personnel_no})? Administrator login accounts are preserved safely.`
      )
    ) {
      return;
    }
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/api/organization/employees/${emp.id}/`, {
        method: "DELETE",
      });
      if (profileData?.employee?.id === emp.id) {
        setProfileData(null);
        onClearFocusedEmployee();
      }
      setMessage(
        `Deleted employee '${emp.full_name}' (${emp.personnel_no}). Re-importing a previous report will now automatically import any real staff member sharing ID ${emp.personnel_no}.`
      );
      await loadDirectory();
    } catch (err: any) {
      setError(err?.message || "Failed to delete employee.");
    }
  }

  async function handlePurgeSampleData() {
    setError(null);
    setMessage(null);
    setBusyAction(true);
    try {
      const res = await apiFetch("/api/organization/employees/purge-sample-data/", {
        method: "POST",
        body: JSON.stringify({ auto_backfill: autoBackfillOnPurge }),
      });
      setShowPurgeSampleModal(false);
      setProfileData(null);
      const backfilledCount = (res.backfilled_reports || []).reduce(
        (acc: number, r: any) => acc + (r.newly_created_count || 0),
        0
      );
      const pendingHint =
        !autoBackfillOnPurge && (res.unlinked_report_personnel || []).length > 0
          ? ` ${res.unlinked_report_personnel.length} Personnel ID(s) in your uploaded report(s) are now ready — re-upload your previous report (or click 'Import Missing Staff Only' under ZKTeco PDF Upload) to import ONLY those missing employees.`
          : backfilledCount > 0
          ? ` Automatically imported ${backfilledCount} real staff member(s) who previously collided with sample IDs.`
          : " You can now re-upload your previous report and ONLY missing employee IDs will be imported.";
      setMessage(
        `Removed ${res.deleted_count || 0} sample employee(s) and ${(res.deleted_sample_reports || []).length} sample demo report(s).${pendingHint}`
      );
      await loadReferenceLists();
      await loadDirectory(1, pageSize);
      setPage(1);
    } catch (err: any) {
      setError(err?.message || "Failed to remove sample data.");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleBulkUpdate() {
    if (selectedIds.length === 0) return;
    if (!bulkOffice && !bulkUnit && !bulkSchedule) {
      setError("Choose an Office, Organizational Unit, or Schedule to apply to the selected employees.");
      return;
    }
    setError(null);
    setBusyAction(true);
    try {
      const payload: any = {
        employee_ids: selectedIds,
        sync_existing_attendance: true,
      };
      if (bulkOffice) payload.office = Number(bulkOffice);
      if (bulkUnit) payload.primary_unit = Number(bulkUnit);
      if (bulkSchedule) payload.default_schedule = Number(bulkSchedule);

      const res = await apiFetch("/api/organization/employees/bulk-update/", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setMessage(
        `Updated ${res.updated_count || selectedIds.length} employee(s)${
          res.office ? ` → Office: ${res.office}` : ""
        }${res.primary_unit ? ` → Unit: ${res.primary_unit}` : ""}${
          res.default_schedule ? ` → Schedule: ${res.default_schedule}` : ""
        } (existing attendance records synced).`
      );
      setSelectedIds([]);
      setBulkOffice("");
      setBulkUnit("");
      setBulkSchedule("");
      await loadDirectory();
    } catch (err: any) {
      setError(err?.message || "Bulk update failed.");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleBulkDelete() {
    if (selectedIds.length === 0) return;
    if (
      !window.confirm(
        `Delete ${selectedIds.length} selected employee profile(s)? Administrator login accounts will be preserved.`
      )
    ) {
      return;
    }
    setError(null);
    setBusyAction(true);
    try {
      const res = await apiFetch("/api/organization/employees/bulk-delete/", {
        method: "POST",
        body: JSON.stringify({ employee_ids: selectedIds }),
      });
      setMessage(`Deleted ${res.deleted_count || 0} selected employee(s).`);
      setSelectedIds([]);
      await loadDirectory();
    } catch (err: any) {
      setError(err?.message || "Bulk delete failed.");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleCreateEmployee(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const created = await apiFetch("/api/organization/employees/", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          office: Number(form.office),
          primary_unit: Number(form.primary_unit),
          default_schedule: form.default_schedule ? Number(form.default_schedule) : null,
        }),
      });
      setShowCreateModal(false);
      setProvisionedCreds(created.provisioned_account);
      setForm({
        personnel_no: "",
        first_name: "",
        middle_name: "",
        surname: "",
        official_email: "",
        phone_number: "",
        office: "",
        primary_unit: "",
        job_title: "",
        default_schedule: "",
        assignment_effective_date: "2026-11-01",
      });
      await loadDirectory();
    } catch (err: any) {
      setError(err?.message || "Employee registration failed.");
    }
  }

  async function handleTransferSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!transferTarget) return;
    setError(null);
    try {
      await apiFetch(`/api/organization/employees/${transferTarget.id}/transfer/`, {
        method: "POST",
        body: JSON.stringify({
          office: Number(transferForm.office),
          primary_unit: Number(transferForm.primary_unit),
          job_title: transferForm.job_title,
          effective_from: transferForm.effective_from,
          change_reason: transferForm.change_reason,
        }),
      });
      setTransferTarget(null);
      setMessage("Employee transfer recorded with historical assignment preservation.");
      await loadDirectory();
    } catch (err: any) {
      setError(err?.message || "Employee transfer failed.");
    }
  }

  async function handleExcelUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      if (excelOnlyMissing) {
        fd.append("only_missing", "true");
      }
      if (officeFilter) {
        fd.append("default_office_id", officeFilter);
      }
      const res = await apiFetch("/api/organization/employees/import-excel/", {
        method: "POST",
        body: fd,
      });
      setMessage(
        `Imported list processed: ${res.imported_count || 0} missing employee profile(s) created, ${
          res.updated_count || 0
        } updated, ${res.skipped_existing_count || 0} existing profile(s) kept untouched.`
      );
      e.target.value = "";
      await loadDirectory();
    } catch (err: any) {
      setError(err?.message || "Excel import failed.");
    }
  }

  async function openHistory(emp: EmployeeRecord) {
    try {
      const hist = await apiFetch(`/api/organization/employees/${emp.id}/assignment-history/`);
      setAssignmentHistory(unwrapList(hist));
    } catch (err: any) {
      setError(err?.message || "Could not load assignment history.");
    }
  }

  const allOnPageSelected =
    employees.length > 0 && employees.every((emp) => selectedIds.includes(emp.id));

  function toggleSelectAllOnPage() {
    if (allOnPageSelected) {
      setSelectedIds((prev) => prev.filter((id) => !employees.some((e) => e.id === id)));
    } else {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...employees.map((e) => e.id)])));
    }
  }

  function toggleSelectRow(empId: number) {
    setSelectedIds((prev) =>
      prev.includes(empId) ? prev.filter((id) => id !== empId) : [...prev, empId]
    );
  }

  return (
    <div>
      <div className="notice-banner">
        <strong>Employee Registry, Office Editing (Mikocheni &amp; Tazara) &amp; Differential Re-Import:</strong>{" "}
        Uses ZKTeco <code>Personnel No.</code> as the primary deterministic identifier. Imported biometric rows default to{" "}
        <strong>Mikocheni</strong> when the PDF has no Office column — you can edit any employee&apos;s Office (or bulk-switch selected staff to{" "}
        <strong>Tazara</strong>) at any time, and safely remove seeded sample employees before re-importing a previous report so{" "}
        <strong>only missing IDs</strong> are imported.
      </div>

      {error && <div className="alert-error">{error}</div>}
      {message && <div className="alert-success">{message}</div>}

      {/* Employee Attendance Profile View (when selected) */}
      {profileData && (
        <EmployeePerformanceProfileCard
          profileData={profileData}
          availablePeriods={availablePeriods}
          rangeQuery={profileRange}
          onChangeRange={(nextRange) => {
            setProfileRange(nextRange);
            loadEmployeeProfile(profileData.employee.id, nextRange);
          }}
          onEditEmployee={
            canManageEmployees
              ? () => {
                  const found = employees.find((e) => e.id === profileData.employee.id);
                  if (found) {
                    openEditModal(found);
                  } else {
                    openEditModal(profileData.employee as EmployeeRecord);
                  }
                }
              : undefined
          }
          onClose={() => {
            setProfileData(null);
            onClearFocusedEmployee();
          }}
        />
      )}

      {/* Search, Filter & Actions Bar */}
      <div className="md-card" style={{ marginBottom: 18 }}>
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            gap: 12,
            marginBottom: 14,
          }}
        >
          <h3 className="md-card-title">Authorized Employee Directory ({totalEmployees})</h3>
          {canManageEmployees && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
              <button
                type="button"
                className="btn btn-outlined btn-sm"
                style={{ borderColor: "#dc2626", color: "#b91c1c" }}
                onClick={() => setShowPurgeSampleModal(true)}
              >
                <Sparkles size={14} /> Remove Sample / Demo Data
              </button>
              <button
                type="button"
                className="btn btn-outlined btn-sm"
                onClick={() =>
                  apiDownloadFile(
                    "/api/organization/employees/import-template/",
                    "tbc_employee_import_template.xlsx"
                  )
                }
              >
                <Download size={14} /> Excel Template
              </button>
              <label
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 5,
                  fontSize: 12,
                  color: "#334155",
                  cursor: "pointer",
                }}
                title="When checked, existing employees are never overwritten — only missing Personnel IDs are imported"
              >
                <input
                  type="checkbox"
                  checked={excelOnlyMissing}
                  onChange={(e) => setExcelOnlyMissing(e.target.checked)}
                />
                Import missing IDs only
              </label>
              <label className="btn btn-tonal btn-sm" style={{ cursor: "pointer" }}>
                <Upload size={14} /> Import Excel / CSV
                <input
                  type="file"
                  accept=".xlsx,.csv"
                  onChange={handleExcelUpload}
                  style={{ display: "none" }}
                />
              </label>
              <button className="btn btn-primary btn-sm" onClick={() => setShowCreateModal(true)}>
                <UserPlus size={14} /> Register Employee
              </button>
            </div>
          )}
        </div>

        <div className="form-grid">
          <div className="field">
            <label>Search Personnel No., Name or Title</label>
            <input
              type="text"
              placeholder="e.g. 000000015 or Salma..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <div className="field">
            <label>Filter by Office</label>
            <select
              value={officeFilter}
              onChange={(e) => {
                setOfficeFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Offices</option>
              {offices.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Filter by Organizational Subtree</label>
            <select
              value={unitFilter}
              onChange={(e) => {
                setUnitFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Authorized Units</option>
              {units.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Multi-Select Bulk Office / Department / Delete Action Bar */}
        {canManageEmployees && selectedIds.length > 0 && (
          <div
            style={{
              marginTop: 14,
              padding: "12px 14px",
              borderRadius: 10,
              background: "#eff6ff",
              border: "1px solid #bfdbfe",
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              gap: 10,
            }}
          >
            <span style={{ fontWeight: 700, fontSize: 13, color: "#1e40af", display: "flex", alignItems: "center", gap: 6 }}>
              <CheckSquare size={15} /> {selectedIds.length} selected:
            </span>
            <select
              value={bulkOffice}
              onChange={(e) => setBulkOffice(e.target.value)}
              style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid #93c5fd", fontSize: 12.5 }}
            >
              <option value="">Set Office (Mikocheni / Tazara)...</option>
              {offices.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
            <select
              value={bulkUnit}
              onChange={(e) => setBulkUnit(e.target.value)}
              style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid #93c5fd", fontSize: 12.5, maxWidth: 220 }}
            >
              <option value="">Set Unit / Department...</option>
              {units.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name}
                </option>
              ))}
            </select>
            <select
              value={bulkSchedule}
              onChange={(e) => setBulkSchedule(e.target.value)}
              style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid #93c5fd", fontSize: 12.5, maxWidth: 210 }}
            >
              <option value="">Set Work Schedule...</option>
              {schedules.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busyAction || (!bulkOffice && !bulkUnit && !bulkSchedule)}
              onClick={handleBulkUpdate}
            >
              Apply Bulk Update
            </button>
            <button
              type="button"
              className="btn btn-outlined btn-sm"
              style={{ borderColor: "#dc2626", color: "#b91c1c" }}
              disabled={busyAction}
              onClick={handleBulkDelete}
            >
              <Trash2 size={13} /> Delete Selected
            </button>
            <button
              type="button"
              className="btn btn-outlined btn-sm"
              onClick={() => setSelectedIds([])}
            >
              Clear Selection
            </button>
          </div>
        )}
      </div>

      {/* Employee Table */}
      <div className="md-card">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                {canManageEmployees && (
                  <th style={{ width: 34 }}>
                    <input
                      type="checkbox"
                      checked={allOnPageSelected}
                      onChange={toggleSelectAllOnPage}
                      aria-label="Select all employees on page"
                    />
                  </th>
                )}
                <th>Personnel No.</th>
                <th>Full Name &amp; Account</th>
                <th>Office</th>
                <th>Directorate / Section / Team</th>
                <th>Job Title</th>
                <th>Assigned Schedule</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {employees.map((emp) => (
                <tr key={emp.id}>
                  {canManageEmployees && (
                    <td>
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(emp.id)}
                        onChange={() => toggleSelectRow(emp.id)}
                        aria-label={`Select ${emp.full_name}`}
                      />
                    </td>
                  )}
                  <td>
                    <code>{emp.personnel_no}</code>
                  </td>
                  <td>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <strong>{emp.full_name}</strong>
                      {emp.is_sample_demo && (
                        <span
                          className="chip chip-warning"
                          title="Seeded demo/sample employee (@dev.tbc.local)"
                          style={{ fontSize: 10, padding: "1px 6px" }}
                        >
                          SAMPLE
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: 11.5, color: "#64748b" }}>@{emp.username}</div>
                  </td>
                  <td>
                    <span className="chip chip-neutral">{emp.office_name || emp.office_code}</span>
                  </td>
                  <td>
                    <div>{emp.primary_unit_name}</div>
                    {emp.directorate_name && emp.directorate_name !== emp.primary_unit_name && (
                      <div style={{ fontSize: 11, color: "#64748b" }}>{emp.directorate_name}</div>
                    )}
                  </td>
                  <td>{emp.job_title}</td>
                  <td>{emp.default_schedule_code || "--"}</td>
                  <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <button className="btn btn-tonal btn-sm" onClick={() => loadEmployeeProfile(emp.id)}>
                      <Eye size={12} /> Profile
                    </button>
                    {canManageEmployees && (
                      <button
                        className="btn btn-outlined btn-sm"
                        onClick={() => openEditModal(emp)}
                        title="Edit Office (Mikocheni / Tazara), Department, Name, or Schedule"
                      >
                        <Edit3 size={12} /> Edit
                      </button>
                    )}
                    <button className="btn btn-outlined btn-sm" onClick={() => openHistory(emp)}>
                      <History size={12} /> History
                    </button>
                    {canTransferTeam && (
                      <button
                        className="btn btn-outlined btn-sm"
                        onClick={() => {
                          setTransferTarget(emp);
                          setTransferForm({
                            office: String(emp.office),
                            primary_unit: String(emp.primary_unit),
                            job_title: emp.job_title,
                            effective_from: "2026-11-16",
                            change_reason: "Department / Team transfer",
                          });
                        }}
                      >
                        <ArrowRightLeft size={12} /> Transfer
                      </button>
                    )}
                    {canManageEmployees && (
                      <button
                        className="btn btn-outlined btn-sm"
                        style={{ color: "#b91c1c", borderColor: "#fecaca" }}
                        onClick={() => handleDeleteEmployee(emp)}
                        title="Delete employee profile"
                      >
                        <Trash2 size={12} />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <TablePagination
          totalCount={totalEmployees}
          page={page}
          pageSize={pageSize}
          onPageChange={setPage}
          onPageSizeChange={(nextSize) => {
            setPageSize(nextSize);
            setPage(1);
          }}
          itemLabel="employees"
        />
      </div>

      {/* Edit Employee (Office / Department / Details) Modal */}
      {editTarget && (
        <div className="modal-backdrop">
          <form className="modal-panel" onSubmit={handleEditSubmit} style={{ maxWidth: 620 }}>
            <h3 style={{ marginTop: 0 }}>
              Edit Employee Profile &amp; Office — {editTarget.full_name} ({editTarget.personnel_no})
            </h3>
            <p style={{ fontSize: 12.5, color: "#475569", marginTop: -4 }}>
              Correct the employee&apos;s Office (<strong>Mikocheni</strong> vs. <strong>Tazara</strong>), Department/Unit, Name, or Work Schedule.
            </p>
            <div className="form-grid" style={{ marginBottom: 14 }}>
              <div className="field">
                <label>Office Location (Mikocheni / Tazara) *</label>
                <select
                  value={editForm.office}
                  onChange={(e) => setEditForm({ ...editForm, office: e.target.value })}
                  required
                >
                  {offices.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name} ({o.code})
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Organizational Unit / Section / Team *</label>
                <select
                  value={editForm.primary_unit}
                  onChange={(e) => setEditForm({ ...editForm, primary_unit: e.target.value })}
                  required
                >
                  {units.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.code})
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>First Name *</label>
                <input
                  value={editForm.first_name}
                  onChange={(e) => setEditForm({ ...editForm, first_name: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Middle Name</label>
                <input
                  value={editForm.middle_name}
                  onChange={(e) => setEditForm({ ...editForm, middle_name: e.target.value })}
                />
              </div>
              <div className="field">
                <label>Surname *</label>
                <input
                  value={editForm.surname}
                  onChange={(e) => setEditForm({ ...editForm, surname: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Job Title *</label>
                <input
                  value={editForm.job_title}
                  onChange={(e) => setEditForm({ ...editForm, job_title: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Default Work Schedule</label>
                <select
                  value={editForm.default_schedule}
                  onChange={(e) => setEditForm({ ...editForm, default_schedule: e.target.value })}
                >
                  <option value="">Select Schedule...</option>
                  {schedules.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Employment Status</label>
                <select
                  value={editForm.employment_status}
                  onChange={(e) => setEditForm({ ...editForm, employment_status: e.target.value })}
                >
                  <option value="ACTIVE">ACTIVE</option>
                  <option value="ON_LEAVE">ON_LEAVE</option>
                  <option value="SUSPENDED">SUSPENDED</option>
                  <option value="INACTIVE">INACTIVE</option>
                </select>
              </div>
              <div className="field">
                <label>Official Email</label>
                <input
                  type="email"
                  value={editForm.official_email}
                  onChange={(e) => setEditForm({ ...editForm, official_email: e.target.value })}
                />
              </div>
              <div className="field">
                <label>Phone Number</label>
                <input
                  value={editForm.phone_number}
                  onChange={(e) => setEditForm({ ...editForm, phone_number: e.target.value })}
                />
              </div>
            </div>

            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                fontSize: 12.5,
                background: "#f8fafc",
                border: "1px solid #e2e8f0",
                padding: "10px 12px",
                borderRadius: 8,
                marginBottom: 16,
                cursor: "pointer",
              }}
            >
              <input
                type="checkbox"
                checked={editForm.sync_existing_attendance}
                onChange={(e) =>
                  setEditForm({ ...editForm, sync_existing_attendance: e.target.checked })
                }
              />
              <span>
                <strong>Also update Office &amp; Unit on existing imported attendance records</strong>{" "}
                (recommended when correcting initial biometric imports from Mikocheni to Tazara so dashboards update immediately)
              </span>
            </label>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button
                type="button"
                className="btn btn-outlined"
                onClick={() => setEditTarget(null)}
              >
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={busyAction}>
                {busyAction ? "Saving..." : "Save Profile Changes"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Purge Sample / Demo Data Modal */}
      {showPurgeSampleModal && (
        <div className="modal-backdrop">
          <div className="modal-panel" style={{ maxWidth: 560 }}>
            <h3 style={{ marginTop: 0, color: "#b91c1c" }}>
              Remove Seeded Sample / Demo Employees &amp; Sample Report
            </h3>
            <p style={{ fontSize: 13, color: "#334155", lineHeight: 1.55 }}>
              This safely deletes the seeded sample employee profiles (<code>000000001</code>–<code>000000015</code>{" "}
              with <code>@dev.tbc.local</code> emails) and the demo report{" "}
              <code>zkteco_filo_november_2026.pdf</code>, while{" "}
              <strong>keeping your administrator login account active</strong> and leaving all your real imported employees untouched.
            </p>
            <div
              style={{
                background: "#eff6ff",
                border: "1px solid #bfdbfe",
                borderRadius: 8,
                padding: "10px 12px",
                fontSize: 12.5,
                color: "#1e3a8a",
                marginBottom: 14,
              }}
            >
              <strong>What happens when you re-import your previous report?</strong> Because all your other real employees remain in the directory, re-uploading your previous PDF or Excel/CSV report will{" "}
              <strong>only import the missing employees whose IDs matched the deleted sample employees</strong> — with zero duplicates!
            </div>
            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                fontSize: 12.5,
                marginBottom: 16,
                cursor: "pointer",
              }}
            >
              <input
                type="checkbox"
                checked={autoBackfillOnPurge}
                onChange={(e) => setAutoBackfillOnPurge(e.target.checked)}
              />
              <span>
                Also immediately backfill those missing IDs from any real PDF report already uploaded
              </span>
            </label>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button
                type="button"
                className="btn btn-outlined"
                onClick={() => setShowPurgeSampleModal(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-primary"
                style={{ background: "#dc2626" }}
                disabled={busyAction}
                onClick={handlePurgeSampleData}
              >
                {busyAction ? "Removing Sample Data..." : "Confirm & Remove Sample Data"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Register Employee Modal */}
      {showCreateModal && (
        <div className="modal-backdrop">
          <form className="modal-panel" onSubmit={handleCreateEmployee}>
            <h3 style={{ marginTop: 0 }}>Register New TBC Employee &amp; Provision Account</h3>
            <div className="form-grid" style={{ marginBottom: 16 }}>
              <div className="field">
                <label>ZKTeco Personnel No. *</label>
                <input
                  value={form.personnel_no}
                  onChange={(e) => setForm({ ...form, personnel_no: e.target.value })}
                  placeholder="000000105"
                  required
                />
              </div>
              <div className="field">
                <label>First Name *</label>
                <input
                  value={form.first_name}
                  onChange={(e) => setForm({ ...form, first_name: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Middle Name</label>
                <input
                  value={form.middle_name}
                  onChange={(e) => setForm({ ...form, middle_name: e.target.value })}
                />
              </div>
              <div className="field">
                <label>Surname *</label>
                <input
                  value={form.surname}
                  onChange={(e) => setForm({ ...form, surname: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Official Email</label>
                <input
                  type="email"
                  value={form.official_email}
                  onChange={(e) => setForm({ ...form, official_email: e.target.value })}
                />
              </div>
              <div className="field">
                <label>Office Location *</label>
                <select
                  value={form.office}
                  onChange={(e) => setForm({ ...form, office: e.target.value })}
                  required
                >
                  <option value="">Select Office...</option>
                  {offices.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Organizational Unit / Section / Team *</label>
                <select
                  value={form.primary_unit}
                  onChange={(e) => setForm({ ...form, primary_unit: e.target.value })}
                  required
                >
                  <option value="">Select Unit...</option>
                  {units.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} ({u.code})
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Job Title *</label>
                <input
                  value={form.job_title}
                  onChange={(e) => setForm({ ...form, job_title: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Default Schedule</label>
                <select
                  value={form.default_schedule}
                  onChange={(e) => setForm({ ...form, default_schedule: e.target.value })}
                >
                  <option value="">Select Schedule...</option>
                  {schedules.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Effective Date *</label>
                <input
                  type="date"
                  value={form.assignment_effective_date}
                  onChange={(e) => setForm({ ...form, assignment_effective_date: e.target.value })}
                  required
                />
              </div>
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button
                type="button"
                className="btn btn-outlined"
                onClick={() => setShowCreateModal(false)}
              >
                Cancel
              </button>
              <button type="submit" className="btn btn-primary">
                Register &amp; Provision Account
              </button>
            </div>
          </form>
        </div>
      )}

      {/* One-Time Temporary Credentials Modal */}
      {provisionedCreds && (
        <div className="modal-backdrop">
          <div className="modal-panel" style={{ maxWidth: 460 }}>
            <h3 style={{ marginTop: 0, color: "#15803d" }}>Account Provisioned Securely</h3>
            <p style={{ fontSize: 13 }}>
              Communicate this unique one-time temporary password securely to the employee. It is hashed immediately and{" "}
              <strong>never displayed again</strong>.
            </p>
            <div
              style={{
                background: "#f8fafc",
                padding: 14,
                borderRadius: 10,
                border: "1px solid #cbd5e1",
                marginBottom: 16,
              }}
            >
              <div>
                Username: <code>{provisionedCreds.username}</code>
              </div>
              <div style={{ marginTop: 6 }}>
                One-Time Password: <code>{provisionedCreds.temporary_password}</code>
              </div>
              <div style={{ marginTop: 6, fontSize: 11.5, color: "#b45309" }}>
                Forced change required on first login.
              </div>
            </div>
            <button className="btn btn-primary" onClick={() => setProvisionedCreds(null)}>
              Done
            </button>
          </div>
        </div>
      )}

      {/* Transfer Modal */}
      {transferTarget && (
        <div className="modal-backdrop">
          <form className="modal-panel" onSubmit={handleTransferSubmit} style={{ maxWidth: 520 }}>
            <h3 style={{ marginTop: 0 }}>Transfer {transferTarget.full_name}</h3>
            <p style={{ fontSize: 12.5, color: "#475569" }}>
              Historical attendance and prior assignments remain linked to the previous unit/office up to the effective date.
            </p>
            <div className="form-grid" style={{ marginBottom: 14 }}>
              <div className="field">
                <label>Target Office</label>
                <select
                  value={transferForm.office}
                  onChange={(e) => setTransferForm({ ...transferForm, office: e.target.value })}
                  required
                >
                  {offices.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Target Unit / Section / Team</label>
                <select
                  value={transferForm.primary_unit}
                  onChange={(e) =>
                    setTransferForm({ ...transferForm, primary_unit: e.target.value })
                  }
                  required
                >
                  {units.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Updated Job Title</label>
                <input
                  value={transferForm.job_title}
                  onChange={(e) => setTransferForm({ ...transferForm, job_title: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Effective Date</label>
                <input
                  type="date"
                  value={transferForm.effective_from}
                  onChange={(e) =>
                    setTransferForm({ ...transferForm, effective_from: e.target.value })
                  }
                  required
                />
              </div>
            </div>
            <div className="field" style={{ marginBottom: 16 }}>
              <label>Transfer Reason</label>
              <input
                value={transferForm.change_reason}
                onChange={(e) =>
                  setTransferForm({ ...transferForm, change_reason: e.target.value })
                }
                required
              />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button
                type="button"
                className="btn btn-outlined"
                onClick={() => setTransferTarget(null)}
              >
                Cancel
              </button>
              <button type="submit" className="btn btn-primary">
                Confirm Transfer
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Assignment History Modal */}
      {assignmentHistory && (
        <div className="modal-backdrop">
          <div className="modal-panel">
            <h3 style={{ marginTop: 0 }}>Historical Organizational &amp; Office Assignments</h3>
            <div className="table-wrap" style={{ marginBottom: 16 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Effective From</th>
                    <th>Effective To</th>
                    <th>Office</th>
                    <th>Unit / Team</th>
                    <th>Title</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {assignmentHistory.map((h) => (
                    <tr key={h.id}>
                      <td>{h.effective_from}</td>
                      <td>{h.effective_to || "Present"}</td>
                      <td>{h.office_name}</td>
                      <td>{h.unit_name}</td>
                      <td>{h.job_title}</td>
                      <td>{h.change_reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button className="btn btn-outlined" onClick={() => setAssignmentHistory(null)}>
              Close
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
