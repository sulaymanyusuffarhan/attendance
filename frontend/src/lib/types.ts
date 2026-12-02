export interface UserRoleInfo {
  id: number;
  role: number;
  role_code: string;
  role_name: string;
  organizational_unit: number | null;
  unit_name: string | null;
  office: number | null;
  office_name: string | null;
  is_active: boolean;
}

export interface UserProfile {
  id: number;
  username: string;
  email: string;
  full_name: string;
  is_active: boolean;
  must_change_password: boolean;
  mfa_enabled: boolean;
  roles: UserRoleInfo[];
  permissions: string[];
  employee_id: number | null;
  personnel_no: string | null;
  office_name: string | null;
  unit_name: string | null;
}

export interface OrgTreeNode {
  id: number;
  code: string;
  name: string;
  unit_type: string;
  parent: number | null;
  is_official_organogram: boolean;
  is_archived: boolean;
  head_employee: number | null;
  head_employee_name: string | null;
  default_office_name: string | null;
  direct_employee_count: number;
  aggregated_employee_count: number;
  children: OrgTreeNode[];
}

export interface EmployeeRecord {
  id: number;
  personnel_no: string;
  username: string | null;
  first_name: string;
  middle_name: string;
  surname: string;
  full_name: string;
  official_email: string;
  phone_number: string;
  office: number;
  office_name: string;
  office_code: string;
  primary_unit: number;
  primary_unit_name: string;
  primary_unit_type: string;
  directorate_name: string | null;
  section_name: string | null;
  subsection_name: string | null;
  job_title: string;
  reporting_manager: number | null;
  reporting_manager_name: string | null;
  employment_status: string;
  default_schedule: number | null;
  default_schedule_name: string | null;
  default_schedule_code: string | null;
  assignment_effective_date: string;
  is_sample_demo?: boolean;
}

export type NavSectionId =
  | "dashboard"
  | "uploads"
  | "organization"
  | "employees"
  | "schedules"
  | "official-duty"
  | "exceptions"
  | "analytics"
  | "anomalies"
  | "hr-review"
  | "reports"
  | "users"
  | "notifications"
  | "audit"
  | "settings";
