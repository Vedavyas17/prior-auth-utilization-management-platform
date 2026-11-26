// Shapes of the API's JSON responses (kept next to the client so the two change together).

export type ErrorDetail = { code: string; message: string; field?: string; fix?: string };

export type Role = "member" | "provider_office" | "reviewer" | "admin";

export type User = {
  id: string;
  username?: string;
  email?: string | null;
  display_name: string;
  role: Role;
  facility_id?: string | null;
  facility_name?: string | null;
};

export type Procedure = {
  id: string;
  line_number: number;
  code: string;
  description: string;
  is_primary: boolean;
  units: number;
  decision: string | null;
  decision_reason: string | null;
  status?: string;
  modifier?: string | null;
  decision_date?: string | null;
};

export type Delivery = {
  channel: string;
  status: "queued" | "sent" | "failed";
  destination: string | null;
  recipient_npi: string;
  attempts: number;
  last_error: string | null;
  sent_at: string | null;
};

export type Letter = {
  tracking_id: string;
  recipient: string;
  kind: string;
  subject: string;
  body: string;
  created_at: string;
  delivery?: Delivery | null;
};

/** One shape for every audience's case view; fields a role may not see are simply absent. */
export type Case = {
  id: string;
  case_number: string;
  case_name?: string;
  status: string;
  utn: string | null;
  procedures: Procedure[];
  date_of_service: string;
  submitted_at: string;
  decided_at: string | null;
  // provider + reviewer + admin
  place_of_service?: string;
  part_type?: string;
  diagnosis_code?: string;
  diagnosis_description?: string | null;
  physician_name?: string;
  requester_name?: string;
  submitted_by?: string;
  document?: { id: string; filename: string; size_bytes: number };
  letter?: Letter | null;
  provider_letter?: Letter | null;
  member_letter?: Letter | null;
  member_name?: string;
  member_number?: string;
  dismissal_reason_code?: string | null;
  dismissal_detail?: string | null;
  decision_reason?: string | null;
  // reviewer + admin
  member?: {
    name: string;
    member_number: string;
    date_of_birth: string;
    gender?: string | null;
    address?: string | null;
  };
  facility_name?: string;
  clinical_note?: string | null;
  assigned_reviewer_id?: string | null;
  assigned_reviewer_name?: string | null;
  assigned_at?: string | null;
  eligibility?: { provider: CheckResult; member: CheckResult } | null;
  letters_released?: boolean;
  letters_released_at?: string | null;
  letters_released_by?: string | null;
  // Extended case fields (provider + reviewer + admin)
  unique_id?: string;
  case_type?: string;
  request_type?: string;
  priority?: string;
  due_date?: string;
  created_via?: string;
  previous_case_number?: string | null;
  service_request_end_date?: string | null;
  place_of_service_code?: string | null;
  claim_id?: string | null;
  in_review_at?: string | null;
  updated_at?: string | null;
  last_updated_by_name?: string | null;
  version?: number;
  // detail page (provider + reviewer + admin)
  facility_id?: string;
  facility_npi?: string;
  physician_id?: string;
  physician_npi?: string;
  member_date_of_birth?: string;
  reviewed_by?: string | null;
  decided_by_name?: string | null;
  assigned_by_name?: string | null;
  timeline?: { at: string; label: string; actor: string | null; detail: string | null }[];
  // member
  requested_by?: string;
};

export type CheckResult = Record<string, unknown>;

export type Page<T> = { items: T[]; total: number };

export type EntityElig = {
  npi: string;
  name: string | null;
  found: boolean;
  eligible: boolean;
  required_part_type: string;
  enrollment: {
    part_type: string;
    status: string;
    mac_name: string;
    medicare_id: string;
    effective_date: string;
    end_date: string | null;
  } | null;
  reasons: ErrorDetail[];
};

export type ProviderElig = {
  check_id: string;
  eligible: boolean;
  date_of_service: string;
  part_type: string;
  place_of_service: string;
  facility: EntityElig;
  physician: EntityElig;
  reasons: ErrorDetail[];
};

