// Price-candidate histories (the frozen v4 package, research only), shown as a data-readiness view: what the data is,
// what it may be used for now, what blocks the other uses, what evidence would clear each blocker, and where it came from.
// Lineage, the application's own raw check, cross-source reconciliation, return masks and the per-use decisions stay
// available, as the technical detail behind an expandable provenance block. A history is drawn as reported closes only (no
// open, high, low or candles). Returns come only from the server's isolated diagnostic and are withheld, with their
// reasons, when masked or refused. The three actions run the owner's CLI steps on the separate review home, each behind a
// confirm step. There is no control for any other use: nothing here feeds a report, a recommendation, a portfolio value,
// an order or a backtest, and no status is inferred from prices being present.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import type { z } from "zod";
import { api, ApiError } from "../../api";
import { DatedLine } from "../../charts";
import { day } from "../../lib";
import type * as S from "../../schemas";
import { useSelect, useTerm } from "../context";
import { Chip, type Col, DTable, MetaChip, Pane, TEmpty, TError, TLoading } from "../kit";
import {
  FILTERS, blockersFor, closeOnlyStatus, fieldState, filterHistories, ohlcLabel, recommendationStatus, type FilterId,
  type History,
} from "../readiness";
import { BlockingChip, ProvenanceDetails, ReadinessAnswers, ReadinessCards, ReadinessOverview, StatusTag, useNarrow } from "./readiness";
import "../readiness.css";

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

function OutcomeNote({ r }: { r: Outcome }) {
  if (!r) return null;
  return (
    <div className={`note ${r.ok ? "good" : "bad"}`} role={r.ok ? "status" : "alert"} style={{ marginTop: 6 }}>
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
      <details>
        <summary>Close-to-close return windows ({r.returns.length}, {r.masked} withheld)</summary>
        <div className="inner">
          <DTable label="Close-to-close returns" cols={cols} rows={[...r.returns].reverse()} rowKey={(x) => x.end} maxHeight={220} />
        </div>
      </details>
    </>
  );
}

function Detail({ id, clar, pkg, onBack, pick }: {
  id: string; clar: Clarification[]; pkg: { version: string; manifest: string }; onBack: () => void;
  /** the parent's pick counter: each selection is one token, so re-picking the same history counts again */
  pick: number;
}) {
  const { theme } = useTerm();
  const select = useSelect();
  const q = useQuery({ queryKey: ["candidate", id], queryFn: () => api.candidate(id), retry: false });
  const pts = useMemo(() => (q.data?.data.points ?? []).map((p) => ({ date: p.session, value: p.close })), [q.data]);
  // The heading is brought to the top of the view once per pick, and only when this history's answers are on screen:
  // scrolling from the parent ran while the detail still held the previous content (or a loading note), which landed the
  // reader near the bottom of a detail they had not yet seen. No focus is moved, and a later re-render with the same
  // pick — typing in Find, changing the filter, a resize — does nothing.
  const heading = useRef<HTMLHeadingElement>(null);
  const scrolledFor = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (q.isLoading || q.error || !q.data) return;
    if (scrolledFor.current === pick) return;
    scrolledFor.current = pick;
    heading.current?.scrollIntoView?.({ block: "start" });
  }, [pick, q.isLoading, q.error, q.data]);
  if (q.isLoading) return <TLoading what="Loading the history" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const h = d.history;
  const useCols: Col<(typeof d.uses)[number]>[] = [
    { key: "u", label: "Use", render: (u) => words(u.use) },
    { key: "p", label: "Package", render: (u) => u.package_decision },
    { key: "a", label: "This application", render: (u) => (u.application_decision ? words(u.application_decision) : "Not recorded") },
    { key: "r", label: "Reasons", cls: "wrap", render: (u) => u.reasons.join("; ") },
  ];
  return (
    <div className="stack" style={{ gap: 8 }} role="region" aria-label={`${h.symbol} data readiness`}>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", justifyContent: "space-between" }}>
        <h4 ref={heading} style={{ margin: 0 }}>{h.symbol} <span className="dim">· ISIN {h.isin ?? "not recorded"}</span></h4>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
          <button type="button" className="btn rd-back" onClick={onBack}>Back to the list</button>
          {h.current ? (
            <button type="button" className="btn" onClick={() => select("STAGING_DESCRIPTIVE", h.series_id)}>
              Open in linked chart &amp; company
            </button>
          ) : null}
          <Chip kind="warn">RESEARCH_ONLY</Chip>
          <Chip kind={h.current ? "stage" : "plain"}>{h.current ? "Current copy" : "Superseded copy"}</Chip>
          <BlockingChip h={h} />
        </div>
      </div>
      <ReadinessAnswers h={h} />

      <h4>Reported closes</h4>
      <p className="small"><strong>{d.chart_label}</strong></p>
      <div style={{ height: 240 }}>
        <DatedLine points={pts} theme={theme} label={d.chart_label} valueLabel={`Reported close (${h.currency ?? "currency unknown"})`}
          height="100%" table={false} />
      </div>
      <h4>Volume</h4>
      <p className="dim small">{h.null_volume} sessions with no reported volume (missing), {h.zero_volume} with zero shares. Missing is not zero.</p>
      <details>
        <summary>Volume by session ({d.volume.length} stored)</summary>
        <div className="inner"><Volume rows={d.volume} /></div>
      </details>
      <h4>Returns</h4>
      <Returns d={d} />

      <details>
        <summary>Every use, as recorded (the package's file next to this application's decision)</summary>
        <div className="inner">
          <DTable label="Decision by use" cols={useCols} rows={d.uses} rowKey={(u) => u.use} />
          <p className="foot">The package's own permission file is not an admission. Recommendations, portfolio values, orders
            and backtests are not available from these histories.</p>
        </div>
      </details>

      <ProvenanceDetails h={h} clarifications={clar} packageVersion={pkg.version} manifestSha256={pkg.manifest} />
    </div>
  );
}

