// Source-verified financial figures (T-092, Research page): confirmed disclosure figures, proposal provenance,
// append-only verification ledger, strict origin separation, and independent second-check submission.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, api } from "../api";
import { day, stamp } from "../lib";
import type {
  NumericFactVerifyBody,
  TActionResult,
  TConfirmedNumericFactOut,
  TMeta,
  TNumericDecisionEventOut,
  TNumericFactProposalOut,
  TNumericFactsOut,
} from "../schemas";
import { ContextLine, Empty, ErrorBox, Loading, Note, Pill, Section, Table, Tile, type Column } from "../ui";

type Tone = "good" | "warn" | "bad" | "neutral" | "info";
export type NumericFactsLoader = (params?: { security_id?: string; as_of?: string }) => Promise<{ meta: TMeta; data: TNumericFactsOut }>;
export type NumericFactVerifier = (body: NumericFactVerifyBody) => Promise<{ meta: TMeta; data: TActionResult }>;

const STATUS_BADGE: Record<TNumericFactProposalOut["status"], { tone: Tone; label: string }> = {
  CONFIRMED: { tone: "good", label: "Confirmed" },
  CANDIDATE: { tone: "warn", label: "Pending second check" },
  REJECTED: { tone: "bad", label: "Rejected / quarantined" },
};

const fmtSig6 = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 6 });
function fmtSignedVal(v: unknown): string {
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? fmtSig6.format(n) : String(v ?? "—");
}

const CONFIRMED_COLS: Column<TConfirmedNumericFactOut>[] = [
  { key: "security_id", label: "Security", render: (r) => <code>{r.security_id}</code> },
  {
    key: "metric",
    label: "Metric & period",
    render: (r) => (
      <div className="stack" style={{ gap: 2 }}>
        <span><strong>{r.metric_name}</strong> · {r.fiscal_period_label}</span>
        <span className="tiny"><code>{r.fact_id}</code> · rev {r.revision_number} · {r.reporting_basis}</span>
      </div>
    ),
  },
  {
    key: "value",
    label: "Verified value",
    num: true,
    render: (r) => (
      <div className="stack" style={{ gap: 2 }}>
        <span>{r.raw_cell_text} {r.currency}</span>
        <span className="tiny">×{r.unit_multiplier.toLocaleString("en-US")} (signed {fmtSignedVal(r.signed_value)})</span>
      </div>
    ),
  },
  {
    key: "anchor",
    label: "Source provenance",
    hidePhone: true,
    render: (r) => (
      <div className="stack" style={{ gap: 2 }}>
        <span className="small"><code>{r.document_id}</code> p.{r.page_number} ({r.table_or_section_id})</span>
        <span className="tiny">sha256: <code>{r.evidence_sha256.slice(0, 12)}</code> · checker {r.second_checker_id ?? "n/a"}</span>
      </div>
    ),
  },
  { key: "observed", label: "Observed (PIT)", hidePhone: true, render: (r) => stamp(r.observed_ts) },
];

const PROPOSAL_COLS: Column<TNumericFactProposalOut>[] = [
  { key: "fact_id", label: "Proposal", render: (r) => <code>{r.fact_id}</code> },
  { key: "security_id", label: "Security", render: (r) => <code>{r.security_id}</code> },
  {
    key: "status",
    label: "Gate status",
    render: (r) => {
      const b = STATUS_BADGE[r.status];
      return (
        <div className="stack" style={{ gap: 2 }}>
          <Pill tone={b.tone}>{b.label}</Pill>
          {r.reasons.length ? <span className="tiny">{r.reasons.join(", ")}</span> : null}
        </div>
      );
    },
  },
  {
    key: "raw",
    label: "Cell & scale",
    hidePhone: true,
    render: (r) => `${r.raw_cell_text} (${r.currency} ×${r.unit_multiplier.toLocaleString("en-US")})`,
  },
  { key: "method", label: "Method", hidePhone: true, render: (r) => <code>{r.extraction_method}</code> },
];

