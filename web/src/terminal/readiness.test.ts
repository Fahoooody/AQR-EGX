// The readiness wording and its honest edges. Each case here is a status the staging service can actually return, and the
// assertions pin the two things that matter: a status is never inferred from prices or from a passing check, and every
// blocker says what evidence would clear it without promising a control that does not exist.
import { describe, expect, it } from "vitest";
import {
  basisNote, basisOutcome, blockersFor, blockingIssues, closeOnlyStatus, coverage, explainRecommendationReason,
  explainResearchReason, fieldState, filterHistories, namedBasisOutcome, ohlcLabel, rawCheckLabel, recommendationStatus,
  summarize, type History,
} from "./readiness";

const history = (over: Partial<History> = {}): History => ({
  series_id: "ser_comi", symbol: "COMI.CA", isin: "EGS60121C018",
  source: "EGX_PUBLIC_BETA_VIA_PRICE_CANDIDATE", current: true, derived_from: null,
  label: "RESEARCH_ONLY historical download", first_session: "2026-01-04", last_session: "2026-01-13", rows: 8,
  fields: ["close", "volume"], currency: "EGP", price_basis: "UNKNOWN", known_at: "2026-01-14T17:30:01.000000+00:00",
  capture_id: "20260114T173000000000Z_COMI", raw_sha256: "d".repeat(64), raw_verified_by_application: false,
  raw_verification: null, null_volume: 1, zero_volume: 1, required_return_masks: [], matrix_masks: null,
  package_eligibility: { close_only_research: "ALLOWED", recommendations: "DENIED" },
  application_use: { research_close_only: "SUITABLE_LIMITED", recommendation: "NOT_ADMITTED",
    research_ohlc: "NOT_SUITABLE", execution_backtest: "DISABLED" },
  application_reasons: { research_close_only: [], recommendation: ["PERMISSION:not recorded for EGX_PUBLIC_BETA"] },
  reconciliation: [], issues: [], ...over,
});

describe("the two statuses stay separate", () => {
  it("shows close-only research allowed while recommendations stay blocked", () => {
    const h = history();
    const research = closeOnlyStatus(h);
    const rec = recommendationStatus(h);
    expect(research).toMatchObject({ state: "SUITABLE_LIMITED", label: "Allowed, with limits", tone: "good", recorded: true });
    expect(rec).toMatchObject({ state: "NOT_ADMITTED", label: "Blocked", tone: "bad" });
    expect(blockersFor(h, "research_close_only")).toEqual([]);
    expect(blockersFor(h, "recommendation")).toHaveLength(1);
  });

  it("never presents research eligibility as permission to trade or as an investment record", () => {
    const plain = closeOnlyStatus(history()).plain;
    expect(plain).toMatch(/research eligibility, not permission to trade/i);
    expect(plain).toMatch(/not an admission for recommendations/i);
  });

  it("keeps admission decided elsewhere out of this copy's blockers", () => {
    const h = history({ application_use: { research_close_only: "SUITABLE_LIMITED", recommendation: "NOT_CANDIDATE" },
      application_reasons: { recommendation: ["not the ISIN's candidate series"] } });
    const rec = recommendationStatus(h);
    expect(rec.label).toBe("Not decided on this copy");
    expect(rec.plain).toMatch(/not a refusal and not an approval/i);
    expect(blockersFor(h, "recommendation")).toEqual([]);
  });
});

describe("quarantined data", () => {
  const quarantined = history({
    issues: [{ kind: "CROSS_SOURCE_CONFLICT", severity: "BLOCKING", detail: "2 differing values on 8 shared sessions" }],
    application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
    application_reasons: {
      research_close_only: ["ISSUE:CROSS_SOURCE_CONFLICT"],
      recommendation: ["ISSUE:CROSS_SOURCE_CONFLICT@-"],
    },
  });

  it("blocks both uses and names the open issue", () => {
    expect(blockingIssues(quarantined)).toHaveLength(1);
    const [r] = blockersFor(quarantined, "research_close_only");
    expect(r!.title).toBe("Open blocking issue: cross source conflict");
    expect(blockersFor(quarantined, "recommendation")[0]!.title).toBe("Open blocking issue: cross source conflict");
  });

  it("does not claim that reconciling resolves a conflict", () => {
    const [r] = blockersFor(quarantined, "research_close_only");
    expect(r!.evidence).toMatch(/does not choose a value/i);
    expect(r!.step).toBeNull();
  });
});

