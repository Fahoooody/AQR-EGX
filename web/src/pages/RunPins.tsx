// Run settings (T-070), read only: what each recent daily report and research trial pinned about its engine and settings.
// Every value is the stored record's own; a field the record lacks reads "Not pinned" (never a zero, blank or dash), an
// explicit unknown reads "Unknown", and the one derived value (a report's fee identity) says how it was derived.
import { useQuery } from "@tanstack/react-query";
import { api, type TPinField, type TReportPin, type TTrialPin } from "../api";
import { ErrorBox, Loading, Section, Table, type Column } from "../ui";

const WORDS = { notPinned: "Not pinned", unknown: "Unknown", derived: "Derived from the recorded fee terms" };

/** Only hash-like runs (32 or more hex characters) are shortened to the eye; the full value stays in text for screen
 *  readers and in the title. Everything else (rule lists, identities, ids, notes) is shown in full and wraps. */
function Shown({ v }: { v: string }) {
  return (
    <>
      {v.split(/([0-9a-fA-F]{32,})/).map((part, i) => i % 2 === 0 ? part : (
        <span key={i}><span aria-hidden="true">{`${part.slice(0, 12)}…${part.slice(-4)}`}</span><span className="sr-only">{part}</span></span>
      ))}
    </>
  );
}

const WRAP = { overflowWrap: "anywhere" as const, position: "relative" as const };   // relative: keeps the sr-only copy inside the scroller

export function PinCell({ f }: { f: TPinField }) {
  if (f.state === "not_pinned" || f.value === null) {
    return <span>{WORDS.notPinned}{f.note ? <span className="tiny muted"> · {f.note}</span> : null}</span>;
  }
  if (f.state === "unknown") return <span title={f.value}>{WORDS.unknown} (recorded as {f.value})</span>;
  return (
    <span title={f.value} style={WRAP}>
      <code><Shown v={f.value} /></code>
      {f.state === "derived" ? <span className="tiny muted"> · {WORDS.derived}</span>
        : f.note ? <span className="tiny muted"> · {f.note}</span> : null}
    </span>
  );
}

const when = (s: string) => s.replace("T", " ").slice(0, 16);

const reportCols: Column<TReportPin>[] = [
  { key: "report_id", label: "Report", render: (r) => <code title={r.report_id} style={WRAP}>{r.report_id}</code> },
  { key: "as_of_session", label: "Session" },
  { key: "issued_at", label: "Issued", render: (r) => when(r.issued_at) },
  { key: "mode", label: "Mode" },
  { key: "risk_profile", label: "Risk profile", render: (r) => <PinCell f={r.risk_profile} /> },
  { key: "fee_profile", label: "Fee profile", render: (r) => <PinCell f={r.fee_profile} /> },
  { key: "fee_identity", label: "Fee identity", render: (r) => <PinCell f={r.fee_identity} /> },
  { key: "rule_ids", label: "Rule ids", render: (r) => <PinCell f={r.rule_ids} /> },
  { key: "rule_versions", label: "Rule versions", render: (r) => <PinCell f={r.rule_versions} /> },
  { key: "code_revision", label: "Code revision", render: (r) => <PinCell f={r.code_revision} /> },
  { key: "approval_id", label: "Approval", render: (r) => <PinCell f={r.approval_id} /> },
  { key: "numeric_hash", label: "Numbers hash", render: (r) => <PinCell f={r.numeric_hash} /> },
];

const trialCols: Column<TTrialPin>[] = [
  { key: "trial_id", label: "Trial", render: (t) => <code title={t.trial_id} style={WRAP}>{t.trial_id}</code> },
  { key: "family", label: "Family" },
  { key: "trial_number", label: "No.", num: true },
  { key: "started_at", label: "Started", render: (t) => when(t.started_at) },
  { key: "config_hash", label: "Config hash", render: (t) => <PinCell f={t.config_hash} /> },
  { key: "code_revision", label: "Code revision", render: (t) => <PinCell f={t.code_revision} /> },
  { key: "data_hash", label: "Data hash", render: (t) => <PinCell f={t.data_hash} /> },
  { key: "universe_version", label: "Universe", render: (t) => <PinCell f={t.universe_version} /> },
  { key: "rule_versions", label: "Rule versions", render: (t) => <PinCell f={t.rule_versions} /> },
  { key: "cost_profile", label: "Cost profile", render: (t) => <PinCell f={t.cost_profile} /> },
  { key: "broker_plan", label: "Broker plan", render: (t) => <PinCell f={t.broker_plan} /> },
  { key: "seed", label: "Seed", render: (t) => <PinCell f={t.seed} /> },
  { key: "rules_in_force", label: "Rules in force", render: (t) => <PinCell f={t.rules_in_force} /> },
];

export function RunPinsSection() {
  const q = useQuery({ queryKey: ["run-pins"], queryFn: () => api.runPins() });
  return (
    <Section title="Run settings" id="sys-run-pins">
      <p className="small" style={{ margin: 0 }}>
        What each recent run recorded about its engine and settings. Nothing here is read from today's settings: a field a
        run did not record shows "{WORDS.notPinned}". Quant and ML runs show their engine and code identity on their own detail pages.
      </p>
      {q.isLoading ? <Loading what="Reading the recorded run settings" /> : q.error || !q.data ? <ErrorBox error={q.error} /> : (
        <>
          <h3 style={{ margin: 0 }}>Daily reports</h3>
          <Table rows={q.data.data.reports} rowKey={(r) => r.report_id} columns={reportCols} empty="No daily reports are recorded yet." />
          <h3 style={{ margin: 0 }}>Research trials</h3>
          <Table rows={q.data.data.trials} rowKey={(t) => t.trial_id} columns={trialCols} empty="No research trials are recorded yet." />
          {q.data.data.notes.map((n) => <p key={n} className="tiny muted" style={{ margin: 0 }}>{n}</p>)}
        </>
      )}
    </Section>
  );
}