const EVENT_COLS: Column<TNumericDecisionEventOut>[] = [
  { key: "recorded_at", label: "Recorded", render: (e) => stamp(e.recorded_at) },
  { key: "fact_id", label: "Fact", render: (e) => <code>{e.fact_id}</code> },
  { key: "status", label: "Decision", render: (e) => <Pill tone={STATUS_BADGE[e.status].tone}>{e.status}</Pill> },
  { key: "checker", label: "Checker", hidePhone: true, render: (e) => e.checker_id ?? "—" },
  { key: "reasons", label: "Reasons", hidePhone: true, render: (e) => (e.reasons.length ? e.reasons.join(", ") : "All gate checks passed") },
];

function VerifyCandidateForm({
  candidates,
  verify,
  onConfirmed,
  onOutcome,
}: {
  candidates: TNumericFactProposalOut[];
  verify: NumericFactVerifier;
  onConfirmed: () => void;
  onOutcome: (res: TActionResult | null) => void;
}) {
  const [selectedId, setSelectedId] = useState(candidates[0]?.fact_id ?? "");
  const active = candidates.find((c) => c.fact_id === selectedId) ?? candidates[0];

  const [checkerId, setCheckerId] = useState("");
  const [verifiedValue, setVerifiedValue] = useState(active ? String(active.raw_numeric_value) : "");
  const [currency, setCurrency] = useState(active?.currency ?? "EGP");
  const [unitMult, setUnitMult] = useState(active ? String(active.unit_multiplier) : "1000000");
  const [sign, setSign] = useState<-1 | 0 | 1>(active?.sign ?? 1);
  const [periodEnd, setPeriodEnd] = useState(active?.period_end ?? "");
  const [basis, setBasis] = useState<"CONSOLIDATED" | "STANDALONE">(active?.reporting_basis ?? "CONSOLIDATED");
  const [confirmed, setConfirmed] = useState(false);
  const [invalidFields, setInvalidFields] = useState<{ value?: boolean; unit?: boolean }>({});
  const valueRef = useRef<HTMLInputElement>(null);
  const unitRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!active) return;
    setSelectedId(active.fact_id);
    setVerifiedValue(String(active.raw_numeric_value));
    setCurrency(active.currency);
    setUnitMult(String(active.unit_multiplier));
    setSign(active.sign);
    setPeriodEnd(active.period_end);
    setBasis(active.reporting_basis);
    setConfirmed(false);
    setInvalidFields({});
  }, [active?.fact_id]);

  const m = useMutation({
    mutationFn: (body: NumericFactVerifyBody) => verify(body),
    onSuccess: (res) => {
      onOutcome(res.data);
      if (res.data.ok) {
        setInvalidFields({});
        onConfirmed();
      }
    },
    onError: (err) => {
      const msg = err instanceof ApiError ? err.message : err instanceof Error ? err.message : String(err);
      onOutcome({ ok: false, message: msg, effect: "" });
    },
  });

  if (!active) return null;

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const numVal = Number(verifiedValue);
    const multVal = Number(unitMult);
    const badValue = verifiedValue.trim() === "" || !Number.isFinite(numVal);
    const badUnit = unitMult.trim() === "" || !Number.isFinite(multVal) || multVal <= 0;
    if (badValue || badUnit) {
      setInvalidFields({ value: badValue, unit: badUnit });
      onOutcome({ ok: false, message: "Enter valid numeric value and positive unit multiplier.", effect: "" });
      if (badValue) valueRef.current?.focus();
      else unitRef.current?.focus();
      return;
    }
    setInvalidFields({});
    m.mutate({
      fact_id: active.fact_id,
      checker_id: checkerId.trim(),
      verified_value: numVal,
      verified_currency: currency.trim().toUpperCase(),
      verified_unit_multiplier: Math.trunc(multVal),
      verified_sign: sign,
      verified_period_end: periodEnd.trim(),
      verified_reporting_basis: basis,
      confirmed,
    });
  };

  return (
    <article className="card stack" style={{ gap: 10, minWidth: 0, maxWidth: "100%" }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <h3 style={{ margin: 0 }}>Independent second-check verification</h3>
        <Pill tone="warn">Requires human / second-channel check</Pill>
      </div>
      <p className="small" style={{ margin: 0, overflowWrap: "anywhere" }}>
        Compare against original source cell <strong>&ldquo;{active.benchmark_raw_cell_text}&rdquo;</strong> in{" "}
        <code>{active.document_id}</code> (p.{active.page_number}, {active.row_label} · {active.column_label}).
      </p>
      <form className="stack" style={{ gap: 10, minWidth: 0, maxWidth: "100%" }} onSubmit={onSubmit} noValidate>
        <div className="grid2" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 240px), 1fr))" }}>
          <label className="field" style={{ minWidth: 0 }}>Proposal to verify
            <select id="nf-proposal-select" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} value={active.fact_id} onChange={(e) => setSelectedId(e.target.value)}>
              {candidates.map((c) => (
                <option key={c.fact_id} value={c.fact_id}>
                  {c.fact_id} ({c.security_id} · {c.metric_name} · {c.status})
                </option>
              ))}
            </select>
          </label>
          <label className="field" style={{ minWidth: 0 }}>Reviewer / checker id
            <input id="nf-checker-id" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} type="text" value={checkerId} onChange={(e) => setCheckerId(e.target.value)} placeholder="e.g. owner_fahd" />
          </label>
          <label className="field" style={{ minWidth: 0 }}>Verified raw value
            <input ref={valueRef} id="nf-verified-value" aria-invalid={invalidFields.value ? "true" : undefined} style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} type="number" step="any" value={verifiedValue} onChange={(e) => { setVerifiedValue(e.target.value); if (invalidFields.value) setInvalidFields((prev) => ({ ...prev, value: false })); }} />
          </label>
          <label className="field" style={{ minWidth: 0 }}>Currency
            <input id="nf-verified-currency" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} type="text" value={currency} onChange={(e) => setCurrency(e.target.value)} />
          </label>
          <label className="field" style={{ minWidth: 0 }}>Unit multiplier
            <input ref={unitRef} id="nf-verified-unit" aria-invalid={invalidFields.unit ? "true" : undefined} style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} type="number" step="1" value={unitMult} onChange={(e) => { setUnitMult(e.target.value); if (invalidFields.unit) setInvalidFields((prev) => ({ ...prev, unit: false })); }} />
          </label>
          <label className="field" style={{ minWidth: 0 }}>Sign
            <select id="nf-verified-sign" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} value={String(sign)} onChange={(e) => setSign(Number(e.target.value) as -1 | 0 | 1)}>
              <option value="1">+1 (positive)</option>
              <option value="-1">-1 (negative / loss)</option>
              <option value="0">0 (explicit zero)</option>
            </select>
          </label>
          <label className="field" style={{ minWidth: 0 }}>Period end (YYYY-MM-DD)
            <input id="nf-period-end" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} type="text" value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} />
          </label>
          <label className="field" style={{ minWidth: 0 }}>Reporting basis
            <select id="nf-reporting-basis" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} value={basis} onChange={(e) => setBasis(e.target.value as "CONSOLIDATED" | "STANDALONE")}>
              <option value="CONSOLIDATED">CONSOLIDATED</option>
              <option value="STANDALONE">STANDALONE</option>
            </select>
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} style={{ minHeight: 0, marginTop: 4 }} />
          <span style={{ minWidth: 0, overflowWrap: "anywhere" }}>
            I confirm this matches the original disclosure cell ({active.benchmark_raw_cell_text}) for period {active.fiscal_period_label} (observed{" "}
            {day(active.observed_ts)}).
          </span>
        </label>
        <div>
          <button type="submit" className="btn primary" disabled={m.isPending}>
            {m.isPending ? "Verifying…" : "Verify & confirm figure"}
          </button>
        </div>
      </form>
    </article>
  );
}

