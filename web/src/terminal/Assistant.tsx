// Right-side assistant dock. No model is called from here: the assistant's status comes from the service (unavailable
// unless the owner configured one), and the search box asks the preserved document library, which answers only with
// cited passages or abstains. Opening this dock reads nothing from any market or model provider.
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { day, stamp } from "../lib";
import { Chip, TIcon } from "./kit";

export function Assistant({ onClose }: { onClose: () => void }) {
  const lib = useQuery({ queryKey: ["library"], queryFn: api.library, staleTime: 300_000 });
  const [q, setQ] = useState("");
  const ask = useMutation({ mutationFn: (text: string) => api.libraryAsk(text) });
  const a = lib.data?.data.assistant;
  const ans = ask.data?.data;
  return (
    <aside className="t-assist" aria-label="Assistant and library">
      <header>
        <TIcon name="chat" />
        <span style={{ flex: 1 }}>Assistant</span>
        <button type="button" className="t-iconbtn" onClick={onClose} aria-label="Close the assistant dock"><TIcon name="close" /></button>
      </header>
      <div className="body">
        <div className="t-cite" role="status">
          <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 4 }}>
            <Chip kind={a?.available ? "live" : "warn"}>{a?.available ? "Assistant configured" : "Assistant unavailable"}</Chip>
          </div>
          <div style={{ color: "var(--t-text-2)" }}>
            {lib.isLoading ? "Checking…" : lib.error ? "The library could not be read." : a?.reason}
            {" "}No model is called from this screen.
          </div>
        </div>
        <div style={{ color: "var(--t-text-3)", fontSize: 11.5 }}>
          Search the preserved document library ({lib.data?.data.documents.length ?? 0} documents). Answers are quoted passages
          with their source, or no answer.
        </div>
        {ask.error ? <div className="t-cite" role="alert">{ask.error instanceof Error ? ask.error.message : String(ask.error)}</div> : null}
        {ans ? (
          <div aria-live="polite" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <Chip kind={ans.outcome === "ABSTAIN" ? "warn" : "plain"}>{ans.outcome === "ABSTAIN" ? "No cited answer" : `${ans.passages.length} cited passages`}</Chip>
              <Chip>Cut-off {stamp(ans.cutoff)}</Chip>
            </div>
            {ans.abstain_reason ? <div style={{ color: "var(--t-text-2)" }}>{ans.abstain_reason}</div> : null}
            {ans.conflict_note ? <div style={{ color: "var(--t-warn)" }}>{ans.conflict_note}</div> : null}
            {ans.passages.map((p) => (
              <figure key={p.passage_id} className="t-cite" style={{ margin: 0 }}>
                <blockquote dir="auto">{p.text}</blockquote>
                <figcaption className="src">
                  {p.title} (v{p.version}){p.page !== null ? `, page ${p.page}` : ""} · {p.source} · available {day(p.available_at)}
                </figcaption>
              </figure>
            ))}
          </div>
        ) : null}
      </div>
      <form onSubmit={(e) => { e.preventDefault(); if (q.trim()) ask.mutate(q.trim()); }}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search the library…" aria-label="Search the document library" dir="auto" />
        <button type="submit" className="t-iconbtn outline" disabled={ask.isPending || !q.trim()}>{ask.isPending ? "…" : "Ask"}</button>
      </form>
    </aside>
  );
}