describe("missing or unknown evidence", () => {
  const absent = history({
    known_at: null, capture_id: null, raw_sha256: null, raw_verification: null,
    application_use: { research_close_only: null, recommendation: null },
    application_reasons: {},
  });

  it("reports an absent decision as not recorded, never as a pass", () => {
    expect(closeOnlyStatus(absent)).toMatchObject({ state: "", label: "Not recorded", tone: "unknown", recorded: false });
    expect(recommendationStatus(absent).label).toBe("Not recorded");
    expect(recommendationStatus(absent).plain).toMatch(/an absent decision is not an approval/i);
    expect(blockersFor(absent, "recommendation")).toEqual([]);
    expect(rawCheckLabel(absent)).toBe("Not checked");
  });

  it("keeps an unrecognised decision visible instead of translating it", () => {
    const odd = history({ application_use: { research_close_only: "PARTLY_SUITABLE", recommendation: "ADMITTED" } });
    expect(closeOnlyStatus(odd)).toMatchObject({ state: "PARTLY_SUITABLE", label: "PARTLY_SUITABLE", tone: "unknown" });
    expect(recommendationStatus(odd).tone).toBe("good");
  });

  it("shows an unknown price basis as a finding, not as a default", () => {
    expect(history({ price_basis: "UNKNOWN" }).price_basis).toBe("UNKNOWN");
    expect(closeOnlyStatus(history({ price_basis: "" })).state).toBe("SUITABLE_LIMITED"); // basis is not read from prices
  });
});

describe("partial coverage and close-only data", () => {
  const partial = history({
    fields: ["close"], rows: 40,
    application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
    application_reasons: {
      research_close_only: ["close/volume incomplete", "40 sessions < 120"],
      recommendation: ["FIELDS:close/volume incomplete"],
    },
  });

  it("names the fields that are absent rather than assuming them", () => {
    expect(fieldState(partial)).toMatchObject({ close: true, volume: false, ohlc: false });
    expect(fieldState(history())).toMatchObject({ close: true, volume: true, ohlc: false });
  });

  it("reports the coverage as dates and sessions, with no completeness score", () => {
    expect(coverage(partial)).toEqual({ from: "2026-01-04", to: "2026-01-13", sessions: 40 });
  });

  it("explains each blocker with the service's own numbers", () => {
    const titles = blockersFor(partial, "research_close_only").map((b) => b.title);
    expect(titles).toEqual(["Close or volume is missing", "Below the configured minimum for this research use (40 of 120 sessions)"]);
    const [, few] = blockersFor(partial, "research_close_only");
    expect(few!.evidence).toBe("A series of at least 120 sessions.");
    expect(blockersFor(partial, "recommendation")[0]!.title).toBe("Close or volume is missing");
  });

  it("keeps a close-only series blocked for OHLC-dependent work without inventing fields", () => {
    const h = history({ fields: ["close", "volume"],
      application_use: { research_close_only: "SUITABLE_LIMITED", recommendation: "NOT_ADMITTED" } });
    expect(fieldState(h).ohlc).toBe(false);
    expect(fieldState(h).listed).toEqual(["close", "volume"]);
  });
});

