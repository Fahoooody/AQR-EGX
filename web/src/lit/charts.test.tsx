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

  it("breaks the line at a hole in a sparse array", () => {
    const sparse: (number | null)[] = [1, 2];
    sparse[3] = 4;
    sparse[4] = 5;
    expect(go(sparse).lines).toEqual(["M 0.00 1.00 L 10.00 2.00", "M 30.00 4.00 L 40.00 5.00"]);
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

  it("leaves browser shortcuts alone", () => {
    render(chart([1, 2, 3, 4]));
    const s = screen.getByRole("slider");
    expect(fireEvent.keyDown(s, { key: "ArrowLeft", altKey: true })).toBe(true);
    expect(s.getAttribute("aria-valuenow")).toBe("3");
  });

  it("prints the scale, so a small move cannot pass as a large one", () => {
    const { container } = render(chart([100, 100.5, null, 100.25]));
    expect(container.querySelector(".l-scale")?.textContent).toBe("Scale 100.00 to 100.50");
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
  const toned = (c: HTMLElement, tone: string) => c.querySelectorAll(`[data-tone=${tone}]`).length;

  it("gives each tick an equal share, so ticks are exactly proportional", () => {
    expect(render(<TickGauge label="A" ticks={50} value={0.5} />).container.querySelectorAll("line")).toHaveLength(50);
    expect(lit(render(<TickGauge label="B" ticks={50} value={0.5} />).container)).toBe(25);
    expect(lit(render(<TickGauge label="C" ticks={50} value={0.82} />).container)).toBe(41);
    expect(lit(render(<TickGauge label="D" ticks={50} value={1} />).container)).toBe(50);
  });

  it("lights nothing for a real zero, and still draws the gauge", () => {
    const { container } = render(<TickGauge label="A" value={0} />);
    expect(lit(container)).toBe(0);
    expect(container.querySelectorAll("line").length).toBeGreaterThan(0);
  });

  it.each([[undefined], [[]]])("states an absent reading in words when given segments %s and no value", (segments) => {
    const { container } = render(<TickGauge label="A" segments={segments} missingReason="No value was stored." />);
    expect(screen.getByText("No value was stored.")).toBeTruthy();
    expect(container.querySelector("line")).toBeNull();
  });

  it.each([[null], [1.4], [-0.1], [Number.NaN]])("states a missing or impossible value %s in words instead of an empty gauge", (value) => {
    const { container } = render(<TickGauge label="A" value={value} missingReason="No value was stored." />);
    expect(screen.getByText("Not available")).toBeTruthy();
    expect(screen.getByText("No value was stored.")).toBeTruthy();
    expect(container.querySelector("line")).toBeNull();
  });

  it.each([[0.95], [0.99], [0.75], [0.55], [0.51], [0.9], [0.05]])("draws requirement %s at its exact angle", (requirement) => {
    const { container } = render(<TickGauge label="DSR" value={0.5} requirement={requirement} />);
    const marks = container.querySelectorAll(".l-gauge-req");
    expect(marks).toHaveLength(1);
    const a = Math.PI * (1 - requirement);
    expect(Number(marks[0]?.getAttribute("x2"))).toBeCloseTo(130 + 127 * Math.cos(a), 1);
    expect(Number(marks[0]?.getAttribute("y2"))).toBeCloseTo(130 - 127 * Math.sin(a), 1);
  });

  it("splits a composition without favouring the first segment", () => {
    const { container } = render(<TickGauge label="Mix" ticks={50} segments={[{ name: "A", share: 0.5, tone: "a" }, { name: "B", share: 0.5, tone: "c" }]} />);
    expect(toned(container, "a")).toBe(25);
    expect(toned(container, "c")).toBe(25);
  });

  it("gives a 2% share one tick and a 0% share none", () => {
    const { container } = render(<TickGauge label="Mix" ticks={50} segments={[{ name: "Z", share: 0, tone: "b" }, { name: "A", share: 0.02, tone: "a" }, { name: "B", share: 0.98, tone: "c" }]} />);
    expect(toned(container, "b")).toBe(0);
    expect(toned(container, "a")).toBe(1);
    expect(toned(container, "c")).toBe(49);
  });

  it("does not light past the end of an incomplete composition", () => {
    const { container } = render(<TickGauge label="Mix" ticks={50} segments={[{ name: "A", share: 0.5, tone: "a" }]} />);
    expect(lit(container)).toBe(25);
  });

  it.each([[[0.7, 0.7]], [[-0.1, 0.5]], [[Number.NaN, 0.5]]])("refuses impossible shares %s", (shares) => {
    const { container } = render(<TickGauge label="Mix" missingReason="Shares did not add up." segments={shares.map((share, i) => ({ name: `S${i}`, share, tone: "a" as const }))} />);
    expect(screen.getByText("Shares did not add up.")).toBeTruthy();
    expect(container.querySelector("line")).toBeNull();
  });

  it("carries its meaning in a label and keeps centre text outside the image", () => {
    render(<TickGauge label="Deflated Sharpe 0.82" value={0.82}><span>0.82</span></TickGauge>);
    const img = screen.getByRole("img", { name: "Deflated Sharpe 0.82" });
    expect(img.textContent).not.toContain("0.82");
    expect(screen.getByText("0.82")).toBeTruthy();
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
    expect(fills.map((f) => [f.style.top, f.style.height])).toEqual([["0px", "75px"], ["75px", "25px"], ["74px", "2px"]]);
  });

  it("keeps a tiny value on the correct side of zero", () => {
    const { container } = render(<PillBars name="Folds" height={100} items={[
      { key: "a", label: "A", value: 100, text: "100" }, { key: "b", label: "B", value: -100, text: "−100" },
      { key: "c", label: "C", value: 0.001, text: "0.001" }, { key: "d", label: "D", value: -0.001, text: "−0.001" },
    ]} />);
    const fills = [...container.querySelectorAll<HTMLElement>("[data-mark=fill]")];
    expect(fills[2]?.style.top).toBe("48px");
    expect(fills[3]?.style.top).toBe("50px");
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
