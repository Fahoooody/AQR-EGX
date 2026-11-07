// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FinanceBento, type FinanceBentoData } from "@/components/ui/finance-bento";

// Synthetic values: only their shape matters here.
const data: FinanceBentoData = {
  history: Array.from({ length: 36 }, (_, i) => ({ date: new Date(Date.UTC(2023, i, 1)).toISOString(), fiat: 10000 + i, stocks: 20000 + i, crypto: 5000 + i })),
  payments: [{ name: "Rent", date: "Nov 1", amount: 1800 }],
  goals: [{ name: "Deposit", progress: 0.5, target: 1000 }],
  cashflow: { months: ["A", "B", "C", "D", "E", "F"], income: [[1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6]], spending: [[1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 1]] },
  crypto: [{ name: "Coin", symbol: "CN", share: 1, change: "+1.0%", ohlc: [[1, 2, 1, 2], [2, 3, 2, 3]] }],
  stocks: { days: ["Mon", "Tue", "Wed", "Thu", "Fri"], values: [1, 2, 3, 2, 1] },
};

const disconnect = vi.fn();

beforeEach(() => {
  disconnect.mockClear();
  vi.stubGlobal("matchMedia", () => ({ matches: true }));   // reduced motion, so one frame finishes each animation
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect = disconnect; });
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => setTimeout(() => cb(performance.now()), 0));
  vi.stubGlobal("cancelAnimationFrame", (id: number) => clearTimeout(id));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("FinanceBento", () => {
  it("draws every card once mounted", async () => {
    const { container } = render(<FinanceBento data={data} />);
    await vi.waitFor(() => expect(container.querySelector(".grid")?.classList.contains("in")).toBe(true));
    expect(container.querySelectorAll("section.card")).toHaveLength(9);
    await vi.waitFor(() => expect(container.querySelector(".all")?.textContent).toContain("Stocks"));
  });

  it("escapes the title and subtitle", () => {
    const { container } = render(<FinanceBento data={data} title="<img src=x>" subtitle="a&b" />);
    expect(container.querySelector("h1 img")).toBeNull();
    expect(container.querySelector("h1")?.textContent).toContain("<img src=x>");
    expect(container.querySelector("#asof")?.textContent).toBe("a&b");
  });

  it("shows the credit badge by default and hides it on request", () => {
    expect(render(<FinanceBento data={data} />).container.querySelector(".vb-badge")).not.toBeNull();
    expect(render(<FinanceBento data={data} credit={false} />).container.querySelector(".vb-badge")).toBeNull();
  });

  it("clears its markup and stops observing on unmount", () => {
    const { container, unmount } = render(<FinanceBento data={data} />);
    const host = container.querySelector(".fpb")!;
    unmount();
    expect(disconnect).toHaveBeenCalledTimes(1);
    expect(host.innerHTML).toBe("");
  });
});
