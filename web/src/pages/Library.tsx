// Document library (Research page): the owner's preserved reading material and a search that cites passages exactly as
// stored. What may be searched is decided on the server before searching (data origin, holdout and restricted marks,
// current permission, the as-of date and a campaign's research end). Nothing here generates text or calls a model, and the
// question is never put in the page address. Source addresses are shown as text, never as links.
import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { z } from "zod";
import { api } from "../api";
import { day, stamp } from "../lib";
import type { LibraryAnswer, LibraryDoc } from "../schemas";
import { ContextLine, Empty, ErrorBox, Loading, Note, Pill, Section, Table } from "../ui";

type Doc = z.infer<typeof LibraryDoc>;
type Ans = z.infer<typeof LibraryAnswer>;

const SENSITIVITY: Record<Doc["sensitivity"], { tone: "neutral" | "warn" | "bad"; label: string }> = {
  normal: { tone: "neutral", label: "Normal" },
  restricted: { tone: "warn", label: "Restricted: never searched" },
  holdout: { tone: "bad", label: "Final-period material: never searched" },
};
const USE_TEXT: Record<string, string> = { search: "search", assistant_context: "give to an assistant" };
const short = (h: string) => `${h.slice(0, 12)}…`;

function Passages({ a, exclusionText }: { a: Ans; exclusionText: Record<string, string> }) {
  const left = Object.entries(a.excluded);
  return (
    <div className="stack" style={{ gap: 10 }} aria-live="polite">
      {a.outcome === "ABSTAIN" ? (
        <Note tone="warn" icon="info"><strong>Nothing cited.</strong> {a.abstain_reason}</Note>
      ) : (
        <p className="small" style={{ margin: 0 }}>
          {a.passages.length} passage{a.passages.length === 1 ? "" : "s"} from {a.sources} document{a.sources === 1 ? "" : "s"}, quoted
          exactly as stored. They are evidence to read, not an answer.
        </p>
      )}
      {a.conflict_note ? <Note tone="warn">{a.conflict_note}</Note> : null}
      {a.passages.map((p) => (
        <figure key={p.passage_id} className="card stack" style={{ gap: 6, margin: 0 }}>
          <blockquote dir="auto" lang={p.language ?? undefined} style={{ margin: 0, whiteSpace: "pre-wrap" }}>{p.text}</blockquote>
          <figcaption className="tiny">
            <strong dir="auto">{p.title}</strong> · version {p.version}
            {p.revision_reason ? <> (revised: {p.revision_reason})</> : null}
            {p.page ? <> · page {p.page}</> : null} · characters {p.start}–{p.end} · available {stamp(p.available_at)} · added{" "}
            {stamp(p.recorded_at)} · source <span dir="auto">{p.source}</span> · original <code>{short(p.original_sha256)}</code> ·
            matched {p.matched_terms.length} of {a.terms.length} words
          </figcaption>
        </figure>
      ))}
      <p className="tiny" style={{ margin: 0 }}>
        Searched {a.searched_documents} document{a.searched_documents === 1 ? "" : "s"} as known at {stamp(a.cutoff)}
        {a.campaign_id ? <> (limited to campaign {a.campaign_id}'s research period)</> : null}.
        {left.length ? <> Left out before searching: {left.map(([k, n]) => `${n} ${exclusionText[k] ?? k.toLowerCase()}`).join("; ")}.</> : null}
      </p>
    </div>
  );
}

export function LibrarySection() {
  const lib = useQuery({ queryKey: ["library"], queryFn: api.library });
  const [text, setText] = useState("");
  const [asOf, setAsOf] = useState("");
  const [campaign, setCampaign] = useState("");
  const [asked, setAsked] = useState<{ q: string; asOf: string; campaign: string } | null>(null);
  const ans = useQuery({
    queryKey: ["library-ask", asked], enabled: !!asked, retry: false,
    queryFn: () => api.libraryAsk(asked!.q, asked!.asOf || undefined, asked!.campaign || undefined),
  });
  if (lib.isLoading) return <Loading what="Loading the document library" />;
  if (lib.error || !lib.data) return <Section title="Document library" id="rs-library"><ErrorBox error={lib.error} /></Section>;
  const d = lib.data.data;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (text.trim()) setAsked({ q: text.trim(), asOf, campaign });
  };
  return (
    <Section title="Document library" id="rs-library">
      <ContextLine meta={lib.data.meta} />
      <Note tone="neutral" icon="info">
        <strong>Assistant not available.</strong> {d.assistant.reason}
      </Note>
      <form className="stack" style={{ gap: 8 }} onSubmit={submit} role="search" aria-label="Search the document library">
        <label className="field">
          Question or words to look for (Arabic or English)
          <input type="search" dir="auto" value={text} maxLength={500} onChange={(e) => setText(e.target.value)}
            placeholder="e.g. overnight deposit rate decision" />
        </label>
        <div className="row" style={{ alignItems: "flex-end", flexWrap: "wrap" }}>
          <label className="field">
            As known on (optional)
            <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
          </label>
          {d.campaigns.length ? (
            <label className="field">
              Limit to a research campaign's period
              <select value={campaign} onChange={(e) => setCampaign(e.target.value)}>
                <option value="">No campaign (owner browsing)</option>
                {d.campaigns.map((c) => <option key={c.campaign_id} value={c.campaign_id}>{c.title} (to {day(c.research_end)})</option>)}
              </select>
            </label>
          ) : null}
          <button type="submit" className="btn primary" disabled={!text.trim()}>Find passages</button>
        </div>
      </form>
      {asked ? (ans.isLoading ? <Loading what="Searching the permitted documents" /> : ans.error || !ans.data
        ? <ErrorBox error={ans.error} /> : <Passages a={ans.data.data} exclusionText={d.exclusion_text} />) : null}

      <h3 style={{ margin: "8px 0 0" }}>What the library holds</h3>
      {!d.documents.length ? (
        <Empty title="No documents yet" icon="doc">
          Add a .txt, .md, .html or .pdf file with <code>egxlab library add &lt;file&gt; --key &lt;key&gt; --source &lt;where from&gt;
          --granted-by &lt;who&gt; --basis &lt;why it may be used&gt;</code>. The original is kept byte for byte; a changed file under the
          same key becomes a new version with a reason.
        </Empty>
      ) : (
        <Table<Doc> rows={d.documents} rowKey={(r) => r.doc_key} columns={[
          { key: "t", label: "Document", render: (r) => <span dir="auto"><strong>{r.title}</strong></span> },
          { key: "v", label: "Version", num: true, render: (r) => String(r.version) },
          { key: "l", label: "Language", render: (r) => (r.language === "ar" ? "Arabic" : r.language === "en" ? "English" : "Unknown"), hidePhone: true },
          { key: "s", label: "Marked", render: (r) => <Pill tone={SENSITIVITY[r.sensitivity].tone}>{SENSITIVITY[r.sensitivity].label}</Pill> },
          { key: "u", label: "Permitted uses", render: (r) => (r.uses.length ? r.uses.map((u) => USE_TEXT[u] ?? u).join(", ") : "none") },
          { key: "a", label: "Available from", render: (r) => stamp(r.available_at), hidePhone: true },
          { key: "o", label: "Original", hidePhone: true, render: (r) => (!r.original_present ? <Pill tone="bad">missing</Pill>
            : r.original_intact ? "kept, hash checked" : <Pill tone="bad">changed: fails its hash check</Pill>) },
        ]} />
      )}
      {d.documents.length ? (
        <details>
          <summary>Versions, permissions and sources</summary>
          <div className="inner stack" style={{ gap: 8 }}>
            {d.documents.map((r) => (
              <div key={r.doc_key} className="small">
                <strong dir="auto">{r.title}</strong> (<code>{r.doc_key}</code>, {r.origin === "DEMO" ? "fictional demo document" : r.origin})
                <ul className="points tiny">
                  {r.versions.map((v) => (
                    <li key={v.version_id}>Version {v.version}: added {stamp(v.recorded_at)}, available {stamp(v.available_at)}, {v.passages} passages,
                      original <code>{short(v.original_sha256)}</code>{v.revision_reason ? `; reason: ${v.revision_reason}` : ""}</li>
                  ))}
                  <li>Permission: {r.uses.length ? r.uses.map((u) => USE_TEXT[u] ?? u).join(", ") : "every use withdrawn"}
                    {r.permission_by ? `, by ${r.permission_by}` : ""}{r.permission_basis ? ` (${r.permission_basis})` : ""}
                    {r.permission_at ? `, ${stamp(r.permission_at)}` : ""}</li>
                  <li>Source: <span dir="auto">{r.source}</span>{r.source_url ? <> · address as recorded (not a link): <code style={{ wordBreak: "break-all" }}>{r.source_url}</code></> : null}</li>
                </ul>
              </div>
            ))}
          </div>
        </details>
      ) : null}
    </Section>
  );
}
