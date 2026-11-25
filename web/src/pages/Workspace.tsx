// Advanced workspace: movable panels over the same stored data, with linked security selection and a saved layout.
// Panels show exactly what the simple pages show (same API, same wording); only the arrangement differs. The layout is an
// interface preference stored by the local service (never a financial record).
import { useQuery } from "@tanstack/react-query";
import {
  DockviewReact, themeDark, themeLight, type DockviewApi, type DockviewReadyEvent, type IDockviewHeaderActionsProps,
  type IDockviewPanelProps, type IWatermarkPanelProps,
} from "dockview-react";
import "dockview-react/dist/styles/dockview.css";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type FunctionComponent } from "react";
import type { PageProps } from "../App";
import { api } from "../api";
import { day, money, num, qty, share, stamp, UNAVAILABLE } from "../lib";
import { ContextLine, Empty, ErrorBox, Loading, Note, Pill, PriceStatus, Table, Tile } from "../ui";
import { BPage } from "../shell/Bento";
import { ScrollRegion } from "../scrollRegion";
import { PanelTab } from "../dockTab";
import { SecurityPanel, StockFinder } from "./Stock";
import { StrategyEvidence } from "./strategyEvidence";

const LAYOUT = "advanced";
const Ctx = createContext<PageProps | null>(null);
const usePage = () => useContext(Ctx)!;

function ReportPanel() {
  const { rid, report } = usePage();
  const q = useQuery({ queryKey: ["overview", rid], queryFn: () => api.overview(rid) });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const c = q.data.data.counts;
  return (
    <ScrollRegion className="panel-body stack" style={{ gap: 10 }} label={TITLES.report}>
      <ContextLine meta={q.data.meta} />
      <p className="small" style={{ margin: 0 }}>Profile {report.profile_label ?? report.profile_id}; strategy {report.strategy ?? "none approved"}.</p>
      <div className="tiles">
        <Tile label="In this report" value={c.in_report} />
        <Tile label="Current price" value={share(c.fresh, c.in_report)} />
        <Tile label="With a recommendation" value={share(c.recommendations, c.in_report)} />
      </div>
      {q.data.data.all_blocked ? <Note tone="warn" icon="block">No recommendations: every security lacks required information.</Note> : null}
    </ScrollRegion>
  );
}

function FinderPanel() {
  const { rid, url, go } = usePage();
  const q = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid) });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  return <ScrollRegion className="panel-body" label={TITLES.finder}><StockFinder cards={q.data.data.securities} selected={url.stock} onPick={(s) => go({ stock: s })} /></ScrollRegion>;
}

function SecurityDetailPanel() {
  const { rid, report, url, go, theme } = usePage();
  const list = useQuery({ queryKey: ["securities", rid], queryFn: () => api.securities(rid) });
  const sid = url.stock ?? list.data?.data.securities[0]?.security_id;
  const q = useQuery({ queryKey: ["security", rid, sid], queryFn: () => api.security(rid, sid!), enabled: !!sid });
  if (!sid) return <ScrollRegion className="panel-body muted small" label={TITLES.security}>Pick a security in the finder.</ScrollRegion>;
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  return <ScrollRegion className="panel-body" label={TITLES.security}><SecurityPanel d={q.data.data} rid={rid} theme={theme} evidence={<StrategyEvidence report={report} url={url} go={go} />} /></ScrollRegion>;
}

function HoldingsPanel() {
  const { rid, go } = usePage();
  const q = useQuery({ queryKey: ["portfolio", rid], queryFn: () => api.portfolio(rid) });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const d = q.data.data;
  return (
    <ScrollRegion className="panel-body stack" style={{ gap: 10 }} label={TITLES.holdings}>
      <div className="tiles">
        <Tile label="Total value" value={money(d.book.equity)} />
        <Tile label="Available cash" value={money(d.book.available_cash)} />
      </div>
      <Table rowKey={(p) => p.security_id} rows={d.positions} onRow={(p) => go({ stock: p.security_id })} empty="No holdings recorded."
        columns={[
          { key: "t", label: "Security", render: (p) => p.ticker },
          { key: "s", label: "Shares", num: true, render: (p) => qty(p.shares) },
          { key: "p", label: "Last price", num: true, render: (p) => (p.last_price === null ? UNAVAILABLE : num(p.last_price)) },
          { key: "st", label: "Price", render: (p) => <PriceStatus status={p.price_status} /> },
        ]} />
      <p className="tiny">As recorded in this report. Recording trades is on the Portfolio page.</p>
    </ScrollRegion>
  );
}

function ResearchPanel() {
  const q = useQuery({ queryKey: ["research"], queryFn: api.research });
  if (q.isLoading) return <Loading />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const d = q.data.data;
  return (
    <ScrollRegion className="panel-body stack" style={{ gap: 8 }} label={TITLES.research}>
      <p className="small" style={{ margin: 0 }}>Strategy used by the daily report: <strong>{d.current_strategy ?? "none approved"}</strong></p>
      {d.campaigns.length ? d.campaigns.map((c) => {
        const r = c as { campaign_id: string; title: string; demo: boolean; last_stop: string; experiments: unknown[] };
        return (
          <div key={r.campaign_id} className="card stack" style={{ gap: 4, padding: 10 }}>
            <div className="row"><strong>{r.title}</strong>{r.demo ? <Pill tone="warn">Demo data: not evidence</Pill> : null}</div>
            <div className="tiny">{r.experiments.length} experiments · {r.last_stop}</div>
          </div>
        );
      }) : <p className="muted small">No research campaigns in this home.</p>}
      <p className="tiny">Results are tests on past data, not promises. Details and approval are on the Research page.</p>
    </ScrollRegion>
  );
}