describe("blocker explanations follow the underlying status", () => {
  const CODES: [string, string][] = [
    ["NO_STAGED_DATA", "No staged data for this security"],
    ["CURRENCY:USD", "Priced in USD, not EGP"],
    ["BASIS:UNKNOWN", "Price basis is UNKNOWN"],
    ["BASIS:determination b1 superseded by b2; re-import to re-test", "The price-basis determination is out of date"],
    ["FIELDS:close-only (no OHLC)", "Open, high and low are not all present"],
    ["FIELDS:close/volume incomplete", "Close or volume is missing"],
    ["ISSUE:CROSS_SOURCE_CONFLICT@2026-01-13", "Open blocking issue: cross source conflict (session 2026-01-13)"],
    ["CALENDAR:holidays not covered for 2026-01-14", "The holiday calendar does not cover the expected session"],
    ["CALENDAR_UNVERIFIED:PROVISIONAL", "The holiday calendar is not verified"],
    ["FUTURE_SESSION:2026-01-20 is after the expected completed session 2026-01-14", "The last session is dated after the expected completed session"],
    ["STALE:4 sessions behind expected 2026-01-14", "The series is behind the expected session"],
    ["RAW_UNVERIFIED:raw payload not re-hashed against its recorded sha256", "The raw payload has not been re-hashed"],
    ["PARSE_UNVERIFIED:staged rows not reconciled with the raw payload (MISMATCH)", "Staged rows are not reconciled with the raw payload"],
    ["DERIVATIVE_SUPERSEDED:a newer derivation of the same raw source is current", "This copy is superseded"],
    ["IDENTITY:no dated REAL security version for EGS60121C018", "Identity evidence does not cover every session"],
    ["PERMISSION:not recorded for EGX_PUBLIC_BETA", "The source is not permitted for recommendation use"],
  ];

  it.each(CODES)("explains %s", (code, title) => {
    const b = explainRecommendationReason(code);
    expect(b.code).toBe(code);
    expect(b.title).toBe(title);
    expect(b.evidence.length).toBeGreaterThan(10);
  });

  it("offers an existing step only where one is recorded to clear the reason", () => {
    expect(explainRecommendationReason("RAW_UNVERIFIED:x").step).toMatch(/Verify raw evidence/);
    expect(explainRecommendationReason("PARSE_UNVERIFIED:x").step).toMatch(/Verify raw evidence/);
    expect(explainRecommendationReason("STALE:4 sessions behind").step).toBeNull();
    expect(explainRecommendationReason("PERMISSION:not recorded for X").step).toBeNull();
    expect(explainRecommendationReason("IDENTITY:no dated REAL security version").step).toBeNull();
  });

  it("shows a code it does not know exactly as it arrived", () => {
    const b = explainRecommendationReason("SOMETHING_NEW:detail");
    expect(b.title).toBe("SOMETHING_NEW:detail");     // whole code, not a lowercased stub that hides the rest
    expect(b.detail).toBe("");
    expect(b.step).toBeNull();
  });

  it("explains the plain-text research reasons by their own wording", () => {
    expect(explainResearchReason("raw payload not re-hashed").title).toBe("The raw payload has not been re-hashed");
    expect(explainResearchReason("current quote, not a dated history").title).toBe("This is a quote, not a dated history");
    expect(explainResearchReason("currency USD (no FX or fee support)").title).toBe("Priced in USD, not EGP");
    expect(explainResearchReason("staged rows not reconciled with the app's parse of the raw payload (MISMATCH)").step)
      .toMatch(/Verify raw evidence/);
  });

  it("does not reinterpret a research reason it does not recognise", () => {
    const b = explainResearchReason("some future check said no");
    expect(b.title).toBe("some future check said no");
    expect(b.evidence).toMatch(/No plainer wording is defined/);
  });
});

