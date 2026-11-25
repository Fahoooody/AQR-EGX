// Broker fee estimate (T-063), read only: pick a broker, plan, trade date and fills and see each fee component the server
// prices, with its status, version identity, effective dates and source. Every figure is the server's string, shown as
// sent; a component with no usable or candidate term shows its reason and no amount, never a zero. Self-contained (own
// schema, the shared `get`) so it does not touch the Engine settings card or its form.
import { useQuery } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { z } from "zod";
import { get } from "../api";
import { ErrorBox, Loading, Note, Pill, Section } from "../ui";

const Version = z.object({
  rule_id: z.string(), identity: z.string(), origin: z.string(), verification: z.string(), scope: z.string(),
  value: z.record(z.string(), z.unknown()), effective_from: z.string(), effective_to: z.string().nullable(),
  primary_source: z.string().nullable(), notes: z.string().nullable(), amount: z.string().nullable(),
  per_execution: z.array(z.string()), reason: z.string(),
});
const Component = z.object({
  component: z.string(), rule_type: z.string(), required: z.boolean(),
  status: z.enum(["VERIFIED", "FIXTURE", "UNVERIFIED", "CONFLICT", "MISSING"]), amount: z.string().nullable(),
  versions: z.array(Version), reason: z.string(),
});
export const FeeEstimate = z.object({
  source: z.enum(["home", "catalogue"]), source_note: z.string(), mode: z.string(),
  broker: z.string().nullable(), plan: z.string().nullable(),
  configured_broker: z.string().nullable(), configured_plan: z.string().nullable(),
  options: z.array(z.object({ broker: z.string(), plan: z.string().nullable() })),
  trade_date: z.string(), side: z.enum(["BUY", "SELL"]),
  executions: z.array(z.object({ quantity: z.string(), price: z.string(), session: z.string(), value: z.string() })),
  notional: z.string(), components: z.array(Component), usable_total: z.string(), complete: z.boolean(),
  unresolved: z.array(z.string()), what_if_low: z.string().nullable(), what_if_high: z.string().nullable(),
  identity: z.string(), unsupported: z.array(z.string()),
});
type TComponent = z.infer<typeof Component>;

export const STATUS: Record<TComponent["status"], { text: string; tone: "good" | "neutral" | "warn" | "bad" }> = {
  VERIFIED: { text: "Verified (primary evidence)", tone: "good" },
  FIXTURE: { text: "Demo rule (not verified)", tone: "neutral" },
  UNVERIFIED: { text: "Unverified candidate (what-if only)", tone: "warn" },
  CONFLICT: { text: "Conflicting readings (none chosen)", tone: "bad" },
  MISSING: { text: "Missing term (no amount)", tone: "bad" },
};

const LABELS: Record<string, string> = {
  "COMMISSION:brokerage": "Broker commission", "EXCHANGE_FEE:EGX": "Exchange fee (EGX)",
  "EXCHANGE_FEE:MCDR": "Clearing and settlement (MCDR)", "EXCHANGE_FEE:FRA": "Regulator fee (FRA)",
  "EXCHANGE_FEE:IPF": "Investor protection fund", TAX: "Tax (stamp duty)",
};

function cairoToday(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Africa/Cairo" });
}

type Params = { source: string; broker: string; plan: string; trade_date: string; side: string; fills: string };

function query(p: Params): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) if (v.trim()) q.set(k, v.trim());
  return `/engine-settings/fee-estimate?${q.toString()}`;
}

function money(v: string | null): string {
  return v === null ? "No amount" : `EGP ${v}`;
}

function ComponentRow({ c }: { c: TComponent }) {
  const s = STATUS[c.status];
  return (
    <article className="card stack" style={{ gap: 6 }} aria-label={c.component}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <strong>{LABELS[c.component] ?? c.component}</strong>
        <Pill tone={s.tone}>{s.text}</Pill>
      </div>
      <div className="small">
        {c.status === "CONFLICT" ? "Each reading below; the estimate picks none."
          : c.status === "UNVERIFIED" && c.amount !== null ? `What-if only: ${money(c.amount)} (not counted in the total)`
            : money(c.amount)}
        {c.reason ? <> · {c.reason}</> : null}
      </div>
      {c.versions.map((v) => (
        <div key={v.identity} className="small" style={{ borderTop: "1px solid var(--ob-rule, var(--border))", paddingTop: 4, overflowWrap: "anywhere" }}>
          <div><code>{v.identity}</code> · {v.origin} {v.verification}</div>
          <div>Effective from {v.effective_from}{v.effective_to ? ` to ${v.effective_to}` : " (no end date)"} · scope {v.scope}</div>
          <div>{c.status === "CONFLICT" || c.status === "UNVERIFIED" ? "Would charge " : "Charge "}{money(v.amount)}
            {v.per_execution.length > 1 ? <> (per fill: {v.per_execution.join(" + ")})</> : null}
            {v.reason ? <> · {v.reason}</> : null}</div>
          <div>Source: {v.primary_source ?? "no archived primary evidence"}</div>
          {v.notes ? <details><summary>Notes</summary><p style={{ margin: 0 }}>{v.notes}</p></details> : null}
        </div>
      ))}
    </article>
  );
}