const COMPONENTS: Record<string, FunctionComponent<IDockviewPanelProps>> = {
  report: ReportPanel, finder: FinderPanel, security: SecurityDetailPanel, holdings: HoldingsPanel, research: ResearchPanel,
};
const TITLES: Record<string, string> = {
  report: "Report status", finder: "Find a security", security: "Security", holdings: "Holdings", research: "Research",
};

/** Closes the group's active panel. It sits in the group header, outside the tab list, because a control inside a tab
 *  cannot be reached (T-067). Reset layout brings a closed panel back. */
export function CloseActive({ activePanel }: IDockviewHeaderActionsProps) {
  if (!activePanel) return null;
  const title = TITLES[activePanel.id] ?? activePanel.title ?? "panel";
  return (
    <div className="aq-dock-actions">
      <button type="button" aria-label={`Close ${title}`} title="Close (Reset layout puts it back)" onClick={() => activePanel.api.close()}>
        <span aria-hidden="true">×</span>
      </button>
    </div>
  );
}

function defaultLayout(a: DockviewApi) {
  a.clear();
  a.addPanel({ id: "finder", component: "finder", title: TITLES.finder });
  a.addPanel({ id: "security", component: "security", title: TITLES.security, position: { referencePanel: "finder", direction: "right" } });
  a.addPanel({ id: "report", component: "report", title: TITLES.report, position: { referencePanel: "finder", direction: "above" } });
  a.addPanel({ id: "holdings", component: "holdings", title: TITLES.holdings, position: { referencePanel: "finder", direction: "below" } });
  a.addPanel({ id: "research", component: "research", title: TITLES.research, position: { referencePanel: "holdings", direction: "within" } });
  a.getPanel("security")?.api.setActive();
}

export function WorkspacePage(props: PageProps) {
  const apiRef = useRef<DockviewApi | null>(null);
  const [status, setStatus] = useState<string>("");
  const [ready, setReady] = useState(false);
  const saved = useQuery({ queryKey: ["layout", LAYOUT], queryFn: () => api.layout(LAYOUT), staleTime: Infinity });

  const save = useCallback(async () => {
    if (!apiRef.current) return;
    try {
      const r = await api.saveLayout(LAYOUT, apiRef.current.toJSON());
      setStatus(`Layout saved ${stamp(r.data.saved_at)}.`);
    } catch (e) {
      setStatus(`The layout was not saved: ${e instanceof Error ? e.message : String(e)}`);
    }
  }, []);

  const onReady = useCallback((e: DockviewReadyEvent) => {
    apiRef.current = e.api;
    const stored = saved.data?.data.layout;
    try {
      if (stored) {
        e.api.fromJSON(stored as never);
        setStatus(saved.data?.data.saved_at ? `Restored the layout saved ${stamp(saved.data.data.saved_at)}.` : "");
      } else defaultLayout(e.api);
    } catch {
      defaultLayout(e.api);
      setStatus("The saved layout could not be restored, so the default layout is shown.");
    }
    if (saved.error) {
      setStatus(`Your saved layout could not be loaded (${saved.error instanceof Error ? saved.error.message : String(saved.error)}), `
        + "so the default layout is shown. Saving now replaces it.");
    }
    setReady(true);
  }, [saved.data, saved.error]);

  useEffect(() => {
    const a = apiRef.current;
    if (!a || !ready) return;
    let t: ReturnType<typeof setTimeout> | undefined;
    const d = a.onDidLayoutChange(() => { clearTimeout(t); t = setTimeout(() => void save(), 1200); });
    return () => { clearTimeout(t); d.dispose(); };
  }, [save, ready]);

  const Watermark = useMemo(() => {
    const W = ({ containerApi }: IWatermarkPanelProps) => (
      <div className="panel-body" style={{ display: "grid", placeItems: "center" }}>
        <Empty title="No panels are open in this workspace" icon="grid">
          Every panel in this workspace was closed. Restore the default arrangement to continue.
          <span className="row" style={{ justifyContent: "center", marginTop: 12 }}>
            <button type="button" className="btn primary" onClick={() => { defaultLayout(containerApi); void save(); }}>
              Reset layout
            </button>
          </span>
        </Empty>
      </div>
    );
    return W;
  }, [save]);

  if (saved.isLoading) return <Loading what="Loading your workspace" />;
  return (
    <Ctx.Provider value={props}>
      <BPage title="Advanced workspace" sub={`Report ${day(props.report.as_of_session)} · ${props.mode === "demo" ? "DEMO data, fictional companies" : "your recorded data"}`}
        ctrls={<>
          <button type="button" className="ob-link-btn aq-ctrl-btn" onClick={() => void save()}>Save layout</button>
          <button type="button" className="ob-link-btn aq-ctrl-btn" onClick={() => { if (apiRef.current) { defaultLayout(apiRef.current); void save(); } }}>
            Reset layout
          </button>
        </>}>
        <p className="tiny" style={{ margin: 0 }}>Drag panel tabs to rearrange them. Selecting a security in any panel opens it in the Security panel. {status}</p>
        <Note tone="neutral">Designed for a large screen. On a phone, open the destination pages from the home screen instead.</Note>
        <div className="workspace-host aq-dock">
          <DockviewReact components={COMPONENTS} onReady={onReady} theme={props.theme === "dark" ? themeDark : themeLight}
            defaultTabComponent={PanelTab} rightHeaderActionsComponent={CloseActive} watermarkComponent={Watermark} />
        </div>
      </BPage>
    </Ctx.Provider>
  );
}
