// The calendar date for NEW owner entries (trades, cash movements, corrections).
//
// A selected report is a past snapshot (its as_of_session can be days old), so it must not decide the date of something
// the owner is recording now. In real mode a new entry starts on today's date in Africa/Cairo (the Egyptian Exchange's
// calendar), whatever the browser's own time zone is. The demo's fictional calendar is not today's, so demo mode keeps
// the demo report's session as the default and the form says so. Dates stay editable; this only chooses the default.

export type EntryMode = "demo" | "real";

/** Shown in the entry forms in demo mode, where the default is deliberately NOT today's date. */
export const DEMO_DATE_NOTE = "Demo: dates default to the demo report's session";

/** Today's calendar date in Africa/Cairo as YYYY-MM-DD (daylight time included: Egypt observes it from April to October). */
export function cairoToday(now: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit" })
    .formatToParts(now);
  const part = (t: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === t)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** The date a new entry starts on: today in Cairo (real, or demo without a report), or the demo report's session (demo). */
export function defaultEntryDate(mode: EntryMode, reportSession?: string | null, now: Date = new Date()): string {
  return mode === "demo" && reportSession ? reportSession : cairoToday(now);
}
