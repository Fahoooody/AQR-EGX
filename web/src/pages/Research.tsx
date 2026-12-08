// Research: the strategy in use, recorded research findings (exploratory campaigns), strategies being tested, the checks
// each result must pass, the owner's approval, and the owner's own saved questions. Everything here is a record of tests on
// past data; nothing trades.
// Campaign records arrive as loosely typed objects, so they are validated here before use: a record that does not match
// is reported as unreadable instead of being half-shown.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, lazy, Suspense, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { z } from "zod";
import { api, ApiError } from "../api";
import { day, num, stamp, toSearch, UNAVAILABLE, type UrlState } from "../lib";
import { type Column, ContextLine, Empty, ErrorBox, Icon, Loading, Note, Pill, Section, Table, Tile } from "../ui";
import { BCard, BHead, BPage } from "../shell/Bento";
import { TickStrip } from "./overview/charts";
import { APPROVALS_ANCHOR, evidenceFor, isDemoApproval, packetAnchor } from "./strategyEvidence";
import { LibrarySection } from "./Library";
import { NumericFactsSection } from "./NumericFacts";
import { EnrichmentOverviewSection } from "./EnrichmentOverview";
import { ScorecardsSection } from "./Scorecards";
import { SavedQuestionsSection } from "./SavedQuestions";
import { SimplePageNav } from "../simple/SimplePageNav";
import { TermCtx, type TermValue } from "../terminal/context";

const MlPanel = lazy(() => import("../terminal/panels/ml").then((m) => ({ default: m.MlPanel })));
const QuantPanel = lazy(() => import("../terminal/panels/quant").then((m) => ({ default: m.QuantPanel })));

type Tone = "good" | "warn" | "bad" | "neutral" | "info";
type Rec = Record<string, unknown>;

/** T-049: the ML workbench's capability sentence, stated from the server catalogue and DR-010's split implementation.
 *  CATALOGUE is base_rate / random_forest / lightgbm; folds are expanding-window and purged, with no embargo. */
export const ML_CAPABILITY_COPY = "Build versioned demonstration datasets, run the three approved catalogue models "
  + "(a training base rate, a random forest and gradient-boosted trees) on expanding-window purged folds without an "
  + "embargo, and inspect stored runs.";

// ------------------------------------------------------------------------------------------------ record shapes
const Cited = z.object({ id: z.string(), title: z.string(), iteration: z.number().nullable(), campaign_id: z.string().nullable() });

const Experiment = z.object({
  iteration: z.number(), title: z.string(), kind: z.string().nullable(), outcome: z.string(), outcome_text: z.string(),
  why: z.string(), differs_from: z.string(), worth_cost: z.string(),
  informed_by: z.array(Cited), builds_on: z.number().nullable(),
  variant_of: z.array(z.string()), replication_of: z.array(z.string()), duplicate_of: z.array(z.string()),
  measured: z.array(z.string()), metrics: z.record(z.string(), z.unknown()),
  failed_checks: z.array(z.string()), technical_failures: z.array(z.string()), limitations: z.array(z.string()),
  hypotheses: z.object({
    concerns: z.array(z.string()), untested_explanations: z.array(z.string()), next_tests: z.array(z.string()),
    would_contradict: z.string().nullish(), author: z.string().nullish(),
  }),
  proposal_notes: z.array(z.string()),
  records: z.record(z.string(), z.unknown()),
});

const CampaignRun = z.object({
  run_id: z.string().nullable(), started: z.string().nullable(), iterations: z.number().nullable(),
  researcher: z.string().nullable(), critic: z.string().nullable(), reason_text: z.string().nullable(),
});

const Campaign = z.object({
  campaign_id: z.string(), title: z.string(), objective: z.string(), origin: z.string(), demo: z.boolean(),
  created_at: z.string().nullable(), created_by: z.string().nullable(),
  policy: z.object({ research_end: z.string().nullish(), final_start: z.string().nullish(), final_end: z.string().nullish() }),
  final: z.object({ status: z.string(), untouched: z.boolean(), reasons: z.array(z.string()), confirmation: z.string() }),
  budgets: z.record(z.string(), z.tuple([z.number(), z.number().nullable()])),
  iterations_per_run: z.number(),
  usage: z.object({ model_requests_unresolved: z.number().nullish(), model_requests_outcome_unknown: z.number().nullish() }),
  runs: z.array(CampaignRun),
  last_stop: z.string(),
  selected_base: z.number().nullable(),
  pending_call: z.object({
    attempt_id: z.string(), iteration: z.number().nullable(), role: z.string(), provider: z.string().nullable(),
    model: z.string().nullable(), sent_at: z.string().nullable(), command: z.string(),
  }).nullable(),
  experiments: z.array(Experiment),
  memory_problems: z.array(z.string()),
});

type TCampaign = z.infer<typeof Campaign>;
type TExperiment = z.infer<typeof Experiment>;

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

