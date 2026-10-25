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
import "./simple/simple.css";

const ResearchPage = lazy(() => import("./pages/Research").then((m) => ({ default: m.ResearchPage })));
const SystemPage = lazy(() => import("./pages/System").then((m) => ({ default: m.SystemPage })));
const WorkspacePage = lazy(() => import("./pages/Workspace").then((m) => ({ default: m.WorkspacePage })));
const MarketDataPage = lazy(() => import("./pages/MarketData").then((m) => ({ default: m.MarketDataPage })));

export interface PageProps {
  rid: string;
  report: TReportRef;
  url: UrlState;
  go: (patch: Partial<UrlState>, push?: boolean) => void;
  theme: string;
  mode: "demo" | "real";
}

const NAV: { view: View; label: string; icon: string }[] = [
  { view: "overview", label: "Overview", icon: "overview" },
  { view: "stock", label: "Stock details", icon: "stock" },
  { view: "portfolio", label: "Portfolio", icon: "wallet" },
  { view: "research", label: "Research", icon: "flask" },
  { view: "market", label: "Market data", icon: "doc" },
  { view: "system", label: "Data & system", icon: "server" },
];

/** The heading a nav item sits under. "Collected data" groups the market snapshot with the data and system records. */
const NAV_GROUP: Partial<Record<View, string>> = {
  overview: "Overview", stock: "Account", research: "Insights & research", market: "Collected data",
};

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

