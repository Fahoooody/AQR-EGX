// The strategy behind a daily report and the research evidence recorded for it (T-054). A recommendation names the
// strategy attached to its report and links to that strategy's matching records on the Research page; when there are
// none it says so. A DEMO or FIXTURE approval is labelled as a demo record: it is not an owner approval and its gates
// were not passed. Everything here is read from the research read; nothing is inferred or approved here.
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { day, share, toSearch, type UrlState } from "../lib";
import type { TReportRef } from "../schemas";
import { Icon } from "../ui";

type Rec = Record<string, unknown>;
interface PacketLike { packet_id: string; strategy_version: string; all_passed: boolean; approved: boolean }
interface ResearchLike { packets: PacketLike[]; approvals: Rec[] }

const text = (r: Rec, k: string) => (typeof r[k] === "string" ? (r[k] as string) : "");

/** A demo or fixture approval: the server labels its origin "DEMO (not evidence)" or "FIXTURE (not evidence)". */
export function isDemoApproval(a: Rec): boolean {
  const o = text(a, "Origin").toUpperCase();
  return o.startsWith("DEMO") || o.startsWith("FIXTURE");
}

/** Anchors on the Research page that evidence links land on. */
export const packetAnchor = (packetId: string) => `rs-packet-${packetId.replace(/[^A-Za-z0-9_-]/g, "_")}`;
export const APPROVALS_ANCHOR = "rs-approvals";

export interface Evidence {
  strategy: string;
  packets: PacketLike[];
  passed: number;
  /** approvals recorded for this strategy that are not retired */
  approvals: Rec[];
  ownerApproval: Rec | null;
  demoApproval: Rec | null;
}

/** The records that match one strategy, by its exact version name. */
export function evidenceFor(strategy: string, r: ResearchLike): Evidence {
  const packets = r.packets.filter((p) => p.strategy_version === strategy);
  const approvals = r.approvals.filter((a) => text(a, "Strategy") === strategy && !a["Retired"]);
  return {
    strategy, packets, passed: packets.filter((p) => p.all_passed).length, approvals,
    ownerApproval: approvals.find((a) => !isDemoApproval(a)) ?? null,
    demoApproval: approvals.find(isDemoApproval) ?? null,
  };
}

/** The approval's date as stored (ISO), shown as a day. */
const approvedOn = (a: Rec) => { const at = text(a, "At"); return at ? day(at.slice(0, 10)) : "an unrecorded date"; };

/**
 * Opens the Research page at an anchor. The app's address keeps only its query, so the anchor is added once the new
 * address is in place; the Research page scrolls to it after its records load. A modified click opens a new tab as usual.
 */
function openAt(e: React.MouseEvent, go: (patch: Partial<UrlState>, push?: boolean) => void, anchor: string) {
  if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
  e.preventDefault();
  go({ view: "research", stock: undefined }, true);
  // Then announce the anchor: the Research page listens for it, so it lands even when it mounts with its records already
  // read (a second visit; review of a2f3f4d, finding 1), as well as when it reads them after mounting.
  window.setTimeout(() => {
    window.history.replaceState(window.history.state, "", `${window.location.search}#${anchor}`);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  }, 0);
}

/** "Strategy behind this suggestion": shown on a security's Recommendation card. */
export function StrategyEvidence({ report, url, go }: { report: TReportRef; url: UrlState; go: (patch: Partial<UrlState>, push?: boolean) => void }) {
  const q = useQuery({ queryKey: ["research"], queryFn: api.research });
  const strategy = report.strategy;
  const href = (anchor: string) => `${toSearch({ ...url, view: "research", stock: undefined, ws: undefined, panel: undefined })}#${anchor}`;
  const link = (anchor: string, label: string) => (
    <a className="aq-ev-link" href={href(anchor)} onClick={(e) => openAt(e, go, anchor)}><Icon name="flask" size={14} /> {label} <Icon name="arrow" size={13} /></a>
  );
  let body: React.ReactNode;
  if (!strategy) {
    body = <p>No strategy is attached to this report. Its suggestions come from baseline forecasts only, so there is no strategy evidence to show.</p>;
  } else if (q.isLoading) {
    body = <p role="status">Looking for this strategy's research records…</p>;
  } else if (q.error || !q.data) {
    body = <p>The research records could not be read, so the evidence for this strategy cannot be shown here.</p>;
  } else {
    const ev = evidenceFor(strategy, q.data.data);
    const first = ev.packets[0];
    body = <>
      {ev.packets.length ? <p><strong>{share(ev.passed, ev.packets.length)}</strong> recorded {ev.packets.length === 1 ? "result" : "results"} for this strategy passed every gate.</p>
        : <p><strong>No recorded test result</strong> for this strategy: there are no result checks to show.</p>}
      {ev.ownerApproval ? <p>Approved by {text(ev.ownerApproval, "Approved by") || "the owner"} on {approvedOn(ev.ownerApproval)}.</p>
        : ev.demoApproval ? <p><strong>Demo approval only.</strong> It is not an owner approval, and no passed gates are recorded for it.</p>
          : <p>No approval is recorded for this strategy.</p>}
      <div className="aq-ev-links">
        {first ? link(packetAnchor(first.packet_id), "See its result checks") : null}
        {ev.approvals.length ? link(APPROVALS_ANCHOR, "See the approval record") : null}
      </div>
    </>;
  }
  return (
    <div className="aq-ev" role="group" aria-label="Strategy behind this suggestion">
      <p className="aq-ev-k">Strategy behind this suggestion</p>
      <p className="aq-ev-v">{strategy ?? "None (baseline forecasts only)"}</p>
      {body}
    </div>
  );
}