function outcomeOf(e: TExperiment): { tone: Tone; label: string } {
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

const GATE_PCT = new Set(["max_drawdown", "net_mean_ci_low", "net_mean_2x_cost", "deflated_sharpe_prob"]);   // stored as fractions
const GATE_UNIT: Record<string, string> = { net_mean_ci_low: " per session", net_mean_2x_cost: " per session" };

function gateText(name: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return UNAVAILABLE;
  const n = asNumber(v);
  if (n === null) return typeof v === "boolean" ? (v ? "Yes" : "No") : typeof v === "object" ? JSON.stringify(v) : String(v);
  return (GATE_PCT.has(name) ? sigPct(n) : sig(n)) + (GATE_UNIT[name] ?? "");
}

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

const BUDGETS: Record<string, { label: string; help: string }> = {
  proposals: { label: "Experiment ideas", help: "Experiment ideas the researcher has put forward, out of the most this campaign allows." },
  "trial attempts": { label: "Test runs", help: "Individual test runs counted so far, failures included, out of the most allowed." },
  "model calls": {
    label: "Model calls (AI requests)",
    help: "Requests sent to the AI researcher and reviewer, out of the most allowed. Each is counted before it is sent, so failed or " +
      "unanswered requests count too.",
  },
  "runtime (s)": { label: "Running time (seconds)", help: "Seconds of running time recorded, out of the most allowed." },
};

// ------------------------------------------------------------------------------------------------ small pieces
function Bullets({ items }: { items: string[] }) {
  const shown = items.filter((x) => x.trim() !== "");
  if (!shown.length) return null;
  return <ul className="points">{shown.map((x, i) => <li key={i}>{x}</li>)}</ul>;
}

function SubHead({ children }: { children: ReactNode }) {
  return <h4 style={{ margin: "0 0 4px", fontSize: "0.92rem" }}>{children}</h4>;
}

function Code({ children }: { children: ReactNode }) {
  return <code style={{ wordBreak: "break-all", whiteSpace: "pre-wrap", userSelect: "all" }}>{children}</code>;
}

function informedBy(e: TExperiment, campaignId: string): string[] {
  const lines: string[] = [];
  for (const ref of e.informed_by) {
    if (ref.id.startsWith("mem:")) {
      if (ref.iteration === null) {
        lines.push("An earlier experiment (its record could not be found)");
        continue;
      }
      const where = ref.campaign_id === null || ref.campaign_id === campaignId ? "" : " (another campaign)";
      lines.push(`Experiment ${ref.iteration}: ${ref.title}${where}`);
    } else {
      lines.push(ref.title !== ref.id ? `Source: ${ref.title}` : "A source that is no longer listed");
    }
  }
  if (e.builds_on !== null) lines.push(`Builds on experiment ${e.builds_on}`);
  return lines;
}

function recordText(v: unknown): string {
  if (v === null || v === undefined || v === "") return "None";
  if (Array.isArray(v)) return v.length ? v.map((x) => (typeof x === "object" ? JSON.stringify(x) : String(x))).join(", ") : "None";
  if (typeof v === "object") return JSON.stringify(v, null, 1);
  return String(v);
}

function RecordsBox({ e }: { e: TExperiment }) {
  const extra: [string, unknown][] = [["variant_of", e.variant_of], ["replication_of", e.replication_of], ["duplicate_of", e.duplicate_of]];
  const entries = [...Object.entries(e.records), ...extra.filter(([, v]) => Array.isArray(v) && v.length > 0)];
  return (
    <details>
      <summary>Records (exact supporting ids)</summary>
      <div className="inner stack" style={{ gap: 8 }}>
        <p className="tiny" style={{ margin: 0 }}>For checking and auditing. You do not need these identifiers to read the findings.</p>
        <dl className="kv">
          {entries.map(([k, v]) => (
            <Fragment key={k}>
              <dt>{humanize(k)}</dt>
              <dd style={{ fontWeight: 400, minWidth: 0 }}><Code>{recordText(v)}</Code></dd>
            </Fragment>
          ))}
        </dl>
      </div>
    </details>
  );
}

function MeasuredBox({ e }: { e: TExperiment }) {
  const keys = [...METRIC_ORDER, ...Object.keys(e.metrics).filter((k) => !METRIC_ORDER.includes(k))];
  const rows = keys.filter((k) => METRIC_ORDER.includes(k) || k in e.metrics).map((k) => ({ k, v: e.metrics[k] }));
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div>
        <SubHead>What the software measured</SubHead>
        <p className="tiny" style={{ margin: 0 }}>
          Software measurements on past, reused validation data. They describe what happened, not what will happen.
        </p>
        <Bullets items={e.measured} />
      </div>
      {Object.keys(e.metrics).length ? (
        <Table<{ k: string; v: unknown }> rows={rows} rowKey={(r) => r.k} caption="Key measurements"
          columns={[
            { key: "m", label: "Measure", render: (r) => METRIC_LABELS[r.k] ?? humanize(r.k) },
            { key: "r", label: "Result", num: true, render: (r) => (PCT_METRICS.has(r.k) ? sigPct(r.v) : sig(r.v)) },
          ]} />
      ) : <p className="muted small" style={{ margin: 0 }}>No numeric results were produced for this run.</p>}
      {e.failed_checks.length ? (
        <div><SubHead>Checks not met</SubHead><Bullets items={e.failed_checks.map((c) => CHECK_WORDS[c] ?? humanize(c))} /></div>
      ) : null}
      {e.technical_failures.length ? <div><SubHead>Technical problems</SubHead><Bullets items={e.technical_failures} /></div> : null}
      {e.limitations.length ? <div><SubHead>Limits of the data</SubHead><Bullets items={e.limitations} /></div> : null}
    </div>
  );
}

