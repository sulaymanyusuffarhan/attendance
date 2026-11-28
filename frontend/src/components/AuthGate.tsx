"use client";

import React, { useState } from "react";
import { ShieldCheck, KeyRound, Lock, LogIn } from "lucide-react";
import { apiFetch, storeTokens } from "@/lib/api";
import { UserProfile } from "@/lib/types";

interface LoginScreenProps {
  onAuthenticated: (user: UserProfile) => void;
}

const DEV_PERSONAS = [
  { label: "HR Admin (Mikocheni)", username: "neema.mwakasege", role: "HR_ADMIN — Full HR, Org & Approvals" },
  { label: "IT Admin (Mikocheni)", username: "baraka.kileo", role: "IT_ADMIN — ZKTeco Upload & Reconciliation" },
  { label: "System Admin", username: "sys.admin", role: "SYSTEM_ADMIN — Users, RBAC, Config & Backups" },
  { label: "Technical Director", username: "juma.nchimbi", role: "DIRECTOR — Technical Services Scope" },
  { label: "ICT Section Manager", username: "halima.kassim", role: "SECTION_MANAGER — ICT Section Scope" },
  { label: "Shift Coord / Team Lead", username: "kelvin.mushi", role: "TEAM_LEAD & SHIFT_COORDINATOR" },
  { label: "Employee (Tazara Radio)", username: "salma.bakari", role: "EMPLOYEE — Self-Service Only" },
];

