// The approved Overview's card system (T-052), shared by every destination (T-053): the same gradient layers, glass
// cards, header and proportions, so a page built from these reads as the same dashboard.
import type { ReactNode } from "react";

export type Tone = "blue" | "graph" | "pink" | "copper" | "green" | "lime" | "glass";

/** One card of the bento grid. Gradient tones keep white text in both themes; ``glass`` follows the theme. */
export function BCard({ tone, span, tall, id, title, className = "", children, flow }: {
  tone: Tone; span?: string; tall?: 1 | 2 | 3; id?: string; title?: string; className?: string; children: ReactNode;
  /** Lays the content out top to bottom with the wider gap the Overview's lower cards use. */
  flow?: boolean;
}) {
  const grad = tone !== "glass";
  return (
    <section id={id} aria-labelledby={id && title ? `${id}-t` : undefined} aria-label={!id && title ? title : undefined}
      className={`ob-card ob-${tone} ${span ?? ""} ${tall ? `ob-h${tall}` : ""} ${className}`.replace(/\s+/g, " ").trim()}>
      {grad ? <><div className="ob-g" /><div className="ob-core" /></> : null}
      <div className={`ob-in${flow ? " ob-flow" : ""}`}>{children}</div>
      {grad ? <div className="ob-rim" /> : null}
    </section>
  );
}

/** The card heading the Overview uses: a title (large) or a caption (small capitals), with an optional right side. */
export function BHead({ id, title, cap, side, sub }: { id?: string; title: string; cap?: boolean; side?: ReactNode; sub?: ReactNode }) {
  return (
    <div className="ob-row ob-between ob-wrap">
      <div className="aq-head-l">
        <h2 id={id ? `${id}-t` : undefined} className={cap ? "ob-cap" : "ob-ttl"}>{title}</h2>
        {sub ? <p className="ob-muted ob-sub">{sub}</p> : null}
      </div>
      {side}
    </div>
  );
}

/** A destination's page frame: the Overview's canvas and header (title, a dated subtitle, controls on the right). */
export function BPage({ title, sub, ctrls, children, className = "" }: {
  title: string; sub?: ReactNode; ctrls?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <div className={`ob aq-page ${className}`.trim()}>
      <header className="ob-top">
        <div className="ob-title"><h1>{title}</h1>{sub ? <span>{sub}</span> : null}</div>
        {ctrls ? <div className="ob-ctrls">{ctrls}</div> : null}
      </header>
      {children}
    </div>
  );
}

/** A figure that is not available, with its reason; never a zero. */
export function BNa({ title = "Not available", children, left }: { title?: string; children?: ReactNode; left?: boolean }) {
  return <div className={`ob-na${left ? " ob-na-left" : ""}`}><b>{title}</b>{children ? <span>{children}</span> : null}</div>;
}

/** The section heading used below a page's card grid (same weight as the Overview's lower sections). */
export function BSection({ id, title, children, side }: { id?: string; title: string; children: ReactNode; side?: ReactNode }) {
  return (
    <section className="aq-section" aria-labelledby={id ? `${id}-h` : undefined}>
      <div className="ob-row ob-between ob-wrap aq-section-head">
        <h2 id={id ? `${id}-h` : undefined} className="ob-ttl" style={{ scrollMarginTop: 120 }}>{title}</h2>{side}
      </div>
      {children}
    </section>
  );
}
