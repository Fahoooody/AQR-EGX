import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api } from "../api";
import { num, type UrlState } from "../lib";
import type { TAerEventRow, TAerNewsRow, TAerQuoteRow } from "../schemas";
import { Empty, ErrorBox, Loading, Note } from "../ui";
import "./aer.css";

type Segment = "All" | "Portfolio" | "Watchlist";
type SentimentFilter = "All" | "Bullish" | "Bearish" | "Neutral";
type SortCol = "ticker" | "name" | "sector" | "close" | "change_pct" | "div_yield" | "pe_ttm" | "market_cap" | "volume";

interface AerPageProps {
  mode: "demo" | "real";
  url: UrlState;
  go: (patch: Partial<UrlState>, push?: boolean) => void;
  theme: string;
}

function cairoTodayIso(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Africa/Cairo",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

function countdownBadge(eventDate: string | null | undefined, todayIso: string): { label: string; cls: string } {
  if (!eventDate) return { label: "TBD", cls: "aer-pill-neut" };
  const t0 = Date.parse(`${todayIso}T00:00:00Z`);
  const t1 = Date.parse(`${eventDate.slice(0, 10)}T00:00:00Z`);
  if (!Number.isFinite(t0) || !Number.isFinite(t1)) return { label: eventDate, cls: "aer-pill-neut" };
  const days = Math.round((t1 - t0) / 86_400_000);
  if (days === 0) return { label: "Today", cls: "aer-pill-mat" };
  if (days > 0) return { label: `In ${days}d`, cls: "aer-pill-dist" };
  return { label: `${Math.abs(days)}d ago`, cls: "aer-pill-neut" };
}

function formatCairoTimestamp(iso: string | null | undefined): string {
  if (!iso) return "Not synced yet";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Africa/Cairo",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(d) + " Cairo";
}

function filterRows<T extends { ticker?: string | null }>(rows: T[], segment: Segment, wanted: Set<string>): T[] {
  if (segment === "All") return rows;
  if (!wanted.size) return [];
  return rows.filter((r) => r.ticker && wanted.has(r.ticker.toUpperCase()));
}

export function AerPage({ mode }: AerPageProps) {
  const queryClient = useQueryClient();
  const [segment, setSegment] = useState<Segment>("All");
  const [includeRecent, setIncludeRecent] = useState(false);
  const [materialOnly, setMaterialOnly] = useState(false);
  const [sentimentFilter, setSentimentFilter] = useState<SentimentFilter>("All");
  const [search, setSearch] = useState("");
  const [sortCol, setSortCol] = useState<SortCol>("market_cap");
  const [sortAsc, setSortAsc] = useState(false);

  const aerQuery = useQuery({
    queryKey: ["aer"],
    queryFn: api.aerOverview,
  });

  const syncMut = useMutation({
    mutationFn: () => api.aerSync({}),
    onSuccess: (res) => {
      if (res.data.ok) {
        void queryClient.invalidateQueries({ queryKey: ["aer"] });
      }
    },
  });

  const d = aerQuery.data?.data;
  const portfolioSet = useMemo(() => new Set((d?.holdings.portfolio ?? []).map((t) => t.toUpperCase())), [d]);
  const watchlistSet = useMemo(() => new Set((d?.holdings.watchlist ?? []).map((t) => t.toUpperCase())), [d]);
  const activeSet = segment === "Portfolio" ? portfolioSet : watchlistSet;
  const todayIso = useMemo(() => cairoTodayIso(), []);

  const quotes = useMemo(() => filterRows<TAerQuoteRow>(d?.quotes ?? [], segment, activeSet), [d, segment, activeSet]);
  const eventsAll = useMemo(() => filterRows<TAerEventRow>(d?.events ?? [], segment, activeSet), [d, segment, activeSet]);
  const newsAll = useMemo(() => filterRows<TAerNewsRow>(d?.news ?? [], segment, activeSet), [d, segment, activeSet]);

  const upcomingEvents = useMemo(
    () => eventsAll.filter((ev) => !ev.event_date || ev.event_date >= todayIso),
    [eventsAll, todayIso],
  );
  const shownEvents = includeRecent ? eventsAll : upcomingEvents;

  const shownNews = useMemo(() => {
    return newsAll.filter((item) => {
      if (materialOnly && !item.is_material) return false;
      if (sentimentFilter !== "All" && item.sentiment !== sentimentFilter) return false;
      return true;
    });
  }, [newsAll, materialOnly, sentimentFilter]);

  const sortedQuotes = useMemo(() => {
    const q = search.trim().toUpperCase();
    const filtered = q
      ? quotes.filter(
          (row) =>
            row.ticker.toUpperCase().includes(q) ||
            row.name.toUpperCase().includes(q) ||
            (row.sector ?? "").toUpperCase().includes(q),
        )
      : quotes;

    const dir = sortAsc ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const av = a[sortCol];
      const bv = b[sortCol];
      if (av === null || av === undefined) return 1;
      if (bv === null || bv === undefined) return -1;
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * dir;
      return String(av).localeCompare(String(bv)) * dir;
    });
  }, [quotes, search, sortCol, sortAsc]);

  const avgChg = useMemo(() => {
    const vals = quotes.map((q) => q.change_pct).filter((v): v is number => v !== null && Number.isFinite(v));
    if (!vals.length) return null;
    return vals.reduce((acc, v) => acc + v, 0) / vals.length;
  }, [quotes]);

  const toggleSort = (col: SortCol) => {
    if (sortCol === col) {
      setSortAsc((prev) => !prev);
    } else {
      setSortCol(col);
      setSortAsc(col === "ticker" || col === "name" || col === "sector");
    }
  };

  if (aerQuery.isLoading) return <Loading what="Loading AER terminal" />;
  if (aerQuery.error) return <ErrorBox error={aerQuery.error} onRetry={() => void aerQuery.refetch()} />;

  const holdingsSourceLabel =
    d?.holdings.portfolio_source === "aqr_portfolio"
      ? "Portfolio linked to live AQR-EGX holdings"
      : "Portfolio loaded from aer/config/holdings.json";

  const matCount = newsAll.filter((n) => n.is_material).length;
  const nextEventDate = upcomingEvents[0]?.event_date ?? "None scheduled";

  return (
    <div className="ob aq-page aer-page">
      <div className="aer-hero">
        <div>
          <h1 style={{ margin: 0, fontSize: "1.45rem" }}>AER Live &middot; Egyptian Equities Research</h1>
          <div className="aer-hero-meta">
            <span className="aer-pill aer-pill-neut">{d?.admission ?? "RESEARCH_ONLY"}</span>
            <span>DuckDB read-only</span>
            <span>&middot;</span>
            <span>Deterministic EGP accounting</span>
            <span>&middot;</span>
            <span>{holdingsSourceLabel}</span>
            <span>&middot;</span>
            <span>Updated {formatCairoTimestamp(d?.updated_at)}</span>
          </div>
        </div>
        <div className="aer-actions">
          <button
            type="button"
            className="btn"
            onClick={() => void queryClient.invalidateQueries({ queryKey: ["aer"] })}
          >
            Refresh view
          </button>
          <button
            type="button"
            className="btn primary"
            disabled={mode !== "real" || syncMut.isPending}
            title={mode !== "real" ? "Live AER sync is refused in demo mode." : "Run aer/pipeline/sync.py"}
            onClick={() => syncMut.mutate()}
          >
            {syncMut.isPending ? "Syncing live data…" : "Sync live data"}
          </button>
        </div>
      </div>

      {syncMut.data ? (
        <Note tone={syncMut.data.data.ok ? "good" : "warn"}>
          {syncMut.data.data.message}
        </Note>
      ) : null}
      {syncMut.error ? <ErrorBox error={syncMut.error} /> : null}

      {!d || d.status !== "AVAILABLE" ? (
        <Empty title={mode === "demo" ? "AER Live unavailable in demo mode" : "AER DuckDB snapshot not populated yet"} icon="stock">
          {mode === "demo"
            ? "Switch to real mode to inspect live EGX quotes, upcoming dividend events, and Mubasher/EGX disclosures."
            : "Click Sync live data above or run python -m pipeline.sync inside aer/ to populate data/aer.duckdb."}
        </Empty>
      ) : (
        <>
          <div className="aer-seg" role="group" aria-label="Universe filter">
            {(
              [
                ["All", d.quotes.length],
                ["Portfolio", portfolioSet.size],
                ["Watchlist", watchlistSet.size],
              ] as [Segment, number][]
            ).map(([seg, count]) => (
              <button
                key={seg}
                type="button"
                className="aer-seg-btn"
                aria-pressed={segment === seg}
                onClick={() => setSegment(seg)}
              >
                {seg} ({count})
              </button>
            ))}
          </div>

          <div className="aer-kpis">
            <div className="aer-kpi">
              <div className="aer-kpi-label">Equities ({segment})</div>
              <div className="aer-kpi-val">{quotes.length}</div>
              <div className="aer-kpi-sub">EGX listed</div>
            </div>
            <div className="aer-kpi">
              <div className="aer-kpi-label">Avg 24h Move</div>
              <div
                className={`aer-kpi-val ${
                  avgChg === null ? "" : avgChg > 0 ? "aer-pos" : avgChg < 0 ? "aer-neg" : ""
                }`}
              >
                {avgChg === null ? "—" : `${avgChg >= 0 ? "+" : ""}${avgChg.toFixed(2)}%`}
              </div>
              <div className="aer-kpi-sub">Equal-weight mean</div>
            </div>
            <div className="aer-kpi">
              <div className="aer-kpi-label">Upcoming Events</div>
              <div className="aer-kpi-val">{upcomingEvents.length}</div>
              <div className="aer-kpi-sub">Next: {nextEventDate}</div>
            </div>
            <div className="aer-kpi">
              <div className="aer-kpi-label">Classified News</div>
              <div className="aer-kpi-val">{newsAll.length}</div>
              <div className="aer-kpi-sub">{matCount} material</div>
            </div>
          </div>

          <section aria-label="Upcoming events">
            <div className="aer-sec-head">
              <h2 style={{ margin: 0, fontSize: "1.12rem" }}>Upcoming events</h2>
              <label style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem", fontSize: "0.86rem" }}>
                <input
                  type="checkbox"
                  checked={includeRecent}
                  onChange={(e) => setIncludeRecent(e.target.checked)}
                />
                Include recent (14d)
              </label>
            </div>
            {!shownEvents.length ? (
              <p className="ob-muted">No upcoming corporate dividend events recorded yet for this filter.</p>
            ) : (
              <div className="aer-events-grid" style={{ marginTop: "0.65rem" }}>
                {shownEvents.map((ev) => {
                  const lowType = ev.event_type.toLowerCase();
                  const typeCls = lowType.includes("dist")
                    ? "aer-pill-dist"
                    : lowType.includes("rec")
                      ? "aer-pill-record"
                      : "aer-pill-ex";
                  const cd = countdownBadge(ev.event_date, todayIso);
                  return (
                    <article key={ev.event_id} className="aer-card">
                      <div className="aer-pills">
                        <span className={`aer-pill ${typeCls}`}>{ev.event_type}</span>
                        <span className="aer-pill aer-pill-ticker">{ev.ticker}</span>
                        <span className={`aer-pill ${cd.cls}`}>{cd.label}</span>
                        <strong>{ev.amount_egp ? `EGP ${ev.amount_egp}` : "Amount TBD"}</strong>
                        <a className="aer-note-link" href={ev.obsidian_uri}>
                          Open note &#8599;
                        </a>
                      </div>
                      <div style={{ fontWeight: 600 }}>
                        {ev.company_name} &middot; {ev.event_date ?? "Date TBD"}
                      </div>
                      {ev.notes ? <div className="ob-muted" style={{ fontSize: "0.84rem" }}>{ev.notes}</div> : null}
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          <section aria-label="News">
            <div className="aer-sec-head">
              <h2 style={{ margin: 0, fontSize: "1.12rem" }}>News</h2>
              <div className="aer-actions">
                <label style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem", fontSize: "0.86rem" }}>
                  <input
                    type="checkbox"
                    checked={materialOnly}
                    onChange={(e) => setMaterialOnly(e.target.checked)}
                  />
                  Material only
                </label>
                <div className="seg" role="group" aria-label="Sentiment filter">
                  {(["All", "Bullish", "Bearish", "Neutral"] as SentimentFilter[]).map((s) => (
                    <button
                      key={s}
                      type="button"
                      aria-pressed={sentimentFilter === s}
                      onClick={() => setSentimentFilter(s)}
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            {!shownNews.length ? (
              <p className="ob-muted">No news items match the active filter.</p>
            ) : (
              <div className="aer-news-list" style={{ marginTop: "0.65rem" }}>
                {shownNews.map((item) => {
                  const sentCls =
                    item.sentiment === "Bullish"
                      ? "aer-pill-bull"
                      : item.sentiment === "Bearish"
                        ? "aer-pill-bear"
                        : "aer-pill-neut";
                  return (
                    <article key={item.article_hash} className="aer-card">
                      <div className="aer-pills">
                        <span className={`aer-pill ${sentCls}`}>{item.sentiment}</span>
                        {item.ticker ? <span className="aer-pill aer-pill-ticker">{item.ticker}</span> : null}
                        {item.is_material ? <span className="aer-pill aer-pill-mat">Material</span> : null}
                        <span className="ob-muted" style={{ fontSize: "0.8rem" }}>
                          {item.source} &middot; {formatCairoTimestamp(item.published_at)}
                        </span>
                        {item.obsidian_uri ? (
                          <a className="aer-note-link" href={item.obsidian_uri}>
                            Open note &#8599;
                          </a>
                        ) : null}
                      </div>
                      <a
                        className="aer-news-headline"
                        href={item.url || "#"}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        {item.headline}
                      </a>
                      {item.takeaway ? (
                        <div className="ob-muted" style={{ fontSize: "0.88rem" }}>
                          {item.takeaway}
                        </div>
                      ) : null}
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          <section aria-label="Stocks">
            <div className="aer-sec-head" style={{ marginBottom: "0.65rem" }}>
              <h2 style={{ margin: 0, fontSize: "1.12rem" }}>Stocks</h2>
              <input
                type="search"
                aria-label="Search EGX stocks"
                placeholder="Search ticker, company, or sector..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={{ minWidth: "260px" }}
              />
            </div>
            {!sortedQuotes.length ? (
              <p className="ob-muted">No equities match the active filter.</p>
            ) : (
              <div className="aer-table-wrap">
                <table className="aer-table">
                  <thead>
                    <tr>
                      {(
                        [
                          ["ticker", "Ticker"],
                          ["name", "Company"],
                          ["sector", "Sector"],
                          ["close", "Price (EGP)"],
                          ["change_pct", "24h %"],
                          ["div_yield", "Div Yield %"],
                          ["pe_ttm", "P/E (TTM)"],
                          ["market_cap", "Mkt Cap (EGP B)"],
                          ["volume", "Volume"],
                        ] as [SortCol, string][]
                      ).map(([col, label]) => (
                        <th
                          key={col}
                          className={
                            col === "ticker" || col === "name" || col === "sector" ? undefined : "aer-num"
                          }
                        >
                          <button type="button" className="aer-sort-btn" onClick={() => toggleSort(col)}>
                            {label} {sortCol === col ? (sortAsc ? "▲" : "▼") : ""}
                          </button>
                        </th>
                      ))}
                      <th>Research Note</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedQuotes.map((q) => (
                      <tr key={q.ticker}>
                        <td><span className="aer-pill aer-pill-ticker">{q.ticker}</span></td>
                        <td>{q.name}</td>
                        <td className="ob-muted">{q.sector ?? "—"}</td>
                        <td className="aer-num">{q.close !== null ? num(q.close, 2) : "—"}</td>
                        <td
                          className={`aer-num ${
                            q.change_pct === null ? "" : q.change_pct > 0 ? "aer-pos" : q.change_pct < 0 ? "aer-neg" : ""
                          }`}
                        >
                          {q.change_pct !== null ? `${q.change_pct >= 0 ? "+" : ""}${q.change_pct.toFixed(2)}%` : "—"}
                        </td>
                        <td className="aer-num">{q.div_yield !== null ? `${q.div_yield.toFixed(2)}%` : "—"}</td>
                        <td className="aer-num">{q.pe_ttm !== null ? q.pe_ttm.toFixed(2) : "—"}</td>
                        <td className="aer-num">{q.market_cap !== null ? (q.market_cap / 1e9).toFixed(2) : "—"}</td>
                        <td className="aer-num">{q.volume !== null ? num(q.volume, 0) : "—"}</td>
                        <td>
                          <a className="aer-note-link" href={q.obsidian_uri}>
                            Open in Obsidian
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
