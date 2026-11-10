// @vitest-environment jsdom
// T-066: a container that scrolls takes keyboard focus and is a named region; one that does not adds no tab stop.
// jsdom has no layout, so each test sets the sizes the browser would report.
import { act, cleanup, render } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ScrollRegion, useScrolls } from "./scrollRegion";

let size = { sw: 100, cw: 100, sh: 50, ch: 50 };
const observers: (() => void)[] = [];
let observed = new Set<Element>();

beforeEach(() => {
  size = { sw: 100, cw: 100, sh: 50, ch: 50 };
  observers.length = 0;
  observed = new Set();
  for (const [prop, key] of [["scrollWidth", "sw"], ["clientWidth", "cw"], ["scrollHeight", "sh"], ["clientHeight", "ch"]] as const) {
    vi.spyOn(HTMLElement.prototype, prop, "get").mockImplementation(() => size[key]);
  }
  vi.stubGlobal("ResizeObserver", class {
    constructor(cb: () => void) { observers.push(cb); }
    observe(el: Element) { observed.add(el); }
    disconnect() {}
  });
});

/** Like DataTable: renders nothing until its rows arrive, then a container with two children. */
function Late({ show }: { show: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const scrolls = useScrolls(ref);
  return show ? <div ref={ref} data-scrolls={String(scrolls)}><p>a</p><p>b</p></div> : null;
}

describe("useScrolls", () => {
  it("observes an element that first renders later, and every one of its children", () => {
    const { container, rerender } = render(<Late show={false} />);
    expect(observed.size).toBe(0);
    rerender(<Late show />);
    const el = container.firstElementChild as HTMLElement;
    expect(observed.has(el)).toBe(true);
    for (const child of Array.from(el.children)) expect(observed.has(child)).toBe(true);
    expect(el.dataset.scrolls).toBe("false");
    size.sw = 300;
    act(() => observers.forEach((cb) => cb()));
    expect(el.dataset.scrolls).toBe("true");
  });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

const region = (c: HTMLElement) => c.firstElementChild as HTMLElement;

describe("ScrollRegion", () => {
  it("adds no tab stop, role or name while nothing overflows", () => {
    const { container } = render(<ScrollRegion className="table-wrap" label="Holdings"><table /></ScrollRegion>);
    const el = region(container);
    expect(el.className).toBe("table-wrap");
    expect(el.hasAttribute("tabindex")).toBe(false);
    expect(el.hasAttribute("role")).toBe(false);
    expect(el.hasAttribute("aria-label")).toBe(false);
  });

  it("is focusable and a region named by its label when it scrolls sideways", () => {
    size.sw = 300;
    const { container } = render(<ScrollRegion label="Forecast by horizon"><table /></ScrollRegion>);
    const el = region(container);
    expect(el.getAttribute("tabindex")).toBe("0");
    expect(el.getAttribute("role")).toBe("region");
    expect(el.getAttribute("aria-label")).toBe("Forecast by horizon");
  });

  it("counts vertical overflow too (a table with a maximum height)", () => {
    size.sh = 400;
    const { container } = render(<ScrollRegion label="Values"><table /></ScrollRegion>);
    expect(region(container).getAttribute("tabindex")).toBe("0");
  });

  it("without a label, is named by the heading of the section it sits in", () => {
    size.sw = 300;
    const { container } = render(
      <section aria-labelledby="sys-fresh"><h2 id="sys-fresh">Price freshness by security</h2><ScrollRegion><table /></ScrollRegion></section>);
    const el = container.querySelector("section > div") as HTMLElement;
    expect(el.getAttribute("role")).toBe("region");
    expect(el.getAttribute("aria-labelledby")).toBe("sys-fresh");
    expect(el.hasAttribute("aria-label")).toBe(false);
  });

  it("without a label or a section, is focusable but not announced as a region", () => {
    size.sw = 300;
    const { container } = render(<ScrollRegion><table /></ScrollRegion>);
    const el = region(container);
    expect(el.getAttribute("tabindex")).toBe("0");
    expect(el.hasAttribute("role")).toBe(false);
  });

  it("rechecks when its size changes: gains and loses the tab stop", () => {
    const { container } = render(<ScrollRegion label="Holdings"><table /></ScrollRegion>);
    const el = region(container);
    expect(el.hasAttribute("tabindex")).toBe(false);
    size.sw = 300;
    act(() => observers.forEach((cb) => cb()));
    expect(el.getAttribute("tabindex")).toBe("0");
    size.sw = 100;
    act(() => observers.forEach((cb) => cb()));
    expect(el.hasAttribute("tabindex")).toBe(false);
  });

  it("ignores a one-pixel rounding difference", () => {
    size.sw = 101;
    const { container } = render(<ScrollRegion label="Holdings"><table /></ScrollRegion>);
    expect(region(container).hasAttribute("tabindex")).toBe(false);
  });
});
