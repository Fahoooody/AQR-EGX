// The terminal's shared state: the report in view, the mode and theme, and the linked selection that every linked panel
// follows (OpenBB-style link group 1). A selection always says what it is: a security as stored in one issued report
// (REPORT_SNAPSHOT) or a research-only staged history (STAGING_DESCRIPTIVE). The two are never merged: a staged close is
// not a report price and nothing computed from it reaches a report panel.
import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useMemo } from "react";
import { api } from "../api";
import type { UrlState } from "../lib";
import type { z } from "zod";
import type { StagingSeriesRow, TCardBrief, TReportRef } from "../schemas";

export type SelKind = "REPORT_SNAPSHOT" | "STAGING_DESCRIPTIVE";

export interface Selection {
  kind: SelKind;
  /** security_id for a report security, series_id for a staged history */
  id: string;
  ticker: string;
  name: string | null;
  nameAr: string | null;
  isin: string | null;
  currency: string | null;
  /** the report's session for a snapshot; the last staged session for a staged history */
  asOf: string | null;
}

export interface TermValue {
  mode: "demo" | "real";
  theme: string;
  url: UrlState;
  go: (patch: Partial<UrlState>, push?: boolean) => void;
  report?: TReportRef;
  rid?: string;
  /** Staged histories are offered only in real mode (demo data is fictional and never shares a screen with them). */
  staging: boolean;
  /** False while the list of reports is still loading (so a missing `report` means "not yet", not "none"). Unset counts as ready. */
  reportsReady?: boolean;
  openPanel: (id: string) => void;
}

export const TermCtx = createContext<TermValue | null>(null);

export function useTerm(): TermValue {
  const v = useContext(TermCtx);
  if (!v) throw new Error("terminal panel outside the terminal");
  return v;
}

/** The forecast horizon in view: the address bar's, else the report's primary horizon (20 sessions when unknown). */
export function useHorizon(): number {
  const { url, rid } = useTerm();
  const ov = useQuery({ queryKey: ["overview", rid], queryFn: () => api.overview(rid!), enabled: !!rid });
  return url.horizon ?? ov.data?.data.primary_horizon ?? 20;
}

export function useReportSecurities() {
  const { rid } = useTerm();
  return useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid!), enabled: !!rid });
}

export function useStagedList() {
  const { staging } = useTerm();
  return useQuery({ queryKey: ["staging-series"], queryFn: api.stagingSeriesList, enabled: staging, retry: false, staleTime: 300_000 });
}

/** Where the linked selection stands. Only `resolved` carries a security; every other status names what was asked for. */
export type SelectionState =
  | { status: "resolved"; sel: Selection }
  | { status: "loading"; kind: SelKind; id: string }
  | { status: "missing"; kind: SelKind; id: string; reason: string }
  | { status: "error"; kind: SelKind; id: string; message: string }
  | { status: "none" };

/** An explicit selection that is not (yet) a security. */
export type Unresolved = Extract<SelectionState, { status: "loading" | "missing" | "error" }>;

type StagedRow = z.infer<typeof StagingSeriesRow>;
const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const notFound = (e: unknown) => !!e && typeof e === "object" && "status" in e && (e as { status: unknown }).status === 404;

const stagedSel = (s: StagedRow): Selection => ({ kind: "STAGING_DESCRIPTIVE", id: s.series_id, ticker: s.symbol, name: s.name_en,
  nameAr: s.name_ar, isin: s.isin, currency: s.currency, asOf: s.last_session });
const reportSel = (c: TCardBrief, asOf: string | null): Selection => ({ kind: "REPORT_SNAPSHOT", id: c.security_id, ticker: c.ticker,
  name: c.name_en ?? c.display_name, nameAr: c.name_ar, isin: null, currency: c.currency, asOf });

/**
 * The linked selection and how far it has got.
 *
 * What the address bar names is EXPLICIT: a staged `series`, else a report `stock`. An explicit selection that cannot be
 * resolved (still loading, absent from the list, the request failed, staged data not offered in demo mode) stays in that
 * state; it never falls through to another security, because that would silently change the issuer AND the data category
 * (a report snapshot versus a research-only staged history). It ends only when it resolves or the user deliberately picks
 * something else (watchlist, search, staged list: `useSelect` replaces the address bar's selection).
 * Only when the address bar names nothing is the first report security the default.
 */
