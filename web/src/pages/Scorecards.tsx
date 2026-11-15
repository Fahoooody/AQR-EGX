// Forward scorecards (scorecard/1, Research page): read-only inspection of frozen dated selections with
// point-in-time as-of evaluation, explicit fee-profile attribution, calendar verification status, and honest
// separation of software-verification (FIXTURE/DEMO) vs withheld vs prospective forward evidence.
import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { day, pct, stamp, UNAVAILABLE } from "../lib";
import type { TMeta, TScorecardEntryOut, TScorecardItemOut, TScorecardsOut } from "../schemas";
import { ContextLine, Empty, ErrorBox, Loading, Note, Pill, Section, Table, Tile, type Column } from "../ui";

type Tone = "good" | "warn" | "bad" | "neutral" | "info";
export type ScorecardsLoader = (params?: { scorecard_id?: string; as_of?: string }) => Promise<{ meta: TMeta; data: TScorecardsOut }>;

const EVIDENCE_BADGE: Record<string, { tone: Tone; label: string }> = {
  SOFTWARE_VERIFICATION_ONLY: { tone: "warn", label: "Software verification only (not forward evidence)" },
  FORWARD_PENDING: { tone: "info", label: "Forward outcome pending" },
  FORWARD_WITHHELD: { tone: "warn", label: "Forward evidence withheld" },
  FORWARD_PROSPECTIVE: { tone: "good", label: "Prospective forward evidence" },
};

const ENTRY_STATUS: Record<TScorecardEntryOut["status"], { tone: Tone; label: string }> = {
  MATURED: { tone: "good", label: "Matured" },
  PENDING: { tone: "info", label: "Pending" },
  ABSTAINED: { tone: "neutral", label: "Abstained" },
  UNAVAILABLE: { tone: "warn", label: "Unavailable" },
};

function evidenceBadge(code: string): { tone: Tone; label: string } {
  return EVIDENCE_BADGE[code] ?? { tone: "neutral", label: code };
}

function entryStatusCell(e: TScorecardEntryOut) {
  const b = ENTRY_STATUS[e.status];
  const why = e.status === "ABSTAINED" ? (e.abstain_reason || e.reason) : e.reason;
  return (
    <div className="stack" style={{ gap: 2 }}>
      <Pill tone={b.tone}>{b.label}</Pill>
      {why ? <span className="tiny">{why}</span> : null}
    </div>
  );
}

const ENTRY_COLUMNS: Column<TScorecardEntryOut>[] = [
  { key: "security_id", label: "Security", render: (e) => <code>{e.security_id}</code> },
  { key: "direction", label: "Direction", render: (e) => <Pill tone={e.direction === "LONG" ? "info" : "neutral"}>{e.direction}</Pill> },
  { key: "status", label: "Outcome", render: entryStatusCell },
  { key: "gross_return", label: "Gross return", num: true, render: (e) => (e.status === "MATURED" ? pct(e.gross_return) : UNAVAILABLE), hidePhone: true },
  { key: "net_return", label: "Net return", num: true, render: (e) => (e.status === "MATURED" ? pct(e.net_return) : UNAVAILABLE) },
  {
    key: "forward",
    label: "Forward check",
    render: (e) => (e.forward_status ? <span className="small">{e.forward_status}{e.bars_verified ? " · verified bars" : ""}</span> : UNAVAILABLE),
    hidePhone: true,
  },
];

