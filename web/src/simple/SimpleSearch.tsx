import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import type { PageProps } from "../App";
import { api } from "../api";
import { matches } from "../lib";
import { ArabicName, Icon } from "../ui";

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
  const needle = text.trim();
  const allMatches = needle
    ? (securities.data?.data.securities ?? []).filter((s) =>
        matches(needle, [s.ticker, s.display_name, s.name_en, s.name_ar, s.security_id]))
    : [];
  const hits = allMatches.slice(0, 8);
  const expanded = focused && !!needle;
  const current = Math.min(active, Math.max(0, hits.length - 1));
  useEffect(() => {
    if (expanded && hits[current]) document.getElementById(`${resultsId}-${hits[current]!.security_id}`)?.scrollIntoView?.({ block: "nearest" });
  }, [expanded, current, resultsId, hits[current]?.security_id]);
  const pick = (s: (typeof hits)[number]) => { go({ view: "stock", stock: s.security_id }, true); setText(""); setFocused(false); setActive(0); };
  return <div className="simple-search" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setFocused(false); }}>
    <Icon name="search" size={16} />
    <input ref={input} type="search" role="combobox" aria-autocomplete="list" aria-expanded={expanded} aria-controls={resultsId}
      aria-activedescendant={expanded && hits.length ? `${resultsId}-${hits[current]!.security_id}` : undefined}
      aria-label="Search assets in this report" placeholder={rid ? "Search assets here" : "Assets need a daily report"} disabled={!rid} value={text}
      onFocus={() => setFocused(true)} onChange={(e) => { setText(e.target.value); setActive(0); setFocused(true); }}
      onKeyDown={(e) => {
        if (e.key === "Escape") { setFocused(false); setText(""); setActive(0); }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault(); setFocused(true);
          if (hits.length) setActive((current + (e.key === "ArrowDown" ? 1 : -1) + hits.length) % hits.length);
        }
        if (e.key === "Enter" && expanded && hits[current]) { e.preventDefault(); pick(hits[current]!); }
      }} />
    {text ? <button className="simple-search-clear" type="button" aria-label="Clear asset search" onClick={() => { setText(""); setActive(0); input.current?.focus(); }}>×</button> : <kbd title="Control or Command + K">⌘/Ctrl K</kbd>}
    {expanded ? <div className="simple-search-results" id={resultsId} role="listbox" aria-label="Asset search results">
      {securities.isLoading ? <p role="status">Loading assets…</p> : securities.error ? <p role="alert">Could not load assets.</p>
        : !hits.length ? <p>No matching assets in this report.</p> : hits.map((s) => {
          const primaryName = s.name_en ?? s.display_name;
          const showArabic = !!s.name_ar && s.name_ar !== primaryName;
          return (
            <button key={s.security_id} id={`${resultsId}-${s.security_id}`} type="button" role="option" tabIndex={-1}
              aria-selected={hits[current]?.security_id === s.security_id}
              aria-label={`${s.ticker} · ${primaryName}${showArabic ? ` · ${s.name_ar}` : ""}`} onClick={() => pick(s)}>
              <strong>{s.ticker}</strong>
              <span>
                <bdi dir="auto">{primaryName}</bdi>
                {showArabic ? <>{" · "}<ArabicName text={s.name_ar} /></> : null}
              </span>
            </button>
          );
        })}
      {allMatches.length > hits.length ? <p role="status">Showing the first {hits.length} of {allMatches.length} matches. Refine your search to find another asset.</p> : null}
    </div> : null}
  </div>;
}
