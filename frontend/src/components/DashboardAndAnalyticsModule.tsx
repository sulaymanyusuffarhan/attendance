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
  Cell,
} from "recharts";
import {
  Building2,
  Filter,
  RefreshCw,
  Users,
  Eye,
  Trophy,
  AlertTriangle,
  CalendarRange,
  Calculator,
} from "lucide-react";
import { apiFetch, unwrapList } from "@/lib/api";
import { UserProfile } from "@/lib/types";
import { TablePagination, useClientPagination } from "@/components/TablePagination";
import {
  EmployeePerformanceProfileCard,
  ProfileRangeQuery,
} from "@/components/EmployeePerformanceProfileCard";
import { ScoreMethodologyModal } from "@/components/ScoreMethodologyModal";

interface Props {
  user: UserProfile;
  mode: "dashboard" | "analytics";
  initialUnitId?: number | null;
  onInspectEmployee: (employeeId: number) => void;
}

function monthBounds(year: number, month: number): { startDate: string; endDate: string } {
  const lastDay = new Date(year, month, 0).getDate();
  const mm = String(month).padStart(2, "0");
  return {
    startDate: `${year}-${mm}-01`,
    endDate: `${year}-${mm}-${String(lastDay).padStart(2, "0")}`,
  };
}

function addDaysIso(isoDate: string, deltaDays: number): string {
  const dt = new Date(`${isoDate}T00:00:00`);
  dt.setDate(dt.getDate() + deltaDays);
  return dt.toISOString().slice(0, 10);
}

function scoreColor(score: number, hasActivity: boolean): string {
  if (!hasActivity) return "#94a3b8";
  if (score >= 85) return "#16a34a";
  if (score >= 70) return "#0284c7";
  return "#dc2626";
}

