// Every terminal panel, the workspace it belongs to, whether it follows the linked selection, and each workspace's
// starter layout. Any panel can be opened in any workspace from "Add panel".
import type { DockviewApi } from "dockview-react";
import type { FunctionComponent } from "react";
import type { WorkspaceId } from "../lib";
import { WS_ICON, WS_LABEL } from "./meta";
import {
  BridgePanel, CollectorPanel, EligibilityPanel, FreshnessPanel, HealthPanel, SourcesPanel, StagedListPanel, StatusPanel,
} from "./panels/data";
import { AttentionPanel, BriefPanel, CompanyPanel, NewsPanel, PricePanel, SecuritiesPanel } from "./panels/market";
import { EntryPanel, EquityPanel, HoldingsPanel, LedgerPanel, ProposalPanel } from "./panels/portfolio";
import { CandidatesPanel } from "./panels/candidates";
import { MlPanel } from "./panels/ml";
import { QuantPanel } from "./panels/quant";
import { AlphaScannerPanel, FundamentalsPanel, InsiderPanel, ReturnsPanel, ScreenerPanel, SentimentPanel, UniversePanel } from "./panels/lakehouse";
import { CampaignsPanel, GatesPanel, LibraryPanel, StrategiesPanel } from "./panels/research";

export interface PanelDef {
  title: string;
  ws: WorkspaceId;
  /** follows link group 1 (the linked selection) */
  linked?: boolean;
  comp: FunctionComponent;
  hint: string;
}

export const PANELS: Record<string, PanelDef> = {
  securities: { title: "Watchlist", ws: "market", comp: SecuritiesPanel, hint: "The report's securities: close, price status, suggestion" },
  price: { title: "Price chart", ws: "market", linked: true, comp: PricePanel, hint: "Dated closing prices of the linked security" },
  company: { title: "Company", ws: "market", linked: true, comp: CompanyPanel, hint: "The linked security in this report: suggestion, forecast ranges, risk" },
  brief: { title: "Daily brief", ws: "market", comp: BriefPanel, hint: "Counts, summary, notes and the report's suggestions" },
  attention: { title: "Needs attention", ws: "market", comp: AttentionPanel, hint: "Holdings the report flags" },
  news: { title: "News", ws: "market", comp: NewsPanel, hint: "News and disclosures linked to the report, with sources" },
  holdings: { title: "Holdings", ws: "portfolio", comp: HoldingsPanel, hint: "Holdings and cash as of the report (snapshot)" },
  proposal: { title: "Proposed changes", ws: "portfolio", comp: ProposalPanel, hint: "The report's suggested changes: never executed" },
  ledger: { title: "Your records", ws: "portfolio", comp: LedgerPanel, hint: "Your recorded trades and cash as they are now" },
  entry: { title: "Record an entry", ws: "portfolio", comp: EntryPanel, hint: "Record your own trade, cash or correction" },
  equity: { title: "Value history", ws: "portfolio", comp: EquityPanel, hint: "Recorded portfolio value at each report" },
  strategies: { title: "Strategies", ws: "research", comp: StrategiesPanel, hint: "Hypotheses, strategies and trial budgets" },
  gates: { title: "Gates and approvals", ws: "research", comp: GatesPanel, hint: "Research packets, their checks and approval state" },
  campaigns: { title: "Campaigns", ws: "research", comp: CampaignsPanel, hint: "Research campaigns: budgets, results, critiques, memory" },
  library: { title: "Library", ws: "research", comp: LibraryPanel, hint: "Preserved documents and their permitted uses" },
  ml: { title: "ML workbench", ws: "research", comp: MlPanel, hint: "DEMO research: build a versioned dataset, run an approved model, inspect stored results" },
  quant: { title: "Quant workbench", ws: "research", comp: QuantPanel, hint: "Momentum, pairs, Monte Carlo, frontier, options, fixed income, factors: research engines on synthetic, demo or eligible staged data" },
  status: { title: "Daily status", ws: "data", comp: StatusPanel, hint: "Coverage counts and why recommendations are blocked" },
  freshness: { title: "Freshness", ws: "data", comp: FreshnessPanel, hint: "Price freshness and coverage by security" },
  sources: { title: "Sources", ws: "data", comp: SourcesPanel, hint: "Data sources and held-back (quarantined) records" },
  collector: { title: "Collector runs", ws: "data", comp: CollectorPanel, hint: "The research collector's recorded runs (read only)" },
  health: { title: "Health", ws: "data", comp: HealthPanel, hint: "Ledger chain, backups, research memory and model use" },
  staged: { title: "Staged histories", ws: "data", comp: StagedListPanel, hint: "Research-only historical reported closes (real mode)" },
  candidates: { title: "Candidate histories", ws: "data", comp: CandidatesPanel, hint: "Data readiness of the price-candidate v4 histories: what each may be used for, what blocks the rest, and where it came from (research only)" },
  eligibility: { title: "Eligibility by use", ws: "data", comp: EligibilityPanel, hint: "What staged data may and may not be used for" },
  universe: { title: "Universe & data quality", ws: "data", comp: UniversePanel, hint: "Securities and daily consensus tiers and flags from the research lakehouse (RESEARCH_ONLY)" },
  returns: { title: "Returns explorer", ws: "research", comp: ReturnsPanel, hint: "Causal total returns per security in nominal, excess, real or USD terms (RESEARCH_ONLY)" },
  screener: { title: "Screener", ws: "research", comp: ScreenerPanel, hint: "Multi-condition filters over lakehouse views; saved screens stay in this browser" },
  alpha: { title: "Alpha & HRP scanner", ws: "research", comp: AlphaScannerPanel, hint: "Live Multi-Factor + skfolio HRP ranking with EGX liquidity, valuation and insider flags (RESEARCH_ONLY)" },
  fundamentals: { title: "Fundamentals & filings", ws: "research", comp: FundamentalsPanel, hint: "Statement lines with the filing's sha256 and page (RESEARCH_ONLY)" },
  insiders: { title: "Insider dealings", ws: "research", comp: InsiderPanel, hint: "EGX insider bulletin rows (RESEARCH_ONLY)" },
  sentiment: { title: "Sentiment", ws: "research", comp: SentimentPanel, hint: "Local text sentiment of disclosures and news: qualitative, never prices (RESEARCH_ONLY)" },
  bridge: { title: "Collector bridge", ws: "data", comp: BridgePanel, hint: "Offline collector-to-expansion bridge status (real mode)" },
};

