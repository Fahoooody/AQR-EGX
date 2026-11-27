import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { day, parseUrl, stamp, toSearch, type UrlState, type View } from "./lib";
import type { TReportRef } from "./schemas";
import { Empty, ErrorBox, Icon, Loading, Note } from "./ui";
import { OverviewPage } from "./pages/Overview";
import { PortfolioPage } from "./pages/Portfolio";
import { StockPage } from "./pages/Stock";
import { Terminal } from "./terminal/Terminal";
import { SimpleSearch } from "./simple/SimpleSearch";
import { Home } from "./shell/Home";
import "./simple/simple.css";
import "./pages/overview/bento.css";
import "./shell/aq.css";

const ResearchPage = lazy(() => import("./pages/Research").then((m) => ({ default: m.ResearchPage })));
const SystemPage = lazy(() => import("./pages/System").then((m) => ({ default: m.SystemPage })));
const WorkspacePage = lazy(() => import("./pages/Workspace").then((m) => ({ default: m.WorkspacePage })));
const MarketDataPage = lazy(() => import("./pages/MarketData").then((m) => ({ default: m.MarketDataPage })));

type DesktopMode = "demo" | "real";

type DesktopWindow = Window & {
  aqrDesktopModeSwitch?: boolean;
  chrome?: { webview?: {
    postMessage: (data: string) => void;
    addEventListener: (type: "message", listener: (event: MessageEvent) => void) => void;
    removeEventListener: (type: "message", listener: (event: MessageEvent) => void) => void;
  } };
};

function ModeControl({ mode, home }: { mode: DesktopMode; home?: string }) {
  const desktop = window as DesktopWindow;
  const bridge = desktop.aqrDesktopModeSwitch ? desktop.chrome?.webview : undefined;
  const [switching, setSwitching] = useState(false);
  const [failed, setFailed] = useState(false);
  const next = mode === "real" ? "demo" : "real";
  const label = mode === "real" ? "Real mode" : "Demo mode";
  const target = next === "demo" ? "Demo" : "Real";
  const badge = <><i />{switching ? "Opening " + target + "…" : label}</>;

  useEffect(() => {
    if (!bridge) return;
    const onMessage = (event: MessageEvent) => {
      if (event.data === "aqr-mode-switch-failed") {
        setSwitching(false);
        setFailed(true);
      }
    };
    bridge.addEventListener("message", onMessage);
    return () => bridge.removeEventListener("message", onMessage);
  }, [bridge]);

  return <span className={"aq-mode " + mode} title={home ? "Workspace: " + home : undefined}>
    {bridge ? <>
      <button type="button" className="simple-mode" aria-label={label + ". Switch to " + target + " mode"}
        aria-busy={switching} disabled={switching}
        onClick={() => {
          setFailed(false);
          setSwitching(true);
          try {
            bridge.postMessage("aqr-mode:" + next);
          } catch {
            setSwitching(false);
            setFailed(true);
          }
        }}>{badge}</button>
      {failed ? <span className="aq-mode-error" role="alert">Couldn’t open {target} mode. Try again.</span> : null}
    </> : <span className="simple-mode"><i />{mode === "real" ? "Real mode" : "Demo account"}</span>}
  </span>;
}

export interface PageProps {
  rid: string;
  report: TReportRef;
  url: UrlState;
  go: (patch: Partial<UrlState>, push?: boolean) => void;
  theme: string;
  mode: "demo" | "real";
}

/** Every destination the home opens (T-053). The top bar names the current one; there is no permanent sidebar. */
export const DESTINATIONS: { view: View; label: string; icon: string }[] = [
  { view: "overview", label: "Overview", icon: "overview" },
  { view: "stock", label: "Stock details", icon: "stock" },
  { view: "portfolio", label: "Portfolio", icon: "wallet" },
  { view: "research", label: "Research", icon: "flask" },
  { view: "market", label: "Market data", icon: "doc" },
  { view: "system", label: "Data & system", icon: "server" },
  { view: "workspace", label: "Advanced workspace", icon: "grid" },
  { view: "terminal", label: "Terminal", icon: "grid" },
];

