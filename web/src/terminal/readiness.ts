// Plain-language readiness answers for one staged price history (the price-candidate v4 copies).
//
// Five questions, in this order: what data exists, what it may be used for now, what blocks the other uses, what evidence
// would clear each blocker, and where the information came from. Everything here only FORMATS what the staging service
// already decided (``staging.matrix`` / ``candidate_status``); nothing is inferred from the presence of prices, from a
// successful import, from a package's own permission file or from a passing test. An absent field stays absent: it is
// reported as not recorded, never as a positive status and never as "no corporate actions".
//
// The blocker wording is derived from the reason strings the service emits, so a code this file does not know is shown
// as it arrived rather than guessed at. ``step`` names an existing control only where one exists and where its effect on
// that reason is recorded in the service; otherwise it stays null and the row says what evidence is missing instead.
import type { z } from "zod";
import { matches } from "../lib";
import type * as S from "../schemas";

export type History = z.infer<typeof S.CandidateHistory>;
export type UseKey = "research_close_only" | "recommendation";
export type Tone = "good" | "bad" | "warn" | "unknown";

export interface UseStatus {
  /** The service's own code ("" when the field was absent), kept for the technical details. */
  state: string;
  label: string;
  tone: Tone;
  /** True only when the service reported a value; false means "not recorded", not "not allowed". */
  recorded: boolean;
  /** One sentence saying what the label does and does not mean here. */
  plain: string;
}

export interface Blocker {
  /** The reason string exactly as the service sent it. */
  code: string;
  title: string;
  detail: string;
  /** The evidence or condition that would remove this reason. Never a promise that a control exists. */
  evidence: string;
  /** An existing control whose recorded effect clears this reason, else null. */
  step: string | null;
}

const CLOSE_ONLY: Record<string, { label: string; tone: Tone; plain: string }> = {
  SUITABLE_LIMITED: {
    label: "Allowed, with limits",
    tone: "good",
    plain: "Limited close-only studies (returns, volatility, liquidity) may use this copy. This is research eligibility, "
      + "not permission to trade and not an admission for recommendations.",
  },
  NOT_SUITABLE: {
    label: "Not allowed",
    tone: "bad",
    plain: "At least one blocker below applies, so no close-only research may use this copy.",
  },
  NO_DATA: {
    label: "No data",
    tone: "unknown",
    plain: "No staged sessions exist for this security, so no use can be decided.",
  },
};

const RECOMMENDATION: Record<string, { label: string; tone: Tone; plain: string }> = {
  ADMITTED: {
    label: "Admitted",
    tone: "good",
    plain: "The daily admission checks pass for this security's candidate copy. Admission is a data decision; it is not "
      + "evidence that a recommendation would be right.",
  },
  NOT_ADMITTED: {
    label: "Blocked",
    tone: "bad",
    plain: "Recommendation admission does not pass for this security. The reasons are listed below.",
  },
  NOT_CANDIDATE: {
    label: "Not decided on this copy",
    tone: "unknown",
    plain: "Admission is decided once per security, on its candidate copy. This copy is not that one, so no admission "
      + "decision was made about it — this is not a refusal and not an approval.",
  },
  NO_DATA: {
    label: "No data",
    tone: "unknown",
    plain: "No staged sessions exist for this security, so admission cannot be decided.",
  },
};

function status(raw: string | null | undefined, table: Record<string, { label: string; tone: Tone; plain: string }>,
  missing: string): UseStatus {
  if (raw === null || raw === undefined || raw === "") {
    return { state: "", label: "Not recorded", tone: "unknown", recorded: false,
      plain: `The service did not report a decision for this use (${missing}). An absent decision is not an approval.` };
  }
  const known = table[raw];
  if (!known) {
    return { state: raw, label: raw, tone: "unknown", recorded: true,
      plain: "The service reported a decision this interface has no wording for; the code is shown as it arrived." };
  }
  return { state: raw, label: known.label, tone: known.tone, recorded: true, plain: known.plain };
}

/** Close-only research eligibility, as the staging matrix decided it. */
export function closeOnlyStatus(h: History): UseStatus {
  return status(h.application_use.research_close_only, CLOSE_ONLY, "the field is absent from the answer");
}