function HypothesisBox({ e }: { e: TExperiment }) {
  const h = e.hypotheses;
  const parts: [string, string[]][] = [
    ["Concerns raised by the reviewer", h.concerns], ["Possible explanations (untested)", h.untested_explanations],
    ["Tests that could check them", h.next_tests],
  ];
  if (h.would_contradict) parts.push(["What would count against the idea", [h.would_contradict]]);
  const filled = parts.filter(([, items]) => items.some((x) => x.trim() !== ""));
  if (!filled.length) return null;
  return (
    <div className="card stack" style={{ gap: 8, borderStyle: "dashed" }}>
      <div>
        <SubHead>Still a hypothesis</SubHead>
        <p className="small" style={{ margin: 0 }}>These are ideas to test, not findings. None of them has been tested yet.</p>
      </div>
      {filled.map(([label, items]) => (
        <div key={label}><p className="small" style={{ margin: 0, fontWeight: 600 }}>{label}</p><Bullets items={items} /></div>
      ))}
      {h.author ? <p className="tiny" style={{ margin: 0 }}>Written by: {h.author}. Not a measurement.</p> : null}
    </div>
  );
}

function ExperimentCard({ e, campaignId, open }: { e: TExperiment; campaignId: string; open: boolean }) {
  const o = outcomeOf(e);
  const informed = informedBy(e, campaignId);
  const why: [string, string][] = [["Why it was tried", e.why], ["How it differs from earlier tests", e.differs_from],
    ["Why it was worth the cost", e.worth_cost]];
  const kind = e.kind ? KIND_WORDS[e.kind] : undefined;
  // a software note that the "why it was not run" statement already quotes is not repeated
  const extraNotes = e.proposal_notes.filter((n) => !e.measured.some((m) => m.includes(n)));
  return (
    <details open={open}>
      <summary>
        <span className="row" style={{ display: "inline-flex", gap: 8 }}>
          <strong>{e.iteration}. {e.title}</strong>
          <Pill tone={o.tone}>{o.label}</Pill>
        </span>
      </summary>
      <div className="inner stack" style={{ gap: 14 }}>
        <p className="small" style={{ margin: 0 }}>
          <strong>Outcome:</strong> {e.outcome_text}.{kind ? <> {kind}.</> : null}
        </p>
        {why.some(([, t]) => t.trim() !== "") ? (
          <div>
            <SubHead>What was tested and why</SubHead>
            {why.filter(([, t]) => t.trim() !== "").map(([label, t]) => (
              <p key={label} className="small" style={{ margin: "0 0 4px" }}><em>{label}:</em> {t}</p>
            ))}
          </div>
        ) : null}
        <div>
          <SubHead>Informed by</SubHead>
          {informed.length ? <Bullets items={informed} /> : <p className="muted small" style={{ margin: 0 }}>No earlier experiment or source was cited.</p>}
        </div>
        {RAN.has(e.outcome) ? <MeasuredBox e={e} /> : (
          <div>
            <SubHead>Why it was not run</SubHead>
            <Bullets items={e.measured} />
            {extraNotes.length ? <><p className="small" style={{ margin: "6px 0 0", fontWeight: 600 }}>Notes from the software checks</p><Bullets items={extraNotes} /></> : null}
          </div>
        )}
        <HypothesisBox e={e} />
        <RecordsBox e={e} />
      </div>
    </details>
  );
}