export { WS_ICON, WS_LABEL };

type Spec = { id: string; ref?: string; dir?: "right" | "below" | "above" | "left" | "within"; w?: number; h?: number };

const STARTERS: Record<WorkspaceId, Spec[]> = {
  market: [
    { id: "securities", w: 460 },
    { id: "attention", ref: "securities", dir: "within" },
    { id: "price", ref: "securities", dir: "right" },
    { id: "brief", ref: "price", dir: "below", h: 320 },
    { id: "company", ref: "brief", dir: "within" },
    { id: "news", ref: "brief", dir: "within" },
  ],
  company: [
    { id: "company", w: 560 },
    { id: "price", ref: "company", dir: "right" },
    { id: "news", ref: "price", dir: "below", h: 280 },
  ],
  portfolio: [
    { id: "holdings", w: 560 },
    { id: "proposal", ref: "holdings", dir: "right" },
    { id: "equity", ref: "holdings", dir: "below", h: 260 },
    { id: "ledger", ref: "proposal", dir: "below", h: 320 },
    { id: "entry", ref: "ledger", dir: "within" },
  ],
  research: [
    { id: "strategies", w: 400 },
    { id: "gates", ref: "strategies", dir: "below", h: 300 },
    { id: "library", ref: "gates", dir: "within" },
    { id: "campaigns", ref: "gates", dir: "within" },
    { id: "alpha", ref: "strategies", dir: "right" },
    { id: "quant", ref: "alpha", dir: "within" },
    { id: "ml", ref: "alpha", dir: "within" },
  ],
  data: [
    { id: "status" },
    { id: "candidates", ref: "status", dir: "within" },
    { id: "freshness", ref: "status", dir: "within" },
    { id: "sources", ref: "status", dir: "within" },
    { id: "collector", ref: "status", dir: "within" },
    { id: "health", ref: "status", dir: "within" },
    { id: "eligibility", ref: "status", dir: "right", w: 520 },
    { id: "staged", ref: "eligibility", dir: "below", h: 320 },
    { id: "bridge", ref: "staged", dir: "within" },
  ],
};

/** Which panel each starter group shows first (a panel added "within" a group would otherwise take the front). */
const FRONT: Record<WorkspaceId, string[]> = {
  market: ["securities", "price", "brief"],
  company: [],
  portfolio: ["ledger"],
  research: ["alpha", "strategies", "gates"],
  data: ["status", "eligibility", "staged"],
};

/** The panels a workspace starts with (also the order offered on narrow screens). */
export function starterPanels(ws: WorkspaceId): string[] {
  return STARTERS[ws].map((s) => s.id).filter((id) => PANELS[id]);
}

export function applyStarter(api: DockviewApi, ws: WorkspaceId): void {
  api.clear();
  for (const s of STARTERS[ws]) {
    const def = PANELS[s.id];
    if (!def) continue;
    api.addPanel({
      id: s.id, component: s.id, title: def.title,
      ...(s.ref && api.getPanel(s.ref) ? { position: { referencePanel: s.ref, direction: s.dir ?? "right" } } : {}),
      ...(s.w ? { initialWidth: s.w } : {}), ...(s.h ? { initialHeight: s.h } : {}),
    });
  }
  for (const id of FRONT[ws]) api.getPanel(id)?.api.setActive();
  api.panels[0]?.api.setActive();
}

/** Add a panel, or bring it forward when it is already open. */
export function openIn(api: DockviewApi, id: string): void {
  const def = PANELS[id];
  if (!def) return;
  const open = api.getPanel(id);
  if (open) { open.api.setActive(); return; }
  const ref = api.activePanel;
  api.addPanel({ id, component: id, title: def.title, ...(ref ? { position: { referencePanel: ref.id, direction: "right" } } : {}) });
}
