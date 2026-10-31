// The owner's saved questions (Research page). Two status vocabularies, printed apart because they answer different
// questions: `join` says whether the words typed name exactly one security (verified_join), `check` says whether a stored
// pointer still reaches a record (check_ref). A ticker or a name never joins a security silently, and an ambiguous mapping
// stays unresolved. The address carries a thread id and never a record key, because a key holds "@", which the address
// cannot carry. Saving appends a revision and computes nothing: no price, gate, approval or order follows.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type MouseEvent } from "react";
import { api } from "../api";
import { day, stamp, toSearch, type UrlState } from "../lib";
import type { SavedQuestionBody, TSavedQuestionRefRow, TSavedQuestionRow } from "../schemas";
import { type Column, ContextLine, Empty, ErrorBox, Loading, Note, Pill, Section, Table } from "../ui";

type Tone = "good" | "warn" | "bad" | "neutral" | "info";
type Row = TSavedQuestionRow;
type Disposition = Row["disposition"];
type Kind = TSavedQuestionRefRow["ref_kind"];

// The service's own sentence (api/question_view.py SAVED_SENTENCE), printed with every record.
const EFFECT_SENTENCE = "Saved as your conclusion. It does not validate a strategy, change any gate, or authorise trading.";
const JOIN: Record<NonNullable<Row["join_status"]>, { tone: Tone; label: string }> = {
  JOINED: { tone: "good", label: "Joined" }, AMBIGUOUS: { tone: "warn", label: "Ambiguous" },
  NOT_A_KEY: { tone: "neutral", label: "Not a key" },
};
const POINTER: Record<TSavedQuestionRefRow["pointer_status"], { tone: Tone; label: string; icon?: string }> = {
  RESOLVED: { tone: "good", label: "Resolved" }, NOT_FOUND: { tone: "bad", label: "Not found" },
  NOT_CHECKED: { tone: "neutral", label: "Not checked", icon: "block" },
};
const DISPOSITION: Record<Disposition, { tone: Tone; label: string }> = {
  OPEN: { tone: "info", label: "Open" }, ANSWERED: { tone: "good", label: "Answered" },
  ABANDONED: { tone: "warn", label: "Abandoned" }, NOT_ACTIONABLE: { tone: "neutral", label: "Not actionable" },
};
const DISPOSITIONS: Disposition[] = ["OPEN", "ANSWERED", "ABANDONED", "NOT_ACTIONABLE"];
const CLOSED: Disposition[] = ["ABANDONED", "NOT_ACTIONABLE"];
const KINDS: Kind[] = ["report", "security", "library", "memory", "quant"];
const MAX_REFS = 20;
// The key of the record just written reaches the page only inside the message (ActionResult carries no field for it), so
// the thread is read from there; the list is re-read because it is what the service says is stored.
const NAMED_THREAD = /recorded as (t_[0-9a-f]{16})/i;

// The line printing this already says "pinned", so the fallback is the object alone: "pinned nothing", never a repeat.
const pinned = (digest: string) => (digest ? `${digest.slice(0, 12)}…` : "nothing");

interface Props {
  url: UrlState;
  go?: (patch: Partial<UrlState>, push?: boolean) => void;
  mode: "demo" | "real";
}

function JoinLine({ r }: { r: Row }) {
  return (
    <div role="group" aria-label="Security join" className="stack" style={{ gap: 4 }}>
      <p className="tiny" style={{ margin: 0 }}>
        <span className="cat">join</span> verified_join: whether the words you typed name exactly one security on this lens.
      </p>
      {r.join_status ? (
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <Pill tone={JOIN[r.join_status].tone}>{JOIN[r.join_status].label}</Pill>
          {r.security_label ? <strong dir="auto">{r.security_label}</strong> : null}
          {r.security_id ? <code>{r.security_id}</code> : null}
          <span className="small">{r.join_note}</span>
        </div>
      ) : (
        <p className="small" style={{ margin: 0 }}>This record has no security line, so there is nothing to join.</p>
      )}
    </div>
  );
}

