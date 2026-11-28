"use client";

import React, { useEffect, useState } from "react";
import { Calendar, Clock, Copy, Send, AlertTriangle, CheckCircle } from "lucide-react";
import { ApiError, apiFetch, statusChipClass, unwrapList } from "@/lib/api";
import { UserProfile } from "@/lib/types";

interface Props {
  user: UserProfile;
}

function getWeekDates(mondayIso: string): string[] {
  const base = new Date(`${mondayIso}T00:00:00`);
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(base);
    d.setDate(base.getDate() + i);
    return d.toISOString().slice(0, 10);
  });
}

export function SchedulesAndShiftsModule({ user }: Props) {
  const canEditTemplates = user.permissions.includes("schedules.manage_templates");
  const canManageShifts = user.permissions.includes("schedules.manage_weekly_shifts");

  const [templates, setTemplates] = useState<any[]>([]);
  const [units, setUnits] = useState<any[]>([]);
  const [employees, setEmployees] = useState<any[]>([]);
  const [plans, setPlans] = useState<any[]>([]);
  const [assignments, setAssignments] = useState<any[]>([]);
  const [holidays, setHolidays] = useState<any[]>([]);

  const [weekStart, setWeekStart] = useState("2026-11-02");
  const [selectedUnit, setSelectedUnit] = useState("");
  const [copySourceWeek, setCopySourceWeek] = useState("2026-11-02");
  const [copyTargetWeek, setCopyTargetWeek] = useState("2026-11-16");

  // Single / Bulk Shift Assignment Form
  const [assignEmpId, setAssignEmpId] = useState("");
  const [assignDate, setAssignDate] = useState("2026-11-04");
  const [assignType, setAssignType] = useState("SHIFT");
  const [assignScheduleId, setAssignScheduleId] = useState("");
  const [assignNotes, setAssignNotes] = useState("");
  const [pendingConflictPayload, setPendingConflictPayload] = useState<any | null>(null);
  const [selectedRevisionLog, setSelectedRevisionLog] = useState<any[] | null>(null);

  const [editingTemplate, setEditingTemplate] = useState<any | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const weekDates = getWeekDates(weekStart);

  async function loadSchedulesData() {
    setError(null);
    try {
      const assignParams = new URLSearchParams({
        date_from: weekDates[0],
        date_to: weekDates[6],
        page_size: "500",
      });
      if (selectedUnit) assignParams.set("unit_id", selectedUnit);

      const empParams = new URLSearchParams({ page_size: "200" });
      if (selectedUnit) empParams.set("unit_subtree", selectedUnit);

      const [tplRes, unitRes, empRes, planRes, assignRes, holRes] = await Promise.all([
        apiFetch("/api/schedules/templates/"),
        apiFetch("/api/organization/units/?page_size=250"),
        apiFetch(`/api/organization/employees/?${empParams.toString()}`),
        apiFetch("/api/schedules/weekly-plans/"),
        apiFetch(`/api/schedules/weekly-assignments/?${assignParams.toString()}`),
        apiFetch("/api/schedules/holidays/"),
      ]);
      const tpls = unwrapList(tplRes);
      setTemplates(tpls);
      setUnits(unwrapList(unitRes));
      setEmployees(unwrapList(empRes));
      setPlans(unwrapList(planRes));
      setAssignments(unwrapList(assignRes));
      setHolidays(unwrapList(holRes));
      if (!assignScheduleId && tpls[0]) setAssignScheduleId(String(tpls[0].id));
    } catch (err: any) {
      setError(err?.message || "Failed to load schedule & shift data.");
    }
  }

  useEffect(() => {
    loadSchedulesData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [weekStart, selectedUnit]);

  async function submitShiftAssignment(confirmConflict = false) {
    setError(null);
    setMessage(null);
    try {
      await apiFetch("/api/schedules/weekly-assignments/", {
        method: "POST",
        body: JSON.stringify({
          employee: Number(assignEmpId),
          shift_date: assignDate,
          assignment_type: assignType,
          schedule: assignType === "REST_DAY" || assignType === "WEEKLY_OFF" ? null : Number(assignScheduleId),
          notes: assignNotes,
          confirm_conflict: confirmConflict,
        }),
      });
      setPendingConflictPayload(null);
      setMessage("Shift assignment saved with revision audit history.");
      await loadSchedulesData();
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 409 && err.data?.requires_confirmation) {
        setPendingConflictPayload(err.data);
      } else {
        setError(err?.message || "Could not save shift assignment.");
      }
    }
  }

  async function handleCopyWeek() {
    if (!selectedUnit) {
      setError("Select an Organizational Unit first to copy its weekly schedule.");
      return;
    }
    try {
      const res = await apiFetch("/api/schedules/weekly-plans/copy-week/", {
        method: "POST",
        body: JSON.stringify({
          organizational_unit: Number(selectedUnit),
          source_week_start: copySourceWeek,
          target_week_start: copyTargetWeek,
        }),
      });
      setMessage(`Copied ${res.copied_count} shift assignments from ${copySourceWeek} to ${copyTargetWeek}.`);
      setWeekStart(copyTargetWeek);
    } catch (err: any) {
      setError(err?.message || "Failed to copy weekly schedule.");
    }
  }

  async function handlePublishPlan(planId: number) {
    try {
      await apiFetch(`/api/schedules/weekly-plans/${planId}/publish/`, { method: "POST" });
      setMessage("Weekly shift schedule published & employee notifications dispatched.");
      await loadSchedulesData();
    } catch (err: any) {
      setError(err?.message || "Publish failed.");
    }
  }

  async function handleSubmitPlanApproval(planId: number) {
    try {
      await apiFetch(`/api/schedules/weekly-plans/${planId}/submit-approval/`, { method: "POST" });
      setMessage("Weekly shift plan submitted to supervisor/coordinator for approval.");
      await loadSchedulesData();
    } catch (err: any) {
      setError(err?.message || "Submission failed.");
    }
  }

  async function handleSaveTemplate(e: React.FormEvent) {
    e.preventDefault();
    if (!editingTemplate) return;
    try {
      await apiFetch(`/api/schedules/templates/${editingTemplate.id}/`, {
        method: "PATCH",
        body: JSON.stringify({
          earliest_arrival: editingTemplate.earliest_arrival,
          start_time: editingTemplate.start_time,
          end_time: editingTemplate.end_time,
          grace_minutes: Number(editingTemplate.grace_minutes),
        }),
      });
      setEditingTemplate(null);
      setMessage("Schedule template parameters updated.");
      await loadSchedulesData();
    } catch (err: any) {
      setError(err?.message || "Could not update schedule template.");
    }
  }

  // Index weekly assignments by `${empId}_${date}`
  const cellMap = new Map<string, any>();
  assignments.forEach((a) => {
    cellMap.set(`${a.employee}_${a.shift_date}`, a);
  });

  return (
    <div>
      <div className="notice-banner">
        <strong>TBC Schedule &amp; Broadcast Shift Management:</strong> Supports Normal Office Hours (Schedule D) alongside Morning (06:00–14:00), Afternoon/Evening (14:00–23:00), and Overnight (22:00–06:00 crossing midnight) shifts. Mid-week revisions retain prior days&apos; assignments and full change history.
      </div>

      {error && <div className="alert-error">{error}</div>}
      {message && <div className="alert-success">{message}</div>}

      {/* Configurable Schedule Templates A, B, C, D */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Clock size={18} color="#0b3d91" /> Institutional Schedule Templates (Configurable)
            </h3>
            <p className="md-card-subtitle">Authorized HR Administrators can configure arrival windows, grace periods, and departure times</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Code</th>
                <th>Schedule Name</th>
                <th>Earliest Arrival</th>
                <th>Start Time</th>
                <th>End Time</th>
                <th>Grace Period</th>
                <th>Crosses Midnight</th>
                {canEditTemplates && <th>Configure</th>}
              </tr>
            </thead>
            <tbody>
              {templates.map((t) => (
                <tr key={t.id}>
                  <td><code>{t.code}</code></td>
                  <td><strong>{t.name}</strong></td>
                  <td>{t.earliest_arrival ? t.earliest_arrival.slice(0, 5) : "--"}</td>
                  <td>{t.start_time.slice(0, 5)}</td>
                  <td>{t.end_time.slice(0, 5)}</td>
                  <td>{t.grace_minutes} mins</td>
                  <td>
                    {t.crosses_midnight ? (
                      <span className="chip chip-info">Overnight (Day N → N+1)</span>
                    ) : (
                      "Same Day"
                    )}
                  </td>
                  {canEditTemplates && (
                    <td>
                      <button className="btn btn-outlined btn-sm" onClick={() => setEditingTemplate({ ...t })}>
                        Edit Window
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Weekly Shift Calendar & Assignment Controls */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Calendar size={18} color="#0b3d91" /> Weekly Shift Calendar (Employee-by-Employee Grid)
            </h3>
            <p className="md-card-subtitle">Click any shift badge in the calendar to view who made each change</p>
          </div>
        </div>

        <div className="form-grid" style={{ marginBottom: 16 }}>
          <div className="field">
            <label>Select Week (Monday Start)</label>
            <input type="date" value={weekStart} onChange={(e) => setWeekStart(e.target.value)} />
          </div>
          <div className="field">
            <label>Filter Directorate / Section / Team</label>
            <select value={selectedUnit} onChange={(e) => setSelectedUnit(e.target.value)}>
              <option value="">All Authorized Units</option>
              {units.map((u) => (
                <option key={u.id} value={u.id}>{u.name}</option>
              ))}
            </select>
          </div>
          {canManageShifts && (
            <div className="field">
              <label>Copy Schedule From → To Week</label>
              <div style={{ display: "flex", gap: 6 }}>
                <input type="date" value={copySourceWeek} onChange={(e) => setCopySourceWeek(e.target.value)} />
                <input type="date" value={copyTargetWeek} onChange={(e) => setCopyTargetWeek(e.target.value)} />
                <button type="button" className="btn btn-tonal btn-sm" onClick={handleCopyWeek}>
                  <Copy size={13} /> Copy
                </button>
              </div>
            </div>
          )}
        </div>

        {canManageShifts && (
          <div style={{ background: "#f8fafc", padding: 14, borderRadius: 12, marginBottom: 16, border: "1px solid #e2e8f0" }}>
            <div style={{ fontWeight: 650, fontSize: 13, marginBottom: 10 }}>Assign / Revise Employee Shift or Rest Day</div>
            <div className="form-grid">
              <div className="field">
                <label>Employee</label>
                <select value={assignEmpId} onChange={(e) => setAssignEmpId(e.target.value)}>
                  <option value="">Select Employee...</option>
                  {employees.map((emp) => (
                    <option key={emp.id} value={emp.id}>{emp.full_name} ({emp.personnel_no})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Shift Date</label>
                <input type="date" value={assignDate} onChange={(e) => setAssignDate(e.target.value)} />
              </div>
              <div className="field">
                <label>Assignment Type</label>
                <select value={assignType} onChange={(e) => setAssignType(e.target.value)}>
                  <option value="SHIFT">Scheduled Shift</option>
                  <option value="TEMP_CHANGE">Temporary Shift Change</option>
                  <option value="REST_DAY">Rest Day</option>
                  <option value="WEEKLY_OFF">Weekly Off Day</option>
                </select>
              </div>
              {assignType !== "REST_DAY" && assignType !== "WEEKLY_OFF" && (
                <div className="field">
                  <label>Shift Schedule</label>
                  <select value={assignScheduleId} onChange={(e) => setAssignScheduleId(e.target.value)}>
                    {templates.map((t) => (
                      <option key={t.id} value={t.id}>{t.name}</option>
                    ))}
                  </select>
                </div>
              )}
              <div className="field">
                <label>Supervisor / Coordinator Note</label>
                <input value={assignNotes} onChange={(e) => setAssignNotes(e.target.value)} placeholder="Optional shift note..." />
              </div>
            </div>
            <div style={{ marginTop: 10 }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={!assignEmpId}
                onClick={() => submitShiftAssignment(false)}
              >
                Save Shift Assignment
              </button>
            </div>
          </div>
        )}

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Employee</th>
                {weekDates.map((d) => (
                  <th key={d}>{d.slice(5)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {employees.slice(0, 25).map((emp) => (
                <tr key={emp.id}>
                  <td>
                    <strong>{emp.full_name}</strong>
                    <div style={{ fontSize: 11, color: "#64748b" }}>Default: {emp.default_schedule_code || "--"}</div>
                  </td>
                  {weekDates.map((d) => {
                    const cell = cellMap.get(`${emp.id}_${d}`);
                    return (
                      <td key={d}>
                        {cell ? (
                          <button
                            type="button"
                            onClick={() => setSelectedRevisionLog(cell.change_log || [])}
                            style={{ border: "none", background: "none", padding: 0, cursor: "pointer" }}
                            title={`Rev #${cell.revision_number} by ${cell.updated_by_username || "system"}`}
                          >
                            <span className={statusChipClass(cell.assignment_type === "REST_DAY" ? "REST_DAY" : "PRESENT")}>
                              {cell.schedule_code || cell.assignment_type}
                            </span>
                          </button>
                        ) : (
                          <span style={{ fontSize: 11.5, color: "#94a3b8" }}>
                            {emp.default_schedule_code || "--"}
                          </span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Weekly Shift Plans Publishing Status + Holidays */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(400px, 1fr))", gap: 18 }}>
        <div className="md-card">
          <h3 className="md-card-title" style={{ marginBottom: 12 }}>Weekly Shift Plans &amp; Publishing</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Unit</th>
                  <th>Week Start</th>
                  <th>Status</th>
                  <th>Rev</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {plans.map((p) => (
                  <tr key={p.id}>
                    <td>{p.unit_name}</td>
                    <td>{p.week_start_date}</td>
                    <td><span className={statusChipClass(p.status)}>{p.status}</span></td>
                    <td>v{p.revision_number}</td>
                    <td style={{ display: "flex", gap: 6 }}>
                      {canManageShifts && (
                        <>
                          <button className="btn btn-outlined btn-sm" onClick={() => handleSubmitPlanApproval(p.id)}>
                            <Send size={12} /> Submit
                          </button>
                          <button className="btn btn-success btn-sm" onClick={() => handlePublishPlan(p.id)}>
                            <CheckCircle size={12} /> Publish
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="md-card">
          <h3 className="md-card-title" style={{ marginBottom: 12 }}>Configured Tanzania Public Holidays</h3>
          <div className="table-wrap" style={{ maxHeight: 280, overflowY: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Public Holiday</th>
                  <th>Scope</th>
                </tr>
              </thead>
              <tbody>
                {holidays.map((h) => (
                  <tr key={h.id}>
                    <td>{h.holiday_date}</td>
                    <td><strong>{h.name}</strong></td>
                    <td>{h.office_name}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Scheduling Conflict Confirmation Dialog */}
      {pendingConflictPayload && (
        <div className="modal-backdrop">
          <div className="modal-panel" style={{ maxWidth: 520 }}>
            <h3 style={{ marginTop: 0, color: "#b45309", display: "flex", alignItems: "center", gap: 8 }}>
              <AlertTriangle size={20} /> Scheduling Conflict Confirmation Required
            </h3>
            <p style={{ fontSize: 13 }}>
              The requested shift creates the following turnaround or approved-activity conflict(s):
            </p>
            <ul style={{ fontSize: 13, color: "#7c2d12", background: "#fef3c7", padding: "12px 28px", borderRadius: 10 }}>
              {(pendingConflictPayload.conflicts || []).map((c: any, idx: number) => (
                <li key={idx} style={{ marginBottom: 6 }}>{c.message}</li>
              ))}
            </ul>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 16 }}>
              <button className="btn btn-outlined" onClick={() => setPendingConflictPayload(null)}>Cancel</button>
              <button className="btn btn-danger" onClick={() => submitShiftAssignment(true)}>
                Confirm &amp; Override Conflict
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Shift Revision Log Modal */}
      {selectedRevisionLog && (
        <div className="modal-backdrop">
          <div className="modal-panel" style={{ maxWidth: 520 }}>
            <h3 style={{ marginTop: 0 }}>Shift Assignment Audit &amp; Revision History</h3>
            <div className="table-wrap" style={{ marginBottom: 14 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Changed By</th>
                    <th>Previous</th>
                    <th>New</th>
                  </tr>
                </thead>
                <tbody>
                  {selectedRevisionLog.map((entry, idx) => (
                    <tr key={idx}>
                      <td>{entry.timestamp?.slice(0, 19).replace("T", " ")}</td>
                      <td><code>{entry.actor}</code></td>
                      <td>{entry.previous_schedule || entry.previous_type || "--"}</td>
                      <td><strong>{entry.new_schedule || entry.new_type}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button className="btn btn-outlined" onClick={() => setSelectedRevisionLog(null)}>Close</button>
          </div>
        </div>
      )}

      {/* Edit Schedule Template Modal */}
      {editingTemplate && (
        <div className="modal-backdrop">
          <form className="modal-panel" onSubmit={handleSaveTemplate} style={{ maxWidth: 460 }}>
            <h3 style={{ marginTop: 0 }}>Configure {editingTemplate.name}</h3>
            <div className="form-grid" style={{ marginBottom: 16 }}>
              <div className="field">
                <label>Earliest Permitted Arrival</label>
                <input
                  type="time"
                  value={editingTemplate.earliest_arrival ? editingTemplate.earliest_arrival.slice(0, 5) : ""}
                  onChange={(e) => setEditingTemplate({ ...editingTemplate, earliest_arrival: e.target.value })}
                />
              </div>
              <div className="field">
                <label>Standard Start Time</label>
                <input
                  type="time"
                  value={editingTemplate.start_time.slice(0, 5)}
                  onChange={(e) => setEditingTemplate({ ...editingTemplate, start_time: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Expected End Time</label>
                <input
                  type="time"
                  value={editingTemplate.end_time.slice(0, 5)}
                  onChange={(e) => setEditingTemplate({ ...editingTemplate, end_time: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>Arrival Grace Period (Minutes)</label>
                <input
                  type="number"
                  min={0}
                  max={180}
                  value={editingTemplate.grace_minutes}
                  onChange={(e) => setEditingTemplate({ ...editingTemplate, grace_minutes: e.target.value })}
                  required
                />
              </div>
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn btn-outlined" onClick={() => setEditingTemplate(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Save Configuration</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
