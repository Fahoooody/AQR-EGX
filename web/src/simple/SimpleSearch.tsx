import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import type { PageProps } from "../App";
import { api } from "../api";
import { Icon } from "../ui";

export function SimpleSearch({ rid, go }: { rid?: string; go: PageProps["go"] }) {
  const [text, setText] = useState("");
  const [focused, setFocused] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const resultsId = useId();
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  const securities = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid!), enabled: !!rid });
  const needle = text.trim().toLocaleLowerCase();
  const allMatches = (securities.data?.data.securities ?? []).filter((s) =>
    [s.ticker, s.display_name, s.name_en, s.name_ar].some((v) => v?.toLocaleLowerCase().includes(needle)));
  const matches = allMatches.slice(0, 8);
  const expanded = focused && !!needle;
  const current = Math.min(active, Math.max(0, matches.length - 1));
  useEffect(() => {
    if (expanded && matches[current]) document.getElementById(`${resultsId}-${matches[current]!.security_id}`)?.scrollIntoView?.({ block: "nearest" });
  }, [expanded, current, resultsId, matches[current]?.security_id]);
  const pick = (s: (typeof matches)[number]) => { go({ view: "stock", stock: s.security_id }, true); setText(""); setFocused(false); setActive(0); };
  return <div className="simple-search" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setFocused(false); }}>
    <Icon name="search" size={16} />
    <input ref={input} type="search" role="combobox" aria-autocomplete="list" aria-expanded={expanded} aria-controls={resultsId}
      aria-activedescendant={expanded && matches.length ? `${resultsId}-${matches[current]!.security_id}` : undefined}
      aria-label="Search assets in this report" placeholder={rid ? "Search assets here" : "Assets need a daily report"} disabled={!rid} value={text}
      onFocus={() => setFocused(true)} onChange={(e) => { setText(e.target.value); setActive(0); setFocused(true); }}
      onKeyDown={(e) => {
        if (e.key === "Escape") { setFocused(false); setText(""); setActive(0); }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault(); setFocused(true);
          if (matches.length) setActive((current + (e.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length);
        }
        if (e.key === "Enter" && expanded && matches[current]) { e.preventDefault(); pick(matches[current]!); }
      }} />
    {text ? <button className="simple-search-clear" type="button" aria-label="Clear asset search" onClick={() => { setText(""); setActive(0); input.current?.focus(); }}>×</button> : <kbd title="Control or Command + K">⌘/Ctrl K</kbd>}
    {expanded ? <div className="simple-search-results" id={resultsId} role="listbox" aria-label="Asset search results">
      {securities.isLoading ? <p role="status">Loading assets…</p> : securities.error ? <p role="alert">Could not load assets.</p>
        : !matches.length ? <p>No matching assets in this report.</p> : matches.map((s) =>
          <button key={s.security_id} id={`${resultsId}-${s.security_id}`} type="button" role="option" tabIndex={-1} aria-selected={matches[current]?.security_id === s.security_id}
            aria-label={`${s.ticker} · ${s.display_name}`} onClick={() => pick(s)}>
            <strong>{s.ticker}</strong><span dir="auto">{s.display_name}</span>
          </button>)}
      {allMatches.length > matches.length ? <p role="status">Showing the first {matches.length} of {allMatches.length} matches. Refine your search to find another asset.</p> : null}
    </div> : null}
  </div>;
}
