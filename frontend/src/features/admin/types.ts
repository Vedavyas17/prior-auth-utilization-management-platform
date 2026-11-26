// Shapes used only by the admin portal.

export type Audit = {
  id: number;
  occurred_at: string;
  action: string;
  actor_name: string;
  actor_role: string;
  from_status?: string | null;
  to_status: string;
  details: Record<string, unknown>;
};

export type Workload = {
  unassigned_in_queue: number;
  letters_awaiting_release: number;
  reviewers: { reviewer_id: string; name: string; open_cases: number }[];
};

export type Attempt = {
  tracking_id: string;
  created_at: string;
  outcome: string;
  errors: { code: string; field?: string; message: string }[];
};

export type CheckRow = {
  id: string;
  kind: string;
  eligible: boolean;
  created_at: string;
  result: {
    reasons?: { code: string; message: string }[];
    facility?: { reasons: { code: string }[] };
    physician?: { reasons: { code: string }[] };
  };
};

export type DeliveryRow = {
  letter_tracking_id: string;
  case_number: string;
  status: string;
  recipient_name: string;
  recipient_npi: string;
  destination: string | null;
  attempts: number;
  last_error: string | null;
  sent_at: string | null;
};

export type Bucket = "unassigned" | "open" | "affirm" | "non_affirm" | "dismissal" | "all";

export type Summary = {
  counts: Record<Bucket, number>;
  procedure_codes: { code: string; description: string; cases: number }[];
};
