// The Perspective viewer (WASM) for the lakehouse panels. This module is only ever imported lazily, so the Perspective
// code and its three WASM files stay out of the main bundle. Data arrives as an Arrow stream from the local API.
import perspective, { type Client, type Table } from "@finos/perspective";
import perspective_viewer, { type HTMLPerspectiveViewerElement } from "@finos/perspective-viewer";
import "@finos/perspective-viewer-d3fc";
import "@finos/perspective-viewer-datagrid";
import "@finos/perspective-viewer/dist/css/themes.css";
import SERVER_WASM from "@finos/perspective/dist/wasm/perspective-server.wasm?url";
import JS_WASM from "@finos/perspective/dist/wasm/perspective-js.wasm?url";
import VIEWER_WASM from "@finos/perspective-viewer/dist/wasm/perspective-viewer.wasm?url";
import { useEffect, useRef, useState } from "react";
import { useT } from "../../i18n";
import { TError } from "../kit";

export interface GridProps {
  data: ArrayBuffer;
  /** A Perspective ViewerConfigUpdate: plugin, group_by, columns, filter, sort, expressions, ... */
  config: Record<string, unknown>;
  label: string;
  /** Column name to Perspective type ("string", "float", "date", ...), once the data is loaded. */
  onSchema?: (types: Record<string, string>) => void;
}

let booted: Promise<Client> | null = null;
function boot(): Promise<Client> {
  booted ??= (async () => {
    await Promise.all([
      perspective.init_server(fetch(SERVER_WASM)),
      perspective.init_client(fetch(JS_WASM)),
      perspective_viewer.init_client(fetch(VIEWER_WASM)),
    ]);
    return perspective.worker();
  })();
  booted.catch(() => { booted = null; });   // a failed start may be retried by reopening the panel
  return booted;
}

const isLight = () => document.documentElement.dataset.theme === "light"
  || (!document.documentElement.dataset.theme && window.matchMedia?.("(prefers-color-scheme: light)").matches);

export default function PerspectiveGrid({ data, config, label, onSchema }: GridProps) {
  const t = useT();
  const host = useRef<HTMLDivElement>(null);
  const viewer = useRef<HTMLPerspectiveViewerElement | null>(null);
  const op = useRef<Promise<unknown>>(Promise.resolve());
  const hasTable = useRef(false);
  const lastCfg = useRef<string>("");
  const [error, setError] = useState<unknown>(null);
  const cfg = useRef(config);
  cfg.current = config;

  useEffect(() => {
    let dead = false;
    let v: HTMLPerspectiveViewerElement | undefined;
    let table: Table | undefined;
    setError(null);
    hasTable.current = false;
    lastCfg.current = "";

    op.current = op.current.finally(async () => {
      try {
        const worker = await boot();
        if (dead || !host.current) return;
        v = document.createElement("perspective-viewer") as HTMLPerspectiveViewerElement;
        v.setAttribute("theme", isLight() ? "Pro Light" : "Pro Dark");
        v.style.cssText = "width:100%;height:100%;min-height:260px";
        host.current.append(v);
        viewer.current = v;
        table = await worker.table(data.slice(0));   // a copy: Perspective may take ownership of the buffer
        if (dead) return;
        await v.load(table);
        if (dead) return;
        hasTable.current = true;
        const cfgJson = JSON.stringify(cfg.current);
        lastCfg.current = cfgJson;
        await v.restore(cfg.current as never);
        if (!dead) onSchema?.(await table.schema() as Record<string, string>);
      } catch (e) { if (!dead) setError(e); }
    });

    return () => {
      dead = true;
      viewer.current = null;
      hasTable.current = false;
      lastCfg.current = "";
      op.current = op.current.finally(async () => {
        try { if (v && typeof v.delete === "function") await v.delete(); } catch { /* ignore */ }
        v?.remove();
        try { if (table && typeof table.delete === "function") await table.delete(); } catch { /* ignore */ }
      });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  useEffect(() => {
    const nextJson = JSON.stringify(config);
    if (nextJson === lastCfg.current) return;
    op.current = op.current.then(async () => {
      if (!hasTable.current || !viewer.current || typeof viewer.current.restore !== "function") return;
      lastCfg.current = nextJson;
      await viewer.current.restore(config as never);
    }).catch(() => undefined);
  }, [config]);

  if (error) return <TError error={new Error(`${t("The grid could not start")}: ${error instanceof Error ? error.message : String(error)}`)} />;
  return <div ref={host} className="lake-grid" dir="ltr" lang="en" role="region" aria-label={label} />;
}
