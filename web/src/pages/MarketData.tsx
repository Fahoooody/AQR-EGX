// Market data: what the collector and the information service actually returned, read from one built snapshot
// (CONTRACT.md §3–§4, context ``MARKET_DATA``). Descriptive only. Nothing on this page admits a price to a report, a
// forecast, a portfolio value, a backtest or a recommendation, and no read here changes an analytical admission status.
//
// Two things are deliberately kept apart everywhere below:
//   * the three display labels (Observed / Checked / Needs review), which describe the evidence for a displayed value;
//   * ``admission.research_admission``, which is the analytical admission and is shown as its own field, unchanged.
// A value the snapshot does not carry is shown as "not stated" (the source said nothing) or "Not available" (the snapshot
// carries no such figure). Neither is ever shown as zero, and no number here is computed by this page.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { api, ApiError, invalidateMarketData } from "../api";
import { DatedLine } from "../charts";
import { day, isHttpUrl, money, num, stamp, toNumber, UNAVAILABLE, type UrlState } from "../lib";
import type {
  TAerEventRow, TAerNewsRow, TAerQuoteRow,
  TMarketAnnouncement, TMarketComponent, TMarketCorporateAction, TMarketDataStatus, TMarketFinancialSummary,
  TMarketSecurityCard, TMarketSecurityRow, TMarketStates, TOfficialNoticeFeed,
} from "../schemas";
import { SimplePageNav } from "../simple/SimplePageNav";
import { OfficialNotices } from "./OfficialNotices";
import { MarketPulse } from "./MarketPulse";
import { BCard, BHead, BPage } from "../shell/Bento";
import { TickStrip } from "./overview/charts";
import { ScrollRegion } from "../scrollRegion";
import {
  ArabicName, type Column, Empty, ErrorBox, Loading, Note, Pill, Section, SourceAddress, Table, Tile,
} from "../ui";

/**
 * The command that builds a snapshot. CONTRACT.md §3 names the file and the builder id (`egxlab.market.build/1`) but not
 * the CLI verb; the builder ships `egxlab market build` (src/egxlab/cli.py, the `market build` sub-parser), and the
 * service's own "no snapshot" reason names it with its required arguments. This constant is only used when the service's
 * reason does not already name the command, so the owner is never told to run something twice or told the wrong thing.
 */
const BUILD_COMMAND = "egxlab market build";

/** A field the source did not state. Distinct from UNAVAILABLE ("the snapshot carries no such figure"). */
const NOT_STATED = "not stated";

type Tone = "good" | "warn" | "bad" | "neutral" | "info";

const STATE_LABEL: Record<TMarketComponent["state"], string> = {
  OK: "OK", PARTIAL: "Partial", STALE: "Stale", FAILED: "Failed", BLOCKED: "Blocked", UNAVAILABLE: "Unavailable",
};
const STATE_TONE: Record<TMarketComponent["state"], Tone> = {
  OK: "good", PARTIAL: "warn", STALE: "warn", FAILED: "bad", BLOCKED: "bad", UNAVAILABLE: "neutral",
};
const STATE_ICON: Record<TMarketComponent["state"], string> = {
  OK: "check", PARTIAL: "warn", STALE: "warn", FAILED: "block", BLOCKED: "block", UNAVAILABLE: "info",
};

const TYPE_LABEL: Record<string, string> = {
  EQUITY: "Equity", RIGHTS: "Rights", BOND: "Bond", FUND: "Fund", INDEX: "Index", UNKNOWN: "Unknown type",
};

/** How each basis was established, in words. A basis is never presented as if it were a printed unit note. */
const BASIS_TEXT: Record<string, string> = {
  SOURCE_LABEL: "taken from the source's own label",
  SOURCE_FIELD: "taken from a field the source supplied",
  SOURCE_NAME: "taken from the name the source gave the instrument",
  MASTER: "taken from the security master",
  DOCUMENT: "stated in the document",
  INFERRED_FROM_CROSS_CATEGORY_RATIO: "inferred from a cross-category ratio",
  UNRESOLVED: "not established",
};

const ACTION_LABEL: Record<TMarketCorporateAction["kind"], string> = {
  DIVIDEND: "Dividend", BONUS: "Bonus issue", SPLIT: "Split", REVERSE_SPLIT: "Reverse split", RIGHTS: "Rights issue",
  UNKNOWN: "Unknown kind",
};

/** What kind of period a statement covers. `NOT_A_DISTINCT_PERIOD` is LEDGER's determination that a block reproduces
 * another period's figures; it is said plainly so the figures are never read as a separate quarter. */
const PERIOD_KIND_TEXT: Record<string, string> = {
  ANNUAL_FULL_YEAR: "full-year annual figures",
  ANNUAL: "annual figures",
  THREE_MONTH_Q1: "three months (Q1)",
  THREE_MONTH_Q2: "three months (Q2)",
  THREE_MONTH_Q3: "three months (Q3)",
  THREE_MONTH_Q4: "three months (Q4)",
  INTERIM_Q1: "interim (Q1)",
  INTERIM_Q2: "interim (Q2)",
  INTERIM_Q3: "interim (Q3)",
  INTERIM_Q4: "interim (Q4)",
  NOT_A_DISTINCT_PERIOD: "not a separate period (this block repeats the annual figures)",
  UNKNOWN: "period not established",
};

/** Units as words. The raw token is shown beside it so the stored value is never lost. */
const UNITS_TEXT: Record<string, string> = {
  EGP: "EGP",
  EGP_THOUSAND: "EGP thousands", EGP_THOUSANDS: "EGP thousands",
  EGP_MILLION: "EGP millions", EGP_MILLIONS: "EGP millions",
  UNKNOWN: "not stated",
};

/** Scope. `NOT_STATED_IN_SOURCE` is a fact about the document, not a third kind of consolidation. */
const SCOPE_TEXT: Record<string, string> = {
  CONSOLIDATED: "consolidated", STANDALONE: "standalone",
  NOT_STATED_IN_SOURCE: "not stated by the source", UNKNOWN: "not stated by the source",
};

/**
 * How a quote's recency reads. `FRESHNESS_UNKNOWN` is deliberately neutral, not a warning: it says recency cannot be
 * established (the session label is never calendar-verified here), which is the absence of a claim rather than a bad
 * value. It must not be dressed as an error or coloured like `STALE`, which asserts that the quote is known to be old.
 */
const FRESHNESS: Record<string, { label: string; tone: Tone; icon: string; help: string }> = {
  FRESH: { label: "Fresh", tone: "good", icon: "check", help: "Collected recently enough to be current." },
  STALE: { label: "Stale", tone: "warn", icon: "warn", help: "The observation is older than the freshness window." },
  MISSING: { label: "Missing", tone: "neutral", icon: "block", help: "No price was collected." },
  FRESHNESS_UNKNOWN: {
    label: "Freshness unknown", tone: "neutral", icon: "info",
    help: "Recency cannot be established: the session label is not calendar-verified. This does not say the quote is old.",
  },
};

function freshnessOf(state: string): { label: string; tone: Tone; icon: string; help: string } {
  return FRESHNESS[state] ?? {
    label: state.toLowerCase().replace(/_/g, " "), tone: "neutral", icon: "info",
    help: "This program does not recognise this freshness state.",
  };
}

/**
 * T-071. How the SERVED snapshot reads. These words describe recorded clocks and the build's own verdict, not a
 * verified trading calendar: the calendar note is shown with every state, so "Recently published" can never be read as
 * "this is today's verified EGX session". A partial keeps every reason the build recorded.
 */
const DATA_STATE: Record<TMarketDataStatus["state"], { label: string; tone: Tone; icon: string; help: string }> = {
  MISSING: { label: "Missing", tone: "bad", icon: "block", help: "No market snapshot is being served to this home." },
  STALE: {
    label: "Stale", tone: "warn", icon: "warn",
    help: "An older snapshot is still served: no newer capture has been published within the freshness window.",
  },
  PARTIAL: {
    label: "Partial", tone: "warn", icon: "warn",
    help: "A snapshot was published, but some collection components did not deliver. Their reasons are listed below.",
  },
  RECENT: {
    label: "Recently published", tone: "good", icon: "check",
    help: "A snapshot was published within the freshness window and its build verdict is OK.",
  },
  UNKNOWN: {
    label: "Status unknown", tone: "neutral", icon: "info",
    help: "A recorded clock or the build verdict cannot be read, so freshness and completeness are not established.",
  },
};

/** Short words for the header chip: `.ob-chip` does not wrap, so a long label would overflow at phone width (review F4). */
const DATA_CHIP: Record<TMarketDataStatus["state"], string> = {
  MISSING: "Missing", STALE: "Stale", PARTIAL: "Partial", RECENT: "Recent", UNKNOWN: "Unknown",
};

function dataStatusLabel(state: TMarketDataStatus["state"] | undefined): string {
  return state ? DATA_CHIP[state] : "Served";
}

function DataStatusBlock({ s }: { s: TMarketDataStatus }) {
  const v = DATA_STATE[s.state];
  return (
    <div className="card stack" style={{ gap: 6 }} data-testid="market-data-status">
      <div className="row" style={{ alignItems: "center", gap: 8 }}>
        <Pill tone={v.tone} icon={v.icon}>{v.label}</Pill>
        <span className="small">{v.help}</span>
      </div>
      <p className="tiny" style={{ margin: 0 }}>
        {s.as_of_utc ? `As of ${stamp(s.as_of_utc)}` : "No recorded as-of time"}
        {s.age_days === null ? "" : ` · ${s.age_days} elapsed day${s.age_days === 1 ? "" : "s"} since the recorded as-of time`}
        {` · ${s.basis}`}.
      </p>
      {s.reasons.length ? (
        <ul className="points tiny" style={{ margin: 0 }}>
          {s.reasons.map((r, i) => <li key={i}>{r}</li>)}
        </ul>
      ) : null}
      <Note tone="neutral" icon="info">
        {s.calendar_note} <strong>Calendar status: {s.calendar_verified ? "VERIFIED" : "UNVERIFIED"}.</strong>
      </Note>
    </div>
  );
}

function tokenText(map: Record<string, string>, token: string): string {
  return map[token] ?? token.toLowerCase().replace(/_/g, " ");
}

/** A token from a closed vocabulary, shown as words ("PARSED_RESEARCH_ONLY" → "parsed research only"). */
function humanize(token: string): string {
  return token.toLowerCase().replace(/_/g, " ");
}

/**
 * A basis field that carries a sentence rather than a short token. The builder puts long explanations in `*_basis` fields,
 * and wrapping one in brackets after a label reads as though the label meant it. Such a field is shown as its own note.
 */
function isProse(s: string | null | undefined): boolean {
  return !!s && (s.includes(" ") || s.length > 32);
}