export function NumericFactsSection({
  load = api.numericFacts,
  verify = api.verifyNumericFact,
}: {
  load?: NumericFactsLoader;
  verify?: NumericFactVerifier;
}) {
  const qc = useQueryClient();
  const [secInput, setSecInput] = useState("");
  const [asOfInput, setAsOfInput] = useState("");
  const [filters, setFilters] = useState<{ security_id?: string; as_of?: string }>({});
  const [verifyOutcome, setVerifyOutcome] = useState<TActionResult | null>(null);
  const [showAllConfirmed, setShowAllConfirmed] = useState(false);
  const [showAllProposals, setShowAllProposals] = useState(false);
  const [showAllEvents, setShowAllEvents] = useState(false);
  const outcomeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (verifyOutcome && !verifyOutcome.ok) {
      // If focus is not already on an invalid form field, focus the error banner so keyboard/AT users hear the rejection.
      const activeEl = document.activeElement;
      if (!activeEl || activeEl.getAttribute("aria-invalid") !== "true") {
        outcomeRef.current?.focus();
      }
    }
  }, [verifyOutcome]);

  const q = useQuery({
    queryKey: ["research-numeric-facts", filters],
    queryFn: () => load(filters),
    retry: false,
  });

  const onApply = (e: FormEvent) => {
    e.preventDefault();
    const next: { security_id?: string; as_of?: string } = {};
    if (secInput.trim()) next.security_id = secInput.trim();
    if (asOfInput.trim()) next.as_of = asOfInput.trim();
    setFilters(next);
  };

  const onReset = () => {
    setSecInput("");
    setAsOfInput("");
    setFilters({});
  };

  const pending = (q.data?.data.proposals ?? []).filter((p) => p.status !== "CONFIRMED");

  return (
    <Section title="Source-verified financial figures" id="rs-numeric-facts">
      <form className="row" style={{ alignItems: "flex-end", flexWrap: "wrap", gap: 8, minWidth: 0, maxWidth: "100%" }} onSubmit={onApply}>
        <label className="field" style={{ minWidth: 0, maxWidth: "100%" }}>Security filter (optional)
          <input id="nf-filter-security" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} type="text" value={secInput} onChange={(e) => setSecInput(e.target.value)} placeholder="e.g. DEMO-FXA" />
        </label>
        <label className="field" style={{ minWidth: 0, maxWidth: "100%" }}>As-of replay time (ISO timestamp or YYYY-MM-DD, optional)
          <input id="nf-filter-asof" style={{ width: "100%", maxWidth: "100%", minWidth: 0, boxSizing: "border-box" }} type="text" value={asOfInput} onChange={(e) => setAsOfInput(e.target.value)} placeholder="e.g. 2026-11-02T18:00:00+02:00" />
        </label>
        <button type="submit" className="btn primary">Apply figures filter</button>
        <button type="button" className="btn" onClick={onReset}>Reset</button>
      </form>

      {q.isLoading ? <Loading what="Loading source-verified financial figures" /> : q.error || !q.data ? (
        <ErrorBox error={q.error} />
      ) : (
        <div className="stack" style={{ gap: 10, minWidth: 0 }}>
          <ContextLine meta={q.data.meta} />
          {q.data.data.excluded_other_origin > 0 ? (
            <Note tone="neutral">
              {q.data.data.excluded_other_origin} extraction(s) from other origin(s) excluded in this mode.
            </Note>
          ) : null}
          {q.data.data.notes.length ? <Note tone="info">{q.data.data.notes.join(" ")}</Note> : null}

          <div className="tiles">
            <Tile label="Confirmed figures (PIT)" value={String(q.data.data.confirmed.length)} help="Latest non-superseded revision observed on or before as-of." />
            <Tile label="Pending / rejected proposals" value={String(pending.length)} help="Candidates awaiting second check or quarantined on mismatch." />
            <Tile label="Verification events" value={String(q.data.data.events.length)} help="Append-only numeric-gate audit log." />
          </div>

          {!q.data.data.proposals.length && !q.data.data.confirmed.length ? (
            <Empty title="No extracted financial figures recorded yet" icon="doc">
              Disclosure figures staged through the numeric gate will appear here with anchor provenance and verification controls.
            </Empty>
          ) : (
            <>
              <div className="card stack" style={{ gap: 8, minWidth: 0 }}>
                <h3 style={{ margin: 0 }}>Confirmed point-in-time figures</h3>
                <Table
                  columns={CONFIRMED_COLS}
                  rows={showAllConfirmed ? q.data.data.confirmed : q.data.data.confirmed.slice(0, 15)}
                  rowKey={(r) => r.fact_id}
                  caption="Confirmed financial figures eligible for engine inputs"
                  empty="No confirmed figures visible for this filter."
                />
                {q.data.data.confirmed.length > 15 ? (
                  <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                    <span className="tiny">Showing {showAllConfirmed ? q.data.data.confirmed.length : 15} of {q.data.data.confirmed.length} figures</span>
                    <button type="button" className="btn small" onClick={() => setShowAllConfirmed((v) => !v)}>
                      {showAllConfirmed ? "Show fewer figures" : `Show all ${q.data.data.confirmed.length} figures`}
                    </button>
                  </div>
                ) : null}
              </div>

              <div className="card stack" style={{ gap: 8, minWidth: 0 }}>
                <h3 style={{ margin: 0 }}>All disclosure extraction proposals</h3>
                <Table
                  columns={PROPOSAL_COLS}
                  rows={showAllProposals ? q.data.data.proposals : q.data.data.proposals.slice(0, 15)}
                  rowKey={(r) => r.fact_id}
                  caption="All extraction proposals and current gate status"
                  empty="No proposals recorded for this filter."
                />
                {q.data.data.proposals.length > 15 ? (
                  <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                    <span className="tiny">Showing {showAllProposals ? q.data.data.proposals.length : 15} of {q.data.data.proposals.length} proposals</span>
                    <button type="button" className="btn small" onClick={() => setShowAllProposals((v) => !v)}>
                      {showAllProposals ? "Show fewer proposals" : `Show all ${q.data.data.proposals.length} proposals`}
                    </button>
                  </div>
                ) : null}
              </div>

              {pending.length ? (
                <VerifyCandidateForm
                  candidates={pending}
                  verify={verify}
                  onOutcome={setVerifyOutcome}
                  onConfirmed={() => void qc.invalidateQueries({ queryKey: ["research-numeric-facts"] })}
                />
              ) : null}

              {verifyOutcome ? (
                <div ref={outcomeRef} tabIndex={-1} role={verifyOutcome.ok ? "status" : undefined} aria-live="polite">
                  <Note tone={verifyOutcome.ok ? "good" : "bad"}>
                    {verifyOutcome.message}
                    {verifyOutcome.effect ? <><br /><span className="small">{verifyOutcome.effect}</span></> : null}
                  </Note>
                </div>
              ) : null}

              <div className="card stack" style={{ gap: 8, minWidth: 0 }}>
                <h3 style={{ margin: 0 }}>Recent verification events</h3>
                <Table
                  columns={EVENT_COLS}
                  rows={showAllEvents ? q.data.data.events : q.data.data.events.slice(0, 15)}
                  rowKey={(e) => e.event_id}
                  caption="Append-only numeric gate audit events"
                  empty="No verification events recorded yet."
                />
                {q.data.data.events.length > 15 ? (
                  <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                    <span className="tiny">Showing {showAllEvents ? q.data.data.events.length : 15} of {q.data.data.events.length} events</span>
                    <button type="button" className="btn small" onClick={() => setShowAllEvents((v) => !v)}>
                      {showAllEvents ? "Show fewer events" : `Show all ${q.data.data.events.length} events`}
                    </button>
                  </div>
                ) : null}
              </div>
            </>
          )}
        </div>
      )}
    </Section>
  );
}
