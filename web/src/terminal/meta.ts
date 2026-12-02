// Lightweight metadata for the Terminal workspace so Home.tsx can show panel count and workspace labels without
// statically pulling dockview-react and all 32 panel bundles into the initial main chunk.
import type { WorkspaceId } from "../lib";

export const TERMINAL_PANEL_COUNT = 32;

export const WS_LABEL: Record<WorkspaceId, string> = {
  market: "Daily / Market",
  company: "Company",
  portfolio: "Portfolio",
  research: "Research",
  data: "Data",
};

export const WS_ICON: Record<WorkspaceId, string> = {
  market: "overview",
  company: "stock",
  portfolio: "wallet",
  research: "flask",
  data: "server",
};
