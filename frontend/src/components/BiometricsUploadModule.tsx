"use client";

import React, { useEffect, useState } from "react";
import {
  Upload,
  RefreshCw,
  CheckCircle2,
  FileText,
  Download,
  Link2,
  Users,
  LayoutDashboard,
  UserPlus,
  Trash2,
} from "lucide-react";
import { apiDownloadFile, apiFetch, statusChipClass, unwrapList } from "@/lib/api";
import { NavSectionId, UserProfile } from "@/lib/types";

interface Props {
  user: UserProfile;
  onNavigateSection?: (section: NavSectionId) => void;
}

export function BiometricsUploadModule({ user, onNavigateSection }: Props) {
  const canUpload =
    user.permissions.includes("biometrics.upload_report") ||
    user.permissions.includes("org.manage_official_structure") ||
    user.permissions.includes("system.configure");
  const canManageImports =
    user.permissions.includes("biometrics.manage_imports") ||
    user.permissions.includes("biometrics.upload_report") ||
    user.permissions.includes("org.manage_official_structure") ||
    user.permissions.includes("hr.review_attendance") ||
    user.permissions.includes("system.configure");
  const canConfirmAlias =
    user.permissions.includes("org.manage_official_structure") ||
    user.permissions.includes("hr.manage_employees") ||
    user.permissions.includes("system.configure");

  const [reports, setReports] = useState<any[]>([]);
  const [aliases, setAliases] = useState<any[]>([]);
  const [units, setUnits] = useState<any[]>([]);
  const [offices, setOffices] = useState<any[]>([]);
  const [selectedReport, setSelectedReport] = useState<any | null>(null);
  const [extractedRows, setExtractedRows] = useState<any[]>([]);
  const [totalExtractedCount, setTotalExtractedCount] = useState<number>(0);
  const [rowPage, setRowPage] = useState<number>(1);
  const [rowSearch, setRowSearch] = useState<string>("");

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [defaultOfficeId, setDefaultOfficeId] = useState<string>("");
  const [uploading, setUploading] = useState(false);
  const [reprocessingId, setReprocessingId] = useState<number | null>(null);
  const [backfillingId, setBackfillingId] = useState<number | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [newAliasLabel, setNewAliasLabel] = useState("");
  const [newAliasUnit, setNewAliasUnit] = useState("");
  const [newAliasOffice, setNewAliasOffice] = useState("");

  async function loadAll() {
    setError(null);
    try {
      const [repRes, aliasRes, unitRes, offRes] = await Promise.all([
        apiFetch("/api/biometrics/reports/"),
        apiFetch("/api/organization/department-aliases/?page_size=200"),
        apiFetch("/api/organization/units/?page_size=200"),
        apiFetch("/api/core/offices/"),
      ]);
      const repList = unwrapList(repRes);
      const offList = unwrapList(offRes);
      setReports(repList);
      setAliases(unwrapList(aliasRes));
      setUnits(unwrapList(unitRes));
      setOffices(offList);
      if (repList.length > 0 && !selectedReport) {
        inspectReport(repList[0]);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to load biometric reports.");
    }
  }

  async function inspectReport(rep: any, page = 1, searchVal = rowSearch) {
    setSelectedReport(rep);
    setRowPage(page);
    try {
      const params = new URLSearchParams({
        report: String(rep.id),
        page: String(page),
        page_size: "100",
      });
      if (searchVal.trim()) {
        params.set("search", searchVal.trim());
      }
      const rows = await apiFetch(`/api/biometrics/extracted-records/?${params.toString()}`);
      setExtractedRows(unwrapList(rows));
      setTotalExtractedCount(typeof rows?.count === "number" ? rows.count : unwrapList(rows).length);
    } catch {
      setExtractedRows([]);
      setTotalExtractedCount(0);
    }
  }

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function waitForReportCompletion(initial: any): Promise<any> {
    let current = initial;
    for (let attempt = 0; attempt < 60; attempt += 1) {
      if (current.status !== "QUEUED" && current.status !== "PROCESSING") {
        return current;
      }
      await new Promise((r) => setTimeout(r, 1000));
      try {
        current = await apiFetch(`/api/biometrics/reports/${initial.id}/`);
      } catch {
        break;
      }
    }
    return current;
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedFile) return;
    setUploading(true);
    setError(null);
    setMessage(null);
    try {
      const fd = new FormData();
      fd.append("file", selectedFile);
      if (defaultOfficeId) {
        fd.append("default_office_id", defaultOfficeId);
      }
      const created = await apiFetch("/api/biometrics/reports/upload/", {
        method: "POST",
        body: fd,
      });

      if (created.backfill_result) {
        const bf = created.backfill_result;
        await loadAll();
        await inspectReport(created);
        setMessage(
          `Differential Re-Import Complete for '${created.original_filename}': Imported ONLY ${
            bf.newly_created_count ?? 0
          } missing employee profile(s)${
            bf.newly_created_personnel?.length
              ? ` (${bf.newly_created_personnel.join(", ")})`
              : ""
          } and relinked ${bf.relinked_rows ?? 0} row(s) — all already-imported employees were kept untouched.`
        );
        setSelectedFile(null);
        return;
      }

      const completed = await waitForReportCompletion(created);
      await loadAll();
      await inspectReport(completed);
      if (completed.status === "FAILED") {
        setError(
          completed.summary?.error ||
            `Processing failed for '${completed.original_filename}'. Inspect diagnostic details below.`
        );
      } else {
        setMessage(
          `Uploaded & processed '${completed.original_filename}': ${
            completed.summary?.rows_extracted ?? 0
          } rows extracted, ${completed.summary?.matched_employees ?? 0} staff matched (${
            completed.summary?.auto_created_employees ?? 0
          } new employee profiles auto-created).`
        );
        setSelectedFile(null);
      }
    } catch (err: any) {
      setError(err?.message || "Upload failed.");
    } finally {
      setUploading(false);
    }
  }

  async function handleBackfillMissing(reportId: number) {
    setError(null);
    setMessage(null);
    setBackfillingId(reportId);
    try {
      const updated = await apiFetch(`/api/biometrics/reports/${reportId}/backfill-missing/`, {
        method: "POST",
        body: JSON.stringify(defaultOfficeId ? { default_office_id: Number(defaultOfficeId) } : {}),
      });
      const bf = updated.backfill_result || {};
      await loadAll();
      await inspectReport(updated, 1, rowSearch);
      setMessage(
        bf.newly_created_count > 0 || bf.relinked_rows > 0
          ? `Imported ONLY ${bf.newly_created_count} missing employee profile(s)${
              bf.newly_created_personnel?.length
                ? ` (${bf.newly_created_personnel.join(", ")})`
                : ""
            } and relinked ${bf.relinked_rows} attendance row(s) without duplicating or altering existing employees.`
          : "All Personnel IDs in this report already have active employee profiles — nothing was missing."
      );
    } catch (err: any) {
      setError(err?.message || "Failed to backfill missing staff.");
    } finally {
      setBackfillingId(null);
    }
  }

  async function handleDeleteReport(rep: any) {
    if (
      !window.confirm(
        `Delete uploaded report '${rep.original_filename}' and its extracted biometric rows? Employee profiles remain in Employee Management unless deleted there.`
      )
    ) {
      return;
    }
    setError(null);
    setMessage(null);
    try {
      await apiFetch(`/api/biometrics/reports/${rep.id}/`, { method: "DELETE" });
      if (selectedReport?.id === rep.id) {
        setSelectedReport(null);
        setExtractedRows([]);
      }
      setMessage(`Deleted report '${rep.original_filename}'.`);
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Could not delete report.");
    }
  }

  async function handleReprocess(reportId: number) {
    setError(null);
    setMessage(null);
    setReprocessingId(reportId);
    try {
      const updated = await apiFetch(`/api/biometrics/reports/${reportId}/reprocess/`, {
        method: "POST",
      });
      const completed = await waitForReportCompletion(updated);
      await loadAll();
      await inspectReport(completed, 1, rowSearch);
      if (completed.status === "FAILED") {
        setError(
          completed.summary?.error ||
            `Reprocessing failed for '${completed.original_filename}'.`
        );
      } else {
        setMessage(
          `Reprocessed '${completed.original_filename}': ${
            completed.summary?.rows_extracted ?? 0
          } rows extracted, ${completed.summary?.matched_employees ?? 0} staff matched (${
            completed.summary?.auto_created_employees ?? 0
          } new employee profiles auto-created).`
        );
      }
    } catch (err: any) {
      setError(err?.message || "Reprocessing failed.");
    } finally {
      setReprocessingId(null);
    }
  }

  async function handleApproveForHR(reportId: number) {
    setError(null);
    try {
      const updated = await apiFetch(`/api/biometrics/reports/${reportId}/approve-for-hr/`, {
        method: "POST",
      });
      setMessage(`Report '${updated.original_filename}' marked APPROVED_FOR_HR.`);
      await loadAll();
      setSelectedReport(updated);
    } catch (err: any) {
      setError(err?.message || "Approval failed.");
    }
  }

  async function handleCreateAlias(e: React.FormEvent) {
    e.preventDefault();
    if (!newAliasLabel.trim() || !newAliasUnit) return;
    try {
      await apiFetch("/api/organization/department-aliases/", {
        method: "POST",
        body: JSON.stringify({
          source_label: newAliasLabel.trim().toUpperCase(),
          organizational_unit: Number(newAliasUnit),
          default_office: newAliasOffice ? Number(newAliasOffice) : null,
          status: canConfirmAlias ? "CONFIRMED" : "PROPOSED",
        }),
      });
      setNewAliasLabel("");
      setNewAliasUnit("");
      setNewAliasOffice("");
      setMessage("ZKTeco department mapping saved.");
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Could not save department alias.");
    }
  }

  async function handleUpdateAlias(
    alias: any,
    unitId: string,
    officeId: string,
    newStatus: string
  ) {
    try {
      await apiFetch(`/api/organization/department-aliases/${alias.id}/`, {
        method: "PATCH",
        body: JSON.stringify({
          organizational_unit: unitId ? Number(unitId) : null,
          default_office: officeId ? Number(officeId) : null,
          status: newStatus,
        }),
      });
      setMessage(
        `Updated mapping for '${alias.source_label}' (existing staff & attendance records in that department synced).`
      );
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Failed to update mapping.");
    }
  }

  return (
    <div>
      <div className="notice-banner">
        <strong>100% Standalone / Offline ZKTeco PDF Ingestion &amp; Differential Re-Import:</strong>{" "}
        Upload exported <code>First In Last Out</code> PDFs from <code>ZKTime Web 2.0.4.14958</code>. Because ZKTeco PDFs do not include an Office column, you can choose the{" "}
        <strong>Default Office (Mikocheni or Tazara)</strong> below or set Office per ZKTeco department / per employee. If you deleted sample employees and re-upload a previous report,{" "}
        <strong>only the missing employee IDs are imported</strong> without duplicating or overwriting existing staff.
      </div>

      {error && <div className="alert-error">{error}</div>}
      {message && <div className="alert-success">{message}</div>}

      {/* Upload Card */}
      {canUpload && (
        <div className="md-card" style={{ marginBottom: 20 }}>
          <div className="md-card-header">
            <div>
              <h3 className="md-card-title">Upload Monthly ZKTeco First-In-Last-Out PDF</h3>
              <p className="md-card-subtitle">
                Supports digital tabular PDFs, Tesseract OCR fallback, and automatic differential backfill when re-uploading after removing sample employees
              </p>
            </div>
            <button
              type="button"
              className="btn btn-outlined btn-sm"
              onClick={() =>
                apiDownloadFile(
                  "/api/biometrics/reports/sample-pdf/?start_date=2026-11-16&end_date=2026-11-27",
                  "zkteco_sample_2026-11-16_2026-11-27.pdf"
                )
              }
            >
              <Download size={14} /> Download Sample ZKTeco PDF (Nov 16–27)
            </button>
          </div>

          <form
            onSubmit={handleUpload}
            style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" }}
          >
            <input
              type="file"
              accept=".pdf,application/pdf"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              style={{
                padding: "8px",
                border: "1px dashed #94a3b8",
                borderRadius: 8,
                flex: 1,
                minWidth: 250,
              }}
            />
            <select
              value={defaultOfficeId}
              onChange={(e) => setDefaultOfficeId(e.target.value)}
              style={{
                padding: "9px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                minWidth: 230,
              }}
              title="Default office assigned to newly discovered staff when ZKTeco PDF has no Office column"
            >
              <option value="">Default Office: Mikocheni (Auto)</option>
              {offices.map((o) => (
                <option key={o.id} value={o.id}>
                  Default Office: {o.name}
                </option>
              ))}
            </select>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={!selectedFile || uploading}
            >
              <Upload size={15} />
              {uploading ? "Validating & Processing..." : "Upload & Process Report"}
            </button>
          </form>
        </div>
      )}

      {/* Uploaded Reports History */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title">Uploaded Reports &amp; Processing Status</h3>
            <p className="md-card-subtitle">
              Inspect extraction logs, backfill missing IDs after removing sample staff, full-reprocess, or approve for HR
            </p>
          </div>
          <button className="btn btn-outlined btn-sm" onClick={loadAll}>
            <RefreshCw size={13} /> Refresh
          </button>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Filename</th>
                <th>Period</th>
                <th>Status</th>
                <th>Rows Extracted</th>
                <th>Matched Staff</th>
                <th>Auto-Created Profiles</th>
                <th>Unmapped Dept Labels</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {reports.map((r) => (
                <tr
                  key={r.id}
                  style={selectedReport?.id === r.id ? { background: "#eff6ff" } : undefined}
                >
                  <td>
                    <strong>{r.original_filename}</strong>
                    <div style={{ fontSize: 11.5, color: "#64748b" }}>
                      By {r.uploaded_by_username || "system"}
                    </div>
                  </td>
                  <td>
                    {r.reporting_period_start || "--"} → {r.reporting_period_end || "--"}
                  </td>
                  <td>
                    <span className={statusChipClass(r.status)}>{r.status}</span>
                  </td>
                  <td>{r.summary?.rows_extracted ?? 0}</td>
                  <td>{r.summary?.matched_employees ?? 0}</td>
                  <td>
                    <span className="chip chip-info">
                      +{r.summary?.auto_created_employees ?? 0} profiles
                    </span>
                  </td>
                  <td>{r.summary?.unmapped_departments?.length || 0} dept</td>
                  <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <button
                      className="btn btn-outlined btn-sm"
                      onClick={() => inspectReport(r, 1, rowSearch)}
                    >
                      <FileText size={12} /> Inspect
                    </button>
                    {canManageImports && r.status !== "FAILED" && (
                      <button
                        className="btn btn-tonal btn-sm"
                        disabled={backfillingId === r.id}
                        onClick={() => handleBackfillMissing(r.id)}
                        title="Import ONLY missing employee IDs (e.g. after deleting sample staff) without touching existing employees"
                      >
                        <UserPlus size={12} />
                        {backfillingId === r.id ? "Importing..." : "Import Missing Only"}
                      </button>
                    )}
                    {canManageImports && (
                      <button
                        className="btn btn-outlined btn-sm"
                        disabled={reprocessingId === r.id}
                        onClick={() => handleReprocess(r.id)}
                      >
                        <RefreshCw size={12} />
                        {reprocessingId === r.id ? "Reprocessing..." : "Reprocess"}
                      </button>
                    )}
                    {r.status !== "APPROVED_FOR_HR" && r.status !== "FAILED" && (
                      <button
                        className="btn btn-success btn-sm"
                        onClick={() => handleApproveForHR(r.id)}
                      >
                        <CheckCircle2 size={12} /> Approve for HR
                      </button>
                    )}
                    {canConfirmAlias && (
                      <button
                        className="btn btn-outlined btn-sm"
                        style={{ color: "#b91c1c", borderColor: "#fecaca" }}
                        onClick={() => handleDeleteReport(r)}
                        title="Delete uploaded report"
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
      </div>

      {/* Selected Report Raw Extracted Rows Inspector */}
      {selectedReport && (
        <div className="md-card" style={{ marginBottom: 20 }}>
          <div className="md-card-header" style={{ flexWrap: "wrap", gap: 12 }}>
            <div>
              <h3 className="md-card-title">
                Extracted Raw Biometric Rows — {selectedReport.original_filename} ({totalExtractedCount} rows)
              </h3>
              <p className="md-card-subtitle">
                Period:{" "}
                <strong>
                  {selectedReport.reporting_period_start || "--"} →{" "}
                  {selectedReport.reporting_period_end || "--"}
                </strong>{" "}
                • Extraction: <code>{selectedReport.summary?.extraction_method || "AUTO"}</code> • New staff profiles are automatically created and added to Employee Management
              </p>
            </div>
            {onNavigateSection && (
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-tonal btn-sm"
                  onClick={() => onNavigateSection("employees")}
                >
                  <Users size={13} /> View in Employee Directory
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onNavigateSection("dashboard")}
                >
                  <LayoutDashboard size={13} /> Open Attendance Dashboard
                </button>
              </div>
            )}
          </div>

          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 10,
              marginBottom: 12,
            }}
          >
            <input
              type="text"
              placeholder="Search extracted rows by Personnel No., Name, or ZKTeco Department..."
              value={rowSearch}
              onChange={(e) => {
                const v = e.target.value;
                setRowSearch(v);
                inspectReport(selectedReport, 1, v);
              }}
              style={{
                padding: "7px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                minWidth: 320,
                flex: 1,
              }}
            />
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                fontSize: 12.5,
                color: "#475569",
              }}
            >
              <span>
                Page {rowPage} of {Math.max(1, Math.ceil(totalExtractedCount / 100))}
              </span>
              <button
                type="button"
                className="btn btn-outlined btn-sm"
                disabled={rowPage <= 1}
                onClick={() => inspectReport(selectedReport, rowPage - 1, rowSearch)}
              >
                Prev
              </button>
              <button
                type="button"
                className="btn btn-outlined btn-sm"
                disabled={rowPage * 100 >= totalExtractedCount}
                onClick={() => inspectReport(selectedReport, rowPage + 1, rowSearch)}
              >
                Next
              </button>
            </div>
          </div>

          {selectedReport.status === "FAILED" && selectedReport.summary?.error && (
            <div className="alert-error" style={{ marginBottom: 12 }}>
              <strong>Extraction Diagnostic:</strong> {selectedReport.summary.error}
            </div>
          )}
          <div className="table-wrap" style={{ maxHeight: 340, overflowY: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>ZKTeco Dept</th>
                  <th>Personnel No.</th>
                  <th>Raw First Name</th>
                  <th>First Check In</th>
                  <th>Last Check Out</th>
                  <th>Matched Employee</th>
                  <th>Resolved Office</th>
                </tr>
              </thead>
              <tbody>
                {extractedRows.map((row) => (
                  <tr key={row.id}>
                    <td>{row.attendance_date}</td>
                    <td>
                      <code>{row.source_department || "--"}</code>
                    </td>
                    <td>
                      <code>{row.personnel_no}</code>
                    </td>
                    <td>{row.source_first_name}</td>
                    <td>{row.first_check_in ? row.first_check_in.slice(0, 5) : "--"}</td>
                    <td>{row.last_check_out ? row.last_check_out.slice(0, 5) : "--"}</td>
                    <td>
                      {row.employee_name ? (
                        <strong>{row.employee_name}</strong>
                      ) : (
                        <span className="chip chip-danger">Unmapped Personnel</span>
                      )}
                    </td>
                    <td>
                      {row.office_ambiguous ? (
                        <span className="chip chip-warning">Ambiguous — Verify</span>
                      ) : (
                        row.office_name || "--"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* ZKTeco Department Name & Default Office Reconciliation Module */}
      <div className="md-card">
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Link2 size={18} color="#0b3d91" /> ZKTeco Department &amp; Office Reconciliation
            </h3>
            <p className="md-card-subtitle">
              Map ZKTeco source departments (e.g. COMMERCIAL RADIO, LIBRARY, NEWS &amp; C. AFFAIRS) to official TBC units and set their Default Office (Mikocheni or Tazara) — automatically updates all staff in that ZKTeco department
            </p>
          </div>
        </div>

        {canManageImports && (
          <form
            onSubmit={handleCreateAlias}
            style={{ display: "flex", flexWrap: "wrap", gap: 10, marginBottom: 16 }}
          >
            <input
              type="text"
              placeholder="ZKTeco Source Label (e.g. EXTERNAL ARCHIVES)"
              value={newAliasLabel}
              onChange={(e) => setNewAliasLabel(e.target.value)}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                minWidth: 220,
              }}
              required
            />
            <select
              value={newAliasUnit}
              onChange={(e) => setNewAliasUnit(e.target.value)}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                minWidth: 250,
              }}
              required
            >
              <option value="">Select Target TBC Organizational Unit...</option>
              {units.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.code})
                </option>
              ))}
            </select>
            <select
              value={newAliasOffice}
              onChange={(e) => setNewAliasOffice(e.target.value)}
              style={{
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                minWidth: 180,
              }}
            >
              <option value="">Default Office (Optional)...</option>
              {offices.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
            <button type="submit" className="btn btn-primary btn-sm">
              Add Department Mapping
            </button>
          </form>
        )}

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>ZKTeco Source Label</th>
                <th>Mapped TBC Organizational Unit</th>
                <th>Default Office (Mikocheni / Tazara)</th>
                <th>Status</th>
                <th>Confirmed By</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {aliases.map((al) => (
                <tr key={al.id}>
                  <td>
                    <code>{al.source_label}</code>
                  </td>
                  <td>
                    {canManageImports ? (
                      <select
                        value={al.organizational_unit || ""}
                        onChange={(e) =>
                          handleUpdateAlias(
                            al,
                            e.target.value,
                            al.default_office ? String(al.default_office) : "",
                            canConfirmAlias ? "CONFIRMED" : "PROPOSED"
                          )
                        }
                        style={{ padding: "5px 8px", borderRadius: 6, border: "1px solid #cbd5e1" }}
                      >
                        <option value="">-- Unmapped --</option>
                        {units.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.name}
                          </option>
                        ))}
                      </select>
                    ) : (
                      al.unit_name || "Unmapped"
                    )}
                  </td>
                  <td>
                    {canManageImports ? (
                      <select
                        value={al.default_office || ""}
                        onChange={(e) =>
                          handleUpdateAlias(
                            al,
                            al.organizational_unit ? String(al.organizational_unit) : "",
                            e.target.value,
                            canConfirmAlias ? "CONFIRMED" : "PROPOSED"
                          )
                        }
                        style={{ padding: "5px 8px", borderRadius: 6, border: "1px solid #cbd5e1" }}
                      >
                        <option value="">Auto (Mikocheni)</option>
                        {offices.map((o) => (
                          <option key={o.id} value={o.id}>
                            {o.name}
                          </option>
                        ))}
                      </select>
                    ) : (
                      al.default_office_name || "Auto"
                    )}
                  </td>
                  <td>
                    <span className={statusChipClass(al.status)}>{al.status}</span>
                  </td>
                  <td>{al.confirmed_by_username || "--"}</td>
                  <td>
                    {canConfirmAlias && al.organizational_unit && al.status !== "CONFIRMED" && (
                      <button
                        className="btn btn-success btn-sm"
                        onClick={() =>
                          handleUpdateAlias(
                            al,
                            String(al.organizational_unit),
                            al.default_office ? String(al.default_office) : "",
                            "CONFIRMED"
                          )
                        }
                      >
                        Confirm Mapping
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
