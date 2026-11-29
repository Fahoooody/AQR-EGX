// Shared interface pieces. Status is always icon + words (never colour alone); text from the services is rendered as text.
import { Component, type ErrorInfo, type ReactNode } from "react";
import { ApiError } from "./api";
import type { TMeta, TPlain } from "./schemas";
import { day, stamp } from "./lib";
import { ScrollRegion } from "./scrollRegion";

type Tone = "good" | "warn" | "bad" | "neutral" | "info";

const PATHS: Record<string, string> = {
  search: "M21 21l-5-5M10.5 3a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15z",
  sparkle: "M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5zM20 2v4M18 4h4",
  arrow: "M5 12h14M13 6l6 6-6 6",
  overview: "M3 3h8v8H3zM13 3h8v5h-8zM13 10h8v11h-8zM3 13h8v8H3z",
  stock: "M3 17l5-5 4 4 8-9M14 7h6v6",
  wallet: "M3 7h18v12H3zM16 13h2M3 7l2-3h12l2 3",
  flask: "M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3",
  server: "M4 4h16v6H4zM4 14h16v6H4zM8 7h.01M8 17h.01",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  info: "M12 8h.01M11 12h1v5h1M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z",
  warn: "M12 9v4M12 17h.01M10.3 3.9 2 18a2 2 0 0 0 1.7 3h16.6a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  check: "M20 6 9 17l-5-5",
  block: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM5.6 5.6l12.8 12.8",
  pause: "M10 9v6M14 9v6M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z",
  link: "M14 3h7v7M10 14 21 3M19 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5",
  sun: "M12 4V2M12 22v-2M4 12H2M22 12h-2M5 5 3.6 3.6M20.4 20.4 19 19M5 19l-1.4 1.4M20.4 3.6 19 5M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10z",
  moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z",
  doc: "M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6M8 13h8M8 17h6",
};

export function Icon({ name, size = 18, label }: { name: keyof typeof PATHS | string; size?: number; label?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" role={label ? "img" : undefined} aria-label={label}
      aria-hidden={label ? undefined : true}>
      <path d={PATHS[name] ?? PATHS.info} />
    </svg>
  );
}

const TONE_ICON: Record<Tone, string> = { good: "check", warn: "warn", bad: "block", neutral: "info", info: "info" };

export function Pill({ tone, children, icon }: { tone: Tone; children: ReactNode; icon?: string }) {
  return (
    <span className={`pill ${tone}`}>
      <Icon name={icon ?? TONE_ICON[tone]} size={13} />
      {children}
    </span>
  );
}

export function Note({ tone, children, icon }: { tone: Tone | "order"; children: ReactNode; icon?: string }) {
  const t = tone === "order" ? "info" : tone;
  return (
    <div className={`note ${tone}`} role={tone === "bad" || tone === "warn" ? "alert" : "note"}>
      <Icon name={icon ?? TONE_ICON[t]} />
      <div>{children}</div>
    </div>
  );
}

export function Tile({ label, value, help }: { label: string; value: ReactNode; help?: string }) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className="tile-value">{value}</div>
      {help ? <div className="tile-help">{help}</div> : null}
    </div>
  );
}

