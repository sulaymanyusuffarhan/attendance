"use client";

import React from "react";
import { Calculator, X, CheckCircle2, Clock, Award, ShieldCheck } from "lucide-react";

interface Props {
  open: boolean;
  onClose: () => void;
}

export function ScoreMethodologyModal({ open, onClose }: Props) {
  if (!open) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-panel"
        style={{ maxWidth: 820, maxHeight: "88vh", overflowY: "auto" }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: 12,
            marginBottom: 14,
          }}
        >
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Calculator size={20} color="#0b3d91" />
              <h3 style={{ margin: 0, fontSize: 18 }}>
                How Performance Score, Attendance % &amp; Punctuality % Are Calculated
              </h3>
            </div>
            <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "#475569" }}>
              Official TBC-AIHRMS Deterministic Evaluation Methodology — fair across shifts, rest days, official duties, and single-punch biometric anomalies
            </p>
          </div>
          <button type="button" className="btn btn-outlined btn-sm" onClick={onClose}>
            <X size={14} /> Close
          </button>
        </div>

        {/* Step 0: Actionable Working Days */}
        <div
          style={{
            background: "#f8fafc",
            border: "1px solid #cbd5e1",
            borderRadius: 10,
            padding: "12px 14px",
            marginBottom: 12,
          }}
        >
          <div style={{ fontWeight: 700, fontSize: 13.5, color: "#0f172a", marginBottom: 4 }}>
            Step 1 — Actionable Working Days (Fair Denominator)
          </div>
          <div style={{ fontSize: 12.5, color: "#334155", lineHeight: 1.55 }}>
            <code>Actionable Days = Total Days in Selected Window − Scheduled Rest Days &amp; Public Holidays</code>
            <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
              <li>
                Scheduled off-days (e.g., Saturday &amp; Sunday on a Mon–Fri schedule) and Public Holidays with no punches are{" "}
                <strong>neutral</strong> and never penalize the employee.
              </li>
              <li>
                If a staff member works on a weekend or holiday, that day counts toward <code>Actionable Days</code>,{" "}
                <code>On-Time Days</code>, <code>Worked Hours</code>, and earns a Weekend/Holiday Duty bonus.
              </li>
            </ul>
          </div>
        </div>

        {/* Attendance % */}
        <div
          style={{
            background: "#f0fdf4",
            border: "1px solid #bbf7d0",
            borderRadius: 10,
            padding: "12px 14px",
            marginBottom: 12,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 13.5, color: "#166534", marginBottom: 4 }}>
            <CheckCircle2 size={16} /> 1. Attendance % (Verified Presence Rate)
          </div>
          <div style={{ fontSize: 12.5, color: "#14532d", lineHeight: 1.55 }}>
            <div>
              <code>
                Accounted Days = On-Time Days + Late Days + Early-Departure-Only Days + Official Duty Days + Approved Leave Days
              </code>
            </div>
            <div style={{ marginTop: 4 }}>
              <strong>Formula:</strong>{" "}
              <code>Attendance % = min(100%, (Accounted Days ÷ Actionable Days) × 100)</code>
            </div>
            <div style={{ marginTop: 6, color: "#166534" }}>
              <strong>Institutional Fairness Rule (Single-Punch Protection):</strong> When computing the composite Performance Score, TBC-AIHRMS uses{" "}
              <code>Effective Attendance % = ((Accounted Days + 0.70 × Incomplete Biometric Scan Days) ÷ Actionable Days) × 100</code>. Days with a single check-in/check-out or identical timestamp receive{" "}
              <strong>70% partial presence credit</strong> so a forgotten exit scan is never treated like an unverified absence (0%).
            </div>
          </div>
        </div>

        {/* Punctuality % */}
        <div
          style={{
            background: "#eff6ff",
            border: "1px solid #bfdbfe",
            borderRadius: 10,
            padding: "12px 14px",
            marginBottom: 12,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 13.5, color: "#1e40af", marginBottom: 4 }}>
            <Clock size={16} /> 2. Punctuality % (Schedule Adherence Rate)
          </div>
          <div style={{ fontSize: 12.5, color: "#1e3a8a", lineHeight: 1.55 }}>
            <div>
              <code>
                Attended Work Days = On-Time Days + Late Days + Early-Departure-Only Days + Official Duty Days
              </code>
            </div>
            <div style={{ marginTop: 4 }}>
              <strong>Formula:</strong>{" "}
              <code>Punctuality % = ((On-Time Days + Official Duty Days) ÷ Attended Work Days) × 100</code>
            </div>
            <div style={{ marginTop: 6 }}>
              Measures what share of attended workdays complied with the assigned shift&apos;s grace-adjusted check-in and check-out windows. Arriving after the grace period (<code>LATE</code>) or leaving before shift end (<code>EARLY_DEPARTURE</code>) lowers Punctuality %. Staff on Approved Leave for the entire window with zero unverified absences retain <code>100%</code>.
            </div>
          </div>
        </div>

        {/* Biometric Scan Completion % */}
        <div
          style={{
            background: "#f8fafc",
            border: "1px solid #cbd5e1",
            borderRadius: 10,
            padding: "12px 14px",
            marginBottom: 12,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 13.5, color: "#334155", marginBottom: 4 }}>
            <ShieldCheck size={16} /> 3. Biometric Scan Completion % (15% Sub-Component)
          </div>
          <div style={{ fontSize: 12.5, color: "#334155", lineHeight: 1.55 }}>
            <strong>Formula:</strong>{" "}
            <code>Biometric Completion % = (Complete Check-In &amp; Check-Out Days ÷ Total Days with Any Biometric Scan) × 100</code>
            <div style={{ marginTop: 4 }}>
              Encourages complete First-In and Last-Out scanning discipline without treating missing exit punches as absences.
            </div>
          </div>
        </div>

        {/* Composite Performance Score */}
        <div
          style={{
            background: "#fffbeb",
            border: "1px solid #fde68a",
            borderRadius: 10,
            padding: "12px 14px",
            marginBottom: 14,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 13.5, color: "#92400e", marginBottom: 6 }}>
            <Award size={16} /> 4. Composite Performance Score (0 – 100%)
          </div>
          <div style={{ fontSize: 12.5, color: "#78350f", lineHeight: 1.6 }}>
            <div
              style={{
                background: "#ffffff",
                border: "1px solid #fcd34d",
                padding: "8px 10px",
                borderRadius: 8,
                marginBottom: 8,
                fontFamily: "monospace",
                fontSize: 12,
              }}
            >
              Performance Score = clamp(0, 100, (0.55 × Effective Attendance %) + (0.30 × Punctuality %) + (0.15 × Biometric Completion %) + Weekend Bonus − Lateness Penalty)
            </div>
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              <li>
                <strong>55% Weight — Effective Attendance %:</strong> Primary measure of verified presence across actionable workdays.
              </li>
              <li>
                <strong>30% Weight — Punctuality %:</strong> Timely arrival within shift grace window and full-shift completion.
              </li>
              <li>
                <strong>15% Weight — Biometric Scan Completion %:</strong> Proper paired Check-In &amp; Check-Out scanning.
              </li>
              <li>
                <strong>Weekend / Holiday Duty Bonus (+0.75 pts/day, max +3.0 pts):</strong> Recognizes broadcast, technical, and newsroom staff covering weekend/holiday operations.
              </li>
              <li>
                <strong>Cumulative Lateness Deduction (−1.0 pt per 60 late mins, max −5.0 pts):</strong> Distinguishes brief 5-minute delays from chronic multi-hour lateness.
              </li>
            </ul>
          </div>
        </div>

        {/* Performance Tiers */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
            gap: 10,
            fontSize: 12,
          }}
        >
          <div style={{ background: "#dcfce7", color: "#166534", padding: "10px 12px", borderRadius: 8 }}>
            <strong>EXCELLENT (≥ 85.0%)</strong>
            <div style={{ marginTop: 3 }}>Score ≥ 85.0% with no critical attendance or chronic lateness flags.</div>
          </div>
          <div style={{ background: "#dbeafe", color: "#1e40af", padding: "10px 12px", borderRadius: 8 }}>
            <strong>SATISFACTORY (70.0% – 84.9%)</strong>
            <div style={{ marginTop: 3 }}>Score between 70.0% and 84.9% with acceptable attendance consistency.</div>
          </div>
          <div style={{ background: "#fee2e2", color: "#991b1b", padding: "10px 12px", borderRadius: 8 }}>
            <strong>UNDERPERFORMING (&lt; 70.0% or Flagged)</strong>
            <div style={{ marginTop: 3 }}>
              Score &lt; 70.0%, OR unverified missing days ≥ 20% of actionable days, OR ≥ 4 late arrivals representing ≥ 35% of attended workdays.
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