/** Recommendation admission for this copy, as the admission report decided it. */
export function recommendationStatus(h: History): UseStatus {
  return status(h.application_use.recommendation, RECOMMENDATION, "the field is absent from the answer");
}

export function blockingIssues(h: History): History["issues"] {
  return h.issues.filter((i) => i.severity === "BLOCKING");
}

/** The application's own raw check, in words. "Not checked" is a finding, not a pass. */
export function rawCheckLabel(h: History): string {
  if (h.raw_verified_by_application) return "Verified by this application";
  return h.raw_verification ? h.raw_verification.status.replace(/_/g, " ").toLowerCase() : "Not checked";
}

// ------------------------------------------------------------------------------------------------- recommendation reasons
// Codes emitted by ``staging.core._series_reasons`` (admission_report). ``rest`` is whatever followed the colon.
const RECOMMENDATION_REASONS: Record<string, (rest: string) => Omit<Blocker, "code">> = {
  NO_STAGED_DATA: () => ({
    title: "No staged data for this security",
    detail: "Admission found no staged series at all, so every check below is unevaluated rather than failed.",
    evidence: "A staged series for this security.", step: null,
  }),
  CURRENCY: (rest) => ({
    title: `Priced in ${rest || "another currency"}, not EGP`,
    detail: "This application does no currency conversion and models no FX cost, so a series in another currency cannot be admitted.",
    evidence: "A series of the same security priced in EGP.", step: null,
  }),
  BASIS: (rest) => rest.startsWith("determination")
    ? {
      title: "The price-basis determination is out of date",
      detail: `The series was staged under an earlier basis determination (${rest}). Until it is re-tested, its basis is not relied on.`,
      evidence: "A series re-staged under the current determination version.",
      step: "Import candidate histories re-runs the staging steps for the frozen package.",
    }
    : {
      title: `Price basis is ${rest || "not RAW"}`,
      detail: "Admission needs unadjusted prices with corporate actions sourced separately; an adjusted or unknown basis "
        + "cannot feed the raw replay path.",
      evidence: "An unadjusted (RAW) price series whose corporate actions are sourced separately.", step: null,
    },
  FIELDS: (rest) => rest.includes("close-only")
    ? {
      title: "Open, high and low are not all present",
      detail: "Admission needs open, high and low on a consistent basis and the service flags this series as close-only. "
        + "The series' own field list shows which of them are missing.",
      evidence: "A series that also carries the missing fields on a consistent basis.", step: null,
    }
    : {
      title: "Close or volume is missing",
      detail: "Admission requires both a close and a volume on every staged session.",
      evidence: "A series that carries both close and volume for its sessions.", step: null,
    },
  ISSUE: (rest) => {
    const [kind = "", session = ""] = rest.split("@");
    const when = session && session !== "-" ? ` (session ${session})` : "";
    return {
      title: `Open blocking issue: ${kind.replace(/_/g, " ").toLowerCase()}${when}`,
      detail: "An unresolved issue on this series blocks admission. It stays open until a recorded determination closes it.",
      evidence: kind === "CROSS_SOURCE_CONFLICT"
        ? "The conflicting copies resolved at source. Reconciling records the comparison; it does not choose a value."
        : "A recorded determination that closes the issue. Evidence is append-only: a correction is added, never rewritten.",
      step: null,
    };
  },
  CALENDAR: (rest) => ({
    title: "The holiday calendar does not cover the expected session",
    detail: `The session count cannot be verified (${rest}), so freshness cannot be established.`,
    evidence: "A verified EGX calendar covering the expected completed session.", step: null,
  }),
  CALENDAR_UNVERIFIED: (rest) => ({
    title: "The holiday calendar is not verified",
    detail: `Session counts rest on a calendar marked ${rest || "unverified"}, so they are provisional.`,
    evidence: "A calendar marked VERIFIED for the period in question.", step: null,
  }),
  FUTURE_SESSION: (rest) => ({
    title: "The last session is dated after the expected completed session",
    detail: `${rest}. A session the calendar has not completed cannot be admitted.`,
    evidence: "A series whose last session is at or before the expected completed session.", step: null,
  }),
  STALE: (rest) => ({
    title: "The series is behind the expected session",
    detail: `${rest}. Admission requires a current capture, not merely a well-formed one.`,
    evidence: "A capture whose last session is within the configured lag of the last completed session.", step: null,
  }),
  RAW_UNVERIFIED: () => ({
    title: "The raw payload has not been re-hashed",
    detail: "The staged rows exist, but this application has not itself re-hashed the raw payload they came from.",
    evidence: "This application's own re-hash of the raw payload, with the parse reconciled against every staged row.",
    step: "Verify raw evidence re-hashes and re-parses each history from the read-only collector copy.",
  }),
  PARSE_UNVERIFIED: (rest) => ({
    title: "Staged rows are not reconciled with the raw payload",
    detail: `The staged rows and the application's own parse of the raw payload disagree or were never compared (${rest}).`,
    evidence: "A parse check that reconciles every staged row in both directions.",
    step: "Verify raw evidence re-parses the payload and records the comparison.",
  }),
  DERIVATIVE_SUPERSEDED: () => ({
    title: "This copy is superseded",
    detail: "A newer derivation of the same raw source is the current one, so this copy is not the one evaluated.",
    evidence: "The current derivation of the same raw capture.", step: null,
  }),
  IDENTITY: (rest) => ({
    title: "Identity evidence does not cover every session",
    detail: `${rest}. The security's identity is not documented across the whole period the series covers.`,
    evidence: "Dated security versions with source evidence covering every staged session.", step: null,
  }),
  PERMISSION: (rest) => ({
    title: "The source is not permitted for recommendation use",
    detail: `${rest}. A permissive licence or a package's own permission file is evidence for that decision, not the decision.`,
    evidence: "The owner's recorded PERMITTED decision for this source and use in the source-permission registry.",
    step: null,
  }),
};

