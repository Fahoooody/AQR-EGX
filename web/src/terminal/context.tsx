// The terminal's shared state: the report in view, the mode and theme, and the linked selection that every linked panel
// follows (OpenBB-style link group 1). A selection always says what it is: a security as stored in one issued report
// (REPORT_SNAPSHOT) or a research-only staged history (STAGING_DESCRIPTIVE). The two are never merged: a staged close is
// not a report price and nothing computed from it reaches a report panel.
import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useMemo } from "react";
import { api } from "../api";
import type { UrlState } from "../lib";
import type { TReportRef } from "../schemas";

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

/** The linked selection: an explicitly chosen staged series, else the chosen (or first) report security. */
export function useSelection(): Selection | null {
  const { url, report, staging } = useTerm();
  const secs = useReportSecurities();
  const staged = useStagedList();
  return useMemo(() => {
    if (staging && url.series) {
      const s = staged.data?.data.find((r) => r.series_id === url.series);
      if (s) {
        return { kind: "STAGING_DESCRIPTIVE", id: s.series_id, ticker: s.symbol, name: s.name_en, nameAr: s.name_ar, isin: s.isin,
          currency: s.currency, asOf: s.last_session };
      }
    }
    const cards = secs.data?.data.securities ?? [];
    const c = cards.find((x) => x.security_id === url.stock) ?? cards[0];
    if (!c) return null;
    return { kind: "REPORT_SNAPSHOT", id: c.security_id, ticker: c.ticker, name: c.name_en ?? c.display_name, nameAr: c.name_ar,
      isin: null, currency: c.currency, asOf: report?.as_of_session ?? null };
  }, [staging, url.series, url.stock, staged.data, secs.data, report?.as_of_session]);
}

/** Select for every linked panel. A report security and a staged series are exclusive. */
export function useSelect() {
  const { go } = useTerm();
  return (kind: SelKind, id: string) =>
    kind === "STAGING_DESCRIPTIVE" ? go({ series: id, stock: undefined }) : go({ stock: id, series: undefined });
}
