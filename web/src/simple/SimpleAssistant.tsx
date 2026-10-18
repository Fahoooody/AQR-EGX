import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { day, stamp } from "../lib";
import { ErrorBox, Icon } from "../ui";

export function SimpleAssistant({ onOpenLibrary }: { onOpenLibrary: () => void }) {
  const [question, setQuestion] = useState("");
  const library = useQuery({ queryKey: ["library"], queryFn: api.library, staleTime: 300_000 });
  const ask = useMutation({ mutationFn: (q: string) => api.libraryAsk(q) });
  const answer = ask.data?.data;
  const searchable = (library.data?.data.documents ?? []).filter((d) => d.sensitivity === "normal" && d.uses.includes("search"));
  const submit = (q: string) => { if (q.trim() && !ask.isPending) ask.mutate(q.trim()); };
  return <section className="card simple-assistant" aria-labelledby="simple-assistant-title">
    <span className="simple-brand-mark"><Icon name="sparkle" size={19} /></span>
    <h2 id="simple-assistant-title">Search your library</h2><p className="tiny">Find passages in saved documents</p>
    <p className="simple-assistant-status" role="status">{library.isLoading ? "Checking your library…" : library.error ? "Library unavailable" : `${searchable.length} searchable · ${library.data?.data.documents.length ?? 0} saved documents`}</p>
    {library.data && !library.data.data.assistant.available ? <p className="tiny">AI assistant unavailable. Library search is available.</p> : null}
    <div className="simple-prompts">{searchable.slice(0, 2).map((d) => <button key={d.doc_key} type="button" disabled={ask.isPending} dir="auto" onClick={() => { setQuestion(d.title); submit(d.title); }}>{d.title}<Icon name="arrow" size={13} /></button>)}</div>
    {library.data && !searchable.length ? <p className="small">No documents are permitted for search yet.</p> : null}
    <form onSubmit={(e) => { e.preventDefault(); submit(question); }}>
      <input aria-label="Search the document library" placeholder="Question or keywords" maxLength={500} value={question} onChange={(e) => setQuestion(e.target.value)} dir="auto" />
      <button type="submit" aria-label="Search library" disabled={!question.trim() || ask.isPending}><Icon name="arrow" size={17} /></button>
    </form>
    <button type="button" className="btn small" onClick={onOpenLibrary}>Browse research &amp; library</button>
    {ask.isPending ? <p role="status" className="tiny">Searching saved documents…</p> : null}
    {ask.error ? <><ErrorBox error={ask.error} /><button type="button" className="btn small" onClick={() => { if (ask.variables) submit(ask.variables); }}>Try this search again</button></> : null}
    {answer && !ask.isPending && !ask.error ? <div className="simple-answer" aria-live="polite"><p className="small" dir="auto">Results for: {answer.question}</p><strong>{answer.outcome === "ABSTAIN" ? "No cited answer" : `${answer.passages.length} cited passages`}</strong>
      <p className="tiny">Cut-off {stamp(answer.cutoff)}</p>
      {answer.abstain_reason ? <p className="small">{answer.abstain_reason}</p> : null}
      {answer.conflict_note ? <p className="small">{answer.conflict_note}</p> : null}
      {answer.passages.map((p) => <figure key={p.passage_id}><blockquote dir="auto">{p.text}</blockquote><figcaption className="tiny">{p.title} (v{p.version}){p.page !== null ? `, page ${p.page}` : ""} · {p.source} · available {day(p.available_at)}</figcaption></figure>)}
    </div> : null}
  </section>;
}
