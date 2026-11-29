"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Calendar, Clock, Copy, Send, AlertTriangle, CheckCircle, History } from "lucide-react";
import { ApiError, apiFetch, statusChipClass, unwrapList } from "@/lib/api";
import { UserProfile } from "@/lib/types";
import { TablePagination, useClientPagination } from "@/components/TablePagination";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function formatWorkingDays(days: number[] | undefined): string {
  const sorted = Array.from(new Set((days || []).map(Number))).sort((a, b) => a - b);
  if (sorted.length === 7) return "Mon – Sun (All 7 Days)";
  if (sorted.join(",") === "0,1,2,3,4") return "Mon – Fri (Sat/Sun Rest)";
  if (sorted.join(",") === "0,1,2,3,4,5") return "Mon – Sat (Sun Rest)";
  if (sorted.join(",") === "0,1,2,3,4,6") return "Mon – Fri & Sun (Sat Rest)";
  if (sorted.join(",") === "5,6") return "Sat & Sun (Weekend)";
  return sorted.map((d) => DAY_NAMES[d] || String(d)).join(", ") || "Rostered";
}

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

function enumerateDateRange(startIso: string, endIso: string): string[] {
  const s = new Date(`${startIso}T00:00:00`);
  const e = new Date(`${endIso}T00:00:00`);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime()) || e < s) return [startIso];
  const out: string[] = [];
  const cur = new Date(s);
  while (cur <= e && out.length < 31) {
    out.push(cur.toISOString().slice(0, 10));
    cur.setDate(cur.getDate() + 1);
  }
  return out;
}

