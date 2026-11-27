// Data & system: what the recommendations rest on, what is missing, and whether the program itself is healthy. Status is
// always shown as an icon plus words, and a finished run is never shown as a success unless every step really succeeded.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useState, type ReactNode } from "react";
import { z } from "zod";
import { api } from "../api";
import { FeeProfilesSection } from "./EngineSettings";
import { ExecutionSettingsSection } from "./ExecutionSettings";
import { FeeEstimateSection } from "./FeeEstimate";
import { ShortingSettingsSection } from "./ShortingSettings";
import { RunPinsSection } from "./RunPins";
import { StagingSection } from "./Staging";
import { SimplePageNav } from "../simple/SimplePageNav";
import { BCard, BHead, BPage } from "../shell/Bento";
import { TickStrip } from "./overview/charts";
import { day, num, share, stamp, toSearch, UNAVAILABLE, type UrlState } from "../lib";
import { Num, type TSystem } from "../schemas";
import {
  type Column, ContextLine, Empty, ErrorBox, Icon, Loading, SourceAddress, Note, PlainList, Pill, PriceStatus, Section, Table, Tile,
} from "../ui";
import { TermCtx, type TermValue } from "../terminal/context";
import { CandidatesPanel } from "../terminal/panels/candidates";

type Tone = "good" | "warn" | "bad" | "neutral" | "info";
type Rec = Record<string, unknown>;
type Run = TSystem["runs"][number];
type Collector = TSystem["collector"];
type CollectorRun = Collector["runs"][number];

// ------------------------------------------------------------------------------------------------ formatting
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

function humanize(s: string): string {
  const t = s.replace(/_/g, " ").trim().toLowerCase();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : UNAVAILABLE;
}

/** Timestamps arrive as ISO or as "2026-10-07 03:17:48+00:00" (with a space); both are shown in UTC. */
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

function tokens(v: unknown): string {
  const n = asNumber(v);
  return n === null ? UNAVAILABLE : whole.format(n);
}

function usd(v: unknown): string {
  const n = asNumber(v);
  return n === null ? UNAVAILABLE : `$${Number.isInteger(n) ? whole.format(n) : sig4.format(n)}`;
}

function ageText(days: number): string {
  return days <= 0 ? "Today" : days === 1 ? "1 day ago" : `${whole.format(days)} days ago`;
}

function Code({ children }: { children: ReactNode }) {
  return <code style={{ wordBreak: "break-all", whiteSpace: "pre-wrap" }}>{children}</code>;
}

function SubHead({ children }: { children: ReactNode }) {
  return <h3 style={{ margin: "0 0 4px" }}>{children}</h3>;
}

