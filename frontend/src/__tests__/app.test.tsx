import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { getVisibleNavItems, MAIN_NAVIGATION } from "@/lib/navigation";
import { statusChipClass } from "@/lib/api";
import { LoginScreen, ForcePasswordChangeScreen } from "@/components/AuthGate";
import { ScoreMethodologyModal } from "@/components/ScoreMethodologyModal";
import { UserProfile } from "@/lib/types";

const mockEmployeeUser: UserProfile = {
  id: 10,
  username: "salma.bakari",
  email: "salma.bakari@dev.tbc.local",
  full_name: "Salma Bakari",
  is_active: true,
  must_change_password: false,
  mfa_enabled: false,
  roles: [
    {
      id: 1,
      role: 9,
      role_code: "EMPLOYEE",
      role_name: "Employee",
      organizational_unit: null,
      unit_name: null,
      office: 2,
      office_name: "TBC Tazara Office",
      is_active: true,
    },
  ],
  permissions: ["self.access"],
  employee_id: 10,
  personnel_no: "000000010",
  office_name: "TBC Tazara Office",
  unit_name: "Commercial Services Radio Section",
};

const mockHRAdminUser: UserProfile = {
  ...mockEmployeeUser,
  id: 2,
  username: "neema.mwakasege",
  permissions: [
    "org.manage_official_structure",
    "org.manage_operational_subdivisions",
    "hr.manage_employees",
    "hr.review_attendance",
    "hr.approve_exceptions",
    "schedules.manage_templates",
    "schedules.manage_weekly_shifts",
    "duty.manage_assignments",
    "analytics.view_institutional",
    "analytics.view_scoped",
    "reports.export",
    "audit.view",
    "self.access",
  ],
};

describe("TBC-AIHRMS Frontend Navigation, Security Gates & UI Helpers", () => {
  it("defines all 15 required institutional navigation items", () => {
    expect(MAIN_NAVIGATION).toHaveLength(15);
  });

  it("restricts standard Employee navigation to self-service modules only (hides Uploads, HR Review, User Mgmt, Audit, Settings)", () => {
    const visible = getVisibleNavItems(mockEmployeeUser).map((i) => i.id);
    expect(visible).toContain("dashboard");
    expect(visible).toContain("schedules");
    expect(visible).toContain("official-duty");
    expect(visible).toContain("exceptions");
    expect(visible).toContain("notifications");

    expect(visible).not.toContain("uploads");
    expect(visible).not.toContain("hr-review");
    expect(visible).not.toContain("users");
    expect(visible).not.toContain("audit");
    expect(visible).not.toContain("settings");
  });

  it("exposes HR analytics, structure, review, and reporting modules to HR Administrator while keeping System User Mgmt hidden", () => {
    const visible = getVisibleNavItems(mockHRAdminUser).map((i) => i.id);
    expect(visible).toContain("organization");
    expect(visible).toContain("analytics");
    expect(visible).toContain("hr-review");
    expect(visible).toContain("reports");
    expect(visible).not.toContain("users");
    expect(visible).not.toContain("settings");
  });

  it("renders Institutional Sign-In screen with TBC identity and username/password fields", () => {
    render(<LoginScreen onAuthenticated={() => {}} />);
    expect(
      screen.getByText(/TBC Attendance Intelligence & HR Monitoring System/i)
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/Institutional Username/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Password/i)).toBeInTheDocument();
  });

  it("renders Mandatory First-Login Password Update gate when must_change_password is true", () => {
    render(
      <ForcePasswordChangeScreen
        user={{ ...mockEmployeeUser, must_change_password: true }}
        onPasswordChanged={() => {}}
        onLogout={() => {}}
      />
    );
    expect(
      screen.getByText(/Mandatory First-Login Password Update/i)
    ).toBeInTheDocument();
  });

  it("maps IDENTICAL_TIMESTAMPS to warning chip (data quality verification, never danger/absent)", () => {
    expect(statusChipClass("IDENTICAL_TIMESTAMPS")).toBe("chip chip-warning");
    expect(statusChipClass("OFFICIAL_DUTY")).toBe("chip chip-info");
    expect(statusChipClass("ON_TIME")).toBe("chip chip-success");
  });

  it("renders ScoreMethodologyModal explaining Attendance %, Punctuality %, and Composite Performance Score formulas", () => {
    render(<ScoreMethodologyModal open={true} onClose={() => {}} />);
    expect(
      screen.getByText(/How Performance Score, Attendance % & Punctuality % Are Calculated/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/55% Weight — Effective Attendance %/i)).toBeInTheDocument();
    expect(screen.getByText(/30% Weight — Punctuality %/i)).toBeInTheDocument();
    expect(screen.getByText(/15% Weight — Biometric Scan Completion %/i)).toBeInTheDocument();
  });
});
