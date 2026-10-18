// The EGX Quant Lab terminal: the desktop default. A compact rail, a global toolbar with search, workspace tabs, a dock
// of movable panels (dockview, MIT) linked to one selection, a right-side assistant dock and a status bar. Each
// workspace's arrangement is an interface preference saved by the local service for this home and mode only (never a
// financial record); nothing is saved just by opening a workspace, and a reset can be undone. Narrow screens show one
// panel at a time. Nothing on this screen calls a market source, the collector or a model.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  DockviewReact, themeDark, themeLight, type DockviewApi, type DockviewReadyEvent, type IDockviewHeaderActionsProps,
  type IDockviewPanelProps, type IWatermarkPanelProps, type SerializedDockview,
} from "dockview-react";
import "dockview-react/dist/styles/dockview.css";
import {
  type Dispatch, type FunctionComponent, type ReactNode, type SetStateAction, useCallback, useEffect, useMemo, useRef, useState,
} from "react";
import { api } from "../api";
import { day, matches, stamp, toSearch, type UrlState, WORKSPACES, type WorkspaceId } from "../lib";
import type { TReportRef } from "../schemas";
import { Icon } from "../ui";
import { Assistant } from "./Assistant";
import {
  describeUnresolved, TermCtx, type TermValue, useReportSecurities, useSelect, useSelection, useSelectionState, useStagedList, useTerm,
} from "./context";
import { Chip, Dot, TEmpty, TIcon, TLoading } from "./kit";
import { applyStarter, openIn, PANELS, starterPanels, WS_ICON, WS_LABEL } from "./registry";
import "./terminal.css";

export interface TerminalProps {
  url: UrlState;
  go: (patch: Partial<UrlState>, push?: boolean) => void;
  mode: "demo" | "real";
  homeName?: string;
  reports: TReportRef[];
  report?: TReportRef;
  reportsReady: boolean;
  theme: "dark" | "light";
  setTheme: (t: "dark" | "light") => void;
  /** Says that the report the address named is not available and the latest is shown instead (never silent). */
  reportNote?: string | null;
  /** Choose a report deliberately (clears an invalid report from the address). */
  onPickReport?: (rid: string) => void;
}

const COMPONENTS: Record<string, FunctionComponent<IDockviewPanelProps>> = Object.fromEntries(
  Object.entries(PANELS).map(([id, d]) => {
    const C = d.comp;
    const Wrapped = () => <C />;
    Wrapped.displayName = `Panel(${id})`;
    return [id, Wrapped];
  }),
);

function useMedia(query: string): boolean {
  const [m, setM] = useState(() => window.matchMedia?.(query).matches ?? false);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return;
    const on = () => setM(mq.matches);
    mq.addEventListener("change", on);
    on();
    return () => mq.removeEventListener("change", on);
  }, [query]);
  return m;
}

// Panels sit apart on the canvas, as on the OpenBB reference; dropping a tab shows a thin insertion line.
const DARK = { ...themeDark, gap: 8, dndTabIndicator: "line" as const };
const LIGHT = { ...themeLight, gap: 8, dndTabIndicator: "line" as const };

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const hhmm = (iso: string | null | undefined) => (iso ? stamp(iso).split(", ")[1] ?? stamp(iso) : "");

/** A saved layout is used only when every panel in it still exists. */
function usable(l: unknown): l is SerializedDockview {
  const p = (l as { panels?: Record<string, { contentComponent?: string }> } | null)?.panels;
  return !!p && typeof p === "object" && Object.values(p).every((x) => !!x?.contentComponent && x.contentComponent in PANELS);
}

type Msg = { text: string; tone?: "warn"; undo?: () => void } | null;

