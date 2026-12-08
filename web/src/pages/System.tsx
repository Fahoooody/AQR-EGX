// Data & system: what the recommendations rest on, what is missing, and whether the program itself is healthy. Status is
// always shown as an icon plus words, and a finished run is never shown as a success unless every step really succeeded.
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api } from "../api";
import { FeeProfilesSection } from "./EngineSettings";
import { ExecutionSettingsSection } from "./ExecutionSettings";
import { FeeEstimateSection } from "./FeeEstimate";
import { ShortingSettingsSection } from "./ShortingSettings";
import { RunPinsSection } from "./RunPins";
import { StagingSection } from "./Staging";
import { SimplePageNav } from "../simple/SimplePageNav";
import { BCard, BHead, BPage } from "../shell/Bento";
import { TickStrip } from "./overview/charts";
import { day, share, toSearch, UNAVAILABLE, type UrlState } from "../lib";
import { ContextLine, ErrorBox, Icon, Loading, Note, Pill, Section } from "../ui";
import { TermCtx, type TermValue } from "../terminal/context";
import { CandidatesPanel } from "../terminal/panels/candidates";
import {
  ageText, AiSection, BlockersSection, CollectorSection, FreshnessSection, HealthSection, QuarantineSection, RunPill, SourcesSection, ts,
} from "./system/sections";

export { AiSection, BlockersSection, CollectorSection, FreshnessSection, HealthSection, QuarantineSection, SourcesSection };

// ------------------------------------------------------------------------------------------------ page
export interface SystemPageProps {
  rid?: string;
  theme: string;
  mode?: "demo" | "real";
  go?: (patch: Partial<UrlState>, push?: boolean) => void;
  url?: UrlState;
}

