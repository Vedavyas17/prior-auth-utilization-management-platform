// Every fixed value the UI uses, in one place: labels, option lists, storage keys and the API prefix.
// (Backend equivalents live in backend/app/constants.py.)

/** Characters used for the demo "Test ID" button (no 0/O/1/I/L to avoid look-alikes). */
export const MEMBER_NUMBER_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";

export const API_BASE = "/api"; // Vite proxies this prefix to the FastAPI service (see vite.config.ts)

/** localStorage key holding the signed-in session token. Sign-out removes it. */
export const SESSION_STORAGE_KEY = "pa.session";

export const STATUS_LABEL: Record<string, string> = {
  ready_for_review: "Ready for review",
  in_review: "In review",
  affirm: "Affirm",
  non_affirm: "Non-affirm",
  dismissal: "Dismissal",
};

export const STATES =
  "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split(
    " ",
  );

export const ZONES = [
  ["America/New_York", "Eastern (New York)"],
  ["America/Chicago", "Central (Chicago)"],
  ["America/Denver", "Mountain (Denver)"],
  ["America/Phoenix", "Arizona (no daylight saving)"],
  ["America/Los_Angeles", "Pacific (Los Angeles)"],
  ["America/Anchorage", "Alaska"],
  ["Pacific/Honolulu", "Hawaii"],
];

export const FACILITY_TYPES = [
  ["physician_office", "Physician office"],
  ["hospital_outpatient", "Hospital outpatient"],
  ["ambulatory_surgery_center", "Ambulatory surgery center"],
  ["home", "Home health"],
];

export const PARTS = [
  ["B", "Part B (physician office, surgery center, home)"],
  ["A", "Part A (hospital outpatient)"],
];

/** A Part A case is for hospital outpatient; Part B for office / surgery center / home. The server enforces the same. */
export const PLACES_BY_PART: Record<string, string[][]> = {
  A: [["hospital_outpatient", "Hospital outpatient"]],
  B: [
    ["physician_office", "Physician office"],
    ["ambulatory_surgery_center", "Ambulatory surgery center"],
    ["home", "Home"],
  ],
};

export const STEPS = ["Provider & facility", "Member", "Clinical details", "PDF & submit"];

export const DISMISSAL_REASONS = [
  ["duplicate_request", "Duplicate request"],
  ["insufficient_documentation", "Insufficient documentation"],
  ["ineligible_request", "Ineligible request"],
  ["withdrawn_by_provider", "Withdrawn by provider"],
  ["other", "Other"],
];

/** Heading of each admin case folder (the sub-tab icons live with the component). */
export const BUCKET_TITLE: Record<"unassigned" | "open" | "affirm" | "non_affirm" | "dismissal" | "all", string> = {
  unassigned: "Unassigned: ready for review, no reviewer yet",
  open: "Open: with a reviewer, not decided yet",
  affirm: "Closed: affirmed",
  non_affirm: "Closed: non-affirmed",
  dismissal: "Closed: dismissed",
  all: "All cases",
};

/** What the provider may choose in step 4. The review window shown matches backend Settings (sla_days_*). */
export const PRIORITY_OPTIONS = [
  ["standard", "Standard (review due in 3 days)"],
  ["expedited", "Expedited (review due in 2 days)"],
] as const;

/** Shown in the footer of every screen. */
export const COPYRIGHT_OWNER = "Vedavyas Chakkirala";

/** Home screen: the trust points under the headline and the five steps a case goes through. */
export const HOME_POINTS = [
  { title: "Every step audited", detail: "Who did what, and when, is recorded and can never be changed." },
  { title: "Role-based access", detail: "Each account opens only its own portal and sees only its own data." },
  { title: "Two-person letters", detail: "A decision letter leaves only after an admin approves it." },
] as const;

export const CASE_FLOW = [
  {
    who: "Provider",
    title: "Submits the request",
    detail: "Four checked steps: provider, member, clinical details, PDF.",
  },
  { who: "Admin", title: "Assigns a reviewer", detail: "Or a reviewer claims the case from the queue." },
  { who: "Reviewer", title: "Decides", detail: "Affirm, non-affirm or dismiss, with reasons. Final." },
  { who: "Admin", title: "Approves the letters", detail: "Nothing is visible outside the plan until then." },
  { who: "Provider", title: "Gets the outcome", detail: "UTN, letter and PDF, and a fax to the physician." },
] as const;
