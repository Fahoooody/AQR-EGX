// T-066: containers that may scroll (wide tables on a phone, workspace panels). While one actually scrolls it takes
// keyboard focus, so arrow keys can scroll it, and it is a named region; while it does not, it adds no tab stop.
// WCAG 2.1.1 (keyboard); axe `scrollable-region-focusable`. The first use of this pattern was lit/primitives DataTable.
import { useEffect, useLayoutEffect, useState, useRef, type CSSProperties, type ReactNode, type RefObject } from "react";

/** True while the element can scroll on either axis. Rechecked after every render and whenever the element or its
 *  first child changes size (rows arriving, a <details> opening, the window narrowing). */
export function useScrolls(ref: RefObject<HTMLElement | null>): boolean {
  const [scrolls, setScrolls] = useState(false);
  const check = useRef(() => {});
  check.current = () => {
    const el = ref.current;
    setScrolls(!!el && (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1));
  };
  useLayoutEffect(() => check.current());
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => check.current());
    ro.observe(el);
    if (el.firstElementChild) ro.observe(el.firstElementChild);
    return () => ro.disconnect();
  }, [ref]);
  return scrolls;
}

/** A container that may scroll. Its name is `label`, else the heading of the section it sits in; without either it is
 *  still focusable while it scrolls but is not announced as a region. */
export function ScrollRegion({ label, className, style, children }: {
  label?: string; className?: string; style?: CSSProperties; children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const scrolls = useScrolls(ref);
  const [heading, setHeading] = useState<string>();
  useLayoutEffect(() => {
    if (!label) setHeading(ref.current?.closest("section[aria-labelledby]")?.getAttribute("aria-labelledby") || undefined);
  }, [label]);
  const named = scrolls && (!!label || !!heading);
  return (
    <div ref={ref} className={className} style={style} tabIndex={scrolls ? 0 : undefined}
      role={named ? "region" : undefined} aria-label={named && label ? label : undefined}
      aria-labelledby={named && !label ? heading : undefined}>
      {children}
    </div>
  );
}