/** A notice's full sentence, with a one-line version shown instead on a phone; assistive tech always reads the full one. */
function ShortLong({ short, long }: { short: string; long: string }) {
  return <span className="aq-sl"><span className="aq-long">{long}</span><span className="aq-short" aria-hidden="true">{short}</span></span>;
}

type ThemeChoice = "system" | "light" | "dark";

function storedTheme(): ThemeChoice {
  try {
    const t = localStorage.getItem("egx-theme");
    return t === "light" || t === "dark" || t === "system" ? t : "dark";
  } catch {
    return "dark";
  }
}

function effective(choice: ThemeChoice): string {
  if (choice !== "system") return choice;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function App() {
  const [url, setUrl] = useState<UrlState>(() => parseUrl(window.location.search));
  const [themeChoice, setThemeChoice] = useState<ThemeChoice>(storedTheme);
  const [theme, setTheme] = useState(() => effective(storedTheme()));
  const terminal = url.view === "terminal";
  const pageKey = JSON.stringify([url.view, url.stock]);
  const previousPage = useRef(pageKey);

  useEffect(() => {
    if (previousPage.current !== pageKey) {
      window.scrollTo({ top: 0, left: 0, behavior: "instant" });
      document.getElementById("main")?.focus({ preventScroll: true });
    }
    previousPage.current = pageKey;
  }, [pageKey]);

  useEffect(() => {
    const onPop = () => setUrl(parseUrl(window.location.search));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  // One theme for the whole app, the terminal included (the terminal's own light/dark switch is replaced by this one).
  useEffect(() => {
    const apply = () => {
      const t = effective(themeChoice);
      setTheme(t);
      if (themeChoice === "system") document.documentElement.removeAttribute("data-theme");
      else document.documentElement.setAttribute("data-theme", themeChoice);
    };
    apply();
    try { localStorage.setItem("egx-theme", themeChoice); } catch { /* storage may be blocked; the choice still applies */ }
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    mq?.addEventListener?.("change", apply);
    return () => mq?.removeEventListener?.("change", apply);
  }, [themeChoice]);

  const go = useCallback((patch: Partial<UrlState>, push = false) => {
    setUrl((cur) => {
      const next = { ...cur, ...patch };
      // the terminal's workspace and panel belong to the terminal: leaving it drops them, so an address never mixes a
      // page with a workspace (and a page address cannot be mistaken for an old terminal address)
      if (next.view !== "terminal" && !("ws" in patch)) { delete next.ws; delete next.panel; }
      const search = toSearch(next);
      if (search !== window.location.search) window.history[push ? "pushState" : "replaceState"](null, "", search);
      return next;
    });
  }, []);

  const session = useQuery({ queryKey: ["session"], queryFn: api.session, staleTime: Infinity });
  const reports = useQuery({ queryKey: ["reports"], queryFn: api.reports, refetchInterval: 60_000 });
  const list = reports.data?.data.reports ?? [];
  const report = useMemo(() => list.find((r) => r.report_id === url.report) ?? list[0], [list, url.report]);
  // a report the address names but that is not available is never replaced silently: the latest is shown, and said so
  const reportNote = url.invalid?.includes("report") ? "The report in the address is not a valid identifier; the latest report is shown."
    : url.report && reports.isSuccess && list.length && !list.some((r) => r.report_id === url.report)
      ? `The report in the address (${url.report}) is not available; the latest report is shown.` : null;
  const pickReport = (rid: string) => {
    const invalid = url.invalid?.filter((x) => x !== "report");
    go({ report: rid, invalid: invalid?.length ? invalid : undefined }, true);
  };
  const mode = session.data?.data.mode ?? reports.data?.meta.mode;

  useEffect(() => {
    document.title = `EGX Quant Lab${mode === "demo" ? " (demo)" : ""}`;
  }, [mode]);

  const needsReport = url.view === "overview" || url.view === "stock" || url.view === "workspace";
  const props = report && mode ? { rid: report.report_id, report, url, go, theme, mode } : null;
  const here = DESTINATIONS.find((d) => d.view === url.view);
  const homeHref = toSearch({ view: "home", report: url.report });
  const goHome = (e: React.MouseEvent) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;   // a new tab or window keeps working
    e.preventDefault(); go({ view: "home", stock: undefined }, true);
  };

  return (
    // the terminal keeps its own dense panel styles, so only the pages take Simple View's shared component rules
    <div className={terminal ? "aq" : "aq simple-ui"} data-view={url.view}>
      <a className="skip" href="#main">Skip to content</a>
      {/* Two groups (T-054): the way home and the page name, then the tools. On a wide screen both groups are transparent
          to layout, so the bar is one row as before; on a phone the first group is a slim row that stays at the top while
          the page scrolls, and the tools scroll away with the page. */}
      <header className="aq-bar">
        <div className="aq-bar-nav">
          <a className="aq-brand" href={homeHref} onClick={goHome} aria-label="EGX Quant Lab: home">
            <span className="simple-brand-mark"><Icon name="stock" size={15} /></span><span className="aq-brand-name">EGX Quant Lab</span>
          </a>
          <nav className="aq-crumb" aria-label="Location">
            <a href={homeHref} onClick={goHome} aria-label="Home" aria-current={url.view === "home" ? "page" : undefined}><Icon name="grid" size={14} /><span>Home</span></a>
            {here ? <><span aria-hidden="true">/</span><strong aria-current="page"><Icon name={here.icon} size={14} /> {here.label}</strong></> : null}
          </nav>
        </div>
        <div className="aq-bar-tools">
        {!terminal ? <SimpleSearch rid={report?.report_id} go={go} /> : <span className="aq-grow" />}
        <div className="aq-ctrls">
          {list.length ? (
            <label className="aq-report">
              <span>Daily report</span>
              <select value={report?.report_id ?? ""} onChange={(e) => pickReport(e.target.value)}>
                {list.map((r) => (
                  <option key={r.report_id} value={r.report_id}>
                    {day(r.as_of_session)} · {r.profile_label ?? r.profile_id ?? "profile"}{r.is_latest ? " (latest)" : ""}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          {mode ? <ModeControl mode={mode} home={session.data?.data.home_name ?? undefined} /> : null}
        </div>
        <div className="seg aq-theme" role="group" aria-label="Colour theme">
          {(["system", "light", "dark"] as ThemeChoice[]).map((t) => (
            <button key={t} type="button" aria-pressed={themeChoice === t} onClick={() => setThemeChoice(t)}>
              {t === "system" ? "Auto" : t === "light" ? "Light" : "Dark"}
            </button>
          ))}
        </div>
        </div>
      </header>

      <div className="aq-notes">
        {/* On a phone each notice shows a one-line version; the full sentence stays for screen readers (T-054). */}
        {mode ? <div className={`banner ${mode}`} role="status"><Icon name={mode === "demo" ? "warn" : "info"} size={14} />
          {mode === "demo" ? <ShortLong short="DEMO: fictional data. Not evidence or advice." long="DEMO: fictional companies and assumed rules. Nothing here is evidence or advice." />
            : <ShortLong short="REAL MODE: you place every order; this only suggests." long="REAL MODE: suggestions only. You place every order yourself; this program never trades." />}</div> : null}
        {reportNote ? <Note tone="warn" icon="warn">{reportNote}</Note> : null}
        {report && !report.is_latest ? (
          <Note tone="warn" icon="warn">
            <ShortLong short={`Older report (${day(report.as_of_session)}): may be out of date.`}
              long={`You are viewing an older report (${day(report.as_of_session)}, issued ${stamp(report.issued_at)}). Its suggestions may be out of date; the newest report is first in the list.`} />
          </Note>
        ) : null}
        {report?.clock && report.clock !== "recorded" ? (
          <Note tone="neutral">
            <ShortLong short={`Rebuilt from stored data (“${report.clock}” clock).`}
              long={`This report was rebuilt from stored data with the “${report.clock}” clock (what was available at each date), not what the program knew when it first ran.`} />
          </Note>
        ) : null}
        {/* The market view reads no report at all, so a home without a daily-report database must not present its
            absence as a failure of the market data. Every view that does use reports still shows this. */}
        {reports.error && url.view !== "market" ? <ErrorBox error={reports.error} onRetry={() => void reports.refetch()} /> : null}
        {reports.isLoading ? <Loading what="Loading reports" /> : null}
      </div>

      <main id="main" className={`aq-main${terminal ? " aq-main-term" : ""}`} tabIndex={-1}>
        {needsReport && reports.isSuccess && !list.length ? (
          <div className="ob aq-page">
            <Empty title="No daily report yet" icon="doc">
              Reports appear after the daily job runs (<code>egxlab daily</code>, or <code>egxlab --mode demo demo --replay 40</code> for the
              demo). Without a daily report, you can still use:
              <span className="row" style={{ justifyContent: "center", marginTop: 10 }}>
                <button type="button" className="btn" onClick={() => go({ view: "portfolio" }, true)}>
                  Portfolio (live records &amp; cash)
                </button>
                <button type="button" className="btn" onClick={() => go({ view: "research" }, true)}>
                  Research (Quant &amp; ML workbenches)
                </button>
                <button type="button" className="btn" onClick={() => go({ view: "system" }, true)}>
                  Data &amp; system (sources &amp; candidate histories)
                </button>
              </span>
            </Empty>
          </div>
        ) : null}
        {needsReport && reports.isError ? (
          <div className="ob aq-page">
            <Empty title="Daily reports could not be loaded" icon="warn">
              The daily reports feed failed to load (
              {reports.error instanceof Error ? reports.error.message : String(reports.error)}). You can retry or still open:
              <span className="row" style={{ justifyContent: "center", marginTop: 10, flexWrap: "wrap", gap: 8 }}>
                <button type="button" className="btn primary" onClick={() => void reports.refetch()}>
                  Retry loading reports
                </button>
                <button type="button" className="btn" onClick={() => go({ view: "portfolio" }, true)}>
                  Portfolio (live records &amp; cash)
                </button>
                <button type="button" className="btn" onClick={() => go({ view: "market" }, true)}>
                  Market data
                </button>
                <button type="button" className="btn" onClick={() => go({ view: "research" }, true)}>
                  Research (Quant &amp; ML workbenches)
                </button>
                <button type="button" className="btn" onClick={() => go({ view: "system" }, true)}>
                  Data &amp; system
                </button>
              </span>
            </Empty>
          </div>
        ) : null}
        {!mode ? (session.error ? <ErrorBox error={session.error} onRetry={() => void session.refetch()} /> : <Loading what="Starting EGX Quant Lab" />) : null}
        <Suspense fallback={<Loading />}>
          {url.view === "home" && mode ? <Home report={report} reportsReady={reports.isSuccess} reportsFailed={reports.isError} mode={mode} url={url} go={go} /> : null}
          {terminal && mode ? (
            <Terminal url={url} go={go} mode={mode} homeName={session.data?.data.home_name} reports={list} report={report}
              reportsReady={reports.isSuccess} theme={theme === "light" ? "light" : "dark"} />
          ) : null}
          {url.view === "overview" && props ? <OverviewPage {...props} /> : null}
          {url.view === "stock" && props ? <StockPage {...props} /> : null}
          {url.view === "portfolio" && mode && !reports.isLoading ? (
            <PortfolioPage rid={report?.report_id} report={report} url={url} go={go} theme={theme} mode={mode} />
          ) : null}
          {url.view === "workspace" && props ? <WorkspacePage {...props} /> : null}
          {url.view === "research" && mode ? <ResearchPage mode={mode} go={go} url={url} theme={theme} /> : null}
          {url.view === "market" && mode ? <MarketDataPage url={url} go={go} theme={theme} /> : null}
          {url.view === "system" && mode ? <SystemPage rid={report?.report_id} theme={theme} mode={mode} go={go} url={url} /> : null}
        </Suspense>
      </main>
    </div>
  );
}
