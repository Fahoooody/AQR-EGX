// Price-candidate histories (the frozen v4 package, research only): lineage, the application's own raw check,
// cross-source reconciliation, return masks and the per-use decisions. A history is drawn as reported closes only
// (no open, high, low or candles). Returns come only from the server's isolated diagnostic and are withheld, with their
// reasons, when masked or refused. The three actions run the owner's CLI steps on the separate review home, each behind a
// confirm step. There is no control for any other use: nothing here feeds a report, a recommendation, a portfolio value,
// an order or a backtest.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import type { z } from "zod";
import { api, ApiError } from "../../api";
import { DatedLine } from "../../charts";
import { day, stamp, UNAVAILABLE } from "../../lib";
import type * as S from "../../schemas";
import { Icon } from "../../ui";
import { useTerm } from "../context";
import { Chip, type Col, DTable, MetaChip, Pane, TEmpty, TError, TLoading } from "../kit";

type History = z.infer<typeof S.CandidateHistory>;
type Clarification = z.infer<typeof S.CandidateList>["provenance_clarifications"][number];
type Action = S.CandidateActionBody["action"];
type Outcome = { ok: boolean; message: string; effect: string } | null;

const ACTIONS: { action: Action; label: string; confirm: string; what: string }[] = [
  { action: "import", label: "Import candidate histories", confirm: "Confirm import",
    what: "Verify the frozen v4 package against its pinned digest and stage its two histories in the review home." },
  { action: "verify-raw", label: "Verify raw evidence", confirm: "Confirm raw check",
    what: "Re-hash and re-parse each history's raw payload from the read-only collector copy." },
  { action: "reconcile", label: "Reconcile sources", confirm: "Confirm reconcile",
    what: "Compare each history with the other staged copies of the same ISIN." },
];

const TOKEN = "RESEARCH_ONLY";

function notFound(e: unknown): boolean {
  return !!e && typeof e === "object" && "status" in e && (e as { status: number }).status === 404;
}

function words(s: string): string {
  return s.replace(/_/g, " ");
}

function rawStatus(h: History): string {
  if (h.raw_verified_by_application) return "Verified by this application";
  return h.raw_verification ? words(h.raw_verification.status) : "Not checked";
}

function reconSummary(h: History): string {
  if (!h.reconciliation.length) return "None";
  const n: Record<string, number> = {};
  for (const r of h.reconciliation) n[r.status] = (n[r.status] ?? 0) + 1;
  return Object.entries(n).map(([k, v]) => `${k} x${v}`).join(", ");
}

const blocking = (h: History) => h.issues.filter((i) => i.severity === "BLOCKING").length;

function OutcomeNote({ r }: { r: Outcome }) {
  if (!r) return null;
  return (
    <div className={`note ${r.ok ? "good" : "bad"}`} role={r.ok ? "status" : "alert"} style={{ marginTop: 6 }}>
      <Icon name={r.ok ? "check" : "block"} size={14} />
      <div>
        <div>{r.message}</div>
        {r.effect ? <div className="dim">{r.effect}</div> : null}
      </div>
    </div>
  );
}

/** Three buttons, each asking for a confirmation before anything is sent. `only` limits the buttons offered. */
function Actions({ only }: { only?: Action[] }) {
  const qc = useQueryClient();
  const [pending, setPending] = useState<Action | null>(null);
  const [result, setResult] = useState<Outcome>(null);
  const m = useMutation({
    mutationFn: (a: Action) => api.candidateAction({ action: a, confirm: TOKEN }),
    onSuccess: (r) => setResult(r.data),
    onError: (e) => setResult({ ok: false, effect: "", message: e instanceof ApiError || e instanceof Error ? e.message : String(e) }),
    onSettled: () => {
      setPending(null);
      void qc.invalidateQueries({ queryKey: ["candidates"] });
      void qc.invalidateQueries({ queryKey: ["candidate"] });
    },
  });
  const shown = ACTIONS.filter((a) => !only || only.includes(a.action));
  const asking = shown.find((a) => a.action === pending);
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {shown.map((a) => (
          <button key={a.action} type="button" className="btn" disabled={m.isPending}
            onClick={() => { setResult(null); setPending(a.action); }}>{a.label}</button>
        ))}
      </div>
      {asking ? (
        <div className="note" role="group" aria-label={`Confirm: ${asking.label}`}>
          <div>
            <div>{asking.what}</div>
            <div className="dim">Writes only to the separate review home ({TOKEN}). Nothing is sent until you confirm.</div>
            <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
              <button type="button" className="btn primary" disabled={m.isPending} onClick={() => m.mutate(asking.action)}>
                {m.isPending ? "Working…" : asking.confirm}</button>
              <button type="button" className="btn" disabled={m.isPending} onClick={() => setPending(null)}>Cancel</button>
            </div>
          </div>
        </div>
      ) : null}
      <OutcomeNote r={result} />
    </div>
  );
}

