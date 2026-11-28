import { NavSectionId, UserProfile } from "./types";

export interface NavItemSpec {
  id: NavSectionId;
  number: number;
  label: string;
  group: string;
  requiredAnyPermissions: string[];
}

/**
 * Exact 15 Main Navigation modules mandated in Master Prompt Section 19,
 * filtered dynamically by user RBAC permissions.
 */
export const MAIN_NAVIGATION: NavItemSpec[] = [
  {
    id: "dashboard",
    number: 1,
    label: "Dashboard",
    group: "Overview",
    requiredAnyPermissions: ["self.access", "analytics.view_institutional", "analytics.view_scoped"],
  },
  {
    id: "uploads",
    number: 2,
    label: "Report Upload & Processing",
    group: "Biometrics & Structure",
    requiredAnyPermissions: [
      "biometrics.upload_report",
      "biometrics.manage_imports",
      "hr.review_attendance",
      "system.configure",
    ],
  },
  {
    id: "organization",
    number: 3,
    label: "Organizational Structure",
    group: "Biometrics & Structure",
    requiredAnyPermissions: [
      "org.manage_official_structure",
      "org.manage_operational_subdivisions",
      "analytics.view_institutional",
      "analytics.view_scoped",
    ],
  },
  {
    id: "employees",
    number: 4,
    label: "Employee Management",
    group: "Biometrics & Structure",
    requiredAnyPermissions: [
      "hr.manage_employees",
      "hr.review_attendance",
      "analytics.view_scoped",
      "self.access",
    ],
  },
  {
    id: "schedules",
    number: 5,
    label: "Schedule & Shift Management",
    group: "Operations & Self-Service",
    requiredAnyPermissions: ["schedules.manage_templates", "schedules.manage_weekly_shifts", "self.access"],
  },
  {
    id: "official-duty",
    number: 6,
    label: "Official Duty & Travel",
    group: "Operations & Self-Service",
    requiredAnyPermissions: ["duty.manage_assignments", "hr.approve_exceptions", "self.access"],
  },
  {
    id: "exceptions",
    number: 7,
    label: "Leave & Attendance Exceptions",
    group: "Operations & Self-Service",
    requiredAnyPermissions: ["hr.approve_exceptions", "duty.submit_verification", "self.access"],
  },
  {
    id: "analytics",
    number: 8,
    label: "Attendance Analytics",
    group: "Intelligence & Reporting",
    requiredAnyPermissions: ["analytics.view_institutional", "analytics.view_scoped"],
  },
  {
    id: "anomalies",
    number: 9,
    label: "Anomaly Detection",
    group: "Intelligence & Reporting",
    requiredAnyPermissions: [
      "hr.review_attendance",
      "biometrics.manage_imports",
      "analytics.view_scoped",
      "self.access",
    ],
  },
  {
    id: "hr-review",
    number: 10,
    label: "HR Review Centre",
    group: "Intelligence & Reporting",
    requiredAnyPermissions: ["hr.review_attendance", "hr.approve_exceptions", "duty.submit_verification"],
  },
  {
    id: "reports",
    number: 11,
    label: "Reports & Exports",
    group: "Intelligence & Reporting",
    requiredAnyPermissions: ["reports.export", "analytics.view_institutional", "analytics.view_scoped"],
  },
  {
    id: "users",
    number: 12,
    label: "User Management",
    group: "Governance & Security",
    requiredAnyPermissions: ["users.manage"],
  },
  {
    id: "notifications",
    number: 13,
    label: "Notifications",
    group: "Governance & Security",
    requiredAnyPermissions: ["self.access"],
  },
  {
    id: "audit",
    number: 14,
    label: "Audit Trail",
    group: "Governance & Security",
    requiredAnyPermissions: ["audit.view"],
  },
  {
    id: "settings",
    number: 15,
    label: "System Configuration",
    group: "Governance & Security",
    requiredAnyPermissions: ["system.configure"],
  },
];

export function getVisibleNavItems(user: UserProfile | null): NavItemSpec[] {
  if (!user) return [];
  const perms = new Set(user.permissions || []);
  return MAIN_NAVIGATION.filter((item) =>
    item.requiredAnyPermissions.some((p) => perms.has(p))
  );
}
