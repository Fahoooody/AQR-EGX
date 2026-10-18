// The readiness answers, as panels: one block per question. Everything is rendered from the staging answer that was
// already validated; nothing is computed from prices and nothing is graded. A status is always a word plus a mark, so it
// never depends on colour, and an unknown field is shown as not recorded rather than as a pass.
import { useEffect, useState } from "react";
import { day, stamp, UNAVAILABLE } from "../../lib";
import { Chip, DTable, Metrics } from "../kit";
import {
  basisNote, blockingIssues, blockersFor, closeOnlyStatus, coverage, fieldState, namedBasisOutcome, ohlcLabel, rawCheckLabel,
  recommendationStatus, summarize, type Blocker, type History, type UseStatus,
} from "../readiness";

/** True below the terminal's own narrow-screen breakpoint; false where the browser cannot answer (as in tests). */
export function useNarrow(query = "(max-width: 899px)"): boolean {
  const [narrow, setNarrow] = useState(() => window.matchMedia?.(query).matches ?? false);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return;
    const on = () => setNarrow(mq.matches);
    on();
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, [query]);
  return narrow;
}

const MARK: Record<UseStatus["tone"], string> = { good: "✓", bad: "×", warn: "!", unknown: "?" };

/** A decision as words plus a mark; the colour only reinforces it. */
export function StatusTag({ s }: { s: UseStatus }) {
  return (
    <span className={`rd-status ${s.tone}`}>
      <i aria-hidden="true">{MARK[s.tone]}</i>{s.label}
    </span>
  );
}

export function ReadinessOverview({ histories }: { histories: History[] }) {
  const c = summarize(histories);
  return (
    <div className="rd-sum">
      <Metrics items={[
        { label: "Histories", value: c.copies, sub: `${c.current} current` },
        { label: "Close-only research", value: c.researchAllowed, sub: "allowed, with limits" },
        { label: "Recommendations", value: c.recommendationAdmitted, sub: "admitted" },
        { label: "Blocking issues", value: c.withBlockingIssue, sub: "histories affected" },
      ]} />
      <p className="foot">
        Research eligibility is not permission to trade. Investment validation is <strong>not validated</strong> for this
        project: a stored history passing a check is not evidence of an investment edge.
      </p>
    </div>
  );
}

/** One blocker, in full: what it is, what would resolve it, and whether any control here touches it. The service's own
 *  reason string stays in the block, folded away: the plain words above it are what a reader needs first. */
function BlockerBlock({ b }: { b: Blocker }) {
  return (
    <li className="rd-block">
      <p className="rd-t">{b.title}</p>
      {b.detail ? <p className="small">{b.detail}</p> : null}
      <p className="small"><strong>Evidence that would resolve it:</strong> {b.evidence}</p>
      <p className="small dim">
        {b.step ? <><strong>Existing step:</strong> {b.step}</> : "No control in this panel changes this."}
      </p>
      <details className="rd-raw">
        <summary>Service reason (verbatim)</summary>
        <p className="tiny rd-code">{b.code}</p>
      </details>
    </li>
  );
}

/** Where the full explanation of a reason lives when it is not in this list: the reason strings written out under
 *  another use, and the name of that use. Carried together so a reference can never point at nothing. */
export type WrittenElsewhere = { codes: ReadonlySet<string>; under: string };

/** A reason that blocks more than one use is written out once; the other use points at it instead of repeating it.
 *  Which rows are references is decided from these props alone, because React renders a component more than once
 *  (StrictMode renders twice) and every render of the same props must produce the same output: nothing here records
 *  what an earlier row or an earlier render did. */
export function BlockerList({ blockers, elsewhere }: { blockers: Blocker[]; elsewhere?: WrittenElsewhere }) {
  if (!blockers.length) return null;
  return (
    <ul className="rd-blockers">
      {blockers.map((b, i) => {
        const where = elsewhere?.codes.has(b.code) ? `under ${elsewhere.under}`
          : blockers.findIndex((x) => x.code === b.code) < i ? "the first one above"
          : "";
        return where ? (
          <li className="rd-ref" key={`${b.code}-${i}`}>
            <strong>{b.title}</strong> — the same reason as {where}; written out once there.
          </li>
        ) : <BlockerBlock b={b} key={`${b.code}-${i}`} />;
      })}
    </ul>
  );
}

/** The first recorded reason for one use, so the answer is visible before the blocker list; the service's order, never a ranking. */
function firstReason(s: UseStatus, blockers: Blocker[]): string {
  const head = blockers[0];
  if (head) {
    const more = blockers.length - 1;
    return `First reason as recorded: ${head.title}${more ? ` · ${more} more below` : ""}`;
  }
  if (!s.recorded) return "";
  if (s.state === "NOT_CANDIDATE") return "No admission decision was made about this copy, so nothing blocks it here.";
  return "No blocker is recorded for this use.";
}