function Volume({ rows }: { rows: z.infer<typeof S.CandidateDetail>["volume"] }) {
  type V = (typeof rows)[number];
  const cols: Col<V>[] = [
    { key: "d", label: "Session", render: (v) => day(v.session) },
    { key: "v", label: "Volume (shares)", num: true,
      render: (v) => (v.volume === null ? <span title="No volume was reported for this session; it is not zero">missing</span> : String(v.volume)) },
  ];
  return <DTable label="Reported volume" cols={cols} rows={[...rows].reverse()} rowKey={(v) => v.session} maxHeight={200} />;
}

function Returns({ d }: { d: z.infer<typeof S.CandidateDetail> }) {
  if (d.returns_refused) {
    return <p role="alert"><strong>Returns withheld.</strong> {d.returns_refused}</p>;
  }
  const r = d.returns;
  if (!r) return <p className="dim">No returns are available.</p>;
  type R = (typeof r.returns)[number];
  const cols: Col<R>[] = [
    { key: "a", label: "From", render: (x) => day(x.anchor) },
    { key: "e", label: "To", render: (x) => day(x.end) },
    { key: "g", label: "Sessions skipped between", num: true, render: (x) => x.gap_sessions },
    { key: "r", label: "Return", num: true,
      render: (x) => (x.return === null ? <span>withheld</span> : `${(Number(x.return) * 100).toFixed(2)}%`) },
    { key: "w", label: "Withheld because", render: (x) => (x.masked ? x.mask_reasons.map(words).join(", ") || "masked" : "") },
  ];
  return (
    <>
      <p className="dim small">
        <Chip kind="warn">ISOLATED_DIAGNOSTIC</Chip> {r.label}. {r.masked} of {r.returns.length} returns withheld. {r.mask_policy}.
      </p>
      <DTable label="Close-to-close returns" cols={cols} rows={[...r.returns].reverse()} rowKey={(x) => x.end} maxHeight={220} />
    </>
  );
}

function Detail({ id, clar }: { id: string; clar: Clarification[] }) {
  const { theme } = useTerm();
  const q = useQuery({ queryKey: ["candidate", id], queryFn: () => api.candidate(id), retry: false });
  const pts = useMemo(() => (q.data?.data.points ?? []).map((p) => ({ date: p.session, value: p.close })), [q.data]);
  if (q.isLoading) return <TLoading what="Loading the history" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const h = d.history;
  const useCols: Col<(typeof d.uses)[number]>[] = [
    { key: "u", label: "Use", render: (u) => words(u.use) },
    { key: "p", label: "Package", render: (u) => u.package_decision },
    { key: "a", label: "This application", render: (u) => (u.application_decision ? words(u.application_decision) : UNAVAILABLE) },
    { key: "r", label: "Reasons", cls: "wrap", render: (u) => u.reasons.join("; ") },
  ];
  const lineage: Col<History["reconciliation"][number]>[] = [
    { key: "p", label: "Other copy", cls: "dim", render: (r) => r.peer_series_id },
    { key: "s", label: "Result", render: (r) => r.status },
    { key: "o", label: "Shared sessions", num: true, render: (r) => r.overlap },
    { key: "e", label: "Equal", num: true, render: (r) => r.equal },
    { key: "d", label: "Differences", num: true, render: (r) => r.differences },
    { key: "l", label: "Lineage", cls: "wrap", render: (r) => r.lineage },
  ];
  return (
    <div className="stack" style={{ gap: 8 }} role="region" aria-label={`${h.symbol} candidate history`}>
      <h4>{h.symbol} <Chip kind="warn">RESEARCH_ONLY</Chip> <Chip kind="warn">Price basis {h.price_basis}</Chip></h4>
      <p><strong>{d.chart_label}</strong></p>
      <div style={{ height: 240 }}>
        <DatedLine points={pts} theme={theme} label={d.chart_label} valueLabel={`Reported close (${h.currency ?? "currency unknown"})`}
          height="100%" table={false} />
      </div>
      <h4>Volume</h4>
      <p className="dim small">{h.null_volume} sessions with no reported volume (missing), {h.zero_volume} with zero shares. Missing is not zero.</p>
      <Volume rows={d.volume} />
      <h4>Returns</h4>
      <Returns d={d} />
      <h4>Uses</h4>
      <DTable label="Decision by use" cols={useCols} rows={d.uses} rowKey={(u) => u.use} />
      <p className="foot">Recommendations, portfolio values, orders and backtests are not available from these histories. The
        package's permission is not an admission.</p>
      <h4>Lineage</h4>
      <DTable label="Cross-source reconciliation" cols={lineage} rows={h.reconciliation} rowKey={(r) => r.peer_series_id}
        empty="No cross-source reconciliation is recorded yet." />
      <h4>Verification</h4>
      <dl className="kv-t">
        <dt>Raw check</dt><dd>{rawStatus(h)}</dd>
        <dt>Evidence</dt><dd>{h.raw_verification?.evidence ?? "None materialised"}</dd>
        <dt>Verification id</dt><dd className="dim">{h.raw_verification?.verification_id ?? UNAVAILABLE}</dd>
        <dt>Capture</dt><dd className="dim">{h.capture_id ?? UNAVAILABLE}</dd>
        <dt>Known at</dt><dd>{h.known_at ? stamp(h.known_at) : UNAVAILABLE} (capture time, not each session date)</dd>
        {h.derived_from ? <><dt>Verified copy of</dt><dd className="dim">{h.derived_from}</dd></> : null}
        <dt>Return masks required</dt><dd>{h.required_return_masks.length ? h.required_return_masks.map(day).join(", ") : "None"}</dd>
      </dl>
      {h.issues.length ? (
        <>
          <h4>Open issues</h4>
          <ul className="points">{h.issues.map((i, n) => <li key={n}>{i.severity}: {i.kind} - {i.detail}</li>)}</ul>
        </>
      ) : null}
      <h4>Provenance</h4>
      {clar.length ? (
        <ul className="points">{clar.map((c, n) => <li key={n}>{c.statement}</li>)}</ul>
      ) : <p className="dim">No provenance clarification is recorded for this package.</p>}
    </div>
  );
}

