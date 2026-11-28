"use client";

import React, { useEffect, useState } from "react";
import { MapPin, FilePlus, ShieldAlert, CheckCircle2, XCircle, Edit3 } from "lucide-react";
import { apiFetch, statusChipClass, unwrapList } from "@/lib/api";
import { UserProfile } from "@/lib/types";

interface Props {
  user: UserProfile;
  section: "official-duty" | "exceptions" | "anomalies" | "hr-review";
}

export function DutyLeaveAnomaliesReviewModule({ user, section }: Props) {
  const canApproveHR = user.permissions.includes("hr.approve_exceptions");
  const canManageDuty = canApproveHR || user.permissions.includes("duty.manage_assignments");
  const canVerifySupervisor =
    canApproveHR || user.permissions.includes("duty.submit_verification") || user.permissions.includes("hr.review_attendance");

  const [employees, setEmployees] = useState<any[]>([]);
  const [duties, setDuties] = useState<any[]>([]);
  const [leaves, setLeaves] = useState<any[]>([]);
  const [exceptions, setExceptions] = useState<any[]>([]);
  const [anomalies, setAnomalies] = useState<any[]>([]);

  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Official Duty Form
  const [dutyForm, setDutyForm] = useState({
    employee: user.employee_id ? String(user.employee_id) : "",
    assignment_type: "OUTSIDE_BROADCASTING",
    title: "",
    destination: "",
    region: "Dodoma",
    start_date: "2026-11-18",
    end_date: "2026-11-20",
    description: "",
  });

  // Amend Official Duty Modal
  const [amendDutyTarget, setAmendDutyTarget] = useState<any | null>(null);
  const [amendForm, setAmendForm] = useState({
    amendment_action: "EXTEND",
    end_date: "",
    actual_return_date: "",
    destination: "",
    remarks: "",
  });

  // Exception / Leave Self-Service Form
  const [excForm, setExcForm] = useState({
    employee: user.employee_id ? String(user.employee_id) : "",
    reason_category: "IDENTICAL_TIMESTAMPS",
    start_date: "2026-11-05",
    end_date: "2026-11-05",
    description: "",
  });

  // Anomaly Explanation / Resolution Modal
  const [explainTarget, setExplainTarget] = useState<any | null>(null);
  const [explanationText, setExplanationText] = useState("");
  const [resolveTarget, setResolveTarget] = useState<any | null>(null);
  const [resolveNotes, setResolveNotes] = useState("");
  const [resolveStatus, setResolveStatus] = useState("RESOLVED");

  async function loadOperationalData() {
    setError(null);
    try {
      const [empRes, dutyRes, leaveRes, excRes, anomRes] = await Promise.all([
        apiFetch("/api/organization/employees/?page_size=200"),
        apiFetch("/api/operations/official-duties/?page_size=150"),
        apiFetch("/api/operations/leaves/?page_size=150"),
        apiFetch("/api/operations/exceptions/?page_size=150"),
        apiFetch("/api/operations/anomalies/?page_size=200"),
      ]);
      const emps = unwrapList(empRes);
      setEmployees(emps);
      setDuties(unwrapList(dutyRes));
      setLeaves(unwrapList(leaveRes));
      setExceptions(unwrapList(excRes));
      setAnomalies(unwrapList(anomRes));
      if (!dutyForm.employee && emps[0]) setDutyForm((f) => ({ ...f, employee: String(emps[0].id) }));
      if (!excForm.employee && emps[0]) setExcForm((f) => ({ ...f, employee: String(emps[0].id) }));
    } catch (err: any) {
      setError(err?.message || "Failed to load operational records.");
    }
  }

  useEffect(() => {
    loadOperationalData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [section]);

  async function handleCreateDuty(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/api/operations/official-duties/", {
        method: "POST",
        body: JSON.stringify({
          ...dutyForm,
          employee: Number(dutyForm.employee),
          auto_approve: canApproveHR,
        }),
      });
      setDutyForm({ ...dutyForm, title: "", destination: "", description: "" });
      setMessage("Official duty / field travel assignment recorded & attendance recalculated.");
      await loadOperationalData();
    } catch (err: any) {
      setError(err?.message || "Failed to create official duty assignment.");
    }
  }

  async function handleAmendDuty(e: React.FormEvent) {
    e.preventDefault();
    if (!amendDutyTarget) return;
    try {
      await apiFetch(`/api/operations/official-duties/${amendDutyTarget.id}/amend/`, {
        method: "POST",
        body: JSON.stringify({
          amendment_action: amendForm.amendment_action,
          end_date: amendForm.end_date || undefined,
          actual_return_date: amendForm.actual_return_date || null,
          destination: amendForm.destination || undefined,
          remarks: amendForm.remarks,
        }),
      });
      setAmendDutyTarget(null);
      setMessage("Official duty amended (versioned audit recorded & daily attendance re-evaluated).");
      await loadOperationalData();
    } catch (err: any) {
      setError(err?.message || "Failed to amend assignment.");
    }
  }

  async function handleDutyDecision(id: number, decision: string) {
    try {
      await apiFetch(`/api/operations/official-duties/${id}/decide/`, {
        method: "POST",
        body: JSON.stringify({ decision, remarks: `HR decision: ${decision}` }),
      });
      setMessage(`Official duty marked ${decision}.`);
      await loadOperationalData();
    } catch (err: any) {
      setError(err?.message || "Decision failed.");
    }
  }

  async function handleCreateException(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/api/operations/exceptions/", {
        method: "POST",
        body: JSON.stringify({
          ...excForm,
          employee: Number(excForm.employee),
        }),
      });
      setExcForm({ ...excForm, description: "" });
      setMessage("Request / explanation submitted (status: SUBMITTED — awaits authorized HR review before changing compliance classification).");
      await loadOperationalData();
    } catch (err: any) {
      setError(err?.message || "Submission failed.");
    }
  }

  async function handleExceptionDecision(id: number, decision: string) {
    const remarks = window.prompt(`Enter HR remarks for ${decision}:`, "Reviewed against supporting evidence.") || "";
    try {
      await apiFetch(`/api/operations/exceptions/${id}/decide/`, {
        method: "POST",
        body: JSON.stringify({ decision, remarks }),
      });
      setMessage(`Exception request #${id} updated to ${decision}.`);
      await loadOperationalData();
    } catch (err: any) {
      setError(err?.message || "Decision failed.");
    }
  }

  async function handleSupervisorVerify(id: number) {
    try {
      await apiFetch(`/api/operations/exceptions/${id}/supervisor-verify/`, {
        method: "POST",
        body: JSON.stringify({ remarks: "Verified by unit supervisor; forwarded to HR." }),
      });
      setMessage(`Exception #${id} verified by supervisor and queued for HR approval.`);
      await loadOperationalData();
    } catch (err: any) {
      setError(err?.message || "Supervisor verification failed.");
    }
  }

  async function handleExplainAnomaly(e: React.FormEvent) {
    e.preventDefault();
    if (!explainTarget) return;
    try {
      await apiFetch(`/api/operations/anomalies/${explainTarget.id}/explain/`, {
        method: "POST",
        body: JSON.stringify({ explanation: explanationText }),
      });
      setExplainTarget(null);
      setExplanationText("");
      setMessage("Explanation submitted and linked to HR Review Centre.");
      await loadOperationalData();
    } catch (err: any) {
      setError(err?.message || "Could not submit explanation.");
    }
  }

  async function handleResolveAnomaly(e: React.FormEvent) {
    e.preventDefault();
    if (!resolveTarget) return;
    try {
      await apiFetch(`/api/operations/anomalies/${resolveTarget.id}/resolve/`, {
        method: "POST",
        body: JSON.stringify({
          status: resolveStatus,
          notes: resolveNotes,
          new_attendance_status: resolveStatus === "RESOLVED" ? "PRESENT" : undefined,
        }),
      });
      setResolveTarget(null);
      setResolveNotes("");
      setMessage("Anomaly review recorded.");
      await loadOperationalData();
    } catch (err: any) {
      setError(err?.message || "Resolution failed.");
    }
  }

  if (section === "official-duty") {
    return (
      <div>
        <div className="notice-banner">
          <strong>Official Duty, Outside Broadcasting &amp; Regional Travel (Section 12):</strong> Employees on approved Outside Broadcasting, field reporting, regional assignments, or technical installations are classified as <code>OFFICIAL_DUTY</code> — never falsely marked absent — while preserving any office biometric scans recorded before departure or upon return.
        </div>

        {error && <div className="alert-error">{error}</div>}
        {message && <div className="alert-success">{message}</div>}

        <div className="md-card" style={{ marginBottom: 20 }}>
          <h3 className="md-card-title" style={{ marginBottom: 12, display: "flex", alignItems: "center", gap: 8 }}>
            <MapPin size={18} color="#0b3d91" /> Record Official Duty / Field Assignment
          </h3>
          <form onSubmit={handleCreateDuty}>
            <div className="form-grid" style={{ marginBottom: 12 }}>
              <div className="field">
                <label>Employee</label>
                <select value={dutyForm.employee} onChange={(e) => setDutyForm({ ...dutyForm, employee: e.target.value })} required>
                  {employees.map((e) => (
                    <option key={e.id} value={e.id}>{e.full_name} ({e.personnel_no})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Assignment Type</label>
                <select value={dutyForm.assignment_type} onChange={(e) => setDutyForm({ ...dutyForm, assignment_type: e.target.value })}>
                  <option value="OUTSIDE_BROADCASTING">Outside Broadcasting (OB)</option>
                  <option value="FIELD_REPORTING">Field Reporting</option>
                  <option value="PRODUCTION">TV &amp; Radio Production</option>
                  <option value="REGIONAL_ASSIGNMENT">Regional Assignment</option>
                  <option value="REGIONAL_TRAVEL">Travel to Other Regions</option>
                  <option value="TECHNICAL_INSTALLATION">Technical Installation</option>
                  <option value="OFFICIAL_MEETING">Official Meeting</option>
                  <option value="PROJECT_IMPLEMENTATION">Project Implementation</option>
                </select>
              </div>
              <div className="field">
                <label>Assignment Title</label>
                <input value={dutyForm.title} onChange={(e) => setDutyForm({ ...dutyForm, title: e.target.value })} placeholder="e.g. Live Regional Coverage" required />
              </div>
              <div className="field">
                <label>Destination</label>
                <input value={dutyForm.destination} onChange={(e) => setDutyForm({ ...dutyForm, destination: e.target.value })} placeholder="e.g. Dodoma / Arusha" required />
              </div>
              <div className="field">
                <label>Region</label>
                <input value={dutyForm.region} onChange={(e) => setDutyForm({ ...dutyForm, region: e.target.value })} required />
              </div>
              <div className="field">
                <label>Start Date</label>
                <input type="date" value={dutyForm.start_date} onChange={(e) => setDutyForm({ ...dutyForm, start_date: e.target.value })} required />
              </div>
              <div className="field">
                <label>End Date</label>
                <input type="date" value={dutyForm.end_date} onChange={(e) => setDutyForm({ ...dutyForm, end_date: e.target.value })} required />
              </div>
            </div>
            <div className="field" style={{ marginBottom: 12 }}>
              <label>Assignment Description &amp; Authorization Remarks</label>
              <textarea rows={2} value={dutyForm.description} onChange={(e) => setDutyForm({ ...dutyForm, description: e.target.value })} />
            </div>
            <button type="submit" className="btn btn-primary btn-sm">Record Official Duty</button>
          </form>
        </div>

        <div className="md-card">
          <h3 className="md-card-title" style={{ marginBottom: 12 }}>Official Duty &amp; Travel Registry</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Title &amp; Type</th>
                  <th>Destination / Region</th>
                  <th>Date Range</th>
                  <th>Actual Return</th>
                  <th>Status</th>
                  <th>Version</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {duties.map((d) => (
                  <tr key={d.id}>
                    <td><strong>{d.employee_name}</strong><div style={{ fontSize: 11, color: "#64748b" }}>{d.personnel_no}</div></td>
                    <td><strong>{d.title}</strong><div style={{ fontSize: 11, color: "#64748b" }}>{d.assignment_type}</div></td>
                    <td>{d.destination} ({d.region})</td>
                    <td>{d.start_date} → {d.end_date}</td>
                    <td>{d.actual_return_date || "--"}</td>
                    <td><span className={statusChipClass(d.status)}>{d.status}</span></td>
                    <td>v{d.version}</td>
                    <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {canApproveHR && d.status !== "APPROVED" && (
                        <button className="btn btn-success btn-sm" onClick={() => handleDutyDecision(d.id, "APPROVED")}>
                          Approve
                        </button>
                      )}
                      {canManageDuty && (
                        <button
                          className="btn btn-outlined btn-sm"
                          onClick={() => {
                            setAmendDutyTarget(d);
                            setAmendForm({
                              amendment_action: "EXTEND",
                              end_date: d.end_date,
                              actual_return_date: d.actual_return_date || "",
                              destination: d.destination,
                              remarks: "",
                            });
                          }}
                        >
                          <Edit3 size={12} /> Amend / Return
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {amendDutyTarget && (
          <div className="modal-backdrop">
            <form className="modal-panel" onSubmit={handleAmendDuty} style={{ maxWidth: 500 }}>
              <h3 style={{ marginTop: 0 }}>Amend Official Duty: {amendDutyTarget.title}</h3>
              <div className="form-grid" style={{ marginBottom: 14 }}>
                <div className="field">
                  <label>Amendment Action</label>
                  <select value={amendForm.amendment_action} onChange={(e) => setAmendForm({ ...amendForm, amendment_action: e.target.value })}>
                    <option value="EXTEND">Extend / Shorten Period</option>
                    <option value="EARLY_RETURN">Record Actual Return Date</option>
                    <option value="AMEND">Update Destination / Details</option>
                    <option value="CANCEL">Cancel Assignment</option>
                    <option value="REOPEN">Reopen Assignment</option>
                  </select>
                </div>
                <div className="field">
                  <label>Updated End Date</label>
                  <input type="date" value={amendForm.end_date} onChange={(e) => setAmendForm({ ...amendForm, end_date: e.target.value })} />
                </div>
                <div className="field">
                  <label>Actual Return Date (if returned early)</label>
                  <input type="date" value={amendForm.actual_return_date} onChange={(e) => setAmendForm({ ...amendForm, actual_return_date: e.target.value })} />
                </div>
                <div className="field">
                  <label>Destination</label>
                  <input value={amendForm.destination} onChange={(e) => setAmendForm({ ...amendForm, destination: e.target.value })} />
                </div>
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <label>Audit Remarks</label>
                <input value={amendForm.remarks} onChange={(e) => setAmendForm({ ...amendForm, remarks: e.target.value })} required />
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                <button type="button" className="btn btn-outlined" onClick={() => setAmendDutyTarget(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Versioned Amendment</button>
              </div>
            </form>
          </div>
        )}
      </div>
    );
  }

  if (section === "exceptions") {
    return (
      <div>
        <div className="notice-banner">
          <strong>Employee Self-Service Leave &amp; Attendance Exceptions (Section 13):</strong> Submitting a request or anomaly explanation marks it <code>SUBMITTED</code> — only authorized HR approvals influence final attendance classification.
        </div>

        {error && <div className="alert-error">{error}</div>}
        {message && <div className="alert-success">{message}</div>}

        <div className="md-card" style={{ marginBottom: 20 }}>
          <h3 className="md-card-title" style={{ marginBottom: 12, display: "flex", alignItems: "center", gap: 8 }}>
            <FilePlus size={18} color="#0b3d91" /> Submit Leave or Attendance Explanation Request
          </h3>
          <form onSubmit={handleCreateException}>
            <div className="form-grid" style={{ marginBottom: 12 }}>
              <div className="field">
                <label>Employee</label>
                <select value={excForm.employee} onChange={(e) => setExcForm({ ...excForm, employee: e.target.value })} required>
                  {employees.map((e) => (
                    <option key={e.id} value={e.id}>{e.full_name} ({e.personnel_no})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Reason Category</label>
                <select value={excForm.reason_category} onChange={(e) => setExcForm({ ...excForm, reason_category: e.target.value })}>
                  <option value="IDENTICAL_TIMESTAMPS">Identical First-In &amp; Last-Out Explanation</option>
                  <option value="MISSING_CHECK_IN">Missing Check-In Explanation</option>
                  <option value="MISSING_CHECK_OUT">Missing Check-Out Explanation</option>
                  <option value="BIOMETRIC_DEVICE_PROBLEM">Biometric Device Problem</option>
                  <option value="LATE_ARRIVAL">Late Arrival Explanation</option>
                  <option value="EARLY_DEPARTURE">Early Departure Explanation</option>
                  <option value="ANNUAL_LEAVE">Annual Leave</option>
                  <option value="SICK_LEAVE">Sick Leave</option>
                  <option value="COMPASSIONATE_LEAVE">Compassionate Leave</option>
                  <option value="PERSONAL_PERMISSION">Approved Personal Permission</option>
                  <option value="TRAINING">Training</option>
                </select>
              </div>
              <div className="field">
                <label>Start Date</label>
                <input type="date" value={excForm.start_date} onChange={(e) => setExcForm({ ...excForm, start_date: e.target.value })} required />
              </div>
              <div className="field">
                <label>End Date</label>
                <input type="date" value={excForm.end_date} onChange={(e) => setExcForm({ ...excForm, end_date: e.target.value })} required />
              </div>
            </div>
            <div className="field" style={{ marginBottom: 12 }}>
              <label>Explanation / Supporting Details *</label>
              <textarea
                rows={2}
                value={excForm.description}
                onChange={(e) => setExcForm({ ...excForm, description: e.target.value })}
                placeholder="Explain the biometric anomaly, device issue, or leave request..."
                required
              />
            </div>
            <button type="submit" className="btn btn-primary btn-sm">Submit Request</button>
          </form>
        </div>

        <div className="md-card" style={{ marginBottom: 20 }}>
          <h3 className="md-card-title" style={{ marginBottom: 12 }}>Attendance Exception &amp; Explanation Requests</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Reason</th>
                  <th>Period</th>
                  <th>Explanation</th>
                  <th>Stage</th>
                  <th>Status</th>
                  <th>HR Remarks</th>
                </tr>
              </thead>
              <tbody>
                {exceptions.map((ex) => (
                  <tr key={ex.id}>
                    <td><strong>{ex.employee_name}</strong><div style={{ fontSize: 11, color: "#64748b" }}>{ex.personnel_no}</div></td>
                    <td>{ex.reason_category}</td>
                    <td>{ex.start_date} → {ex.end_date}</td>
                    <td style={{ maxWidth: 320 }}>{ex.description}</td>
                    <td>{ex.approval_stage}</td>
                    <td><span className={statusChipClass(ex.status)}>{ex.status}</span></td>
                    <td>{ex.hr_remarks || "--"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="md-card">
          <h3 className="md-card-title" style={{ marginBottom: 12 }}>Approved &amp; Recorded Leave Registry</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Leave Type</th>
                  <th>Start Date</th>
                  <th>End Date</th>
                  <th>Status</th>
                  <th>Approved By</th>
                </tr>
              </thead>
              <tbody>
                {leaves.map((lv) => (
                  <tr key={lv.id}>
                    <td><strong>{lv.employee_name}</strong></td>
                    <td>{lv.leave_type}</td>
                    <td>{lv.start_date}</td>
                    <td>{lv.end_date}</td>
                    <td><span className={statusChipClass(lv.status)}>{lv.status}</span></td>
                    <td>{lv.approved_by_username || "--"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    );
  }

  if (section === "anomalies") {
    return (
      <div>
        <div className="notice-banner">
          <strong>Deterministic Anomaly Detection (Section 14):</strong> Records where <code>First Check In = Last Check Out</code> (e.g., 07:31 – 07:31) are flagged as <code>IDENTICAL TIMESTAMPS – REQUIRES VERIFICATION</code> (a biometric capture anomaly, never automatic proof of absenteeism).
        </div>

        {error && <div className="alert-error">{error}</div>}
        {message && <div className="alert-success">{message}</div>}

        <div className="md-card">
          <h3 className="md-card-title" style={{ marginBottom: 12, display: "flex", alignItems: "center", gap: 8 }}>
            <ShieldAlert size={18} color="#b45309" /> Detected Biometric &amp; Attendance Anomalies ({anomalies.length})
          </h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Personnel / Employee</th>
                  <th>Office / Unit</th>
                  <th>Anomaly Type</th>
                  <th>Severity</th>
                  <th>Status</th>
                  <th>Details &amp; Explanation</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {anomalies.map((a) => (
                  <tr key={a.id}>
                    <td>{a.anomaly_date}</td>
                    <td>
                      <strong>{a.employee_name || "Unmapped Personnel"}</strong>
                      <div style={{ fontSize: 11, color: "#64748b" }}><code>{a.personnel_no || "--"}</code></div>
                    </td>
                    <td>{a.office_name || "--"}<div style={{ fontSize: 11, color: "#64748b" }}>{a.unit_name || ""}</div></td>
                    <td><span className={statusChipClass(a.anomaly_type)}>{a.anomaly_type}</span></td>
                    <td><span className={statusChipClass(a.severity)}>{a.severity}</span></td>
                    <td><span className={statusChipClass(a.status)}>{a.status}</span></td>
                    <td style={{ maxWidth: 340 }}>
                      <div>{a.description}</div>
                      {a.employee_explanation && (
                        <div style={{ marginTop: 4, fontSize: 12, color: "#0369a1" }}>
                          <strong>Employee Explanation:</strong> {a.employee_explanation}
                        </div>
                      )}
                    </td>
                    <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {a.employee && a.status === "OPEN" && (
                        <button className="btn btn-outlined btn-sm" onClick={() => setExplainTarget(a)}>
                          Explain
                        </button>
                      )}
                      {canApproveHR && a.status !== "RESOLVED" && (
                        <button className="btn btn-tonal btn-sm" onClick={() => setResolveTarget(a)}>
                          HR Resolve
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {explainTarget && (
          <div className="modal-backdrop">
            <form className="modal-panel" onSubmit={handleExplainAnomaly} style={{ maxWidth: 480 }}>
              <h3 style={{ marginTop: 0 }}>Submit Anomaly Explanation ({explainTarget.anomaly_date})</h3>
              <p style={{ fontSize: 12.5, color: "#475569" }}>{explainTarget.description}</p>
              <div className="field" style={{ marginBottom: 14 }}>
                <label>Explanation</label>
                <textarea rows={3} value={explanationText} onChange={(e) => setExplanationText(e.target.value)} required />
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                <button type="button" className="btn btn-outlined" onClick={() => setExplainTarget(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Submit Explanation</button>
              </div>
            </form>
          </div>
        )}

        {resolveTarget && (
          <div className="modal-backdrop">
            <form className="modal-panel" onSubmit={handleResolveAnomaly} style={{ maxWidth: 480 }}>
              <h3 style={{ marginTop: 0 }}>HR Anomaly Verification &amp; Resolution</h3>
              <div className="field" style={{ marginBottom: 12 }}>
                <label>Resolution Decision</label>
                <select value={resolveStatus} onChange={(e) => setResolveStatus(e.target.value)}>
                  <option value="RESOLVED">Verify &amp; Resolve (Mark Present / Verified)</option>
                  <option value="DISMISSED">Dismiss Anomaly</option>
                  <option value="UNDER_REVIEW">Flag Under Further Investigation</option>
                </select>
              </div>
              <div className="field" style={{ marginBottom: 14 }}>
                <label>HR Resolution Notes</label>
                <textarea rows={3} value={resolveNotes} onChange={(e) => setResolveNotes(e.target.value)} required />
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                <button type="button" className="btn btn-outlined" onClick={() => setResolveTarget(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save Resolution</button>
              </div>
            </form>
          </div>
        )}
      </div>
    );
  }

  // HR Review Centre
  const pendingExceptions = exceptions.filter((e) =>
    ["SUBMITTED", "PENDING_REVIEW", "ADDITIONAL_INFO_REQUIRED"].includes(e.status)
  );
  const openAnomalies = anomalies.filter((a) => ["OPEN", "EXPLANATION_SUBMITTED", "UNDER_REVIEW"].includes(a.status));

  return (
    <div>
      <div className="notice-banner">
        <strong>HR Review &amp; Multi-Level Verification Centre:</strong> Supervisors verify employee explanations within their section scope; HR Officers and HR Administrators issue final approvals, rejections, or information requests. IT Administrators are strictly barred from approving HR exceptions.
      </div>

      {error && <div className="alert-error">{error}</div>}
      {message && <div className="alert-success">{message}</div>}

      <div className="md-card" style={{ marginBottom: 20 }}>
        <h3 className="md-card-title" style={{ marginBottom: 12 }}>
          Pending Employee Explanations &amp; Exception Requests ({pendingExceptions.length})
        </h3>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Employee</th>
                <th>Category</th>
                <th>Dates</th>
                <th>Explanation</th>
                <th>Current Stage</th>
                <th>Status</th>
                <th>Decision Actions</th>
              </tr>
            </thead>
            <tbody>
              {pendingExceptions.map((ex) => (
                <tr key={ex.id}>
                  <td><strong>{ex.employee_name}</strong><div style={{ fontSize: 11, color: "#64748b" }}>{ex.unit_name}</div></td>
                  <td>{ex.reason_category}</td>
                  <td>{ex.start_date} → {ex.end_date}</td>
                  <td style={{ maxWidth: 320 }}>{ex.description}</td>
                  <td>{ex.approval_stage}</td>
                  <td><span className={statusChipClass(ex.status)}>{ex.status}</span></td>
                  <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {canVerifySupervisor && ex.approval_stage === "SUPERVISOR" && (
                      <button className="btn btn-tonal btn-sm" onClick={() => handleSupervisorVerify(ex.id)}>
                        Supervisor Verify
                      </button>
                    )}
                    {canApproveHR && (
                      <>
                        <button className="btn btn-success btn-sm" onClick={() => handleExceptionDecision(ex.id, "APPROVED")}>
                          <CheckCircle2 size={12} /> Approve
                        </button>
                        <button className="btn btn-outlined btn-sm" onClick={() => handleExceptionDecision(ex.id, "ADDITIONAL_INFO_REQUIRED")}>
                          Request Info
                        </button>
                        <button className="btn btn-danger btn-sm" onClick={() => handleExceptionDecision(ex.id, "REJECTED")}>
                          <XCircle size={12} /> Reject
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
              {pendingExceptions.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ textAlign: "center", padding: 20, color: "#64748b" }}>
                    All submitted employee exception requests have been reviewed.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="md-card">
        <h3 className="md-card-title" style={{ marginBottom: 12 }}>
          Open Verification Anomalies Queue ({openAnomalies.length})
        </h3>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Employee / Personnel No.</th>
                <th>Type</th>
                <th>Description</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {openAnomalies.slice(0, 30).map((a) => (
                <tr key={a.id}>
                  <td>{a.anomaly_date}</td>
                  <td><strong>{a.employee_name || a.personnel_no || "Institutional"}</strong></td>
                  <td><span className={statusChipClass(a.anomaly_type)}>{a.anomaly_type}</span></td>
                  <td>{a.description}</td>
                  <td><span className={statusChipClass(a.status)}>{a.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