export function CandidatesPanel() {
  const { staging } = useTerm();
  const narrow = useNarrow();
  const [sel, setSel] = useState<string | undefined>();
  const [text, setText] = useState("");
  const [filter, setFilter] = useState<FilterId>("all");
  const listTop = useRef<HTMLDivElement>(null);
  const [picks, setPicks] = useState(0);
  const q = useQuery({ queryKey: ["candidates"], queryFn: api.candidates, enabled: staging, retry: false });
  // A pick is one token handed to the detail, which scrolls its own heading once it has the answers on screen. Nothing
  // else runs on a pick: the list query is cached, so the detail reuses it and no request or write is triggered here.
  const pick = (id: string) => { setSel(id); setPicks((n) => n + 1); };
  const backToList = () => {
    const el = listTop.current;
    if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "start" });
  };
  if (!staging) {
    return <TEmpty title="Not shown in demo mode: candidate histories">They are real research-only data from a separate
      review home. Start the real interface with --staging-home to see them.</TEmpty>;
  }
  if (q.isLoading) return <TLoading what="Loading data readiness" />;
  if (notFound(q.error)) return <TEmpty title="No staged data configured">{q.error instanceof Error ? q.error.message : ""}</TEmpty>;
  if (q.error || !q.data) return <TError error={q.error} />;
  const d = q.data.data;
  const rows = filterHistories(d.histories, text, filter);
  const cols: Col<History>[] = [
    { key: "s", label: "Security", cls: "tk", render: (h) => (
      <><strong>{h.symbol}</strong>{" "}
        <Chip kind={h.current ? "stage" : "plain"}>{h.current ? "Current" : "Superseded"}</Chip>
        <span className="rd-code" style={{ display: "block" }}>{h.isin ?? "ISIN not recorded"}</span></>
    ) },
    { key: "v", label: "Covered", render: (h) => <>{day(h.first_session)} – {day(h.last_session)}</> },
    { key: "n", label: "Sessions", num: true, render: (h) => h.rows },
    { key: "f", label: "Fields", render: (h) => (
      <>{h.fields.length ? h.fields.join(", ") : "None recorded"}
        <span className="rd-code" style={{ display: "block" }}>{ohlcLabel(fieldState(h))}</span></>
    ) },
    { key: "b", label: "Basis", render: (h) => <Chip kind="warn">{h.price_basis || "not recorded"}</Chip> },
    { key: "r", label: "Close-only research", render: (h) => {
      const s = closeOnlyStatus(h);
      const n = blockersFor(h, "research_close_only").length;
      return (<><StatusTag s={s} />{n ? <span className="rd-code" style={{ display: "block" }}>{n} {n === 1 ? "blocker" : "blockers"}</span> : null}</>);
    } },
    { key: "a", label: "Recommendation", render: (h) => {
      const s = recommendationStatus(h);
      const n = blockersFor(h, "recommendation").length;
      return (<><StatusTag s={s} />{n ? <span className="rd-code" style={{ display: "block" }}>{n} {n === 1 ? "blocker" : "blockers"}</span> : null}</>);
    } },
  ];
  const pkg = { version: d.package_version, manifest: d.manifest_sha256 };
  return (
    <Pane label="Data readiness of the staged candidate histories"
      ctx={<><MetaChip meta={q.data.meta} /><Chip kind="warn">RESEARCH_ONLY</Chip><Chip kind="warn">Price basis UNKNOWN</Chip>
        <span>{d.package_version}</span></>}>
      {d.imported ? (
        <>
          <ReadinessOverview histories={d.histories} />
          <div className="t-filter rd-filter" ref={listTop}>
            <label className="rd-lbl" htmlFor="rd-find">Find</label>
            <input id="rd-find" type="search" value={text} onChange={(e) => setText(e.target.value)}
              placeholder="symbol, ISIN or capture id" autoComplete="off" />
            <label className="rd-lbl" htmlFor="rd-show">Show</label>
            <select id="rd-show" value={filter} onChange={(e) => setFilter(e.target.value as FilterId)}>
              {FILTERS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
            </select>
          </div>
          {narrow ? (
            <ReadinessCards rows={rows} selected={sel} onPick={pick}
              empty={d.histories.length ? "No history matches this search and filter." : "No histories are staged."} />
          ) : (
            <DTable label="Data readiness by security" cols={cols} rows={rows} rowKey={(h) => h.series_id} selected={sel}
              onRow={(h) => pick(h.series_id)}
              empty={d.histories.length ? "No history matches this search and filter." : "No histories are staged."} />
          )}
          {rows.length !== d.histories.length ? (
            <p className="rd-none">{rows.length} of {d.histories.length} histories shown.</p>
          ) : null}
          <Actions />
          <div>
            {sel ? <Detail id={sel} clar={d.provenance_clarifications} pkg={pkg} onBack={backToList} pick={picks} />
              : <p className="dim">Select a security to see what its data supports, what blocks the rest, and where the
                information came from.</p>}
          </div>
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
