// Research panels: the strategy in use and those being tested, the checks (gates) each result must pass with the approval
// state, the exploratory campaigns, and the preserved document library. Everything is a record of tests on past data;
// nothing here trades, approves or calls a model. Approving a strategy stays on the simple Research page.
// Campaign records arrive as loosely typed objects: they are read leniently (a field that is absent is simply not shown,
// never filled in), and a record whose present fields have the wrong shape is reported as unreadable, not half-shown.
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState, type ReactNode } from "react";
import { z } from "zod";
import { api } from "../../api";
import { day, num, stamp, toSearch, UNAVAILABLE } from "../../lib";
import type { LibraryDoc, TResearch } from "../../schemas";
import { Icon, Note, Pill, SourceAddress } from "../../ui";
import { useTerm } from "../context";
import { evidenceFor, isDemoApproval } from "../../pages/strategyEvidence";
import { Chip, type Col, DTable, MetaChip, Metrics, Pane, TEmpty, TError, TLoading } from "../kit";

type Tone = "good" | "warn" | "bad" | "neutral" | "info";
type Rec = Record<string, unknown>;
type Packet = TResearch["packets"][number];
type Gate = Packet["gates"][number];

function useResearch() {
  return useQuery({ queryKey: ["research"], queryFn: api.research });
}

// ------------------------------------------------------------------------------------------------ formatting
const MINUS = "−";
const sig4 = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 4 });
const whole = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

