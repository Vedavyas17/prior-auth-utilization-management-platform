// The first screen: what the product does, how a case flows, and the three portals.

import { ArrowRight, Check, History, Lock, MailCheck, ShieldCheck } from "lucide-react";

import { CASE_FLOW, HOME_POINTS } from "../../constants";
import { PORTAL, type Portal } from "./portals";

const POINT_ICONS = [History, Lock, MailCheck];

export function Home({ onChoose }: { onChoose: (portal: Portal) => void }) {
  return (
    <div className="home">
      <section className="hero">
        <div className="hero-inner">
          <div className="hero-copy">
            <span className="eyebrow">
              <ShieldCheck size={14} />
              Utilization management
            </span>
            <h1>
              Prior authorization,
              <em>end to end</em>
            </h1>
            <p>
              Request, review and decide prior authorizations in one place. Every action is audited and every role sees
              only what it needs.
            </p>
            <ul className="hero-points">
              {HOME_POINTS.map((point, i) => {
                const Icon = POINT_ICONS[i];
                return (
                  <li key={point.title}>
                    <span className="pt-ico">
                      <Icon size={16} />
                    </span>
                    <span>
                      <strong>{point.title}</strong>
                      <small>{point.detail}</small>
                    </span>
                  </li>
                );
              })}
            </ul>
          </div>

          <aside className="flow-card" aria-label="How a case moves">
            <h2>How a case moves</h2>
            <ol>
              {CASE_FLOW.map((step, i) => (
                <li key={step.title}>
                  <span className="n">{i + 1}</span>
                  <div>
                    <div className="flow-title">
                      {step.title} <span className="who-chip">{step.who}</span>
                    </div>
                    <div className="flow-detail">{step.detail}</div>
                  </div>
                </li>
              ))}
            </ol>
          </aside>
        </div>
      </section>

      <section className="portal-section" aria-label="Choose a portal">
        <div className="portal-grid">
          {(Object.keys(PORTAL) as Portal[]).map((key) => {
            const p = PORTAL[key];
            return (
              <button key={key} type="button" className="portal-card" onClick={() => onChoose(key)}>
                <span className="ico" style={{ background: p.gradient }}>
                  {p.icon}
                </span>
                <h3>{p.label}</h3>
                <p>{p.blurb}</p>
                <ul>
                  {p.perks.map((perk) => (
                    <li key={perk}>
                      <Check size={14} style={{ color: p.color }} />
                      {perk}
                    </li>
                  ))}
                </ul>
                <span className="go" style={{ color: p.color }}>
                  Sign in <ArrowRight size={15} />
                </span>
              </button>
            );
          })}
        </div>
      </section>
    </div>
  );
}