/** One use, answered: the decision in words, what the words do and do not mean, and the first reason behind them. */
function UseAnswer({ title, s, blockers, note }: { title: string; s: UseStatus; blockers: Blocker[]; note?: string }) {
  const first = firstReason(s, blockers);
  return (
    <div className={`rd-card rd-answer ${s.tone}`}>
      <p className="rd-k">{title}</p>
      <p><StatusTag s={s} /></p>
      <p className="small">{s.plain}</p>
      {note ? <p className="small dim">{note}</p> : null}
      {first ? <p className="small dim rd-first">{first}</p> : null}
    </div>
  );
}

/** Questions 1 to 4 for one history, answers first: the two use decisions lead, then the data behind them, then the
 *  blockers grouped by use. Question 5 lives in `ProvenanceDetails`. */
export function ReadinessAnswers({ h }: { h: History }) {
  const closeOnly = closeOnlyStatus(h);
  const rec = recommendationStatus(h);
  const cov = coverage(h);
  const fields = fieldState(h);
  const closeBlockers = blockersFor(h, "research_close_only");
  const recBlockers = blockersFor(h, "recommendation");
  const missingFields = ["close", "volume"].filter((f) => !fields.listed.includes(f));
  // The recommendation group is written first, so a reason string both uses share is explained there in full and only
  // referenced under close-only research. Decided from both lists up front; nothing is recorded while rendering.
  const closeCodes = new Set(closeBlockers.map((b) => b.code));
  const shared: WrittenElsewhere = {
    codes: new Set(recBlockers.map((b) => b.code).filter((code) => closeCodes.has(code))),
    under: "Recommendation admission",
  };
  return (
    <div className="rd-answers">
      <h4>What you can use it for</h4>
      <div className="rd-two">
        <UseAnswer title="Close-only research" s={closeOnly} blockers={closeBlockers} />
        <UseAnswer title="Recommendation admission" s={rec} blockers={recBlockers}
          note={rec.state === "NOT_CANDIDATE"
            ? "Admission is decided once per security, on its candidate copy. No admission decision was made about this copy."
            : undefined} />
      </div>
      <p className="small dim">
        Never served from staged histories: portfolio values, orders and execution backtests, whatever a review file
        records. A package's own permission file is not an admission.
      </p>

      <h4>What data this is</h4>
      <Metrics items={[
        { label: "Covered", value: cov.from ? `${day(cov.from)} – ${day(cov.to)}` : "No sessions",
          sub: `${cov.sessions} sessions` },
        { label: "Fields", value: fields.listed.length ? fields.listed.join(", ") : "None recorded",
          sub: ohlcLabel(fields) },
        { label: "Currency", value: h.currency ?? "Not recorded" },
        { label: "Price basis", value: h.price_basis || "Not recorded" },
        { label: "Capture time", value: h.known_at ? stamp(h.known_at) : "Not recorded", sub: "not the session dates" },
        { label: "Name", value: "Not recorded", sub: "not in this answer" },
      ]} />
      <p className="small dim">
        The capture time is when this copy was taken; the sessions above are the market dates it covers, not the capture.
        {" "}{missingFields.length ? `Missing here: ${missingFields.join(" and ")}.` : "Close and volume are present."}
      </p>

      <h4>What blocks the other uses</h4>
      {recBlockers.length || closeBlockers.length ? (
        <>
          {recBlockers.length ? (
            <>
              <p className="rd-group">Recommendation admission · {recBlockers.length} {recBlockers.length === 1 ? "reason" : "reasons"}</p>
              <BlockerList blockers={recBlockers} />
            </>
          ) : null}
          {closeBlockers.length ? (
            <>
              <p className="rd-group">Close-only research · {closeBlockers.length} {closeBlockers.length === 1 ? "reason" : "reasons"}</p>
              <BlockerList blockers={closeBlockers} elsewhere={shared} />
            </>
          ) : null}
        </>
      ) : (
        <p className="small">
          {rec.state === "ADMITTED" && closeOnly.state === "SUITABLE_LIMITED"
            ? "No blocker is recorded for either use."
            : "No blocker is recorded here. That is not an approval: a use with no recorded decision stays undecided."}
        </p>
      )}
    </div>
  );
}