export function SchedulesAndShiftsModule({ user }: Props) {
  const canEditTemplates = user.permissions.includes("schedules.manage_templates");
  const canManageShifts = user.permissions.includes("schedules.manage_weekly_shifts");
  const canAssignBaseSchedule =
    canEditTemplates ||
    canManageShifts ||
    user.permissions.includes("hr.manage_employees");

  const [templates, setTemplates] = useState<any[]>([]);
  const [units, setUnits] = useState<any[]>([]);
  const [employees, setEmployees] = useState<any[]>([]);
  const [plans, setPlans] = useState<any[]>([]);
  const [assignments, setAssignments] = useState<any[]>([]);
  const [scheduleHistory, setScheduleHistory] = useState<any[]>([]);
  const [holidays, setHolidays] = useState<any[]>([]);

  const [weekStart, setWeekStart] = useState("2026-11-02");
  const [rosterSearch, setRosterSearch] = useState("");
  const [selectedUnit, setSelectedUnit] = useState("");
  const [copySourceWeek, setCopySourceWeek] = useState("2026-11-02");
  const [copyTargetWeek, setCopyTargetWeek] = useState("2026-11-16");

  // Single / Multi-Day Shift or Rest-Day Assignment Form
  const [assignEmpId, setAssignEmpId] = useState("");
  const [assignDate, setAssignDate] = useState("2026-11-04");
  const [assignEndDate, setAssignEndDate] = useState("2026-11-04");
  const [assignType, setAssignType] = useState("SHIFT");
  const [assignScheduleId, setAssignScheduleId] = useState("");
  const [assignNotes, setAssignNotes] = useState("");
  const [pendingConflictPayload, setPendingConflictPayload] = useState<any | null>(null);
  const [selectedRevisionLog, setSelectedRevisionLog] = useState<any[] | null>(null);

  // Effective-Dated Historical Base Schedule Change Form
  const [histEmpId, setHistEmpId] = useState("");
  const [histSchedId, setHistSchedId] = useState("");
  const [histEffectiveFrom, setHistEffectiveFrom] = useState("2026-11-11");
  const [histReason, setHistReason] = useState("Operational rotation / effective-dated schedule change");
  const [historyFilterEmp, setHistoryFilterEmp] = useState("");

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

      const histParams = new URLSearchParams({ page_size: "200" });
      if (historyFilterEmp) histParams.set("employee", historyFilterEmp);

      const [tplRes, unitRes, empRes, planRes, assignRes, histRes, holRes] = await Promise.all([
        apiFetch("/api/schedules/templates/"),
        apiFetch("/api/organization/units/?page_size=250"),
        apiFetch(`/api/organization/employees/?${empParams.toString()}`),
        apiFetch("/api/schedules/weekly-plans/"),
        apiFetch(`/api/schedules/weekly-assignments/?${assignParams.toString()}`),
        apiFetch(`/api/schedules/employee-assignments/?${histParams.toString()}`),
        apiFetch("/api/schedules/holidays/"),
      ]);
      const tpls = unwrapList(tplRes);
      const emps = unwrapList(empRes);
      setTemplates(tpls);
      setUnits(unwrapList(unitRes));
      setEmployees(emps);
      setPlans(unwrapList(planRes));
      setAssignments(unwrapList(assignRes));
      setScheduleHistory(unwrapList(histRes));
      setHolidays(unwrapList(holRes));
      if (!assignScheduleId && tpls[0]) setAssignScheduleId(String(tpls[0].id));
      if (!histSchedId && tpls[0]) setHistSchedId(String(tpls[0].id));
      if (!histEmpId && emps[0]) setHistEmpId(String(emps[0].id));
    } catch (err: any) {
      setError(err?.message || "Failed to load schedule & shift data.");
    }
  }

  useEffect(() => {
    loadSchedulesData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [weekStart, selectedUnit, historyFilterEmp]);

  async function submitShiftAssignment(confirmConflict = false) {
    setError(null);
    setMessage(null);
    const dates = enumerateDateRange(assignDate, assignEndDate || assignDate);
    try {
      if (dates.length === 1) {
        await apiFetch("/api/schedules/weekly-assignments/", {
          method: "POST",
          body: JSON.stringify({
            employee: Number(assignEmpId),
            shift_date: dates[0],
            assignment_type: assignType,
            schedule: assignType === "REST_DAY" || assignType === "WEEKLY_OFF" ? null : Number(assignScheduleId),
            notes: assignNotes,
            confirm_conflict: confirmConflict,
          }),
        });
      } else {
        await apiFetch("/api/schedules/weekly-assignments/bulk-assign/", {
          method: "POST",
          body: JSON.stringify({
            employees: [Number(assignEmpId)],
            dates,
            assignment_type: assignType,
            schedule: assignType === "REST_DAY" || assignType === "WEEKLY_OFF" ? null : Number(assignScheduleId),
            notes: assignNotes,
            confirm_conflict: confirmConflict,
          }),
        });
      }
      setPendingConflictPayload(null);
      setMessage(
        `Saved ${dates.length} day(s) of shift/rest-day assignment with preserved revision history.`
      );
      await loadSchedulesData();
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 409 && err.data?.requires_confirmation) {
        setPendingConflictPayload(err.data);
      } else {
        setError(err?.message || "Could not save shift assignment.");
      }
    }
  }

  async function handleAssignHistoricalSchedule(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    try {
      await apiFetch("/api/schedules/employee-assignments/", {
        method: "POST",
        body: JSON.stringify({
          employee: Number(histEmpId),
          schedule: Number(histSchedId),
          effective_from: histEffectiveFrom,
          reason: histReason,
        }),
      });
      setMessage(
        `Effective-dated schedule change recorded from ${histEffectiveFrom}. Earlier historical schedules remain intact.`
      );
      await loadSchedulesData();
    } catch (err: any) {
      setError(err?.message || "Failed to record effective-dated schedule change.");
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
          working_days: Array.isArray(editingTemplate.working_days)
            ? [...editingTemplate.working_days].sort((a: number, b: number) => a - b)
            : [0, 1, 2, 3, 4],
        }),
      });
      setEditingTemplate(null);
      setMessage("Schedule template parameters and working days updated.");
      await loadSchedulesData();
    } catch (err: any) {
      setError(err?.message || "Could not update schedule template.");
    }
  }

  // Index weekly assignments by `${empId}_${date}` and templates by code
  const cellMap = new Map<string, any>();
  assignments.forEach((a) => {
    cellMap.set(`${a.employee}_${a.shift_date}`, a);
  });
  const templateByCode = useMemo(() => {
    const map = new Map<string, any>();
    templates.forEach((t) => map.set(t.code, t));
    return map;
  }, [templates]);

  const filteredRosterEmployees = useMemo(() => {
    const q = rosterSearch.trim().toLowerCase();
    if (!q) return employees;
    return employees.filter(
      (emp) =>
        String(emp.full_name || "").toLowerCase().includes(q) ||
        String(emp.personnel_no || "").toLowerCase().includes(q) ||
        String(emp.default_schedule_code || "").toLowerCase().includes(q)
    );
  }, [employees, rosterSearch]);

  const rosterPagination = useClientPagination(filteredRosterEmployees, 25);
  const historyPagination = useClientPagination(scheduleHistory, 25);

  return (
    <div>
      <div className="notice-banner">
        <strong>TBC Schedule &amp; Broadcast Shift Management:</strong> Supports Normal Monday–Friday (Schedule D), Monday–Saturday (Schedule E), Monday–Friday &amp; Sunday (Schedule F), 7-Day Continuous (Schedule G), Morning (06:00–14:00), Afternoon/Evening (14:00–23:00), Overnight Shifts (22:00–06:00), and automatic biometric attendance recognition whenever staff report to work on Saturday, Sunday, or both.
      </div>

      {error && <div className="alert-error">{error}</div>}
      {message && <div className="alert-success">{message}</div>}

      {/* Configurable Schedule Templates A, B, C, D */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Clock size={18} color="#0b3d91" /> Institutional Schedule Templates (Normal Mon–Fri &amp; Broadcast Shifts)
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
                <th>Working Days</th>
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
                  <td>{formatWorkingDays(t.working_days)}</td>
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
              <Calendar size={18} color="#0b3d91" /> Weekly Shift Calendar, Overnight Shifts &amp; Rest Days
            </h3>
            <p className="md-card-subtitle">Click any shift or rest-day badge in the calendar to inspect its full revision history</p>
          </div>
        </div>

        <div className="form-grid" style={{ marginBottom: 16 }}>
          <div className="field">
            <label>Select Week (Monday Start)</label>
            <input type="date" value={weekStart} onChange={(e) => setWeekStart(e.target.value)} />
          </div>
          <div className="field">
            <label>Filter Directorate / Section / Operational Team</label>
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
            <div style={{ fontWeight: 650, fontSize: 13, marginBottom: 10 }}>
              Assign / Revise Weekly Shift, Overnight Shift, or Rest Day (Single Day or Date Range)
            </div>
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
                <label>From Date</label>
                <input
                  type="date"
                  value={assignDate}
                  onChange={(e) => {
                    setAssignDate(e.target.value);
                    if (assignEndDate < e.target.value) setAssignEndDate(e.target.value);
                  }}
                />
              </div>
              <div className="field">
                <label>To Date (Same day or range)</label>
                <input type="date" value={assignEndDate} onChange={(e) => setAssignEndDate(e.target.value)} />
              </div>
              <div className="field">
                <label>Assignment Type</label>
                <select value={assignType} onChange={(e) => setAssignType(e.target.value)}>
                  <option value="SHIFT">Scheduled Shift (Morning / Afternoon / Overnight / Office)</option>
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
                Save Shift / Rest Day Assignment
              </button>
            </div>
          </div>
        )}

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, marginBottom: 10, flexWrap: "wrap" }}>
          <div style={{ fontSize: 12.5, color: "#64748b" }}>
            Showing weekly schedule &amp; shift matrix ({filteredRosterEmployees.length} employees)
          </div>
          <input
            type="text"
            placeholder="Search employee name, personnel no., or schedule..."
            value={rosterSearch}
            onChange={(e) => {
              setRosterSearch(e.target.value);
              rosterPagination.setPage(1);
            }}
            style={{ minWidth: 260, padding: "6px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
          />
        </div>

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
              {rosterPagination.pagedItems.map((emp) => (
                <tr key={emp.id}>
                  <td>
                    <strong>{emp.full_name}</strong>
                    <div style={{ fontSize: 11, color: "#64748b" }}>
                      <code>{emp.personnel_no}</code> • Base: {emp.default_schedule_code || "--"}
                    </div>
                  </td>
                  {weekDates.map((d) => {
                    const cell = cellMap.get(`${emp.id}_${d}`);
                    const jsDow = new Date(`${d}T00:00:00`).getDay();
                    const pyWeekday = (jsDow + 6) % 7;
                    const baseSched = emp.default_schedule_code
                      ? templateByCode.get(emp.default_schedule_code)
                      : null;
                    const activeDays: number[] = baseSched?.working_days || [0, 1, 2, 3, 4];
                    const isBaseRest = !cell && Boolean(baseSched) && !activeDays.includes(pyWeekday);
                    return (
                      <td key={d}>
                        {cell ? (
                          <button
                            type="button"
                            onClick={() => setSelectedRevisionLog(cell.change_log || [])}
                            style={{ border: "none", background: "none", padding: 0, cursor: "pointer" }}
                            title={`Rev #${cell.revision_number} by ${cell.updated_by_username || "system"}`}
                          >
                            <span
                              className={statusChipClass(
                                cell.assignment_type === "REST_DAY" || cell.assignment_type === "WEEKLY_OFF"
                                  ? "REST_DAY"
                                  : "PRESENT"
                              )}
                            >
                              {cell.schedule_code || cell.assignment_type}
                            </span>
                          </button>
                        ) : isBaseRest ? (
                          <span className="chip chip-neutral" title="Scheduled Rest Day (Biometric punches still count if worked)">
                            REST
                          </span>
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
        <TablePagination
          totalCount={rosterPagination.totalCount}
          page={rosterPagination.page}
          pageSize={rosterPagination.pageSize}
          onPageChange={rosterPagination.setPage}
          onPageSizeChange={rosterPagination.setPageSize}
          itemLabel="employees"
        />
      </div>

      {/* Effective-Dated Base Schedule Assignment & Historical Schedule Changes */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <History size={18} color="#0b3d91" /> Effective-Dated Employee Schedule Changes &amp; Historical Ledger
            </h3>
            <p className="md-card-subtitle">
              Changing an employee&apos;s base schedule closes their prior schedule on <code>effective_from - 1 day</code> so previous attendance days are never overwritten or deleted
            </p>
          </div>
          <select
            value={historyFilterEmp}
            onChange={(e) => setHistoryFilterEmp(e.target.value)}
            style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
          >
            <option value="">All Employees in Scope</option>
            {employees.map((e) => (
              <option key={e.id} value={e.id}>{e.full_name} ({e.personnel_no})</option>
            ))}
          </select>
        </div>

        {canAssignBaseSchedule && (
          <form
            onSubmit={handleAssignHistoricalSchedule}
            style={{ background: "#f8fafc", padding: 14, borderRadius: 12, marginBottom: 16, border: "1px solid #e2e8f0" }}
          >
            <div style={{ fontWeight: 650, fontSize: 13, marginBottom: 10 }}>
              Record Effective-Dated Schedule Change (Preserves Previous Schedule History)
            </div>
            <div className="form-grid" style={{ marginBottom: 10 }}>
              <div className="field">
                <label>Employee</label>
                <select value={histEmpId} onChange={(e) => setHistEmpId(e.target.value)} required>
                  {employees.map((emp) => (
                    <option key={emp.id} value={emp.id}>{emp.full_name} ({emp.personnel_no})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>New Base Schedule</label>
                <select value={histSchedId} onChange={(e) => setHistSchedId(e.target.value)} required>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>{t.name} ({t.code})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Effective From Date</label>
                <input
                  type="date"
                  value={histEffectiveFrom}
                  onChange={(e) => setHistEffectiveFrom(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label>Change Reason</label>
                <input
                  value={histReason}
                  onChange={(e) => setHistReason(e.target.value)}
                  placeholder="Reason for schedule change..."
                  required
                />
              </div>
            </div>
            <button type="submit" className="btn btn-primary btn-sm">
              Apply Effective-Dated Schedule Change
            </button>
          </form>
        )}

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Employee</th>
                <th>Schedule</th>
                <th>Effective From</th>
                <th>Effective To</th>
                <th>Status</th>
                <th>Reason</th>
                <th>Assigned By</th>
              </tr>
            </thead>
            <tbody>
              {historyPagination.pagedItems.map((sh) => (
                <tr key={sh.id}>
                  <td>
                    <strong>{sh.employee_name}</strong>
                    <div style={{ fontSize: 11, color: "#64748b" }}><code>{sh.personnel_no}</code></div>
                  </td>
                  <td><strong>{sh.schedule_name}</strong> (<code>{sh.schedule_code}</code>)</td>
                  <td>{sh.effective_from}</td>
                  <td>{sh.effective_to || "Active / Ongoing"}</td>
                  <td>
                    {sh.effective_to ? (
                      <span className="chip chip-neutral">Historical (Preserved)</span>
                    ) : (
                      <span className="chip chip-success">Active</span>
                    )}
                  </td>
                  <td>{sh.reason || "--"}</td>
                  <td>{sh.assigned_by_username || "system"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <TablePagination
          totalCount={historyPagination.totalCount}
          page={historyPagination.page}
          pageSize={historyPagination.pageSize}
          onPageChange={historyPagination.setPage}
          onPageSizeChange={historyPagination.setPageSize}
          itemLabel="schedule records"
        />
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
            <div className="field" style={{ marginBottom: 16 }}>
              <label>Scheduled Working Days (Support Saturday, Sunday, or Both)</label>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 6 }}>
                {DAY_NAMES.map((dayLabel, idx) => {
                  const selected = (editingTemplate.working_days || []).includes(idx);
                  return (
                    <label
                      key={dayLabel}
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 5,
                        padding: "5px 10px",
                        borderRadius: 8,
                        border: selected ? "1px solid #0b3d91" : "1px solid #cbd5e1",
                        background: selected ? "#eff6ff" : "#fff",
                        fontSize: 12.5,
                        fontWeight: selected ? 600 : 400,
                        cursor: "pointer",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={selected}
                        onChange={(e) => {
                          const cur: number[] = editingTemplate.working_days || [];
                          const next = e.target.checked
                            ? Array.from(new Set([...cur, idx]))
                            : cur.filter((d) => d !== idx);
                          setEditingTemplate({ ...editingTemplate, working_days: next });
                        }}
                      />
                      {dayLabel}
                    </label>
                  );
                })}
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
