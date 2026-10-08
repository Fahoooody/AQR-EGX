// The calendar date for new owner entries. The date is the real calendar day in Africa/Cairo, whatever the browser's own
// time zone is, and it is independent of which report is being viewed.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cairoToday, defaultEntryDate, DEMO_DATE_NOTE } from "./dates";

const at = (iso: string) => cairoToday(new Date(iso));

afterEach(() => vi.useRealTimers());

describe("cairoToday", () => {
  it("rolls to the next Cairo day while it is still the previous day in UTC (summer time, UTC+3)", () => {
    // Egypt observes daylight time in October 2026 (until the last Thursday, 29 October): 22:30Z is 01:30 on the 8th.
    expect(at("2026-10-07T22:30:00Z")).toBe("2026-10-08");
    // Only UTC+3 puts 21:30Z past midnight; at UTC+2 it would still be the 7th, so this pins the daylight-time offset.
    expect(at("2026-10-07T21:30:00Z")).toBe("2026-10-08");
    expect(at("2026-10-07T20:59:59Z")).toBe("2026-10-07");
  });

  it("uses UTC+2 in winter, including across the new year", () => {
    expect(at("2026-12-31T22:30:00Z")).toBe("2027-01-01");
    expect(at("2026-12-31T22:00:00Z")).toBe("2027-01-01");
    expect(at("2026-12-31T21:59:59Z")).toBe("2026-12-31");
    expect(at("2026-12-31T21:30:00Z")).toBe("2026-12-31");
  });

  it("returns a zero-padded YYYY-MM-DD", () => {
    expect(at("2026-01-05T10:00:00Z")).toBe("2026-01-05");
    expect(at("2026-03-09T12:00:00Z")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("reads the clock when called without an instant", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-10-07T22:30:00Z"));
    expect(cairoToday()).toBe("2026-10-08");
    vi.setSystemTime(new Date("2026-12-31T22:30:00Z"));
    expect(cairoToday()).toBe("2027-01-01");
  });
});

describe("defaultEntryDate", () => {
  const NOW = new Date("2026-10-07T22:30:00Z");

  it("is today in Cairo in real mode, whatever report is selected", () => {
    expect(defaultEntryDate("real", "2026-10-06", NOW)).toBe("2026-10-08");
    expect(defaultEntryDate("real", "2025-01-02", NOW)).toBe("2026-10-08");
  });

  it("is the demo report's session in demo mode, and says so", () => {
    expect(defaultEntryDate("demo", "2026-10-06", NOW)).toBe("2026-10-06");
    expect(DEMO_DATE_NOTE).toBe("Demo: dates default to the demo report's session");
  });
});