export function SystemPage({ rid, theme, mode, go, url }: SystemPageProps) {
  const q = useQuery({ queryKey: ["system", rid ?? null], queryFn: () => api.system(rid), refetchInterval: 60_000 });
  const [showCandidates, setShowCandidates] = useState(false);
  const effMode: "demo" | "real" = mode ?? q.data?.meta.mode ?? "real";
  const curUrl: UrlState = useMemo(() => url ?? { view: "system" }, [url]);
  const termTheme: "dark" | "light" = theme === "light" ? "light" : "dark";
  const termCtx: TermValue = useMemo(() => ({
    mode: effMode,
    theme: termTheme,
    url: curUrl,
    go: go ?? (() => undefined),
    rid,
    staging: effMode === "real",
    reportsReady: true,
    openPanel: (id: string) => {
      if (id === "candidates") setShowCandidates(true);
      else go?.({ view: "terminal", ws: "data", panel: id }, true);
    },
  }), [effMode, termTheme, curUrl, go, rid]);

  if (q.isLoading) return <Loading what="Loading system records" />;
  if (q.error || !q.data) {
    return (
      <BPage title="Data & system" sub="System records could not be read">
        <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
        <StagingSection theme={theme} mode={effMode} />
      </BPage>
    );
  }
  const { meta, data: d } = q.data;
  const c = d.counts;
  const candHref = toSearch({ ...curUrl, view: "terminal", ws: "data", panel: "candidates" });
  const lastRun = d.runs.find((r) => r.kind === "daily_report") ?? d.runs[0];
  const mem = d.memory_problems;
  const lastCollect = d.collector.runs[0];
  const calendar = d.calendar;
  return (
    <BPage title="Data & system" sub={meta.report ? `Report ${day(meta.report.as_of_session)} · system records read now` : "System records read now"}>
      <p className="ob-muted">
        What the recommendations rest on, what is missing, and whether the program itself is healthy.
        {meta.report ? <> Counts and reasons are for the daily report of <strong>{day(meta.report.as_of_session)}</strong>.</> : null}
      </p>
      <ContextLine meta={meta} />
      {d.outage_summary && Boolean((d.outage_summary as Record<string, unknown>).any_degraded) ? (
        <Note tone="warn" icon="warn">
          <strong>Source or freshness warning:</strong>{" "}
          {String((d.outage_summary as Record<string, unknown>).summary ?? "One or more upstream data feeds reported degraded or stale coverage.")}
        </Note>
      ) : null}
      <div className="ob-grid">
        {/* what the report rests on */}
        <BCard tone="green" span="aq-span-8" tall={2} id="sys-data" title="Data behind the report">
          <BHead id="sys-data" title="Data behind the report" side={<span className="ob-legend"><i />{meta.report ? `Report ${day(meta.report.as_of_session)}` : "No report"}</span>} />
          {c ? <>
            <div className="ob-row ob-figrow"><span className="aq-fig-l">{share(c.fresh, c.in_report)}</span><span className="ob-muted">securities have a current price (the latest price is from the expected session)</span></div>
            <TickStrip share={c.in_report ? c.fresh / c.in_report : 0} ticks={48} tall={8} />
            <div className="aq-counts">
              {([["Old price", c.stale, "The latest stored price is older than expected."], ["No price", c.no_price, "No usable price is stored."],
                ["No recommendation", c.abstentions, "Required information is missing, so the system makes no call."]] as const).map(([k, v, help]) => (
                <div key={k} title={help}><span className="ob-big ob-big-s">{share(v, c.in_report)}</span><span className="ob-muted">{k}</span></div>
              ))}
            </div>
          </> : <div className="ob-na ob-na-left"><b>No report counts</b><span>Counts come from an issued daily report; none is open.</span></div>}
        </BCard>

        <BCard tone="graph" span="aq-span-4" tall={2} id="sys-glance" title="System health">
          <BHead id="sys-glance" title="System health" />
          <div className="ob-list ob-list-tight">
            <div className="ob-row ob-li"><i className="ob-tile" aria-hidden="true"><Icon name="overview" size={14} /></i><span className="ob-li-k">Last daily report run</span><span className="ob-li-v">{lastRun ? <RunPill status={lastRun.status} /> : UNAVAILABLE}</span></div>
            <div className="ob-row ob-li ob-rule"><i className="ob-tile" aria-hidden="true"><Icon name="check" size={14} /></i><span className="ob-li-k">Records integrity</span><span className="ob-li-v">{d.ledger_chain_ok ? <Pill tone="good">Intact</Pill> : <Pill tone="bad">Broken</Pill>}</span></div>
            <div className="ob-row ob-li ob-rule"><i className="ob-tile" aria-hidden="true"><Icon name="flask" size={14} /></i><span className="ob-li-k">Research memory</span><span className="ob-li-v">{mem < 0 ? <Pill tone="warn">Could not be checked</Pill> : mem === 0 ? <Pill tone="good">No problems</Pill> : <Pill tone="bad">{mem} {mem === 1 ? "problem" : "problems"}</Pill>}</span></div>
            <div className="ob-row ob-li ob-rule"><i className="ob-tile" aria-hidden="true"><Icon name="server" size={14} /></i><span className="ob-li-k">Latest backup</span><span className="ob-li-v">{d.latest_backup_age_days === null ? <Pill tone="warn">{d.backups.length ? "Date not readable" : "No backup found"}</Pill> : ageText(d.latest_backup_age_days)}</span></div>
          </div>
          {calendar ? (
            <p className="ob-muted">
              <strong>EGX calendar.</strong>{" "}
              {calendar.covered_from && calendar.covered_to
                ? `Coverage from ${day(calendar.covered_from)} to ${day(calendar.covered_to)}. `
                : "Coverage unavailable. "}
              {calendar.coverage_state === "RENEW_SOON" ? "Add the next year's coverage soon. " : null}
              {calendar.coverage_state === "OUTSIDE_COVERAGE" || calendar.coverage_state === "UNAVAILABLE"
                ? "Today's session status is unknown."
                : calendar.verification === "VERIFIED" ? "Verified exchange calendar."
                : "Planning only. Exchange sessions are unverified."}
            </p>
          ) : null}
          <a className="ob-wide-btn" href="#sys-health"><Icon name="server" size={16} /><span>Run history and backups</span><Icon name="arrow" size={14} /></a>
        </BCard>

        <BCard tone="glass" span="ob-kpi" tall={2} id="sys-k-block" title="Blocked securities">
          <BHead id="sys-k-block" cap title="Withheld recommendations" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{d.blockers.length}</span></div>
          <p className="ob-kpi-foot">{d.blockers.length === 1 ? "Reason" : "Reasons"} a recommendation was withheld in this report. <a href="#sys-blockers">See blockers</a></p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="sys-k-quar" title="Open quarantine">
          <BHead id="sys-k-quar" cap title="Open quarantine" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{d.quarantine_open}</span></div>
          <p className="ob-kpi-foot">Records held back because their identity, time or unit is ambiguous.</p>
        </BCard>
        <BCard tone="glass" span="ob-kpi" tall={2} id="sys-k-src" title="Data sources">
          <BHead id="sys-k-src" cap title="Data sources" />
          <div className="ob-kpi-fig"><span className="ob-big ob-big-s">{d.sources.length}</span></div>
          <p className="ob-kpi-foot">Sources recorded for this home. <a href="#sys-sources">Sources</a></p>
        </BCard>
        <BCard tone="lime" span="ob-kpi" tall={2} id="sys-k-col" title="Collector">
          <BHead id="sys-k-col" cap title="Collector" side={<span className="ob-chip">{d.collector.configured ? "Configured" : "Not configured"}</span>} />
          <div className="ob-kpi-fig">
            <span className="ob-big ob-big-s">
              {!lastCollect ? "No run"
                : lastCollect.status === "COMPLETE" ? "Complete"
                  : lastCollect.status === "PARTIAL" ? "Partial"
                    : lastCollect.status === "FAILED" ? "Failed"
                      : "Interrupted"}
            </span>
          </div>
          <p className="ob-kpi-foot" style={{ overflowWrap: "anywhere" }}>
            {lastCollect ? `${lastCollect.status_text}${lastCollect.finished_at ? ` · ${ts(lastCollect.finished_at)}` : ""}` : "No collector run is recorded for this home."}
          </p>
        </BCard>
      </div>
      <SimplePageNav links={[
        ["sys-blockers", "Blockers"],
        ["sys-fresh", "Price freshness"],
        ["sys-sources", "Sources"],
        ["sys-collector", "Collector"],
        ["sys-health", "Health"],
        ["sys-engine", "Fee profiles"],
        ["sys-fee-estimate", "Fee estimate"],
        ["sys-run-pins", "Run settings"],
        ["sys-execution", "Execution scenarios"],
        ["sys-shorting", "Shorting (competition)"],
        ["sys-ai", "AI assistance"],
        ["sys-candidates", "Candidate histories"],
      ]} />

      <BlockersSection d={d} rid={rid} />
      <FreshnessSection />
      <SourcesSection d={d} />
      <QuarantineSection d={d} />
      <CollectorSection col={d.collector} />
      <HealthSection d={d} />
      <FeeProfilesSection />
      <FeeEstimateSection />
      <RunPinsSection />
      <ExecutionSettingsSection />
      <ShortingSettingsSection />
      <AiSection raw={d.ai} />

      <Section title="Candidate histories (research-only)" id="sys-candidates">
        <div className="card stack" style={{ gap: 8 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3 style={{ margin: 0 }}>Price-candidate v4 histories</h3>
            <Pill tone="info">Research-only · separate from expansion staging</Pill>
          </div>
          <p className="small" style={{ margin: 0 }}>
            Inspect price-candidate v4 series (lineage, raw check, overlap reconciliation and research masks) stored in the staging home.
            These are distinct from the expansion-package staged histories below and from the collector bridge.
          </p>
          <div className="row">
            <button type="button" className="btn primary" aria-pressed={showCandidates}
              onClick={() => setShowCandidates((x) => !x)}>
              {showCandidates ? "Hide Candidate histories" : "Open Candidate histories here"}
            </button>
            <a className="btn" href={candHref}
              onClick={(e) => { e.preventDefault(); go?.({ view: "terminal", ws: "data", panel: "candidates" }, true); }}>
              Open Candidate histories in Terminal
            </a>
          </div>
          {showCandidates ? (
            <TermCtx.Provider value={termCtx}>
              {/* rd-context supplies the terminal colour tokens this panel's rules read; outside the terminal they would
                  resolve to nothing and the focus ring and the decision cards' left rules would collapse. */}
              <div className="rd-context" data-theme={termTheme} style={{ marginTop: 8 }}>
                <CandidatesPanel />
              </div>
            </TermCtx.Provider>
          ) : null}
        </div>
      </Section>

      <StagingSection theme={theme} mode={effMode} />
    </BPage>
  );
}