/** A coded recommendation reason as plain language, keeping the code for the technical details. */
export function explainRecommendationReason(code: string): Blocker {
  const cut = code.indexOf(":");
  const kind = cut < 0 ? code : code.slice(0, cut);
  const rest = cut < 0 ? "" : code.slice(cut + 1);
  const known = RECOMMENDATION_REASONS[kind];
  if (!known) {
    return { code, title: code, detail: "", step: null,
      evidence: "The condition named by this reason no longer holds. No plainer wording is defined for it here." };
  }
  return { code, ...known(rest) };
}

// ----------------------------------------------------------------------------------------------------- research reasons
// The close-only reasons are sentences from ``staging.matrix.usage_matrix``, not codes. They are matched by their own
// wording; an unmatched sentence is shown verbatim rather than reinterpreted.
//
// Two rules hold for every entry here. The complete reason is always shown unchanged beneath the explanation (the raw
// line in the blocker block), so a shortened explanation never replaces the service's own words. And an outcome that is
// merely unresolved is never described as a demonstrated fault: only a recorded outcome that says the series' data
// contradicts the evidence supports "mismatch" wording.

/** The basis outcome the service names in its own event-consistency reason, or "" when it names none. */
export function basisOutcome(reason: string): string {
  // "basis not event-consistent on this series' own data (<basis_status or 'no determination'>[; event-source selection <sel>])..."
  const m = /on this series' own data \(([A-Z][A-Z_]*|no determination)/.exec(reason);
  return m?.[1] ?? "";
}

/** True only when the service recorded that the series' own data contradicts the corporate actions (any NO_DROP). */
export function basisContradicted(reason: string): boolean {
  return basisOutcome(reason).toUpperCase() === "CONTRADICTED";
}

