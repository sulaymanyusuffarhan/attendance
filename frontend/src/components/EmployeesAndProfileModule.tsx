"use client";

import React, { useEffect, useState } from "react";
import { UserPlus, ArrowRightLeft, Download, Upload, Eye, History } from "lucide-react";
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
  const canManageEmployees = user.permissions.includes("hr.manage_employees");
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
      const res = await apiFetch("/api/organization/employees/import-excel/", {
        method: "POST",
        body: fd,
      });
      setMessage(
        `Imported list processed: ${res.imported_count || 0} new employee profile(s) created, ${res.updated_count || 0} existing profile(s) updated.`
      );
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

  return (
    <div>
      <div className="notice-banner">
        <strong>Employee Registry &amp; Attendance Profiles:</strong> Uses ZKTeco <code>Personnel No.</code> as the primary deterministic identifier (never matching by name alone). Every registered employee receives a unique normalized <code>firstname.lastname</code> account with a one-time temporary password.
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
          onClose={() => {
            setProfileData(null);
            onClearFocusedEmployee();
          }}
        />
      )}

      {/* Search, Filter & Actions Bar */}
      <div className="md-card" style={{ marginBottom: 18 }}>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", gap: 12, marginBottom: 14 }}>
          <h3 className="md-card-title">Authorized Employee Directory ({totalEmployees})</h3>
          {canManageEmployees && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <button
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
              <label className="btn btn-tonal btn-sm" style={{ cursor: "pointer" }}>
                <Upload size={14} /> Import Excel / CSV
                <input type="file" accept=".xlsx,.csv" onChange={handleExcelUpload} style={{ display: "none" }} />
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
                <option key={o.id} value={o.id}>{o.name}</option>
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
                <option key={u.id} value={u.id}>{u.name}</option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* Employee Table */}
      <div className="md-card">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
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
                  <td><code>{emp.personnel_no}</code></td>
                  <td>
                    <strong>{emp.full_name}</strong>
                    <div style={{ fontSize: 11.5, color: "#64748b" }}>@{emp.username}</div>
                  </td>
                  <td><span className="chip chip-neutral">{emp.office_code}</span></td>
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

      {/* Register Employee Modal */}
      {showCreateModal && (
        <div className="modal-backdrop">
          <form className="modal-panel" onSubmit={handleCreateEmployee}>
            <h3 style={{ marginTop: 0 }}>Register New TBC Employee &amp; Provision Account</h3>
            <div className="form-grid" style={{ marginBottom: 16 }}>
              <div className="field">
                <label>ZKTeco Personnel No. *</label>
                <input value={form.personnel_no} onChange={(e) => setForm({ ...form, personnel_no: e.target.value })} placeholder="000000105" required />
              </div>
              <div className="field">
                <label>First Name *</label>
                <input value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} required />
              </div>
              <div className="field">
                <label>Middle Name</label>
                <input value={form.middle_name} onChange={(e) => setForm({ ...form, middle_name: e.target.value })} />
              </div>
              <div className="field">
                <label>Surname *</label>
                <input value={form.surname} onChange={(e) => setForm({ ...form, surname: e.target.value })} required />
              </div>
              <div className="field">
                <label>Official Email</label>
                <input type="email" value={form.official_email} onChange={(e) => setForm({ ...form, official_email: e.target.value })} />
              </div>
              <div className="field">
                <label>Office Location *</label>
                <select value={form.office} onChange={(e) => setForm({ ...form, office: e.target.value })} required>
                  <option value="">Select Office...</option>
                  {offices.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select>
              </div>
              <div className="field">
                <label>Organizational Unit / Section / Team *</label>
                <select value={form.primary_unit} onChange={(e) => setForm({ ...form, primary_unit: e.target.value })} required>
                  <option value="">Select Unit...</option>
                  {units.map((u) => <option key={u.id} value={u.id}>{u.name} ({u.code})</option>)}
                </select>
              </div>
              <div className="field">
                <label>Job Title *</label>
                <input value={form.job_title} onChange={(e) => setForm({ ...form, job_title: e.target.value })} required />
              </div>
              <div className="field">
                <label>Default Schedule</label>
                <select value={form.default_schedule} onChange={(e) => setForm({ ...form, default_schedule: e.target.value })}>
                  <option value="">Select Schedule...</option>
                  {schedules.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </div>
              <div className="field">
                <label>Effective Date *</label>
                <input type="date" value={form.assignment_effective_date} onChange={(e) => setForm({ ...form, assignment_effective_date: e.target.value })} required />
              </div>
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn btn-outlined" onClick={() => setShowCreateModal(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Register &amp; Provision Account</button>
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
              Communicate this unique one-time temporary password securely to the employee. It is hashed immediately and <strong>never displayed again</strong>.
            </p>
            <div style={{ background: "#f8fafc", padding: 14, borderRadius: 10, border: "1px solid #cbd5e1", marginBottom: 16 }}>
              <div>Username: <code>{provisionedCreds.username}</code></div>
              <div style={{ marginTop: 6 }}>One-Time Password: <code>{provisionedCreds.temporary_password}</code></div>
              <div style={{ marginTop: 6, fontSize: 11.5, color: "#b45309" }}>Forced change required on first login.</div>
            </div>
            <button className="btn btn-primary" onClick={() => setProvisionedCreds(null)}>Done</button>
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
                <select value={transferForm.office} onChange={(e) => setTransferForm({ ...transferForm, office: e.target.value })} required>
                  {offices.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select>
              </div>
              <div className="field">
                <label>Target Unit / Section / Team</label>
                <select value={transferForm.primary_unit} onChange={(e) => setTransferForm({ ...transferForm, primary_unit: e.target.value })} required>
                  {units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                </select>
              </div>
              <div className="field">
                <label>Updated Job Title</label>
                <input value={transferForm.job_title} onChange={(e) => setTransferForm({ ...transferForm, job_title: e.target.value })} required />
              </div>
              <div className="field">
                <label>Effective Date</label>
                <input type="date" value={transferForm.effective_from} onChange={(e) => setTransferForm({ ...transferForm, effective_from: e.target.value })} required />
              </div>
            </div>
            <div className="field" style={{ marginBottom: 16 }}>
              <label>Transfer Reason</label>
              <input value={transferForm.change_reason} onChange={(e) => setTransferForm({ ...transferForm, change_reason: e.target.value })} required />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn btn-outlined" onClick={() => setTransferTarget(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Confirm Transfer</button>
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
            <button className="btn btn-outlined" onClick={() => setAssignmentHistory(null)}>Close</button>
          </div>
        </div>
      )}
    </div>
  );
}
