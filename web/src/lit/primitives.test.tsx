// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DataTable, Evidence, Figure, LitCard, LitError, LitLoading, Notice, RegimeTag, Segmented, Status } from "./primitives";

afterEach(cleanup);

describe("Figure", () => {
  it("prints value, unit, period and basis together", () => {
    render(<Figure label="Total" value="812,440.18" unit="EGP" period="As at 30 Sep 2026" basis="Stored report" />);
    expect(screen.getByText("812,440.18")).toBeTruthy();
    expect(screen.getByText("EGP")).toBeTruthy();
    expect(screen.getByText("As at 30 Sep 2026 · Stored report")).toBeTruthy();
  });

  it("prints a recorded zero as zero", () => {
    render(<Figure label="Fees" value="0.00" period="Sep" basis="Recorded" />);
    expect(screen.getByText("0.00")).toBeTruthy();
    expect(screen.queryByText("Not available")).toBeNull();
  });

  it("states an absent value and why, and never a zero, while keeping period and basis", () => {
    const { container } = render(<Figure label="Sharpe" value={null} reason="Withheld: too few sessions." period="Sep" basis="Out of sample" />);
    expect(screen.getByText("Not available")).toBeTruthy();
    expect(screen.getByText("Withheld: too few sessions.")).toBeTruthy();
    expect(screen.getByText("Sep · Out of sample")).toBeTruthy();
    expect(container.textContent).not.toMatch(/\d/);
  });

  it("says not available when an untyped source passes undefined", () => {
    const fromUntyped = { value: undefined, reason: "Field absent." } as unknown as { value: null; reason: string };
    render(<Figure label="Sharpe" period="Sep" basis="Out of sample" {...fromUntyped} />);
    expect(screen.getByText("Not available")).toBeTruthy();
  });

  it("refuses incomplete figures at compile time", () => {
    const refused = [
      // @ts-expect-error a figure must state its basis
      <Figure key="a" label="x" value="1" period="p" />,
      // @ts-expect-error a figure must state its period
      <Figure key="b" label="x" value="1" basis="b" />,
      // @ts-expect-error an absent figure must state why
      <Figure key="c" label="x" value={null} period="p" basis="b" />,
      // @ts-expect-error an absent figure has no unit
      <Figure key="d" label="x" value={null} reason="r" unit="EGP" period="p" basis="b" />,
    ];
    expect(refused).toHaveLength(4);
  });
});

describe("meaning is not colour alone", () => {
  it.each([["recorded", "Recorded"], ["simulated", "Simulated"], ["research", "Research"], ["holdout", "Holdout"], ["new", "New"]] as const)(
    "%s has a word", (regime, word) => {
      render(<RegimeTag regime={regime} />);
      expect(screen.getByText(word)).toBeTruthy();
    });

  it("gives status a hidden glyph and a word", () => {
    const { container } = render(<Status kind="bad">Failed</Status>);
    expect(container.textContent).toBe("✕Failed");
    expect(container.querySelector("i")?.getAttribute("aria-hidden")).toBe("true");
  });
});

describe("LitCard", () => {
  it("names its section from the heading", () => {
    render(<LitCard surface="research" title="Score">x</LitCard>);
    expect(screen.getByRole("region", { name: "Score" }).className).toContain("l-r-sim");
  });
});

describe("Notice", () => {
  it("is an alert for warnings and a note for information", () => {
    render(<><Notice kind="warn" lead="Stale.">Old prices.</Notice><Notice kind="info" lead="Research.">Only.</Notice></>);
    expect(screen.getByRole("alert").textContent).toContain("Stale.");
    expect(screen.getByRole("note").textContent).toContain("Research.");
  });
});

describe("Segmented", () => {
  it("is a named group that reports the pressed value", () => {
    const on = vi.fn();
    render(<Segmented label="Period" value="1M" onChange={on} options={[{ value: "1M", label: "1M" }, { value: "1Y", label: "1Y" }]} />);
    expect(screen.getByRole("group", { name: "Period" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "1M" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "1Y" }));
    expect(on).toHaveBeenCalledWith("1Y");
  });

  it("marks the current link when options navigate", () => {
    render(<Segmented label="Tables" value="a" options={[{ value: "a", label: "A", href: "#a" }, { value: "b", label: "B", href: "#b" }]} />);
    expect(screen.getByRole("link", { name: "A" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "B" }).getAttribute("aria-current")).toBeNull();
  });
});

describe("Evidence", () => {
  it("is a native disclosure, closed by default", () => {
    const { container } = render(<Evidence summary="How">Detail</Evidence>);
    expect(container.querySelector("details")?.open).toBe(false);
    expect(container.querySelector("summary")?.textContent).toBe("How");
  });
});

describe("DataTable", () => {
  type Row = { id: string; name: string; v: string };
  const columns = [
    { key: "name", label: "Name", rowHeader: true, render: (r: Row) => r.name },
    { key: "v", label: "Value", num: true, render: (r: Row) => r.v },
  ];

  it("is a captioned table with scoped headers", () => {
    render(<DataTable caption="Folds" empty="None" rows={[{ id: "1", name: "A", v: "0.00" }]} rowKey={(r) => r.id} columns={columns} />);
    expect(screen.getByRole("table", { name: "Folds" })).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Value" }).getAttribute("scope")).toBe("col");
    expect(screen.getByRole("rowheader", { name: "A" }).getAttribute("scope")).toBe("row");
    expect(screen.getByText("0.00").className).toBe("l-n");
  });

  it("takes focus only when it scrolls", () => {
    const widths = vi.spyOn(HTMLElement.prototype, "scrollWidth", "get");
    widths.mockReturnValue(0);
    const { unmount } = render(<DataTable caption="Folds" empty="None" rows={[{ id: "1", name: "A", v: "1" }]} rowKey={(r) => r.id} columns={columns} />);
    expect(screen.getByRole("region", { name: "Folds" }).hasAttribute("tabindex")).toBe(false);
    unmount();
    widths.mockReturnValue(900);
    render(<DataTable caption="Folds" empty="None" rows={[{ id: "1", name: "A", v: "1" }]} rowKey={(r) => r.id} columns={columns} />);
    expect(screen.getByRole("region", { name: "Folds" }).getAttribute("tabindex")).toBe("0");
    expect(screen.getByText(/Scroll sideways/)).toBeTruthy();
    widths.mockRestore();
  });

  it("states emptiness in words", () => {
    render(<DataTable caption="Folds" empty="No folds were stored." rows={[]} rowKey={(r: Row) => r.id} columns={columns} />);
    expect(screen.getByText("No folds were stored.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("states", () => {
  it("shows no digit while loading", () => {
    const { container } = render(<LitLoading what="Loading stored records" />);
    expect(screen.getByRole("status").textContent).toBe("Loading stored records");
    expect(container.textContent).not.toMatch(/\d/);
  });

  it("states the failure, promises no stale figure and offers retry", () => {
    const retry = vi.fn();
    render(<LitError what="The report" reason="The service did not answer." onRetry={retry} />);
    expect(screen.getByRole("alert").textContent).toContain("Nothing here is shown from memory");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalledOnce();
  });
});
