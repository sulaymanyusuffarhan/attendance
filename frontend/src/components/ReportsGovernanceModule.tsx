"use client";

import React, { useEffect, useMemo, useState } from "react";
import { FileSpreadsheet, FileText, Download, KeyRound, Shield, Bell, Settings, Database } from "lucide-react";
import { apiDownloadFile, apiFetch, statusChipClass, unwrapList } from "@/lib/api";
import { UserProfile } from "@/lib/types";
import { TablePagination, useClientPagination } from "@/components/TablePagination";

interface Props {
  user: UserProfile;
  section: "reports" | "users" | "notifications" | "audit" | "settings";
  onNotificationsUpdated?: () => void;
}

export function ReportsGovernanceModule({ user, section, onNotificationsUpdated }: Props) {
  const [catalog, setCatalog] = useState<any[]>([]);
  const [reportCode, setReportCode] = useState("INSTITUTIONAL_MONTHLY");
  const [reportPeriodMode, setReportPeriodMode] = useState<"month" | "range">("month");
  const [year, setYear] = useState(2026);
  const [month, setMonth] = useState(11);
  const [startDate, setStartDate] = useState("2026-11-01");
  const [endDate, setEndDate] = useState("2026-11-30");
  const [unitId, setUnitId] = useState("");
  const [officeId, setOfficeId] = useState("");
  const [units, setUnits] = useState<any[]>([]);
  const [offices, setOffices] = useState<any[]>([]);
  const [reportPreview, setReportPreview] = useState<any | null>(null);

  const [usersList, setUsersList] = useState<any[]>([]);
  const [userSearch, setUserSearch] = useState("");
  const [rolesList, setRolesList] = useState<any[]>([]);
  const [resetResult, setResetResult] = useState<any | null>(null);
  const [roleAssignTarget, setRoleAssignTarget] = useState<any | null>(null);
  const [selectedRoleCode, setSelectedRoleCode] = useState("HR_OFFICER");
  const [selectedScopeUnit, setSelectedScopeUnit] = useState("");

  const [notifications, setNotifications] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [auditSearch, setAuditSearch] = useState("");
  const [settingsList, setSettingsList] = useState<any[]>([]);

  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    setMessage(null);
    if (section === "reports") {
      Promise.all([
        apiFetch("/api/analytics/reports/catalog/"),
        apiFetch("/api/organization/units/?page_size=250"),
        apiFetch("/api/core/offices/"),
        apiFetch("/api/biometrics/reports/periods/"),
      ])
        .then(([catRes, unitRes, offRes, periodRes]) => {
          setCatalog(catRes.reports || []);
          setUnits(unwrapList(unitRes));
          setOffices(unwrapList(offRes));
          if (periodRes?.latest) {
            const y = periodRes.latest.year;
            const m = periodRes.latest.month;
            const lastDay = new Date(y, m, 0).getDate();
            const mm = String(m).padStart(2, "0");
            setYear(y);
            setMonth(m);
            setStartDate(`${y}-${mm}-01`);
            setEndDate(`${y}-${mm}-${String(lastDay).padStart(2, "0")}`);
          }
        })
        .catch((e) => setError(e.message));
    } else if (section === "users") {
      Promise.all([
        apiFetch("/api/core/users/?page_size=2000"),
        apiFetch("/api/core/roles/"),
        apiFetch("/api/organization/units/?page_size=250"),
      ])
        .then(([uRes, rRes, unRes]) => {
          setUsersList(unwrapList(uRes));
          setRolesList(unwrapList(rRes));
          setUnits(unwrapList(unRes));
        })
        .catch((e) => setError(e.message));
    } else if (section === "notifications") {
      apiFetch("/api/core/notifications/?page_size=100")
        .then((res) => setNotifications(unwrapList(res)))
        .catch((e) => setError(e.message));
    } else if (section === "audit") {
      const q = auditSearch ? `?search=${encodeURIComponent(auditSearch)}&page_size=150` : "?page_size=150";
      apiFetch(`/api/core/audit-logs/${q}`)
        .then((res) => setAuditLogs(unwrapList(res)))
        .catch((e) => setError(e.message));
    } else if (section === "settings") {
      apiFetch("/api/core/settings/")
        .then((res) => setSettingsList(unwrapList(res)))
        .catch((e) => setError(e.message));
    }
  }, [section, auditSearch]);

  useEffect(() => {
    if (section === "reports") {
      const params = new URLSearchParams({
        report_code: reportCode,
        export_format: "json",
      });
      if (reportPeriodMode === "range" && startDate && endDate) {
        params.set("start_date", startDate);
        params.set("end_date", endDate);
      } else {
        params.set("year", String(year));
        params.set("month", String(month));
      }
      if (unitId) params.set("unit_id", unitId);
      if (officeId) params.set("office_id", officeId);
      apiFetch(`/api/analytics/reports/generate/?${params.toString()}`)
        .then(setReportPreview)
        .catch((e) => setError(e.message));
    }
  }, [section, reportCode, reportPeriodMode, year, month, startDate, endDate, unitId, officeId]);

  const filteredUsers = useMemo(() => {
    const q = userSearch.trim().toLowerCase();
    if (!q) return usersList;
    return usersList.filter(
      (u) =>
        String(u.username || "").toLowerCase().includes(q) ||
        String(u.full_name || "").toLowerCase().includes(q)
    );
  }, [usersList, userSearch]);

  const reportRowsPagination = useClientPagination<any[]>(reportPreview?.rows || [], 25);
  const usersPagination = useClientPagination<any>(filteredUsers, 25);
  const auditPagination = useClientPagination<any>(auditLogs, 25);

  function downloadReport(fmt: "pdf" | "xlsx" | "csv") {
    const params = new URLSearchParams({
      report_code: reportCode,
      export_format: fmt,
    });
    if (reportPeriodMode === "range" && startDate && endDate) {
      params.set("start_date", startDate);
      params.set("end_date", endDate);
    } else {
      params.set("year", String(year));
      params.set("month", String(month));
    }
    if (unitId) params.set("unit_id", unitId);
    if (officeId) params.set("office_id", officeId);
    const labelSlug =
      reportPeriodMode === "range" && startDate && endDate
        ? `${startDate}_to_${endDate}`
        : `${year}_${month}`;
    apiDownloadFile(
      `/api/analytics/reports/generate/?${params.toString()}`,
      `tbc_${reportCode.toLowerCase()}_${labelSlug}.${fmt}`
    );
  }

  if (section === "reports") {
    return (
      <div>
        <div className="notice-banner">
          <strong>Institutional Reporting &amp; Exports (Section 18 — All 17 Reports):</strong> Includes TBC institutional identity, period, organizational unit, generation timestamp, author, summary statistics, and classification methodology. Never presents raw biometric capture counts as attendance percentages.
        </div>

        {error && <div className="alert-error">{error}</div>}

        <div className="md-card" style={{ marginBottom: 20 }}>
          <div style={{ display: "flex", gap: 8, marginBottom: 12, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ fontSize: 12.5, fontWeight: 650, color: "#0b3d91" }}>Reporting Window:</span>
            <button
              type="button"
              className={`btn btn-sm ${reportPeriodMode === "month" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => setReportPeriodMode("month")}
            >
              Single Month
            </button>
            <button
              type="button"
              className={`btn btn-sm ${reportPeriodMode === "range" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => setReportPeriodMode("range")}
            >
              Custom Date Range
            </button>
          </div>
          <div className="form-grid" style={{ marginBottom: 14 }}>
            <div className="field">
              <label>Select Institutional Report (1 – 17)</label>
              <select value={reportCode} onChange={(e) => setReportCode(e.target.value)}>
                {catalog.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.number}. {c.title}
                  </option>
                ))}
              </select>
            </div>
            {reportPeriodMode === "month" ? (
              <>
                <div className="field">
                  <label>Year</label>
                  <select value={year} onChange={(e) => setYear(Number(e.target.value))}>
                    {Array.from({ length: 11 }, (_, idx) => 2030 - idx).map((yr) => (
                      <option key={yr} value={yr}>{yr}</option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label>Month</label>
                  <select value={month} onChange={(e) => setMonth(Number(e.target.value))}>
                    {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
                      <option key={m} value={m}>Month {m}</option>
                    ))}
                  </select>
                </div>
              </>
            ) : (
              <>
                <div className="field">
                  <label>From Date</label>
                  <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
                </div>
                <div className="field">
                  <label>To Date</label>
                  <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
                </div>
              </>
            )}
            <div className="field">
              <label>Office Filter</label>
              <select value={officeId} onChange={(e) => setOfficeId(e.target.value)}>
                <option value="">Mikocheni &amp; Tazara (Consolidated)</option>
                {offices.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
              </select>
            </div>
            <div className="field">
              <label>Organizational Unit Filter</label>
              <select value={unitId} onChange={(e) => setUnitId(e.target.value)}>
                <option value="">All Authorized Units</option>
                {units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
              </select>
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
            <button className="btn btn-primary btn-sm" onClick={() => downloadReport("pdf")}>
              <FileText size={14} /> Export Institutional PDF
            </button>
            <button className="btn btn-success btn-sm" onClick={() => downloadReport("xlsx")}>
              <FileSpreadsheet size={14} /> Export Excel (.xlsx)
            </button>
            <button className="btn btn-outlined btn-sm" onClick={() => downloadReport("csv")}>
              <Download size={14} /> Export CSV
            </button>
          </div>
        </div>

        {reportPreview && (
          <div className="md-card">
            <div className="md-card-header" style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <img
                src="/tbc-logo.png"
                alt="TBC Official Logo"
                style={{ width: 58, height: "auto", filter: "drop-shadow(0 3px 8px rgba(15, 23, 42, 0.18))" }}
              />
              <div>
                <div style={{ fontSize: 11, fontWeight: 700, color: "#0b3d91", letterSpacing: "0.04em" }}>
                  TANZANIA BROADCASTING CORPORATION (TBC)
                </div>
                <h3 className="md-card-title">{reportPreview.metadata.title}</h3>
                <p className="md-card-subtitle">
                  Period: {reportPreview.metadata.period_label} • Scope: {reportPreview.metadata.unit_label} • Office: {reportPreview.metadata.office_label}
                </p>
              </div>
            </div>

            <div className="kpi-grid">
              {Object.entries(reportPreview.summary || {}).map(([k, v]) => (
                <div key={k} className="kpi-card">
                  <div className="kpi-label">{k.replace(/_/g, " ").toUpperCase()}</div>
                  <div className="kpi-value" style={{ fontSize: 22 }}>{String(v)}</div>
                </div>
              ))}
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    {(reportPreview.columns || []).map((c: string) => (
                      <th key={c}>{c}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {reportRowsPagination.pagedItems.map((r: any[], idx: number) => (
                    <tr key={idx}>
                      {r.map((cell, cIdx) => (
                        <td key={cIdx}>{String(cell ?? "--")}</td>
                      ))}
                    </tr>
                  ))}
                  {(reportPreview.rows || []).length === 0 && (
                    <tr>
                      <td colSpan={reportPreview.columns?.length || 1} style={{ textAlign: "center", padding: 20 }}>
                        No records matched the selected report parameters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            <TablePagination
              totalCount={reportRowsPagination.totalCount}
              page={reportRowsPagination.page}
              pageSize={reportRowsPagination.pageSize}
              onPageChange={reportRowsPagination.setPage}
              onPageSizeChange={reportRowsPagination.setPageSize}
              itemLabel="rows"
            />
          </div>
        )}
      </div>
    );
  }

  if (section === "users") {
    return (
      <div>
        {error && <div className="alert-error">{error}</div>}
        {message && <div className="alert-success">{message}</div>}

        <div className="md-card">
          <div className="md-card-header" style={{ flexWrap: "wrap", gap: 12 }}>
            <h3 className="md-card-title" style={{ margin: 0, display: "flex", alignItems: "center", gap: 8 }}>
              <Shield size={18} color="#0b3d91" /> User Accounts, Multi-Role RBAC &amp; Session Security ({filteredUsers.length})
            </h3>
            <input
              type="text"
              placeholder="Search username or full name..."
              value={userSearch}
              onChange={(e) => {
                setUserSearch(e.target.value);
                usersPagination.setPage(1);
              }}
              style={{ minWidth: 240, padding: "6px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
            />
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Username</th>
                  <th>Full Name</th>
                  <th>Assigned Roles &amp; Scope</th>
                  <th>Status</th>
                  <th>Pwd Change Req</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {usersPagination.pagedItems.map((u) => (
                  <tr key={u.id}>
                    <td><code>{u.username}</code></td>
                    <td><strong>{u.full_name || "--"}</strong></td>
                    <td>
                      <div style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                        {(u.roles || []).map((r: any) => (
                          <span key={r.id} className="chip chip-info">
                            {r.role_code}{r.unit_name ? ` @ ${r.unit_name}` : ""}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td><span className={statusChipClass(u.is_active ? "ACTIVE" : "FAILED")}>{u.is_active ? "Active" : "Deactivated"}</span></td>
                    <td>{u.must_change_password ? <span className="chip chip-warning">Yes</span> : "No"}</td>
                    <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <button className="btn btn-tonal btn-sm" onClick={() => setRoleAssignTarget(u)}>
                        + Assign Role
                      </button>
                      <button
                        className="btn btn-outlined btn-sm"
                        onClick={async () => {
                          const res = await apiFetch(`/api/core/users/${u.id}/reset-password/`, { method: "POST" });
                          setResetResult(res);
                        }}
                      >
                        <KeyRound size={12} /> Reset Pwd
                      </button>
                      {u.id !== user.id && (
                        <button
                          className="btn btn-outlined btn-sm"
                          onClick={async () => {
                            await apiFetch(`/api/core/users/${u.id}/toggle-active/`, { method: "POST" });
                            const refreshed = await apiFetch("/api/core/users/?page_size=2000");
                            setUsersList(unwrapList(refreshed));
                          }}
                        >
                          {u.is_active ? "Deactivate" : "Activate"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <TablePagination
            totalCount={usersPagination.totalCount}
            page={usersPagination.page}
            pageSize={usersPagination.pageSize}
            onPageChange={usersPagination.setPage}
            onPageSizeChange={usersPagination.setPageSize}
            itemLabel="user accounts"
          />
        </div>

        {resetResult && (
          <div className="modal-backdrop">
            <div className="modal-panel" style={{ maxWidth: 460 }}>
              <h3 style={{ marginTop: 0 }}>One-Time Temporary Password Issued</h3>
              <p style={{ fontSize: 13 }}>{resetResult.notice}</p>
              <div style={{ background: "#f8fafc", padding: 14, borderRadius: 10, border: "1px solid #cbd5e1", marginBottom: 14 }}>
                <div>Account: <code>{resetResult.username}</code></div>
                <div style={{ marginTop: 6 }}>Temporary Password: <code>{resetResult.temporary_password}</code></div>
              </div>
              <button className="btn btn-primary" onClick={() => setResetResult(null)}>Close</button>
            </div>
          </div>
        )}

        {roleAssignTarget && (
          <div className="modal-backdrop">
            <form
              className="modal-panel"
              style={{ maxWidth: 480 }}
              onSubmit={async (e) => {
                e.preventDefault();
                try {
                  await apiFetch(`/api/core/users/${roleAssignTarget.id}/assign-role/`, {
                    method: "POST",
                    body: JSON.stringify({
                      role_code: selectedRoleCode,
                      organizational_unit: selectedScopeUnit ? Number(selectedScopeUnit) : null,
                    }),
                  });
                  setRoleAssignTarget(null);
                  setMessage("Role assignment granted.");
                  const refreshed = await apiFetch("/api/core/users/?page_size=200");
                  setUsersList(unwrapList(refreshed));
                } catch (err: any) {
                  setError(err?.message || "Failed to assign role.");
                }
              }}
            >
              <h3 style={{ marginTop: 0 }}>Assign Role to {roleAssignTarget.username}</h3>
              <div className="field" style={{ marginBottom: 12 }}>
                <label>Role</label>
                <select value={selectedRoleCode} onChange={(e) => setSelectedRoleCode(e.target.value)}>
                  {rolesList.map((r) => (
                    <option key={r.code} value={r.code}>
                      {r.name} {r.requires_org_scope ? "(Requires Unit Scope)" : ""}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field" style={{ marginBottom: 16 }}>
                <label>Organizational Unit Scope (Required for Director / Manager / Team Lead / Shift Coord)</label>
                <select value={selectedScopeUnit} onChange={(e) => setSelectedScopeUnit(e.target.value)}>
                  <option value="">Institution-Wide (No Unit Restriction)</option>
                  {units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                </select>
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                <button type="button" className="btn btn-outlined" onClick={() => setRoleAssignTarget(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Grant Role</button>
              </div>
            </form>
          </div>
        )}
      </div>
    );
  }

  if (section === "notifications") {
    return (
      <div className="md-card">
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Bell size={18} color="#0b3d91" /> In-Application Notifications
            </h3>
            <p className="md-card-subtitle">Alerts for published shifts, duty changes, anomaly explanations, and report processing</p>
          </div>
          <button
            className="btn btn-tonal btn-sm"
            onClick={async () => {
              await apiFetch("/api/core/notifications/mark-all-read/", { method: "POST" });
              const refreshed = await apiFetch("/api/core/notifications/?page_size=100");
              setNotifications(unwrapList(refreshed));
              onNotificationsUpdated?.();
            }}
          >
            Mark All Read
          </button>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Category</th>
                <th>Notification</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {notifications.map((n) => (
                <tr key={n.id} style={!n.is_read ? { background: "#eff6ff" } : undefined}>
                  <td>{n.created_at?.slice(0, 16).replace("T", " ")}</td>
                  <td><span className="chip chip-info">{n.category}</span></td>
                  <td>
                    <strong>{n.title}</strong>
                    <div style={{ fontSize: 12.5, color: "#475569" }}>{n.message}</div>
                  </td>
                  <td>{n.is_read ? "Read" : <span className="chip chip-warning">Unread</span>}</td>
                </tr>
              ))}
              {notifications.length === 0 && (
                <tr>
                  <td colSpan={4} style={{ textAlign: "center", padding: 20, color: "#64748b" }}>
                    No notifications yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  if (section === "audit") {
    return (
      <div className="md-card">
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title">Immutable Institutional Audit Trail</h3>
            <p className="md-card-subtitle">Append-only security &amp; operational event log across authentication, uploads, shifts, duties, and approvals</p>
          </div>
          <input
            type="text"
            placeholder="Search actor, module, or action..."
            value={auditSearch}
            onChange={(e) => setAuditSearch(e.target.value)}
            style={{ padding: "7px 12px", borderRadius: 8, border: "1px solid #cbd5e1", minWidth: 250 }}
          />
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Actor</th>
                <th>Module</th>
                <th>Action</th>
                <th>Target</th>
                <th>IP</th>
                <th>State Snapshot</th>
              </tr>
            </thead>
            <tbody>
                {auditPagination.pagedItems.map((log) => (
                <tr key={log.id}>
                  <td>{log.created_at?.slice(0, 19).replace("T", " ")}</td>
                  <td><code>{log.actor_username}</code></td>
                  <td><span className="chip chip-neutral">{log.module}</span></td>
                  <td><strong>{log.action}</strong></td>
                  <td>{log.target_type ? `${log.target_type}#${log.target_id}` : "--"}</td>
                  <td>{log.ip_address || "--"}</td>
                  <td style={{ fontSize: 11.5, maxWidth: 320 }}>
                    <code>{log.after_state ? JSON.stringify(log.after_state) : log.remarks || "--"}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <TablePagination
          totalCount={auditPagination.totalCount}
          page={auditPagination.page}
          pageSize={auditPagination.pageSize}
          onPageChange={auditPagination.setPage}
          onPageSizeChange={auditPagination.setPageSize}
          itemLabel="audit events"
        />
      </div>
    );
  }

  // System Configuration & Backup
  return (
    <div>
      {error && <div className="alert-error">{error}</div>}
      {message && <div className="alert-success">{message}</div>}

      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Settings size={18} color="#0b3d91" /> Institutional System Configuration &amp; Backup
            </h3>
            <p className="md-card-subtitle">Configurable arrival policies, anomaly thresholds, retention settings, and portable JSON metadata backup</p>
          </div>
          <button
            className="btn btn-primary btn-sm"
            onClick={async () => {
              const { access } = localStorage.getItem("tbc_aihrms_access")
                ? { access: localStorage.getItem("tbc_aihrms_access") }
                : { access: null };
              const res = await fetch("/api/core/settings/export-backup/", {
                method: "POST",
                headers: access ? { Authorization: `Bearer ${access}` } : {},
              });
              const blob = await res.blob();
              const url = window.URL.createObjectURL(blob);
              const a = document.createElement("a");
              a.href = url;
              a.download = "tbc_aihrms_backup.json";
              a.click();
              window.URL.revokeObjectURL(url);
            }}
          >
            <Database size={14} /> Export Configuration &amp; Operational Backup
          </button>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Setting Key</th>
                <th>Category</th>
                <th>Current Value</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {settingsList.map((s) => (
                <tr key={s.id}>
                  <td><code>{s.key}</code></td>
                  <td><span className="chip chip-neutral">{s.category}</span></td>
                  <td><strong>{JSON.stringify(s.value?.value ?? s.value)}</strong></td>
                  <td>{s.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
