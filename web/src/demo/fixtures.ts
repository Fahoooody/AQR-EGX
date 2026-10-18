// Synthetic fixtures for the readiness demo page. Every identifier here is invented: nothing in this file comes from a
// real home, a collector capture or a live provider. The shapes match the egx-api/1 contracts so the demo exercises the
// same validation, rendering and error paths as the application; the values are chosen to cover the statuses the staging
// service can report, not to describe any real security.
import type { z } from "zod";
import type * as S from "../schemas";

export type History = z.infer<typeof S.CandidateHistory>;

const SHA = (c: string) => c.repeat(64);

export const META: z.infer<typeof S.Meta> = {
  api_version: "egx-api/1", mode: "real", demo: false, origins: [], context: "STAGING_DESCRIPTIVE",
  generated_at: "2026-10-18T09:00:00Z", report: null, notes: ["Research-only data: not admitted for recommendations."],
};

const base = {
  source: "SYNTHETIC_CANDIDATE_PACKAGE", label: "RESEARCH_ONLY synthetic history (price basis UNKNOWN; close and volume only)",
  currency: "EGP", price_basis: "UNKNOWN", derived_from: null as string | null,
  raw_sha256: SHA("a"), raw_verified_by_application: false, raw_verification: null as History["raw_verification"],
  null_volume: 0, zero_volume: 0, required_return_masks: [] as string[], matrix_masks: null,
  package_eligibility: { descriptive_charts: "ALLOWED", close_only_research: "ALLOWED", ohlc_replay: "DENIED",
    recommendations: "DENIED" } as Record<string, string>,
  reconciliation: [] as History["reconciliation"], issues: [] as History["issues"],
};

export const HISTORIES: History[] = [
  {
    ...base, series_id: "synth_a", symbol: "SYNTH-ALPHA.CA", isin: "ZZSYNTH0001", current: true,
    first_session: "2025-06-02", last_session: "2026-10-15", rows: 286, fields: ["close", "volume"],
    known_at: "2026-10-16T18:04:12.000000+00:00", capture_id: "20261016T180412000000Z_SYNTHALPHA", null_volume: 3, zero_volume: 11,
    application_use: { research_close_only: "SUITABLE_LIMITED", recommendation: "NOT_ADMITTED",
      research_ohlc: "NOT_SUITABLE", execution_backtest: "DISABLED" },
    application_reasons: {
      research_close_only: [],
      recommendation: ["RAW_UNVERIFIED:raw payload not re-hashed against its recorded sha256",
        "IDENTITY:no dated REAL security version for ZZSYNTH0001", "PERMISSION:not recorded for SYNTHETIC_CANDIDATE_PACKAGE"],
    },
    reconciliation: [{ peer_series_id: "synth_a_peer", status: "IDENTICAL", overlap: 286, equal: 286, differences: 0,
      lineage: "a second copy of the same synthetic evidence, not an independent confirmation" }],
  },
  {
    ...base, series_id: "synth_b", symbol: "SYNTH-BETA.CA", isin: "ZZSYNTH0002", current: true,
    first_session: "2024-02-05", last_session: "2026-10-15", rows: 402, fields: ["close", "volume"],
    known_at: "2026-10-16T18:04:19.000000+00:00", capture_id: "20261016T180419000000Z_SYNTHBETA",
    raw_verified_by_application: true,
    raw_verification: { status: "VERIFIED", verification_id: "crv_synth_2", evidence: "candidate_evidence/blobs/aa/synth_b.bin" },
    application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED",
      research_ohlc: "NOT_SUITABLE", execution_backtest: "DISABLED" },
    application_reasons: {
      research_close_only: ["ISSUE:CROSS_SOURCE_CONFLICT"],
      recommendation: ["ISSUE:CROSS_SOURCE_CONFLICT@-", "STALE:6 sessions behind expected 2026-10-15"],
    },
    issues: [{ kind: "CROSS_SOURCE_CONFLICT", severity: "BLOCKING", detail: "2 differing closes on 402 shared sessions" }],
    reconciliation: [{ peer_series_id: "synth_b_peer", status: "CONFLICT", overlap: 402, equal: 400, differences: 2,
      lineage: "different upstream captures of the same ISIN; neither value is chosen" }],
  },
  {
    ...base, series_id: "synth_c", symbol: "SYNTH-GAMMA.CA", isin: "ZZSYNTH0003", current: false,
    derived_from: "synth_c_raw", first_session: "2023-01-09", last_session: "2025-12-30", rows: 520, fields: ["close", "volume"],
    known_at: "2026-01-02T07:11:00.000000+00:00", capture_id: "20260102T071100000000Z_SYNTHGAMMA",
    application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_CANDIDATE",
      research_ohlc: "NOT_SUITABLE", execution_backtest: "DISABLED" },
    application_reasons: {
      research_close_only: ["superseded derivative (a newer derivation of the same raw source is current)"],
      recommendation: ["not the ISIN's candidate series"],
    },
  },
  {
    ...base, series_id: "synth_d", symbol: "SYNTH-DELTA.CA", isin: "ZZSYNTH0004", current: true,
    first_session: "2026-08-03", last_session: "2026-10-15", rows: 40, fields: ["close", "volume", "open"],
    known_at: null, capture_id: null, raw_sha256: null,
    application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED",
      research_ohlc: "NOT_SUITABLE", execution_backtest: "DISABLED" },
    application_reasons: {
      research_close_only: [
        "basis not event-consistent on this series' own data (UNRESOLVED; event-source selection NO_ACCEPTABLE_SOURCE); "
          + "provider event lists are unverified, so an absent event proves nothing",
        "40 sessions < 120",
      ],
      recommendation: ["FIELDS:close-only (no OHLC)", "BASIS:UNKNOWN"],
    },
  },
  {
    ...base, series_id: "synth_e", symbol: "SYNTH-EPSILON.CA", isin: "ZZSYNTH0005", current: true,
    first_session: "2026-01-05", last_session: "2026-10-15", rows: 190, fields: ["close", "volume"],
    known_at: "2026-10-16T18:04:44.000000+00:00", capture_id: "20261016T180444000000Z_SYNTHEPSILON",
    application_use: { research_close_only: null, recommendation: null },
    application_reasons: {},
  },
  {
    ...base, series_id: "synth_f", symbol: "SYNTHETIC-VERY-LONG-SECURITY-SYMBOL-CA",
    isin: "ZZSYNTHETIC0000000000000000000000006", current: true,
    first_session: "2022-03-14", last_session: "2026-10-15", rows: 940, fields: ["close", "volume"],
    known_at: "2026-10-16T18:05:02.000000+00:00", capture_id: "20261016T180502000000Z_SYNTHETICVERYLONGSECURITYSYMBOL",
    raw_verified_by_application: true,
    raw_verification: { status: "VERIFIED", verification_id: "crv_synth_6", evidence: "candidate_evidence/blobs/ff/synth_f.bin" },
    application_use: { research_close_only: "SUITABLE_LIMITED", recommendation: "ADMITTED",
      research_ohlc: "NOT_SUITABLE", execution_backtest: "DISABLED" },
    application_reasons: { research_close_only: [], recommendation: [] },
  },
];

