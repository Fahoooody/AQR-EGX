// Lit Instrument primitives. Presentation only: every value arrives formatted from stored records, and nothing here
// computes a financial number. Missing stays missing, and meaning is never carried by colour alone.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { UNAVAILABLE } from "../lib";
import type { Column } from "../ui";

export type Regime = "recorded" | "simulated" | "research" | "holdout" | "new";
export type Surface = Regime | "system" | "flat";

const REGIME: Record<Regime, { word: string; cls: string }> = {
  recorded: { word: "Recorded", cls: "rec" }, simulated: { word: "Simulated", cls: "sim" }, research: { word: "Research", cls: "sim" },
  holdout: { word: "Holdout", cls: "hold" }, new: { word: "New", cls: "new" },
};
const SURFACE: Record<Surface, string> = {
  recorded: "rec", simulated: "sim", research: "sim", holdout: "hold", new: "new", system: "sys", flat: "flat",
};

export function RegimeTag({ regime }: { regime: Regime }) {
  const r = REGIME[regime];
  return <span className={`l-tag l-tag-${r.cls}`}>{r.word}</span>;
}

/** Marks an example or fixture value. Real figures never carry it. */
export function SyntheticTag() {
  return <span className="l-tag l-tag-plain">Synthetic</span>;
}