describe("tallies and filters", () => {
  const rows: History[] = [
    history({ series_id: "ser_a", symbol: "COMI.CA" }),
    history({ series_id: "ser_b", symbol: "INFI.CA", current: false,
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" } }),
    history({ series_id: "ser_c", symbol: "EAST.CA",
      application_use: { research_close_only: "SUITABLE_LIMITED", recommendation: "ADMITTED" } }),
    history({ series_id: "ser_d", symbol: "SWDY.CA", isin: null, capture_id: null,
      application_use: { research_close_only: null, recommendation: null },
      issues: [{ kind: "RAW_HASH_MISMATCH", severity: "BLOCKING", detail: "hash differs" }] }),
  ];

  it("counts only statuses the service reported", () => {
    expect(summarize(rows)).toEqual({
      copies: 4, current: 3, researchAllowed: 2, recommendationAdmitted: 1, withBlockingIssue: 1,
    });
  });

  it("filters by status and searches the identifiers the answer carries", () => {
    expect(filterHistories(rows, "", "all")).toHaveLength(4);
    expect(filterHistories(rows, "", "current").map((h) => h.series_id)).toEqual(["ser_a", "ser_c", "ser_d"]);
    expect(filterHistories(rows, "", "research").map((h) => h.series_id)).toEqual(["ser_a", "ser_c"]);
    expect(filterHistories(rows, "", "blocked").map((h) => h.series_id)).toEqual(["ser_a", "ser_b"]);
    expect(filterHistories(rows, "", "issues").map((h) => h.series_id)).toEqual(["ser_d"]);
    expect(filterHistories(rows, "egs60121c018", "all").map((h) => h.series_id)).toEqual(["ser_a", "ser_b", "ser_c"]);
    expect(filterHistories(rows, "20260114T1730", "all").map((h) => h.series_id)).toEqual(["ser_a", "ser_b", "ser_c"]);
  });

  it("treats a history with no reported decision as neither allowed nor blocked", () => {
    expect(filterHistories(rows, "", "research")).not.toContainEqual(rows[3]);
    expect(filterHistories(rows, "", "blocked")).not.toContainEqual(rows[3]);
  });
});

// ------------------------------------------------------------------------------------------- correction pass regressions

/** The event-consistency sentence exactly as ``staging.matrix.usage_matrix`` builds it. */
const consistencyReason = (status: string, selection?: string) =>
  `basis not event-consistent on this series' own data (${status}${selection ? `; event-source selection ${selection}` : ""}); `
  + "provider event lists are unverified, so an absent event proves nothing";

const blockedBy = (reason: string) => history({
  application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
  application_reasons: { research_close_only: [reason], recommendation: ["BASIS:UNKNOWN"] },
});

describe("an unresolved corporate-action check is not a demonstrated mismatch", () => {
  it.each([
    ["UNRESOLVED"],
    ["NO_DETERMINATION"],
    ["ROUTE_INFERRED"],
    ["EVENT_EVIDENCE_UNRESOLVED"],
    ["no determination"],
  ])("describes the %s outcome neutrally", (status) => {
    const reason = consistencyReason(status);
    const b = blockersFor(blockedBy(reason), "research_close_only")[0]!;
    expect(b.title).toBe("Corporate-action consistency is not established");
    expect(b.title).not.toMatch(/not consistent|inconsisten|mismatch|contradict/i);
    expect(b.detail).not.toMatch(/not consistent with|mismatch|contradict/i);
    expect(b.code).toBe(reason);                                   // the complete reason, unchanged
  });

  it("does not describe a missing acceptable event source as an inconsistency", () => {
    const reason = consistencyReason("UNRESOLVED", "NO_ACCEPTABLE_SOURCE");
    const b = blockersFor(blockedBy(reason), "research_close_only")[0]!;
    expect(b.title).toBe("Corporate-action consistency is not established");
    expect(b.code).toContain("event-source selection NO_ACCEPTABLE_SOURCE");
  });

  it("never offers re-importing as the step that supplies missing evidence", () => {
    for (const status of ["UNRESOLVED", "NO_DETERMINATION", "NO_ACCEPTABLE_SOURCE", "CONTRADICTED"]) {
      const b = blockersFor(blockedBy(consistencyReason(status)), "research_close_only")[0]!;
      expect(b.step).toBeNull();
      expect(b.evidence).toMatch(/cannot supply evidence that does not exist|does not change what the series/i);
    }
  });

  it("reports a mismatch only when the service recorded CONTRADICTED", () => {
    const b = blockersFor(blockedBy(consistencyReason("CONTRADICTED", "SELECTED")), "research_close_only")[0]!;
    expect(b.title).toBe("The series' own data contradicts the recorded corporate actions");
    expect(b.detail).toMatch(/recorded inconsistency, not a missing determination/i);
    expect(b.code).toBe(consistencyReason("CONTRADICTED", "SELECTED"));
  });

  it("reads the outcome from the service's own parenthetical and nothing else", () => {
    expect(basisOutcome(consistencyReason("UNRESOLVED", "NO_ACCEPTABLE_SOURCE"))).toBe("UNRESOLVED");
    expect(basisOutcome(consistencyReason("no determination"))).toBe("no determination");
    expect(basisOutcome("basis not event-consistent")).toBe("");
    expect(basisOutcome("raw payload not re-hashed")).toBe("");
  });
});

describe("an unknown raw basis does not deny a separate assessment", () => {
  it("states the raw basis without claiming that no determination exists", () => {
    const note = basisNote("UNKNOWN");
    expect(note).toMatch(/may or may not be adjusted for dividends and splits/);
    expect(note).toMatch(/says nothing about whether a separate basis assessment exists/i);
    expect(note).not.toMatch(/no determination is recorded|no assessment|none is recorded|not assessed/i);
  });

  it("keeps the raw basis apart from an outcome the answer does name", () => {
    const h = history({ price_basis: "UNKNOWN",
      application_reasons: { research_close_only: [consistencyReason("UNRESOLVED", "NO_ACCEPTABLE_SOURCE")] } });
    expect(h.price_basis).toBe("UNKNOWN");
    expect(namedBasisOutcome(h)).toBe("UNRESOLVED");
    expect(basisNote(h.price_basis)).not.toMatch(/UNRESOLVED/);     // the two are never merged
  });

  it("names no outcome when the answer carries none", () => {
    expect(namedBasisOutcome(history())).toBe("");
  });
});

describe("partial open/high/low is never described as absent", () => {
  it("names the fields that are missing", () => {
    const f = fieldState(history({ fields: ["close", "volume", "open"] }));
    expect(f).toMatchObject({ close: true, volume: true, ohlc: false, missingOhlc: ["high", "low"] });
    expect(ohlcLabel(f)).toBe("OHLC incomplete (missing high, low)");
    expect(ohlcLabel(f)).not.toMatch(/no open\/high\/low/);
  });

  it("says no open/high/low only when none of the three is present", () => {
    expect(ohlcLabel(fieldState(history({ fields: ["close", "volume"] })))).toBe("no open/high/low");
  });

  it("says with open/high/low only when all three are present", () => {
    expect(ohlcLabel(fieldState(history({ fields: ["close", "volume", "open", "high", "low"] })))).toBe("with open/high/low");
  });

  it("does not let a partial field set read as close-only in the admission wording", () => {
    const b = explainRecommendationReason("FIELDS:close-only (no OHLC)");
    expect(b.title).toBe("Open, high and low are not all present");
    expect(b.title).not.toMatch(/no open/i);
    expect(b.detail).toMatch(/field list shows which of them are missing/i);
  });
});

describe("a configured minimum is a policy condition, not a verdict", () => {
  const b = explainResearchReason("40 sessions < 120");

  it("states the configured minimum and the counts", () => {
    expect(b.title).toBe("Below the configured minimum for this research use (40 of 120 sessions)");
    expect(b.code).toBe("40 sessions < 120");
  });

  it("does not call the statistics unreliable, and does not imply the threshold makes them valid", () => {
    expect(b.detail).not.toMatch(/unreliable|too few|not reliable/i);
    expect(b.detail).toMatch(/condition set for the use, not a judgement about the statistics/i);
    expect(b.detail).toMatch(/meeting it would not by itself make them reliable/i);
    expect(b.detail).toMatch(/falling short of it does not show that they are not/i);
  });
});
