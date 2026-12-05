// Small terminal building blocks: a panel body with its context line, context chips, a metric strip and a dense table.
// Status is always words plus a mark, never colour alone.
import type { ReactNode } from "react";
import { ApiError } from "../api";
import { day, stamp } from "../lib";
import type { TMeta } from "../schemas";

const T_PATHS: Record<string, string> = {
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
  max: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  restore: "M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5",
  close: "M6 6l12 12M18 6 6 18",
  plus: "M12 5v14M5 12h14",
  reset: "M4 4v6h6M4.6 15a8 8 0 1 0 1.9-8.3L4 10",
  chat: "M4 5h16v11H9l-5 4z",
  sun: "M12 4V2M12 22v-2M4 12H2M22 12h-2M5 5 3.6 3.6M20.4 20.4 19 19M5 19l-1.4 1.4M20.4 3.6 19 5M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10z",
  moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  book: "M4 4h6a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4zM20 4h-6a3 3 0 0 0-3 3v13a2 2 0 0 1 2-2h7z",
};

/** Terminal tool icons (stroke icons drawn here; decorative unless labelled). */
export function TIcon({ name, size = 16, label }: { name: string; size?: number; label?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round"
      strokeLinejoin="round" role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      <path d={T_PATHS[name] ?? T_PATHS.list} />
    </svg>
  );
}

export type ChipKind ="snap" | "live" | "stage" | "warn" | "bad" | "demo" | "real" | "plain";

export function Chip({ kind = "plain", children, title }: { kind?: ChipKind; children: ReactNode; title?: string }) {
  return <span className={`t-chip ${kind}`} title={title}>{children}</span>;
}

/** The chip that says which stored record a panel shows (the API's context, not a guess). */
export function MetaChip({ meta }: { meta?: TMeta }) {
  if (!meta) return null;
  const r = meta.report;
  switch (meta.context) {
    case "REPORT_SNAPSHOT":
      return <Chip kind="snap" title={r ? `Issued ${stamp(r.issued_at)}` : undefined}>Report snapshot{r ? ` · ${day(r.as_of_session)}` : ""}</Chip>;
    case "STORED_HISTORY":
      return <Chip kind="snap">Stored closes{r ? ` to ${day(r.as_of_session)}` : ""}</Chip>;
    case "LIVE_RECORDS":
      return <Chip kind="live">Your records now</Chip>;
    case "STAGING_DESCRIPTIVE":
      return <Chip kind="stage">Research-only staging</Chip>;
    case "RESEARCH":
      return <Chip>Research records</Chip>;
    case "SYSTEM":
      return <Chip>System, read now</Chip>;
    case "LIBRARY":
      return <Chip>Preserved documents</Chip>;
    default:
      return null;
  }
}

export function Pane({ children, ctx, flush, col, label }: {
  children: ReactNode; ctx?: ReactNode; flush?: boolean; col?: boolean; label?: string;
}) {
  return (
    <div className={`tw${flush ? " flush" : ""}${col ? " col" : ""}`} role="region" aria-label={label}>
      {ctx ? <div className="ctx">{ctx}</div> : null}
      {children}
    </div>
  );
}

export function TEmpty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="t-empty"><div><strong>{title}</strong>{children}</div></div>;
}

export function TLoading({ what = "Loading" }: { what?: string }) {
  return <div className="t-empty" role="status" aria-live="polite">{what}…</div>;
}

export function TError({ error }: { error: unknown }) {
  const msg = error instanceof ApiError ? error.message : error instanceof Error ? error.message : String(error);
  return (
    <div className="t-empty" role="alert">
      <div><strong>This panel could not be shown.</strong>{msg} Other panels still work.</div>
    </div>
  );
}

export function Metrics({ items }: { items: { label: string; value: ReactNode; sub?: ReactNode }[] }) {
  return (
    <dl className="t-metrics">
      {items.map((m) => (
        <div key={m.label}><dt title={m.label}>{m.label}</dt><dd>{m.value}{m.sub ? <> <small>{m.sub}</small></> : null}</dd></div>
      ))}
    </dl>
  );
}

export function Dot({ tone }: { tone: "good" | "warn" | "bad" | "none" }) {
  return <i className={`t-status-dot ${tone}`} aria-hidden="true" />;
}

export interface Col<R> {
  key: string;
  label: string;
  num?: boolean;
  cls?: string;
  render: (r: R) => ReactNode;
}

/** A dense, keyboard-usable table with a sticky header. Selecting a row reports it; it never writes anything. */
export function DTable<R>({ cols, rows, rowKey, onRow, selected, label, empty = "Nothing to show.", maxHeight }: {
  cols: Col<R>[]; rows: R[]; rowKey: (r: R) => string; onRow?: (r: R) => void; selected?: string; label: string;
  empty?: string; maxHeight?: number | string;
}) {
  if (!rows.length) return <p className="dim small" style={{ color: "var(--t-text-3)" }}>{empty}</p>;
  return (
    <div className="dt-wrap" style={maxHeight !== undefined ? { maxHeight } : undefined}
      {...(onRow ? {} : { tabIndex: 0, role: "region", "aria-label": `${label} (scrollable)` })}>
      <table className="dt" aria-label={label}>
        <thead><tr>{cols.map((c) => <th key={c.key} scope="col" className={c.num ? "num" : undefined}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => {
            const k = rowKey(r);
            return (
              <tr key={k} className={onRow ? "clickable" : undefined} aria-selected={onRow ? selected === k : undefined}
                tabIndex={onRow ? 0 : undefined} onClick={onRow ? () => onRow(r) : undefined}
                onKeyDown={onRow ? (e) => {
                  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onRow(r); }
                  else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                    e.preventDefault();
                    const sib = (e.key === "ArrowDown" ? e.currentTarget.nextElementSibling : e.currentTarget.previousElementSibling) as HTMLElement | null;
                    sib?.focus();
                  }
                } : undefined}>
                {cols.map((c) => <td key={c.key} className={[c.num ? "num" : "", c.cls ?? ""].join(" ").trim() || undefined}>{c.render(r)}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