function asNumber(v: unknown): number | null {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  if (typeof v === "string" && v.trim() !== "") {
    const n = Number(v.replace(/,/g, ""));
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

/** A stored number to four significant digits (whole numbers in full). A missing number is never filled in. */
function sig(v: unknown): string {
  const n = asNumber(v);
  if (n === null) return UNAVAILABLE;
  return (Number.isInteger(n) ? whole.format(n) : sig4.format(n === 0 ? 0 : n)).replace("-", MINUS);
}

/** A stored fraction (0.0006) as a percentage ("0.06%"). */
function sigPct(v: unknown): string {
  const n = asNumber(v);
  if (n === null) return UNAVAILABLE;
  return `${sig4.format(n === 0 ? 0 : n * 100).replace("-", MINUS)}%`;
}

function humanize(s: string): string {
  const t = s.replace(/_/g, " ").trim().toLowerCase();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : UNAVAILABLE;
}

/** Timestamps from the stores arrive as "2026-10-07 03:17:48+00:00" (a space) or ISO; both are shown in UTC. */
function ts(s: string | null | undefined): string {
  if (!s) return UNAVAILABLE;
  return stamp(s.includes("T") ? s : s.replace(" ", "T"));
}

/** A loosely typed table cell: missing or "—" is shown as "Not available", never as an empty or zero value. */
function cell(r: Rec, key: string): string {
  const v = r[key];
  if (v === null || v === undefined || v === "" || v === "—") return UNAVAILABLE;
  return typeof v === "object" ? JSON.stringify(v) : String(v);
}

function numCell(r: Rec, key: string): string {
  const n = asNumber(r[key]);
  return n === null ? UNAVAILABLE : num(n, 0);
}

const GATE_PCT = new Set(["max_drawdown", "net_mean_ci_low", "net_mean_2x_cost", "deflated_sharpe_prob"]);   // stored as fractions
const GATE_UNIT: Record<string, string> = { net_mean_ci_low: " per session", net_mean_2x_cost: " per session" };

function gateText(name: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return UNAVAILABLE;
  const n = asNumber(v);
  if (n === null) return typeof v === "boolean" ? (v ? "Yes" : "No") : typeof v === "object" ? JSON.stringify(v) : String(v);
  return (GATE_PCT.has(name) ? sigPct(n) : sig(n)) + (GATE_UNIT[name] ?? "");
}

const BLOCK = { border: "1px solid var(--t-divider)", borderRadius: 4, padding: "8px 10px", marginBottom: 8 } as const;

function Bullets({ items }: { items: string[] | undefined }) {
  const shown = (items ?? []).filter((x) => x.trim() !== "");
  if (!shown.length) return null;
  return <ul className="points">{shown.map((x, i) => <li key={i}>{x}</li>)}</ul>;
}

function SubHead({ children }: { children: ReactNode }) {
  return <p style={{ margin: "8px 0 2px", fontWeight: 600, color: "var(--t-text-2)" }}>{children}</p>;
}

/** "Demo data: not evidence" with a mark (words plus an icon, never colour alone). */
function DemoChip() {
  return <Chip kind="warn" title="Fictional demonstration data. It is not evidence about real markets."><Icon name="warn" size={12} />Demo data: not evidence</Chip>;
}

// ------------------------------------------------------------------------------------------------ strategies
export function StrategiesPanel() {
  const { mode, openPanel } = useTerm();
  const q = useResearch();
  if (q.isLoading) return <TLoading what="Loading research records" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const { meta, data: d } = q.data;
  const cols: Col<Rec>[] = [
    { key: "h", label: "Hypothesis", render: (r) => <code>{cell(r, "Hypothesis")}</code> },
    { key: "t", label: "Title", cls: "wrap", render: (r) => cell(r, "Title") },
    { key: "f", label: "Family", render: (r) => <code>{cell(r, "Family")}</code> },
    { key: "s", label: "Status", render: (r) => humanize(cell(r, "Status")) },
    { key: "b", label: "Trial budget", num: true, render: (r) => numCell(r, "Trial budget") },
    { key: "n", label: "Trials", num: true, render: (r) => numCell(r, "Trials (family)") },
    { key: "x", label: "Failed or errored trials", num: true, render: (r) => numCell(r, "Failed/error trials") },
  ];
  return (
    <Pane label="Strategies" ctx={<>
      <MetaChip meta={meta} /><span>{d.strategies.length} being tested</span>
      <span style={{ flex: 1 }} />
      <button type="button" className="t-iconbtn outline" onClick={() => openPanel("quant")}>Quant workbench</button>
      <button type="button" className="t-iconbtn outline" onClick={() => openPanel("ml")}>ML workbench</button>
    </>}>
      <h4>Strategy used by the daily report</h4>
      {d.current_strategy ? (
        <Note tone="neutral" icon="flask">
          The suggestions in the latest daily report come from the strategy <strong>{d.current_strategy}</strong>.
          {mode === "demo" ? " It runs on demo data and is not validated." : ""}
          {(() => { const ev = evidenceFor(d.current_strategy, d);
            return !ev.ownerApproval && ev.demoApproval ? " Its approval is a demo record, not an owner approval, and no passed gates are recorded for it." : ""; })()}
        </Note>
      ) : (
        <Note tone="neutral" icon="flask">
          <strong>None approved (baseline forecasts only).</strong> The latest daily report shows only simple baseline forecasts and
          makes no buy or sell selection.
        </Note>
      )}
      <h4>Strategies being tested</h4>
      <DTable<Rec> label="Strategies being tested" cols={cols} rows={d.strategies} rowKey={(r) => cell(r, "Hypothesis")}
        empty="No strategy ideas are registered yet." />
      <p className="foot">
        Research results are tests on past data, not promises. Trials counts every test run in the same family of ideas, failures
        included, and several ideas can share one family, so it can be larger than one idea's own trial budget.
      </p>
    </Pane>
  );
}

// ------------------------------------------------------------------------------------------------ gates
function PacketBlock({ p, approvals }: { p: Packet; approvals: Rec[] }) {
  const failed = p.gates.filter((g) => !g.passed).length;
  const demo = p.origin === "DEMO" || p.origin === "FIXTURE";
  const active = approvals.find((a) => a["Packet"] === p.packet_id && !a["Retired"]);
  const cols: Col<Gate>[] = [
    {
      key: "c", label: "Check", cls: "wrap",
      render: (g) => (
        <>
          <strong>{g.title}</strong>
          {g.explain ? <div style={{ color: "var(--t-text-3)" }}>{g.explain}</div> : null}
          {g.note ? <div style={{ color: "var(--t-text-3)" }}>Note: {g.note}</div> : null}
        </>
      ),
    },
    { key: "o", label: "Outcome", render: (g) => (g.passed ? <Pill tone="good">Passed</Pill> : <Pill tone="bad">Failed</Pill>) },
    { key: "v", label: "Result", num: true, render: (g) => gateText(g.name, g.value) },
    { key: "r", label: "Required", num: true, render: (g) => gateText(g.name, g.threshold) },
  ];
  return (
    <section style={BLOCK} aria-label={`Checks for ${p.strategy_version}`}>
      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
        <strong style={{ color: "var(--t-text-strong)", overflowWrap: "anywhere" }}>{p.strategy_version}</strong>
        {p.all_passed ? <Pill tone="good">Passed every check</Pill> : <Pill tone="bad">Did not pass: {failed} of {p.gates.length} checks failed</Pill>}
        {demo ? <DemoChip /> : null}
      </div>
      <p className="foot" style={{ marginBottom: 6 }}>
        Data origin {p.origin}{demo ? " (demo: not evidence)" : ""} · idea {p.hypothesis_id} · result {p.packet_id}
      </p>
      <DTable<Gate> label={`Checks for ${p.strategy_version} (${p.packet_id})`} cols={cols} rows={p.gates} rowKey={(g) => g.name}
        empty="No checks are recorded for this result." />
      <dl className="kv-t" style={{ marginTop: 8 }}>
        <dt>Approval</dt>
        <dd>
          {p.approved && active && isDemoApproval(active)
            // T-054: a demo or fixture approval never shows as the owner's
            ? <><Pill tone="warn">Demo record</Pill> Not an owner approval ({cell(active, "Approved by")}). Demo daily reports use this strategy.</>
            : p.approved && active
            ? <><Pill tone="good" icon="check">Approved</Pill> by {cell(active, "Approved by")} on {ts(typeof active["At"] === "string" ? active["At"] : null)}.
              Daily reports issued after that use this strategy; earlier reports do not change.</>
            : p.approved
              ? <><Pill tone="neutral">Approval retired</Pill> An earlier approval of this result was retired.</>
              : <Pill tone="neutral" icon="block">Not approved</Pill>}
        </dd>
        <dt>Can be approved</dt>
        <dd>{p.approvable ? <Pill tone="info" icon="check">Yes</Pill> : <Pill tone="neutral" icon="block">No</Pill>} {p.approvable_reason}</dd>
      </dl>
    </section>
  );
}

export function GatesPanel() {
  const { url, go } = useTerm();
  const q = useResearch();
  if (q.isLoading) return <TLoading what="Loading research results" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const { meta, data: d } = q.data;
  return (
    <Pane label="Research results and their checks"
      ctx={<>
        <MetaChip meta={meta} /><span>{d.packets.length} {d.packets.length === 1 ? "result" : "results"}</span>
        <span style={{ flex: 1 }} />
        <a className="t-iconbtn outline" href={toSearch({ ...url, view: "research", ws: undefined, panel: undefined })}
          onClick={(e) => { e.preventDefault(); go({ view: "research" }, true); }}>
          Open approvals on the Research page
        </a>
      </>}>
      <Note tone="info" icon="flask">
        <strong>Tests on past data, not promises.</strong> A strategy can be used by a daily report only if every check passes and the
        owner approves it. This panel only shows the checks and the approval state; approving is done on the Research page, affects only
        the next daily report and never places an order.
      </Note>
      <h4>Checks a strategy must pass before it can be used</h4>
      {!d.packets.length
        ? <p className="foot">No finished results yet. A result appears here after a strategy's test runs are complete.</p>
        : d.packets.map((p) => <PacketBlock key={p.packet_id} p={p} approvals={d.approvals} />)}
    </Pane>
  );
}

// ------------------------------------------------------------------------------------------------ campaigns
const Cited = z.object({ id: z.string(), title: z.string().nullish(), iteration: z.number().nullish(), campaign_id: z.string().nullish() });
const Strs = z.array(z.string());

const Experiment = z.object({
  iteration: z.number(), title: z.string().nullish(), kind: z.string().nullish(), outcome: z.string().nullish(),
  outcome_text: z.string().nullish(), why: z.string().nullish(), differs_from: z.string().nullish(), worth_cost: z.string().nullish(),
  informed_by: z.array(Cited).optional(), builds_on: z.number().nullish(),
  measured: Strs.optional(), metrics: z.record(z.string(), z.unknown()).optional(),
  failed_checks: Strs.optional(), technical_failures: Strs.optional(), limitations: Strs.optional(),
  hypotheses: z.object({
    concerns: Strs.optional(), untested_explanations: Strs.optional(), next_tests: Strs.optional(),
    would_contradict: z.string().nullish(), author: z.string().nullish(),
  }).optional(),
  proposal_notes: Strs.optional(), records: z.record(z.string(), z.unknown()).optional(),
});

const CampaignRun = z.object({
  run_id: z.string().nullish(), started: z.string().nullish(), iterations: z.number().nullish(), researcher: z.string().nullish(),
  critic: z.string().nullish(), reason_text: z.string().nullish(),
});

const Campaign = z.object({
  campaign_id: z.string(), title: z.string(), objective: z.string().nullish(), origin: z.string().nullish(), demo: z.boolean().optional(),
  created_at: z.string().nullish(), created_by: z.string().nullish(),
  policy: z.object({ research_end: z.string().nullish(), final_start: z.string().nullish(), final_end: z.string().nullish() }).optional(),
  final: z.object({ status: z.string(), reasons: Strs.optional(), confirmation: z.string().nullish() }).optional(),
  budgets: z.record(z.string(), z.tuple([z.number(), z.number().nullable()])).optional(),
  iterations_per_run: z.number().nullish(),
  usage: z.object({ model_requests_unresolved: z.number().nullish(), model_requests_outcome_unknown: z.number().nullish() }).optional(),
  runs: z.array(CampaignRun).optional(),
  last_stop: z.string().nullish(), selected_base: z.number().nullish(),
  pending_call: z.object({
    iteration: z.number().nullish(), role: z.string().nullish(), command: z.string().nullish(),
  }).nullish(),
  experiments: z.array(Experiment).optional(),
  memory_problems: Strs.optional(),
});

type TCampaign = z.infer<typeof Campaign>;
type TExperiment = z.infer<typeof Experiment>;
type TRun = z.infer<typeof CampaignRun>;

/** Demo or real, from the record itself; unknown when the record says neither (never assumed real). */
function demoOf(c: TCampaign, mode: "demo" | "real"): boolean | null {
  if (typeof c.demo === "boolean") return c.demo;
  if (c.origin) return c.origin !== "REAL";
  return mode === "demo" ? true : null;
}

function DataChip({ demo }: { demo: boolean | null }) {
  if (demo === null) return <Chip>Data origin: {UNAVAILABLE}</Chip>;
  return demo ? <DemoChip /> : <Chip kind="real">Real data</Chip>;
}

const OUTCOME: Record<string, { tone: Tone; label: string }> = {
  PASSED_CHECKS: { tone: "info", label: "Met every check, needs confirmation" },
  FAILED_CHECKS: { tone: "bad", label: "Did not meet the checks" },
  TECHNICAL_ERROR: { tone: "bad", label: "Stopped by a technical error" },
  BLOCKED_UNSUPPORTED: { tone: "warn", label: "Not run: unsupported idea" },
  BLOCKED_DATA_UNAVAILABLE: { tone: "warn", label: "Not run: data not available" },
  DUPLICATE: { tone: "warn", label: "Not run: already tested" },
  REJECTED_INVALID: { tone: "warn", label: "Not run: invalid proposal" },
  NOT_RUN_BUDGET: { tone: "warn", label: "Not run: trial budget" },
  NOT_RUN: { tone: "neutral", label: "Not run: budget stopped it" },
  NO_PROPOSAL: { tone: "neutral", label: "No experiment proposed" },
  PROPOSER_UNAVAILABLE: { tone: "neutral", label: "No proposal: researcher unavailable" },
};
const RAN = new Set(["PASSED_CHECKS", "FAILED_CHECKS", "TECHNICAL_ERROR"]);   // outcomes meaning the software tests really ran

function outcomeOf(e: TExperiment): { tone: Tone; label: string } | null {
  if (!e.outcome) return e.outcome_text ? { tone: "neutral", label: e.outcome_text } : null;
  return OUTCOME[e.outcome] ?? { tone: "neutral", label: e.outcome_text || humanize(e.outcome) };
}

const KIND_WORDS: Record<string, string> = {
  new: "New experiment", variant: "Variant of an earlier experiment", replication: "Replication of an earlier experiment",
  retry: "Retry of an earlier attempt that did not finish",
};

const METRIC_ORDER = ["net_mean", "net_mean_ci_low", "net_mean_ci_high", "net_mean_2x_cost", "oos_sessions", "dsr", "n_trials_search",
  "max_drawdown"];
const METRIC_LABELS: Record<string, string> = {
  net_mean: "Average return per session (after fees)", net_mean_ci_low: "Average return per session, low end of range",
  net_mean_ci_high: "Average return per session, high end of range", net_mean_2x_cost: "Average return per session with doubled costs",
  oos_sessions: "Out-of-sample sessions", dsr: "Chance the result is not luck (deflated Sharpe, 0 to 1)",
  n_trials_search: "Trials counted by the deflated Sharpe test", max_drawdown: "Worst peak-to-trough loss",
  turnover_ann: "Yearly trading turnover",
};
const PCT_METRICS = new Set(["net_mean", "net_mean_ci_low", "net_mean_ci_high", "net_mean_2x_cost", "max_drawdown"]);   // stored as fractions

const CHECK_WORDS: Record<string, string> = {
  deflated_sharpe_prob: "Deflated Sharpe test (unlikely to be luck)", net_mean_ci_low: "Low end of the after-fee average above zero",
  net_mean_2x_cost: "Still positive at doubled fees", oos_sessions: "Enough out-of-sample sessions",
  max_drawdown: "Largest fall within the limit", holdout_accesses: "Final test data used at most once",
  net_mean_ci_high: "High end of the after-fee average",
};

const FINAL: Record<string, { tone: Tone; label: string; words: string }> = {
  UNTOUCHED: {
    tone: "good", label: "Final test period still unseen",
    words: "No earlier test or record has looked at the sessions held back for the final test. They can still serve as one clean check, " +
      "made once and outside this research loop.",
  },
  FORWARD_ONLY: {
    tone: "warn", label: "Final test must be prospective",
    words: "When this campaign was frozen, the stored data already covered the period that would have been held back, so that period can " +
      "no longer act as an unseen test. A result can only be confirmed prospectively: freeze the final strategy, store each " +
      "prediction before its outcome and score it after the outcome matures. Old sessions stored later do not count, and the " +
      "campaign's creation is not that freeze.",
  },
  PREVIOUSLY_EXPOSED: {
    tone: "warn", label: "Final test period already seen",
    words: "Earlier tests or records have already looked at the sessions that were held back, so they cannot count as unseen. " +
      "A result can only be confirmed prospectively.",
  },
  CANNOT_ESTABLISH: {
    tone: "warn", label: "Cannot show the final test period is unseen",
    words: "Some records do not say which sessions they used, an AI model that was consulted may already know the period from its " +
      "training, or there is no record of how the idea was chosen outside this app. The system cannot prove the held-back " +
      "sessions are unseen, so treat them as seen and confirm prospectively.",
  },
};

function finalOf(c: TCampaign): { tone: Tone; label: string; words: string } | null {
  if (!c.final) return null;
  return FINAL[c.final.status] ?? {
    tone: "warn", label: humanize(c.final.status),
    words: "The system could not describe this status. Treat the final test period as already seen.",
  };
}

const BUDGETS: Record<string, string> = {
  proposals: "Experiment ideas", "trial attempts": "Test runs", "model calls": "Model calls (AI requests)", "runtime (s)": "Running time (seconds)",
};

function informedBy(e: TExperiment, campaignId: string): string[] {
  const lines: string[] = [];
  for (const ref of e.informed_by ?? []) {
    if (ref.id.startsWith("mem:")) {
      if (ref.iteration === null || ref.iteration === undefined) {
        lines.push("An earlier experiment (its record could not be found)");
        continue;
      }
      const where = !ref.campaign_id || ref.campaign_id === campaignId ? "" : " (another campaign)";
      lines.push(`Experiment ${ref.iteration}: ${ref.title ?? UNAVAILABLE}${where}`);
    } else {
      lines.push(ref.title && ref.title !== ref.id ? `Source: ${ref.title}` : "A source that is no longer listed");
    }
  }
  if (e.builds_on !== null && e.builds_on !== undefined) lines.push(`Builds on experiment ${e.builds_on}`);
  return lines;
}

function recordText(v: unknown): string {
  if (Array.isArray(v)) return v.map((x) => (typeof x === "object" ? JSON.stringify(x) : String(x))).join(", ");
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

const has = (v: unknown) => v !== null && v !== undefined && v !== "" && !(Array.isArray(v) && v.length === 0);

function ExperimentBlock({ e, campaignId, open }: { e: TExperiment; campaignId: string; open: boolean }) {
  const o = outcomeOf(e);
  const informed = informedBy(e, campaignId);
  const kind = e.kind ? KIND_WORDS[e.kind] : undefined;
  const h = e.hypotheses;
  const why: [string, string | null | undefined][] = [["Why it was tried", e.why], ["How it differs from earlier tests", e.differs_from],
    ["Why it was worth the cost", e.worth_cost]];
  const metrics = e.metrics ?? {};
  const metricRows = [...METRIC_ORDER, ...Object.keys(metrics).filter((k) => !METRIC_ORDER.includes(k))]
    .filter((k) => k in metrics).map((k) => ({ k, v: metrics[k] }));
  const ran = !!e.outcome && RAN.has(e.outcome);
  const concerns = (h?.concerns ?? []).filter((x) => x.trim() !== "");
  const memory = Object.entries(e.records ?? {}).filter(([, v]) => has(v));
  // a software note that the "why it was not run" statement already quotes is not repeated
  const extraNotes = (e.proposal_notes ?? []).filter((n) => !(e.measured ?? []).some((m) => m.includes(n)));
  return (
    <details open={open}>
      <summary>
        <strong>{e.iteration}. {e.title ?? UNAVAILABLE}</strong>{" "}
        {o ? <Pill tone={o.tone}>{o.label}</Pill> : null}
      </summary>
      <div className="inner">
        {e.outcome_text ? <p><strong>Outcome:</strong> {e.outcome_text}.{kind ? <> {kind}.</> : null}</p> : null}
        {why.some(([, t]) => has(t) && t!.trim() !== "")
          ? why.filter(([, t]) => has(t) && t!.trim() !== "").map(([label, t]) => <p key={label}><em>{label}:</em> {t}</p>)
          : null}
        {informed.length ? <><SubHead>Informed by</SubHead><Bullets items={informed} /></> : null}
        {ran ? (
          <>
            <SubHead>What the software measured (past, reused validation data: not a prediction)</SubHead>
            <Bullets items={e.measured} />
            {metricRows.length ? (
              <DTable label={`Key measurements, experiment ${e.iteration}`} cols={[
                { key: "m", label: "Measure", cls: "wrap", render: (r: { k: string; v: unknown }) => METRIC_LABELS[r.k] ?? humanize(r.k) },
                { key: "r", label: "Result", num: true, render: (r: { k: string; v: unknown }) => (PCT_METRICS.has(r.k) ? sigPct(r.v) : sig(r.v)) },
              ]} rows={metricRows} rowKey={(r) => r.k} />
            ) : <p className="foot">No numeric results were produced for this run.</p>}
            {e.failed_checks?.length ? <><SubHead>Checks not met</SubHead><Bullets items={e.failed_checks.map((c) => CHECK_WORDS[c] ?? humanize(c))} /></> : null}
            {e.technical_failures?.length ? <><SubHead>Technical problems</SubHead><Bullets items={e.technical_failures} /></> : null}
            {e.limitations?.length ? <><SubHead>Limits of the data</SubHead><Bullets items={e.limitations} /></> : null}
          </>
        ) : has(e.measured) || extraNotes.length ? (
          <>
            <SubHead>Why it was not run</SubHead>
            <Bullets items={e.measured} />
            {extraNotes.length ? <><SubHead>Notes from the software checks</SubHead><Bullets items={extraNotes} /></> : null}
          </>
        ) : null}
        {concerns.length ? (
          <><SubHead>Critic's concerns (reviewer opinion, not a measurement)</SubHead><Bullets items={concerns} /></>
        ) : null}
        {h && (has(h.untested_explanations) || has(h.next_tests) || has(h.would_contradict)) ? (
          <>
            <SubHead>Still a hypothesis: ideas to test, none of them tested yet</SubHead>
            {has(h.untested_explanations) ? <><p className="foot">Possible explanations (untested)</p><Bullets items={h.untested_explanations} /></> : null}
            {has(h.next_tests) ? <><p className="foot">Tests that could check them</p><Bullets items={h.next_tests} /></> : null}
            {h.would_contradict ? <><p className="foot">What would count against the idea</p><Bullets items={[h.would_contradict]} /></> : null}
            {h.author ? <p className="foot">Written by: {h.author}. Not a measurement.</p> : null}
          </>
        ) : null}
        {memory.length ? (
          <details>
            <summary>Memory record (exact supporting ids, for auditing)</summary>
            <dl className="kv-t">
              {memory.map(([k, v]) => <FragmentRow key={k} k={humanize(k)} v={recordText(v)} />)}
            </dl>
          </details>
        ) : null}
      </div>
    </details>
  );
}

function FragmentRow({ k, v }: { k: string; v: string }) {
  return <><dt>{k}</dt><dd><code style={{ wordBreak: "break-all", whiteSpace: "pre-wrap" }}>{v}</code></dd></>;
}

function CampaignDetail({ c, demo }: { c: TCampaign; demo: boolean | null }) {
  const fin = finalOf(c);
  const experiments = useMemo(() => [...(c.experiments ?? [])].sort((a, b) => a.iteration - b.iteration), [c.experiments]);
  const runs = useMemo(() => [...(c.runs ?? [])].reverse().map((r, i) => ({ ...r, key: `${r.run_id ?? "run"}-${i}` })), [c.runs]);
  const runCols: Col<TRun & { key: string }>[] = [
    { key: "s", label: "Started", render: (r) => ts(r.started) },
    { key: "i", label: "Experiments requested", num: true, render: (r) => (r.iterations === null || r.iterations === undefined ? UNAVAILABLE : String(r.iterations)) },
    { key: "r", label: "Researcher", render: (r) => r.researcher ?? UNAVAILABLE },
    { key: "c", label: "Critic", render: (r) => r.critic ?? UNAVAILABLE },
    { key: "e", label: "How it ended", cls: "wrap", render: (r) => r.reason_text ?? "Not recorded as finished (still running, or interrupted)" },
  ];
  const stuck = (c.usage?.model_requests_unresolved ?? 0) + (c.usage?.model_requests_outcome_unknown ?? 0);
  const budgets = Object.entries(c.budgets ?? {});
  const problems = c.memory_problems ?? [];
  const pol = c.policy;
  const openFirst = experiments.length <= 6;
  return (
    <section style={BLOCK} aria-label={`Campaign ${c.title}`}>
      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
        <strong style={{ color: "var(--t-text-strong)", overflowWrap: "anywhere" }}>{c.title}</strong>
        <DataChip demo={demo} />
      </div>
      {c.objective ? <p style={{ margin: "6px 0 2px" }}>{c.objective}</p> : null}
      <p className="foot">
        {c.created_at ? <>Started {ts(c.created_at)}{c.created_by ? ` by ${c.created_by}` : ""}. </> : null}
        {pol?.research_end ? <>Research period ends {day(pol.research_end)}. </> : null}
        {pol?.final_start && pol.final_end ? <>Sessions {day(pol.final_start)} to {day(pol.final_end)} were set aside for the final test. </> : null}
        {c.iterations_per_run !== null && c.iterations_per_run !== undefined ? <>Each run does at most {c.iterations_per_run} experiments.</> : null}
      </p>

      {fin ? (
        <>
          <h4>Final test period</h4>
          <Pill tone={fin.tone}>{fin.label}</Pill>
          <p style={{ margin: "4px 0 2px" }}>{fin.words}</p>
          {c.final?.confirmation ? <p>How a result would be confirmed: {c.final.confirmation.replace(/\.$/, "")}.</p> : null}
          {c.final?.reasons?.length ? <details><summary>Why this status ({c.final.reasons.length})</summary><div className="inner"><Bullets items={c.final.reasons} /></div></details> : null}
        </>
      ) : null}

      {budgets.length ? (
        <>
          <h4>Budgets used so far</h4>
          <Metrics items={budgets.map(([name, [used, max]]) => ({
            label: BUDGETS[name] ?? humanize(name),
            value: max === null ? `${whole.format(used)} (no limit recorded)` : `${whole.format(used)} of ${whole.format(max)}`,
            sub: max !== null && used >= max ? "limit reached" : undefined,
          }))} />
        </>
      ) : null}

      <h4>Stops</h4>
      <p>{c.last_stop ? <><strong>Latest stop reason:</strong> {c.last_stop}</> : <span className="foot">No stop reason is recorded.</span>}</p>
      {c.pending_call ? (
        <Note tone="warn" icon="pause">
          <strong>Paused: an AI request has no recorded result.</strong>{" "}
          A request{c.pending_call.iteration !== null && c.pending_call.iteration !== undefined ? ` from experiment ${c.pending_call.iteration}` : ""}
          {c.pending_call.role ? ` (${c.pending_call.role})` : ""} was sent, but its result was never recorded. Nothing more is sent
          for this campaign until a person chooses to retry it once or abandon it.
          {c.pending_call.command ? <> To decide, run: <code style={{ wordBreak: "break-all", userSelect: "all" }}>{c.pending_call.command}</code></> : null}
        </Note>
      ) : stuck > 0 ? (
        <Note tone="neutral">
          {c.usage?.model_requests_unresolved ?? 0} AI request(s) have no recorded result and {c.usage?.model_requests_outcome_unknown ?? 0} ended
          with an unknown result. They count against the model-call budget.
        </Note>
      ) : null}
      {c.selected_base !== null && c.selected_base !== undefined ? <p>New proposals build on experiment {c.selected_base} (a starting point chosen by a person).</p> : null}

      <h4>Research memory</h4>
      {problems.length ? (
        <Note tone="bad">
          <strong>The research memory failed its integrity check,</strong> so these records may have been changed or damaged. Do not rely
          on them until this is looked into.
          <ul className="points">{problems.slice(0, 10).map((x, i) => <li key={i}>{x}</li>)}</ul>
          {problems.length > 10 ? <span>…and {problems.length - 10} more.</span> : null}
        </Note>
      ) : c.memory_problems !== undefined ? (
        <p className="foot">No integrity problem is reported for this campaign's {experiments.length} recorded {experiments.length === 1 ? "experiment" : "experiments"}.</p>
      ) : <p className="foot">No memory integrity result is stored with this campaign.</p>}

      {runs.length ? (
        <>
          <h4>Run history ({runs.length})</h4>
          <DTable label={`Run history of ${c.title}`} cols={runCols} rows={runs} rowKey={(r) => r.key} />
          {runs.some((r) => r.researcher === "fixture" || r.critic === "fixture")
            ? <p className="foot">“fixture” is a built-in scripted stand-in for the AI researcher, used for demonstrations.</p> : null}
        </>
      ) : null}

      <h4>Experiments ({experiments.length})</h4>
      {!experiments.length ? <p className="foot">No experiment has been recorded for this campaign yet.</p> : (
        <>
          <p className="foot" style={{ marginBottom: 4 }}>Every attempt is listed, including failed, blocked, repeated and stopped ones. These are records of experiments, not established trading knowledge.</p>
          {experiments.map((e) => <ExperimentBlock key={e.iteration} e={e} campaignId={c.campaign_id} open={openFirst} />)}
        </>
      )}
    </section>
  );
}

export function CampaignsPanel() {
  const { mode, openPanel } = useTerm();
  const q = useResearch();
  const [pick, setPick] = useState<string>();
  const camps = useMemo(() => (q.data?.data.campaigns ?? []).map((c) => {
    const p = Campaign.safeParse(c);
    if (p.success) return { ok: true as const, c: p.data };
    const t = c["title"];
    return { ok: false as const, title: typeof t === "string" ? t : "a campaign", where: p.error.issues[0]?.path.join(".") ?? "" };
  }), [q.data]);
  if (q.isLoading) return <TLoading what="Loading research campaigns" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const good = camps.flatMap((x) => (x.ok ? [x.c] : []));
  const unreadable = camps.flatMap((x) => (x.ok ? [] : [x]));
  const cur = good.find((c) => c.campaign_id === pick) ?? good[0];
  const cols: Col<TCampaign>[] = [
    { key: "t", label: "Campaign", cls: "tk", render: (c) => c.title },
    { key: "d", label: "Data", render: (c) => <DataChip demo={demoOf(c, mode)} /> },
    { key: "e", label: "Experiments", num: true, render: (c) => (c.experiments ? String(c.experiments.length) : UNAVAILABLE) },
    { key: "f", label: "Final test", render: (c) => finalOf(c)?.label ?? UNAVAILABLE },
    { key: "s", label: "Latest stop", render: (c) => c.last_stop ?? UNAVAILABLE },
    { key: "a", label: "Started", cls: "dim", render: (c) => ts(c.created_at) },
  ];
  return (
    <Pane label="Research campaigns" ctx={<>
      <MetaChip meta={q.data.meta} /><span>{camps.length} {camps.length === 1 ? "campaign" : "campaigns"}</span>
      <span style={{ flex: 1 }} />
      <button type="button" className="t-iconbtn outline" onClick={() => openPanel("quant")}>Quant workbench</button>
      <button type="button" className="t-iconbtn outline" onClick={() => openPanel("ml")}>ML workbench</button>
    </>}>
      <Note tone="info" icon="flask">
        <strong>Tests on past data, not promises.</strong> Campaigns are bounded sets of recorded experiments. They do not predict the
        future, and nothing here places an order or trades.{mode === "demo" ? " This home is in demo mode, so every result comes from fictional data and is not evidence." : ""}
      </Note>
      {unreadable.map((u, i) => (
        <div key={i} style={{ marginTop: 6 }}>
          <Note tone="warn">The record of {u.title} has an unexpected shape{u.where ? ` (${u.where})` : ""}, so it is not shown. The other campaigns still are.</Note>
        </div>
      ))}
      <h4>Campaigns</h4>
      {!camps.length ? (
        <TEmpty title="No research campaigns yet">
          A campaign is a bounded set of recorded experiments. Create one with <code>egxlab explore create</code>
          {mode === "demo" ? <>, or start a demonstration with <code>egxlab explore demo</code></> : null}. Real-data research stays
          blocked until admitted real price data exists.
        </TEmpty>
      ) : (
        <DTable<TCampaign> label="Research campaigns" cols={cols} rows={good} rowKey={(c) => c.campaign_id} selected={cur?.campaign_id}
          onRow={(c) => setPick(c.campaign_id)} empty="No campaign could be read." />
      )}
      {cur ? <div style={{ marginTop: 10 }}><CampaignDetail key={cur.campaign_id} c={cur} demo={demoOf(cur, mode)} /></div> : null}
    </Pane>
  );
}

// ------------------------------------------------------------------------------------------------ library
type Doc = z.infer<typeof LibraryDoc>;

const SENSITIVITY: Record<Doc["sensitivity"], { tone: Tone; label: string } | null> = {
  normal: null,
  restricted: { tone: "warn", label: "Restricted: never searched" },
  holdout: { tone: "bad", label: "Final-period material: never searched" },
};
const USE_TEXT: Record<string, string> = { search: "search", assistant_context: "give to an assistant" };
const short = (h: string) => `${h.slice(0, 12)}…`;
const usesOf = (r: Doc) => (r.uses.length ? r.uses.map((u) => USE_TEXT[u] ?? u).join(", ") : "none");

export function LibraryPanel() {
  const q = useQuery({ queryKey: ["library"], queryFn: api.library });
  if (q.isLoading) return <TLoading what="Loading the document library" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const { meta, data: d } = q.data;
  const cols: Col<Doc>[] = [
    { key: "t", label: "Document", cls: "wrap", render: (r) => <span dir="auto"><strong>{r.title}</strong></span> },
    { key: "v", label: "Version", num: true, render: (r) => String(r.version) },
    { key: "s", label: "Source", cls: "wrap", render: (r) => <span dir="auto">{r.source}</span> },
    { key: "l", label: "Language", render: (r) => (r.language === "ar" ? "Arabic" : r.language === "en" ? "English" : r.language ?? UNAVAILABLE) },
    { key: "a", label: "Available from", render: (r) => stamp(r.available_at) },
    {
      key: "m", label: "Marked",
      render: (r) => {
        const s = SENSITIVITY[r.sensitivity];
        return s ? <Pill tone={s.tone}>{s.label}</Pill> : "Normal";
      },
    },
    { key: "u", label: "Permitted uses", render: (r) => usesOf(r) },
    { key: "p", label: "Permission basis", cls: "wrap", render: (r) => r.permission_basis ?? UNAVAILABLE },
    {
      key: "o", label: "Original",
      render: (r) => (!r.original_present ? <Pill tone="bad">missing</Pill>
        : r.original_intact ? "kept, hash checked" : <Pill tone="bad">changed: fails its hash check</Pill>),
    },
  ];
  return (
    <Pane label="Document library" ctx={<><MetaChip meta={meta} /><span>{d.documents.length} {d.documents.length === 1 ? "document" : "documents"}</span></>}>
      {d.assistant.available
        ? <Note tone="good" icon="check"><strong>Assistant available.</strong> {d.assistant.reason}</Note>
        : <Note tone="neutral" icon="block"><strong>Assistant not available.</strong> {d.assistant.reason}</Note>}
      <p className="foot" style={{ margin: "4px 0 0" }}>This panel lists the preserved documents only. It makes no model calls and generates no text.</p>
      <h4>What the library holds</h4>
      {!d.documents.length ? (
        <TEmpty title="No documents yet">
          Add a .txt, .md, .html or .pdf file with <code>egxlab library add</code>. The original is kept byte for byte; a changed file
          under the same key becomes a new version with a reason.
        </TEmpty>
      ) : (
        <DTable<Doc> label="Documents in the library" cols={cols} rows={d.documents} rowKey={(r) => r.doc_key} />
      )}
      {d.documents.length ? (
        <details style={{ marginTop: 8 }}>
          <summary>Versions, permissions and sources</summary>
          <div className="inner">
            {d.documents.map((r) => (
              <div key={r.doc_key} style={{ marginBottom: 8 }}>
                <strong dir="auto">{r.title}</strong> (<code>{r.doc_key}</code>, {r.origin === "DEMO" ? "fictional demo document" : r.origin})
                <ul className="points">
                  {r.versions.map((v) => (
                    <li key={v.version_id}>
                      Version {v.version}: added {stamp(v.recorded_at)}, available {stamp(v.available_at)}, {v.passages} passages, original{" "}
                      <code>{short(v.original_sha256)}</code>{v.revision_reason ? `; reason: ${v.revision_reason}` : ""}
                    </li>
                  ))}
                  <li>
                    Permission: {r.uses.length ? usesOf(r) : "every use withdrawn"}
                    {r.permission_by ? `, by ${r.permission_by}` : ""}{r.permission_basis ? ` (${r.permission_basis})` : ""}
                    {r.permission_at ? `, ${stamp(r.permission_at)}` : ""}
                  </li>
                  <li>
                    Source: <span dir="auto">{r.source}</span>
                    {r.source_url ? <> · address as recorded (not a link): <SourceAddress href={r.source_url} /></> : null}
                  </li>
                </ul>
              </div>
            ))}
          </div>
        </details>
      ) : null}
      <p className="foot">Search method {d.method_version}. Restricted and final-period documents are never searched.</p>
    </Pane>
  );
}
