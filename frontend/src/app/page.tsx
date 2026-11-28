"use client";

import React, { useEffect, useState } from "react";
import {
  LayoutDashboard,
  Upload,
  Network,
  Users,
  CalendarClock,
  MapPin,
  FileCheck2,
  BarChart3,
  AlertTriangle,
  ClipboardCheck,
  FileSpreadsheet,
  UserCog,
  Bell,
  ScrollText,
  Settings,
  LogOut,
  Menu,
} from "lucide-react";
import { apiFetch, clearTokens, getStoredTokens, unwrapList } from "@/lib/api";
import { getVisibleNavItems } from "@/lib/navigation";
import { NavSectionId, UserProfile } from "@/lib/types";
import { ForcePasswordChangeScreen, LoginScreen } from "@/components/AuthGate";
import { DashboardAndAnalyticsModule } from "@/components/DashboardAndAnalyticsModule";
import { BiometricsUploadModule } from "@/components/BiometricsUploadModule";
import { OrganizationalExplorerModule } from "@/components/OrganizationalExplorerModule";
import { EmployeesAndProfileModule } from "@/components/EmployeesAndProfileModule";
import { SchedulesAndShiftsModule } from "@/components/SchedulesAndShiftsModule";
import { DutyLeaveAnomaliesReviewModule } from "@/components/DutyLeaveAnomaliesReviewModule";
import { ReportsGovernanceModule } from "@/components/ReportsGovernanceModule";

const ICON_MAP: Record<NavSectionId, React.ReactNode> = {
  dashboard: <LayoutDashboard size={17} />,
  uploads: <Upload size={17} />,
  organization: <Network size={17} />,
  employees: <Users size={17} />,
  schedules: <CalendarClock size={17} />,
  "official-duty": <MapPin size={17} />,
  exceptions: <FileCheck2 size={17} />,
  analytics: <BarChart3 size={17} />,
  anomalies: <AlertTriangle size={17} />,
  "hr-review": <ClipboardCheck size={17} />,
  reports: <FileSpreadsheet size={17} />,
  users: <UserCog size={17} />,
  notifications: <Bell size={17} />,
  audit: <ScrollText size={17} />,
  settings: <Settings size={17} />,
};