export function LitCard({ surface, title, tags, tile, span, children }: {
  surface: Surface; title?: string; tags?: ReactNode; tile?: boolean; span?: 3 | 4 | 5 | 6 | 7 | 8 | 12; children?: ReactNode;
}) {
  const id = useId();
  const cls = ["l-card", `l-r-${SURFACE[surface]}`, tile ? "l-tile" : "", span ? `l-s${span}` : ""].filter(Boolean).join(" ");
  return (
    <section className={cls} aria-labelledby={title ? id : undefined}>
      {title || tags ? (
        <div className="l-chead">
          {title ? <h2 id={id}>{title}</h2> : null}
          {tags ? <div className="l-tags">{tags}</div> : null}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function NotAvailable({ reason }: { reason: string }) {
  return <div className="l-na"><b>{UNAVAILABLE}</b><span>{reason}</span></div>;
}

interface FigureBase {
  label: string;
  /** The window the figure covers, for example "18 Aug 2024 to 18 Aug 2025". */
  period: string;
  /** What the figure is measured on, for example "Out of sample, after modelled fees only". */
  basis: string;
  definition?: string;
  size?: "hero" | "value";
}
/** A figure must state its period and basis, and an absent one must state why: the types refuse anything less. */
export type FigureProps = FigureBase & ({ value: string; unit?: string; reason?: never } | { value: null; reason: string; unit?: never });

export function Figure(p: FigureProps) {
  return (
    <div>
      <div className="l-lab">{p.label}</div>
      {p.value === null || p.value === undefined ? <NotAvailable reason={p.reason ?? "No value was supplied."} /> : (
        <div className={p.size === "hero" ? "l-hero" : "l-val"}>{p.value}{p.unit ? <span className="l-u">{p.unit}</span> : null}</div>
      )}
      <p className="l-figmeta">{p.period} · {p.basis}</p>
      {p.definition ? <p className="l-def">{p.definition}</p> : null}
    </div>
  );
}

export type StatusKind = "ok" | "warn" | "bad" | "info";
const GLYPH: Record<StatusKind, string> = { ok: "✓", warn: "▲", bad: "✕", info: "●" };

export function Status({ kind, children }: { kind: StatusKind; children: ReactNode }) {
  return <span className={`l-st l-st-${kind}`}><i aria-hidden="true">{GLYPH[kind]}</i>{children}</span>;
}

/** Always in the page, never a toast, and never inside a disclosure. */
export function Notice({ kind, lead, children }: { kind: Exclude<StatusKind, "ok">; lead: string; children?: ReactNode }) {
  return (
    <div className={`l-notice l-notice-${kind}`} role={kind === "info" ? "note" : "alert"}>
      <span className="l-notice-g" aria-hidden="true">{GLYPH[kind]}</span>
      <div><strong>{lead}</strong> {children}</div>
    </div>
  );
}

export interface SegmentOption<T extends string> { value: T; label: string; href?: string }

/** A named group of buttons, or of links when an option has an `href`. */
export function Segmented<T extends string>({ label, options, value, onChange }: {
  label: string; options: SegmentOption<T>[]; value: T; onChange?: (v: T) => void;
}) {
  const id = useId();
  return (
    <div>
      <span className="l-ctrl-l" id={id}>{label}</span>
      <div className="l-seg" role="group" aria-labelledby={id}>
        {options.map((o) => o.href ? (
          <a key={o.value} href={o.href} aria-current={o.value === value ? "page" : undefined}>{o.label}</a>
        ) : (
          <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange?.(o.value)}>{o.label}</button>
        ))}
      </div>
    </div>
  );
}

/** Supporting evidence, closed by default. Warnings go in a Notice, never in here. */
export function Evidence({ summary, children }: { summary: string; children: ReactNode }) {
  return (
    <details className="l-ev">
      <summary>{summary}</summary>
      <div className="l-evbody">{children}</div>
    </details>
  );
}

export interface LitColumn<R> extends Pick<Column<R>, "key" | "label" | "num"> {
  render: (r: R) => ReactNode;
  /** A long text column that may wrap. Digits never wrap. */
  wrap?: boolean;
  rowHeader?: boolean;
}

/** A real table with a caption. It takes keyboard focus and shows a hint only when it actually scrolls. */
export function DataTable<R>({ columns, rows, rowKey, caption, empty }: {
  columns: LitColumn<R>[]; rows: R[]; rowKey: (r: R) => string; caption: string; empty: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [scrolls, setScrolls] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const check = () => setScrolls(el.scrollWidth > el.clientWidth);
    check();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(check);
    ro.observe(el);
    return () => ro.disconnect();
  }, [rows, columns]);
  if (!rows.length) return <p className="l-muted l-small">{empty}</p>;
  return (
    <div>
      {scrolls ? <p className="l-hint">Scroll sideways inside this table for more columns.</p> : null}
      <div ref={ref} className="l-tscroll" role="region" aria-label={caption} tabIndex={scrolls ? 0 : undefined}>
        <table className="l-table">
          <caption>{caption}</caption>
          <thead>
            <tr>{columns.map((c) => <th key={c.key} scope="col" className={c.num ? "l-n" : undefined}>{c.label}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={rowKey(r)}>
                {columns.map((c) => c.rowHeader
                  ? <th key={c.key} scope="row">{c.render(r)}</th>
                  : <td key={c.key} className={c.num ? "l-n" : c.wrap ? "l-w" : undefined}>{c.render(r)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** A placeholder in the final layout. It never shows a number. */
export function LitLoading({ what }: { what: string }) {
  return (
    <div>
      <p className="l-sr" role="status">{what}</p>
      <div className="l-dots" aria-hidden="true" />
    </div>
  );
}

export function LitEmpty({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <LitCard surface="system">
      <div className="l-empty">
        <div className="l-val">{title}</div>
        <p className="l-def">{children}</p>
        {action}
      </div>
    </LitCard>
  );
}

export function LitError({ what, reason, onRetry }: { what: string; reason: string; onRetry?: () => void }) {
  return (
    <div className="l-card l-r-sys" role="alert">
      <div className="l-chead"><h2>{what} could not be read</h2><Status kind="bad">Request failed</Status></div>
      <p className="l-def">{reason} Nothing here is shown from memory, so no figure is stale or estimated.</p>
      {onRetry ? <button type="button" className="l-btn l-btn-primary" onClick={onRetry}>Retry</button> : null}
    </div>
  );
}