// ------------------------------------------------------------------------------------------------ blockers
export function BlockersSection({ d, rid }: { d: TSystem; rid?: string }) {
  const c = d.counts;
  const rows = d.blockers.map((b, i) => ({ ...b, key: `${b.reason.raw}-${i}` }));
  const cols: Column<(typeof rows)[number]>[] = [
    {
      key: "why", label: "Reason",
      render: (b) => <>{b.reason.category ? <span className="cat">{b.reason.category}</span> : null}{b.reason.text}</>,
    },
    {
      key: "n", label: "Securities affected",
      render: (b) => (
        <>
          {b.securities} of {b.of_abstaining} securities without a recommendation
          <div className="tiny">The report holds {b.of_in_report} securities in all.</div>
        </>
      ),
    },
  ];
  const raws = [...d.blockers.map((b) => b.reason.raw), ...d.notes.map((n) => n.raw)].filter((x) => x.trim() !== "");
  const [all, setAll] = useState(false);
  const FIRST = 10;
  const shown = all ? rows : [...rows].sort((a, b) => b.securities - a.securities).slice(0, FIRST);
  return (
    <Section title="Why recommendations are blocked" id="sys-blockers">
      {!c ? (
        <Note tone="neutral">
          {rid ? "This report's details could not be read, so the reasons cannot be shown." : "There is no daily report yet, so there are no reasons to show."}
        </Note>
      ) : (
        <>
          {c.in_report > 0 && c.abstentions === c.in_report ? (
            <Note tone="warn" icon="block">
              <strong>No security has a recommendation in this report.</strong> Each one is missing information the system needs, so it makes no
              call rather than guessing. The reasons are below.
            </Note>
          ) : null}
          {!rows.length ? (
            c.abstentions === 0
              ? <Note tone="good">Nothing is blocked: every security in this report has a recommendation.</Note>
              : <Note tone="neutral">{c.abstentions} securities have no recommendation, but no reason was recorded for them.</Note>
          ) : (
            <>
              <Table rows={shown} rowKey={(b) => b.key} columns={cols} />
              {rows.length > FIRST ? (
                <button type="button" className="btn small" aria-expanded={all} onClick={() => setAll(!all)} style={{ alignSelf: "flex-start" }}>
                  {all ? `Show the ${FIRST} most common reasons only` : `Show all ${rows.length} reasons`}
                </button>
              ) : null}
              <p className="tiny" style={{ margin: 0 }}>
                One security can have more than one reason, so the rows can add up to more than the number of securities without a recommendation.
              </p>
            </>
          )}
        </>
      )}
      {d.notes.length ? (
        <div>
          <SubHead>Notes about this report</SubHead>
          <PlainList items={d.notes} />
        </div>
      ) : null}
      {raws.length ? (
        <details>
          <summary>Technical codes ({raws.length})</summary>
          <div className="inner stack" style={{ gap: 6 }}>
            <p className="tiny" style={{ margin: 0 }}>The stored codes behind the reasons above, for support or checking.</p>
            <ul className="points">{raws.map((x, i) => <li key={i}><Code>{x}</Code></li>)}</ul>
          </div>
        </details>
      ) : null}
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ freshness
type Win = 20 | 60 | 120 | "all";
const WINDOWS: { value: Win; label: string }[] = [
  { value: 20, label: "Last 20 sessions" }, { value: 60, label: "Last 60 sessions" }, { value: 120, label: "Last 120 sessions" },
  { value: "all", label: "All stored sessions" },
];

export function FreshnessSection() {
  const [win, setWin] = useState<Win>(60);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const q = useQuery({ queryKey: ["freshness", win], queryFn: () => api.freshness(win), placeholderData: keepPreviousData });
  type Row = NonNullable<typeof q.data>["data"]["rows"][number];
  const cols: Column<Row>[] = [
    { key: "t", label: "Ticker", render: (r) => <strong>{r.ticker}</strong> },
    { key: "s", label: "Status", render: (r) => <PriceStatus status={r.status} /> },
    { key: "d", label: "Last price date", render: (r) => (r.last_bar ? day(r.last_bar) : win === "all" ? "No price stored" : "None in this window") },
    { key: "c", label: "Coverage", num: true, render: (r) => (r.coverage_pct === null ? UNAVAILABLE : `${num(r.coverage_pct)}%`) },
    { key: "m", label: "Missing sessions", num: true, render: (r) => (r.coverage_pct === null ? UNAVAILABLE : String(r.missing)) },
    { key: "o", label: "Data origin", render: (r) => r.origin, hidePhone: true },
  ];
  const isProblem = (r: Row) => r.status === "STALE" || r.missing > 0 || r.last_bar === null || (r.coverage_pct !== null && r.coverage_pct < 100);
  const d = q.data?.data;
  const meta = q.data?.meta;
  const all = d?.rows ?? [];
  const rows = onlyProblems ? all.filter(isProblem) : all;
  return (
    <Section title="Price freshness by security" id="sys-fresh">
      <div className="row" style={{ alignItems: "flex-end" }}>
        <label className="field">Time window
          <select value={String(win)} onChange={(e) => setWin(WINDOWS.find((w) => String(w.value) === e.target.value)?.value ?? 60)}>
            {WINDOWS.map((w) => <option key={String(w.value)} value={String(w.value)}>{w.label}</option>)}
          </select>
        </label>
        <label className="row small" style={{ gap: 6, minHeight: 40 }}>
          <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} style={{ minHeight: 0 }} />
          Only show problems
        </label>
      </div>
      {q.isLoading ? <Loading what="Loading price freshness" /> : q.error || !d ? <ErrorBox error={q.error} /> : (
        <>
          <p className="tiny" style={{ margin: 0 }} aria-live="polite">
            {q.isFetching ? "Updating… " : ""}Showing {rows.length} of {all.length} securities.
          </p>
          {!all.length ? (
            <Empty title="Price freshness cannot be measured" icon="block">{d.note}</Empty>
          ) : !rows.length ? (
            <Note tone="good">No problems found in this window: every security has a current price and no missing sessions.</Note>
          ) : (
            <Table rows={rows} rowKey={(r) => r.security_id} columns={cols} />
          )}
          {all.length ? <p className="tiny" style={{ margin: 0 }}>{d.note}</p> : null}
          <p className="tiny" style={{ margin: 0 }}>
            Coverage is the share of expected trading sessions that have a stored price. A security is expected to trade only while it is listed,
            so for a security with no expected sessions in the window coverage and missing sessions are not available.
          </p>
          {meta ? <ContextLine meta={meta} /> : null}
        </>
      )}
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ sources and held-back records
function sourcePill(r: Rec): ReactNode {
  if (cell(r, "Usable").toLowerCase() === "yes") return <Pill tone="good">Usable</Pill>;
  const status = String(r["Status"] ?? "");
  if (status === "BLOCKED_BY_NETWORK" || status === "DISABLED") return <Pill tone="bad">Blocked</Pill>;
  return <Pill tone="warn" icon="warn">Not yet verified</Pill>;
}

export function SourcesSection({ d }: { d: TSystem }) {
  const cols: Column<Rec>[] = [
    {
      key: "s", label: "Source",
      render: (r) => {
        const url = typeof r["URL"] === "string" ? r["URL"] : "";
        return /^https?:\/\//i.test(url) ? <SourceAddress href={url} name={<strong>{cell(r, "Source")}</strong>} /> : <strong>{cell(r, "Source")}</strong>;
      },
    },
    { key: "k", label: "Kind", render: (r) => humanize(cell(r, "Kind")), hidePhone: true },
    { key: "u", label: "Status", render: sourcePill },
    {
      key: "r", label: "Reason",
      render: (r) => <>{cell(r, "Reason")}{r["Terms note"] ? <div className="tiny">Terms: {cell(r, "Terms note")}</div> : null}</>,
    },
  ];
  return (
    <Section title="Data sources" id="sys-sources">
      <p className="small muted" style={{ margin: 0 }}>
        Only a source marked Usable can supply data. The others cannot be used yet; the reason is shown for each.
      </p>
      <Table<Rec> rows={d.sources} rowKey={(r) => cell(r, "Source")} columns={cols} empty="No data sources are listed." />
    </Section>
  );
}

export function QuarantineSection({ d }: { d: TSystem }) {
  const cols: Column<Rec>[] = [
    { key: "i", label: "ID", render: (r) => <Code>{cell(r, "ID")}</Code>, hidePhone: true },
    { key: "k", label: "Kind", render: (r) => cell(r, "Kind") },
    { key: "r", label: "Reason", render: (r) => cell(r, "Reason") },
    { key: "c", label: "Held back since", render: (r) => ts(typeof r["Created"] === "string" ? r["Created"] : null) },
    { key: "p", label: "Content (start)", render: (r) => <Code>{cell(r, "Payload")}</Code>, hidePhone: true },
  ];
  return (
    <Section title="Held-back records" id="sys-quarantine">
      {d.quarantine_open > 0 ? (
        <>
          <Note tone="warn" icon="pause">
            <strong>{d.quarantine_open} {d.quarantine_open === 1 ? "record is" : "records are"} being held back.</strong> They did not pass the
            checks when they were received, so they are kept aside instead of being used.
          </Note>
          <details>
            <summary>Show the held-back records</summary>
            <div className="inner stack" style={{ gap: 8 }}>
              <Table<Rec> rows={d.quarantine} rowKey={(r) => cell(r, "ID")} columns={cols} />
              {d.quarantine.length < d.quarantine_open
                ? <p className="tiny" style={{ margin: 0 }}>Showing the first {d.quarantine.length} of {d.quarantine_open}.</p> : null}
            </div>
          </details>
        </>
      ) : <Note tone="good">No records are being held back.</Note>}
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ research collector
function failedSteps(run: CollectorRun) {
  return run.steps.filter((s) => s.exit_code !== 0 || s.timed_out);
}

function stepProblem(s: CollectorRun["steps"][number]): string {
  const parts = [s.exit_code === null ? "no exit code recorded" : `exit code ${s.exit_code}`];
  if (s.timed_out) parts.push("timed out");
  return parts.join(", ");
}

function CollectorRunCard({ run }: { run: CollectorRun }) {
  const bad = failedSteps(run);
  return (
    <div className="card stack" style={{ gap: 8 }}>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <strong>Run {run.stamp}</strong>
          <div className="tiny">Finished: {run.finished_at ? ts(run.finished_at) : "not recorded"}</div>
        </div>
        {run.status === "COMPLETE" ? <Pill tone="good">All steps exited normally</Pill>
          : run.status === "PARTIAL" ? <Pill tone="warn">Partial</Pill>
          : run.status === "FAILED" ? <Pill tone="bad">Failed: no step completed</Pill>
          : <Pill tone="neutral" icon="pause">Not recorded as finished</Pill>}
      </div>
      <p className="small" style={{ margin: 0 }}>{run.status_text}</p>
      {run.status === "COMPLETE" ? (
        <p className="small muted" style={{ margin: 0 }}>
          That is all this says: no step ended with an error. Whether the data it collected is good enough to use is checked separately.
        </p>
      ) : null}
      {/* A partial run does not always have a failed step: the collector reports a run whose every step exited 0 as
          partial when the market build said its output was incomplete. Listing "steps that failed" with nothing under it
          would contradict the sentence above, so the list appears only when there is something to list. */}
      {(run.status === "PARTIAL" || run.status === "FAILED") && bad.length ? (
        <div>
          <p className="small" style={{ margin: 0, fontWeight: 600 }}>
            {run.status === "FAILED" ? "Steps that failed" : `Steps that failed (${bad.length} of ${run.steps.length})`}
          </p>
          <ul className="points">
            {bad.map((s, i) => (
              <li key={`${s.step}-${i}`}><strong>{s.step}</strong>: {stepProblem(s)}.{s.note ? ` ${s.note}` : ""}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {run.status === "RUNNING_OR_INTERRUPTED" ? (
        // No liveness claim: the sentence above already says what the record holds, which may be a launcher that
        // stopped with an error rather than a run that is still going.
        <p className="small muted" style={{ margin: 0 }}>This run has no recorded end, so treat its data as unfinished.</p>
      ) : null}
      <p className="small" style={{ margin: 0 }}>
        Collector's own admission result: {run.admission ?? "not recorded"}. Marked eligible for recommendations:{" "}
        {run.production_eligible === null ? "not recorded" : run.production_eligible ? "yes" : "no"}. This page does not re-check either.
      </p>
      {run.steps.length ? (
        <details>
          <summary>All steps ({run.steps.length})</summary>
          <div className="inner">
            <Table rows={run.steps.map((s, i) => ({ ...s, key: `${s.step}-${i}` }))} rowKey={(s) => s.key} columns={[
              { key: "s", label: "Step", render: (s) => s.step },
              { key: "e", label: "Exit code (0 = normal)", num: true, render: (s) => (s.exit_code === null ? UNAVAILABLE : String(s.exit_code)) },
              { key: "t", label: "Timed out", render: (s) => (s.timed_out ? "Yes" : "No") },
              { key: "n", label: "Note", render: (s) => s.note || "" },
            ]} />
          </div>
        </details>
      ) : null}
    </div>
  );
}

export function CollectorSection({ col }: { col: Collector }) {
  const t = col.task;
  return (
    <Section title="Research collector" id="sys-collector">
      {!col.configured ? (
        <Note tone="neutral" icon="server">
          <strong>The collector status is not connected.</strong> It is shown when the app is started with <code>--collector-root</code> (or
          the <code>EGXLAB_COLLECTOR_ROOT</code> setting) pointing at the collector's data folder.
        </Note>
      ) : (
        <>
          <p className="small muted" style={{ margin: 0 }}>Reading the collector's records in the folder <strong>{col.root_name ?? UNAVAILABLE}</strong>.</p>
          {!col.runs.length ? <Note tone="neutral">No collector run records were found in that folder yet.</Note> : col.runs.map((r, i) => <CollectorRunCard key={`${r.stamp}-${i}`} run={r} />)}
          {t ? (
            <div className="card stack" style={{ gap: 8 }}>
              <SubHead>Scheduled task</SubHead>
              {!t.available ? <Note tone="neutral">{t.note}</Note> : (
                <>
                  <dl className="kv" style={{ margin: 0 }}>
                    <dt>Task</dt><dd>{t.name}</dd>
                    <dt>State</dt><dd>{t.state ?? UNAVAILABLE}</dd>
                    <dt>Last run</dt><dd>{t.last_run ?? UNAVAILABLE}</dd>
                    <dt>Last result</dt>
                    <dd>
                      {t.last_result === null ? UNAVAILABLE : t.last_result === "0" ? "0 (the last run ended without an error code)" : (
                        <Pill tone="warn">Result {t.last_result}: the last run did not finish cleanly</Pill>
                      )}
                    </dd>
                    <dt>Next run</dt><dd>{t.next_run ?? UNAVAILABLE}</dd>
                  </dl>
                  <p className="small" style={{ margin: 0 }}>{t.note}</p>
                </>
              )}
            </div>
          ) : null}
        </>
      )}
      <p className="tiny" style={{ margin: 0 }}>{col.note}</p>
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ system health
const RUN_PILL: Record<Run["status"], { tone: Tone; label: string; icon?: string }> = {
  COMPLETE: { tone: "good", label: "Completed" },
  PARTIAL: { tone: "warn", label: "Partial: some stages failed" },
  FAILED: { tone: "bad", label: "Failed" },
  STARTED: { tone: "neutral", label: "Not recorded as finished", icon: "pause" },
  OTHER: { tone: "neutral", label: "Unknown status" },
};

function RunPill({ status }: { status: Run["status"] }) {
  const p = RUN_PILL[status];
  return <Pill tone={p.tone} icon={p.icon}>{p.label}</Pill>;
}

export function HealthSection({ d }: { d: TSystem }) {
  const last = d.runs.find((r) => r.kind === "daily_report") ?? d.runs[0];
  const mem = d.memory_problems;
  const noBackup = d.backups.length === 0;
  const runCols: Column<Run>[] = [
    {
      key: "s", label: "Status",
      render: (r) => <><RunPill status={r.status} />{r.status !== "COMPLETE" ? <div className="tiny">{r.status_text}</div> : null}</>,
    },
    { key: "k", label: "Kind", render: (r) => humanize(r.kind) },
    { key: "a", label: "As of", render: (r) => day(r.as_of) },
    { key: "st", label: "Started", render: (r) => ts(r.started), hidePhone: true },
    { key: "f", label: "Finished", render: (r) => (r.finished ? ts(r.finished) : r.status === "STARTED" ? "Not recorded" : UNAVAILABLE), hidePhone: true },
    { key: "fl", label: "Flags", num: true, render: (r) => String(r.flags) },
    { key: "e", label: "Stage errors", num: true, render: (r) => (r.stage_errors > 0 ? <Pill tone="warn">{r.stage_errors}</Pill> : "0") },
  ];
  const backupCols: Column<Rec>[] = [
    { key: "b", label: "Backup", render: (r) => <Code>{cell(r, "Backup")}</Code> },
    { key: "c", label: "Created", render: (r) => ts(typeof r["Created"] === "string" && r["Created"] !== "—" ? r["Created"] : null) },
    { key: "f", label: "Files", num: true, render: (r) => cell(r, "Files") },
    { key: "l", label: "Ledger entries covered", num: true, render: (r) => cell(r, "Ledger head seq"), hidePhone: true },
    {
      key: "i", label: "Integrity check",
      render: (r) => (cell(r, "Integrity").toLowerCase() === "ok" ? <Pill tone="good">Passed</Pill> : <Pill tone="warn">{cell(r, "Integrity")}</Pill>),
    },
  ];
  return (
    <Section title="System health" id="sys-health">
      <div className="tiles">
        <Tile label="Last daily report run"
          value={last ? <RunPill status={last.status} /> : UNAVAILABLE}
          help={last
            ? [last.status !== "COMPLETE" ? last.status_text : "", last.as_of ? `Report for ${day(last.as_of)}` : "", `Started ${ts(last.started)}`]
              .filter(Boolean).join(" · ")
            : "No run is recorded yet."} />
        <Tile label="Records integrity"
          value={d.ledger_chain_ok ? <Pill tone="good">Intact</Pill> : <Pill tone="bad">Broken</Pill>}
          help="Your recorded transactions are linked so that any later edit would break the chain." />
        <Tile label="Research memory"
          value={mem < 0 ? <Pill tone="warn">Could not be checked</Pill> : mem === 0 ? <Pill tone="good">No problems found</Pill>
            : <Pill tone="bad">{mem} {mem === 1 ? "problem" : "problems"}</Pill>}
          help="Integrity check of the stored research experiments." />
        <Tile label="Latest backup"
          value={d.latest_backup_age_days === null ? <Pill tone="warn">{noBackup ? "No backup found" : "Date not readable"}</Pill> : ageText(d.latest_backup_age_days)}
          help="Backups are made with egxlab backup." />
      </div>
      {!d.ledger_chain_ok ? (
        <Note tone="bad">
          <strong>The record of your transactions failed its integrity check</strong>
          {d.ledger_broken_at === null || d.ledger_broken_at === undefined ? "" : <> at entry <Code>{typeof d.ledger_broken_at === "object" ? JSON.stringify(d.ledger_broken_at) : String(d.ledger_broken_at)}</Code></>}.
          Do not rely on the recorded balances until this is looked into.
        </Note>
      ) : null}
      {mem < 0 ? <Note tone="warn">The research memory could not be checked, so its integrity is unknown.</Note> : null}
      {mem > 0 ? <Note tone="bad">The research memory failed its integrity check. Do not rely on the stored research records until this is looked into.</Note> : null}
      {noBackup ? <Note tone="warn">No backup was found. Run <code>egxlab backup</code>.</Note> : null}
      {!noBackup && d.latest_backup_age_days === null ? <Note tone="warn">Backups exist, but none has a readable creation date, so their age is unknown.</Note> : null}

      <details>
        <summary>Run history ({d.runs.length})</summary>
        <div className="inner stack" style={{ gap: 8 }}>
          <Table rows={d.runs} rowKey={(r) => r.run_id} columns={runCols} empty="No runs are recorded yet." />
          <p className="tiny" style={{ margin: 0 }}>
            Flags are notes a run raised about its data. Stage errors are steps that failed during the run; a run with a stage error is partial,
            not complete. Only the 60 most recent runs are listed.
          </p>
        </div>
      </details>
      <details>
        <summary>Backups ({d.backups.length})</summary>
        <div className="inner">
          <Table<Rec> rows={d.backups} rowKey={(r) => cell(r, "Backup")} columns={backupCols} empty="No backups were found. Run egxlab backup." />
        </div>
      </details>
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ AI assistance
const UsageRow = z.object({
  usage_id: z.number(), run_id: z.string().nullable(), role: z.string().nullable(), provider: z.string().nullable(),
  model: z.string().nullable(), input_tokens: Num, output_tokens: Num, cost_usd: Num, status: z.string().nullable(),
  created_at: z.string().nullable(),
});
const Ai = z.object({
  provider: z.string(), model: z.string().nullable(), enabled: z.boolean(),
  ceilings_per_run: z.object({ calls: Num, input_tokens: Num, output_tokens: Num, cost_usd: Num }),
  attempts: z.object({
    total: z.number(), by_outcome: z.record(z.string(), z.number()), mock_or_fixture: z.number(),
    input_tokens_known: z.number(), output_tokens_known: z.number(),
  }),
  note: z.string(),
  recent_usage: z.array(UsageRow),
});
type TUsage = z.infer<typeof UsageRow>;

const OUTCOME_WORDS: Record<string, { label: string; tone: Tone; words: string }> = {
  RESPONSE_OK: { label: "Answered", tone: "neutral", words: "The provider answered normally." },
  RESPONSE_REFUSED: { label: "Refused", tone: "neutral", words: "The provider answered but declined the request." },
  RESPONSE_TRUNCATED: { label: "Cut off", tone: "neutral", words: "The answer was cut off before it finished." },
  RESPONSE_INVALID: { label: "Unusable answer", tone: "neutral", words: "An answer arrived but was malformed, so it was not used." },
  HTTP_ERROR: { label: "Provider error", tone: "neutral", words: "The provider returned an error. The result is known." },
  OUTCOME_UNKNOWN: {
    label: "Result unknown", tone: "warn",
    words: "The request failed in transit after it may have reached the provider, so it may have been processed and billed. It is not repeated " +
      "automatically: a person must choose to retry it once or abandon it.",
  },
  UNRESOLVED: {
    label: "No result recorded", tone: "warn",
    words: "The request was sent and counted, but its result was never recorded, for example because the program stopped. It may have been " +
      "processed and billed. It is not repeated automatically.",
  },
};

const PROVIDERS: Record<string, string> = { none: "None (AI is off)", mock: "Mock (built-in test responses)", anthropic: "Anthropic" };

export function AiSection({ raw }: { raw: Rec }) {
  const p = Ai.safeParse(raw);
  if (!p.success) {
    return (
      <Section title="AI assistance" id="sys-ai">
        <Note tone="warn">The AI usage details have an unexpected shape ({p.error.issues[0]?.path.join(".") ?? "unknown"}), so they are not shown.</Note>
      </Section>
    );
  }
  const a = p.data;
  const off = a.provider === "none" || !a.enabled;
  const outcomes = Object.entries(a.attempts.by_outcome).sort((x, y) => y[1] - x[1]);
  const usageCols: Column<TUsage>[] = [
    { key: "w", label: "When", render: (r) => ts(r.created_at) },
    { key: "r", label: "Run", render: (r) => <Code>{r.run_id ?? UNAVAILABLE}</Code>, hidePhone: true },
    { key: "o", label: "Role", render: (r) => r.role ?? UNAVAILABLE },
    { key: "p", label: "Provider", render: (r) => r.provider ?? UNAVAILABLE, hidePhone: true },
    { key: "m", label: "Model", render: (r) => r.model ?? UNAVAILABLE, hidePhone: true },
    { key: "i", label: "Input tokens", num: true, render: (r) => tokens(r.input_tokens) },
    { key: "u", label: "Output tokens", num: true, render: (r) => tokens(r.output_tokens) },
    { key: "c", label: "Cost (estimate)", num: true, render: (r) => usd(r.cost_usd) },
    { key: "s", label: "Status", render: (r) => r.status ?? UNAVAILABLE },
  ];
  return (
    <Section title="AI assistance" id="sys-ai">
      {off ? (
        <Note tone="neutral" icon="info">
          <strong>AI is switched off</strong> (provider: {a.provider}). The daily reports are numbers only, and no request is sent to an AI provider.
          Demonstration research may still use built-in scripted test responses; they appear below as MOCK and are not real AI answers.
        </Note>
      ) : (
        <Note tone="info">
          AI assistance is switched on (provider {PROVIDERS[a.provider] ?? a.provider}{a.model ? `, model ${a.model}` : ""}). Text an AI writes can be wrong.
        </Note>
      )}
      <div className="tiles">
        <Tile label="Provider" value={PROVIDERS[a.provider] ?? a.provider} />
        <Tile label="Model" value={a.model ?? (off ? "Not used" : UNAVAILABLE)} />
        <Tile label="Status" value={off ? <Pill tone="neutral" icon="block">Off</Pill> : <Pill tone="info">On</Pill>} />
      </div>
      <div>
        <SubHead>Ceilings for one run</SubHead>
        <div className="tiles">
          <Tile label="Requests" value={tokens(a.ceilings_per_run.calls)} help="Most AI requests one run may send." />
          <Tile label="Input tokens" value={tokens(a.ceilings_per_run.input_tokens)} help="Most text sent to the AI in one run." />
          <Tile label="Output tokens" value={tokens(a.ceilings_per_run.output_tokens)} help="Most text the AI may write in one run." />
          <Tile label="Cost" value={usd(a.ceilings_per_run.cost_usd)} help="Estimated from list prices, not a provider bill." />
        </div>
      </div>
      <div>
        <SubHead>Requests recorded</SubHead>
        {a.attempts.total === 0 ? <p className="muted small" style={{ margin: 0 }}>No AI request has been recorded.</p> : (
          <div className="stack" style={{ gap: 10 }}>
            <div className="tiles">
              <Tile label="AI requests" value={whole.format(a.attempts.total)} help="Each is counted before it is sent, so failed or unanswered ones count too." />
              <Tile label="Built-in test responses" value={whole.format(a.attempts.mock_or_fixture)} help="Mock or fixture requests; they are not billed." />
              <Tile label="Tokens with known usage" value={`${whole.format(a.attempts.input_tokens_known)} in / ${whole.format(a.attempts.output_tokens_known)} out`}
                help="Requests that did not report usage are left out, never counted as zero." />
            </div>
            <Table rows={outcomes.map(([k, n]) => ({ k, n }))} rowKey={(r) => r.k} columns={[
              {
                key: "o", label: "What happened",
                render: (r) => {
                  const w = OUTCOME_WORDS[r.k];
                  return w ? <Pill tone={w.tone}>{w.label}</Pill> : <Pill tone="neutral">{humanize(r.k)}</Pill>;
                },
              },
              { key: "n", label: "Requests", num: true, render: (r) => String(r.n) },
              { key: "w", label: "What it means", render: (r) => OUTCOME_WORDS[r.k]?.words ?? "An outcome this page has no description for." },
            ]} />
          </div>
        )}
      </div>
      <p className="tiny" style={{ margin: 0 }}>{a.note}</p>
      <details>
        <summary>Recent usage ({a.recent_usage.length})</summary>
        <div className="inner">
          <Table rows={a.recent_usage} rowKey={(r) => String(r.usage_id)} columns={usageCols} empty="No usage is recorded yet." />
        </div>
      </details>
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ page
export interface SystemPageProps {
  rid?: string;
  theme: string;
  mode?: "demo" | "real";
  go?: (patch: Partial<UrlState>, push?: boolean) => void;
  url?: UrlState;
}

export function SystemPage({ rid, theme, mode, go, url }: SystemPageProps) {
  const q = useQuery({ queryKey: ["system", rid ?? null], queryFn: () => api.system(rid), refetchInterval: 60_000 });
  const [showCandidates, setShowCandidates] = useState(false);
  const effMode: "demo" | "real" = mode ?? q.data?.meta.mode ?? "real";
  const curUrl: UrlState = useMemo(() => url ?? { view: "system" }, [url]);
  const termTheme: "dark" | "light" = theme === "light" ? "light" : "dark";
  const termCtx: TermValue = useMemo(() => ({
    mode: effMode,
    theme: termTheme,
    url: curUrl,
    go: go ?? (() => undefined),
    rid,
    staging: effMode === "real",
    reportsReady: true,
    openPanel: (id: string) => {
      if (id === "candidates") setShowCandidates(true);
      else go?.({ view: "terminal", ws: "data", panel: id }, true);
    },
  }), [effMode, termTheme, curUrl, go, rid]);

  if (q.isLoading) return <Loading what="Loading system records" />;
  if (q.error || !q.data) {
    return (
      <BPage title="Data & system" sub="System records could not be read">
        <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
        <StagingSection theme={theme} mode={effMode} />
      </BPage>
    );
  }
  const { meta, data: d } = q.data;
  const c = d.counts;
  const candHref = toSearch({ ...curUrl, view: "terminal", ws: "data", panel: "candidates" });
  const lastRun = d.runs.find((r) => r.kind === "daily_report") ?? d.runs[0];
  const mem = d.memory_problems;
  const lastCollect = d.collector.runs[0];
  const calendar = d.calendar;
  return (
    <BPage title="Data & system" sub={meta.report ? `Report ${day(meta.report.as_of_session)} · system records read now` : "System records read now"}>
      <p className="ob-muted">
        What the recommendations rest on, what is missing, and whether the program itself is healthy.
        {meta.report ? <> Counts and reasons are for the daily report of <strong>{day(meta.report.as_of_session)}</strong>.</> : null}
      </p>
      <ContextLine meta={meta} />
      <div className="ob-grid">
        {/* what the report rests on */}
        <BCard tone="green" span="aq-span-8" tall={2} id="sys-data" title="Data behind the report">
          <BHead id="sys-data" title="Data behind the report" side={<span className="ob-legend"><i />{meta.report ? `Report ${day(meta.report.as_of_session)}` : "No report"}</span>} />
          {c ? <>
            <div className="ob-row ob-figrow"><span className="aq-fig-l">{share(c.fresh, c.in_report)}</span><span className="ob-muted">securities have a current price (the latest price is from the expected session)</span></div>
            <TickStrip share={c.in_report ? c.fresh / c.in_report : 0} ticks={48} tall={8} />
            <div className="aq-counts">
              {([["Old price", c.stale, "The latest stored price is older than expected."], ["No price", c.no_price, "No usable price is stored."],
                ["No recommendation", c.abstentions, "Required information is missing, so the system makes no call."]] as const).map(([k, v, help]) => (
                <div key={k} title={help}><span className="ob-big ob-big-s">{share(v, c.in_report)}</span><span className="ob-muted">{k}</span></div>
              ))}
            </div>
          </> : <div className="ob-na ob-na-left"><b>No report counts</b><span>Counts come from an issued daily report; none is open.</span></div>}
        </BCard>

        <BCard tone="graph" span="aq-span-4" tall={2} id="sys-glance" title="System health">
          <BHead id="sys-glance" title="System health" />
          <div className="ob-list ob-list-tight">
            <div className="ob-row ob-li"><i className="ob-tile">R</i><span className="ob-li-k">Last daily report run</span><span className="ob-li-v">{lastRun ? <RunPill status={lastRun.status} /> : UNAVAILABLE}</span></div>
            <div className="ob-row ob-li ob-rule"><i className="ob-tile">L</i><span className="ob-li-k">Records integrity</span><span className="ob-li-v">{d.ledger_chain_ok ? <Pill tone="good">Intact</Pill> : <Pill tone="bad">Broken</Pill>}</span></div>
            <div className="ob-row ob-li ob-rule"><i className="ob-tile">M</i><span className="ob-li-k">Research memory</span><span className="ob-li-v">{mem < 0 ? <Pill tone="warn">Could not be checked</Pill> : mem === 0 ? <Pill tone="good">No problems</Pill> : <Pill tone="bad">{mem} {mem === 1 ? "problem" : "problems"}</Pill>}</span></div>
            <div className="ob-row ob-li ob-rule"><i className="ob-tile">B</i><span className="ob-li-k">Latest backup</span><span className="ob-li-v">{d.latest_backup_age_days === null ? <Pill tone="warn">{d.backups.length ? "Date not readable" : "No backup found"}</Pill> : ageText(d.latest_backup_age_days)}</span></div>
          </div>
          {calendar ? (
            <p className="ob-muted">
              <strong>EGX calendar.</strong>{" "}
              {calendar.covered_from && calendar.covered_to
                ? `Coverage from ${day(calendar.covered_from)} to ${day(calendar.covered_to)}. `
                : "Coverage unavailable. "}
              {calendar.coverage_state === "RENEW_SOON" ? "Add the next year's coverage soon. " : null}
              {calendar.coverage_state === "OUTSIDE_COVERAGE" || calendar.coverage_state === "UNAVAILABLE"
                ? "Today's session status is unknown."
                : calendar.verification === "VERIFIED" ? "Verified exchange calendar."
                : "Planning only. Exchange sessions are unverified."}
            </p>
          ) : null}
          <a className="ob-wide-btn" href="#sys-health"><Icon name="server" size={16} /><span>Run history and backups</span><Icon name="arrow" size={14} /></a>
        </BCard>

        <BCard tone="glass" span="ob-kpi" tall={2} id="sys-k-block" title="Blocked securities">
          <BHead id="sys-k-block" cap title="Withheld recommendations" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{d.blockers.length}</span></div>
          <p className="ob-kpi-foot">{d.blockers.length === 1 ? "Reason" : "Reasons"} a recommendation was withheld in this report. <a href="#sys-blockers">See blockers</a></p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="sys-k-quar" title="Open quarantine">
          <BHead id="sys-k-quar" cap title="Open quarantine" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{d.quarantine_open}</span></div>
          <p className="ob-kpi-foot">Records held back because their identity, time or unit is ambiguous.</p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="sys-k-src" title="Data sources">
          <BHead id="sys-k-src" cap title="Data sources" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{d.sources.length}</span></div>
          <p className="ob-kpi-foot">Sources recorded for this home. <a href="#sys-sources">Sources</a></p>
        </BCard>
        <BCard tone="lime" span="ob-kpi" tall={2} id="sys-k-col" title="Collector">
          <BHead id="sys-k-col" cap title="Collector" side={<span className="ob-chip">{d.collector.configured ? "Configured" : "Not configured"}</span>} />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{lastCollect ? lastCollect.status_text : "No run"}</span></div>
          <p className="ob-kpi-foot">{lastCollect?.finished_at ? `Last run finished ${ts(lastCollect.finished_at)}` : "No collector run is recorded for this home."}</p>
        </BCard>
      </div>
      <SimplePageNav links={[
        ["sys-blockers", "Blockers"],
        ["sys-fresh", "Price freshness"],
        ["sys-sources", "Sources"],
        ["sys-collector", "Collector"],
        ["sys-health", "Health"],
        ["sys-engine", "Fee profiles"],
        ["sys-fee-estimate", "Fee estimate"],
        ["sys-run-pins", "Run settings"],
        ["sys-execution", "Execution scenarios"],
        ["sys-shorting", "Shorting (competition)"],
        ["sys-ai", "AI assistance"],
        ["sys-candidates", "Candidate histories"],
      ]} />

      <BlockersSection d={d} rid={rid} />
      <FreshnessSection />
      <SourcesSection d={d} />
      <QuarantineSection d={d} />
      <CollectorSection col={d.collector} />
      <HealthSection d={d} />
      <FeeProfilesSection />
      <FeeEstimateSection />
      <RunPinsSection />
      <ExecutionSettingsSection />
      <ShortingSettingsSection />
      <AiSection raw={d.ai} />

      <Section title="Candidate histories (research-only)" id="sys-candidates">
        <div className="card stack" style={{ gap: 8 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3 style={{ margin: 0 }}>Price-candidate v4 histories</h3>
            <Pill tone="info">Research-only · separate from expansion staging</Pill>
          </div>
          <p className="small" style={{ margin: 0 }}>
            Inspect price-candidate v4 series (lineage, raw check, overlap reconciliation and research masks) stored in the staging home.
            These are distinct from the expansion-package staged histories below and from the collector bridge.
          </p>
          <div className="row">
            <button type="button" className="btn primary" aria-pressed={showCandidates}
              onClick={() => setShowCandidates((x) => !x)}>
              {showCandidates ? "Hide Candidate histories" : "Open Candidate histories here"}
            </button>
            <a className="btn" href={candHref}
              onClick={(e) => { e.preventDefault(); go?.({ view: "terminal", ws: "data", panel: "candidates" }, true); }}>
              Open Candidate histories in Terminal
            </a>
          </div>
          {showCandidates ? (
            <TermCtx.Provider value={termCtx}>
              {/* rd-context supplies the terminal colour tokens this panel's rules read; outside the terminal they would
                  resolve to nothing and the focus ring and the decision cards' left rules would collapse. */}
              <div className="rd-context" data-theme={termTheme} style={{ marginTop: 8 }}>
                <CandidatesPanel />
              </div>
            </TermCtx.Provider>
          ) : null}
        </div>
      </Section>

      <StagingSection theme={theme} mode={effMode} />
    </BPage>
  );
}