function PointerLines({ refs }: { refs: TSavedQuestionRefRow[] }) {
  return (
    <div role="group" aria-label="Stored pointers" className="stack" style={{ gap: 4 }}>
      <p className="tiny" style={{ margin: 0 }}>check_ref: whether each pointer still reaches a record in this home.</p>
      {!refs.length ? <p className="small" style={{ margin: 0 }}>This record points at nothing.</p> : (
        <ul className="points">
          {refs.map((f) => (
            <li key={`${f.ref_kind}:${f.ref_id}`}>
              <span className="cat">check</span>
              <code>{f.ref_kind}</code> <span dir="auto">{f.ref_id}</span>{" "}
              <Pill tone={POINTER[f.pointer_status].tone} icon={POINTER[f.pointer_status].icon}>
                {POINTER[f.pointer_status].label}
              </Pill>
              {f.pointer_note ? <span className="small">{f.pointer_note}</span> : null} · pinned <code>{pinned(f.ref_digest)}</code>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RecordView({ r, history }: { r: Row; history: Row[] }) {
  return (
    <article className="card stack" style={{ gap: 10 }}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <h3 style={{ margin: 0 }} dir="auto">{r.question}</h3>
        <p className="tiny" style={{ margin: 0 }}>
          revision {r.revision} · lens {day(r.as_of_session)} · recorded {stamp(r.recorded_at)} · data origin {r.origin}
        </p>
      </div>
      <JoinLine r={r} />
      <PointerLines refs={r.refs} />
      <p dir="auto" className="small" style={{ margin: 0 }}><strong>Your conclusion</strong> {r.conclusion}</p>
      <div role="group" aria-label="Where the question stands" className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <Pill tone={DISPOSITION[r.disposition].tone}>{DISPOSITION[r.disposition].label}</Pill>
        {r.disposition_reason ? <span className="small">{r.disposition_reason}</span> : null}
      </div>
      <Note tone="neutral" icon="check">{EFFECT_SENTENCE}</Note>
      <h3 style={{ margin: 0 }}>Revisions</h3>
      {/* A record key keeps its "@" and so stays text: only the thread id is ever an address. */}
      <ol aria-label="Revisions" className="points">
        {history.map((h) => (
          <li key={h.record_key}>
            <code>{h.record_key}</code> · recorded {stamp(h.recorded_at)} ·{" "}
            <Pill tone={DISPOSITION[h.disposition].tone}>{DISPOSITION[h.disposition].label}</Pill>{" "}
            {h.amends ? <>amends <code>{h.amends}</code></> : "the first revision of this thread"}
            <p dir="auto" className="small">{h.conclusion}</p>
          </li>
        ))}
      </ol>
    </article>
  );
}

export function SavedQuestionsSection({ url, go, mode }: Props) {
  const qc = useQueryClient();
  const thread = url.q;
  const badAddress = !!url.invalid?.includes("q");
  const list = useQuery({ queryKey: ["questions"], queryFn: api.questions });
  const open = useQuery({
    queryKey: ["question", thread], enabled: !!thread && !badAddress,
    queryFn: () => api.question(thread as string),
  });
  const [question, setQuestion] = useState("");
  const [lens, setLens] = useState("");
  const [conclusion, setConclusion] = useState("");
  const [disposition, setDisposition] = useState<Disposition>("OPEN");
  const [reason, setReason] = useState("");
  const [lines, setLines] = useState<{ ref_kind: Kind; ref_id: string }[]>([]);
  const [answer, setAnswer] = useState<{ ok: boolean; message: string; effect: string } | null>(null);
  const save = useMutation({
    mutationFn: (body: SavedQuestionBody) => api.saveQuestion(body),
    onSuccess: (r) => {
      setAnswer(r.data);
      if (!r.data.ok) return;                     // nothing was written: no re-read, no new address
      qc.invalidateQueries({ queryKey: ["questions"] });
      const m = NAMED_THREAD.exec(r.data.message);
      if (m?.[1]) go?.({ q: m[1] }, true);
    },
  });
  // The same rule the service applies (api/contracts.py SavedQuestionIn), asked here so a closed question is not sent
  // only to come back 422; the service still refuses it if this screen is bypassed.
  const localRefusal = CLOSED.includes(disposition) && reason.trim().length < 3
    ? `${DISPOSITION[disposition].label} needs a reason of at least 3 characters.` : "";
  const canSend = !!question.trim() && !!lens && !!conclusion.trim() && !localRefusal && !save.isPending;
  const hrefOf = (r: Row) => toSearch({ ...url, q: r.thread_id });
  const pick = (tid: string) => (go ? (e: MouseEvent) => { e.preventDefault(); go({ q: tid }, true); } : undefined);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!canSend) return;
    save.mutate({
      question: question.trim(), as_of_session: lens, conclusion: conclusion.trim(), disposition,
      disposition_reason: reason,
      refs: lines.filter((l) => l.ref_id.trim()).map((l) => ({ ref_kind: l.ref_kind, ref_id: l.ref_id.trim() })),
    });
  };
  const cols: Column<Row>[] = [
    { key: "q", label: "Question", render: (r) => <a href={hrefOf(r)} onClick={pick(r.thread_id)} dir="auto">{r.question}</a> },
    { key: "lens", label: "Lens", render: (r) => day(r.as_of_session), hidePhone: true },
    {
      key: "join", label: "Security join", hidePhone: true,
      render: (r) => (r.join_status ? <Pill tone={JOIN[r.join_status].tone}>{JOIN[r.join_status].label}</Pill>
        : <span className="tiny muted">no security line</span>),
    },
    { key: "rev", label: "Revision", num: true, render: (r) => `r${r.revision}` },
    { key: "d", label: "Stands", render: (r) => <Pill tone={DISPOSITION[r.disposition].tone}>{DISPOSITION[r.disposition].label}</Pill> },
    { key: "at", label: "Recorded", render: (r) => stamp(r.recorded_at), hidePhone: true },
  ];
  const rows = list.data?.data.questions ?? [];
  const excluded = list.data?.data.excluded_other_origin ?? 0;

  return (
    <Section title="Saved questions" id="rs-questions">
      <p className="small muted" style={{ margin: 0 }}>
        A question you asked of this home, the lens it was asked under, what you concluded, and what it points at.
        Saving one stores text and pointers only{mode === "demo" ? " — in this demo home, against fictional data." : "."}
      </p>
      {list.data ? <ContextLine meta={list.data.meta} /> : null}
      <Note tone="neutral" icon="info">
        Two vocabularies, kept in two badges and never merged: <code>join</code> answers JOINED / AMBIGUOUS / NOT_A_KEY
        (do these words name one security?); <code>check</code> answers RESOLVED / NOT_FOUND / NOT_CHECKED (does this
        pointer still reach a record?). A ticker or a name is not a key, so it stays your text; nothing is joined by
        similarity.
      </Note>

      {badAddress ? (
        <Note tone="warn">
          The question in the address is not a valid identifier, so no record was loaded for it. A saved question is
          addressed by its thread id (<code>t_…</code>); a record key such as <code>t_…@r2</code> names one revision and
          never rides in the address. The list below is unchanged.
        </Note>
      ) : thread ? (
        open.isLoading ? <Loading what="Loading the saved question" />
          : open.error || !open.data ? <ErrorBox error={open.error} />
            : <RecordView r={open.data.data.question} history={open.data.data.history} />
      ) : null}

      {list.isLoading ? <Loading what="Loading your saved questions" />
        : list.error || !list.data ? <ErrorBox error={list.error} />
          : !rows.length ? (
            <Empty title="Nothing saved yet" icon="flask">
              Nothing in this home has been saved as a question yet — the form below writes the first one. Until then,
              the same material is reachable from the <a href="#rs-library">document library</a> on this page,{" "}
              <a href={toSearch({ ...url, view: "market", q: undefined })}>market data</a> and{" "}
              <a href={toSearch({ ...url, view: "overview", q: undefined })}>the daily brief</a>.
            </Empty>
          ) : (
            <Table<Row> rows={rows} rowKey={(r) => r.record_key} columns={cols}
              caption="One line per thread: its newest revision. Pick a question to open it." />
          )}
      {excluded > 0 ? (
        <p className="tiny" style={{ margin: 0 }}>
          {excluded} saved {excluded === 1 ? "question is" : "questions are"} stored under another data origin and is not
          shown here.
        </p>
      ) : null}

      <form className="stack" style={{ gap: 8 }} aria-label="Save a question and your conclusion" onSubmit={submit}>
        <h3 style={{ margin: 0 }}>Save a question and your conclusion</h3>
        <label className="field">
          The question, in your own words
          <input value={question} dir="auto" maxLength={200} placeholder="What did you ask of this data?"
            onChange={(e) => setQuestion(e.target.value)} />
        </label>
        <label className="field">
          Lens — the session this question was asked under
          <input type="date" value={lens} onChange={(e) => setLens(e.target.value)} />
        </label>
        <label className="field">
          Your conclusion
          <textarea value={conclusion} dir="auto" rows={3} maxLength={2000} onChange={(e) => setConclusion(e.target.value)} />
        </label>
        <label className="field">
          Where this question stands
          <select value={disposition} onChange={(e) => setDisposition(e.target.value as Disposition)}>
            {DISPOSITIONS.map((d) => <option key={d} value={d}>{DISPOSITION[d].label}</option>)}
          </select>
        </label>
        <label className="field">
          Why it closed (required for Abandoned and Not actionable)
          <input value={reason} dir="auto" maxLength={500} onChange={(e) => setReason(e.target.value)} />
        </label>
        {localRefusal ? <Note tone="warn">{localRefusal}</Note> : null}

        <fieldset className="stack" style={{ gap: 8 }}>
          <legend className="tiny">
            What this points at (optional). Kinds offered: {KINDS.join(", ")} — an unknown kind is refused (422), not
            defaulted. At most {MAX_REFS} lines; a blank line is not sent.
          </legend>
          {lines.map((l, i) => (
            <div key={i} role="group" aria-label={`Pointer ${i + 1}`} className="row"
              style={{ alignItems: "flex-end", flexWrap: "wrap", gap: 8 }}>
              <label className="field">
                Kind of record
                <select value={l.ref_kind} aria-label={`Kind of record for pointer ${i + 1}`}
                  onChange={(e) => setLines((x) => x.map((y, j) => (j === i ? { ...y, ref_kind: e.target.value as Kind } : y)))}>
                  {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
                </select>
              </label>
              <label className="field">
                id or the words you typed
                <input value={l.ref_id} dir="auto" maxLength={200} aria-label={`id or the words you typed for pointer ${i + 1}`}
                  placeholder="An exact 12-character key joins a security; a ticker or a name stays your text."
                  onChange={(e) => setLines((x) => x.map((y, j) => (j === i ? { ...y, ref_id: e.target.value } : y)))} />
              </label>
              <button type="button" className="btn" onClick={() => setLines((x) => x.filter((_, j) => j !== i))}>
                Remove pointer {i + 1}
              </button>
            </div>
          ))}
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn" disabled={lines.length >= MAX_REFS}
              onClick={() => setLines((x) => [...x, { ref_kind: "report", ref_id: "" }])}>
              Add a pointer
            </button>
            <span className="tiny">{lines.length} of {MAX_REFS}</span>
          </div>
        </fieldset>

        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <span className="tiny">
            0 gates touched · nothing on this form computes a number, opens an approval or authorises a trade.
          </span>
          <button type="submit" className="btn primary" disabled={!canSend}>Save this question</button>
        </div>
        {save.error ? <ErrorBox error={save.error} /> : null}
        {answer ? (
          <Note tone={answer.ok ? "good" : "warn"}>
            <strong>{answer.message}</strong> {answer.effect}
          </Note>
        ) : null}
      </form>
    </Section>
  );
}
