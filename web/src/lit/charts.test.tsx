// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PillBars, ScrubChart, seriesPaths, TickGauge } from "./charts";

afterEach(cleanup);
const fmt = (v: number) => v.toFixed(2);
const X = ["1 Sep", "2 Sep", "3 Sep", "4 Sep"];

describe("seriesPaths", () => {
  const go = (values: (number | null)[]) => seriesPaths(values, (i) => i * 10, (v) => v);

  it("draws one run when nothing is missing", () => {
    expect(go([1, 2, 3])).toEqual({ lines: ["M 0.00 1.00 L 10.00 2.00 L 20.00 3.00"], dots: [] });
  });

  it("breaks the line at a gap instead of bridging it or drawing zero", () => {
    const p = go([1, 2, null, 4, 5]);
    expect(p.lines).toEqual(["M 0.00 1.00 L 10.00 2.00", "M 30.00 4.00 L 40.00 5.00"]);
    expect(p.lines.join(" ")).not.toContain("20.00");
  });

  it("draws an isolated point as a dot", () => {
    expect(go([null, 2, null])).toEqual({ lines: [], dots: ["M 10.00 2.00 h 0"] });
  });

  it("treats NaN as missing", () => {
    expect(go([Number.NaN, 2, 3]).lines).toEqual(["M 10.00 2.00 L 20.00 3.00"]);
  });
});

describe("ScrubChart", () => {
  const chart = (values: (number | null)[]) => (
    <ScrubChart label="Growth" x={X} format={fmt} missingReason="No series was stored." series={[{ name: "Strategy", values, tone: "line" }]} />
  );

  it("reads the latest value without any hover", () => {
    const { container } = render(chart([1, 2, 3, 4]));
    expect(container.querySelector(".l-readout")?.textContent).toBe("4 Sep · Strategy 4.00");
    expect(container.querySelector(".l-tip")).toBeNull();
  });

  it("moves by keyboard and reports through the slider", () => {
    render(chart([1, 2, 3, 4]));
    const s = screen.getByRole("slider", { name: "Growth" });
    fireEvent.keyDown(s, { key: "ArrowLeft" });
    expect(s.getAttribute("aria-valuenow")).toBe("2");
    expect(s.getAttribute("aria-valuetext")).toBe("3 Sep: Strategy 3.00");
    fireEvent.keyDown(s, { key: "Home" });
    expect(s.getAttribute("aria-valuenow")).toBe("0");
    fireEvent.keyDown(s, { key: "ArrowLeft" });
    expect(s.getAttribute("aria-valuenow")).toBe("0");
    fireEvent.keyDown(s, { key: "End" });
    expect(s.getAttribute("aria-valuenow")).toBe("3");
  });

  it("shows the tooltip while scrubbing and closes it with Escape", () => {
    const { container } = render(chart([1, 2, 3, 4]));
    const s = screen.getByRole("slider");
    fireEvent.keyDown(s, { key: "ArrowLeft" });
    expect(container.querySelector(".l-tip")?.textContent).toContain("3 Sep");
    fireEvent.keyDown(s, { key: "Escape" });
    expect(container.querySelector(".l-tip")).toBeNull();
  });

  it("maps pointer position to a session", () => {
    render(chart([1, 2, 3, 4]));
    const s = screen.getByRole("slider");
    vi.spyOn(s, "getBoundingClientRect").mockReturnValue({ left: 100, width: 300 } as DOMRect);
    fireEvent.pointerDown(s, { clientX: 200 });
    expect(s.getAttribute("aria-valuenow")).toBe("1");
  });

  it("says a missing session is not available, never zero", () => {
    const { container } = render(chart([1, 2, 3, null]));
    expect(container.querySelector(".l-readout")?.textContent).toBe("4 Sep · Strategy Not available");
    expect(screen.getByRole("slider").getAttribute("aria-valuetext")).toBe("4 Sep: Strategy Not available");
  });

  it("states why nothing is drawn when every value is missing", () => {
    render(chart([null, null, null, null]));
    expect(screen.getByText("No series was stored.")).toBeTruthy();
    expect(screen.queryByRole("slider")).toBeNull();
  });

  it("includes zero in the scale only when asked", () => {
    const path = (zeroBased: boolean) => {
      const { container, unmount } = render(<ScrubChart label="G" x={["a", "b"]} format={fmt} missingReason="r" zeroBased={zeroBased} height={100} series={[{ name: "S", values: [50, 100], tone: "a" }]} />);
      const d = container.querySelector("[data-mark=line]")?.getAttribute("d");
      unmount();
      return d;
    };
    expect(path(false)).toBe("M 0.00 92.00 L 1000.00 8.00");
    expect(path(true)).toBe("M 0.00 50.00 L 1000.00 8.00");
  });

  it("gives two series a legend", () => {
    const { container } = render(<ScrubChart label="G" x={["a"]} format={fmt} missingReason="r" series={[{ name: "A", values: [1], tone: "a" }, { name: "B", values: [2], tone: "b" }]} />);
    expect(container.querySelector(".l-legend")?.textContent).toBe("AB");
  });
});