export function useSelectionState(): SelectionState {
  const { url, report, rid, staging, reportsReady } = useTerm();
  const secs = useReportSecurities();
  const staged = useStagedList();
  const asOf = report?.as_of_session ?? null;
  return useMemo((): SelectionState => {
    if (url.series) {
      const kind = "STAGING_DESCRIPTIVE";
      const id = url.series;
      if (!staging) return { status: "missing", kind, id, reason: "staged histories are not offered in demo mode" };
      const s = staged.data?.data.find((r) => r.series_id === id);
      if (s) return { status: "resolved", sel: stagedSel(s) };
      if (staged.data) return { status: "missing", kind, id, reason: "it is not in the list of staged histories" };
      if (staged.error) {
        return notFound(staged.error)
          ? { status: "missing", kind, id, reason: `no staged histories are configured (${errText(staged.error)})` }
          : { status: "error", kind, id, message: errText(staged.error) };
      }
      return { status: "loading", kind, id };
    }
    const cards = secs.data?.data.securities ?? [];
    if (url.stock) {
      const kind = "REPORT_SNAPSHOT";
      const id = url.stock;
      const c = cards.find((x) => x.security_id === id);
      if (c) return { status: "resolved", sel: reportSel(c, asOf) };
      if (secs.data) return { status: "missing", kind, id, reason: "it is not in this report" };
      if (secs.error) return { status: "error", kind, id, message: errText(secs.error) };
      if (!rid) {
        return reportsReady === false ? { status: "loading", kind, id }
          : { status: "missing", kind, id, reason: "there is no daily report to find it in" };
      }
      return { status: "loading", kind, id };
    }
    // the address named a selection whose value is not a valid identifier: it stays unavailable, never the default
    const bad = url.invalid?.find((x) => x === "series" || x === "stock");
    if (bad) {
      return { status: "missing", kind: bad === "series" ? "STAGING_DESCRIPTIVE" : "REPORT_SNAPSHOT", id: "(from the address)",
        reason: "the address names it with a value that is not a valid identifier" };
    }
    const first = cards[0];
    return first ? { status: "resolved", sel: reportSel(first, asOf) } : { status: "none" };
  }, [url.series, url.stock, url.invalid, staging, rid, reportsReady, staged.data, staged.error, secs.data, secs.error, asOf]);
}

/** The resolved selection, or null while there is none (nothing chosen, or an explicit choice that is not available). */
export function useSelection(): Selection | null {
  const s = useSelectionState();
  return s.status === "resolved" ? s.sel : null;
}

/** One identity note of the staged master in words: a relationship kept separate, or an unresolved conflict (whose
 * charts are withheld). A conflict's free-form detail is read for its text; nothing is merged either way. */
export function identityNoteText(n: Record<string, unknown>): { conflict: boolean; text: string } {
  if (n.kind === "conflict") {
    const d = n.detail;
    const r = d && typeof d === "object" ? d as Record<string, unknown> : null;
    const why = typeof d === "string" ? d : r ? String(r.detail ?? r.reading ?? r.note ?? JSON.stringify(r)) : "";
    return { conflict: true, text: `Unresolved identity conflict${why ? `: ${why}` : ""}${/[.!?]$/.test(why) ? "" : "."} Charts of `
      + "the series it names are withheld until it is resolved." };
  }
  const who = Array.isArray(n.tickers) ? (n.tickers as string[]).join(" and ") : "Related listings";
  return { conflict: false, text: `Kept separate, not merged: ${who}.${n.reading ? ` ${String(n.reading)}` : ""}` };
}

/** What the panels and the status bar say about an explicit selection that is not a security (yet). */
export function describeUnresolved(s: Unresolved): { panel: string; bar: string } {
  const staged = s.kind === "STAGING_DESCRIPTIVE";
  const what = `${staged ? "staged history" : "report security"} ${s.id}`;
  if (s.status === "loading") return { panel: `Loading the selected ${what}`, bar: `Selection ${s.id}: loading` };
  const why = s.status === "missing" ? s.reason
    : `the ${staged ? "list of staged histories" : "report's securities"} could not be loaded (${s.message})`;
  return { panel: `The selected ${what} is not available: ${why}; pick another security.`, bar: `Selection ${s.id}: not available` };
}

/** Select for every linked panel. A report security and a staged series are exclusive. */
export function useSelect() {
  const { go, url } = useTerm();
  // a deliberate choice replaces an invalid selection from the address (a note about the report itself stays)
  const invalid = url.invalid?.filter((x) => x === "report");
  const rest = { invalid: invalid?.length ? invalid : undefined };
  return (kind: SelKind, id: string) =>
    kind === "STAGING_DESCRIPTIVE" ? go({ series: id, stock: undefined, ...rest }) : go({ stock: id, series: undefined, ...rest });
}