function basisText(basis: string | null | undefined): string {
  if (!basis) return BASIS_TEXT.UNRESOLVED!;
  return BASIS_TEXT[basis] ?? basis.toLowerCase().replace(/_/g, " ");
}

function ageText(days: number | null): string {
  if (days === null) return "age not recorded";
  if (days < 0) return `${-days} day${days === -1 ? "" : "s"} after the build`;
  if (days === 0) return "collected today";
  return days === 1 ? "1 day old" : `${days} days old`;
}

/** The provider's label lag, which is not the observation's age: 0 means the label names the capture's own day. */
function lagText(days: number | null): string {
  if (days === null) return "lag not recorded";
  if (days === 0) return "label matches the capture day";
  if (days < 0) return `label ${-days} day${days === -1 ? "" : "s"} after the capture`;
  return `label ${days} day${days === 1 ? "" : "s"} before the capture`;
}

function orNotStated(v: string | null | undefined, fmt: (s: string) => string = (s) => s): string {
  return v ? fmt(v) : NOT_STATED;
}

function fig(v: unknown): number | string | null {
  return typeof v === "number" || typeof v === "string" ? v : null;
}

function str(v: unknown): string | null {
  return typeof v === "string" ? v : null;
}

/** A figure the snapshot derived rather than observed (e.g. ``close_times_volume``). Kept loose on purpose. */
interface DerivedFigure { amount: number | string | null; currency: string | null; kind: string | null; note: string | null }

function derivedFigure(derived: Record<string, unknown>, key: string): DerivedFigure | null {
  const raw = derived[key];
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  return { amount: fig(r.amount), currency: str(r.currency), kind: str(r.kind), note: str(r.note) };
}

// ------------------------------------------------------------------------------------------------ small pieces

/** The three display labels, and only those three, with an icon and words (never colour alone). */
function LabelPill({ label }: { label: string }) {
  const tone: Tone = label === "Checked" ? "good" : label === "Needs review" ? "warn" : "neutral";
  const icon = label === "Checked" ? "check" : label === "Needs review" ? "warn" : "info";
  return <Pill tone={tone} icon={icon}>{label}</Pill>;
}

function Labels({ labels }: { labels: string[] }) {
  if (!labels.length) return <span className="tiny">no display label recorded</span>;
  return <span className="row" style={{ gap: 4 }}>{labels.map((l) => <LabelPill key={l} label={l} />)}</span>;
}

/**
 * The analytical admission, shown as its own field. A display label never stands in for it and this page never changes it.
 */
function Admission({ admission }: { admission: Record<string, unknown> }) {
  const status = str(admission.research_admission);
  const reason = str(admission.reason);
  return (
    <div className="stack" style={{ gap: 2 }}>
      <div className="row" style={{ gap: 8 }}>
        <span className="tiny">Analytical admission (a separate field, unchanged by this page):</span>
        <Pill tone={status === "ADMITTED" ? "good" : "neutral"} icon={status === "ADMITTED" ? "check" : "info"}>
          {status ?? "not recorded"}
        </Pill>
      </div>
      {reason ? <span className="tiny">{reason}</span> : null}
    </div>
  );
}

/** A non-equity instrument is never silently mixed in with ordinary shares: the words say so, not the colour. */
function InstrumentType({ type, basis }: { type: string; basis?: string }) {
  const share = type === "EQUITY";
  return (
    <div className="stack" style={{ gap: 2 }}>
      <Pill tone={share ? "neutral" : "info"} icon={share ? undefined : "warn"}>{TYPE_LABEL[type] ?? type}</Pill>
      {share ? null : <span className="instrument-note">not an ordinary share</span>}
      {basis ? <span className="instrument-note">type {basisText(basis)}</span> : null}
    </div>
  );
}

function Lineage({ rows }: { rows: { label: string; value: ReactNode }[] }) {
  return (
    <dl className="kv small" style={{ margin: 0 }}>
      {rows.map((r) => <div key={r.label} style={{ display: "contents" }}><dt>{r.label}</dt><dd>{r.value}</dd></div>)}
    </dl>
  );
}

// ------------------------------------------------------------------------------------------------ status strip