export function FeeEstimateSection() {
  const id = useId();
  const [draft, setDraft] = useState<Params>({ source: "home", broker: "", plan: "", trade_date: cairoToday(), side: "BUY", fills: "500@10.00" });
  const [asked, setAsked] = useState<Params>(draft);
  const q = useQuery({ queryKey: ["fee-estimate", asked], queryFn: () => get(query(asked), FeeEstimate) });
  const set = (k: keyof Params) => (e: { target: { value: string } }) => setDraft({ ...draft, [k]: e.target.value });
  const submit = (e: FormEvent) => { e.preventDefault(); setAsked(draft); };
  const f = (k: string) => `${id}-${k}`;
  return (
    <Section title="Engine settings: broker fee estimate" id="sys-fee-estimate">
      <p className="small" style={{ margin: 0 }}>
        Choose a broker, plan and trade date to see every fee on one order, item by item. Verified terms, unverified
        candidates, conflicting readings and missing terms are kept apart; a missing term is never counted as zero.
      </p>
      <form className="stack" style={{ gap: 8 }} onSubmit={submit} aria-label="Fee estimate inputs">
        <div className="row" style={{ flexWrap: "wrap", gap: 8, alignItems: "flex-end" }}>
          <label className="field" htmlFor={f("source")}>Rules<select id={f("source")} value={draft.source} onChange={set("source")}>
            <option value="home">This home</option><option value="catalogue">Research catalogue</option></select></label>
          <label className="field" htmlFor={f("broker")}>Broker<input id={f("broker")} value={draft.broker} onChange={set("broker")} placeholder="home setting" list={f("brokers")} /></label>
          <label className="field" htmlFor={f("plan")}>Plan<input id={f("plan")} value={draft.plan} onChange={set("plan")} placeholder="home setting" /></label>
          <label className="field" htmlFor={f("date")}>Trade date<input id={f("date")} type="date" value={draft.trade_date} onChange={set("trade_date")} /></label>
          <label className="field" htmlFor={f("side")}>Side<select id={f("side")} value={draft.side} onChange={set("side")}>
            <option value="BUY">Buy</option><option value="SELL">Sell</option></select></label>
          <label className="field" htmlFor={f("fills")}>Fills (quantity@price, comma separated)<input id={f("fills")} value={draft.fills} onChange={set("fills")} /></label>
        </div>
        <div><button type="submit" className="btn primary">Estimate</button></div>
      </form>
      {q.isLoading ? <Loading what="Pricing the order" /> : q.error || !q.data ? <ErrorBox error={q.error} /> : (() => {
        const d = q.data.data;
        return (
          <>
            <datalist id={f("brokers")}>{[...new Set(d.options.map((o) => o.broker))].map((b) => <option key={b} value={b} />)}</datalist>
            <Note tone="info">{d.source_note}</Note>
            {d.options.length ? <p className="small" style={{ margin: 0 }}>Broker and plan with rules here: {d.options.map((o) => `${o.broker} / ${o.plan ?? "any plan"}`).join(", ")}.</p> : null}
            <p className="small" style={{ margin: 0 }}>
              {d.side === "BUY" ? "Buy" : "Sell"} on {d.trade_date} · broker {d.broker ?? "not chosen"} · plan {d.plan ?? "not chosen"} ·
              order value EGP {d.notional} in {d.executions.length} fill{d.executions.length === 1 ? "" : "s"}
            </p>
            <div className="stack" style={{ gap: 8 }}>{d.components.map((c) => <ComponentRow key={c.component} c={c} />)}</div>
            <div className="card stack" style={{ gap: 4 }} aria-label="Totals">
              <div><strong>Total from usable terms: EGP {d.usable_total}</strong> {d.complete
                ? d.components.some((c) => c.status === "FIXTURE")
                  ? <Pill tone="neutral">Complete with demo rules (not verified)</Pill>
                  : <Pill tone="good">Complete</Pill>
                : <Pill tone="warn">{`Incomplete: ${d.unresolved.length} term${d.unresolved.length === 1 ? "" : "s"} unresolved`}</Pill>}</div>
              <div className="small">{d.what_if_low === null
                ? "No what-if total: at least one term is missing, so no figure covers the whole order."
                : d.what_if_low === d.what_if_high
                  ? `What-if total with unverified candidates: EGP ${d.what_if_low}`
                  : `What-if total with unverified candidates and conflicting readings: EGP ${d.what_if_low} to EGP ${d.what_if_high}`}</div>
              <div className="small">Estimate identity <code>{d.identity}</code>. A run priced with the egx-broker-schedule
                profile records these same version identities; runs on other fee profiles record their profile's identity instead.</div>
            </div>
            <Note tone="warn">Not represented: <ul style={{ margin: 0 }}>{d.unsupported.map((u) => <li key={u}>{u}</li>)}</ul></Note>
          </>
        );
      })()}
    </Section>
  );
}
