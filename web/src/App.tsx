import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { day, parseUrl, stamp, toSearch, type UrlState, type View } from "./lib";
import type { TReportRef } from "./schemas";
import { Empty, ErrorBox, Icon, Loading, Note } from "./ui";
import { OverviewPage } from "./pages/Overview";
import { PortfolioPage } from "./pages/Portfolio";
import { StockPage } from "./pages/Stock";
import { Terminal } from "./terminal/Terminal";

const ResearchPage = lazy(() => import("./pages/Research").then((m) => ({ default: m.ResearchPage })));
const SystemPage = lazy(() => import("./pages/System").then((m) => ({ default: m.SystemPage })));
const WorkspacePage = lazy(() => import("./pages/Workspace").then((m) => ({ default: m.WorkspacePage })));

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
  { view: "system", label: "Data & system", icon: "server" },
];

type ThemeChoice = "system" | "light" | "dark";

function storedTheme(): ThemeChoice {
  try {
    const t = localStorage.getItem("egx-theme");
    return t === "light" || t === "dark" ? t : "system";
  } catch {
    return "system";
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

  const needsReport = url.view === "overview" || url.view === "stock" || url.view === "portfolio" || url.view === "workspace";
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
    <>
      <a className="skip" href="#main">Skip to content</a>
      {mode ? (
        <div className={`banner ${mode}`} role="status">
          <Icon name={mode === "demo" ? "warn" : "info"} size={16} />
          {mode === "demo"
            ? <span>DEMO: fictional companies and assumed rules. Nothing here is evidence or advice.</span>
            : <span>REAL MODE: suggestions only. You place every order yourself; this program never trades.</span>}
          {session.data ? <span className="sep hide-phone">·</span> : null}
          {session.data ? <span className="hide-phone">Data folder: {session.data.data.home_name}</span> : null}
        </div>
      ) : null}
      <div className="app">
        <nav className="side" aria-label="Main">
          <div className="brand"><Icon name="stock" /> EGX Quant Lab</div>
          <div className="nav">
            {NAV.map((n) => (
              <a key={n.view} href={toSearch({ ...url, view: n.view })} aria-current={url.view === n.view ? "page" : undefined}
                onClick={(e) => { e.preventDefault(); go({ view: n.view }, true); }}>
                <Icon name={n.icon} /> <span>{n.label}</span>
              </a>
            ))}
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
          <div className="side-foot">Suggestions only. You decide and place every order at your broker.</div>
        </nav>
        <main id="main" className="main" tabIndex={-1}>
          <div className="topbar">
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
            {reports.error ? <ErrorBox error={reports.error} /> : null}
            {reports.isLoading ? <Loading what="Loading reports" /> : null}
            {needsReport && reports.isSuccess && !list.length ? (
              <Empty title="No daily report yet" icon="doc">
                Reports appear after the daily job runs (`egxlab daily`, or `egxlab --mode demo demo --replay 40` for the
                demo). Research and Data & system still work.
              </Empty>
            ) : null}
            <Suspense fallback={<Loading />}>
              {url.view === "overview" && props ? <OverviewPage {...props} /> : null}
              {url.view === "stock" && props ? <StockPage {...props} /> : null}
              {url.view === "portfolio" && props ? <PortfolioPage {...props} /> : null}
              {url.view === "workspace" && props ? <WorkspacePage {...props} /> : null}
              {url.view === "research" && mode ? <ResearchPage mode={mode} /> : null}
              {url.view === "system" && mode ? <SystemPage rid={report?.report_id} theme={theme} /> : null}
            </Suspense>
          </div>
        </main>
      </div>
    </>
  );
}
