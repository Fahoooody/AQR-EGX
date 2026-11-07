import { describe, expect, it } from "vitest";
import { agree, day, matches, money, parseUrl, pct, qty, stamp, toSearch, UNAVAILABLE } from "./lib";

describe("display never invents values", () => {
  it("shows missing values as unavailable, never zero", () => {
    for (const v of [null, undefined, "", "abc"]) {
      expect(money(v as never)).toBe(UNAVAILABLE);
      expect(pct(v as never)).toBe(UNAVAILABLE);
      expect(qty(v as never)).toBe(UNAVAILABLE);
    }
  });
  it("formats stored decimals and fractions exactly", () => {
    expect(money("1124321.83")).toBe("1,124,321.83 EGP");
    expect(money(-4)).toBe("−4.00 EGP");
    expect(pct(0.029382573913793248)).toBe("+2.94%");
    expect(pct(-0.0833)).toBe("−8.33%");
    expect(pct(0)).toBe("0.00%");
    expect(qty("4000.0")).toBe("4,000");
  });
  it("keeps calendar dates as stored and shows timestamps in UTC", () => {
    expect(day("2025-08-18")).toBe("18 Aug 2025");
    expect(stamp("2026-10-07T07:32:48Z")).toBe("7 Oct 2026, 07:32 UTC");
  });
});

describe("address bar state", () => {
  it("round-trips view, report, stock and horizon", () => {
    const st = { view: "stock" as const, report: "rep_a3de0843b0f05e37bd68", stock: "DEMO-FXA", horizon: 20 };
    expect(parseUrl(toSearch(st))).toEqual(st);
  });
  it("ignores unknown keys and rejects unsafe values, remembering which requested selections were invalid", () => {
    const st = parseUrl("?view=nope&report=<script>&stock=a%20b&h=-3&token=secret");
    expect(st).toEqual({ view: "home", invalid: ["report", "stock"] });   // never silently replaced by a default
    expect(toSearch(st)).not.toContain("token");
    expect(toSearch(st)).not.toContain("invalid");
    expect(parseUrl("?series=%3Cx%3E").invalid).toEqual(["series"]);
    expect(parseUrl("?stock=DEMO-FXA").invalid).toBeUndefined();
  });
  it("round-trips the terminal workspace and a staged series", () => {
    const st = { view: "terminal" as const, ws: "data" as const, series: "stg:expansion:COMI" };
    expect(parseUrl(toSearch(st))).toEqual(st);
    expect(parseUrl("?ws=bogus&ui=fancy")).toEqual({ view: "home" });
  });
  it("opens the widget home for an empty address and keeps addresses from before T-053 working", () => {
    expect(parseUrl("")).toEqual({ view: "home" });
    // Simple View: ui=simple chose the plain pages; its view still names the page, Overview when none is given
    expect(parseUrl("?ui=simple")).toEqual({ view: "overview" });
    expect(parseUrl("?ui=simple&view=market&market=EGS123")).toEqual({ view: "market", market: "EGS123" });
    expect(parseUrl("?ui=simple&view=overview&ws=data")).toEqual({ view: "overview", ws: "data" });
    // the terminal was the first screen: its addresses carried a workspace or panel with no view or view=overview
    expect(parseUrl("?ws=data")).toEqual({ view: "terminal", ws: "data" });
    expect(parseUrl("?view=overview&ws=research&panel=ml")).toEqual({ view: "terminal", ws: "research", panel: "ml" });
    expect(parseUrl("?panel=quant")).toEqual({ view: "terminal", panel: "quant" });
    // the flag is never written back
    expect(toSearch(parseUrl("?ui=simple&view=stock"))).toBe("?view=stock");
  });
});

describe("search", () => {
  it("matches tickers, English and Arabic names, ignoring case and diacritics", () => {
    expect(matches("comi", ["COMI", "Commercial International Bank", null])).toBe(true);
    expect(matches("البنك", ["COMI", null, "البنكُ التجاري الدولي"])).toBe(true);
    expect(matches("xyz", ["COMI", "Bank"])).toBe(false);
    expect(matches("", ["anything"])).toBe(true);
  });
});

describe("agree", () => {
  it("uses the singular verb for one item and the plural otherwise", () => {
    expect(agree(1, "has", "have")).toBe("has");
    expect(agree(0, "has", "have")).toBe("have");
    expect(agree(3, "has", "have")).toBe("have");
  });
});
