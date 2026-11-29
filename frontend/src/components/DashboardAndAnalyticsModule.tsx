"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
  CartesianGrid,
  Legend,
} from "recharts";
import { Building2, Filter, RefreshCw, Users, Eye } from "lucide-react";
import { apiFetch, statusChipClass, unwrapList } from "@/lib/api";
import { UserProfile } from "@/lib/types";
import { TablePagination, useClientPagination } from "@/components/TablePagination";

interface Props {
  user: UserProfile;
  mode: "dashboard" | "analytics";
  initialUnitId?: number | null;
  onInspectEmployee: (employeeId: number) => void;
}

export function DashboardAndAnalyticsModule({
  user,
  mode,
  initialUnitId = null,
  onInspectEmployee,
}: Props) {
  const canViewAnalytics =
    user.permissions.includes("analytics.view_institutional") ||
    user.permissions.includes("analytics.view_scoped");

  const [year, setYear] = useState<number>(2026);
  const [month, setMonth] = useState<number>(11);
  const [periodBootstrapped, setPeriodBootstrapped] = useState<boolean>(false);
  const [availablePeriods, setAvailablePeriods] = useState<any[]>([]);
  const [officeId, setOfficeId] = useState<string>("");
  const [unitId, setUnitId] = useState<string>(initialUnitId ? String(initialUnitId) : "");
  const [scheduleId, setScheduleId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [reviewFilter, setReviewFilter] = useState<string>("");
  const [employeeSearch, setEmployeeSearch] = useState<string>("");
  const [selectedMetric, setSelectedMetric] = useState<string>("all");

  const [offices, setOffices] = useState<any[]>([]);
  const [units, setUnits] = useState<any[]>([]);
  const [schedules, setSchedules] = useState<any[]>([]);

  const [overview, setOverview] = useState<any>(null);
  const [selfProfile, setSelfProfile] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialUnitId) setUnitId(String(initialUnitId));
  }, [initialUnitId]);

  useEffect(() => {
    async function loadReferenceData() {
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
        const pList = periodRes?.periods || [];
        setAvailablePeriods(pList);
        if (periodRes?.latest) {
          setYear(periodRes.latest.year);
          setMonth(periodRes.latest.month);
        }
      } catch {
        // Non-blocking reference fetch
      } finally {
        setPeriodBootstrapped(true);
      }
    }
    loadReferenceData();
  }, []);

  async function loadAnalytics() {
    setLoading(true);
    setError(null);
    try {
      if (canViewAnalytics) {
        const params = new URLSearchParams({
          year: String(year),
          month: String(month),
          metric: selectedMetric,
        });
        if (officeId) params.set("office_id", officeId);
        if (unitId) params.set("unit_id", unitId);
        if (scheduleId) params.set("schedule_id", scheduleId);
        if (statusFilter) params.set("attendance_status", statusFilter);
        if (reviewFilter) params.set("hr_review_status", reviewFilter);

        const data = await apiFetch(`/api/analytics/overview/?${params.toString()}`);
        setOverview(data);
      } else if (user.employee_id) {
        const prof = await apiFetch(
          `/api/operations/employee-profile/${user.employee_id}/?year=${year}&month=${month}`
        );
        setSelfProfile(prof);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to load attendance data.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!periodBootstrapped) return;
    loadAnalytics();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [periodBootstrapped, year, month, officeId, unitId, scheduleId, statusFilter, reviewFilter, selectedMetric]);

  const filteredDrilldownEmployees = useMemo(() => {
    const raw: any[] = overview?.drilldown_employees || [];
    const q = employeeSearch.trim().toLowerCase();
    if (!q) return raw;
    return raw.filter(
      (emp) =>
        String(emp.personnel_no || "").toLowerCase().includes(q) ||
        String(emp.full_name || "").toLowerCase().includes(q) ||
        String(emp.unit_name || "").toLowerCase().includes(q) ||
        String(emp.office_name || "").toLowerCase().includes(q)
    );
  }, [overview?.drilldown_employees, employeeSearch]);

  const drilldownPagination = useClientPagination(filteredDrilldownEmployees, 25);

  if (!canViewAnalytics) {
    // Self-service personal dashboard for individual employees
    const ms = selfProfile?.monthly_summary || {};
    const sb = ms.status_breakdown || {};
    return (
      <div>
        <div className="notice-banner">
          <strong>Personal Employee Attendance Workspace</strong> — Viewing your personal schedule, biometric records, approved duties, and verification status for {year}-{String(month).padStart(2, "0")}.
        </div>
        <div style={{ display: "flex", gap: 12, marginBottom: 16 }}>
          <select value={year} onChange={(e) => setYear(Number(e.target.value))} style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid #cbd5e1" }}>
            {Array.from({ length: 11 }, (_, idx) => 2030 - idx).map((yr) => (
              <option key={yr} value={yr}>{yr}</option>
            ))}
          </select>
          <select value={month} onChange={(e) => setMonth(Number(e.target.value))} style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid #cbd5e1" }}>
            {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
              <option key={m} value={m}>Month {m}</option>
            ))}
          </select>
        </div>
        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">Personnel No.</div>
            <div className="kpi-value" style={{ fontSize: 20 }}>{selfProfile?.employee?.personnel_no || user.personnel_no || "--"}</div>
            <div className="kpi-footnote">{selfProfile?.employee?.office_name}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">On-Time / Present Days</div>
            <div className="kpi-value">{(sb.ON_TIME || 0) + (sb.PRESENT || 0)}</div>
            <div className="kpi-footnote">Assigned: {selfProfile?.employee?.default_schedule_name}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Official Duty &amp; Leave Days</div>
            <div className="kpi-value">{(sb.OFFICIAL_DUTY || 0) + (sb.APPROVED_LEAVE || 0)}</div>
            <div className="kpi-footnote">Approved institutional activities</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Items Requiring Explanation</div>
            <div className="kpi-value">{selfProfile?.anomalies?.length || 0}</div>
            <div className="kpi-footnote">Identical / missing punches</div>
          </div>
        </div>
        <div className="md-card">
          <h3 className="md-card-title" style={{ marginBottom: 12 }}>My Daily Attendance Records</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Assigned Schedule</th>
                  <th>First Check In</th>
                  <th>Last Check Out</th>
                  <th>Calculated Status</th>
                  <th>Biometric Quality</th>
                  <th>Review Status</th>
                </tr>
              </thead>
              <tbody>
                {(selfProfile?.daily_records || []).map((r: any) => (
                  <tr key={r.id}>
                    <td>{r.attendance_date}</td>
                    <td>{r.schedule_name || "--"}</td>
                    <td>{r.first_check_in ? r.first_check_in.slice(0, 5) : "--"}</td>
                    <td>{r.last_check_out ? r.last_check_out.slice(0, 5) : "--"}</td>
                    <td><span className={statusChipClass(r.attendance_status)}>{r.attendance_status}</span></td>
                    <td><span className={statusChipClass(r.biometric_quality)}>{r.biometric_quality}</span></td>
                    <td><span className={statusChipClass(r.hr_review_status)}>{r.hr_review_status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    );
  }

  const kpis = overview?.kpis || {};
  const kpiCards = [
    { key: "all", label: "Total Assigned Employees", val: kpis.total_assigned_employees ?? 0, sub: "Distinct staff (no double-counting)" },
    { key: "scheduled", label: "Employees Scheduled", val: kpis.employees_scheduled ?? 0, sub: "Active schedules in period" },
    { key: "with_biometric", label: "Biometric Records Received", val: kpis.biometric_records_received ?? 0, sub: `${kpis.employees_with_biometric_records ?? 0} distinct employees scanned` },
    { key: "complete", label: "Complete Biometric Records", val: kpis.employees_with_complete_records ?? 0, sub: "Valid check-in & check-out pairs" },
    { key: "incomplete", label: "Incomplete / Identical Scans", val: kpis.employees_with_incomplete_records ?? 0, sub: "Data-quality verification needed" },
    { key: "official_duty", label: "Employees on Official Duty", val: kpis.employees_on_official_duty ?? 0, sub: "OB, field reporting & regional travel" },
    { key: "approved_leave", label: "Employees on Approved Leave", val: kpis.employees_on_approved_leave ?? 0, sub: "Annual, sick, training & permission" },
    { key: "shifts", label: "Assigned to Broadcast Shifts", val: kpis.employees_assigned_to_shifts ?? 0, sub: "Morning, Afternoon & Overnight" },
    { key: "pending_verification", label: "Pending HR Verification", val: kpis.employees_with_pending_verification ?? 0, sub: "Click to inspect underlying cases" },
  ];

  return (
    <div>
      <div className="notice-banner">
        <strong>Analytical Separation Principle:</strong> {overview?.methodology_note || "TBC-AIHRMS strictly separates Attendance Compliance, Biometric Capture Quality, and HR Verification Status. Click any statistic or chart bar below to inspect the underlying employees."}
      </div>

      {/* Multi-Dimensional Filter Bar */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 650, fontSize: 14 }}>
            <Filter size={16} color="#0b3d91" />
            {mode === "dashboard" ? "Institutional Overview Filters" : "Multi-Level Organizational Drill-Down Filters"}
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            {(unitId || officeId || scheduleId || statusFilter || reviewFilter || selectedMetric !== "all") && (
              <button
                className="btn btn-outlined btn-sm"
                onClick={() => {
                  setUnitId("");
                  setOfficeId("");
                  setScheduleId("");
                  setStatusFilter("");
                  setReviewFilter("");
                  setSelectedMetric("all");
                }}
              >
                Reset Filters
              </button>
            )}
            <button className="btn btn-tonal btn-sm" onClick={loadAnalytics}>
              <RefreshCw size={13} /> Refresh
            </button>
          </div>
        </div>

        {availablePeriods.length > 0 && (
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              gap: 8,
              marginBottom: 14,
              padding: "8px 12px",
              background: "#f8fafc",
              borderRadius: 10,
              border: "1px solid #e2e8f0",
            }}
          >
            <span style={{ fontSize: 12, fontWeight: 700, color: "#0b3d91" }}>
              Loaded Biometric Periods:
            </span>
            {availablePeriods.map((p) => {
              const active = p.year === year && p.month === month;
              return (
                <button
                  key={`${p.year}-${p.month}-${p.report_id}`}
                  type="button"
                  className={`btn btn-sm ${active ? "btn-primary" : "btn-outlined"}`}
                  onClick={() => {
                    setYear(p.year);
                    setMonth(p.month);
                  }}
                >
                  {p.year}-{String(p.month).padStart(2, "0")} ({p.rows_extracted} rows)
                </button>
              );
            })}
          </div>
        )}

        <div className="form-grid">
          <div className="field">
            <label>Reporting Year</label>
            <select value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {Array.from({ length: 11 }, (_, idx) => 2030 - idx).map((yr) => (
                <option key={yr} value={yr}>{yr}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Reporting Month</label>
            <select value={month} onChange={(e) => setMonth(Number(e.target.value))}>
              {[
                [1, "January"], [2, "February"], [3, "March"], [4, "April"],
                [5, "May"], [6, "June"], [7, "July"], [8, "August"],
                [9, "September"], [10, "October"], [11, "November"], [12, "December"],
              ].map(([num, label]) => (
                <option key={num} value={num}>{label}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Office Location</label>
            <select value={officeId} onChange={(e) => setOfficeId(e.target.value)}>
              <option value="">Mikocheni &amp; Tazara (Consolidated)</option>
              {offices.map((o) => (
                <option key={o.id} value={o.id}>{o.name}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>Directorate / Unit / Section / Team</label>
            <select value={unitId} onChange={(e) => setUnitId(e.target.value)}>
              <option value="">Entire Authorized Institution</option>
              {units.map((u) => (
                <option key={u.id} value={u.id}>
                  [{u.unit_type}] {u.name} {!u.is_official_organogram ? "(Operational)" : ""}
                </option>
              ))}
            </select>
          </div>
          {mode === "analytics" && (
            <>
              <div className="field">
                <label>Schedule Template</label>
                <select value={scheduleId} onChange={(e) => setScheduleId(e.target.value)}>
                  <option value="">All Schedules</option>
                  {schedules.map((s) => (
                    <option key={s.id} value={s.id}>{s.name}</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Calculated Status</label>
                <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                  <option value="">All Statuses</option>
                  <option value="ON_TIME">On Time</option>
                  <option value="LATE">Late</option>
                  <option value="EARLY_DEPARTURE">Early Departure</option>
                  <option value="IDENTICAL_TIMESTAMPS">Identical Timestamps</option>
                  <option value="MISSING_CHECK_OUT">Missing Check-Out</option>
                  <option value="NO_BIOMETRIC_RECORD">No Biometric Record</option>
                  <option value="OFFICIAL_DUTY">Official Duty</option>
                  <option value="APPROVED_LEAVE">Approved Leave</option>
                </select>
              </div>
              <div className="field">
                <label>HR Review Status</label>
                <select value={reviewFilter} onChange={(e) => setReviewFilter(e.target.value)}>
                  <option value="">All Review States</option>
                  <option value="PENDING_HR_VERIFICATION">Pending HR Verification</option>
                  <option value="EXPLANATION_SUBMITTED">Explanation Submitted</option>
                  <option value="VERIFIED_RESOLVED">Verified &amp; Resolved</option>
                </select>
              </div>
            </>
          )}
        </div>
      </div>

      {error && <div className="alert-error">{error}</div>}

      {/* Selected Organizational Unit Banner + Unit Leader Attendance */}
      {overview?.selected_unit && (
        <div className="md-card" style={{ marginBottom: 20, borderLeft: "4px solid #0b3d91" }}>
          <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <span className="chip chip-info">{overview.selected_unit.unit_type}</span>
                <span className={overview.selected_unit.is_official_organogram ? "chip chip-success" : "chip chip-warning"}>
                  {overview.selected_unit.is_official_organogram ? "Official Organogram Unit" : "Operational Subdivision"}
                </span>
                {overview.selected_unit.parent_id && (
                  <button
                    className="btn btn-outlined btn-sm"
                    onClick={() => setUnitId(String(overview.selected_unit.parent_id))}
                  >
                    ↑ Up to {overview.selected_unit.parent_name}
                  </button>
                )}
              </div>
              <h2 style={{ margin: "6px 0 2px", fontSize: 19 }}>{overview.selected_unit.name}</h2>
            </div>

            {overview.selected_unit.leader && (
              <div
                style={{
                  background: "#f8fafc",
                  border: "1px solid #e2e8f0",
                  borderRadius: 12,
                  padding: "10px 14px",
                  fontSize: 12.5,
                }}
              >
                <div style={{ fontWeight: 700, color: "#0b3d91" }}>
                  Unit Head: {overview.selected_unit.leader.full_name} ({overview.selected_unit.leader.personnel_no})
                </div>
                <div style={{ color: "#475569", marginTop: 2 }}>
                  On-Time: <strong>{overview.selected_unit.leader.on_time_days}d</strong> | Late: <strong>{overview.selected_unit.leader.late_days}d</strong> | Official Duty: <strong>{overview.selected_unit.leader.official_duty_days}d</strong>{" "}
                  <button
                    className="btn btn-tonal btn-sm"
                    style={{ marginLeft: 8 }}
                    onClick={() => onInspectEmployee(overview.selected_unit.leader.employee_id)}
                  >
                    Profile
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Interactive KPI Cards */}
      <div className="kpi-grid">
        {kpiCards.map((c) => (
          <button
            key={c.key}
            type="button"
            className={`kpi-card ${selectedMetric === c.key ? "selected" : ""}`}
            onClick={() => setSelectedMetric(c.key)}
          >
            <div className="kpi-label">{c.label}</div>
            <div className="kpi-value">{loading ? "…" : c.val}</div>
            <div className="kpi-footnote">{c.sub}</div>
          </button>
        ))}
      </div>

      {/* Interactive Analytics Charts */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(430px, 1fr))", gap: 18, marginBottom: 20 }}>
        <div className="md-card">
          <div className="md-card-header">
            <div>
              <h3 className="md-card-title">Daily Attendance, Official Duty &amp; Anomaly Trends</h3>
              <p className="md-card-subtitle">Separating compliant punches, approved field duty/leave, and data-quality anomalies</p>
            </div>
          </div>
          <div style={{ width: "100%", height: 270 }}>
            <ResponsiveContainer>
              <AreaChart data={overview?.daily_trends || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Area type="monotone" dataKey="on_time" name="On Time / Present" stroke="#15803d" fill="#bbf7d0" />
                <Area type="monotone" dataKey="official_duty" name="Official Duty" stroke="#0369a1" fill="#bae6fd" />
                <Area type="monotone" dataKey="approved_leave" name="Approved Leave" stroke="#6d28d9" fill="#ddd6fe" />
                <Area type="monotone" dataKey="late" name="Late" stroke="#b45309" fill="#fde68a" />
                <Area type="monotone" dataKey="anomalies" name="Requires Verification" stroke="#b91c1c" fill="#fecaca" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="md-card">
          <div className="md-card-header">
            <div>
              <h3 className="md-card-title">Biometric Capture Quality vs Compliance Breakdown</h3>
              <p className="md-card-subtitle">Click any bar to filter underlying employee records</p>
            </div>
          </div>
          <div style={{ width: "100%", height: 270 }}>
            <ResponsiveContainer>
              <BarChart
                data={overview?.attendance_distribution || []}
                onClick={(ev: any) => {
                  const st = ev?.activePayload?.[0]?.payload?.status;
                  if (st) setStatusFilter(st === statusFilter ? "" : st);
                }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="status" tick={{ fontSize: 10 }} interval={0} angle={-18} textAnchor="end" height={60} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" name="Employee-Days" fill="#0b3d91" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Consolidated Two-Office Comparison: Mikocheni vs Tazara */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Building2 size={18} color="#0b3d91" /> Mikocheni &amp; Tazara Consolidated Office Comparison
            </h3>
            <p className="md-card-subtitle">Unified central database serving both TBC offices from a single monthly ZKTeco report</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Office</th>
                <th>Assigned Employees</th>
                <th>On-Time / Present Days</th>
                <th>Late Days</th>
                <th>Official Duty Days</th>
                <th>Approved Leave Days</th>
                <th>Identical Timestamps (Data Quality)</th>
                <th>Pending HR Verification</th>
                <th>Filter</th>
              </tr>
            </thead>
            <tbody>
              {(overview?.office_comparison || []).map((off: any) => (
                <tr key={off.office_id}>
                  <td><strong>{off.name}</strong></td>
                  <td>{off.assigned_employees}</td>
                  <td><span className="chip chip-success">{off.on_time_records}</span></td>
                  <td><span className="chip chip-warning">{off.late_records}</span></td>
                  <td><span className="chip chip-info">{off.official_duty_records}</span></td>
                  <td><span className="chip chip-info">{off.approved_leave_records}</span></td>
                  <td><span className="chip chip-warning">{off.identical_timestamp_records}</span></td>
                  <td><span className="chip chip-danger">{off.pending_verification_records}</span></td>
                  <td>
                    <button
                      className="btn btn-outlined btn-sm"
                      onClick={() => setOfficeId(String(off.office_id))}
                    >
                      Scope to {off.code}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Hierarchical Child Unit Comparisons (Drill-Down) */}
      {(overview?.child_unit_comparisons || []).length > 0 && (
        <div className="md-card" style={{ marginBottom: 20 }}>
          <div className="md-card-header">
            <div>
              <h3 className="md-card-title">Organizational Sub-Units Drill-Down</h3>
              <p className="md-card-subtitle">Select any Directorate, Unit, Section, or Operational Team to drill deeper without double-counting</p>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Organizational Unit</th>
                  <th>Type</th>
                  <th>Head / Lead</th>
                  <th>Distinct Staff</th>
                  <th>On-Time</th>
                  <th>Late</th>
                  <th>Official Duty</th>
                  <th>Leave</th>
                  <th>Pending Review</th>
                  <th>Drill Down</th>
                </tr>
              </thead>
              <tbody>
                {overview.child_unit_comparisons.map((cu: any) => (
                  <tr key={cu.unit_id}>
                    <td>
                      <strong>{cu.name}</strong>
                      {!cu.is_official_organogram && (
                        <span className="chip chip-warning" style={{ marginLeft: 6 }}>Operational</span>
                      )}
                    </td>
                    <td>{cu.unit_type}</td>
                    <td>{cu.head_name || "--"}</td>
                    <td><strong>{cu.employee_count}</strong></td>
                    <td>{cu.on_time_records}</td>
                    <td>{cu.late_records}</td>
                    <td>{cu.official_duty_records}</td>
                    <td>{cu.approved_leave_records}</td>
                    <td>{cu.pending_verification_records}</td>
                    <td>
                      <button className="btn btn-tonal btn-sm" onClick={() => setUnitId(String(cu.unit_id))}>
                        Explore →
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Underlying Employee Records Drill-Down Table */}
      <div className="md-card">
        <div className="md-card-header" style={{ flexWrap: "wrap", gap: 12 }}>
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Users size={18} color="#0b3d91" /> Underlying Employee Attendance Records ({selectedMetric.replace("_", " ").toUpperCase()})
            </h3>
            <p className="md-card-subtitle">
              {filteredDrilldownEmployees.length} of {overview?.drilldown_employees?.length ?? 0} employees matching current drill-down selection
            </p>
          </div>
          <div style={{ minWidth: 260 }}>
            <input
              type="text"
              placeholder="Search Personnel No., Name, or Unit..."
              value={employeeSearch}
              onChange={(e) => {
                setEmployeeSearch(e.target.value);
                drilldownPagination.setPage(1);
              }}
              style={{
                width: "100%",
                padding: "7px 11px",
                borderRadius: 8,
                border: "1px solid #cbd5e1",
                fontSize: 12.5,
              }}
            />
          </div>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Personnel No.</th>
                <th>Full Name</th>
                <th>Office</th>
                <th>Unit / Section / Team</th>
                <th>Schedule</th>
                <th>On-Time</th>
                <th>Late</th>
                <th>Official Duty</th>
                <th>Leave</th>
                <th>Identical Scans</th>
                <th>Pending Review</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {drilldownPagination.pagedItems.map((emp: any) => (
                <tr key={emp.employee_id}>
                  <td><code>{emp.personnel_no}</code></td>
                  <td><strong>{emp.full_name}</strong><div style={{ fontSize: 11.5, color: "#64748b" }}>{emp.job_title}</div></td>
                  <td>{emp.office_name}</td>
                  <td>{emp.unit_name}</td>
                  <td>{emp.schedule_name}</td>
                  <td><span className="chip chip-success">{emp.on_time_days}</span></td>
                  <td><span className="chip chip-warning">{emp.late_days}</span></td>
                  <td><span className="chip chip-info">{emp.official_duty_days}</span></td>
                  <td><span className="chip chip-info">{emp.leave_days}</span></td>
                  <td>{emp.identical_timestamps > 0 ? <span className="chip chip-warning">{emp.identical_timestamps}</span> : "0"}</td>
                  <td>{emp.pending_reviews > 0 ? <span className="chip chip-danger">{emp.pending_reviews}</span> : <span className="chip chip-success">0</span>}</td>
                  <td>
                    <button className="btn btn-tonal btn-sm" onClick={() => onInspectEmployee(emp.employee_id)}>
                      <Eye size={13} /> Profile
                    </button>
                  </td>
                </tr>
              ))}
              {!loading && filteredDrilldownEmployees.length === 0 && (
                <tr>
                  <td colSpan={12} style={{ textAlign: "center", padding: 24, color: "#64748b" }}>
                    No employee records match the selected filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <TablePagination
          totalCount={drilldownPagination.totalCount}
          page={drilldownPagination.page}
          pageSize={drilldownPagination.pageSize}
          onPageChange={drilldownPagination.setPage}
          onPageSizeChange={drilldownPagination.setPageSize}
          itemLabel="employees"
        />
      </div>
    </div>
  );
}