export default function TBCAIHrmsWorkspace() {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [booting, setBooting] = useState(true);
  const [activeSection, setActiveSection] = useState<NavSectionId>("dashboard");
  const [drawerOpen, setDrawerOpen] = useState(false);

  const [focusedEmployeeId, setFocusedEmployeeId] = useState<number | null>(null);
  const [focusedUnitId, setFocusedUnitId] = useState<number | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);

  async function refreshNotificationsCount() {
    try {
      const res = await apiFetch("/api/core/notifications/?is_read=false&page_size=50");
      setUnreadCount(unwrapList(res).length);
    } catch {
      setUnreadCount(0);
    }
  }

  useEffect(() => {
    async function restoreSession() {
      const { access } = getStoredTokens();
      if (!access) {
        setBooting(false);
        return;
      }
      try {
        const me = await apiFetch<UserProfile>("/api/auth/me/");
        setUser(me);
      } catch {
        clearTokens();
      } finally {
        setBooting(false);
      }
    }
    restoreSession();
  }, []);

  useEffect(() => {
    if (user && !user.must_change_password) {
      refreshNotificationsCount();
    }
  }, [user]);

  async function handleLogout() {
    const { refresh } = getStoredTokens();
    try {
      await apiFetch("/api/auth/logout/", {
        method: "POST",
        body: JSON.stringify({ refresh }),
      });
    } catch {
      // Ignore logout transport errors
    }
    clearTokens();
    setUser(null);
    setActiveSection("dashboard");
  }

  if (booting) {
    return (
      <div
        style={{
          minHeight: "100vh",
          display: "flex",
          flexDirection: "column",
          gap: 14,
          alignItems: "center",
          justifyContent: "center",
          color: "#0b3d91",
          fontWeight: 600,
        }}
      >
        <img
          src="/tbc-logo.png"
          alt="Tanzania Broadcasting Corporation (TBC)"
          style={{ width: 92, height: "auto", borderRadius: 12, boxShadow: "0 8px 24px rgba(15, 23, 42, 0.18)" }}
        />
        <div>Initializing TBC Attendance Intelligence &amp; HR Monitoring System…</div>
      </div>
    );
  }

  if (!user) {
    return <LoginScreen onAuthenticated={(u) => setUser(u)} />;
  }

  if (user.must_change_password) {
    return (
      <ForcePasswordChangeScreen
        user={user}
        onPasswordChanged={(updated) => setUser(updated)}
        onLogout={handleLogout}
      />
    );
  }

  const navItems = getVisibleNavItems(user);
  const groups = Array.from(new Set(navItems.map((i) => i.group)));
  const currentNav = navItems.find((n) => n.id === activeSection) || navItems[0];

  return (
    <div className="app-shell">
      {/* Permission-Aware Navigation Drawer */}
      <aside className={`nav-drawer ${drawerOpen ? "open" : ""}`} aria-label="Main Institutional Navigation">
        <div className="brand-header" style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <img
            src="/tbc-logo.png"
            alt="TBC — Ukweli na Uhakika"
            style={{
              width: 54,
              height: "auto",
              borderRadius: 8,
              background: "#000000",
              padding: 3,
              flexShrink: 0,
              boxShadow: "0 4px 10px rgba(0,0,0,0.22)",
            }}
          />
          <div>
            <div className="brand-badge">TBC • MIKOCHENI &amp; TAZARA</div>
            <h1 className="brand-title" style={{ marginTop: 4 }}>TBC-AIHRMS</h1>
            <p className="brand-subtitle">Ukweli na Uhakika • HR Intelligence</p>
          </div>
        </div>

        <nav className="nav-list">
          {groups.map((grp) => (
            <React.Fragment key={grp}>
              <div className="nav-section-label">{grp}</div>
              {navItems
                .filter((item) => item.group === grp)
                .map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`nav-item ${activeSection === item.id ? "active" : ""}`}
                    onClick={() => {
                      setActiveSection(item.id);
                      setDrawerOpen(false);
                    }}
                  >
                    {ICON_MAP[item.id]}
                    <span>{item.label}</span>
                    {item.id === "notifications" && unreadCount > 0 && (
                      <span className="nav-badge">{unreadCount}</span>
                    )}
                  </button>
                ))}
            </React.Fragment>
          ))}
        </nav>

        <div style={{ padding: "14px 16px", borderTop: "1px solid #e2e8f0", fontSize: "12px" }}>
          <div style={{ fontWeight: 700, color: "#0f172a" }}>{user.full_name || user.username}</div>
          <div style={{ color: "#64748b", marginBottom: 8 }}>
            @{user.username} {user.office_name ? `• ${user.office_name.split(" ")[1]}` : ""}
          </div>
          <button type="button" className="btn btn-outlined btn-sm" style={{ width: "100%" }} onClick={handleLogout}>
            <LogOut size={13} /> Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="main-area">
        <header className="top-app-bar">
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <button
              type="button"
              className="btn btn-outlined btn-sm mobile-menu-btn"
              onClick={() => setDrawerOpen(!drawerOpen)}
              aria-label="Toggle Navigation Menu"
            >
              <Menu size={16} />
            </button>
            <div>
              <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>
                {currentNav?.label || "Dashboard"}
              </h2>
              <div style={{ fontSize: 11.5, color: "#64748b" }}>
                Tanzania Broadcasting Corporation (TBC) • Central Biometric &amp; HR Intelligence
              </div>
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {(user.roles || []).slice(0, 2).map((r) => (
                <span key={r.id} className="chip chip-info">
                  {r.role_name}
                </span>
              ))}
            </div>
            <button
              type="button"
              className="btn btn-outlined btn-sm"
              onClick={() => setActiveSection("notifications")}
              title="Notifications"
            >
              <Bell size={15} />
              {unreadCount > 0 && <span>({unreadCount})</span>}
            </button>
          </div>
        </header>

        <main className="content-container">
          {activeSection === "dashboard" && (
            <DashboardAndAnalyticsModule
              user={user}
              mode="dashboard"
              onInspectEmployee={(empId) => {
                setFocusedEmployeeId(empId);
                setActiveSection("employees");
              }}
            />
          )}

          {activeSection === "analytics" && (
            <DashboardAndAnalyticsModule
              user={user}
              mode="analytics"
              initialUnitId={focusedUnitId}
              onInspectEmployee={(empId) => {
                setFocusedEmployeeId(empId);
                setActiveSection("employees");
              }}
            />
          )}

          {activeSection === "uploads" && (
            <BiometricsUploadModule
              user={user}
              onNavigateSection={(sec) => setActiveSection(sec)}
            />
          )}

          {activeSection === "organization" && (
            <OrganizationalExplorerModule
              user={user}
              onOpenUnitAnalytics={(uid) => {
                setFocusedUnitId(uid);
                setActiveSection("analytics");
              }}
            />
          )}

          {activeSection === "employees" && (
            <EmployeesAndProfileModule
              user={user}
              focusedEmployeeId={focusedEmployeeId}
              onClearFocusedEmployee={() => setFocusedEmployeeId(null)}
            />
          )}

          {activeSection === "schedules" && <SchedulesAndShiftsModule user={user} />}

          {(activeSection === "official-duty" ||
            activeSection === "exceptions" ||
            activeSection === "anomalies" ||
            activeSection === "hr-review") && (
            <DutyLeaveAnomaliesReviewModule user={user} section={activeSection} />
          )}

          {(activeSection === "reports" ||
            activeSection === "users" ||
            activeSection === "notifications" ||
            activeSection === "audit" ||
            activeSection === "settings") && (
            <ReportsGovernanceModule
              user={user}
              section={activeSection}
              onNotificationsUpdated={refreshNotificationsCount}
            />
          )}
        </main>
      </div>
    </div>
  );
}