export function Section({ title, children, actions, id }: { title: string; children: ReactNode; actions?: ReactNode; id?: string }) {
  return (
    <section className="stack" aria-labelledby={id} style={{ gap: 10 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 id={id} style={{ margin: 0 }}>{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  );
}

export function Empty({ title, children, icon = "info" }: { title: string; children?: ReactNode; icon?: string }) {
  return (
    <div className="card empty">
      <Icon name={icon} size={26} />
      <h3>{title}</h3>
      {children ? <p className="small">{children}</p> : null}
    </div>
  );
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return <p className="muted" role="status" aria-live="polite">{what}…</p>;
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof ApiError ? error.message : error instanceof Error ? error.message : String(error);
  return (
    <Note tone="bad">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center", gap: 10 }}>
        <span><strong>This part could not be shown.</strong> {msg} Other pages still work.</span>
        {onRetry ? <button type="button" className="btn small" onClick={onRetry}>Retry</button> : null}
      </div>
    </Note>
  );
}

export function PlainList({ items, max, showCategory = true }: { items: TPlain[]; max?: number; showCategory?: boolean }) {
  const shown = max ? items.slice(0, max) : items;
  if (!shown.length) return null;
  return (
    <ul className="points">
      {shown.map((p, i) => (
        <li key={i} title={p.raw}>
          {showCategory && p.category ? <span className="cat">{p.category}</span> : null}
          {p.text}
        </li>
      ))}
    </ul>
  );
}

export interface Column<R> {
  key: string;
  label: string;
  num?: boolean;
  render?: (r: R) => ReactNode;
  hidePhone?: boolean;
}

export function Table<R>({ columns, rows, rowKey, onRow, selected, caption, empty = "Nothing to show." }: {
  columns: Column<R>[]; rows: R[]; rowKey: (r: R) => string; onRow?: (r: R) => void; selected?: string;
  caption?: string; empty?: string;
}) {
  if (!rows.length) return <p className="muted small">{empty}</p>;
  return (
    <ScrollRegion className="table-wrap" label={caption}>
      <table>
        {caption ? <caption className="tiny" style={{ textAlign: "left", padding: "6px 12px" }}>{caption}</caption> : null}
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={[c.num ? "num" : "", c.hidePhone ? "hide-phone" : ""].join(" ")}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const k = rowKey(r);
            return (
              <tr key={k} className={onRow ? "clickable" : undefined} aria-selected={selected === k ? true : undefined}
                tabIndex={onRow ? 0 : undefined} onClick={onRow ? () => onRow(r) : undefined}
                onKeyDown={onRow ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onRow(r); } } : undefined}>
                {columns.map((c) => (
                  <td key={c.key} className={[c.num ? "num" : "", c.hidePhone ? "hide-phone" : ""].join(" ")}>
                    {c.render ? c.render(r) : String((r as Record<string, unknown>)[c.key] ?? "")}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </ScrollRegion>
  );
}

export function ActionBadge({ action, label }: { action: string; label: string }) {
  const tone: Tone = action === "BUY" ? "good" : ["SELL", "REDUCE", "AVOID"].includes(action) ? "warn"
    : action === "ABSTAIN" ? "neutral" : "info";
  return <Pill tone={tone} icon={action === "ABSTAIN" ? "block" : undefined}>{label}</Pill>;
}

export function PriceStatus({ status }: { status: "CURRENT" | "STALE" | "NONE" }) {
  if (status === "CURRENT") return <Pill tone="good">Current price</Pill>;
  if (status === "STALE") return <Pill tone="warn">Old price</Pill>;
  return <Pill tone="neutral" icon="block">No price</Pill>;
}

export function ArabicName({ text }: { text: string | null }) {
  if (!text) return null;
  return <span className="ar" lang="ar" dir="rtl">{text}</span>;
}

/** Says which stored record a view shows, so report snapshots and live records are never confused. */
export function ContextLine({ meta }: { meta: TMeta }) {
  const r = meta.report;
  const ctx: Record<string, string> = {
    REPORT_SNAPSHOT: r ? `As stored in the daily report for ${day(r.as_of_session)} (issued ${stamp(r.issued_at)})`
      : "As stored in the daily reports",
    STORED_HISTORY: r ? `Stored price history up to ${day(r.as_of_session)}, the report's session` : "Stored price history",
    LIVE_RECORDS: "Your records as they are now",
    RESEARCH: "Research records", SYSTEM: "System records, read now", STAGING_DESCRIPTIVE: "Research-only staging data",
    LIBRARY: "Preserved source documents", SESSION: "", PREFERENCES: "Saved interface layout",
    MARKET_DATA: "Collected market information, read now",
  };
  return (
    <p className="tiny" style={{ margin: 0 }}>
      {ctx[meta.context]}
      {r && !r.is_latest ? " · an older report: its suggestions may be out of date" : ""}
      {meta.notes.length ? ` · ${meta.notes.join(" ")}` : ""}
    </p>
  );
}

/** A source's address as recorded, shown as text and never as a link: the interface never opens or fetches provider
 * addresses. A name, when given, is shown beside it. */
export function SourceAddress({ href, name }: { href: string; name?: ReactNode }) {
  return (
    <span>
      {name ? <>{name} </> : null}
      <code style={{ wordBreak: "break-all" }} title="Address as recorded (not a link)">{href}</code>
    </span>
  );
}

/** Catches unexpected runtime or lazy-chunk load errors inside views so the page offers recovery instead of a blank screen. */
type ErrorBoundaryProps = { children: ReactNode; onReset?: () => void; resetKey?: string };

export class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  { error: Error | null }
> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error): { error: Error } {
    return { error };
  }

  componentDidUpdate(prevProps: Readonly<ErrorBoundaryProps>) {
    if (this.state.error !== null && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Kept explicit cleanly in UI state rather than silently swallowing.
  }

  render() {
    if (this.state.error) {
      return (
        <div className="ob aq-page">
          <Note tone="bad" icon="warn">
            <strong>This screen encountered an unexpected error.</strong>{" "}
            <span>{this.state.error.message || "Unexpected rendering failure."}</span>
            <div className="row" style={{ marginTop: 10, gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn primary"
                onClick={() => {
                  this.setState({ error: null });
                  this.props.onReset?.();
                }}
              >
                Try again
              </button>
              <button type="button" className="btn" onClick={() => window.location.reload()}>
                Reload page
              </button>
            </div>
          </Note>
        </div>
      );
    }
    return this.props.children;
  }
}
