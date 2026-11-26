// The three portals: who may enter each, and how it is presented on the home screen.

import { Building2, ClipboardCheck, ShieldCheck } from "lucide-react";
import { type ReactNode } from "react";

import { type User } from "../../api/types";

export type Portal = "provider" | "reviewer" | "admin";

export const ROLE_OF: Record<Portal, User["role"]> = {
  provider: "provider_office",
  reviewer: "reviewer",
  admin: "admin",
};

type PortalInfo = {
  label: string;
  dot: string; // the small coloured dot in the top bar
  color: string; // the portal's accent (icon chips, sign-in side panel)
  tint: string; // its pale background
  gradient: string; // the portal's signature gradient (icon tiles, sign-in panel, page banner)
  icon: ReactNode;
  blurb: string;
  perks: string[]; // what you can do there, shown beside the sign-in form
};

export const PORTAL: Record<Portal, PortalInfo> = {
  provider: {
    label: "Provider portal",
    dot: "#0060D6",
    color: "#0060D6",
    tint: "#E8F1FD",
    gradient: "linear-gradient(135deg, #0060d6 0%, #00b4d8 100%)",
    icon: <Building2 size={22} />,
    blurb: "Choose your facility, then request prior authorizations and manage that facility's physicians and members.",
    perks: [
      "Four checked steps from eligibility to PDF",
      "See your facility's cases and their outcomes",
      "Add physicians and members with the right approvals",
    ],
  },
  reviewer: {
    label: "Reviewer portal",
    dot: "#07A61A",
    color: "#057A13",
    tint: "#E8FCE8",
    gradient: "linear-gradient(135deg, #047857 0%, #2dd4bf 100%)",
    icon: <ClipboardCheck size={22} />,
    blurb: "Pick up cases from the queue, review the clinical picture and decide: affirm, non-affirm or dismiss.",
    perks: [
      "Your cases, the open queue and every case, with filters",
      "Anyone can read a case; only its assigned reviewer decides",
      "Decisions are final and fully audited",
    ],
  },
  admin: {
    label: "Admin portal",
    dot: "#FF8000",
    color: "#4338ca",
    tint: "#EEEBFF",
    gradient: "linear-gradient(135deg, #4338ca 0%, #a855f7 100%)",
    icon: <ShieldCheck size={22} />,
    blurb:
      "See every facility, physician and member. Approve new facilities and physicians, and send decision letters.",
    perks: [
      "Case folders: unassigned, open and closed",
      "Approve facilities, physicians and letters",
      "Every member, facility and audit trail in one place",
    ],
  },
};

export const portalOf = (role: User["role"]): Portal | undefined =>
  (Object.keys(ROLE_OF) as Portal[]).find((p) => ROLE_OF[p] === role);