function renderScoreBar(score: number, tier: string, hasActivity: boolean) {
  if (!hasActivity) {
    return <span className="chip chip-neutral">No Activity</span>;
  }
  const color = scoreColor(score, hasActivity);
  return (
    <div style={{ minWidth: 115 }}>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, fontWeight: 700, color }}>
        <span>{score.toFixed(1)}%</span>
        <span style={{ fontSize: 10.5, fontWeight: 600, opacity: 0.9 }}>
          {tier === "EXCELLENT" ? "BEST" : tier === "UNDERPERFORMING" ? "LOW" : "OK"}
        </span>
      </div>
      <div style={{ height: 6, borderRadius: 999, background: "#e2e8f0", marginTop: 3, overflow: "hidden" }}>
        <div
          style={{
            width: `${Math.min(100, Math.max(4, score))}%`,
            height: "100%",
            background: color,
            borderRadius: 999,
          }}
        />
      </div>
    </div>
  );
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

  const [periodMode, setPeriodMode] = useState<"month" | "range">("month");
  const [year, setYear] = useState<number>(2026);
  const [month, setMonth] = useState<number>(11);
  const [startDate, setStartDate] = useState<string>("2026-11-01");
  const [endDate, setEndDate] = useState<string>("2026-11-30");
  const [draftStart, setDraftStart] = useState<string>("2026-11-01");
  const [draftEnd, setDraftEnd] = useState<string>("2026-11-30");

  const [periodBootstrapped, setPeriodBootstrapped] = useState<boolean>(false);
  const [availablePeriods, setAvailablePeriods] = useState<any[]>([]);
  const [officeId, setOfficeId] = useState<string>("");
  const [unitId, setUnitId] = useState<string>(initialUnitId ? String(initialUnitId) : "");
  const [scheduleId, setScheduleId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [reviewFilter, setReviewFilter] = useState<string>("");
  const [selectedMetric, setSelectedMetric] = useState<string>("all");

  // Employee Performance Ranking & Filtering Controls
  const [empRankTab, setEmpRankTab] = useState<"all_desc" | "best" | "underperforming">("all_desc");
  const [empSortBy, setEmpSortBy] = useState<string>("score_desc");
  const [employeeSearch, setEmployeeSearch] = useState<string>("");
  const [showMethodologyModal, setShowMethodologyModal] = useState<boolean>(false);

  // Department / Section Ranking & Filtering Controls
  const [deptRankTab, setDeptRankTab] = useState<"all_desc" | "best" | "underperforming">("all_desc");
  const [deptTypeFilter, setDeptTypeFilter] = useState<string>("");
  const [deptSearch, setDeptSearch] = useState<string>("");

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
          const y = periodRes.latest.year;
          const m = periodRes.latest.month;
          const mb = monthBounds(y, m);
          setYear(y);
          setMonth(m);
          setStartDate(mb.startDate);
          setEndDate(mb.endDate);
          setDraftStart(mb.startDate);
          setDraftEnd(mb.endDate);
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
        const params = new URLSearchParams({ metric: selectedMetric });
        if (periodMode === "range" && startDate && endDate) {
          params.set("start_date", startDate);
          params.set("end_date", endDate);
        } else {
          params.set("year", String(year));
          params.set("month", String(month));
        }
        if (officeId) params.set("office_id", officeId);
        if (unitId) params.set("unit_id", unitId);
        if (scheduleId) params.set("schedule_id", scheduleId);
        if (statusFilter) params.set("attendance_status", statusFilter);
        if (reviewFilter) params.set("hr_review_status", reviewFilter);

        const data = await apiFetch(`/api/analytics/overview/?${params.toString()}`);
        setOverview(data);
      } else if (user.employee_id) {
        const qs =
          periodMode === "range" && startDate && endDate
            ? `start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}`
            : `year=${year}&month=${month}`;
        const prof = await apiFetch(`/api/operations/employee-profile/${user.employee_id}/?${qs}`);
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
  }, [
    periodBootstrapped,
    periodMode,
    year,
    month,
    startDate,
    endDate,
    officeId,
    unitId,
    scheduleId,
    statusFilter,
    reviewFilter,
    selectedMetric,
  ]);

  // Department / Section Ranked Lists
  const filteredDepartments = useMemo(() => {
    const dp = overview?.department_performance || {};
    const baseList: any[] =
      deptRankTab === "best"
        ? dp.best_performing || []
        : deptRankTab === "underperforming"
        ? dp.underperforming || []
        : dp.all_ranked_descending || [];

    const q = deptSearch.trim().toLowerCase();
    return baseList.filter((d) => {
      if (deptTypeFilter && d.unit_type !== deptTypeFilter) return false;
      if (!q) return true;
      return (
        String(d.name || "").toLowerCase().includes(q) ||
        String(d.code || "").toLowerCase().includes(q) ||
        String(d.head_name || "").toLowerCase().includes(q)
      );
    });
  }, [overview?.department_performance, deptRankTab, deptTypeFilter, deptSearch]);

  const deptChartData = useMemo(() => {
    return filteredDepartments
      .filter((d) => d.has_evaluated_activity)
      .slice(0, 12)
      .map((d) => ({
        unit_id: d.unit_id,
        short_name: d.name.length > 26 ? `${d.name.slice(0, 24)}…` : d.name,
        full_name: d.name,
        performance_score: d.performance_score,
        attendance_rate: d.attendance_rate,
        punctuality_rate: d.punctuality_rate,
        tier: d.performance_tier,
      }));
  }, [filteredDepartments]);

  // Employee Ranked Lists (Descending Best -> Lowest, Best Performing, Underperforming)
  const filteredDrilldownEmployees = useMemo(() => {
    const ep = overview?.employee_performance || {};
    let list: any[] = [];
    if (empRankTab === "best") {
      list = [...(ep.best_performing || [])];
    } else if (empRankTab === "underperforming") {
      list = [...(ep.underperforming || [])];
    } else {
      list = [...(overview?.drilldown_employees || [])];
    }

    const q = employeeSearch.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (emp) =>
          String(emp.personnel_no || "").toLowerCase().includes(q) ||
          String(emp.full_name || "").toLowerCase().includes(q) ||
          String(emp.unit_name || "").toLowerCase().includes(q) ||
          String(emp.office_name || "").toLowerCase().includes(q)
      );
    }

    // Apply requested sort order (when on Underperforming tab & default sort, preserve worst-first unless overridden)
    const effectiveSort =
      empRankTab === "underperforming" && empSortBy === "score_desc" ? "score_asc" : empSortBy;

    list.sort((a, b) => {
      const aAct = a.has_evaluated_activity ? 1 : 0;
      const bAct = b.has_evaluated_activity ? 1 : 0;
      if (aAct !== bAct) return bAct - aAct;

      if (effectiveSort === "score_asc") {
        return (
          (a.performance_score ?? 0) - (b.performance_score ?? 0) ||
          (b.unverified_absence_days ?? 0) - (a.unverified_absence_days ?? 0) ||
          (b.late_days ?? 0) - (a.late_days ?? 0)
        );
      }
      if (effectiveSort === "attendance_desc") {
        return (b.attendance_rate ?? 0) - (a.attendance_rate ?? 0) || (b.performance_score ?? 0) - (a.performance_score ?? 0);
      }
      if (effectiveSort === "punctuality_desc") {
        return (b.punctuality_rate ?? 0) - (a.punctuality_rate ?? 0) || (b.performance_score ?? 0) - (a.performance_score ?? 0);
      }
      if (effectiveSort === "hours_desc") {
        return (b.worked_hours ?? 0) - (a.worked_hours ?? 0) || (b.performance_score ?? 0) - (a.performance_score ?? 0);
      }
      if (effectiveSort === "late_desc") {
        return (b.late_days ?? 0) - (a.late_days ?? 0) || (b.late_minutes ?? 0) - (a.late_minutes ?? 0);
      }
      if (effectiveSort === "missing_desc") {
        return (b.unverified_absence_days ?? 0) - (a.unverified_absence_days ?? 0) || (a.performance_score ?? 0) - (b.performance_score ?? 0);
      }
      // Default: Descending from Best Performing Employee -> Lowest
      return (
        (b.performance_score ?? 0) - (a.performance_score ?? 0) ||
        (b.attendance_rate ?? 0) - (a.attendance_rate ?? 0) ||
        (b.on_time_days ?? 0) - (a.on_time_days ?? 0) ||
        (b.worked_hours ?? 0) - (a.worked_hours ?? 0)
      );
    });

    return list;
  }, [overview?.drilldown_employees, overview?.employee_performance, empRankTab, empSortBy, employeeSearch]);

  const topEmployeesChart = useMemo(() => {
    return (overview?.employee_performance?.best_performing || []).slice(0, 8).map((e: any) => ({
      name: e.full_name.length > 18 ? `${e.full_name.slice(0, 16)}…` : e.full_name,
      performance_score: e.performance_score,
      attendance_rate: e.attendance_rate,
    }));
  }, [overview?.employee_performance]);

  const underperformingEmployeesChart = useMemo(() => {
    return (overview?.employee_performance?.underperforming || []).slice(0, 8).map((e: any) => ({
      name: e.full_name.length > 18 ? `${e.full_name.slice(0, 16)}…` : e.full_name,
      performance_score: e.performance_score,
      unverified_days: e.unverified_absence_days,
      late_days: e.late_days,
    }));
  }, [overview?.employee_performance]);

  const deptPagination = useClientPagination(filteredDepartments, 15);
  const drilldownPagination = useClientPagination(filteredDrilldownEmployees, 25);

  function applyQuickDaysPreset(daysBack: number) {
    const anchorEnd = overview?.date_range?.end_date || endDate || monthBounds(year, month).endDate;
    const s = addDaysIso(anchorEnd, -(daysBack - 1));
    setDraftStart(s);
    setDraftEnd(anchorEnd);
    setStartDate(s);
    setEndDate(anchorEnd);
    setPeriodMode("range");
  }

  function applyFullYearPreset(yr: number) {
    const s = `${yr}-01-01`;
    const e = `${yr}-12-31`;
    setDraftStart(s);
    setDraftEnd(e);
    setStartDate(s);
    setEndDate(e);
    setPeriodMode("range");
  }

  // Self-service personal workspace for individual employees (with flexible date range & visualizations!)
  if (!canViewAnalytics) {
    const selfRange: ProfileRangeQuery = {
      mode: periodMode,
      year,
      month,
      startDate,
      endDate,
    };
    return (
      <div>
        <div className="notice-banner">
          <strong>Personal Employee Attendance &amp; Performance Workspace</strong> — Inspect your attendance compliance, punctuality, worked hours, and biometric records across any single month or custom date range.
        </div>
        {error && <div className="alert-error">{error}</div>}
        {selfProfile && (
          <EmployeePerformanceProfileCard
            profileData={selfProfile}
            availablePeriods={availablePeriods}
            rangeQuery={selfRange}
            onChangeRange={(next) => {
              setPeriodMode(next.mode);
              setYear(next.year);
              setMonth(next.month);
              setStartDate(next.startDate);
              setEndDate(next.endDate);
            }}
          />
        )}
      </div>
    );
  }

  const kpis = overview?.kpis || {};
  const tierCounts = overview?.employee_performance?.tier_counts || {};
  const kpiCards = [
    { key: "all", label: "Total Assigned Employees", val: kpis.total_assigned_employees ?? 0, sub: "Distinct staff (no double-counting)" },
    { key: "scheduled", label: "Employees Scheduled", val: kpis.employees_scheduled ?? 0, sub: "Active schedules in window" },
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
        <strong>Analytical Separation &amp; Performance Intelligence:</strong>{" "}
        {overview?.methodology_note ||
          "TBC-AIHRMS evaluates attendance across any single month or custom date range, ranking employees and departments from Best Performing to Underperforming while strictly separating Attendance Compliance, Biometric Capture Quality, and HR Verification Status."}
      </div>

      {/* Multi-Dimensional Filter & Flexible Date-Range Bar */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12, flexWrap: "wrap", gap: 10 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 650, fontSize: 14 }}>
            <Filter size={16} color="#0b3d91" />
            {mode === "dashboard" ? "Institutional Overview & Date Range Filters" : "Multi-Level Organizational Drill-Down & Date Range"}
            {overview?.date_range?.label && (
              <span className="chip chip-info" style={{ marginLeft: 4 }}>
                Window: {overview.date_range.label} ({overview.date_range.days}d)
              </span>
            )}
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              type="button"
              className={`btn btn-sm ${periodMode === "month" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => setPeriodMode("month")}
            >
              Single Month
            </button>
            <button
              type="button"
              className={`btn btn-sm ${periodMode === "range" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => {
                const mb = monthBounds(year, month);
                if (!startDate) setStartDate(mb.startDate);
                if (!endDate) setEndDate(mb.endDate);
                setPeriodMode("range");
              }}
            >
              <CalendarRange size={13} /> Custom Date Range
            </button>
            <button type="button" className="btn btn-tonal btn-sm" onClick={() => applyQuickDaysPreset(30)}>
              30 Days
            </button>
            <button type="button" className="btn btn-tonal btn-sm" onClick={() => applyQuickDaysPreset(90)}>
              90 Days
            </button>
            <button type="button" className="btn btn-tonal btn-sm" onClick={() => applyFullYearPreset(year)}>
              Full Year {year}
            </button>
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
            <button type="button" className="btn btn-tonal btn-sm" onClick={() => setShowMethodologyModal(true)}>
              <Calculator size={13} /> How Scores Are Calculated
            </button>
            <button className="btn btn-tonal btn-sm" onClick={loadAnalytics}>
              <RefreshCw size={13} /> Refresh
            </button>
          </div>
        </div>
        <ScoreMethodologyModal open={showMethodologyModal} onClose={() => setShowMethodologyModal(false)} />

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
              const active = periodMode === "month" && p.year === year && p.month === month;
              return (
                <button
                  key={`${p.year}-${p.month}-${p.report_id}`}
                  type="button"
                  className={`btn btn-sm ${active ? "btn-primary" : "btn-outlined"}`}
                  onClick={() => {
                    const mb = monthBounds(p.year, p.month);
                    setPeriodMode("month");
                    setYear(p.year);
                    setMonth(p.month);
                    setStartDate(mb.startDate);
                    setEndDate(mb.endDate);
                    setDraftStart(mb.startDate);
                    setDraftEnd(mb.endDate);
                  }}
                >
                  {p.year}-{String(p.month).padStart(2, "0")} ({p.rows_extracted} rows)
                </button>
              );
            })}
          </div>
        )}

        <div className="form-grid">
          {periodMode === "month" ? (
            <>
              <div className="field">
                <label>Reporting Year</label>
                <select
                  value={year}
                  onChange={(e) => {
                    const y = Number(e.target.value);
                    setYear(y);
                    const mb = monthBounds(y, month);
                    setStartDate(mb.startDate);
                    setEndDate(mb.endDate);
                    setDraftStart(mb.startDate);
                    setDraftEnd(mb.endDate);
                  }}
                >
                  {Array.from({ length: 11 }, (_, idx) => 2030 - idx).map((yr) => (
                    <option key={yr} value={yr}>
                      {yr}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Reporting Month</label>
                <select
                  value={month}
                  onChange={(e) => {
                    const m = Number(e.target.value);
                    setMonth(m);
                    const mb = monthBounds(year, m);
                    setStartDate(mb.startDate);
                    setEndDate(mb.endDate);
                    setDraftStart(mb.startDate);
                    setDraftEnd(mb.endDate);
                  }}
                >
                  {[
                    [1, "January"],
                    [2, "February"],
                    [3, "March"],
                    [4, "April"],
                    [5, "May"],
                    [6, "June"],
                    [7, "July"],
                    [8, "August"],
                    [9, "September"],
                    [10, "October"],
                    [11, "November"],
                    [12, "December"],
                  ].map(([num, label]) => (
                    <option key={num} value={num}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
            </>
          ) : (
            <>
              <div className="field">
                <label>From Date</label>
                <input
                  type="date"
                  value={draftStart}
                  onChange={(e) => setDraftStart(e.target.value)}
                />
              </div>
              <div className="field">
                <label>To Date</label>
                <div style={{ display: "flex", gap: 6 }}>
                  <input
                    type="date"
                    value={draftEnd}
                    onChange={(e) => setDraftEnd(e.target.value)}
                    style={{ flex: 1 }}
                  />
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => {
                      if (draftStart && draftEnd) {
                        setStartDate(draftStart);
                        setEndDate(draftEnd);
                      }
                    }}
                  >
                    Apply
                  </button>
                </div>
              </div>
            </>
          )}

          <div className="field">
            <label>Office Location</label>
            <select value={officeId} onChange={(e) => setOfficeId(e.target.value)}>
              <option value="">Mikocheni &amp; Tazara (Consolidated)</option>
              {offices.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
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
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Calculated Status</label>
                <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                  <option value="">All Statuses</option>
                  <option value="ON_TIME">On Time</option>
                  <option value="PRESENT">Present (Incl. Weekend Duty)</option>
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
                  On-Time: <strong>{overview.selected_unit.leader.on_time_days}d</strong> | Late:{" "}
                  <strong>{overview.selected_unit.leader.late_days}d</strong> | Official Duty:{" "}
                  <strong>{overview.selected_unit.leader.official_duty_days}d</strong>{" "}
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

      {/* Daily Trend & Status Distribution Charts */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(430px, 1fr))", gap: 18, marginBottom: 20 }}>
        <div className="md-card">
          <div className="md-card-header">
            <div>
              <h3 className="md-card-title">Daily Attendance &amp; Authorized Activity Trend</h3>
              <p className="md-card-subtitle">
                Chronological view across {overview?.date_range?.label || `${year}-${String(month).padStart(2, "0")}`}
              </p>
            </div>
          </div>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <AreaChart data={overview?.daily_trends || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tickFormatter={(v) => String(v).slice(5)} tick={{ fontSize: 11 }} />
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
          <div style={{ width: "100%", height: 260 }}>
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

      {/* DEPARTMENT / SECTION PERFORMANCE RANKINGS (BEST PERFORMING -> UNDERPERFORMING) */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header" style={{ flexWrap: "wrap", gap: 12 }}>
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Trophy size={18} color="#0b3d91" /> Department, Directorate &amp; Section Performance Rankings
            </h3>
            <p className="md-card-subtitle">
              Ranked descending from best performing departments to underperforming units across{" "}
              {overview?.date_range?.label || "selected period"} (zero double-counting)
            </p>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <button
              type="button"
              className={`btn btn-sm ${deptRankTab === "all_desc" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => {
                setDeptRankTab("all_desc");
                deptPagination.setPage(1);
              }}
            >
              All Ranked (Best → Lowest)
            </button>
            <button
              type="button"
              className={`btn btn-sm ${deptRankTab === "best" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => {
                setDeptRankTab("best");
                deptPagination.setPage(1);
              }}
            >
              Best Performing Depts
            </button>
            <button
              type="button"
              className={`btn btn-sm ${deptRankTab === "underperforming" ? "btn-danger" : "btn-outlined"}`}
              onClick={() => {
                setDeptRankTab("underperforming");
                deptPagination.setPage(1);
              }}
            >
              Underperforming Depts ({overview?.department_performance?.underperforming?.length ?? 0})
            </button>
          </div>
        </div>

        {/* Filter row for Departments */}
        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
          <select
            value={deptTypeFilter}
            onChange={(e) => {
              setDeptTypeFilter(e.target.value);
              deptPagination.setPage(1);
            }}
            style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
          >
            <option value="">All Organizational Levels</option>
            <option value="DIRECTORATE">Directorates Only</option>
            <option value="UNIT">Independent Units Only</option>
            <option value="SECTION">Sections / Departments Only</option>
            <option value="SUBSECTION">Subsections &amp; Teams Only</option>
          </select>
          <input
            type="text"
            placeholder="Search department, code, or head..."
            value={deptSearch}
            onChange={(e) => {
              setDeptSearch(e.target.value);
              deptPagination.setPage(1);
            }}
            style={{ minWidth: 250, padding: "6px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
          />
        </div>

        {/* Department Performance Visual Chart */}
        {deptChartData.length > 0 && (
          <div
            style={{
              background: "#f8fafc",
              border: "1px solid #e2e8f0",
              borderRadius: 12,
              padding: 14,
              marginBottom: 16,
            }}
          >
            <div style={{ fontSize: 13, fontWeight: 650, marginBottom: 8, color: "#0f172a" }}>
              Department &amp; Section Performance Comparison (%) — Click any bar to drill down
            </div>
            <div style={{ width: "100%", height: Math.max(220, deptChartData.length * 30) }}>
              <ResponsiveContainer>
                <BarChart
                  data={deptChartData}
                  layout="vertical"
                  margin={{ left: 24, right: 20 }}
                  onClick={(ev: any) => {
                    const uid = ev?.activePayload?.[0]?.payload?.unit_id;
                    if (uid) setUnitId(String(uid));
                  }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <YAxis dataKey="short_name" type="category" width={185} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11.5 }} />
                  <Bar dataKey="performance_score" name="Performance Score (%)" radius={[0, 4, 4, 0]}>
                    {deptChartData.map((d, i) => (
                      <Cell key={i} fill={scoreColor(d.performance_score, true)} />
                    ))}
                  </Bar>
                  <Bar dataKey="attendance_rate" name="Attendance Compliance (%)" fill="#0b3d91" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Rank</th>
                <th>Department / Section / Unit</th>
                <th>Level</th>
                <th>Head / Lead</th>
                <th>Staff</th>
                <th>Performance Score</th>
                <th>Attendance %</th>
                <th>Punctuality %</th>
                <th>Worked Hrs</th>
                <th>Best / Low Staff</th>
                <th>Observations</th>
                <th>Drill Down</th>
              </tr>
            </thead>
            <tbody>
              {deptPagination.pagedItems.map((d: any, idx: number) => {
                const displayRank =
                  deptRankTab === "underperforming"
                    ? (deptPagination.page - 1) * deptPagination.pageSize + idx + 1
                    : d.rank;
                return (
                  <tr key={d.unit_id}>
                    <td>
                      <strong>#{displayRank}</strong>
                    </td>
                    <td>
                      <strong>{d.name}</strong>
                      <div style={{ fontSize: 11, color: "#64748b" }}>
                        <code>{d.code}</code>
                        {!d.is_official_organogram && " • Operational"}
                      </div>
                    </td>
                    <td>{d.unit_type}</td>
                    <td>{d.head_name || "--"}</td>
                    <td>
                      <strong>{d.employee_count}</strong>
                    </td>
                    <td>{renderScoreBar(d.performance_score, d.performance_tier, d.has_evaluated_activity)}</td>
                    <td>{d.has_evaluated_activity ? `${d.attendance_rate}%` : "--"}</td>
                    <td>{d.has_evaluated_activity ? `${d.punctuality_rate}%` : "--"}</td>
                    <td>{d.worked_hours}h</td>
                    <td>
                      <span className="chip chip-success" title="Best Performing Staff">
                        {d.best_staff_count}
                      </span>{" "}
                      /{" "}
                      <span
                        className={d.underperforming_staff_count > 0 ? "chip chip-danger" : "chip chip-neutral"}
                        title="Underperforming Staff"
                      >
                        {d.underperforming_staff_count}
                      </span>
                    </td>
                    <td style={{ fontSize: 11.5, maxWidth: 230, color: "#475569" }}>
                      {(d.attention_reasons || []).length > 0
                        ? d.attention_reasons.slice(0, 2).join("; ")
                        : d.has_evaluated_activity
                        ? "Strong compliance"
                        : "No evaluated punches"}
                    </td>
                    <td>
                      <button className="btn btn-tonal btn-sm" onClick={() => setUnitId(String(d.unit_id))}>
                        Explore →
                      </button>
                    </td>
                  </tr>
                );
              })}
              {!loading && filteredDepartments.length === 0 && (
                <tr>
                  <td colSpan={12} style={{ textAlign: "center", padding: 20, color: "#64748b" }}>
                    No departments match the selected view and filter criteria.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <TablePagination
          totalCount={deptPagination.totalCount}
          page={deptPagination.page}
          pageSize={deptPagination.pageSize}
          onPageChange={deptPagination.setPage}
          onPageSizeChange={deptPagination.setPageSize}
          pageSizeOptions={[10, 15, 25, 50]}
          itemLabel="departments"
        />
      </div>

      {/* Consolidated Two-Office Comparison: Mikocheni vs Tazara */}
      <div className="md-card" style={{ marginBottom: 20 }}>
        <div className="md-card-header">
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Building2 size={18} color="#0b3d91" /> Mikocheni &amp; Tazara Consolidated Office Comparison
            </h3>
            <p className="md-card-subtitle">Unified central database serving both TBC offices across the selected range</p>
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
                  <td>
                    <strong>{off.name}</strong>
                  </td>
                  <td>{off.assigned_employees}</td>
                  <td>
                    <span className="chip chip-success">{off.on_time_records}</span>
                  </td>
                  <td>
                    <span className="chip chip-warning">{off.late_records}</span>
                  </td>
                  <td>
                    <span className="chip chip-info">{off.official_duty_records}</span>
                  </td>
                  <td>
                    <span className="chip chip-info">{off.approved_leave_records}</span>
                  </td>
                  <td>
                    <span className="chip chip-warning">{off.identical_timestamp_records}</span>
                  </td>
                  <td>
                    <span className="chip chip-danger">{off.pending_verification_records}</span>
                  </td>
                  <td>
                    <button className="btn btn-outlined btn-sm" onClick={() => setOfficeId(String(off.office_id))}>
                      Scope to {off.code}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* OVERALL ALL-EMPLOYEES PERFORMANCE LEADERBOARD & UNDERPERFORMING WATCHLIST */}
      {(topEmployeesChart.length > 0 || underperformingEmployeesChart.length > 0) && (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(410px, 1fr))", gap: 18, marginBottom: 20 }}>
          <div className="md-card">
            <div className="md-card-header">
              <div>
                <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8, color: "#166534" }}>
                  <Trophy size={17} color="#16a34a" /> Best Performing Employees (Top Leaderboard)
                </h3>
                <p className="md-card-subtitle">
                  Highest composite attendance, punctuality &amp; completion scores ({tierCounts.EXCELLENT ?? 0} in Excellent tier)
                </p>
              </div>
            </div>
            <div style={{ width: "100%", height: 240 }}>
              <ResponsiveContainer>
                <BarChart data={topEmployeesChart} layout="vertical" margin={{ left: 16, right: 16 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <YAxis dataKey="name" type="category" width={135} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="performance_score" name="Performance Score (%)" fill="#16a34a" radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="md-card">
            <div className="md-card-header">
              <div>
                <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8, color: "#991b1b" }}>
                  <AlertTriangle size={17} color="#dc2626" /> Underperforming / Needs Attention Staff
                </h3>
                <p className="md-card-subtitle">
                  Lowest scores or highest unverified missing / late days ({overview?.employee_performance?.underperforming?.length ?? 0} flagged)
                </p>
              </div>
            </div>
            {underperformingEmployeesChart.length > 0 ? (
              <div style={{ width: "100%", height: 240 }}>
                <ResponsiveContainer>
                  <BarChart data={underperformingEmployeesChart} layout="vertical" margin={{ left: 16, right: 16 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis type="number" tick={{ fontSize: 11 }} />
                    <YAxis dataKey="name" type="category" width={135} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11.5 }} />
                    <Bar dataKey="performance_score" name="Score (%)" fill="#dc2626" radius={[0, 4, 4, 0]} />
                    <Bar dataKey="unverified_days" name="Unverified Missing Days" fill="#7c2d12" radius={[0, 4, 4, 0]} />
                    <Bar dataKey="late_days" name="Late Days" fill="#d97706" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div style={{ padding: 28, textAlign: "center", color: "#15803d", fontSize: 13 }}>
                Zero underperforming employees detected in the selected date range.
              </div>
            )}
          </div>
        </div>
      )}

      {/* Ranked Employee Performance & Attendance Drill-Down Table */}
      <div className="md-card">
        <div className="md-card-header" style={{ flexWrap: "wrap", gap: 12 }}>
          <div>
            <h3 className="md-card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Users size={18} color="#0b3d91" /> Overall Employee Performance &amp; Attendance Ranking (
              {selectedMetric.replace("_", " ").toUpperCase()})
            </h3>
            <p className="md-card-subtitle">
              {filteredDrilldownEmployees.length} employees • Ordered descending from Best Performing by default
            </p>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <button
              type="button"
              className={`btn btn-sm ${empRankTab === "all_desc" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => {
                setEmpRankTab("all_desc");
                setEmpSortBy("score_desc");
                drilldownPagination.setPage(1);
              }}
            >
              All Employees (Best → Lowest)
            </button>
            <button
              type="button"
              className={`btn btn-sm ${empRankTab === "best" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => {
                setEmpRankTab("best");
                setEmpSortBy("score_desc");
                drilldownPagination.setPage(1);
              }}
            >
              Best Performing ({overview?.employee_performance?.best_performing?.length ?? 0})
            </button>
            <button
              type="button"
              className={`btn btn-sm ${empRankTab === "underperforming" ? "btn-danger" : "btn-outlined"}`}
              onClick={() => {
                setEmpRankTab("underperforming");
                setEmpSortBy("score_asc");
                drilldownPagination.setPage(1);
              }}
            >
              Underperforming ({overview?.employee_performance?.underperforming?.length ?? 0})
            </button>
          </div>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 10, justifyContent: "space-between", marginBottom: 12 }}>
          <input
            type="text"
            placeholder="Search Personnel No., Employee Name, Office, or Unit..."
            value={employeeSearch}
            onChange={(e) => {
              setEmployeeSearch(e.target.value);
              drilldownPagination.setPage(1);
            }}
            style={{
              minWidth: 280,
              flex: 1,
              padding: "7px 11px",
              borderRadius: 8,
              border: "1px solid #cbd5e1",
              fontSize: 12.5,
            }}
          />
          <select
            value={empSortBy}
            onChange={(e) => {
              setEmpSortBy(e.target.value);
              drilldownPagination.setPage(1);
            }}
            style={{ padding: "7px 11px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
          >
            <option value="score_desc">Sort: Best Performing First (High → Low)</option>
            <option value="score_asc">Sort: Underperforming First (Low → High)</option>
            <option value="attendance_desc">Sort: Highest Attendance Rate (%)</option>
            <option value="punctuality_desc">Sort: Highest Punctuality Rate (%)</option>
            <option value="hours_desc">Sort: Most Worked Hours</option>
            <option value="late_desc">Sort: Most Late Arrivals</option>
            <option value="missing_desc">Sort: Most Unverified Missing Days</option>
          </select>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Rank</th>
                <th>Personnel No.</th>
                <th>Full Name</th>
                <th>Office &amp; Unit</th>
                <th>Performance Score</th>
                <th>Attendance %</th>
                <th>Punctuality %</th>
                <th>On-Time</th>
                <th>Late</th>
                <th>Duty / Leave</th>
                <th>Worked</th>
                <th>Observations / Review</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {drilldownPagination.pagedItems.map((emp: any, idx: number) => {
                const rowNumber = (drilldownPagination.page - 1) * drilldownPagination.pageSize + idx + 1;
                return (
                  <tr key={emp.employee_id}>
                    <td>
                      <strong>#{empSortBy === "score_desc" && empRankTab === "all_desc" && !employeeSearch ? emp.rank : rowNumber}</strong>
                    </td>
                    <td>
                      <code>{emp.personnel_no}</code>
                    </td>
                    <td>
                      <strong>{emp.full_name}</strong>
                      <div style={{ fontSize: 11.5, color: "#64748b" }}>{emp.job_title}</div>
                    </td>
                    <td>
                      <div>{emp.unit_name}</div>
                      <div style={{ fontSize: 11, color: "#64748b" }}>{emp.office_name}</div>
                    </td>
                    <td>
                      {renderScoreBar(emp.performance_score, emp.performance_tier, emp.has_evaluated_activity)}
                    </td>
                    <td>{emp.has_evaluated_activity ? `${emp.attendance_rate}%` : "--"}</td>
                    <td>{emp.has_evaluated_activity ? `${emp.punctuality_rate}%` : "--"}</td>
                    <td>
                      <span className="chip chip-success">{emp.on_time_days}</span>
                      {emp.weekend_duty_days > 0 && (
                        <div style={{ fontSize: 10.5, color: "#15803d", marginTop: 2 }}>
                          +{emp.weekend_duty_days} wknd
                        </div>
                      )}
                    </td>
                    <td>
                      <span className={emp.late_days > 0 ? "chip chip-warning" : "chip chip-neutral"}>
                        {emp.late_days}
                      </span>
                      {emp.late_minutes > 0 && (
                        <div style={{ fontSize: 10.5, color: "#b45309", marginTop: 2 }}>{emp.late_minutes}m</div>
                      )}
                    </td>
                    <td>
                      <span className="chip chip-info">{(emp.official_duty_days || 0) + (emp.leave_days || 0)}</span>
                    </td>
                    <td>{emp.worked_hours ?? 0}h</td>
                    <td style={{ fontSize: 11.5, maxWidth: 220 }}>
                      {(emp.attention_reasons || []).length > 0 ? (
                        <div style={{ color: emp.performance_tier === "UNDERPERFORMING" ? "#991b1b" : "#92400e" }}>
                          {emp.attention_reasons.slice(0, 2).join("; ")}
                        </div>
                      ) : emp.has_evaluated_activity ? (
                        <span style={{ color: "#15803d", fontWeight: 600 }}>Consistent compliance</span>
                      ) : (
                        <span style={{ color: "#94a3b8" }}>No punches in range</span>
                      )}
                    </td>
                    <td>
                      <button className="btn btn-tonal btn-sm" onClick={() => onInspectEmployee(emp.employee_id)}>
                        <Eye size={13} /> Profile
                      </button>
                    </td>
                  </tr>
                );
              })}
              {!loading && filteredDrilldownEmployees.length === 0 && (
                <tr>
                  <td colSpan={13} style={{ textAlign: "center", padding: 24, color: "#64748b" }}>
                    No employee records match the selected filters and ranking view.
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
