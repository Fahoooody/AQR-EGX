// Engine settings (T-059), read only: the modeled-fee profiles a run can use, as the server describes them (T-058).
// Every term is read from the profile's own description, the dict its identity hashes; nothing is re-derived, and a term
// a profile does not set is shown as "Not set", never as zero. No profile is called verified, and nothing here selects
// or edits one.
import { useQuery } from "@tanstack/react-query";
import { Fragment, useId } from "react";
import { api } from "../api";
import type { TFeeProfiles } from "../schemas";
import { ErrorBox, Loading, Note, Pill, Section } from "../ui";

type Profile = TFeeProfiles["profiles"][number];

// What the fee engine does with a term a profile leaves out (execution/fees.py ScenarioOrderFee.charge): an unset amount or
// rate adds nothing and an unset maximum means no cap. Said in words, never shown as a zero figure.
const NOT_SET = "Not set (adds nothing)";
const NO_CAP = "Not set (no cap)";
const NOT_STATED = "Not stated";

const STATUS: Record<string, { text: string; tone: "info" | "neutral" | "warn" }> = {
  OWNER_MODEL: { text: "Owner's modeling assumption (not a verified tariff)", tone: "info" },
  SCENARIO: { text: "Scenario assumption (not a verified tariff)", tone: "info" },
  RULEBOOK: { text: "Rule schedule: priced from usable rules, blocks when one is missing", tone: "neutral" },
};

const PATHS: [key: string, label: string][] = [["replay", "Replay, research runs and daily reports"], ["quant_panel", "Quant panel simulators"]];

/** "0.011" -> "1.1": moves the decimal point two places on the string itself, so no binary rounding enters a figure. */
export function fractionToPercent(s: string): string | null {
  const m = /^(\d+)(?:\.(\d+))?$/.exec(s.trim());
  if (!m) return null;
  const frac = (m[2] ?? "").padEnd(2, "0");
  const whole = (m[1] + frac.slice(0, 2)).replace(/^0+(?=\d)/, "");
  const rest = frac.slice(2).replace(/0+$/, "");
  return rest ? `${whole}.${rest}` : whole;
}

function str(v: unknown): string | null {
  return typeof v === "string" && v !== "" ? v : null;
}

function money(d: Record<string, unknown>, key: string, unit: string, unset = NOT_SET): string {
  const v = str(d[key]);
  const ccy = str(d.currency) ?? "";
  return v === null ? unset : `${ccy} ${v} ${unit}`.trim();
}

function rate(d: Record<string, unknown>, key: string): string {
  const v = str(d[key]);
  if (v === null) return NOT_SET;
  const pct = fractionToPercent(v);
  // a form the converter does not read (e.g. "1E-7") is shown as given, with its unit, never re-computed
  return pct === null ? `${v} (as a fraction of executed trade value)` : `${pct}% of executed trade value`;
}

function terms(p: Profile): [string, string][] {
  const d = p.description;
  if (p.kind === "rule_schedule") {
    const req = Array.isArray(d.required) ? (d.required as unknown[]).map(String) : [];
    return [["Priced from", "RuleBook cost rules"], ["Required components", req.length ? req.join(", ") : "Default cost rules"],
      ...(p.requires_context.length ? [["Needs from owner settings", p.requires_context.join(", ")] as [string, string]] : [])];
  }
  const rows: [string, string][] = [["Fixed amount", money(d, "fixed_per_order", "per executed order")]];
  if (p.kind === "scenario") {
    rows.push(["Buy", rate(d, "buy_rate")], ["Sell", rate(d, "sell_rate")],
      ["Minimum", money(d, "min_per_order", "per executed order")],
      ["Maximum", money(d, "max_per_order", "per executed order", NO_CAP)],
      ["Effective from", str(d.effective_from) ?? NOT_STATED], ["Version", str(d.version) ?? NOT_STATED]);
  }
  return rows;
}

function ProfileCard({ p }: { p: Profile }) {
  const headId = useId();
  const st = STATUS[p.status] ?? { text: `${p.status} (status not described here)`, tone: "neutral" as const };
  const excluded = Array.isArray(p.description.excluded) ? (p.description.excluded as unknown[]).map(String) : [];
  // known run paths first with plain labels, then any path the server adds, under its own key (never silently dropped)
  const paths: [string, string][] = [...PATHS.filter(([k]) => k in p.usable_in),
    ...Object.keys(p.usable_in).filter((k) => !PATHS.some(([pk]) => pk === k)).map((k) => [k, k] as [string, string])];
  return (
    <article className="card stack" style={{ gap: 8 }} aria-labelledby={headId} data-profile={p.profile_id}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
        <h3 id={headId} style={{ margin: 0 }}>{p.profile_id}</h3>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          {p.is_configured_default ? <Pill tone="neutral" icon="check">Default for this home's daily report</Pill> : null}
          <Pill tone={st.tone}>{st.text}</Pill>
        </div>
      </div>
      <p className="small" style={{ margin: 0 }}>{p.label}</p>
      {/* the house two-column term grid (styles.css .kv): dt/dd must be its direct children; it stacks on phones */}
      <dl className="kv" style={{ margin: 0 }}>
        {terms(p).map(([k, v]) => (
          <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>
        ))}
        {excluded.length ? (
          <><dt>Not included</dt>
            <dd className="small" style={{ fontWeight: 400 }}>{excluded.join(", ")} (excluded by the profile, not evidence they are zero)</dd></>
        ) : null}
        <dt>Result identity</dt>
        <dd><code>{p.identity}</code></dd>
      </dl>
      <ul className="points" aria-label={`Where ${p.profile_id} can be used`}>
        {paths.map(([key, label]) => {
          const u = p.usable_in[key];
          if (!u) return null;                        // keys come from the object itself; this only satisfies the type
          return (
            <li key={key}>
              {u.supported ? <Pill tone="good">{label}: usable</Pill> : <Pill tone="neutral" icon="block">{label}: not supported</Pill>}
              <span className="small"> {u.note}</span>
            </li>
          );
        })}
      </ul>
    </article>
  );
}

export function FeeProfilesSection() {
  const q = useQuery({ queryKey: ["fee-profiles"], queryFn: () => api.feeProfiles() });
  return (
    <Section title="Engine settings: fee profiles" id="sys-engine">
      <p className="small" style={{ margin: 0 }}>
        The modeled order fees a run can use. A saved result keeps the identity of the profile it ran with, so editing a
        profile later never changes an earlier result.
      </p>
      {q.isLoading ? <Loading what="Loading fee profiles" /> : q.error || !q.data ? <ErrorBox error={q.error} /> : (() => {
        const d = q.data.data;
        return (
          <>
            {d.configured_known
              ? <p className="small" style={{ margin: 0 }}>{d.configured_note}</p>
              : <Note tone="warn">{d.configured_note}</Note>}
            <div className="stack" style={{ gap: 10 }}>
              {d.profiles.map((p) => <ProfileCard key={p.profile_id} p={p} />)}
            </div>
            <Note tone="info">{d.edit_note}</Note>
          </>
        );
      })()}
    </Section>
  );
}