function ScorecardCard({ sc }: { sc: TScorecardItemOut }) {
  const ev = evidenceBadge(sc.evidence_class);
  const costProfile = sc.cost.profile_id
    ? `${sc.cost.profile_id}${sc.cost.profile_version ? ` (${sc.cost.profile_version})` : ""}`
    : "Custom scenario";
  return (
    <article className="card stack" style={{ gap: 10 }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <h3 style={{ margin: 0 }}><code>{sc.selection_id}</code></h3>
        <Pill tone={ev.tone}>{ev.label}</Pill>
      </div>

      <p className="small" style={{ margin: 0 }}>
        Scorecard <code>{sc.scorecard_id}</code> (revision {sc.revision}) · Origin <code>{sc.origin}</code> · Model <code>{sc.model_id}</code> ·
        Baseline <code>{sc.baseline_model_id}</code>
      </p>
      <p className="small" style={{ margin: 0 }}>
        Anchor {day(sc.anchor_session)} → Entry {day(sc.entry_session)} → Exit {day(sc.exit_session)} ({sc.horizon_sessions} sessions, matures{" "}
        {stamp(sc.matures_at)}) · Issued {stamp(sc.issued_at)}
      </p>
      <p className="small" style={{ margin: 0 }}>
        <strong>Cost assumption:</strong> {String(sc.cost.round_trip_bps ?? UNAVAILABLE)} bps round-trip · Profile <code>{costProfile}</code> — {sc.cost.basis}
      </p>

      {sc.superseded_by ? (
        <Note tone="warn">Superseded by <code>{sc.superseded_by}</code> as of the queried replay time.</Note>
      ) : null}
      {sc.correction_reason ? (
        <p className="tiny" style={{ margin: 0 }}>
          Supersedes <code>{sc.supersedes ?? UNAVAILABLE}</code>: {sc.correction_reason}
        </p>
      ) : null}

      <div className="tiles">
        <Tile label="Mean net return (matured)" value={pct(sc.mean_net_return)} help="Abstentions and pending/unavailable entries are excluded, never scored as 0%." />
        <Tile label="Baseline mean net return" value={pct(sc.baseline_mean_net_return)} help="Evaluated over the same matured slots when complete." />
        <Tile
          label="Slot status counts"
          value={`${sc.counts.MATURED ?? 0} matured · ${sc.counts.PENDING ?? 0} pending · ${sc.counts.ABSTAINED ?? 0} abstained · ${sc.counts.UNAVAILABLE ?? 0} unavailable`}
        />
      </div>

      {sc.evidence_reasons.length ? (
        <ul className="points">
          {sc.evidence_reasons.map((r, i) => <li key={i}>{r}</li>)}
        </ul>
      ) : null}

      <Table
        columns={ENTRY_COLUMNS}
        rows={sc.entries}
        rowKey={(e) => `${sc.selection_id}:${e.security_id}`}
        caption={`Frozen selection entries for ${sc.selection_id}`}
        empty="No selection entries recorded."
      />

      <p className="tiny" style={{ margin: 0 }}>{sc.historical_evaluation}</p>
      {sc.limitations.length ? (
        <ul className="points">
          {sc.limitations.map((l, i) => <li key={i} className="tiny">{l}</li>)}
        </ul>
      ) : null}
    </article>
  );
}

export function ScorecardsSection({ load = api.scorecards }: { load?: ScorecardsLoader }) {
  const [idInput, setIdInput] = useState("");
  const [asOfInput, setAsOfInput] = useState("");
  const [filters, setFilters] = useState<{ scorecard_id?: string; as_of?: string }>({});

  const q = useQuery({
    queryKey: ["research-scorecards", filters],
    queryFn: () => load(filters),
    retry: false,
  });

  const onApply = (e: FormEvent) => {
    e.preventDefault();
    const next: { scorecard_id?: string; as_of?: string } = {};
    if (idInput.trim()) next.scorecard_id = idInput.trim();
    if (asOfInput.trim()) next.as_of = asOfInput.trim();
    setFilters(next);
  };

  const onReset = () => {
    setIdInput("");
    setAsOfInput("");
    setFilters({});
  };

  return (
    <Section title="Forward scorecards" id="rs-scorecards">
      <form className="row" style={{ alignItems: "flex-end", flexWrap: "wrap", gap: 8 }} onSubmit={onApply}>
        <label className="field">
          Scorecard filter (optional)
          <input id="sc-filter-id" type="text" value={idInput} onChange={(e) => setIdInput(e.target.value)} placeholder="e.g. sc_main" />
        </label>
        <label className="field">
          As-of replay time (ISO timestamp or YYYY-MM-DD, optional)
          <input id="sc-filter-asof" type="text" value={asOfInput} onChange={(e) => setAsOfInput(e.target.value)} placeholder="e.g. 2026-11-12T18:00:00+02:00" />
        </label>
        <button type="submit" className="btn primary">Apply replay filter</button>
        <button type="button" className="btn" onClick={onReset}>Reset</button>
      </form>

      {q.isLoading ? <Loading what="Loading forward scorecards" /> : q.error || !q.data ? (
        <ErrorBox error={q.error} />
      ) : (
        <div className="stack" style={{ gap: 10 }}>
          <ContextLine meta={q.data.meta} />
          <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
            <Pill tone={q.data.data.calendar_verification === "VERIFIED" ? "good" : "warn"}>
              EGX calendar: {q.data.data.calendar_verification}
            </Pill>
            <span className="small">As-of evaluation time: {stamp(q.data.data.as_of)}</span>
          </div>
          {q.data.data.excluded_other_origin > 0 ? (
            <Note tone="neutral">
              {q.data.data.excluded_other_origin} selection(s) from other origin(s) excluded in this mode.
            </Note>
          ) : null}
          {q.data.data.notes.length ? (
            <Note tone="info">
              {q.data.data.notes.join(" ")}
            </Note>
          ) : null}
          {!q.data.data.scorecards.length ? (
            <Empty title="No forward scorecards recorded yet" icon="flask">
              Frozen selections evaluated through <code>scorecard/1</code> will appear here with as-of replay and fee-profile provenance.
            </Empty>
          ) : (
            q.data.data.scorecards.map((sc) => <ScorecardCard key={sc.selection_id} sc={sc} />)
          )}
        </div>
      )}
    </Section>
  );
}