function ComponentCard({ c }: { c: TMarketComponent }) {
  const ls = c.latest_success;
  const la = c.latest_attempt;
  const ok = c.state === "OK";
  const successRows = ls && typeof ls.rows === "number" ? ls.rows : null;
  const attemptError = la ? str(la.error) : null;
  const attemptStatus = la ? str(la.status) : null;
  const count = (v: number | null | undefined) => (v === null || v === undefined ? "not recorded" : String(v));
  return (
    <div className="market-component" data-state={c.state}>
      <div className="row" style={{ gap: 8, alignItems: "center" }}>
        <Pill tone={STATE_TONE[c.state] ?? "neutral"} icon={STATE_ICON[c.state] ?? "info"}>
          {STATE_LABEL[c.state] ?? c.state}
        </Pill>
        <strong className="market-name">{c.label}</strong>
      </div>
      <p className="small" style={{ margin: "6px 0 0" }}>
        {ls ? (
          <>
            Last succeeded
            {str(ls.session_date) ? <> on <strong>{day(str(ls.session_date))}</strong></> : <> (no session date recorded)</>}
            {str(ls.collected_at_utc) ? <> — collected {stamp(str(ls.collected_at_utc))}</> : null}
            {successRows === null ? "" : `, ${successRows} rows`}, {ageText(c.freshness_days)}.
          </>
        ) : <>No successful collection is recorded for this component.</>}
      </p>
      {la && attemptStatus && attemptStatus !== "succeeded" ? (
        <p className="small" style={{ margin: "4px 0 0" }}>
          Last attempt {str(la.session_date) ? `on ${day(str(la.session_date))}` : "(no session date recorded)"}:{" "}
          <strong>{attemptStatus}</strong>{attemptError ? ` — ${attemptError}` : ""}.
        </p>
      ) : null}
      {c.coverage ? (
        <p className="tiny" style={{ margin: "4px 0 0" }}>
          Advertised {count(c.coverage.advertised)} · returned {count(c.coverage.returned)} · accepted{" "}
          {count(c.coverage.accepted)} · rejected {count(c.coverage.rejected)}
          {Object.entries(c.coverage.rejected_reasons).length
            ? ` (${Object.entries(c.coverage.rejected_reasons).map(([k, v]) => `${k.toLowerCase().replace(/_/g, " ")}: ${v}`).join(", ")})`
            : ""}
          . A partial universe is shown as partial.
        </p>
      ) : null}
      {c.recovered ? (
        <p className="tiny" style={{ margin: "4px 0 0" }}>
          {str(c.recovered.note) ?? "Rebuilt from retained raw pages."}
          {str(c.recovered.capture) ? ` Capture ${str(c.recovered.capture)}.` : ""}
        </p>
      ) : null}
      {!ok && c.errors.length ? (
        <ul className="points small" style={{ margin: "6px 0 0" }}>
          {c.errors.map((e) => (
            <li key={e.code}><strong>{e.code}</strong>: {e.text}{e.action ? ` What to do: ${e.action}` : ""}</li>
          ))}
        </ul>
      ) : null}
      {c.notes.length ? (
        <ul className="points tiny" style={{ margin: "6px 0 0" }}>{c.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ security detail

function formatPriceWithCurrency(value: number | string | null | undefined, currency: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return UNAVAILABLE;
  return currency ? money(value, currency) : num(value);
}

function QuoteBlock({ card }: { card: TMarketSecurityCard }) {
  const q = card.latest_quote;
  const ps = card.price_status ?? null;
  const qFail = ps?.quote_feed_failure ?? null;
  const conflict = ps?.date_conflict ?? null;

  if (!q) {
    return (
      <div className="stack" style={{ gap: 10 }}>
        {qFail ? (
          <Note tone="bad" icon="block">
            <strong>
              {qFail.label} capture {qFail.state.toLowerCase()}
              {qFail.code ? ` (${qFail.code})` : ""}
              {qFail.attempt_date ? ` on ${day(qFail.attempt_date)}` : ""}.
            </strong>{" "}
            {qFail.reason}
          </Note>
        ) : null}
        <Note tone="neutral" icon="info">
          No price observation has been collected for this security. That is recorded as missing, not as a zero price.
          Without affirmative dated exchange evidence, the reason (no trades, suspension, or missing fetch) remains unresolved.
        </Note>
      </div>
    );
  }
  // The currency belongs to the security, not to the quote record: it is shown only when the snapshot records one.
  const price = formatPriceWithCurrency(q.price, card.currency);
  const unverified = q.session_label_state !== "VERIFIED";
  const freshness = freshnessOf(q.state);
  const labelHeading = unverified ? "Price date (source label)" : "Session label";
  return (
    <div className="stack" style={{ gap: 10 }}>
      {qFail ? (
        <Note tone="bad" icon="block">
          <strong>
            Latest {qFail.label} capture {qFail.state.toLowerCase()}
            {qFail.code ? ` (${qFail.code})` : ""}
            {qFail.attempt_date ? ` on ${day(qFail.attempt_date)}` : ""}.
          </strong>{" "}
          {qFail.reason}{" "}
          The displayed price ({price}) is carried forward from{" "}
          {q.session_label
            ? `${unverified ? "source session label " : ""}${day(q.session_label)}`
            : "an undated earlier capture"}
          {q.collected_at_utc ? ` (collected ${stamp(q.collected_at_utc)})` : ""}
          {qFail.attempt_date ? `, not from the failed ${day(qFail.attempt_date)} attempt` : ""}.
        </Note>
      ) : null}
      {conflict ? (
        <Note tone="warn" icon="warn">
          <strong>Sources report different dates — both readings preserved (quote not re-dated).</strong>{" "}
          {conflict.quote_source} reports {formatPriceWithCurrency(conflict.quote_price, card.currency)} with{" "}
          {conflict.quote_session_label_state !== "VERIFIED" ? "unverified source session label " : "session label "}
          <strong>{day(conflict.quote_session_label)}</strong>, while {conflict.history_source} ends on{" "}
          <strong>{day(conflict.history_last_session)}</strong>
          {conflict.history_last_close !== null && conflict.history_last_close !== undefined
            ? ` (${formatPriceWithCurrency(conflict.history_last_close, card.currency)})`
            : ""}
          {conflict.history_close_on_quote_date !== null && conflict.history_close_on_quote_date !== undefined
            ? ` and records ${formatPriceWithCurrency(conflict.history_close_on_quote_date, card.currency)} on ${day(conflict.quote_session_label)}`
            : ""}.
        </Note>
      ) : null}
      <div className="tiles">
        <Tile label="Latest observed price" value={price}
          help={`Field “${q.price_field}” as returned by ${q.source}.`} />
        <Tile label={labelHeading} value={day(q.session_label)}
          help={q.session_label_state === "VERIFIED"
            ? "Confirmed against an independent record."
            : "The source's own unverified label. It has not been confirmed by a second record."} />
        <Tile label="Collected" value={stamp(q.collected_at_utc)}
          help="When the collector fetched this quote. Distinct from the price date and snapshot build time." />
        <Tile label="Age of the observation" value={ageText(q.age_days)}
          help="From the capture that observed the price to this build." />
        <Tile label="Session label lag" value={lagText(q.session_label_lag_days ?? null)}
          help="From the source's session label to the capture. This is the provider's lag, not the observation's age." />
        <Tile label="Freshness" value={
          <Pill tone={freshness.tone} icon={freshness.icon}>{freshness.label}</Pill>
        } help={freshness.help} />
      </div>
      {unverified ? (
        <Note tone="warn" icon="warn">
          <strong>Needs review: the session label is not verified.</strong> {q.session_label_state === "MISSING"
            ? "The source gave no session label for this price."
            : "The price is shown with the source's own date label, and nothing here treats it as a confirmed close."}
        </Note>
      ) : null}
      <details>
        <summary>Where this price came from</summary>
        <div className="inner">
          <Lineage rows={[
            { label: "Source", value: q.source },
            { label: "Field", value: <code>{q.price_field}</code> },
            { label: "Price date (source label)", value: q.session_label ? `${day(q.session_label)} (${q.session_label_state})` : NOT_STATED },
            { label: "Written by the source", value: q.write_time ? <code title="As written by the source, not parsed here">{q.write_time}</code> : NOT_STATED },
            { label: "Collected", value: stamp(q.collected_at_utc) },
            { label: "Snapshot built", value: ps?.snapshot_built_at_utc ? stamp(ps.snapshot_built_at_utc) : NOT_STATED },
            { label: "Capture", value: q.capture ? <code className="hash">{q.capture}</code> : NOT_STATED },
            { label: "Source address", value: q.source_url ? <SourceAddress href={q.source_url} /> : NOT_STATED },
            { label: "Raw record hash", value: q.raw_sha256 ? <code className="hash">{q.raw_sha256}</code> : NOT_STATED },
          ]} />
        </div>
      </details>
    </div>
  );
}

/** How many sessions the chart asks for. The route takes the LAST n points, so this is a recent window, and the panel
 * says when it is a window rather than the whole series. */
const HISTORY_WINDOW = 250;

/** The list asks for the server's maximum (it caps at 1000). EGX lists ~224 instruments, so one page carries the whole
 * universe; if a home ever holds more, the count line says "returned of total" rather than truncating in silence. */
const LIST_LIMIT = 1000;

function HistoryBlock({ card, isin, name, h, theme }: {
  card: TMarketSecurityCard; isin: string; name: string; h: TMarketSecurityCard["history"]; theme: string;
}) {
  // Only ask for the series when the card says there is one: a card with no history is a recorded fact, not a failed read.
  const hasHistory = h?.available === true;
  const series = useQuery({
    queryKey: ["market-history", isin], queryFn: () => api.marketHistory(isin, HISTORY_WINDOW),
    enabled: hasHistory, retry: false,
  });

  if (!h) return <Note tone="neutral" icon="info">The snapshot records no price history for this security.</Note>;
  if (!h.available) {
    return (
      <Note tone="warn" icon="block">
        <strong>No usable price history.</strong>
        {h.notes.length ? <ul className="points small">{h.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
          : <p className="small" style={{ margin: "4px 0 0" }}>The snapshot holds no admitted history for this security.</p>}
      </Note>
    );
  }

  // A 404 here means no history was built for this security. That is the card's own recorded state, not an error page:
  // the card's reason is shown instead, and the rest of the page is untouched.
  const missing = series.error instanceof ApiError && series.error.status === 404;
  const basis = series.data?.data.price_basis ?? h.price_basis ?? "UNKNOWN";

  // Closing prices only. A session whose close is null is left out rather than plotted as zero, and the count is stated
  // so the line is never mistaken for a complete series.
  const all = series.data?.data.points ?? [];
  const drawn = all
    .map((p) => ({ date: p.session, value: toNumber(p.close) }))
    .filter((p): p is { date: string; value: number } => p.value !== null);
  const omitted = all.length - drawn.length;

  const q = card.latest_quote;
  const ps = card.price_status ?? null;
  const qFail = ps?.quote_feed_failure ?? null;
  const hFail = ps?.history_feed_failure ?? null;
  const lastPlottedDate = drawn.length ? drawn[drawn.length - 1]!.date : h.last_session;
  const quoteNewerThanHistory = Boolean(
    q?.session_label && lastPlottedDate && lastPlottedDate < q.session_label
  );
  const historyNewerThanQuote = Boolean(
    q?.session_label && lastPlottedDate && lastPlottedDate > q.session_label
  );
  const conflict = ps?.date_conflict ?? null;
  const seriesBuiltAt = series.data?.data.built_at_utc ?? ps?.snapshot_built_at_utc ?? null;

  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="tiles">
        <Tile label="Last plotted close" value={day(lastPlottedDate)}
          help={h.n_rows === null ? "Row count not recorded." : `${day(h.first_session)} – ${day(h.last_session)} (${h.n_rows} dated rows).`} />
        <Tile label="Source" value={h.source ?? NOT_STATED} />
        <Tile label="Price basis" value={h.price_basis ?? NOT_STATED}
          help="What the price is a price of, as recorded. “UNKNOWN” means it was not established." />
        <Tile label="Quality" value={h.quality ? humanize(h.quality) : NOT_STATED} />
      </div>

      {hFail ? (
        <Note tone="bad" icon="block">
          <strong>
            Latest {hFail.label} capture {hFail.state.toLowerCase()}
            {hFail.code ? ` (${hFail.code})` : ""}
            {hFail.attempt_date ? ` on ${day(hFail.attempt_date)}` : ""}.
          </strong>{" "}
          {hFail.reason} Chart ends on <strong>{day(lastPlottedDate)}</strong>.
        </Note>
      ) : null}

      {qFail ? (
        <Note tone="warn" icon="warn">
          <strong>
            Chart ends on {day(lastPlottedDate)} — latest {qFail.label} capture {qFail.state.toLowerCase()}
            {qFail.code ? ` (${qFail.code})` : ""}.
          </strong>{" "}
          {qFail.reason}
          {seriesBuiltAt
            ? ` The series file was built ${stamp(seriesBuiltAt)}, which is the build time — not a newer price date.`
            : ""}
        </Note>
      ) : null}

      {quoteNewerThanHistory && q?.session_label ? (
        <Note tone="warn" icon="warn">
          <strong>
            Chart ends on {day(lastPlottedDate)} — newer quote is outside plotted history.
          </strong>{" "}
          The latest observed quote ({formatPriceWithCurrency(q.price, card.currency)},{" "}
          {q.session_label_state !== "VERIFIED" ? "unverified source session label " : "session label "}
          <strong>{day(q.session_label)}</strong>) is newer than the last plotted close ({day(lastPlottedDate)}).
          Dates after {day(lastPlottedDate)} are not yet in the staged price history.
        </Note>
      ) : null}

      {historyNewerThanQuote && q?.session_label ? (
        <Note tone="warn" icon="warn">
          <strong>
            Source date disagreement — chart ends on {day(lastPlottedDate)} while quote label is {day(q.session_label)}.
          </strong>{" "}
          {conflict
            ? `${conflict.history_source} ends on ${day(conflict.history_last_session)}`
              + (conflict.history_last_close !== null && conflict.history_last_close !== undefined
                ? ` (${formatPriceWithCurrency(conflict.history_last_close, card.currency)})` : "")
              + (conflict.history_close_on_quote_date !== null && conflict.history_close_on_quote_date !== undefined
                ? ` and records ${formatPriceWithCurrency(conflict.history_close_on_quote_date, card.currency)} on ${day(conflict.quote_session_label)}` : "")
              + `, whereas ${conflict.quote_source} reports ${formatPriceWithCurrency(conflict.quote_price, card.currency)} with `
              + `${conflict.quote_session_label_state !== "VERIFIED" ? "unverified source session label " : "session label "}${day(conflict.quote_session_label)}. `
              + "Both readings are preserved; the quote is not re-dated."
            : `${h.source ?? "Price history"} ends on ${day(lastPlottedDate)}, while ${q.source} market-watch labels `
              + `${formatPriceWithCurrency(q.price, card.currency)} with ${day(q.session_label)}. Both readings are preserved; the quote is not re-dated.`}
        </Note>
      ) : null}

      <Note tone="warn" icon="warn">
        <strong>Price basis: {basis}.</strong>{" "}
        {basis === "UNKNOWN"
          ? "The source does not state what this price is a price of — for example whether it is adjusted for splits or dividends — so it is drawn exactly as recorded and is descriptive only."
          : "The source states the price basis; it is drawn as recorded."}
      </Note>

      {series.isLoading ? <Loading what="Loading the dated closes" /> : null}
      {missing ? (
        <Note tone="warn" icon="block">
          <strong>No dated prices were found for this security.</strong>{" "}
          {h.notes.length
            ? <ul className="points small">{h.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
            : <span className="small">The snapshot records that a history exists, but the history itself was not built.</span>}
        </Note>
      ) : null}
      {series.error && !missing ? <ErrorBox error={series.error} /> : null}

      {series.data ? (
        drawn.length ? (
          <>
            <DatedLine points={drawn} theme={theme} label={`${name} closing prices (price basis ${basis})`}
              valueLabel={`Close (price basis ${basis})`} />
            <p className="tiny" style={{ margin: 0 }}>
              Last plotted close: <strong>{day(drawn[drawn.length - 1]!.date)}</strong> ({drawn.length} dated closes from{" "}
              {day(drawn[0]!.date)} to {day(drawn[drawn.length - 1]!.date)}, drawn as stored).
              {h.n_rows !== null && all.length < h.n_rows
                ? ` This is the most recent ${all.length} of ${h.n_rows} sessions the history holds.` : ""}
              {omitted > 0
                ? ` ${omitted} ${omitted === 1 ? "session has" : "sessions have"} no close in this window and ${omitted === 1 ? "is" : "are"} not drawn; the line joins across ${omitted === 1 ? "it" : "them"}.` : ""}
              {" "}Volume is carried with each dated row but is not drawn here. Calendar status is unverified, so non-adjacent dates are not classified as missing trading sessions.
            </p>
            {series.data.data.note
              ? <p className="tiny" style={{ margin: 0 }}>{series.data.data.note}</p>
              : <p className="tiny" style={{ margin: 0 }}>
                Closing prices only: no open, high or low is supplied, so no candlestick is drawn and none is invented.
              </p>}
            {series.data.data.built_at_utc ? (
              <p className="tiny" style={{ margin: 0 }}>
                Series file built {stamp(series.data.data.built_at_utc)} from {series.data.data.source} (build time is not the last plotted price date).
              </p>
            ) : null}
          </>
        ) : (
          <Note tone="warn" icon="warn">The history was read but holds no dated close in this window, so there is nothing to draw.</Note>
        )
      ) : null}

      {h.series_id ? <p className="tiny" style={{ margin: 0 }}>Staged series <code className="hash">{h.series_id}</code>.</p> : null}
      {/* The 404 branch above has already printed the card's reason; printing it twice would read as two findings. */}
      {h.notes.length && !missing ? <ul className="points tiny">{h.notes.map((n, i) => <li key={i}>{n}</li>)}</ul> : null}
    </div>
  );
}

function NumbersBlock({ card }: { card: TMarketSecurityCard }) {
  const tv = card.traded_value;
  const estimate = derivedFigure(card.derived, "close_times_volume");
  return (
    <div className="stack" style={{ gap: 12 }}>
      <div className="tiles">
        <Tile label="Volume (shares)" value={num(card.volume?.value, 0)}
          help={card.volume ? `State: ${card.volume.state}${card.volume.source ? ` · ${card.volume.source}` : ""}` : "Not collected."} />
        <Tile label="Traded value (reported)" value={tv ? (tv.currency ? money(tv.amount, tv.currency) : num(tv.amount)) : UNAVAILABLE}
          help={tv
            ? (tv.kind === "ACTUAL_REPORTED"
              ? `Reported by the source for the session${tv.source ? ` (${tv.source})` : ""}.`
              : `Kind: ${tv.kind.toLowerCase().replace(/_/g, " ")}.`)
            : "Not collected."} />
        <Tile label="Trades" value={num(card.trade_count?.value, 0)}
          help={card.trade_count ? `State: ${card.trade_count.state}` : "Not collected."} />
      </div>
      {estimate ? (
        <div className="card stack" style={{ gap: 6 }}>
          <div className="row" style={{ gap: 8 }}>
            <strong>Close × volume (estimate)</strong>
            <Pill tone="warn" icon="warn">Estimate</Pill>
          </div>
          <p className="small" style={{ margin: 0 }}>
            {estimate.currency ? money(estimate.amount, estimate.currency) : num(estimate.amount)} —{" "}
            {estimate.note ?? "close × volume, not the reported traded value"}.
          </p>
          <p className="tiny" style={{ margin: 0 }}>
            It is shown beside the reported traded value above, never in place of it, and no other part of the program uses
            it.
          </p>
        </div>
      ) : null}
    </div>
  );
}

function UnitsLine({ f }: { f: TMarketFinancialSummary }) {
  const ev = f.units_evidence ?? {};
  // The ratio may arrive as a JSON number or as a decimal string; both are shown, and neither is applied to the figures.
  const rawRatio = ev.ratio;
  const ratioNumber = typeof rawRatio === "number" ? rawRatio
    : typeof rawRatio === "string" && rawRatio.trim() !== "" ? Number(rawRatio) : null;
  const ratio = ratioNumber !== null && Number.isFinite(ratioNumber) ? ratioNumber.toFixed(3) : null;
  const comparedPeriod = str(ev.compared_period);
  const comparedYear = typeof ev.fiscal_year === "number" ? ev.fiscal_year : null;
  const consistent = typeof ev.consistent === "boolean" ? ev.consistent : null;
  const units = tokenText(UNITS_TEXT, f.units);
  const inferred = f.units_basis === "INFERRED_FROM_CROSS_CATEGORY_RATIO";
  return (
    <div className="stack" style={{ gap: 2 }}>
      <p className="small" style={{ margin: 0 }}>
        <strong>Units:</strong> {units}{" "}
        {units !== f.units ? <code className="hash" title="The unit token as stored">stored as {f.units}</code> : null}{" "}
        — <em>{basisText(f.units_basis)}</em>
        {inferred ? (
          <>
            {ratio ? `: a cross-category ratio of ${ratio}` : ""}
            {comparedPeriod ? ` between this statement and the ${comparedPeriod}` : ""}
            {comparedYear ? ` of ${comparedYear}` : ""}
            {consistent === null ? "" : consistent ? ", and the two agree within the stated tolerance" : ", and the two do not agree"}.
          </>
        ) : "."}
        {inferred ? " The figures below are the source's own numbers: nothing has been multiplied by that ratio." : ""}
      </p>
      {/* A unit that was inferred must carry its disclosure wherever the unit appears, not in a footnote further down. */}
      {inferred && f.state_reason ? <p className="tiny" style={{ margin: 0 }}>{f.state_reason}</p> : null}
    </div>
  );
}

function FinancialsBlock({ items }: { items: TMarketFinancialSummary[] }) {
  if (!items.length) return <Note tone="neutral" icon="info">No financial summary has been collected for this security.</Note>;
  return (
    <div className="stack">
      {items.map((f, i) => (
        <div className="card stack" style={{ gap: 8 }} key={`${f.issuer}-${f.period_label_source}-${i}`}>
          <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
            <div>
              <strong>{f.issuer}</strong>
              <div className="tiny">
                Period “{f.period_label_source}” · {tokenText(PERIOD_KIND_TEXT, f.period_kind)}
                {isProse(f.period_kind_basis) ? "" : ` (${basisText(f.period_kind_basis)})`}
                {f.fiscal_year === null ? "" : ` · fiscal year ${f.fiscal_year}`}
              </div>
              {isProse(f.period_kind_basis)
                ? <p className="tiny" style={{ margin: "2px 0 0" }}>{f.period_kind_basis}</p> : null}
            </div>
            <div className="stack" style={{ gap: 2, alignItems: "flex-end" }}>
              <span className="tiny">This statement's own state</span>
              <Pill tone={f.state === "CHECKED" ? "good" : f.state === "NEEDS_REVIEW" ? "warn" : "neutral"}
                icon={f.state === "CHECKED" ? "check" : f.state === "NEEDS_REVIEW" ? "warn" : "info"}>
                {f.state === "CHECKED" ? "Checked" : f.state === "NEEDS_REVIEW" ? "Needs review" : "Provisional"}
              </Pill>
            </div>
          </div>
          <Lineage rows={[
            { label: "Currency", value: `${f.currency ?? NOT_STATED}${f.currency_label_source ? ` — the source's label reads “${f.currency_label_source}”` : ""}` },
            {
              label: "Scope",
              value: <>{tokenText(SCOPE_TEXT, f.scope)}
                {!isProse(f.scope_basis) && f.scope_basis && f.scope_basis !== "UNRESOLVED"
                  ? ` — ${basisText(f.scope_basis)}` : ""}</>,
            },
            { label: "Collected", value: stamp(f.collected_at_utc) },
          ]} />
          {/* The builder's own note about the scope, kept apart from the label so it cannot be read as the source's word. */}
          {isProse(f.scope_basis)
            ? <p className="tiny" style={{ margin: 0 }}>Scope, as the collector recorded it: {f.scope_basis}</p> : null}
          <UnitsLine f={f} />
          {/* Shown once. When a unit was inferred, the disclosure belongs beside the unit and is printed there instead. */}
          {f.state_reason && f.units_basis !== "INFERRED_FROM_CROSS_CATEGORY_RATIO"
            ? <p className="tiny" style={{ margin: 0 }}>{f.state_reason}</p> : null}
          {f.records.length ? (
            <ScrollRegion className="table-wrap" label="Figures as printed by the source">
              <table>
                <caption className="tiny" style={{ textAlign: "left", padding: "6px 12px" }}>
                  Figures as printed by the source, in the units stated above. A value the source did not state is shown as
                  “{NOT_STATED}”, never as zero.
                </caption>
                <thead>
                  <tr><th scope="col">Section</th><th scope="col">Line</th><th scope="col" className="num">Value</th></tr>
                </thead>
                <tbody>
                  {f.records.map((r, k) => (
                    <tr key={`${r.section}-${r.label}-${k}`}>
                      <td className="small">{r.section}</td>
                      <td>{r.label}</td>
                      <td className="num">{r.value === null || r.value === "" ? NOT_STATED : num(r.value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollRegion>
          ) : <p className="tiny" style={{ margin: 0 }}>No line items were read from this statement.</p>}
          {f.document_urls.length ? (
            <div className="stack" style={{ gap: 2 }}>
              <span className="tiny">Document</span>
              {f.document_urls.map((u) => <SourceAddress key={u} href={u} />)}
            </div>
          ) : null}
        </div>
      ))}
    </div>
  );
}

function AnnouncementsBlock({ items }: { items: TMarketAnnouncement[] }) {
  if (!items.length) return <Note tone="neutral" icon="info">No announcement has been collected for this security.</Note>;
  const rows = items.map((a, i) => ({ ...a, key: `${a.title}-${i}` }));
  const cols: Column<(typeof rows)[number]>[] = [
    {
      key: "p", label: "Published",
      render: (a) => (
        <div className="stack" style={{ gap: 2 }}>
          <span>{orNotStated(a.published_at, day)}</span>
          {a.published_at ? null : <span className="tiny">the source states no date ({a.published_at_basis.toLowerCase()})</span>}
        </div>
      ),
    },
    { key: "t", label: "Title", render: (a) => <span dir="auto">{a.title}</span> },
    { key: "s", label: "Source", render: (a) => a.source },
    { key: "c", label: "Class", render: (a) => a.classification, hidePhone: true },
    {
      key: "v", label: "Verified",
      render: (a) => (a.verified ? <Pill tone="good" icon="check">Verified</Pill>
        : <Pill tone="neutral" icon="info">Not verified</Pill>),
    },
    { key: "u", label: "Address", hidePhone: true, render: (a) => (a.url ? <SourceAddress href={a.url} /> : <span className="tiny">{NOT_STATED}</span>) },
  ];
  return <Table rows={rows} rowKey={(a) => a.key} columns={cols} />;
}

function ActionsBlock({ items }: { items: TMarketCorporateAction[] }) {
  if (!items.length) return <Note tone="neutral" icon="info">No corporate action has been collected for this security.</Note>;
  const rows = items.map((a, i) => ({ ...a, key: `${a.kind}-${i}` }));
  const cols: Column<(typeof rows)[number]>[] = [
    { key: "k", label: "Kind", render: (a) => <strong>{ACTION_LABEL[a.kind] ?? a.kind}</strong> },
    { key: "an", label: "Announced", render: (a) => orNotStated(a.announced_at, day), hidePhone: true },
    { key: "ex", label: "Ex date", render: (a) => orNotStated(a.ex_date, day) },
    { key: "rec", label: "Record date", render: (a) => orNotStated(a.record_date, day), hidePhone: true },
    { key: "pay", label: "Payment date", render: (a) => orNotStated(a.payment_date, day) },
    { key: "ent", label: "Entitlement", render: (a) => a.entitlement ?? NOT_STATED },
    { key: "ratio", label: "Ratio", render: (a) => (a.ratio === null ? NOT_STATED : String(a.ratio)), hidePhone: true },
    {
      key: "amt", label: "Amount", num: true,
      render: (a) => (a.amount === null || a.amount === "" ? NOT_STATED : (a.currency ? money(a.amount, a.currency) : num(a.amount))),
    },
    {
      key: "st", label: "State",
      render: (a) => (
        <Pill tone={a.state === "VERIFIED" ? "good" : a.state === "DOCUMENTED" ? "info" : "warn"} icon={a.state === "VERIFIED" ? "check" : "warn"}>
          {a.state.charAt(0) + a.state.slice(1).toLowerCase()}
        </Pill>
      ),
    },
    { key: "src", label: "Source", hidePhone: true, render: (a) => (a.source ? (a.url ? <SourceAddress href={a.url} name={a.source} /> : a.source) : NOT_STATED) },
  ];
  return (
    <div className="stack" style={{ gap: 8 }}>
      <Table rows={rows} rowKey={(a) => a.key} columns={cols} />
      <p className="tiny" style={{ margin: 0 }}>
        A date the source does not state is shown as “{NOT_STATED}” and is never inferred. Dividend, bonus, split, reverse
        split and rights are separate kinds and are never merged.
      </p>
    </div>
  );
}

function SourcesBlock({ items }: { items: TMarketSecurityCard["sources"] }) {
  if (!items.length) return <Note tone="neutral" icon="info">No source record was carried for this security.</Note>;
  const rows = items.map((s, i) => ({ ...s, key: `${s.source}-${s.kind}-${i}` }));
  const cols: Column<(typeof rows)[number]>[] = [
    { key: "s", label: "Source", render: (s) => <strong>{s.source}</strong> },
    { key: "k", label: "What for", render: (s) => s.kind.replace(/_/g, " ") },
    { key: "u", label: "Address as recorded", render: (s) => (s.url ? <SourceAddress href={s.url} /> : <span className="tiny">{NOT_STATED}</span>) },
    { key: "h", label: "Raw record hash", hidePhone: true, render: (s) => (s.raw_sha256 ? <code className="hash">{s.raw_sha256}</code> : <span className="tiny">{NOT_STATED}</span>) },
    { key: "f", label: "Fetched", render: (s) => stamp(s.fetched_at_utc), hidePhone: true },
    { key: "v", label: "Check", render: (s) => s.verification ?? NOT_STATED, hidePhone: true },
  ];
  return <Table rows={rows} rowKey={(s) => s.key} columns={cols} />;
}

const STATE_GROUPS: [keyof TMarketStates, string][] = [
  ["missing", "Missing"], ["stale", "Stale"], ["conflicts", "Conflicting"],
  ["quarantined", "Quarantined"], ["failed", "Failed"],
];

function StatesBlock({ states }: { states: TMarketStates }) {
  const total = STATE_GROUPS.reduce((n, [k]) => n + states[k].length, 0);
  return (
    <div className="stack" style={{ gap: 8 }}>
      {total === 0 ? (
        <Note tone="good" icon="check">
          The snapshot records no missing, stale, conflicting, quarantined or failed state for this security.
        </Note>
      ) : (
        <Note tone="warn" icon="warn">
          {total} {total === 1 ? "state is" : "states are"} recorded against this security. They are listed below and are
          part of the record, not a footnote.
        </Note>
      )}
      <div className="tiles">
        {STATE_GROUPS.map(([k, label]) => (
          <div className="tile" key={k}>
            <div className="tile-label">{label}</div>
            <div className="tile-value">{states[k].length}</div>
            {states[k].length ? (
              <ul className="points tiny" style={{ margin: "6px 0 0" }}>{states[k].map((s, i) => <li key={i}>{s}</li>)}</ul>
            ) : <div className="tile-help">none recorded</div>}
          </div>
        ))}
      </div>
    </div>
  );
}

function SecurityDetail({ isin, invalid, theme, feed }: { isin: string; invalid: boolean; theme: string; feed?: TOfficialNoticeFeed | null }) {
  const notices = <OfficialNotices feed={feed} isin={isin} />;
  const q = useQuery({ queryKey: ["market-security", isin], queryFn: () => api.marketSecurity(isin), enabled: !invalid });
  const egxTickerRaw = q.data?.data.provider_tickers.egx;
  const baseTicker = egxTickerRaw ? String(egxTickerRaw).trim().toUpperCase().split(".")[0] : "";
  const qFundEnrich = useQuery({
    queryKey: ["md-enrich-fundamentals", baseTicker],
    queryFn: () => api.researchFundamentals({ q: baseTicker, limit: 350 }),
    enabled: !invalid && Boolean(baseTicker),
    retry: false,
  });
  const qCorpEnrich = useQuery({
    queryKey: ["md-enrich-corp", baseTicker],
    queryFn: () => api.researchCorporateActions({ ticker: baseTicker, limit: 20 }),
    enabled: !invalid && Boolean(baseTicker),
    retry: false,
  });
  if (invalid) {
    return <Note tone="warn">The security in the address is not a valid identifier. Choose one from the list; no other security is shown in its place.</Note>;
  }
  if (q.isLoading) return <Loading what="Loading the security's record" />;
  if (q.error) {
    if (q.error instanceof ApiError && q.error.status === 404) {
      return <><Note tone="warn">{isin} is not in this snapshot. No other security is shown in its place.</Note>{notices}</>;
    }
    return <ErrorBox error={q.error} />;
  }
  if (!q.data) return null;
  const d = q.data.data;

  const matchedFund = (qFundEnrich.data?.data.rows ?? []).find(
    (r) => r.symbol.trim().toUpperCase() === baseTicker,
  );
  const matchedUpcoming = (qCorpEnrich.data?.data.upcoming_events ?? []).filter(
    (r) => (r.ticker ?? "").trim().toUpperCase().split(".")[0] === baseTicker,
  );
  const matchedOfficial = (qCorpEnrich.data?.data.official_actions ?? []).filter(
    (r) => (r.ticker ?? "").trim().toUpperCase().split(".")[0] === baseTicker,
  );
  const matchedDividend = (qCorpEnrich.data?.data.stockanalysis_summary?.dividends ?? []).find(
    (r) => r.ticker.trim().toUpperCase() === baseTicker,
  );
  const rawSplitTickers = (qCorpEnrich.data?.data.eodhd_splits as { tickers?: Record<string, { status?: string; splits?: Array<{ date?: string; split?: string }> }> } | undefined)?.tickers;
  const matchedSplit = baseTicker && rawSplitTickers ? rawSplitTickers[baseTicker] : undefined;
  const hasCorpEnrich = Boolean(matchedUpcoming.length || matchedOfficial.length || matchedDividend || matchedSplit);
  return (
    <div className="stack">
      <div className="ob-grid"><BCard tone="copper" span="aq-span-12" id="md-sec" title={d.name_en ?? d.isin} flow>
        <div className="ob-row ob-between ob-wrap" style={{ alignItems: "flex-start" }}>
          <div className="aq-head-l">
            <h2 id="md-sec-t" className="ob-ttl aq-fig">{d.name_en ?? d.isin}</h2>
            {d.name_ar ? <div style={{ margin: "4px 0 6px", lineHeight: 1.5 }}><ArabicName text={d.name_ar} /></div> : null}
            <div className="tiny">ISIN <code>{d.isin}</code> · currency {d.currency ?? NOT_STATED}</div>
          </div>
          <InstrumentType type={d.instrument_type} basis={d.instrument_type_basis} />
        </div>
        <Lineage rows={[
          {
            label: "Provider tickers",
            value: Object.keys(d.provider_tickers).length
              ? Object.entries(d.provider_tickers).map(([k, v], i) => (
                <span key={k}>{i ? " · " : ""}{k}: {v ?? NOT_STATED}</span>
              ))
              : NOT_STATED,
          },
          { label: "Display labels", value: <Labels labels={d.display_labels} /> },
        ]} />
        <Admission admission={d.admission} />
        {d.warnings.length ? (
          <Note tone="warn" icon="warn"><ul className="points small">{d.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul></Note>
        ) : null}
      </BCard></div>

      <SimplePageNav links={[
        ["md-quote", "Price"], ["md-history", "Price history"], ["md-numbers", "Volume & value"],
        ["md-financials", "Financials"], ["md-announcements", "Announcements"],
        ["md-actions", "Corporate actions"], ["md-sources", "Sources"], ["md-states", "What is wrong"],
      ]} />

      <Section title="Latest observed price" id="md-quote"><QuoteBlock card={d} /></Section>
      <Section title="Price history" id="md-history">
        <HistoryBlock card={d} isin={d.isin} name={d.name_en ?? d.isin} h={d.history} theme={theme} />
      </Section>
      <Section title="Volume and traded value" id="md-numbers"><NumbersBlock card={d} /></Section>
      <Section title="Financial summaries" id="md-financials">
        <FinancialsBlock items={d.financials} />
        {matchedFund ? (
          <div className="card stack" style={{ gap: 8, marginTop: 10 }}>
            <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
              <strong>External fundamentals enrichment ({matchedFund.symbol})</strong>
              <div className="row" style={{ gap: 6 }}>
                <Pill tone="warn">RESEARCH_ONLY</Pill>
                <Pill tone="neutral">TradingView Scanner</Pill>
              </div>
            </div>
            <div className="tiles">
              <Tile label="Market cap" value={matchedFund.market_cap_basic !== null && matchedFund.market_cap_basic !== undefined ? num(matchedFund.market_cap_basic, 0) : UNAVAILABLE} />
              <Tile label="P/E (TTM)" value={matchedFund.price_earnings_ttm !== null && matchedFund.price_earnings_ttm !== undefined ? num(matchedFund.price_earnings_ttm, 2) : UNAVAILABLE} />
              <Tile label="Div yield %" value={matchedFund.dividend_yield_recent !== null && matchedFund.dividend_yield_recent !== undefined ? num(matchedFund.dividend_yield_recent, 2) : UNAVAILABLE} />
              <Tile label="ROE %" value={matchedFund.return_on_equity !== null && matchedFund.return_on_equity !== undefined ? num(matchedFund.return_on_equity, 2) : UNAVAILABLE} />
              <Tile label="Sector" value={matchedFund.sector ?? UNAVAILABLE} />
            </div>
          </div>
        ) : null}
      </Section>
      <Section title="Announcements" id="md-announcements"><AnnouncementsBlock items={d.announcements} /></Section>
      {notices}
      <Section title="Corporate actions" id="md-actions">
        <ActionsBlock items={d.corporate_actions} />
        {hasCorpEnrich ? (
          <div className="card stack" style={{ gap: 8, marginTop: 10 }}>
            <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
              <strong>External corporate action enrichment ({baseTicker})</strong>
              <Pill tone="warn">RESEARCH_ONLY</Pill>
            </div>
            {matchedDividend ? (
              <div className="tiny">
                Multi-year dividends (StockAnalysis): <strong>{matchedDividend.history_count}</strong> records · ex-div{" "}
                <code>{matchedDividend.exdiv ?? UNAVAILABLE}</code> · yield{" "}
                <strong>{matchedDividend.yield ?? UNAVAILABLE}</strong>
              </div>
            ) : null}
            {matchedSplit ? (
              <div className="tiny">
                Splits (EODHD): status <code>{matchedSplit.status ?? "UNKNOWN"}</code> · {(matchedSplit.splits ?? []).length} event(s)
              </div>
            ) : null}
            {(matchedUpcoming.length > 0 || matchedOfficial.length > 0) ? (
              <ul className="points small">
                {matchedUpcoming.slice(0, 5).map((ev, i) => (
                  <li key={`up-${i}`}>
                    <Pill tone="neutral">{ev.source}</Pill> {ev.event_date ?? UNAVAILABLE} · {ev.event_type ?? ev.section ?? "Event"} — {ev.title_en ?? ev.details ?? ev.title_ar ?? UNAVAILABLE}
                  </li>
                ))}
                {matchedOfficial.slice(0, 5).map((ev, i) => (
                  <li key={`off-${i}`}>
                    <Pill tone="good">{ev.source}</Pill> {ev.event_date ?? UNAVAILABLE} · {ev.action_type ?? ev.event_type ?? "Action"} — {ev.details ?? ev.title_en ?? UNAVAILABLE}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </Section>
      <Section title="Sources and raw records" id="md-sources"><SourcesBlock items={d.sources} /></Section>
      <Section title="What is missing, stale, conflicting, quarantined or failed" id="md-states"><StatesBlock states={d.states} /></Section>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the unified 4-tab Market Data page

type MarketTabId = "screener" | "pulse" | "dividends" | "news";
type LiveSegment = "All" | "Portfolio" | "Watchlist";
type SentimentFilter = "All" | "Bullish" | "Bearish" | "Neutral";
type LiveSortCol = "ticker" | "name" | "sector" | "close" | "change_pct" | "div_yield" | "pe_ttm" | "market_cap" | "volume";

const MARKET_TABS: readonly { id: MarketTabId; label: string; marketView?: UrlState["marketView"]; sub: string }[] = [
  { id: "screener", label: "Screener & quotes", marketView: undefined, sub: "Collected market snapshot & live EGX screener · research only" },
  { id: "pulse", label: "Movers & breadth", marketView: "pulse", sub: "What changed · retained EGX records & 24h breadth" },
  { id: "dividends", label: "Dividends & actions", marketView: "dividends", sub: "Upcoming dividend events & corporate actions · research only" },
  { id: "news", label: "News & disclosures", marketView: "news", sub: "Classified disclosures, material news & official notices" },
];

function cairoTodayIso(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(new Date());
}

function countdownBadge(eventDate: string | null | undefined, todayIso: string): { label: string; tone: Tone } {
  if (!eventDate) return { label: "TBD", tone: "neutral" };
  const t0 = Date.parse(`${todayIso}T00:00:00Z`);
  const t1 = Date.parse(`${eventDate.slice(0, 10)}T00:00:00Z`);
  if (!Number.isFinite(t0) || !Number.isFinite(t1)) return { label: eventDate, tone: "neutral" };
  const days = Math.round((t1 - t0) / 86_400_000);
  if (days === 0) return { label: "Today", tone: "warn" };
  if (days > 0) return { label: `In ${days}d`, tone: "info" };
  return { label: `${Math.abs(days)}d ago`, tone: "neutral" };
}

function formatCairoTimestamp(iso: string | null | undefined): string {
  if (!iso) return "Not synced yet";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(d) + " Cairo";
}

function filterLiveRows<T extends { ticker?: string | null }>(rows: T[], segment: LiveSegment, wanted: Set<string>): T[] {
  if (segment === "All") return rows;
  if (!wanted.size) return [];
  return rows.filter((r) => r.ticker && wanted.has(r.ticker.toUpperCase()));
}

interface MarketDataPageProps {
  url: UrlState;
  go: (patch: Partial<UrlState>, push?: boolean) => void;
  theme: string;
  mode: "demo" | "real";
}

export function MarketDataPage({ url, go, theme, mode }: MarketDataPageProps) {
  const qc = useQueryClient();
  const activeTab: MarketTabId =
    url.marketView === "pulse" ? "pulse"
      : url.marketView === "dividends" ? "dividends"
        : url.marketView === "news" ? "news"
          : "screener";
  const tabMeta = MARKET_TABS.find((t) => t.id === activeTab) ?? MARKET_TABS[0]!;
  const tabRefs = useRef<Partial<Record<MarketTabId, HTMLButtonElement | null>>>({});

  const status = useQuery({ queryKey: ["market-status"], queryFn: api.marketStatus, retry: false });
  const liveQuery = useQuery({ queryKey: ["aer"], queryFn: api.aerOverview, retry: false });

  const [segment, setSegment] = useState<LiveSegment>("All");
  const [includeRecent, setIncludeRecent] = useState(false);
  const [materialOnly, setMaterialOnly] = useState(false);
  const [sentimentFilter, setSentimentFilter] = useState<SentimentFilter>("All");
  const [liveSearch, setLiveSearch] = useState("");
  const [sortCol, setSortCol] = useState<LiveSortCol>("market_cap");
  const [sortAsc, setSortAsc] = useState(false);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");

  useEffect(() => {
    const next = text.trim();
    if (next === q) return;
    const t = setTimeout(() => setQ(next), 250);
    return () => clearTimeout(t);
  }, [text, q]);

  const syncMut = useMutation({
    mutationFn: () => api.aerSync({}),
    onSuccess: (res) => {
      if (res.data.ok) void invalidateMarketData(qc);
    },
  });

  const refresh = async () => {
    await invalidateMarketData(qc);
  };
  const refreshing = status.isFetching && !status.isLoading;

  const ready = status.data?.data.available === true;
  const list = useQuery({
    queryKey: ["market-securities", q], queryFn: () => api.marketSecurities(q, LIST_LIMIT),
    placeholderData: keepPreviousData, enabled: ready,
  });

  const rows = list.data?.data.rows ?? [];
  const total = list.data?.data.total;
  const returned = list.data?.data.returned ?? (list.data ? rows.length : null);
  const notShares = rows.filter((r) => r.instrument_type !== "EQUITY").length;
  const invalidPick = !!url.invalid?.includes("market");
  const pick = (r: TMarketSecurityRow) => {
    const invalid = url.invalid?.filter((x) => x !== "market");
    go({ market: r.isin, marketView: undefined, invalid: invalid?.length ? invalid : undefined }, true);
  };

  const ld = liveQuery.data?.data;
  const portfolioSet = useMemo(() => new Set((ld?.holdings.portfolio ?? []).map((t) => t.toUpperCase())), [ld]);
  const watchlistSet = useMemo(() => new Set((ld?.holdings.watchlist ?? []).map((t) => t.toUpperCase())), [ld]);
  const activeSet = segment === "Portfolio" ? portfolioSet : watchlistSet;
  const todayIso = useMemo(() => cairoTodayIso(), []);
  const liveQuotes = useMemo(() => filterLiveRows<TAerQuoteRow>(ld?.quotes ?? [], segment, activeSet), [ld, segment, activeSet]);
  const eventsAll = useMemo(() => filterLiveRows<TAerEventRow>(ld?.events ?? [], segment, activeSet), [ld, segment, activeSet]);
  const newsAll = useMemo(() => filterLiveRows<TAerNewsRow>(ld?.news ?? [], segment, activeSet), [ld, segment, activeSet]);
  const upcomingEvents = useMemo(
    () => eventsAll.filter((ev) => !ev.event_date || ev.event_date >= todayIso),
    [eventsAll, todayIso],
  );
  const shownEvents = includeRecent ? eventsAll : upcomingEvents;
  const shownNews = useMemo(
    () => newsAll.filter((item) => (!materialOnly || item.is_material) && (sentimentFilter === "All" || item.sentiment === sentimentFilter)),
    [newsAll, materialOnly, sentimentFilter],
  );
  const sortedQuotes = useMemo(() => {
    const needle = liveSearch.trim().toUpperCase();
    const filtered = needle
      ? liveQuotes.filter((row) =>
          row.ticker.toUpperCase().includes(needle) ||
          row.name.toUpperCase().includes(needle) ||
          (row.sector ?? "").toUpperCase().includes(needle))
      : liveQuotes;
    const dir = sortAsc ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const av = a[sortCol];
      const bv = b[sortCol];
      if (av === null || av === undefined) return 1;
      if (bv === null || bv === undefined) return -1;
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * dir;
      return String(av).localeCompare(String(bv)) * dir;
    });
  }, [liveQuotes, liveSearch, sortCol, sortAsc]);
  const avgChg = useMemo(() => {
    const vals = liveQuotes.map((x) => x.change_pct).filter((v): v is number => v !== null && Number.isFinite(v));
    return vals.length ? vals.reduce((acc, v) => acc + v, 0) / vals.length : null;
  }, [liveQuotes]);

  const toggleSort = (col: LiveSortCol) => {
    if (sortCol === col) setSortAsc((p) => !p);
    else {
      setSortCol(col);
      setSortAsc(col === "ticker" || col === "name" || col === "sector");
    }
  };

  const onTabKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const idx = MARKET_TABS.findIndex((t) => t.id === activeTab);
    let nextIdx = idx;
    if (e.key === "ArrowRight") nextIdx = (idx + 1) % MARKET_TABS.length;
    else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + MARKET_TABS.length) % MARKET_TABS.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = MARKET_TABS.length - 1;
    else return;
    e.preventDefault();
    const next = MARKET_TABS[nextIdx];
    if (!next) return;
    go({ marketView: next.marketView }, true);
    tabRefs.current[next.id]?.focus();
  };

  const cols: Column<TMarketSecurityRow>[] = [
    {
      key: "n", label: "Security",
      render: (r) => (
        <div className="stack" style={{ gap: 1 }}>
          <strong>{r.name_en ?? <span className="muted">name not recorded</span>}</strong>
          <span className="tiny"><code>{r.isin}</code></span>
        </div>
      ),
    },
    { key: "t", label: "Provider ticker", render: (r) => (r.ticker ? <code>{r.ticker}</code> : <span className="tiny">{NOT_STATED}</span>) },
    { key: "i", label: "Type", render: (r) => <InstrumentType type={r.instrument_type} /> },
    { key: "c", label: "Currency", render: (r) => r.currency ?? NOT_STATED, hidePhone: true },
    { key: "p", label: "Latest observed price", num: true, render: (r) => num(r.last_price) },
    { key: "s", label: "Session label", render: (r) => orNotStated(r.session_label, day) },
    { key: "a", label: "Observation age", render: (r) => ageText(r.age_days) },
    { key: "v", label: "Volume", num: true, hidePhone: true, render: (r) => num(r.volume, 0) },
    {
      key: "tv", label: "Traded value", num: true,
      render: (r) => (
        <div className="stack" style={{ gap: 1 }}>
          <span>{num(r.traded_value)}</span>
          {r.traded_value_kind === "ESTIMATE" ? <span className="tiny">estimate</span> : null}
        </div>
      ),
    },
    {
      key: "h", label: "History", hidePhone: true,
      render: (r) => (r.history_available ? "Yes" : <span className="muted">No</span>),
    },
    { key: "l", label: "Display labels", render: (r) => <Labels labels={r.display_labels} /> },
    {
      key: "st", label: "States",
      render: (r) => (r.states_count > 0
        ? <Pill tone="warn" icon="warn">{r.states_count} to review</Pill>
        : <span className="tiny">none recorded</span>),
    },
  ];

  const sd = status.data?.data;
  const okParts = sd ? sd.collection.filter((c) => c.state === "OK").length : 0;
  const counts = sd?.counts ?? null;
  const liveAvailable = Boolean(ld && ld.status === "AVAILABLE");
  const segmentFilterBar = (
    <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
      <div className="seg ob-seg" role="group" aria-label="Universe filter">
        {([
          ["All", ld?.quotes.length ?? 0],
          ["Portfolio", portfolioSet.size],
          ["Watchlist", watchlistSet.size],
        ] as [LiveSegment, number][]).map(([segName, cnt]) => (
          <button key={segName} type="button" aria-pressed={segment === segName} onClick={() => setSegment(segName)}>
            {segName} ({cnt})
          </button>
        ))}
      </div>
      {ld ? (
        <span className="tiny">
          {ld.holdings.portfolio_source === "aqr_portfolio" ? "Linked to recorded portfolio" : "Configured watchlist"} · Updated {formatCairoTimestamp(ld.updated_at)}
        </span>
      ) : null}
    </div>
  );

  return (
    <BPage
      title="Market data"
      sub={tabMeta.sub}
      ctrls={
        <>
          <button
            type="button"
            className="ob-link-btn aq-ctrl-btn"
            onClick={() => void refresh()}
            disabled={status.isFetching}
            title="Re-read collected market records and live feed status."
          >
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
          <button
            type="button"
            className="ob-link-btn aq-ctrl-btn"
            disabled={mode !== "real" || syncMut.isPending}
            title={mode !== "real" ? "Live sync is unavailable in demo mode." : "Collect latest quotes, dividends and news."}
            onClick={() => syncMut.mutate()}
          >
            {syncMut.isPending ? "Syncing live data…" : "Sync live data"}
          </button>
        </>
      }
    >
      <div className="ob-row ob-wrap">
        <div className="seg ob-seg" role="tablist" aria-label="Market data sections" onKeyDown={onTabKeyDown}>
          {MARKET_TABS.map((t) => (
            <button
              key={t.id}
              ref={(el) => { tabRefs.current[t.id] = el; }}
              type="button"
              role="tab"
              id={`md-tab-${t.id}`}
              aria-selected={activeTab === t.id}
              aria-controls={`md-panel-${t.id}`}
              tabIndex={activeTab === t.id ? 0 : -1}
              onClick={() => go({ marketView: t.marketView }, true)}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {syncMut.data ? (
        <Note tone={syncMut.data.data.ok ? "good" : "warn"}>{syncMut.data.data.message}</Note>
      ) : null}
      {syncMut.error ? <ErrorBox error={syncMut.error} /> : null}

      <div role="tabpanel" id={`md-panel-${activeTab}`} aria-labelledby={`md-tab-${activeTab}`} className="stack">
        {activeTab === "pulse" ? (
          <>
            {liveAvailable && avgChg !== null ? (
              <Note tone="info" icon="stock">
                Live equal-weight 24h move across {liveQuotes.length} equities ({segment}): <strong>{avgChg >= 0 ? "+" : ""}{avgChg.toFixed(2)}%</strong>
              </Note>
            ) : null}
            <MarketPulse openSecurity={(isin) => {
              const invalid = url.invalid?.filter((key) => key !== "market");
              go({ market: isin, marketView: undefined, invalid: invalid?.length ? invalid : undefined }, true);
            }} />
          </>
        ) : activeTab === "dividends" ? (
          !liveAvailable ? (
            <Empty title={mode === "demo" ? "Live feed unavailable in demo mode" : "No upcoming dividends synced yet"} icon="stock">
              {mode === "demo"
                ? "Switch to real mode to inspect live EGX dividend dates and corporate actions."
                : "Select Sync live data above to collect upcoming dividend schedules and corporate actions."}
            </Empty>
          ) : (
            <Section title="Upcoming dividend & corporate events" id="md-dividends">
              {segmentFilterBar}
              <label className="row small" style={{ gap: 6, width: "fit-content" }}>
                <input type="checkbox" checked={includeRecent} onChange={(e) => setIncludeRecent(e.target.checked)} style={{ minHeight: 0 }} />
                Include recent (14d)
              </label>
              {!shownEvents.length ? (
                <p className="ob-muted">No upcoming corporate dividend events recorded yet for this filter.</p>
              ) : (
                <div className="tiles">
                  {shownEvents.map((ev) => {
                    const cd = countdownBadge(ev.event_date, todayIso);
                    return (
                      <article key={ev.event_id} className="card stack" style={{ gap: 6 }}>
                        <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                          <Pill tone="info">{ev.event_type}</Pill>
                          <Pill tone="neutral">{ev.ticker}</Pill>
                          <Pill tone={cd.tone}>{cd.label}</Pill>
                          <strong>{ev.amount_egp ? `EGP ${ev.amount_egp}` : "Amount TBD"}</strong>
                        </div>
                        <div style={{ fontWeight: 600 }}>{ev.company_name} · {ev.event_date ?? "Date TBD"}</div>
                        {ev.notes ? <div className="tiny">{ev.notes}</div> : null}
                      </article>
                    );
                  })}
                </div>
              )}
            </Section>
          )
        ) : activeTab === "news" ? (
          <>
            {!liveAvailable ? (
              <Empty title={mode === "demo" ? "Live feed unavailable in demo mode" : "No live disclosures synced yet"} icon="doc">
                {mode === "demo"
                  ? "Switch to real mode to collect live EGX news and material disclosures."
                  : "Select Sync live data above to collect classified news and disclosures."}
              </Empty>
            ) : (
              <Section title="Classified news & disclosures" id="md-live-news">
                {segmentFilterBar}
                <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
                  <label className="row small" style={{ gap: 6 }}>
                    <input type="checkbox" checked={materialOnly} onChange={(e) => setMaterialOnly(e.target.checked)} style={{ minHeight: 0 }} />
                    Material only
                  </label>
                  <div className="seg ob-seg" role="group" aria-label="Sentiment filter">
                    {(["All", "Bullish", "Bearish", "Neutral"] as SentimentFilter[]).map((s) => (
                      <button key={s} type="button" aria-pressed={sentimentFilter === s} onClick={() => setSentimentFilter(s)}>{s}</button>
                    ))}
                  </div>
                </div>
                {!shownNews.length ? (
                  <p className="ob-muted">No news items match the active filter.</p>
                ) : (
                  <div className="stack" style={{ gap: 8 }}>
                    {shownNews.map((item) => {
                      const sentTone: Tone = item.sentiment === "Bullish" ? "good" : item.sentiment === "Bearish" ? "bad" : "neutral";
                      return (
                        <article key={item.article_hash} className="card stack" style={{ gap: 4 }}>
                          <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                            <Pill tone={sentTone}>{item.sentiment}</Pill>
                            {item.ticker ? <Pill tone="neutral">{item.ticker}</Pill> : null}
                            {item.is_material ? <Pill tone="warn">Material</Pill> : null}
                            <span className="tiny">{item.source} · {formatCairoTimestamp(item.published_at)}</span>
                          </div>
                          {isHttpUrl(item.url) ? (
                            <a href={item.url} target="_blank" rel="noopener noreferrer" style={{ fontWeight: 600 }}>{item.headline}</a>
                          ) : (
                            <strong>{item.headline}</strong>
                          )}
                          {item.takeaway ? <div className="small muted">{item.takeaway}</div> : null}
                        </article>
                      );
                    })}
                  </div>
                )}
              </Section>
            )}
            <OfficialNotices feed={sd?.official_notices} />
          </>
        ) : (
          <>
            <p className="tiny" style={{ margin: 0 }}>
              Collected market records and live EGX screener quotes. This page is separate from daily reports: it shows what was collected without altering report admissions.
            </p>

            <div className="ob-grid">
              <BCard tone="lime" span="aq-span-8" tall={2} id="md-snap" title="Market snapshot">
                <BHead id="md-snap" title="Market snapshot" side={<span className="ob-chip" title={sd?.data_status ? DATA_STATE[sd.data_status.state].help : undefined}>{sd?.data_status ? dataStatusLabel(sd.data_status.state) : sd?.available ? "Served" : sd ? "Not served" : "…"}</span>} />
                {status.isLoading ? <p className="ob-muted" role="status">Checking the market snapshot…</p> : !sd ? <p className="ob-muted">The snapshot status could not be read.</p>
                  : sd.available ? <>
                    <div className="ob-row ob-figrow"><span className="aq-fig-l">{counts ? num(counts.securities, 0) : UNAVAILABLE}</span>
                      <span className="ob-muted">instruments collected{counts ? ` · ${counts.equities} ordinary shares, ${counts.non_equity_instruments} other instruments` : ""}</span></div>
                    <p className="ob-muted">{okParts} of {sd.collection.length} collection {sd.collection.length === 1 ? "component reports" : "components report"} OK · built {stamp(sd.built_at_utc)}</p>
                    <TickStrip share={sd.collection.length ? okParts / sd.collection.length : 0} ticks={48} tall={8} />
                  </> : <div className="ob-na ob-na-left"><b>Not served yet</b><span>No collected snapshot is available to this home. Collection status below says why and what to run.</span></div>}
              </BCard>
              <BCard tone="graph" span="aq-span-4" tall={2} id="md-cover" title="Coverage">
                <BHead id="md-cover" title="Coverage" />
                {counts ? <div className="ob-list ob-list-tight">
                  {([["With a price observation", counts.with_quote], ["With a price history", counts.with_history], ["With a financial summary", counts.with_financials], ["Needing review", counts.needing_review]] as const).map(([k, v], i) => (
                    <div key={k} className={`ob-row ob-li${i ? " ob-rule" : ""}`}><span className="ob-li-k">{k}</span><span className="ob-mono ob-li-v">{v} of {counts.securities}</span></div>
                  ))}
                </div> : <div className="ob-na ob-na-left"><b>Not available</b><span>{sd && !sd.available ? "No snapshot is served, so nothing is counted." : "The snapshot carries no counts."}</span></div>}
              </BCard>
            </div>

            {liveAvailable ? (
              <Section title="Live quotes & screener" id="md-live-quotes">
                {segmentFilterBar}
                <div className="tiles">
                  <Tile label={`Equities (${segment})`} value={String(liveQuotes.length)} help="Live screener coverage" />
                  <Tile label="Avg 24h Move" value={avgChg === null ? "—" : `${avgChg >= 0 ? "+" : ""}${avgChg.toFixed(2)}%`} help="Equal-weight mean" />
                  <Tile label="Upcoming Events" value={String(upcomingEvents.length)} help={`Next: ${upcomingEvents[0]?.event_date ?? "None scheduled"}`} />
                  <Tile label="Classified News" value={String(newsAll.length)} help={`${newsAll.filter((n) => n.is_material).length} material`} />
                </div>
                <div className="row" style={{ alignItems: "flex-end", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                  <label className="field" style={{ flex: "1 1 240px", maxWidth: 360 }}>
                    Filter live quotes
                    <input
                      type="search"
                      aria-label="Search EGX stocks"
                      placeholder="Ticker, company, or sector…"
                      value={liveSearch}
                      onChange={(e) => setLiveSearch(e.target.value)}
                    />
                  </label>
                </div>
                {!sortedQuotes.length ? (
                  <p className="ob-muted">No equities match the active filter.</p>
                ) : (
                  <ScrollRegion className="table-wrap" style={{ maxHeight: 400, overflowY: "auto" }} label="Live EGX quotes screener">
                    <table>
                      <thead>
                        <tr>
                          {([
                            ["ticker", "Ticker"],
                            ["name", "Company"],
                            ["sector", "Sector"],
                            ["close", "Price (EGP)"],
                            ["change_pct", "24h %"],
                            ["div_yield", "Div Yield %"],
                            ["pe_ttm", "P/E (TTM)"],
                            ["market_cap", "Mkt Cap (B)"],
                            ["volume", "Volume"],
                          ] as [LiveSortCol, string][]).map(([col, lbl]) => (
                            <th key={col} className={col === "ticker" || col === "name" || col === "sector" ? undefined : "num"}>
                              <button type="button" className="ob-link-btn" onClick={() => toggleSort(col)}>
                                {lbl} {sortCol === col ? (sortAsc ? "▲" : "▼") : ""}
                              </button>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {sortedQuotes.map((qr) => (
                          <tr key={qr.ticker}>
                            <td><strong>{qr.ticker}</strong></td>
                            <td>{qr.name}</td>
                            <td className="muted">{qr.sector ?? "—"}</td>
                            <td className="num">{qr.close !== null ? num(qr.close, 2) : "—"}</td>
                            <td className="num">
                              {qr.change_pct !== null ? (
                                <Pill tone={qr.change_pct > 0 ? "good" : qr.change_pct < 0 ? "bad" : "neutral"}>
                                  {`${qr.change_pct >= 0 ? "+" : ""}${qr.change_pct.toFixed(2)}%`}
                                </Pill>
                              ) : "—"}
                            </td>
                            <td className="num">{qr.div_yield !== null ? `${qr.div_yield.toFixed(2)}%` : "—"}</td>
                            <td className="num">{qr.pe_ttm !== null ? qr.pe_ttm.toFixed(2) : "—"}</td>
                            <td className="num">{qr.market_cap !== null ? (qr.market_cap / 1e9).toFixed(2) : "—"}</td>
                            <td className="num">{qr.volume !== null ? num(qr.volume, 0) : "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </ScrollRegion>
                )}
              </Section>
            ) : url.marketView === "live" && ld ? (
              <Empty title={mode === "demo" ? "Live feed unavailable in demo mode" : "Live feed unavailable"} icon="stock">
                {mode === "demo"
                  ? "Switch to real mode to inspect live EGX quotes, upcoming dividend events, and disclosures."
                  : "Select Sync live data to collect quotes, dividends and news."}
              </Empty>
            ) : null}

            <Note tone="warn" icon="block">
              <strong>Display labels only.</strong> “Observed”, “Checked” and “Needs review” describe the evidence behind a
              displayed value: <em>Observed</em> means the source returned it and nothing has confirmed it yet; <em>Checked</em>{" "}
              means an independent record agreed; <em>Needs review</em> means it contradicts something else. None of them admits
              the data to anything. Nothing on this page is admitted to a backtest, a forecast, a portfolio valuation or a
              recommendation, and this page never changes an analytical admission status — that is a separate field, shown on
              each record below.
            </Note>

            {!url.market && sd?.official_notices ? <OfficialNotices feed={sd.official_notices} /> : null}

            <Section title="Collection status" id="md-status">
              <span className="tiny">
                Read from the running service. Refresh re-reads served snapshots; Sync live data updates live quotes, dividends, and news.
              </span>
              {status.isLoading ? <Loading what="Checking the market snapshot" /> : null}
              {status.error ? <ErrorBox error={status.error} /> : null}
              {status.data?.data.data_status ? <DataStatusBlock s={status.data.data.data_status} /> : null}
              {status.data?.data.outcome ? (
                <p className="tiny" style={{ margin: 0 }}>
                  Build verdict: <strong>{String(status.data.data.outcome.state ?? "not recorded")}</strong>
                  {status.data.data.outcome.exit_code === undefined ? null : ` (exit ${String(status.data.data.outcome.exit_code)})`}
                  . The build's own words are kept unchanged above and in each component.
                </p>
              ) : null}
              {status.data ? (
                status.data.data.available ? (
                  <>
                    <p className="small" style={{ margin: 0 }}>
                      Snapshot built {stamp(status.data.data.built_at_utc)} · published{" "}
                      {status.data.data.published_at_utc ? stamp(status.data.data.published_at_utc) : NOT_STATED}
                      {status.data.data.snapshot_file ? <> · <code className="hash">{status.data.data.snapshot_file}</code></> : null}.
                      Each component below reports the state of the <em>data</em> it produced, never the exit code of the step
                      that produced it.
                    </p>
                    <p className="tiny" style={{ margin: 0 }}>
                      Publication is when this build became the snapshot served here. It is not the collection time: each
                      component below reports when its own data was collected.
                    </p>
                    {status.data.data.notes.length ? (
                      <ul className="points tiny">{status.data.data.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
                    ) : null}
                    {status.data.data.collection.length ? (
                      <div className="market-strip">
                        {status.data.data.collection.map((c) => <ComponentCard key={c.component} c={c} />)}
                      </div>
                    ) : <Note tone="warn" icon="warn">The snapshot records no collection component at all. That is itself a finding: nothing can be said about how the data was collected.</Note>}
                  </>
                ) : (
                  <Empty title="No market snapshot is being served" icon="server">
                    {status.data.data.reason
                      ? <>{status.data.data.reason} </>
                      : <>Nothing has been assembled into a snapshot for this home. </>}
                    {status.data.data.reason?.includes(BUILD_COMMAND)
                      ? null
                      : <>Build one from the collector's retained data with <code>{BUILD_COMMAND}</code>, then reload this page. </>}
                    Nothing is shown in its place, and the other pages still work.
                  </Empty>
                )
              ) : null}
            </Section>

            {ready ? (
              <Section title="Securities" id="md-list">
                <div className="row" style={{ alignItems: "flex-end" }}>
                  <label className="field" style={{ flex: "2 1 260px" }}>
                    Search by name, ticker or ISIN
                    <input type="search" value={text} onChange={(e) => setText(e.target.value)}
                      placeholder="e.g. COMI, bank, EGS60182C010" dir="auto" />
                  </label>
                  {text ? <button type="button" className="btn small" onClick={() => setText("")}>Clear search</button> : null}
                </div>
                <p className="tiny" style={{ margin: 0 }} aria-live="polite">
                  {list.isLoading ? "Searching…" : (
                    <>
                      Showing {returned ?? "?"}
                      {typeof total === "number" ? ` of ${total}` : ""} {total === 1 ? "instrument" : "instruments"}
                      {q ? ` matching “${q}”` : ""}.
                      {typeof total === "number" && returned !== null && returned < total
                        ? " The list is longer than one page: narrow the search to see the rest." : ""}
                      {" "}Select a row to open its full record.
                    </>
                  )}
                </p>
                {notShares > 0 ? (
                  <Note tone="warn" icon="warn">
                    {notShares} of the {rows.length} instruments shown{" "}
                    {notShares === 1 ? "is not an ordinary share" : "are not ordinary shares"} (rights, bonds, funds or
                    indices). Each is labelled by its type and none of them is counted as a share.
                  </Note>
                ) : null}
                {list.error ? <ErrorBox error={list.error} /> : (
                  <ScrollRegion style={{ maxHeight: 420, overflowY: "auto" }} label="Instruments in this snapshot">
                    <Table columns={cols} rows={rows} rowKey={(r) => r.isin} onRow={pick} selected={url.market}
                      empty={list.isLoading ? "Loading…" : q ? "No instrument matches this search." : "The snapshot lists no securities."} />
                  </ScrollRegion>
                )}
                <p className="tiny" style={{ margin: 0 }}>
                  Traded value is the value the source reported for the session. A figure marked “estimate” is close × volume
                  and is not a reported traded value. A missing figure is shown as “Not available”, never as zero.
                </p>
              </Section>
            ) : null}

            {sd?.available === false && url.market && !invalidPick ? <OfficialNotices feed={sd.official_notices} isin={url.market} /> : null}
            {ready ? (
              url.market || invalidPick
                ? <SecurityDetail isin={url.market ?? ""} invalid={invalidPick} theme={theme} feed={sd?.official_notices} />
                : <Empty title="No security selected" icon="info">
                  Choose a security from the list to see its price and freshness, its history, volume and traded value, its
                  financial summaries, announcements, corporate actions, sources and the states recorded against it.
                </Empty>
            ) : null}
          </>
        )}
      </div>
    </BPage>
  );
}