const RESEARCH_REASONS: { test: RegExp; make: (m: RegExpMatchArray) => Omit<Blocker, "code"> }[] = [
  { test: /^current quote, not a dated history$/i, make: () => ({
    title: "This is a quote, not a dated history",
    detail: "A market-watch snapshot has no session history to study and an unverified session label.",
    evidence: "A dated series for this security.", step: null }) },
  { test: /^superseded derivative/i, make: () => ({
    title: "This copy is superseded",
    detail: "A newer derivation of the same raw source is current; research eligibility is judged on the current one.",
    evidence: "The current derivation of the same raw capture.", step: null }) },
  { test: /^basis not event-consistent/i, make: (m) => {
    // The reason carries the outcome the service recorded, e.g. "(UNRESOLVED; event-source selection NO_ACCEPTABLE_SOURCE)"
    // or "(CONTRADICTED; ...)". Unresolved, undetermined and no-acceptable-source outcomes are not inconsistencies.
    const contradicted = basisContradicted(m.input ?? m[0]);
    return contradicted
      ? {
        title: "The series' own data contradicts the recorded corporate actions",
        detail: "The service recorded CONTRADICTED for this series: at a recorded corporate-action date its own closes do not "
          + "show the price move the action implies. That is a recorded inconsistency, not a missing determination.",
        evidence: "Evidence that accounts for the recorded actions, or a series whose closes are consistent with them. "
          + "Re-importing re-tests the basis; it does not change what the series' own data shows.",
        step: null,
      }
      : {
        title: "Corporate-action consistency is not established",
        detail: "The service could not establish that this series' closes are consistent with the recorded corporate actions. "
          + "Its own reason names the outcome and whether a usable event source could be selected. An unresolved outcome is "
          + "not a demonstrated inconsistency, and provider event lists are unverified, so an absent event proves nothing.",
        evidence: "Acceptable event evidence for this series — a usable source of corporate actions — and a determination "
          + "that resolves the outcome. Re-importing re-tests the basis but cannot supply evidence that does not exist.",
        step: null,
      };
  } },
  { test: /^basis determination .* superseded/i, make: () => ({
    title: "The price-basis determination is out of date",
    detail: "The series was staged under an earlier determination, so its basis is not relied on until it is re-tested.",
    evidence: "A series re-staged under the current determination version.",
    step: "Import candidate histories re-runs the staging steps for the frozen package." }) },
  { test: /^currency (\w+)/i, make: (m) => ({
    title: `Priced in ${m[1] ?? "another currency"}, not EGP`,
    detail: "No FX conversion or FX cost is modelled, so a series in another currency is not usable here.",
    evidence: "A series of the same security priced in EGP.", step: null }) },
  { test: /^raw payload not re-hashed/i, make: () => ({
    title: "The raw payload has not been re-hashed",
    detail: "The staged rows exist, but this application has not itself re-hashed the payload they came from.",
    evidence: "This application's own re-hash of the raw payload, reconciled with every staged row.",
    step: "Verify raw evidence re-hashes and re-parses each history from the read-only collector copy." }) },
  { test: /^staged rows not reconciled/i, make: () => ({
    title: "Staged rows are not reconciled with the raw payload",
    detail: "The staged rows and the application's own parse of the raw payload disagree, or were never compared.",
    evidence: "A parse check that reconciles every staged row in both directions.",
    step: "Verify raw evidence re-parses the payload and records the comparison." }) },
  { test: /^close\/volume incomplete/i, make: () => ({
    title: "Close or volume is missing",
    detail: "Close-only research needs both a close and a volume.",
    evidence: "A series that carries both close and volume.", step: null }) },
  { test: /^(\d+) sessions < (\d+)/i, make: (m) => ({
    title: `Below the configured minimum for this research use (${m[1] ?? "?"} of ${m[2] ?? "?"} sessions)`,
    detail: "This use requires at least the configured number of sessions and the series has fewer. That is a condition set "
      + "for the use, not a judgement about the statistics: meeting it would not by itself make them reliable, and falling "
      + "short of it does not show that they are not.",
    evidence: `A series of at least ${m[2] ?? "the configured minimum"} sessions.`, step: null }) },
  { test: /^ISSUE:(\w+)/i, make: (m) => {
    const kind = m[1] ?? "";
    return {
      title: `Open blocking issue: ${kind.replace(/_/g, " ").toLowerCase()}`,
      detail: "An unresolved issue on this series blocks the use. It stays open until a recorded determination closes it.",
      evidence: kind === "CROSS_SOURCE_CONFLICT"
        ? "The conflicting copies resolved at source. Reconciling records the comparison; it does not choose a value."
        : "A recorded determination that closes the issue. Evidence is append-only: a correction is added, never rewritten.",
      step: null,
    };
  } },
];

export function explainResearchReason(reason: string): Blocker {
  for (const { test, make } of RESEARCH_REASONS) {
    const m = reason.match(test);
    if (m) return { code: reason, ...make(m) };
  }
  return { code: reason, title: reason, detail: "", step: null,
    evidence: "The condition named by this reason no longer holds. No plainer wording is defined for it here." };
}

