"use client";

import React, { useEffect, useState } from "react";
import { Upload, RefreshCw, CheckCircle2, FileText, Download, Link2, Users, LayoutDashboard } from "lucide-react";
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
  const [selectedReport, setSelectedReport] = useState<any | null>(null);
  const [extractedRows, setExtractedRows] = useState<any[]>([]);
  const [totalExtractedCount, setTotalExtractedCount] = useState<number>(0);
  const [rowPage, setRowPage] = useState<number>(1);
  const [rowSearch, setRowSearch] = useState<string>("");

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [reprocessingId, setReprocessingId] = useState<number | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [newAliasLabel, setNewAliasLabel] = useState("");
  const [newAliasUnit, setNewAliasUnit] = useState("");

  async function loadAll() {
    setError(null);
    try {
      const [repRes, aliasRes, unitRes] = await Promise.all([
        apiFetch("/api/biometrics/reports/"),
        apiFetch("/api/organization/department-aliases/?page_size=200"),
        apiFetch("/api/organization/units/?page_size=200"),
      ]);
      const repList = unwrapList(repRes);
      setReports(repList);
      setAliases(unwrapList(aliasRes));
      setUnits(unwrapList(unitRes));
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
      const created = await apiFetch("/api/biometrics/reports/upload/", {
        method: "POST",
        body: fd,
      });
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
          `Uploaded & processed '${completed.original_filename}': ${completed.summary?.rows_extracted ?? 0} rows extracted, ${completed.summary?.matched_employees ?? 0} staff matched (${completed.summary?.auto_created_employees ?? 0} new employee profiles auto-created).`
        );
        setSelectedFile(null);
      }
    } catch (err: any) {
      setError(err?.message || "Upload failed.");
    } finally {
      setUploading(false);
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
          `Reprocessed '${completed.original_filename}': ${completed.summary?.rows_extracted ?? 0} rows extracted, ${completed.summary?.matched_employees ?? 0} staff matched (${completed.summary?.auto_created_employees ?? 0} new employee profiles auto-created).`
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
          status: canConfirmAlias ? "CONFIRMED" : "PROPOSED",
        }),
      });
      setNewAliasLabel("");
      setNewAliasUnit("");
      setMessage("ZKTeco department mapping saved.");
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Could not save department alias.");
    }
  }

  async function handleUpdateAlias(alias: any, unitId: string, newStatus: string) {
    try {
      await apiFetch(`/api/organization/department-aliases/${alias.id}/`, {
        method: "PATCH",
        body: JSON.stringify({
          organizational_unit: unitId ? Number(unitId) : alias.organizational_unit,
          status: newStatus,
        }),
      });
      setMessage(`Updated mapping for '${alias.source_label}'.`);
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Failed to update mapping.");
    }
  }

  return (
    <div>
      <div className="notice-banner">
        <strong>100% Standalone / Offline ZKTeco PDF Ingestion (No Live ZKTeco Server Connection Required):</strong> Both in live TBC production and on local Windows Docker Desktop laptops, TBC-AIHRMS operates completely decoupled from the ZKTeco server. IT Administrators simply export the combined monthly <code>First In Last Out</code> PDF from <code>ZKTime Web 2.0.4.14958</code> (Mikocheni &amp; Tazara) and upload it here. Files are SHA-256 hashed against duplicates, matched by <code>Personnel No.</code>, and never treat identical check-in/check-out timestamps as proof of absenteeism.
      </div>

      {error && <div className="alert-error">{error}</div>}
      {message && <div className="alert-success">{message}</div>}

      {/* Upload Card */}
      {canUpload && (
        <div className="md-card" style={{ marginBottom: 20 }}>
          <div className="md-card-header">
            <div>
              <h3 className="md-card-title">Upload Monthly ZKTeco First-In-Last-Out PDF</h3>
              <p className="md-card-subtitle">Supports digital tabular PDFs and Tesseract OCR fallback for scanned pages</p>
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

          <form onSubmit={handleUpload} style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center" }}>
            <input
              type="file"
              accept=".pdf,application/pdf"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              style={{ padding: "8px", border: "1px dashed #94a3b8", borderRadius: 8, flex: 1, minWidth: 260 }}
            />
            <button type="submit" className="btn btn-primary" disabled={!selectedFile || uploading}>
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
            <p className="md-card-subtitle">Inspect extraction logs, unmapped records, reprocess after updating aliases, or approve for HR</p>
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
                <tr key={r.id} style={selectedReport?.id === r.id ? { background: "#eff6ff" } : undefined}>
                  <td>
                    <strong>{r.original_filename}</strong>
                    <div style={{ fontSize: 11.5, color: "#64748b" }}>By {r.uploaded_by_username || "system"}</div>
                  </td>
                  <td>{r.reporting_period_start || "--"} → {r.reporting_period_end || "--"}</td>
                  <td><span className={statusChipClass(r.status)}>{r.status}</span></td>
                  <td>{r.summary?.rows_extracted ?? 0}</td>
                  <td>{r.summary?.matched_employees ?? 0}</td>
                  <td>
                    <span className="chip chip-info">
                      +{r.summary?.auto_created_employees ?? 0} profiles
                    </span>
                  </td>
                  <td>
                    {(r.summary?.unmapped_departments?.length || 0)} dept
                  </td>
                  <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <button className="btn btn-outlined btn-sm" onClick={() => inspectReport(r, 1, rowSearch)}>
                      <FileText size={12} /> Inspect
                    </button>
                    {canManageImports && (
                      <button
                        className="btn btn-tonal btn-sm"
                        disabled={reprocessingId === r.id}
                        onClick={() => handleReprocess(r.id)}
                      >
                        <RefreshCw size={12} />
                        {reprocessingId === r.id ? "Reprocessing..." : "Reprocess"}
                      </button>
                    )}
                    {r.status !== "APPROVED_FOR_HR" && r.status !== "FAILED" && (
                      <button className="btn btn-success btn-sm" onClick={() => handleApproveForHR(r.id)}>
                        <CheckCircle2 size={12} /> Approve for HR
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
                Period: <strong>{selectedReport.reporting_period_start || "--"} → {selectedReport.reporting_period_end || "--"}</strong> • Extraction: <code>{selectedReport.summary?.extraction_method || "AUTO"}</code> • New staff profiles are automatically created and added to Employee Management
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

          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 10, marginBottom: 12 }}>
            <input
              type="text"
              placeholder="Search extracted rows by Personnel No., Name, or ZKTeco Department..."
              value={rowSearch}
              onChange={(e) => {
                const v = e.target.value;
                setRowSearch(v);
                inspectReport(selectedReport, 1, v);
              }}
              style={{ padding: "7px 12px", borderRadius: 8, border: "1px solid #cbd5e1", minWidth: 320, flex: 1 }}
            />
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5, color: "#475569" }}>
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
                    <td><code>{row.source_department || "--"}</code></td>
                    <td><code>{row.personnel_no}</code></td>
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

      {/* ZKTeco Department Name Reconciliation Module (Section 10) */}
      <div className="md-card">
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Link2 size={18} color="#0b3d91" /> ZKTeco Department Name Reconciliation
            </h3>
            <p className="md-card-subtitle">
              Map ZKTeco source department labels (e.g. NEWS &amp; C. AFFAIRS, LIBRARY) to official TBC organizational units without altering raw imported rows
            </p>
          </div>
        </div>

        {canManageImports && (
          <form onSubmit={handleCreateAlias} style={{ display: "flex", flexWrap: "wrap", gap: 10, marginBottom: 16 }}>
            <input
              type="text"
              placeholder="ZKTeco Source Label (e.g. EXTERNAL ARCHIVES)"
              value={newAliasLabel}
              onChange={(e) => setNewAliasLabel(e.target.value)}
              style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid #cbd5e1", minWidth: 240 }}
              required
            />
            <select
              value={newAliasUnit}
              onChange={(e) => setNewAliasUnit(e.target.value)}
              style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid #cbd5e1", minWidth: 280 }}
              required
            >
              <option value="">Select Target TBC Organizational Unit...</option>
              {units.map((u) => (
                <option key={u.id} value={u.id}>{u.name} ({u.code})</option>
              ))}
            </select>
            <button type="submit" className="btn btn-primary btn-sm">Add Department Mapping</button>
          </form>
        )}

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>ZKTeco Source Label</th>
                <th>Mapped TBC Organizational Unit</th>
                <th>Status</th>
                <th>Confirmed By</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {aliases.map((al) => (
                <tr key={al.id}>
                  <td><code>{al.source_label}</code></td>
                  <td>
                    {canManageImports ? (
                      <select
                        value={al.organizational_unit || ""}
                        onChange={(e) =>
                          handleUpdateAlias(
                            al,
                            e.target.value,
                            canConfirmAlias ? "CONFIRMED" : "PROPOSED"
                          )
                        }
                        style={{ padding: "5px 8px", borderRadius: 6, border: "1px solid #cbd5e1" }}
                      >
                        <option value="">-- Unmapped --</option>
                        {units.map((u) => (
                          <option key={u.id} value={u.id}>{u.name}</option>
                        ))}
                      </select>
                    ) : (
                      al.unit_name || "Unmapped"
                    )}
                  </td>
                  <td><span className={statusChipClass(al.status)}>{al.status}</span></td>
                  <td>{al.confirmed_by_username || "--"}</td>
                  <td>
                    {canConfirmAlias && al.organizational_unit && al.status !== "CONFIRMED" && (
                      <button
                        className="btn btn-success btn-sm"
                        onClick={() => handleUpdateAlias(al, String(al.organizational_unit), "CONFIRMED")}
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