describe("TickGauge", () => {
  const lit = (c: HTMLElement) => c.querySelectorAll("[data-lit=true]").length;

  it("lights ticks in proportion to a probability", () => {
    const { container } = render(<TickGauge label="DSR" ticks={50} value={0.5} />);
    expect(lit(container)).toBe(26);
  });

  it("lights nothing for a missing or impossible value", () => {
    const a = render(<TickGauge label="A" value={null} />);
    expect(lit(a.container)).toBe(0);
    const b = render(<TickGauge label="B" value={1.4} />);
    expect(lit(b.container)).toBe(0);
  });

  it("marks one requirement tick", () => {
    const { container } = render(<TickGauge label="DSR" ticks={50} value={0.5} requirement={0.9} />);
    expect(container.querySelectorAll(".l-gauge-req")).toHaveLength(1);
  });

  it("does not light past the end of an incomplete composition", () => {
    const { container } = render(<TickGauge label="Mix" ticks={50} segments={[{ name: "A", share: 0.5, tone: "a" }]} />);
    expect(lit(container)).toBe(26);
  });

  it("carries its meaning in a label", () => {
    render(<TickGauge label="Deflated Sharpe 0.82" value={0.82} />);
    expect(screen.getByRole("img", { name: "Deflated Sharpe 0.82" })).toBeTruthy();
  });
});

describe("PillBars", () => {
  const items = [
    { key: "a", label: "Fold 1", value: 3, text: "+3.00%" }, { key: "b", label: "Fold 2", value: -1, text: "−1.00%" },
    { key: "c", label: "Fold 3", value: 0, text: "0.00%" }, { key: "d", label: "Fold 4", value: null, text: "0.00%" },
  ];

  it("draws on a shared zero baseline with height proportional to value", () => {
    const { container } = render(<PillBars name="Folds" height={100} items={items} />);
    const fills = [...container.querySelectorAll<HTMLElement>("[data-mark=fill]")];
    expect(fills.map((f) => [f.style.top, f.style.height])).toEqual([["0px", "75px"], ["75px", "25px"], ["75px", "2px"]]);
  });

  it("draws no bar and prints not available for a missing value, whatever text was passed", () => {
    render(<PillBars name="Folds" items={items} />);
    expect(screen.getByRole("img", { name: "Fold 4: Not available" }).querySelector("[data-mark=fill]")).toBeNull();
  });

  it("prints a recorded zero", () => {
    render(<PillBars name="Folds" items={items} />);
    expect(screen.getByRole("img", { name: "Fold 3: 0.00%" })).toBeTruthy();
  });

  it("reports selection when bars are buttons", () => {
    const on = vi.fn();
    render(<PillBars name="Folds" items={items} selected="a" onSelect={on} />);
    expect(screen.getByRole("button", { name: "Fold 1: +3.00%" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Fold 2: −1.00%" }));
    expect(on).toHaveBeenCalledWith("b");
  });
});