function CampaignCard({ c, first }: { c: TCampaign; first: boolean }) {
  const fin = FINAL[c.final.status] ?? {
    tone: "warn" as Tone, label: humanize(c.final.status),
    words: "The system could not describe this status. Treat the final test period as already seen.",
  };
  const experiments = [...c.experiments].sort((a, b) => a.iteration - b.iteration);
  const counts = new Map<string, { label: string; n: number }>();
  for (const e of experiments) {
    const k = e.outcome;
    const cur = counts.get(k);
    if (cur) cur.n += 1;
    else counts.set(k, { label: outcomeOf(e).label, n: 1 });
  }
  const runs = [...c.runs].reverse().map((r, i) => ({ ...r, key: `${r.run_id ?? "run"}-${i}` }));
  const runCols: Column<(typeof runs)[number]>[] = [
    { key: "s", label: "Started", render: (r) => ts(r.started) },
    { key: "i", label: "Experiments requested", num: true, render: (r) => (r.iterations === null ? UNAVAILABLE : String(r.iterations)) },
    { key: "r", label: "Researcher", render: (r) => r.researcher ?? UNAVAILABLE, hidePhone: true },
    { key: "c", label: "Critic", render: (r) => r.critic ?? UNAVAILABLE, hidePhone: true },
    { key: "e", label: "How it ended", render: (r) => r.reason_text ?? "Not recorded as finished (still running, or interrupted)" },
  ];
  const stuck = (c.usage.model_requests_unresolved ?? 0) + (c.usage.model_requests_outcome_unknown ?? 0);
  const openExperiments = first && experiments.length <= 6;
  const { research_end: rEnd, final_start: fStart, final_end: fEnd } = c.policy;
  return (
    <div className="card stack">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <h3 style={{ margin: 0 }}>{c.title}</h3>
        {c.demo ? <Pill tone="warn" icon="warn">Demo data: not evidence</Pill> : <Pill tone="neutral">Real data</Pill>}
      </div>
      <p className="small" style={{ margin: 0 }}>{c.objective}</p>
      <p className="tiny" style={{ margin: 0 }}>
        Started {ts(c.created_at)}{c.created_by ? ` by ${c.created_by}` : ""}.
        {rEnd ? ` Research period ends ${day(rEnd)}.` : ""}
        {fStart && fEnd ? ` Sessions ${day(fStart)} to ${day(fEnd)} were set aside for the final test.` : ""}
        {` Each run does at most ${c.iterations_per_run} experiments.`}
      </p>

      <div className="stack" style={{ gap: 6 }}>
        <SubHead>Final test period</SubHead>
        <div><Pill tone={fin.tone}>{fin.label}</Pill></div>
        <p className="small" style={{ margin: 0 }}>{fin.words}</p>
        <p className="small" style={{ margin: 0 }}>How a result would be confirmed: {c.final.confirmation.replace(/\.$/, "")}.</p>
        {c.final.reasons.length ? (
          <details>
            <summary>Why this status ({c.final.reasons.length})</summary>
            <div className="inner"><Bullets items={c.final.reasons} /></div>
          </details>
        ) : null}
      </div>

      <div className="stack" style={{ gap: 6 }}>
        <SubHead>Budgets used so far</SubHead>
        <div className="tiles">
          {Object.entries(c.budgets).map(([name, [used, max]]) => {
            const b = BUDGETS[name];
            const reached = max !== null && used >= max;
            return (
              <Tile key={name} label={b?.label ?? humanize(name)}
                value={max === null ? `${whole.format(used)} (no limit recorded)` : `${whole.format(used)} of ${whole.format(max)}`}
                help={`${b?.help ?? "Used so far, out of the most allowed."}${reached ? " Limit reached." : ""}`} />
            );
          })}
        </div>
      </div>

      <p className="small" style={{ margin: 0 }}><strong>Latest stop reason:</strong> {c.last_stop}</p>
      {c.pending_call ? (
        <Note tone="warn" icon="pause">
          <strong>Paused: an AI request has no recorded result.</strong>{" "}
          A request{c.pending_call.iteration !== null ? ` from experiment ${c.pending_call.iteration}` : ""} ({c.pending_call.role}) was sent,
          but its result was never recorded. It may have been processed and billed, so nothing more is sent for this campaign until a person
          chooses to retry it once (the retry counts against the model-call budget) or abandon it. To decide, run this command:
          <div style={{ margin: "6px 0" }}><Code>{c.pending_call.command}</Code></div>
          <span className="small">
            Replace <code>retry|abandon</code> with your choice, <code>NAME</code> with your name and <code>TEXT</code> with a short reason.
          </span>
        </Note>
      ) : stuck > 0 ? (
        <Note tone="neutral">
          {c.usage.model_requests_unresolved ?? 0} AI request(s) have no recorded result and {c.usage.model_requests_outcome_unknown ?? 0} ended
          with an unknown result. They count against the model-call budget.
        </Note>
      ) : null}
      {c.selected_base !== null ? (
        <p className="small" style={{ margin: 0 }}>New proposals build on experiment {c.selected_base} (a starting point chosen by a person).</p>
      ) : null}

      {runs.length ? (
        <details>
          <summary>Run history ({runs.length})</summary>
          <div className="inner stack" style={{ gap: 8 }}>
            <Table rows={runs} rowKey={(r) => r.key} columns={runCols} />
            {runs.some((r) => r.researcher === "fixture" || r.critic === "fixture") ? (
              <p className="tiny" style={{ margin: 0 }}>“fixture” is a built-in scripted stand-in for the AI researcher, used for demonstrations.</p>
            ) : null}
          </div>
        </details>
      ) : null}

      <div className="stack" style={{ gap: 8 }}>
        <h3 style={{ margin: 0 }}>Experiments ({experiments.length})</h3>
        {!experiments.length ? <p className="muted small" style={{ margin: 0 }}>No experiment has been recorded for this campaign yet.</p> : (
          <>
            <p className="small" style={{ margin: 0 }}>
              Every attempt is listed, including failed, blocked, repeated and stopped ones:{" "}
              {[...counts.values()].map((x) => `${x.n} × ${x.label.toLowerCase()}`).join("; ")}.
            </p>
            {experiments.map((e) => <ExperimentCard key={e.iteration} e={e} campaignId={c.campaign_id} open={openExperiments} />)}
          </>
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ results and approval
type Packet = {
  packet_id: string; hypothesis_id: string; strategy_version: string; origin: string; all_passed: boolean;
  gates: { name: string; title: string; explain: string; passed: boolean; value: unknown; threshold: unknown; note: string }[];
  approved: boolean; approvable: boolean; approvable_reason: string;
};
type Outcome = { ok: boolean; message: string; effect: string } | null;

/** The server's approval body allows only these four fields (no submission id); it re-checks eligibility itself. */
function useApproval(packetId: string) {
  const qc = useQueryClient();
  const [result, setResult] = useState<Outcome>(null);
  const m = useMutation({
    mutationFn: (v: { approved_by: string; statement: string }) =>
      api.action("approve-strategy", { packet_id: packetId, approved_by: v.approved_by, statement: v.statement, confirm: true }),
    onSuccess: (r) => {
      setResult(r.data);
      if (r.data.ok) void qc.invalidateQueries({ queryKey: ["research"] });
    },
    onError: (e) => setResult({ ok: false, effect: "", message: e instanceof ApiError ? e.message : String(e) }),
  });
  return { m, result };
}

const MIN_STATEMENT = 10;

function ApprovalForm({ packet, m }: { packet: Packet; m: ReturnType<typeof useApproval>["m"] }) {
  const [who, setWho] = useState("");
  const [statement, setStatement] = useState("");
  const [sure, setSure] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const pid = packet.packet_id;
  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    if (m.isPending) return;
    if (!who.trim()) return setProblem("Enter your name.");
    if (statement.trim().length < MIN_STATEMENT) return setProblem(`Write your approval statement in at least ${MIN_STATEMENT} characters.`);
    if (!sure) return setProblem("Tick the confirmation box to approve.");
    setProblem(null);
    m.mutate({ approved_by: who.trim(), statement: statement.trim() });
  };
  return (
    <form className="stack" style={{ gap: 10 }} onSubmit={submit} noValidate>
      <div className="grid2">
        <label className="field">Your name
          <input value={who} required maxLength={120} autoComplete="name" onChange={(e) => setWho(e.target.value)} />
        </label>
        <label className="field">Your approval statement (at least {MIN_STATEMENT} characters)
          <textarea value={statement} required maxLength={2000} aria-describedby={`ap-hint-${pid}`}
            onChange={(e) => setStatement(e.target.value)} />
        </label>
      </div>
      <p id={`ap-hint-${pid}`} className="tiny" style={{ margin: 0 }}>
        Say in your own words why you approve, for example that you read the checks above. The statement is stored with the approval.
      </p>
      <label className="row small" style={{ gap: 8, alignItems: "flex-start" }}>
        <input type="checkbox" checked={sure} required onChange={(e) => setSure(e.target.checked)} style={{ minHeight: 0, marginTop: 4 }} />
        <span>I have read the checks; I approve this strategy myself. It will be used by the next daily report; no order is placed.</span>
      </label>
      {problem ? <p role="alert" className="small" style={{ margin: 0, color: "var(--bad)", fontWeight: 600 }}>{problem}</p> : null}
      <div>
        <button className="btn primary" type="submit" disabled={m.isPending}>{m.isPending ? "Approving…" : "Approve this strategy"}</button>
      </div>
    </form>
  );
}

function ActionResult({ r }: { r: Outcome }) {
  if (!r) return null;
  return (
    <div role="status" aria-live="polite">
      <Note tone={r.ok ? "good" : "bad"}>{r.message}{r.effect ? <><br /><span className="small">{r.effect}</span></> : null}</Note>
    </div>
  );
}

function PacketCard({ p, approvals }: { p: Packet; approvals: Rec[] }) {
  const { m, result } = useApproval(p.packet_id);
  const failed = p.gates.filter((g) => !g.passed).length;
  const demo = p.origin === "DEMO" || p.origin === "FIXTURE";
  const mine = approvals.filter((a) => a["Packet"] === p.packet_id);
  const active = mine.find((a) => !a["Retired"]);
  const cols: Column<Packet["gates"][number]>[] = [
    {
      key: "c", label: "Check",
      render: (g) => (
        <>
          <strong>{g.title}</strong>
          {g.explain ? <div className="small muted">{g.explain}</div> : null}
          {g.note ? <div className="tiny">Note: {g.note}</div> : null}
        </>
      ),
    },
    { key: "p", label: "Outcome", render: (g) => (g.passed ? <Pill tone="good">Passed</Pill> : <Pill tone="bad">Failed</Pill>) },
    {
      key: "v", label: "Result vs required",
      render: (g) => <span className="num">Result {gateText(g.name, g.value)}<br /><span className="tiny">required {gateText(g.name, g.threshold)}</span></span>,
    },
  ];
  return (
    <div className="card stack" id={packetAnchor(p.packet_id)} tabIndex={-1}>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <div style={{ minWidth: 0, overflowWrap: "anywhere" }}>
          <h3 style={{ margin: 0 }}>{p.strategy_version}</h3>
          <p className="tiny" style={{ margin: 0 }}>Data origin: {p.origin}{demo ? " (demo: not evidence)" : ""} · idea {p.hypothesis_id}</p>
        </div>
        {p.all_passed ? <Pill tone="good">Passed every check</Pill> : <Pill tone="bad">Did not pass: {failed} of {p.gates.length} checks failed</Pill>}
      </div>
      {demo ? <p className="small muted" style={{ margin: 0 }}>Built on demo data: a demonstration of the process, not evidence about real markets.</p> : null}
      <div className="stack" style={{ gap: 6 }}>
        <SubHead>Checks a strategy must pass before it can be used</SubHead>
        <Table rows={p.gates} rowKey={(g) => g.name} columns={cols} empty="No checks are recorded for this result." />
      </div>

      {p.approvable ? (
        <div className="stack" style={{ gap: 10 }}>
          <SubHead>Approve this strategy (your decision)</SubHead>
          <Note tone="order">
            <strong>Approval affects only the next daily report.</strong> That report will use this strategy for its suggestions. A report
            that was already issued never changes, and approving never places an order.
          </Note>
          {p.approved ? <p className="small muted" style={{ margin: 0 }}>An earlier approval of this result was retired, so it can be approved again.</p> : null}
          <ApprovalForm packet={p} m={m} />
        </div>
      ) : (
        <div className="stack" style={{ gap: 6 }}>
          {p.approved && active ? (
            <Note tone="good" icon="check">
              Approved by {cell(active, "Approved by")} on {ts(typeof active["At"] === "string" ? active["At"] : null)}. Daily reports issued after
              that use this strategy. Reports issued earlier do not change.
            </Note>
          ) : <Note tone="neutral" icon="block">{p.approvable_reason}</Note>}
        </div>
      )}
      <ActionResult r={result} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ page
export interface ResearchPageProps {
  mode: "demo" | "real";
  go?: (patch: Partial<UrlState>, push?: boolean) => void;
  url?: UrlState;
  theme?: string;
}

export function ResearchPage({ mode, go, url, theme = "dark" }: ResearchPageProps) {
  const q = useQuery({ queryKey: ["research"], queryFn: api.research });
  const [wb, setWb] = useState<"none" | "quant" | "ml">("none");
  const [showAllStrategies, setShowAllStrategies] = useState(false);
  const [showAllApprovals, setShowAllApprovals] = useState(false);
  const curUrl: UrlState = useMemo(() => url ?? { view: "research" }, [url]);
  const termTheme: "dark" | "light" = theme === "light" ? "light" : "dark";
  const termCtx: TermValue = useMemo(() => ({
    mode,
    theme: termTheme,
    url: curUrl,
    go: go ?? (() => undefined),
    staging: mode === "real",
    reportsReady: true,
    openPanel: (id: string) => {
      if (id === "quant" || id === "ml") setWb(id);
      else go?.({ view: "terminal", ws: "research", panel: id }, true);
    },
  }), [mode, termTheme, curUrl, go]);
  const camps = useMemo(() => (q.data?.data.campaigns ?? []).map((c) => {
    const p = Campaign.safeParse(c);
    if (p.success) return { ok: true as const, c: p.data };
    const t = c["title"];
    return { ok: false as const, title: typeof t === "string" ? t : "a campaign", where: p.error.issues[0]?.path.join(".") ?? "" };
  }), [q.data]);
  // An evidence link from a recommendation (strategyEvidence.tsx) lands here with an anchor: once the records are shown,
  // scroll to the matching result or the approvals and move focus there, so keyboard and screen-reader users land too.
  // It runs when the records first show and again whenever the anchor is announced (hashchange), so a second visit with
  // the records already read lands too (review of a2f3f4d, finding 1).
  const loaded = !!q.data;
  useEffect(() => {
    if (!loaded) return;
    const land = () => {
      const id = decodeURIComponent(window.location.hash.slice(1));
      if (!id.startsWith("rs-")) return;
      const el = document.getElementById(id);
      if (!el) return;
      el.scrollIntoView?.({ block: "start" });
      if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "-1");
      el.focus({ preventScroll: true });
    };
    land();
    window.addEventListener("hashchange", land);
    return () => window.removeEventListener("hashchange", land);
  }, [loaded]);
  if (q.isLoading) return <Loading what="Loading research records" />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const { meta, data: d } = q.data;
  const good = camps.flatMap((x) => (x.ok ? [x.c] : []));
  const unreadable = camps.flatMap((x) => (x.ok ? [] : [x]));
  const problems = [...new Set(good.flatMap((c) => c.memory_problems))];
  const strategyCols: Column<Rec>[] = [
    { key: "h", label: "Hypothesis", render: (r) => <code>{cell(r, "Hypothesis")}</code>, hidePhone: true },
    { key: "t", label: "Title", render: (r) => cell(r, "Title") },
    { key: "f", label: "Family", render: (r) => <code>{cell(r, "Family")}</code>, hidePhone: true },
    { key: "s", label: "Status", render: (r) => <Pill tone="neutral">{humanize(cell(r, "Status"))}</Pill> },
    { key: "b", label: "Trial budget", num: true, render: (r) => numCell(r, "Trial budget") },
    { key: "n", label: "Trials", num: true, render: (r) => numCell(r, "Trials (family)") },
    { key: "x", label: "Failed or errored trials", num: true, render: (r) => numCell(r, "Failed/error trials") },
  ];
  const approvalCols: Column<Rec>[] = [
    { key: "s", label: "Strategy", render: (r) => cell(r, "Strategy") },
    // T-054: a demo or fixture approval never reads as the owner's, nor as a result that passed the gates
    { key: "k", label: "Kind", render: (r) => (isDemoApproval(r)
      ? <><Pill tone="warn">Demo record</Pill><div className="tiny">Not an owner approval; no passed gates are recorded for it.</div></>
      : <Pill tone="good">Owner approval</Pill>) },
    { key: "b", label: "Approved by", render: (r) => cell(r, "Approved by") },
    { key: "w", label: "When", render: (r) => ts(typeof r["At"] === "string" ? r["At"] : null) },
    { key: "o", label: "Data", render: (r) => cell(r, "Origin"), hidePhone: true },
    { key: "r", label: "Retired", render: (r) => (r["Retired"] ? ts(typeof r["Retired"] === "string" ? r["Retired"] : null) : "No") },
    { key: "t", label: "Statement", render: (r) => cell(r, "Statement"), hidePhone: true },
  ];

  const quantHref = toSearch({ ...curUrl, view: "terminal", ws: "research", panel: "quant" });
  const mlHref = toSearch({ ...curUrl, view: "terminal", ws: "research", panel: "ml" });

  const passed = d.packets.filter((p) => p.all_passed).length;
  const approvedPackets = d.packets.filter((p) => p.approved).length;
  const demoApprovals = d.approvals.filter(isDemoApproval).length;
  const ownerApprovals = d.approvals.length - demoApprovals;
  const ev = d.current_strategy ? evidenceFor(d.current_strategy, d) : null;
  return (
    <BPage title="Research" sub={`Recorded experiments, strategies under test, and verification checks · ${mode === "demo" ? "DEMO data, fictional companies" : "research records"}`}>
      <ContextLine meta={meta} />
      <div className="ob-grid">
        {/* the strategy the daily report uses, and what research has recorded */}
        <BCard tone="pink" span="aq-span-8" tall={1} id="rs-strategy" title="Strategy used by the daily report">
          <BHead id="rs-strategy" title="Strategy used by the daily report" side={<span className="ob-legend"><i />As recorded now</span>} />
          <p className="aq-fig-l">{d.current_strategy ?? "None approved"}</p>
          <p className="ob-muted">{d.current_strategy
            ? <>The suggestions in the latest daily report come from the strategy <strong>{d.current_strategy}</strong>.{mode === "demo" ? " It runs on demo data and is not validated." : ""}</>
            : <><strong>None approved (baseline forecasts only).</strong> The latest daily report shows only simple baseline forecasts and makes no buy or sell selection.</>}</p>
          {ev ? <p className="ob-muted">
            <strong>Evidence for it:</strong> {ev.packets.length ? `${ev.passed} of ${ev.packets.length} recorded results passed every gate. ` : "no recorded test result. "}
            {ev.ownerApproval ? "Approved by the owner." : ev.demoApproval ? "Its approval is a demo record: not an owner approval, and no passed gates are recorded for it." : "No approval is recorded for it."}{" "}
            {ev.packets[0] ? <a href={`#${packetAnchor(ev.packets[0].packet_id)}`}>See its result checks</a> : null}
            {ev.packets[0] && ev.approvals.length ? " · " : null}
            {ev.approvals.length ? <a href={`#${APPROVALS_ANCHOR}`}>See the approval record</a> : null}
          </p> : null}
          <div className="aq-counts">
            {([["Campaigns", d.campaigns.length], ["Strategy ideas under test", d.strategies.length], ["Finished results", d.packets.length], ["Owner approvals", ownerApprovals]] as const).map(([k, v]) => (
              <div key={k}><span className="ob-big ob-big-s">{v}</span><span className="ob-muted">{k}</span></div>
            ))}
          </div>
          {demoApprovals ? <p className="ob-muted ob-fine">Not counted: {demoApprovals} demo {demoApprovals === 1 ? "approval" : "approvals"}, which {demoApprovals === 1 ? "is" : "are"} not owner {demoApprovals === 1 ? "approval" : "approvals"} and {demoApprovals === 1 ? "has" : "have"} no passed gates recorded.</p> : null}
          <p className="ob-muted ob-fine"><strong>Tests on past data, not promises.</strong> Results describe what would have happened on stored history; nothing here places an order.</p>
        </BCard>

        <BCard tone="graph" span="aq-span-4" tall={1} id="rs-checks" title="Result checks">
          <BHead id="rs-checks" title="Result checks" side={<span className="ob-chip ob-chip-soft">{d.packets.length} {d.packets.length === 1 ? "result" : "results"}</span>} />
          {d.packets.length ? <>
            <p className="aq-fig-l">{passed}<span className="ob-unit"> of {d.packets.length}</span></p>
            <p className="ob-muted">finished results passed every gate</p>
            <TickStrip share={passed / d.packets.length} ticks={40} tall={8} />
            <div className="ob-list">
              <div className="ob-row ob-li"><i className="ob-sw ob-sw-a" /><span className="ob-li-k">Passed every gate</span><span className="ob-mono ob-li-v">{passed}</span></div>
              <div className="ob-row ob-li ob-rule"><i className="ob-sw ob-sw-b" /><span className="ob-li-k">Approved by the owner</span><span className="ob-mono ob-li-v">{approvedPackets}</span></div>
            </div>
          </> : <div className="ob-na"><b>No finished results yet</b><span>A result appears after a strategy's test runs are complete.</span></div>}
          <a className="ob-wide-btn" href="#rs-results"><Icon name="flask" size={16} /><span>Review results and approvals</span><Icon name="arrow" size={14} /></a>
        </BCard>
      </div>
      <SimplePageNav links={[
        ["rs-workbenches", "Workbenches"],
        ["rs-findings", "Findings"],
        ["rs-strategies", "Strategies"],
        ["rs-results", "Results"],
        ["rs-approvals", "Approvals"],
        ["rs-scorecards", "Forward scorecards"],
        ["rs-numeric-facts", "Numeric facts"],
        ["rs-enrichment", "Macro & reconciliation"],
        ["rs-questions", "Saved questions"],
        ["rs-library", "Document library"],
      ]} />
      {mode === "demo" ? (
        <Note tone="warn" icon="warn">
          <strong>Demo mode:</strong> every result on this page comes from fictional data and is not evidence about real markets.
        </Note>
      ) : null}

      <Section title="Quant and ML workbenches" id="rs-workbenches">
        <p className="small muted" style={{ margin: 0 }}>
          Interactive research engines for momentum, pairs, Monte Carlo risk scenarios, efficient frontier, vanilla options/Greeks,
          fixed income/FX, factor evaluation, valuation scenarios, theoretical derivatives and demonstration ML datasets. Research
          calculations never place orders or alter daily reports.
        </p>
        <div className="ob-grid">
          <BCard tone="blue" span="aq-span-6" id="rs-wb-quant" title="Quant workbench" flow>
            <div className="ob-row ob-between ob-wrap">
              <h3 id="rs-wb-quant-t" className="ob-ttl">Quant workbench</h3>
              <Pill tone="info">Synthetic · Demo · Eligible staged data</Pill>
            </div>
            <p className="small" style={{ margin: 0 }}>
              Run cross-sectional momentum, pairs cointegration, Monte Carlo portfolio scenarios (historical block bootstrap, parametric
              normal and Student-t), mean-variance efficient frontier, Black-Scholes-Merton European/American vanilla options and Greeks,
              fixed-income/FX, close-only factor exposures, valuation scenarios and the theoretical derivatives lab, and save reproducible
              research runs.
            </p>
            <div className="row">
              <button type="button" className="btn primary" aria-pressed={wb === "quant"}
                onClick={() => setWb((x) => (x === "quant" ? "none" : "quant"))}>
                {wb === "quant" ? "Hide Quant workbench" : "Open Quant workbench here"}
              </button>
              <a className="btn" href={quantHref}
                onClick={(e) => { e.preventDefault(); go?.({ view: "terminal", ws: "research", panel: "quant" }, true); }}>
                Open Quant workbench in Terminal
              </a>
            </div>
          </BCard>

          <BCard tone="green" span="aq-span-6" id="rs-wb-ml" title="ML workbench" flow>
            <div className="ob-row ob-between ob-wrap">
              <h3 id="rs-wb-ml-t" className="ob-ttl">ML workbench</h3>
              <Pill tone="warn" icon="warn">{mode === "real" ? "DEMO research only (restricted in REAL mode)" : "DEMO research only"}</Pill>
            </div>
            <p className="small" style={{ margin: 0 }}>
              {mode === "real"
                ? "Restricted in REAL mode: the ML workbench runs only in a DEMO home until admitted real price series and governance gates exist."
                : ML_CAPABILITY_COPY}
            </p>
            <div className="row">
              <button type="button" className="btn" aria-pressed={wb === "ml"}
                onClick={() => setWb((x) => (x === "ml" ? "none" : "ml"))}>
                {wb === "ml" ? "Hide ML workbench" : "Open ML workbench here"}
              </button>
              <a className="btn" href={mlHref}
                onClick={(e) => { e.preventDefault(); go?.({ view: "terminal", ws: "research", panel: "ml" }, true); }}>
                Open ML workbench in Terminal
              </a>
            </div>
          </BCard>
        </div>
        {wb !== "none" ? (
          <TermCtx.Provider value={termCtx}>
            <div className="card term aq-workbench" data-theme={termTheme}>
              <Suspense fallback={<Loading what="Loading workbench" />}>
                {wb === "quant" ? <QuantPanel /> : <MlPanel />}
              </Suspense>
            </div>
          </TermCtx.Provider>
        ) : null}
      </Section>

      <Section title="Research findings" id="rs-findings">
        <p className="small muted" style={{ margin: 0 }}>
          These are records of experiments, not established trading knowledge. An explanation stays a hypothesis until a separate test
          supports it.
        </p>
        {problems.length ? (
          <Note tone="bad">
            <strong>The research memory failed its integrity check,</strong> so these records may have been changed or damaged. Do not rely on
            them until this is looked into.
            <ul className="points">{problems.slice(0, 10).map((x) => <li key={x}>{x}</li>)}</ul>
            {problems.length > 10 ? <span className="small">…and {problems.length - 10} more.</span> : null}
          </Note>
        ) : null}
        {unreadable.map((u, i) => (
          <Note key={i} tone="warn">
            The record of {u.title} has an unexpected shape{u.where ? ` (${u.where})` : ""}, so it is not shown. The rest of this page still works.
          </Note>
        ))}
        {!camps.length ? (
          <Empty title="No research campaigns yet" icon="flask">
            A campaign is a bounded set of recorded experiments.{" "}
            {mode === "demo"
              ? <>Start a demonstration with <code>egxlab explore demo</code>.</>
              : <>Create one with <code>egxlab explore create</code>, then run it with <code>egxlab explore run --campaign &lt;id&gt;</code>.</>}{" "}
            Real-data research stays blocked until admitted real price data exists.
          </Empty>
        ) : good.map((c, i) => <CampaignCard key={c.campaign_id} c={c} first={i === 0} />)}
      </Section>

      <Section title="Strategies being tested" id="rs-strategies">
        {!d.strategies.length ? (
          <Empty title="No strategy ideas registered" icon="flask">
            Add one with <code>egxlab research add --file &lt;hypothesis.json&gt;</code> and test it with <code>egxlab research run</code>.
          </Empty>
        ) : (
          <>
            <Table<Rec> rows={showAllStrategies ? d.strategies : d.strategies.slice(0, 15)} rowKey={(r) => cell(r, "Hypothesis")} columns={strategyCols} />
            {d.strategies.length > 15 ? (
              <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <span className="tiny">Showing {showAllStrategies ? d.strategies.length : 15} of {d.strategies.length} strategies</span>
                <button type="button" className="btn small" onClick={() => setShowAllStrategies((v) => !v)}>
                  {showAllStrategies ? "Show fewer strategies" : `Show all ${d.strategies.length} strategies`}
                </button>
              </div>
            ) : null}
            <p className="tiny" style={{ margin: 0 }}>
              Trials counts every test run in the same family of ideas, failures included, and several ideas can share one family. It can
              therefore be larger than one idea's own trial budget.
            </p>
          </>
        )}
      </Section>

      <Section title="Results and owner approval" id="rs-results">
        {!d.packets.length ? (
          <Empty title="No finished results yet" icon="doc">A result appears here after a strategy's test runs are complete.</Empty>
        ) : d.packets.map((p) => <PacketCard key={p.packet_id} p={p} approvals={d.approvals} />)}
      </Section>

      <Section title="Approvals" id="rs-approvals">
        {!d.approvals.length ? <p className="muted small" style={{ margin: 0 }}>No strategy has been approved yet.</p> : (
          <div className="stack" style={{ gap: 8 }}>
            <Table<Rec> rows={showAllApprovals ? d.approvals : d.approvals.slice(0, 15)} rowKey={(r) => cell(r, "Approval")} columns={approvalCols} />
            {d.approvals.length > 15 ? (
              <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <span className="tiny">Showing {showAllApprovals ? d.approvals.length : 15} of {d.approvals.length} approvals</span>
                <button type="button" className="btn small" onClick={() => setShowAllApprovals((v) => !v)}>
                  {showAllApprovals ? "Show fewer approvals" : `Show all ${d.approvals.length} approvals`}
                </button>
              </div>
            ) : null}
          </div>
        )}
      </Section>

      <ScorecardsSection />

      <NumericFactsSection />

      <EnrichmentOverviewSection />

      <SavedQuestionsSection url={curUrl} go={go} mode={mode} />

      <LibrarySection />
    </BPage>
  );
}