/** Question 5: where the displayed information came from, in an expandable block. */
export function ProvenanceDetails({ h, packageVersion, manifestSha256, clarifications }: {
  h: History; packageVersion?: string; manifestSha256?: string; clarifications: { statement: string }[];
}) {
  type Peer = History["reconciliation"][number];
  const peers: Peer[] = h.reconciliation;
  const namedOutcome = namedBasisOutcome(h);
  return (
    <details className="rd-prov">
      <summary>Where this came from (provenance and capture)</summary>
      <div className="inner">
        <dl className="kv-t">
          <dt>Source</dt><dd className="rd-mono">{h.source}</dd>
          <dt>Capture id</dt><dd className="rd-mono">{h.capture_id ?? "Not recorded"}</dd>
          <dt>Captured at</dt><dd>{h.known_at ? stamp(h.known_at) : "Not recorded"}</dd>
          <dt>Sessions covered</dt><dd>{day(h.first_session)} – {day(h.last_session)} (market dates, not capture time)</dd>
          <dt>Raw payload</dt><dd className="rd-mono">{h.raw_sha256 ?? "No hash recorded"}</dd>
          <dt>Raw check</dt><dd>{rawCheckLabel(h)}</dd>
          <dt>Verification id</dt><dd className="rd-mono">{h.raw_verification?.verification_id ?? UNAVAILABLE}</dd>
          <dt>Evidence</dt><dd className="rd-mono">{h.raw_verification?.evidence ?? "None materialised"}</dd>
          <dt>Copy</dt><dd>{h.current ? "Current" : "Superseded"}{h.derived_from ? ` · verified copy of ${h.derived_from}` : ""}</dd>
          <dt>Raw price basis</dt><dd>{basisNote(h.price_basis)}</dd>
          <dt>Basis outcome</dt><dd>{namedOutcome
            ? <>{namedOutcome} <span className="dim">— the service's own word, echoed here; not a verified basis</span></>
            : <span className="dim">Not named in this answer's reasons.</span>}</dd>
          <dt>Return masks required</dt><dd>{h.required_return_masks.length ? h.required_return_masks.map(day).join(", ") : "None recorded"}</dd>
          <dt>Package</dt><dd className="rd-mono">{packageVersion ?? UNAVAILABLE}</dd>
          <dt>Manifest sha256</dt><dd className="rd-mono">{manifestSha256 ?? UNAVAILABLE}</dd>
        </dl>

        <p className="rd-group">Cross-source reconciliation</p>
        <DTable label="Cross-source reconciliation" cols={[
          { key: "p", label: "Other copy", cls: "dim", render: (r) => r.peer_series_id },
          { key: "s", label: "Result", render: (r) => r.status },
          { key: "o", label: "Shared sessions", num: true, render: (r) => r.overlap },
          { key: "e", label: "Equal", num: true, render: (r) => r.equal },
          { key: "d", label: "Differences", num: true, render: (r) => r.differences },
          { key: "l", label: "Lineage", cls: "wrap", render: (r) => r.lineage },
        ]} rows={peers} rowKey={(r) => r.peer_series_id} empty="No cross-source reconciliation is recorded yet." />

        <p className="rd-group">Open issues ({h.issues.length})</p>
        {h.issues.length ? (
          <ul className="points">
            {h.issues.map((i, n) => <li key={n}><strong>{i.severity}: {i.kind}</strong> — {i.detail}</li>)}
          </ul>
        ) : (
          <p className="small dim">No open issue is recorded. An empty list is not proof that the data has no problems:
            corporate-action coverage is unverified.</p>
        )}

        <p className="rd-group">Provenance clarification</p>
        {clarifications.length ? (
          <ul className="points">{clarifications.map((c, n) => <li key={n}>{c.statement}</li>)}</ul>
        ) : <p className="small dim">No provenance clarification is recorded for this package.</p>}
      </div>
    </details>
  );
}

/** A compact "is anything blocking" line for the header. */
export function BlockingChip({ h }: { h: History }) {
  const n = blockingIssues(h).length;
  return <Chip kind={n ? "bad" : "plain"}>{n ? `${n} blocking ${n === 1 ? "issue" : "issues"}` : "No blocking issue"}</Chip>;
}

/** The same rows as cards, for narrow screens where a seven-column table would only scroll sideways. */
export function ReadinessCards({ rows, selected, onPick, empty }: {
  rows: History[]; selected?: string; onPick: (id: string) => void; empty: string;
}) {
  if (!rows.length) return <p className="rd-none">{empty}</p>;
  return (
    <ul className="rd-cards">
      {rows.map((h) => {
        const research = closeOnlyStatus(h);
        const rec = recommendationStatus(h);
        const nResearch = blockersFor(h, "research_close_only").length;
        const nRec = blockersFor(h, "recommendation").length;
        const fields = fieldState(h);
        return (
          <li key={h.series_id}>
            <button type="button" className="rd-card-btn" aria-pressed={selected === h.series_id} onClick={() => onPick(h.series_id)}>
              <span className="rd-card-head">
                <strong>{h.symbol}</strong>
                <Chip kind={h.current ? "stage" : "plain"}>{h.current ? "Current" : "Superseded"}</Chip>
              </span>
              <span className="rd-code">{h.isin ?? "ISIN not recorded"}</span>
              <span className="rd-card-line">{day(h.first_session)} – {day(h.last_session)} · {h.rows} sessions ·
                basis {h.price_basis || "not recorded"}</span>
              <span className="rd-card-line">
                Fields: {fields.listed.length ? fields.listed.join(", ") : "none recorded"} · {ohlcLabel(fields)}
              </span>
              <span className="rd-card-status">
                <span className="rd-lbl">Close-only research</span>
                <StatusTag s={research} />
                {nResearch ? <span className="rd-code">{nResearch} {nResearch === 1 ? "blocker" : "blockers"}</span> : null}
              </span>
              <span className="rd-card-status">
                <span className="rd-lbl">Recommendation</span>
                <StatusTag s={rec} />
                {nRec ? <span className="rd-code">{nRec} {nRec === 1 ? "blocker" : "blockers"}</span> : null}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