export function CandidatesPanel() {
  const { staging } = useTerm();
  const [sel, setSel] = useState<string | undefined>();
  const q = useQuery({ queryKey: ["candidates"], queryFn: api.candidates, enabled: staging, retry: false });
  if (!staging) {
    return <TEmpty title="Not shown in demo mode: candidate histories">They are real research-only data from a separate
      review home. Start the real interface with --staging-home to see them.</TEmpty>;
  }
  if (q.isLoading) return <TLoading what="Loading candidate histories" />;
  if (notFound(q.error)) return <TEmpty title="No staged data configured">{q.error instanceof Error ? q.error.message : ""}</TEmpty>;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const cols: Col<History>[] = [
    { key: "s", label: "Symbol", cls: "tk", render: (h) => h.symbol },
    { key: "i", label: "ISIN", cls: "dim", render: (h) => h.isin ?? UNAVAILABLE },
    { key: "c", label: "Copy", render: (h) => <Chip kind={h.current ? "stage" : "plain"}>{h.current ? "Current" : "Superseded"}</Chip> },
    { key: "p", label: "Sessions", render: (h) => `${day(h.first_session)} to ${day(h.last_session)}` },
    { key: "r", label: "Rows", num: true, render: (h) => h.rows },
    { key: "f", label: "Fields", render: (h) => h.fields.join(", ") },
    { key: "v", label: "Raw check", render: (h) => rawStatus(h) },
    { key: "x", label: "Reconciliation", render: (h) => reconSummary(h) },
    { key: "u", label: "Close-only research", render: (h) => {
      const v = h.application_use.research_close_only;
      return v ? <Chip kind={v === "NOT_SUITABLE" ? "bad" : "stage"}>{words(v)}</Chip> : UNAVAILABLE;
    } },
    { key: "b", label: "Blocking issues", num: true, render: (h) => blocking(h) },
  ];
  return (
    <Pane label="Candidate histories" ctx={<><MetaChip meta={q.data.meta} /><Chip kind="warn">RESEARCH_ONLY</Chip>
      <Chip kind="warn">Price basis UNKNOWN</Chip><span>{d.package_version}</span></>}>
      {d.imported ? (
        <>
          <DTable label="Candidate histories" cols={cols} rows={d.histories} rowKey={(h) => h.series_id} selected={sel}
            onRow={(h) => setSel(h.series_id)} />
          <Actions />
          {sel ? <Detail id={sel} clar={d.provenance_clarifications} /> : <p className="dim">Select a history to see its closes, volume, masks, uses and lineage.</p>}
        </>
      ) : (
        <>
          <TEmpty title="No candidate histories are staged yet">
            Import runs the same steps as the owner's commands:
          </TEmpty>
          <ul className="points">{d.commands.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
          <Actions only={["import"]} />
        </>
      )}
      <p className="foot">{d.label}. Not point-in-time. Recommendations, portfolio values, orders and backtests are not
        available from these histories ({d.forbidden.length} uses are refused).</p>
    </Pane>
  );
}
