// Helpers shared by the registry screens.

import { Sparkles } from "lucide-react";

import { type MemberReg, type PhysicianReg } from "../../api/types";
import { Field } from "../../components/ui";
import { MBI_LETTERS } from "../../constants";

// ---------------------------------------------------------------- demo helpers: valid-looking identifiers
export const luhnOk = (d: string) => {
  let t = 0;
  [...d].reverse().forEach((ch, i) => {
    let n = +ch;
    if (i % 2 === 1) {
      n *= 2;
      if (n > 9) n -= 9;
    }
    t += n;
  });
  return t % 10 === 0;
};

/** A syntactically valid NPI (real check digit) for demo data. */
export const suggestNpi = (lead: "1" | "2") => {
  const stem = lead + Array.from({ length: 8 }, () => Math.floor(Math.random() * 10)).join("");
  for (let c = 0; c < 10; c++) if (luhnOk(`80840${stem}${c}`)) return stem + c;
  return stem + "0";
};

/** A made-up but correctly shaped MBI: digit 1-9, letter, letter/digit, digit, letter, letter/digit, digit, letter, letter, digit, digit. */
export const suggestMemberNumber = () => {
  const pick = (chars: string) => chars[Math.floor(Math.random() * chars.length)];
  const digit = () => pick("0123456789");
  const letter = () => pick(MBI_LETTERS);
  const either = () => (Math.random() < 0.5 ? digit() : letter());
  return (
    pick("123456789") +
    letter() +
    either() +
    digit() +
    letter() +
    either() +
    digit() +
    letter() +
    letter() +
    digit() +
    digit()
  );
};

export function NpiField({
  value,
  onChange,
  lead,
  error,
}: {
  value: string;
  onChange: (v: string) => void;
  lead: "1" | "2";
  error?: string;
}) {
  return (
    <Field label="NPI" error={error} hint="10 digits with a valid check digit.">
      <div style={{ display: "flex", gap: 8 }}>
        <input
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="10-digit NPI"
          inputMode="numeric"
        />
        <button
          type="button"
          className="btn small fixed"
          title="Fill in a valid test NPI"
          onClick={() => onChange(suggestNpi(lead))}
        >
          <Sparkles size={14} />
          Test NPI
        </button>
      </div>
    </Field>
  );
}

export const PartBadges = ({ parts, verified }: { parts: string[]; verified: boolean }) =>
  verified ? (
    <>
      {parts.map((p) => (
        <span key={p} className="badge info" style={{ marginRight: 4 }}>
          Part {p}
        </span>
      ))}
    </>
  ) : (
    <span className="badge warn">Awaiting verification</span>
  );

export const CoverageBadge = ({ m }: { m: MemberReg }) =>
  m.coverage_in_force ? (
    <span className="badge ok" title={m.plan_name ?? ""}>
      Coverage verified
    </span>
  ) : m.coverage_starts ? (
    <span className="badge info" title="Coverage is on file but has not started yet">
      Coverage starts {m.coverage_starts}
    </span>
  ) : (
    <span className="badge warn" title="No coverage has been recorded for this member">
      No coverage on file
    </span>
  );

// ================================================================= provider portal: your members and physicians
export const ApprovalBadge = ({ p }: { p: PhysicianReg }) => {
  if (p.approval_status === "awaiting_facility") return <span className="badge warn">Needs your approval</span>;
  if (p.approval_status === "awaiting_admin") return <span className="badge info">Awaiting operations approval</span>;
  if (p.approval_status === "rejected") return <span className="badge bad">Rejected</span>;
  return <PartBadges parts={p.parts} verified={p.verified} />;
};
