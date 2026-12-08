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
  const needle = text.trim();
  const securities = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid!), enabled: !!rid });
  const marketList = useQuery({
    queryKey: ["search-market-securities", needle],
    queryFn: () => api.marketSecurities(needle, 20),
    enabled: !rid && needle.length > 0,
    retry: false,
  });

  type SearchHit = {
    key: string;
    ticker: string;
    primaryName: string;
    nameAr: string | null;
    target: Partial<PageProps["url"]>;
  };

  const allMatches: SearchHit[] = needle
    ? rid
      ? (securities.data?.data.securities ?? [])
          .filter((s) => matches(needle, [s.ticker, s.display_name, s.name_en, s.name_ar, s.security_id]))
          .map((s) => ({
            key: s.security_id,
            ticker: s.ticker,
            primaryName: s.name_en ?? s.display_name,
            nameAr: s.name_ar,
            target: { view: "stock", stock: s.security_id },
          }))
      : (marketList.data?.data.rows ?? [])
          .filter((r) => matches(needle, [r.ticker ?? "", r.name_en ?? "", r.isin]))
          .map((r) => ({
            key: r.isin,
            ticker: r.ticker ?? r.isin,
            primaryName: r.name_en ?? r.isin,
            nameAr: null,
            target: { view: "market", market: r.isin },
          }))
    : [];
  const hits = allMatches.slice(0, 8);
  const expanded = focused && !!needle;
  const current = Math.min(active, Math.max(0, hits.length - 1));
  const loading = rid ? securities.isLoading : marketList.isLoading;
  const failed = rid ? securities.error : marketList.error;
  useEffect(() => {
    if (expanded && hits[current]) document.getElementById(`${resultsId}-${hits[current]!.key}`)?.scrollIntoView?.({ block: "nearest" });
  }, [expanded, current, resultsId, hits[current]?.key]);
  const pick = (s: SearchHit) => { go(s.target, true); setText(""); setFocused(false); setActive(0); };
  return <div className="simple-search" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setFocused(false); }}>
    <Icon name="search" size={16} />
    <input ref={input} type="search" role="combobox" aria-autocomplete="list" aria-expanded={expanded} aria-controls={resultsId}
      aria-activedescendant={expanded && hits.length ? `${resultsId}-${hits[current]!.key}` : undefined}
      aria-label={rid ? "Search assets in this report" : "Search EGX tickers or instruments"}
      placeholder={rid ? "Search assets here" : "Search EGX tickers"} value={text}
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
      {loading ? <p role="status">Loading assets…</p> : failed ? <p role="alert">Could not load assets.</p>
        : !hits.length ? <p>{rid ? "No matching assets in this report." : "No matching securities in market snapshot."}</p> : hits.map((s) => {
          const showArabic = !!s.nameAr && s.nameAr !== s.primaryName;
          return (
            <button key={s.key} id={`${resultsId}-${s.key}`} type="button" role="option" tabIndex={-1}
              aria-selected={hits[current]?.key === s.key}
              aria-label={`${s.ticker} · ${s.primaryName}${showArabic ? ` · ${s.nameAr}` : ""}`} onClick={() => pick(s)}>
              <strong>{s.ticker}</strong>
              <span>
                <bdi dir="auto">{s.primaryName}</bdi>
                {showArabic ? <>{" · "}<ArabicName text={s.nameAr} /></> : null}
              </span>
            </button>
          );
        })}
      {allMatches.length > hits.length ? <p role="status">Showing the first {hits.length} of {allMatches.length} matches. Refine your search to find another asset.</p> : null}
    </div> : null}
  </div>;
}