/** Every reason that currently blocks one use, in the order the service listed them. */
export function blockersFor(h: History, use: UseKey): Blocker[] {
  const reasons = h.application_reasons[use] ?? [];
  if (use === "recommendation") {
    // "not the ISIN's candidate series" is not a blocker of the data: it says admission was decided on another copy.
    if (recommendationStatus(h).state === "NOT_CANDIDATE") return [];
    return reasons.map(explainRecommendationReason);
  }
  if (closeOnlyStatus(h).state === "NO_DATA") return [];
  return reasons.map(explainResearchReason);
}

/** What the data covers, stated as dates and counts; never as a completeness score. */
export function coverage(h: History): { from: string; to: string; sessions: number } {
  return { from: h.first_session ?? "", to: h.last_session ?? "", sessions: h.rows };
}

export interface FieldState {
  close: boolean;
  volume: boolean;
  /** True only when open, high AND low are all present. */
  ohlc: boolean;
  /** The open/high/low fields this source does not carry, named individually. */
  missingOhlc: string[];
  listed: string[];
}

/** Fields present in this source. Absent fields are named as absent, not assumed. */
export function fieldState(h: History): FieldState {
  const listed = h.fields;
  const missingOhlc = ["open", "high", "low"].filter((f) => !listed.includes(f));
  return { close: listed.includes("close"), volume: listed.includes("volume"), ohlc: missingOhlc.length === 0,
    missingOhlc, listed };
}

/** How to describe the open/high/low fields without claiming that all of them are missing when only some are. */
export function ohlcLabel(f: FieldState): string {
  if (!f.missingOhlc.length) return "with open/high/low";
  if (f.missingOhlc.length === 3) return "no open/high/low";
  return `OHLC incomplete (missing ${f.missingOhlc.join(", ")})`;
}

/** The price basis as recorded. UNKNOWN is a finding about the raw series, not a statement about any basis assessment. */
export function basisNote(basis: string): string {
  if (!basis) return "Not recorded in this answer.";
  if (basis.toUpperCase() === "UNKNOWN") {
    return "Unknown: the provider's closes may or may not be adjusted for dividends and splits. This is the raw price basis "
      + "as recorded; it says nothing about whether a separate basis assessment exists for this series.";
  }
  return `${basis}: as recorded by the staging service.`;
}

/**
 * The basis outcome the service names in its own reasons, shown apart from the raw basis. It is an echo of the service's
 * own words, never a status this interface decides, and an empty string means the answer names no outcome at all.
 */
export function namedBasisOutcome(h: History): string {
  for (const reason of [...(h.application_reasons.research_close_only ?? []), ...(h.application_reasons.recommendation ?? [])]) {
    const outcome = basisOutcome(reason);
    if (outcome) return outcome;
  }
  return "";
}

export interface Counts {
  copies: number;
  current: number;
  researchAllowed: number;
  recommendationAdmitted: number;
  withBlockingIssue: number;
}

/** Tallies of the statuses the service reported. No score, no percentage and no inferred eligibility. */
export function summarize(histories: History[]): Counts {
  return {
    copies: histories.length,
    current: histories.filter((h) => h.current).length,
    researchAllowed: histories.filter((h) => closeOnlyStatus(h).state === "SUITABLE_LIMITED").length,
    recommendationAdmitted: histories.filter((h) => recommendationStatus(h).state === "ADMITTED").length,
    withBlockingIssue: histories.filter((h) => blockingIssues(h).length > 0).length,
  };
}

export const FILTERS = [
  { id: "all", label: "All copies" },
  { id: "current", label: "Current copies" },
  { id: "research", label: "Close-only research allowed" },
  { id: "blocked", label: "Recommendation blocked" },
  { id: "issues", label: "Has an open blocking issue" },
] as const;

export type FilterId = (typeof FILTERS)[number]["id"];

/** Search over the identifiers the answer actually carries (there is no security name in this payload). */
export function filterHistories(histories: History[], text: string, filter: FilterId): History[] {
  const keep: Record<FilterId, (h: History) => boolean> = {
    all: () => true,
    current: (h) => h.current,
    research: (h) => closeOnlyStatus(h).state === "SUITABLE_LIMITED",
    blocked: (h) => recommendationStatus(h).state === "NOT_ADMITTED",
    issues: (h) => blockingIssues(h).length > 0,
  };
  return histories.filter((h) => keep[filter](h) && matches(text, [h.symbol, h.isin, h.series_id, h.capture_id]));
}
