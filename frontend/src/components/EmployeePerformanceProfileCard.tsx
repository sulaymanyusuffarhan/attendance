"use client";

import React, { useMemo, useState } from "react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
  Cell,
} from "recharts";
import { CalendarRange, Award, Clock, AlertTriangle, Calculator, Edit3, X } from "lucide-react";
import { statusChipClass } from "@/lib/api";
import { TablePagination, useClientPagination } from "@/components/TablePagination";
import { ScoreMethodologyModal } from "@/components/ScoreMethodologyModal";

export interface ProfileRangeQuery {
  mode: "month" | "range";
  year: number;
  month: number;
  startDate: string;
  endDate: string;
}

interface Props {
  profileData: any;
  availablePeriods?: any[];
  rangeQuery: ProfileRangeQuery;
  onChangeRange: (next: ProfileRangeQuery) => void;
  onEditEmployee?: () => void;
  onClose?: () => void;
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

function tierBadgeStyle(tier: string): { bg: string; fg: string; label: string } {
  if (tier === "EXCELLENT") {
    return { bg: "#dcfce7", fg: "#166534", label: "Best Performing (Excellent)" };
  }
  if (tier === "SATISFACTORY") {
    return { bg: "#dbeafe", fg: "#1e40af", label: "Satisfactory" };
  }
  if (tier === "UNDERPERFORMING") {
    return { bg: "#fee2e2", fg: "#991b1b", label: "Underperforming — Needs Attention" };
  }
  return { bg: "#f1f5f9", fg: "#475569", label: "No Evaluated Activity in Range" };
}

function statusBarColor(statusCode: string): string {
  if (statusCode === "ON_TIME" || statusCode === "PRESENT") return "#16a34a";
  if (statusCode === "OFFICIAL_DUTY" || statusCode === "APPROVED_LEAVE" || statusCode === "APPROVED_PERMISSION") {
    return "#0284c7";
  }
  if (statusCode === "LATE" || statusCode === "EARLY_DEPARTURE" || statusCode === "LATE_AND_EARLY") {
    return "#d97706";
  }
  if (statusCode === "REST_DAY" || statusCode === "PUBLIC_HOLIDAY") return "#94a3b8";
  return "#dc2626";
}

export function EmployeePerformanceProfileCard({
  profileData,
  availablePeriods = [],
  rangeQuery,
  onChangeRange,
  onEditEmployee,
  onClose,
}: Props) {
  const [draftStart, setDraftStart] = useState(rangeQuery.startDate);
  const [draftEnd, setDraftEnd] = useState(rangeQuery.endDate);
  const [showFormulaBreakdown, setShowFormulaBreakdown] = useState(false);
  const [showMethodologyModal, setShowMethodologyModal] = useState(false);

  const emp = profileData?.employee || {};
  const perf = profileData?.performance_summary || {};
  const viz = profileData?.visualizations || {};
  const dailyRecords: any[] = profileData?.daily_records || [];
  const dailyTimeline: any[] = viz.daily_timeline || [];
  const weeklyBreakdown: any[] = viz.weekly_breakdown || [];
  const statusChart: any[] = viz.status_chart || [];

  const dailyPagination = useClientPagination(dailyRecords, 25);
  const tierInfo = tierBadgeStyle(perf.performance_tier || "NO_ACTIVITY");

  const useWeeklyTimeline = useMemo(() => {
    return dailyTimeline.length > 45 && weeklyBreakdown.length > 1;
  }, [dailyTimeline.length, weeklyBreakdown.length]);

  const activeAnchorEnd =
    profileData?.date_range?.end_date || rangeQuery.endDate || monthBounds(rangeQuery.year, rangeQuery.month).endDate;

  function applyPresetDays(daysBack: number) {
    const endIso = activeAnchorEnd;
    const startIso = addDaysIso(endIso, -(daysBack - 1));
    setDraftStart(startIso);
    setDraftEnd(endIso);
    onChangeRange({
      ...rangeQuery,
      mode: "range",
      startDate: startIso,
      endDate: endIso,
    });
  }

  function applyFullYear(yr: number) {
    const s = `${yr}-01-01`;
    const e = `${yr}-12-31`;
    setDraftStart(s);
    setDraftEnd(e);
    onChangeRange({
      mode: "range",
      year: yr,
      month: 1,
      startDate: s,
      endDate: e,
    });
  }

  return (
    <div className="md-card" style={{ marginBottom: 22, borderTop: "4px solid #0b3d91" }}>
      {/* Header & Identity */}
      <div className="md-card-header" style={{ flexWrap: "wrap", gap: 14, alignItems: "flex-start" }}>
        <div>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <span className="chip chip-info">Personnel No: {emp.personnel_no}</span>
            <span className="chip chip-neutral">{emp.office_name}</span>
            <span className="chip chip-success">{emp.default_schedule_name || "Unassigned"}</span>
            <span
              style={{
                background: tierInfo.bg,
                color: tierInfo.fg,
                fontWeight: 700,
                fontSize: 11.5,
                padding: "3px 10px",
                borderRadius: 999,
              }}
            >
              {tierInfo.label}
            </span>
          </div>
          <h2 style={{ margin: "8px 0 2px", fontSize: 20 }}>{emp.full_name}</h2>
          <p className="md-card-subtitle">
            {emp.job_title} • {emp.primary_unit_name}
            {emp.username ? (
              <>
                {" "}
                • Username: <code>{emp.username}</code>
              </>
            ) : null}
          </p>
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-tonal btn-sm"
            onClick={() => setShowFormulaBreakdown((v) => !v)}
          >
            <Calculator size={14} /> {showFormulaBreakdown ? "Hide Score Math" : "How Score Is Calculated"}
          </button>
          {onEditEmployee && (
            <button type="button" className="btn btn-outlined btn-sm" onClick={onEditEmployee}>
              <Edit3 size={14} /> Edit Office / Profile
            </button>
          )}
          {onClose && (
            <button className="btn btn-outlined btn-sm" onClick={onClose}>
              <X size={14} /> Close Profile
            </button>
          )}
        </div>
      </div>

      <ScoreMethodologyModal open={showMethodologyModal} onClose={() => setShowMethodologyModal(false)} />

      {/* Flexible Date Range & Month Controls */}
      <div
        style={{
          background: "#f8fafc",
          border: "1px solid #e2e8f0",
          borderRadius: 10,
          padding: "12px 14px",
          marginBottom: 16,
        }}
      >
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            marginBottom: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 650, fontSize: 13, color: "#0b3d91" }}>
            <CalendarRange size={16} />
            Attendance Window:{" "}
            <span style={{ color: "#0f172a" }}>
              {profileData?.date_range?.label || `${rangeQuery.year}-${String(rangeQuery.month).padStart(2, "0")}`}
            </span>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            <button
              type="button"
              className={`btn btn-sm ${rangeQuery.mode === "month" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => {
                const mb = monthBounds(rangeQuery.year, rangeQuery.month);
                setDraftStart(mb.startDate);
                setDraftEnd(mb.endDate);
                onChangeRange({ ...rangeQuery, mode: "month", ...mb });
              }}
            >
              Single Month
            </button>
            <button
              type="button"
              className={`btn btn-sm ${rangeQuery.mode === "range" ? "btn-primary" : "btn-outlined"}`}
              onClick={() => {
                const mb =
                  draftStart && draftEnd
                    ? { startDate: draftStart, endDate: draftEnd }
                    : monthBounds(rangeQuery.year, rangeQuery.month);
                setDraftStart(mb.startDate);
                setDraftEnd(mb.endDate);
                onChangeRange({ ...rangeQuery, mode: "range", ...mb });
              }}
            >
              Custom Date Range
            </button>
            <button type="button" className="btn btn-tonal btn-sm" onClick={() => applyPresetDays(14)}>
              14 Days
            </button>
            <button type="button" className="btn btn-tonal btn-sm" onClick={() => applyPresetDays(30)}>
              30 Days
            </button>
            <button type="button" className="btn btn-tonal btn-sm" onClick={() => applyPresetDays(90)}>
              90 Days (Quarter)
            </button>
            <button type="button" className="btn btn-tonal btn-sm" onClick={() => applyFullYear(rangeQuery.year)}>
              Full Year {rangeQuery.year}
            </button>
          </div>
        </div>

        {rangeQuery.mode === "month" ? (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
            <select
              value={rangeQuery.year}
              onChange={(e) => {
                const y = Number(e.target.value);
                const mb = monthBounds(y, rangeQuery.month);
                setDraftStart(mb.startDate);
                setDraftEnd(mb.endDate);
                onChangeRange({ mode: "month", year: y, month: rangeQuery.month, ...mb });
              }}
              style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
            >
              {Array.from({ length: 11 }, (_, idx) => 2030 - idx).map((yr) => (
                <option key={yr} value={yr}>
                  {yr}
                </option>
              ))}
            </select>
            <select
              value={rangeQuery.month}
              onChange={(e) => {
                const m = Number(e.target.value);
                const mb = monthBounds(rangeQuery.year, m);
                setDraftStart(mb.startDate);
                setDraftEnd(mb.endDate);
                onChangeRange({ mode: "month", year: rangeQuery.year, month: m, ...mb });
              }}
              style={{ padding: "6px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 12.5 }}
            >
              {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
                <option key={m} value={m}>
                  Month {String(m).padStart(2, "0")}
                </option>
              ))}
            </select>

            {availablePeriods.length > 0 && (
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center", marginLeft: 6 }}>
                <span style={{ fontSize: 11.5, color: "#64748b", fontWeight: 600 }}>Loaded Periods:</span>
                {availablePeriods.slice(0, 6).map((p) => {
                  const isAct =
                    rangeQuery.mode === "month" && rangeQuery.year === p.year && rangeQuery.month === p.month;
                  return (
                    <button
                      key={`${p.year}-${p.month}`}
                      type="button"
                      className={`btn btn-sm ${isAct ? "btn-primary" : "btn-outlined"}`}
                      onClick={() => {
                        const mb = monthBounds(p.year, p.month);
                        setDraftStart(mb.startDate);
                        setDraftEnd(mb.endDate);
                        onChangeRange({ mode: "month", year: p.year, month: p.month, ...mb });
                      }}
                    >
                      {p.year}-{String(p.month).padStart(2, "0")}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        ) : (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "flex-end" }}>
            <div className="field" style={{ minWidth: 165 }}>
              <label style={{ fontSize: 11.5 }}>From Date</label>
              <input
                type="date"
                value={draftStart}
                onChange={(e) => setDraftStart(e.target.value)}
                style={{ padding: "6px 10px" }}
              />
            </div>
            <div className="field" style={{ minWidth: 165 }}>
              <label style={{ fontSize: 11.5 }}>To Date</label>
              <input
                type="date"
                value={draftEnd}
                onChange={(e) => setDraftEnd(e.target.value)}
                style={{ padding: "6px 10px" }}
              />
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => {
                if (!draftStart || !draftEnd) return;
                onChangeRange({
                  ...rangeQuery,
                  mode: "range",
                  startDate: draftStart,
                  endDate: draftEnd,
                });
              }}
              style={{ height: 34 }}
            >
              Apply Date Range
            </button>
          </div>
        )}
      </div>

      {/* Attention Reasons Alert when present */}
      {(perf.attention_reasons || []).length > 0 && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            padding: "10px 14px",
            borderRadius: 10,
            background: perf.performance_tier === "UNDERPERFORMING" ? "#fef2f2" : "#fffbeb",
            border: `1px solid ${perf.performance_tier === "UNDERPERFORMING" ? "#fecaca" : "#fde68a"}`,
            color: perf.performance_tier === "UNDERPERFORMING" ? "#991b1b" : "#92400e",
            fontSize: 12.5,
            marginBottom: 16,
          }}
        >
          <AlertTriangle size={16} />
          <div>
            <strong>Key Attendance Observations in Range:</strong> {(perf.attention_reasons || []).join(" • ")}
          </div>
        </div>
      )}

      {/* Performance KPI Summary Strip */}
      <div className="kpi-grid" style={{ marginBottom: 18 }}>
        <div className="kpi-card">
          <div className="kpi-label" style={{ display: "flex", alignItems: "center", gap: 5 }}>
            <Award size={14} color="#0b3d91" /> Performance Score
          </div>
          <div className="kpi-value" style={{ color: "#0b3d91" }}>
            {perf.has_evaluated_activity ? `${perf.performance_score}%` : "--"}
          </div>
          <div className="kpi-sub">Composite attendance &amp; punctuality</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Attendance Compliance</div>
          <div className="kpi-value" style={{ color: "#15803d" }}>
            {perf.has_evaluated_activity ? `${perf.attendance_rate}%` : "--"}
          </div>
          <div className="kpi-sub">
            {perf.accounted_days ?? 0} / {perf.actionable_days ?? 0} actionable days
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Punctuality Rate</div>
          <div className="kpi-value" style={{ color: "#0369a1" }}>
            {perf.has_evaluated_activity ? `${perf.punctuality_rate}%` : "--"}
          </div>
          <div className="kpi-sub">
            {perf.on_time_days ?? 0} on-time • {perf.late_days ?? 0} late ({perf.late_minutes ?? 0}m)
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label" style={{ display: "flex", alignItems: "center", gap: 5 }}>
            <Clock size={14} color="#0f766e" /> Worked Hours
          </div>
          <div className="kpi-value" style={{ color: "#0f766e" }}>{perf.worked_hours ?? 0}h</div>
          <div className="kpi-sub">
            {(perf.weekend_duty_days || 0) > 0
              ? `Includes ${perf.weekend_duty_days} weekend/holiday duty day(s)`
              : `${perf.official_duty_days ?? 0} official duty • ${perf.leave_days ?? 0} leave`}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Verification &amp; Scans</div>
          <div
            className="kpi-value"
            style={{ color: (perf.unverified_absence_days || 0) > 0 ? "#dc2626" : "#475569" }}
          >
            {perf.unverified_absence_days ?? 0}
          </div>
          <div className="kpi-sub">
            Unverified missing • {perf.incomplete_biometric_days ?? 0} incomplete scans
          </div>
        </div>
      </div>

      {/* Live Per-Employee Score Math Breakdown */}
      {showFormulaBreakdown && perf.has_evaluated_activity && (
        <div
          style={{
            background: "#f8fafc",
            border: "1px solid #cbd5e1",
            borderRadius: 10,
            padding: "14px 16px",
            marginBottom: 18,
            fontSize: 12.5,
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            <strong style={{ color: "#0b3d91", fontSize: 13.5 }}>
              Exact Score Calculation for {emp.full_name} ({profileData?.date_range?.label})
            </strong>
            <button type="button" className="btn btn-outlined btn-sm" onClick={() => setShowMethodologyModal(true)}>
              Full Institutional Formula Guide
            </button>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))", gap: 10 }}>
            <div style={{ background: "#ffffff", padding: 10, borderRadius: 8, border: "1px solid #e2e8f0" }}>
              <div style={{ fontWeight: 700, color: "#15803d" }}>1. Attendance % = {perf.attendance_rate}%</div>
              <div style={{ color: "#475569", marginTop: 4 }}>
                Accounted Days ({perf.accounted_days}) ÷ Actionable Days ({perf.actionable_days}) × 100
              </div>
              <div style={{ color: "#64748b", fontSize: 11.5, marginTop: 3 }}>
                Effective Attendance (with 70% single-scan credit on {perf.incomplete_biometric_days} day(s)):{" "}
                <strong>{perf.formula_breakdown?.effective_attendance_rate ?? perf.attendance_rate}%</strong>
              </div>
            </div>
            <div style={{ background: "#ffffff", padding: 10, borderRadius: 8, border: "1px solid #e2e8f0" }}>
              <div style={{ fontWeight: 700, color: "#0369a1" }}>2. Punctuality % = {perf.punctuality_rate}%</div>
              <div style={{ color: "#475569", marginTop: 4 }}>
                (On-Time {perf.on_time_days} + Official Duty {perf.official_duty_days}) ÷ Attended Workdays (
                {perf.attended_work_days ?? (perf.on_time_days + perf.late_days + (perf.early_only_days || 0) + perf.official_duty_days)}) × 100
              </div>
            </div>
            <div style={{ background: "#ffffff", padding: 10, borderRadius: 8, border: "1px solid #e2e8f0" }}>
              <div style={{ fontWeight: 700, color: "#334155" }}>
                3. Biometric Scan Completion = {perf.biometric_completion_rate}%
              </div>
              <div style={{ color: "#475569", marginTop: 4 }}>
                Complete 2-Punch Days ({perf.complete_biometric_days}) ÷ Any Biometric Scan Days ({perf.any_biometric_days}) × 100
              </div>
            </div>
            <div style={{ background: "#fffbeb", padding: 10, borderRadius: 8, border: "1px solid #fde68a" }}>
              <div style={{ fontWeight: 700, color: "#92400e" }}>
                4. Composite Performance Score = {perf.performance_score}%
              </div>
              <div style={{ color: "#78350f", marginTop: 4, fontFamily: "monospace", fontSize: 11.5 }}>
                (0.55 × {perf.formula_breakdown?.effective_attendance_rate ?? perf.attendance_rate}%) + (0.30 × {perf.punctuality_rate}%) + (0.15 × {perf.biometric_completion_rate}%) +{" "}
                {perf.formula_breakdown?.weekend_bonus ?? 0} bonus − {perf.formula_breakdown?.lateness_penalty ?? 0} late pen.
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Rich Visualizations for the Selected Range */}
      {dailyRecords.length > 0 && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))",
            gap: 16,
            marginBottom: 18,
          }}
        >
          <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 12, padding: 14 }}>
            <div style={{ fontWeight: 650, fontSize: 13.5, marginBottom: 4, color: "#0f172a" }}>
              {useWeeklyTimeline
                ? "Weekly Attendance & Worked Hours Trend"
                : "Daily Worked Hours & Late Minutes Timeline"}
            </div>
            <div style={{ fontSize: 11.5, color: "#64748b", marginBottom: 10 }}>
              {useWeeklyTimeline
                ? "Aggregated weekly across the selected multi-month range"
                : "Biometric worked hours and arrival lateness per day"}
            </div>
            <div style={{ width: "100%", height: 230 }}>
              <ResponsiveContainer>
                {useWeeklyTimeline ? (
                  <BarChart data={weeklyBreakdown}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="week_start" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11.5 }} />
                    <Bar dataKey="on_time" name="On-Time / Present" stackId="a" fill="#16a34a" />
                    <Bar dataKey="duty_or_leave" name="Duty / Leave" stackId="a" fill="#0284c7" />
                    <Bar dataKey="late" name="Late / Early Dep." stackId="a" fill="#d97706" />
                    <Bar dataKey="incomplete_or_missing" name="Incomplete / Missing" stackId="a" fill="#dc2626" />
                  </BarChart>
                ) : (
                  <BarChart data={dailyTimeline}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis
                      dataKey="date"
                      tickFormatter={(v) => String(v).slice(5)}
                      tick={{ fontSize: 10.5 }}
                    />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11.5 }} />
                    <Bar dataKey="worked_hours" name="Worked Hours" fill="#0b3d91" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="late_minutes" name="Late Minutes" fill="#d97706" radius={[4, 4, 0, 0]} />
                  </BarChart>
                )}
              </ResponsiveContainer>
            </div>
          </div>

          <div style={{ background: "#f8fafc", border: "1px solid #e2e8f0", borderRadius: 12, padding: 14 }}>
            <div style={{ fontWeight: 650, fontSize: 13.5, marginBottom: 4, color: "#0f172a" }}>
              Attendance Status Distribution ({dailyRecords.length} Days)
            </div>
            <div style={{ fontSize: 11.5, color: "#64748b", marginBottom: 10 }}>
              Breakdown of evaluated daily statuses across the selected range
            </div>
            <div style={{ width: "100%", height: 230 }}>
              <ResponsiveContainer>
                <BarChart data={statusChart} layout="vertical" margin={{ left: 24, right: 16 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" tick={{ fontSize: 11 }} />
                  <YAxis dataKey="label" type="category" width={135} tick={{ fontSize: 10.5 }} />
                  <Tooltip />
                  <Bar dataKey="count" name="Days" radius={[0, 4, 4, 0]}>
                    {statusChart.map((entry, index) => (
                      <Cell key={index} fill={statusBarColor(entry.status)} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {/* Paginated Daily Attendance Records */}
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Assigned Schedule</th>
              <th>First Check In</th>
              <th>Last Check Out</th>
              <th>Worked</th>
              <th>Calculated Status</th>
              <th>Biometric Quality</th>
              <th>Review Status</th>
            </tr>
          </thead>
          <tbody>
            {dailyPagination.pagedItems.map((d: any) => (
              <tr key={d.id}>
                <td>{d.attendance_date}</td>
                <td>
                  {d.schedule_name || "--"}
                  {d.paired_next_day_checkout && (
                    <span className="chip chip-info" style={{ marginLeft: 6 }}>
                      Overnight Paired
                    </span>
                  )}
                  {(d.secondary_flags || []).includes("WEEKEND_DUTY") && (
                    <span className="chip chip-success" style={{ marginLeft: 6 }}>
                      Weekend Duty
                    </span>
                  )}
                </td>
                <td>{d.first_check_in ? d.first_check_in.slice(0, 5) : "--"}</td>
                <td>{d.last_check_out ? d.last_check_out.slice(0, 5) : "--"}</td>
                <td>{d.worked_minutes ? `${(d.worked_minutes / 60).toFixed(1)}h` : "--"}</td>
                <td>
                  <span className={statusChipClass(d.attendance_status)}>{d.attendance_status}</span>
                </td>
                <td>
                  <span className={statusChipClass(d.biometric_quality)}>{d.biometric_quality}</span>
                </td>
                <td>
                  <span className={statusChipClass(d.hr_review_status)}>{d.hr_review_status}</span>
                </td>
              </tr>
            ))}
            {dailyRecords.length === 0 && (
              <tr>
                <td colSpan={8} style={{ textAlign: "center", padding: 20, color: "#64748b" }}>
                  No daily attendance records evaluated for{" "}
                  <strong>{profileData?.date_range?.label || rangeQuery.startDate}</strong>. Select another month or custom date range above.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {dailyRecords.length > 0 && (
        <TablePagination
          totalCount={dailyPagination.totalCount}
          page={dailyPagination.page}
          pageSize={dailyPagination.pageSize}
          onPageChange={dailyPagination.setPage}
          onPageSizeChange={dailyPagination.setPageSize}
          itemLabel="daily records"
        />
      )}
    </div>
  );
}