/** The terminal has its own theme choice: dark unless the owner picked light. */
function storedTermTheme(): "dark" | "light" {
  try {
    return localStorage.getItem("egx-term-theme") === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export function App() {
  const [url, setUrl] = useState<UrlState>(() => parseUrl(window.location.search));
  const [themeChoice, setThemeChoice] = useState<ThemeChoice>(storedTheme);
  const [theme, setTheme] = useState(() => effective(storedTheme()));
  const [termTheme, setTermTheme] = useState<"dark" | "light">(storedTermTheme);
  const terminal = url.ui !== "simple";
  const pageKey = JSON.stringify([terminal, url.view, url.stock]);
  const previousPage = useRef(pageKey);

  useEffect(() => {
    if (!terminal && previousPage.current !== pageKey) {
      window.scrollTo({ top: 0, left: 0, behavior: "instant" });
      document.getElementById("main")?.focus({ preventScroll: true });
    }
    previousPage.current = pageKey;
  }, [terminal, pageKey]);

  useEffect(() => {
    const onPop = () => setUrl(parseUrl(window.location.search));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    if (terminal) {
      document.documentElement.setAttribute("data-theme", termTheme);
      try { localStorage.setItem("egx-term-theme", termTheme); } catch { /* storage may be blocked; the choice still applies */ }
      return;
    }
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
  }, [themeChoice, terminal, termTheme]);

  const go = useCallback((patch: Partial<UrlState>, push = false) => {
    setUrl((cur) => {
      const next = { ...cur, ...patch };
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

  if (terminal) {
    return mode ? (
      <Terminal url={url} go={go} mode={mode} homeName={session.data?.data.home_name} reports={list} report={report}
        reportsReady={reports.isSuccess} theme={termTheme} setTheme={setTermTheme} reportNote={reportNote}
        onPickReport={pickReport} />
    ) : (
      <div className="term-boot">{session.error ? <ErrorBox error={session.error} /> : <Loading what="Starting the terminal" />}</div>
    );
  }

  return (
    <div className="simple-ui">
      <a className="skip" href="#main">Skip to content</a>
      <div className="app">
        <nav className="side" aria-label="Main">
          <div className="brand"><span className="simple-brand-mark"><Icon name="stock" size={17} /></span> EGX Quant Lab</div>
          <div className="simple-account"><span className="tiny">Your workspace</span><strong>{session.data?.data.home_name ?? "EGX Quant Lab"}</strong>{mode ? <span className="simple-mode"><i />{mode === "real" ? "Real mode" : "Demo account"}</span> : null}</div>
          <div className="nav">
            {NAV.map((n) => (
              <div className="simple-nav-item" key={n.view}>
              {NAV_GROUP[n.view] ? <span className="simple-nav-label">{NAV_GROUP[n.view]}</span> : null}
              <a href={toSearch({ ...url, view: n.view })} aria-current={url.view === n.view ? "page" : undefined}
                onClick={(e) => { e.preventDefault(); go({ view: n.view }, true); }}>
                <Icon name={n.icon} /> <span>{n.label}</span>
              </a>
              </div>
            ))}
            <span className="simple-nav-label simple-tools-label">Tools</span>
            <a className="ws" href={toSearch({ ...url, view: "workspace" })}
              aria-current={url.view === "workspace" ? "page" : undefined}
              onClick={(e) => { e.preventDefault(); go({ view: "workspace" }, true); }}>
              <Icon name="grid" /> <span>Advanced workspace</span>
            </a>
            <a className="ws" href={toSearch({ ...url, ui: undefined })}
              onClick={(e) => { e.preventDefault(); go({ ui: undefined }, true); }}>
              <Icon name="overview" /> <span>Terminal view</span>
            </a>
          </div>
          <div className="side-foot"><span className="simple-brand-mark"><Icon name="flask" size={16} /></span><div><strong>Personal quant workspace</strong><span>Suggestions only. You place every order.</span></div></div>
        </nav>
        <main id="main" className="main" tabIndex={-1}>
          <div className="topbar">
            <div className="simple-breadcrumb"><span>Workspace</span><span>/</span><Icon name={NAV.find((n) => n.view === url.view)?.icon ?? "grid"} size={15} /><strong>{NAV.find((n) => n.view === url.view)?.label ?? "Advanced workspace"}</strong></div>
            <SimpleSearch rid={report?.report_id} go={go} />
            <div className="controls">
              {list.length ? (
                <label className="field">
                  Daily report
                  <select value={report?.report_id ?? ""} onChange={(e) => pickReport(e.target.value)}>
                    {list.map((r) => (
                      <option key={r.report_id} value={r.report_id}>
                        {day(r.as_of_session)} · {r.profile_label ?? r.profile_id ?? "profile"}{r.is_latest ? " (latest)" : ""}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
            </div>
            <div className="controls">
              <div className="seg" role="group" aria-label="Colour theme">
                {(["system", "light", "dark"] as ThemeChoice[]).map((t) => (
                  <button key={t} type="button" aria-pressed={themeChoice === t} onClick={() => setThemeChoice(t)}>
                    {t === "system" ? "Auto" : t === "light" ? "Light" : "Dark"}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <div className="content stack">
            {mode ? <div className={`banner ${mode}`} role="status"><Icon name={mode === "demo" ? "warn" : "info"} size={14} /><span>{mode === "demo" ? "DEMO: fictional companies and assumed rules. Nothing here is evidence or advice." : "REAL MODE: suggestions only. You place every order yourself; this program never trades."}</span></div> : null}
            {reportNote ? <Note tone="warn" icon="warn">{reportNote}</Note> : null}
            {report && !report.is_latest ? (
              <Note tone="warn" icon="warn">
                You are viewing an older report ({day(report.as_of_session)}, issued {stamp(report.issued_at)}). Its
                suggestions may be out of date; the newest report is first in the list.
              </Note>
            ) : null}
            {report?.clock && report.clock !== "recorded" ? (
              <Note tone="neutral">
                This report was rebuilt from stored data with the “{report.clock}” clock (what was available at each date),
                not what the program knew when it first ran.
              </Note>
            ) : null}
            {/* The market view reads no report at all, so a home without a daily-report database must not present its
                absence as a failure of the market data. Every view that does use reports still shows this. */}
            {reports.error && url.view !== "market" ? <ErrorBox error={reports.error} /> : null}
            {reports.isLoading ? <Loading what="Loading reports" /> : null}
            {needsReport && reports.isSuccess && !list.length ? (
              <Empty title="No daily report yet" icon="doc">
                Reports appear after the daily job runs (<code>egxlab daily</code>, or <code>egxlab --mode demo demo --replay 40</code> for the
                demo). Without a daily report, you can still use:
                <div className="row" style={{ justifyContent: "center", marginTop: 10 }}>
                  <button type="button" className="btn" onClick={() => go({ view: "portfolio" }, true)}>
                    Portfolio (live records &amp; cash)
                  </button>
                  <button type="button" className="btn" onClick={() => go({ view: "research" }, true)}>
                    Research (Quant &amp; ML workbenches)
                  </button>
                  <button type="button" className="btn" onClick={() => go({ view: "system" }, true)}>
                    Data &amp; system (sources &amp; candidate histories)
                  </button>
                </div>
              </Empty>
            ) : null}
            <Suspense fallback={<Loading />}>
              {url.view === "overview" && props ? <OverviewPage {...props} /> : null}
              {url.view === "stock" && props ? <StockPage {...props} /> : null}
              {url.view === "portfolio" && mode && (reports.isSuccess || report) ? (
                <PortfolioPage rid={report?.report_id} report={report} url={url} go={go} theme={theme} mode={mode} />
              ) : null}
              {url.view === "workspace" && props ? <WorkspacePage {...props} /> : null}
              {url.view === "research" && mode ? <ResearchPage mode={mode} go={go} url={url} theme={theme} /> : null}
              {url.view === "market" && mode ? <MarketDataPage url={url} go={go} theme={theme} /> : null}
              {url.view === "system" && mode ? <SystemPage rid={report?.report_id} theme={theme} mode={mode} go={go} url={url} /> : null}
            </Suspense>
          </div>
        </main>
      </div>
    </div>
  );
}