// ------------------------------------------------------------------------------------------------ panel header
function HeadActions(p: IDockviewHeaderActionsProps) {
  const sel = useSelection();
  const [, bump] = useState(0);
  useEffect(() => {
    const d = p.containerApi.onDidLayoutChange(() => bump((x) => x + 1));
    return () => d.dispose();
  }, [p.containerApi]);
  const id = p.activePanel?.id;
  const def = id ? PANELS[id] : undefined;
  const max = p.api.isMaximized();
  const stage = sel?.kind === "STAGING_DESCRIPTIVE";
  return (
    <div className="t-head-actions">
      {def?.linked && sel ? (
        <span className={`t-link${stage ? " stage" : ""}`}
          title={`Link group 1: follows the selection (${stage ? "research-only staged history" : "report snapshot"})`}>
          <b aria-hidden="true">1</b><span>{sel.ticker}</span>
        </span>
      ) : null}
      <button type="button" aria-label={max ? `Restore ${def?.title ?? "panel"} size` : `Maximize ${def?.title ?? "panel"}`}
        title={max ? "Restore" : "Maximize"} onClick={() => (max ? p.containerApi.exitMaximizedGroup() : p.api.maximize())}>
        <TIcon name={max ? "restore" : "max"} size={14} />
      </button>
      <button type="button" aria-label={`Close ${def?.title ?? "panel"}`} title="Close (reopen it from Add panel)"
        onClick={() => p.activePanel?.api.close()}>
        <TIcon name="close" size={14} />
      </button>
    </div>
  );
}

type ReadyDock = { ws: WorkspaceId; api: DockviewApi } | null;

// ------------------------------------------------------------------------------------------------ dock (per workspace)
function Dock({ ws, onApi, setMsg }: { ws: WorkspaceId; onApi: Dispatch<SetStateAction<ReadyDock>>; setMsg: Dispatch<SetStateAction<Msg>> }) {
  const { theme } = useTerm();
  const name = `term-${ws}`;
  const qc = useQueryClient();
  const saved = useQuery({ queryKey: ["layout", name], queryFn: () => api.layout(name), staleTime: Infinity, retry: false });
  const apiRef = useRef<DockviewApi | null>(null);
  const last = useRef("");
  const [ready, setReady] = useState(false);

  const save = useCallback(async (json: SerializedDockview) => {
    const s = JSON.stringify(json);
    if (s === last.current) return;
    last.current = s;
    try {
      const r = await api.saveLayout(name, json);
      qc.setQueryData(["layout", name], r);
      // a pending "Undo" (after a reset) stays offered after the reset itself is saved
      setMsg((m) => (m?.undo ? { ...m, text: `${m.text.split(" · ")[0]} · saved ${hhmm(r.data.saved_at)}` }
        : { text: `Layout saved ${hhmm(r.data.saved_at)}` }));
    } catch (e) {
      last.current = "";
      setMsg({ text: `Layout not saved: ${errText(e)}`, tone: "warn" });
    }
  }, [name, qc, setMsg]);

  const onReady = useCallback((e: DockviewReadyEvent) => {
    apiRef.current = e.api;
    const stored = saved.data?.data.layout;
    let restored = false;
    if (stored && usable(stored)) {
      try { e.api.fromJSON(stored); restored = true; } catch { /* fall back to the starter below */ }
    }
    if (!restored) applyStarter(e.api, ws);
    last.current = JSON.stringify(e.api.toJSON());          // opening a workspace saves nothing
    if (saved.error) setMsg({ text: `Saved layout not loaded (${errText(saved.error)}); starter layout shown`, tone: "warn" });
    else if (stored && !restored) setMsg({ text: "A saved panel no longer exists, so the starter layout is shown", tone: "warn" });
    else setMsg(restored && saved.data?.data.saved_at ? { text: `Layout restored (saved ${stamp(saved.data.data.saved_at)})` } : null);
    onApi({ ws, api: e.api });
    setReady(true);
  }, [saved.data, saved.error, ws, onApi, setMsg]);

  useEffect(() => {
    const a = apiRef.current;
    if (!a || !ready) return;
    onApi({ ws, api: a });
    let t: ReturnType<typeof setTimeout> | undefined;
    const d = a.onDidLayoutChange(() => { clearTimeout(t); t = setTimeout(() => { t = undefined; void save(a.toJSON()); }, 800); });
    return () => {
      d.dispose();
      if (t) { clearTimeout(t); void save(a.toJSON()); }    // a change made just before switching workspace is kept
      onApi((cur) => (cur?.api === a ? null : cur));
    };
  }, [ready, ws, save, onApi]);

  // shown when every panel of the workspace was closed
  const Watermark = useMemo(() => {
    const W = ({ containerApi }: IWatermarkPanelProps) => (
      <TEmpty title="No panels are open in this workspace">
        Open one from Add panel, or{" "}
        <button type="button" className="t-iconbtn outline" style={{ display: "inline-flex", marginTop: 8 }}
          onClick={() => applyStarter(containerApi, ws)}>put back the starter panels</button>
      </TEmpty>
    );
    return W;
  }, [ws]);

  if (saved.isLoading) return <TLoading what="Loading your layout" />;
  return (
    <DockviewReact components={COMPONENTS} onReady={onReady} theme={theme === "light" ? LIGHT : DARK}
      rightHeaderActionsComponent={HeadActions} watermarkComponent={Watermark} />
  );
}