export type MemberElig = {
  check_id: string;
  eligible: boolean;
  date_of_service: string;
  plan_name: string | null;
  plan_status: string | null;
  coverage_start: string | null;
  coverage_end: string | null;
  reasons: ErrorDetail[];
  member: { member_number: string; name: string; date_of_birth: string } | null;
};

export type ProviderContext = {
  facility: {
    id: string;
    name: string;
    npi: string;
    facility_type: string;
    state: string;
    timezone: string;
    parts: string[];
  };
  physicians: { id: string; name: string; npi: string; specialty: string | null; parts: string[] }[];
  requesters: { id: string; name: string; title: string | null }[];
};

export type Code = {
  code: string;
  description: string;
  requires_prior_auth?: boolean | null;
  max_requested_units?: number | null;
  guideline_id?: string | null;
};

// ---------------------------------------------------------------- registry
export type MemberReg = {
  id: string;
  member_number: string;
  name: string;
  date_of_birth: string;
  coverage_in_force: boolean;
  coverage_starts?: string | null;
  plan_name: string | null;
  approved_by: string | null;
  facilities: string[];
};

export type EnrollmentReg = {
  id: string;
  part_type: string;
  status: string;
  mac_name: string;
  medicare_id: string;
  effective_date: string;
  end_date: string | null;
  in_force: boolean;
};

export type PhysicianReg = {
  id: string;
  name: string;
  npi: string;
  specialty: string | null;
  state: string;
  fax_number: string | null;
  parts: string[];
  verified: boolean;
  approval_status: "awaiting_facility" | "awaiting_admin" | "approved" | "rejected";
  rejection_reason: string | null;
  facilities: string[];
  enrollments: EnrollmentReg[];
};

export type FacilityReg = {
  id: string;
  name: string;
  npi: string;
  facility_type: string;
  state: string;
  timezone: string;
  parts: string[];
  verified: boolean;
  physician_count: number;
  member_count: number;
  staff: string[];
};

export type PhysicianApproval = {
  facility_id: string;
  facility_name: string;
  requested_by: string | null;
  requested_at: string | null;
  facility_approved_by: string | null;
  facility_approved_at: string | null;
  physician: PhysicianReg;
};

export type FacilityRequest = {
  id: string;
  name: string;
  npi: string;
  facility_type: string;
  state: string;
  timezone: string;
  staff_display_name: string;
  username: string | null;
  requester_name: string | null;
  enrollments: { part_type: string; medicare_id: string; mac_name: string; effective_date: string }[];
  status: string;
  submitted_at: string;
  rejection_reason: string | null;
};

export type FacilityDetail = {
  facility: FacilityReg;
  physicians: PhysicianReg[];
  members: MemberReg[];
  case_count: number;
};

export type MemberDetail = {
  member: MemberReg;
  coverages: { plan_name: string; start_date: string; end_date: string | null }[];
  facilities: { facility_name: string; approved_by: string; approved_at: string | null }[];
  cases: { id: string; case_number: string; case_name: string; status: string; facility_name: string }[];
};

export type VerificationQueue = {
  facility_requests: FacilityRequest[];
  physician_approvals: PhysicianApproval[];
  facilities: FacilityReg[];
  physicians: PhysicianReg[];
  members: MemberReg[];
};

export type RegistryEvent = {
  id: number;
  occurred_at: string;
  actor_name: string;
  actor_role: string;
  action: string;
  entity_type: string;
  facility_name: string | null;
  details: Record<string, unknown>;
};

/** Result of looking up the UTN of a non-affirmed case that is being challenged by a resubmission. */
export type ResubmissionLookup = {
  previous_case_number: string;
  previous_case_created: string;
  physician_npi: string;
  physician_name: string;
  member_number: string;
  member_name: string;
  earliest_date_of_service: string;
  valid_until: string;
  problems: ErrorDetail[];
};

/** A reviewer login, as the admin's Reviewers tab lists it. */
export type ReviewerReg = {
  id: string;
  display_name: string;
  username: string | null;
  email: string | null;
  is_active: boolean;
  open_cases: number;
  created_at: string;
};