export function LoginScreen({ onAuthenticated }: LoginScreenProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [mfaRequired, setMfaRequired] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await fetch("/api/auth/login/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: username.trim(),
          password,
          mfa_code: mfaCode.trim() || undefined,
        }),
      });
      const data = await res.json();
      if (res.status === 202 && data?.mfa_required) {
        setMfaRequired(true);
        setLoading(false);
        return;
      }
      if (!res.ok) {
        setError(data?.detail || "Authentication failed.");
        setLoading(false);
        return;
      }
      storeTokens(data.access, data.refresh);
      onAuthenticated(data.user);
    } catch (err: any) {
      setError(err?.message || "Unable to connect to authentication service.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "24px",
        background: "linear-gradient(145deg, #07265c 0%, #0b3d91 45%, #1e293b 100%)",
      }}
    >
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))",
          maxWidth: "960px",
          width: "100%",
          background: "#ffffff",
          borderRadius: "20px",
          overflow: "hidden",
          boxShadow: "0 24px 48px rgba(0, 0, 0, 0.28)",
        }}
      >
        <div
          style={{
            padding: "36px 32px",
            background: "linear-gradient(160deg, #0b3d91 0%, #154c9c 100%)",
            color: "#ffffff",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
          }}
        >
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: "14px", marginBottom: "14px" }}>
              <img
                src="/tbc-logo.png"
                alt="Tanzania Broadcasting Corporation (TBC) — Ukweli na Uhakika"
                style={{
                  width: "84px",
                  height: "auto",
                  borderRadius: "10px",
                  boxShadow: "0 6px 18px rgba(0, 0, 0, 0.35)",
                  background: "#000000",
                  padding: "4px",
                }}
              />
              <div>
                <span className="brand-badge">TANZANIA BROADCASTING CORPORATION</span>
                <div style={{ fontSize: "12px", fontWeight: 700, letterSpacing: "0.04em", marginTop: "6px", color: "#fde047" }}>
                  UKWELI NA UHAKIKA
                </div>
              </div>
            </div>
            <h1 style={{ fontSize: "23px", margin: "6px 0 8px", lineHeight: 1.25 }}>
              TBC Attendance Intelligence &amp; HR Monitoring System
            </h1>
            <p style={{ fontSize: "13.5px", opacity: 0.9, marginBottom: "20px" }}>
              Centralized biometric attendance reconciliation, shift management, official duty tracking, and HR verification across Mikocheni and Tazara offices.
            </p>
            <div
              style={{
                background: "rgba(255,255,255,0.1)",
                borderRadius: "12px",
                padding: "14px",
                fontSize: "12px",
              }}
            >
              <div style={{ fontWeight: 700, marginBottom: "6px", display: "flex", alignItems: "center", gap: 6 }}>
                <ShieldCheck size={16} /> Institutional Governance Principles
              </div>
              <ul style={{ margin: 0, paddingLeft: "18px", lineHeight: 1.6 }}>
                <li>Deterministic schedule-aware attendance analysis</li>
                <li>Separates attendance compliance, biometric quality &amp; HR verification</li>
                <li>Role-based &amp; organizational-hierarchy access control</li>
                <li>Full immutable institutional audit trail</li>
              </ul>
            </div>
          </div>

          <div style={{ marginTop: "24px" }}>
            <div style={{ fontSize: "11px", fontWeight: 700, textTransform: "uppercase", opacity: 0.85, marginBottom: "8px" }}>
              Local Development / Evaluation Quick-Fill (Dev Mode Only)
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
              {DEV_PERSONAS.map((p) => (
                <button
                  key={p.username}
                  type="button"
                  onClick={() => {
                    setUsername(p.username);
                    setPassword("TbcDev@2026!");
                    setError(null);
                  }}
                  title={p.role}
                  style={{
                    background: "rgba(255,255,255,0.16)",
                    color: "#ffffff",
                    border: "1px solid rgba(255,255,255,0.28)",
                    borderRadius: "999px",
                    padding: "4px 10px",
                    fontSize: "11.5px",
                    cursor: "pointer",
                  }}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <form onSubmit={handleSubmit} style={{ padding: "36px 32px", display: "flex", flexDirection: "column", justifyContent: "center" }}>
          <h2 style={{ margin: "0 0 4px", fontSize: "20px", color: "#0f172a" }}>Authorized Sign-In</h2>
          <p style={{ margin: "0 0 20px", fontSize: "13px", color: "#475569" }}>
            Sign in with your TBC institutional username (<code>firstname.lastname</code>).
          </p>

          {error && <div className="alert-error">{error}</div>}

          <div className="field" style={{ marginBottom: "14px" }}>
            <label htmlFor="login-username">Institutional Username</label>
            <input
              id="login-username"
              type="text"
              placeholder="e.g. neema.mwakasege"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              autoComplete="username"
            />
          </div>

          <div className="field" style={{ marginBottom: "16px" }}>
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              autoComplete="current-password"
            />
          </div>

          {mfaRequired && (
            <div className="field" style={{ marginBottom: "16px" }}>
              <label htmlFor="login-mfa">6-Digit Authenticator Code (MFA)</label>
              <input
                id="login-mfa"
                type="text"
                inputMode="numeric"
                maxLength={6}
                placeholder="000000"
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                required
              />
            </div>
          )}

          <button type="submit" className="btn btn-primary" disabled={loading} style={{ padding: "11px 18px", fontSize: "14px" }}>
            <LogIn size={16} />
            {loading ? "Verifying Credentials..." : "Sign In to TBC-AIHRMS"}
          </button>

          <p style={{ fontSize: "11.5px", color: "#64748b", marginTop: "18px", marginBottom: 0 }}>
            <Lock size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
            Unauthorized access is prohibited and logged in the institutional security audit trail.
          </p>
        </form>
      </div>
    </div>
  );
}

interface ForcePasswordChangeProps {
  user: UserProfile;
  onPasswordChanged: (updatedUser: UserProfile) => void;
  onLogout: () => void;
}

export function ForcePasswordChangeScreen({
  user,
  onPasswordChanged,
  onLogout,
}: ForcePasswordChangeProps) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function handleChange(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError("New password and confirmation do not match.");
      return;
    }
    setSaving(true);
    try {
      const data = await apiFetch("/api/auth/change-password/", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      storeTokens(data.access, data.refresh);
      onPasswordChanged(data.user);
    } catch (err: any) {
      setError(err?.message || "Failed to change password.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" style={{ background: "#0f172a" }}>
      <form className="modal-panel" onSubmit={handleChange} style={{ maxWidth: 480 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 10 }}>
          <img
            src="/tbc-logo.png"
            alt="TBC Logo"
            style={{ width: 52, height: "auto", borderRadius: 8, background: "#000", padding: 3 }}
          />
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <KeyRound size={20} color="#0b3d91" />
            <h2 style={{ margin: 0, fontSize: 18 }}>Mandatory First-Login Password Update</h2>
          </div>
        </div>
        <p style={{ fontSize: 13, color: "#475569", marginTop: 0 }}>
          Welcome, <strong>{user.full_name || user.username}</strong>. For institutional security, you must replace your one-time temporary password (minimum 10 characters) before accessing TBC-AIHRMS.
        </p>

        {error && <div className="alert-error">{error}</div>}

        <div className="field" style={{ marginBottom: 12 }}>
          <label>Temporary / Current Password</label>
          <input
            type="password"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            required
          />
        </div>
        <div className="field" style={{ marginBottom: 12 }}>
          <label>New Strong Password (min. 10 characters)</label>
          <input
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            required
            minLength={10}
          />
        </div>
        <div className="field" style={{ marginBottom: 18 }}>
          <label>Confirm New Password</label>
          <input
            type="password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            required
            minLength={10}
          />
        </div>

        <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
          <button type="button" className="btn btn-outlined" onClick={onLogout}>
            Sign Out
          </button>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? "Updating..." : "Activate Account & Continue"}
          </button>
        </div>
      </form>
    </div>
  );
}