// ------------------------------------------------------------------------------------------------ toolbar search
interface Hit { kind: "REPORT_SNAPSHOT" | "STAGING_DESCRIPTIVE"; id: string; ticker: string; name: string; note: string }

function isTyping(t: EventTarget | null): boolean {
  const el = t as HTMLElement | null;
  return !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
}

function Search() {
  const { staging, report } = useTerm();
  const secs = useReportSecurities();
  const staged = useStagedList();
  const select = useSelect();
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [i, setI] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !isTyping(e.target))) {
        e.preventDefault();
        input.current?.focus();
      }
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);

  const t = text.trim();
  const a: Hit[] = t ? (secs.data?.data.securities ?? []).filter((c) => matches(t, [c.ticker, c.name_en, c.name_ar, c.security_id]))
    .slice(0, 8).map((c) => ({ kind: "REPORT_SNAPSHOT", id: c.security_id, ticker: c.ticker, name: c.name_en ?? c.display_name,
      note: c.name_ar ?? "" })) : [];
  const b: Hit[] = t && staging ? (staged.data?.data ?? []).filter((s) => matches(t, [s.symbol, s.isin, s.series_id, s.name_en, s.name_ar]))
    .slice(0, 8).map((s) => ({ kind: "STAGING_DESCRIPTIVE", id: s.series_id, ticker: s.symbol,
      name: s.name_en ?? s.name_ar ?? s.isin ?? "Name not available",
      note: `${s.currency ?? "currency unknown"} · historical closes ${day(s.first_session)} – ${day(s.last_session)}` })) : [];
  const hits = [...a, ...b];
  const pick = (h: Hit) => { select(h.kind, h.id); setOpen(false); setText(""); input.current?.blur(); };
  const opt = (h: Hit, k: number) => (
    <div key={`${h.kind}:${h.id}`} id={`t-hit-${k}`} role="option" aria-selected={k === i} onMouseDown={(e) => { e.preventDefault(); pick(h); }}
      onMouseEnter={() => setI(k)}>
      <strong>{h.ticker}</strong>
      <span className="nm" dir="auto">{h.name}{h.note ? ` · ${h.note}` : ""}</span>
      {h.kind === "STAGING_DESCRIPTIVE" ? <Chip kind="stage">Staged</Chip> : <Chip kind="snap">Report</Chip>}
    </div>
  );
  return (
    <div className="t-search">
      <TIcon name="search" size={14} />
      <input ref={input} value={text} type="search" role="combobox" aria-expanded={open && !!t} aria-controls="t-hits"
        aria-activedescendant={open && hits.length ? `t-hit-${i}` : undefined} aria-autocomplete="list"
        aria-label="Search securities by ticker, name or ISIN" placeholder="Search ticker, name, ISIN, الاسم" dir="auto"
        onChange={(e) => { setText(e.target.value); setOpen(true); setI(0); }} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(x + 1, hits.length - 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(x - 1, 0)); }
          else if (e.key === "Enter" && hits[i]) { e.preventDefault(); pick(hits[i]); }
          else if (e.key === "Escape") { setOpen(false); input.current?.blur(); }
        }} />
      <kbd aria-hidden="true">/</kbd>
      {open && t ? (
        <div className="t-results" id="t-hits" role="listbox" aria-label="Search results">
          {a.length ? <div className="grp" role="presentation">In the report{report ? ` of ${day(report.as_of_session)}` : ""}</div> : null}
          {a.map((h, k) => opt(h, k))}
          {b.length ? <div className="grp" role="presentation">Research-only staged histories</div> : null}
          {b.map((h, k) => opt(h, a.length + k))}
          {!hits.length ? <div className="grp" role="presentation">No match{staging ? "" : " in this report"}</div> : null}
        </div>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ add-panel menu
function AddPanel({ dock, ws, onOpen }: { dock: DockviewApi | null; ws: WorkspaceId; onOpen: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", off);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", off); document.removeEventListener("keydown", esc); };
  }, [open]);
  const ids = Object.keys(PANELS).sort((x, y) => Number(PANELS[y]!.ws === ws) - Number(PANELS[x]!.ws === ws));
  return (
    <div ref={box} style={{ position: "relative", alignSelf: "center" }}>
      <button type="button" className="t-iconbtn outline" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <TIcon name="plus" size={14} />Add panel
      </button>
      {open ? (
        <div className="t-menu" role="menu" style={{ right: 0, top: 30 }}>
          {ids.map((id) => {
            const d = PANELS[id]!;
            const isOpen = !!dock?.getPanel(id);
            return (
              <button key={id} type="button" role="menuitem" title={d.hint} onClick={() => { onOpen(id); setOpen(false); }}>
                <span>{d.title}</span>
                <span style={{ color: "var(--t-text-3)", fontSize: 11 }}>{isOpen ? "open: show" : WS_LABEL[d.ws]}</span>
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the terminal
export function Terminal(props: TerminalProps) {
  const { url, go, mode, reports, report, theme, setTheme, homeName, reportsReady, reportNote, onPickReport } = props;
  const ws: WorkspaceId = url.ws ?? "market";
  const narrow = useMedia("(max-width: 899px)");
  const [assist, setAssist] = useState(false);
  const [readyDock, setReadyDock] = useState<ReadyDock>(null);
  const dock = readyDock?.ws === ws ? readyDock.api : null;
  const [msg, setMsg] = useState<Msg>(null);
  const [single, setSingle] = useState<Partial<Record<WorkspaceId, string>>>({});
  const staging = mode === "real";

  const openPanel = useCallback((id: string) => {
    if (!PANELS[id]) return;
    if (narrow) setSingle((s) => ({ ...s, [ws]: id }));
    else if (dock) openIn(dock, id);
  }, [narrow, dock, ws]);

  useEffect(() => {
    if (!url.panel || !PANELS[url.panel]) return;
    if (narrow) setSingle((s) => ({ ...s, [ws]: url.panel! }));
    else if (dock) openIn(dock, url.panel);
  }, [dock, narrow, ws, url.panel]);

  const value: TermValue = useMemo(() => ({ mode, theme, url, go, report, rid: report?.report_id, staging, reportsReady, openPanel }),
    [mode, theme, url, go, report, staging, reportsReady, openPanel]);

  const reset = () => {
    if (!dock) return;
    const prev = dock.toJSON();
    applyStarter(dock, ws);
    setMsg({ text: "Starter layout restored", undo: () => { dock.fromJSON(prev); setMsg({ text: "Previous layout put back" }); } });
  };

  const pickList = [...starterPanels(ws), ...Object.keys(PANELS).filter((id) => !starterPanels(ws).includes(id))];
  const urlPanel = url.panel && PANELS[url.panel] ? url.panel : undefined;
  const singleId = single[ws] && PANELS[single[ws]!] ? single[ws]! : urlPanel ?? pickList[0]!;
  const Single = PANELS[singleId]!.comp;
  const wsHref = (w: WorkspaceId) => toSearch({ ...url, ws: w, panel: undefined });

  return (
    <TermCtx.Provider value={value}>
      <div className="term" data-ws={ws}>
        <a className="skip" href="#t-dock">Skip to panels</a>
        <nav className="t-rail" aria-label="Workspaces">
          <div className="logo" aria-hidden="true">EGX</div>
          {WORKSPACES.map((w) => (
            <a key={w} href={wsHref(w)} aria-current={w === ws ? "page" : undefined} aria-label={WS_LABEL[w]} title={WS_LABEL[w]}
              onClick={(e) => { e.preventDefault(); go({ ws: w, panel: undefined }, true); }}>
              <Icon name={WS_ICON[w]} size={18} />
            </a>
          ))}
          <span className="grow" />
          <button type="button" className="wide-only" aria-pressed={assist} aria-label="Assistant and library" title="Assistant and library"
            onClick={() => setAssist((x) => !x)}><TIcon name="book" size={18} /></button>
          <a className="wide-only" href={toSearch({ ...url, ui: "simple" })} title="Simple view (plain pages)" aria-label="Simple view"
            onClick={(e) => { e.preventDefault(); go({ ui: "simple" }, true); }}><Icon name="doc" size={18} /></a>
        </nav>

        <header className="t-toolbar">
          <span className="t-brand"><span className="long">EGX Quant Lab</span><span className="short" aria-hidden="true">EGX</span>
            <small className="wide-only">terminal</small></span>
          <Search />
          <span className="t-spacer" />
          {reports.length ? (
            <select className="t-select wide-only" aria-label="Daily report" value={report?.report_id ?? ""}
              onChange={(e) => (onPickReport ? onPickReport(e.target.value) : go({ report: e.target.value }, true))}>
              {reports.map((r) => (
                <option key={r.report_id} value={r.report_id}>
                  Report {day(r.as_of_session)} · {r.profile_label ?? r.profile_id ?? "profile"}{r.is_latest ? " (latest)" : ""}
                </option>
              ))}
            </select>
          ) : null}
          {report && !report.is_latest ? <Chip kind="warn" title="Its suggestions may be out of date">Older report</Chip> : null}
          <Chip kind={mode} title={mode === "demo" ? "Fictional companies and assumed rules: nothing here is evidence or advice"
            : "Suggestions only: you place every order yourself; this program never trades"}>
            {mode === "demo" ? "DEMO" : "REAL"}<span className="wide-only">{mode === "demo" ? " · fictional" : " · suggestions only"}</span>
          </Chip>
          <button type="button" className="t-iconbtn" aria-pressed={assist} onClick={() => setAssist((x) => !x)}>
            <TIcon name="chat" size={15} /><span className="wide-only">Assistant</span>
          </button>
          <button type="button" className="t-iconbtn" aria-label={theme === "dark" ? "Use the light theme" : "Use the dark theme"}
            title={theme === "dark" ? "Light theme" : "Dark theme"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
            <TIcon name={theme === "dark" ? "sun" : "moon"} size={15} />
          </button>
          <a className="t-iconbtn outline wide-only" href={toSearch({ ...url, ui: "simple" })}
            onClick={(e) => { e.preventDefault(); go({ ui: "simple" }, true); }}>Simple view</a>
        </header>

        <div className="t-tabs">
          <div role="tablist" aria-label="Workspace">
            {WORKSPACES.map((w) => (
              <button key={w} type="button" role="tab" id={`t-tab-${w}`} aria-selected={w === ws} aria-controls="t-dock"
                tabIndex={w === ws ? 0 : -1} onClick={() => go({ ws: w, panel: undefined }, true)}
                onKeyDown={(e) => {
                  const k = WORKSPACES.indexOf(ws);
                  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                    const n = WORKSPACES[(k + (e.key === "ArrowRight" ? 1 : WORKSPACES.length - 1)) % WORKSPACES.length]!;
                    go({ ws: n, panel: undefined }, true);
                    document.getElementById(`t-tab-${n}`)?.focus();
                  }
                }}>
                {WS_LABEL[w]}
              </button>
            ))}
          </div>
          {reportNote ? (
            <span role="status" title={reportNote} style={{ color: "var(--t-warn)", fontSize: 11, alignSelf: "center", minWidth: 0,
              overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", marginLeft: 8 }}>{reportNote}</span>
          ) : null}
          <span className="t-spacer" />
          {msg ? (
            <span className="t-saved wide-only" role="status" style={msg.tone === "warn" ? { color: "var(--t-warn)" } : undefined}>
              {msg.text}
              {msg.undo ? <button type="button" className="t-iconbtn" style={{ height: 20, marginLeft: 4 }} onClick={msg.undo}>Undo</button> : null}
            </span>
          ) : null}
          {!narrow ? (
            <>
              <AddPanel dock={dock} ws={ws} onOpen={openPanel} />
              <button type="button" className="t-iconbtn wide-only" onClick={reset} title="Put back this workspace's starter layout (can be undone)">
                <TIcon name="reset" size={14} />Reset layout
              </button>
            </>
          ) : null}
        </div>

        {narrow ? (
          <div className="t-panelpick">
            <label htmlFor="t-pick" className="sr-only">Panel</label>
            <select id="t-pick" value={singleId} onChange={(e) => setSingle((s) => ({ ...s, [ws]: e.target.value }))}>
              <optgroup label={WS_LABEL[ws]}>
                {starterPanels(ws).map((id) => <option key={id} value={id}>{PANELS[id]!.title}</option>)}
              </optgroup>
              <optgroup label="Other panels">
                {pickList.filter((id) => !starterPanels(ws).includes(id)).map((id) => <option key={id} value={id}>{PANELS[id]!.title}</option>)}
              </optgroup>
            </select>
          </div>
        ) : null}

        <main id="t-dock" className="t-dock" tabIndex={-1} aria-label={`${WS_LABEL[ws]} panels`}>
          {narrow ? (
            <div className="t-single"><Single /></div>
          ) : (
            <Dock key={ws} ws={ws} onApi={setReadyDock} setMsg={setMsg} />
          )}
        </main>

        {assist ? <Assistant onClose={() => setAssist(false)} /> : null}

        <StatusBar homeName={homeName} />
      </div>
    </TermCtx.Provider>
  );
}

function StatusBar({ homeName }: { homeName?: string }): ReactNode {
  const { mode, report } = useTerm();
  const s = useSelectionState();
  return (
    <footer className="t-status">
      <span><Dot tone="good" />Local service</span>
      <span>{mode === "demo" ? "Demo" : "Real"} home {homeName ?? ""}</span>
      {report ? <span>Report {day(report.as_of_session)} · issued {stamp(report.issued_at)}</span> : <span>No report</span>}
      {s.status === "resolved"
        ? <span>Linked 1: {s.sel.ticker} ({s.sel.kind === "STAGING_DESCRIPTIVE" ? "research-only staged history" : "report snapshot"})</span>
        : s.status === "none" ? null
          // an explicit selection that is not a security (yet) is shown as such, never as another security
          : <span className={s.status === "loading" ? undefined : "w"}>{describeUnresolved(s).bar}</span>}
      <span className="t-spacer" />
      <span>No market, collector or model calls from this screen</span>
      <span>Suggestions only: you place every order</span>
    </footer>
  );
}