const points = (n: number, start = 41.5) => Array.from({ length: n }, (_, i) => ({
  session: new Date(Date.UTC(2026, 0, 4) + i * 86_400_000).toISOString().slice(0, 10),
  close: Number((start + Math.sin(i / 7) * 1.6 + i * 0.03).toFixed(3)),
}));

export const CANDIDATE_LIST = {
  meta: META,
  data: {
    imported: true,
    label: "RESEARCH_ONLY synthetic history (price basis UNKNOWN; close and volume only)",
    package_version: "synthetic_candidate_package_demo_1", manifest_sha256: SHA("b"),
    histories: HISTORIES,
    provenance_clarifications: [{ reviewed_service_checkpoint: "synthetic-checkpoint",
      statement: "Synthetic demonstration: the manifest field names a historical base, not a reviewed checkpoint." }],
    forbidden: ["ohlc_replay", "recommendations", "portfolio_valuation", "orders", "production_backtest"],
    commands: ["egxlab staging price-candidate import --review-home <synthetic>"],
  },
};

/** A detail answer for one synthetic history. Returns are withheld with their reason, as a blocked copy really would. */
export function candidateDetail(id: string) {
  const h = HISTORIES.find((x) => x.series_id === id) ?? HISTORIES[0]!;
  const pts = points(24, 40 + id.length);
  return {
    meta: META,
    data: {
      history: h,
      chart_label: "Reported closes only - price basis UNKNOWN - no open/high/low, no candlesticks",
      points: pts,
      volume: pts.map((p, i) => ({ session: p.session, volume: i % 9 === 4 ? null : 120_000 + i * 3_100 })),
      returns: null,
      returns_refused: "Synthetic demonstration: returns are withheld while an open BLOCKING issue applies to this series.",
      uses: [
        { use: "descriptive_charts", package_decision: "ALLOWED", application_decision: "ALLOWED_LABELLED",
          reasons: ["Reported closes only; no open/high/low is reconstructed."] },
        { use: "close_only_research", package_decision: "ALLOWED",
          application_decision: h.application_use.research_close_only ?? null,
          reasons: h.application_reasons.research_close_only ?? [] },
        { use: "ohlc_replay", package_decision: "DENIED",
          application_decision: h.application_use.research_ohlc ?? null,
          reasons: ["no open/high/low in this source"] },
        { use: "recommendations", package_decision: "DENIED",
          application_decision: h.application_use.recommendation ?? null,
          reasons: h.application_reasons.recommendation ?? [] },
        { use: "portfolio_valuation", package_decision: "DENIED", application_decision: "NEVER",
          reasons: ["Holdings are valued only with admitted report prices."] },
        { use: "orders", package_decision: "DENIED", application_decision: "NEVER",
          reasons: ["This program never places orders."] },
        { use: "production_backtest", package_decision: "DENIED", application_decision: "NEVER",
          reasons: ["Strategy tests read only admitted prices of the configured home."] },
      ],
    },
  };
}
