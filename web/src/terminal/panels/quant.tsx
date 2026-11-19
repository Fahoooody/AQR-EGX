// The quant workbench: RESEARCH_ONLY experiments on synthetic, demo or eligible staged data. Every engine, parameter,
// bound, limitation and capability status comes from the server's engine specs; the form is generated from them and
// sends only the documented body keys. A run is recorded as a reproducible experiment in its own register; the panel
// reads saved experiments back (summary, dated curves, tables, JSON, exports) and compares them side by side.
// Nothing here places an order, makes a recommendation, approves anything or feeds a report.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useState, type FormEvent, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import type { z } from "zod";
import { api, ApiError } from "../../api";
import { stamp } from "../../lib";
import type * as S from "../../schemas";
import { Icon, Note } from "../../ui";
import { Chip, type ChipKind, type Col, Dot, DTable, MetaChip, Pane, TEmpty, TError, TLoading } from "../kit";
import { ResearchLab } from "./quantStudy";

type Engines = z.infer<typeof S.QuantEngines>;
type Engine = z.infer<typeof S.QuantEngine>;
type Param = z.infer<typeof S.QuantParam>;
type Row = z.infer<typeof S.QuantExperimentRow>;
type Detail = z.infer<typeof S.QuantExperimentDetail>;
type Content = z.infer<typeof S.QuantContent>;
type Compared = z.infer<typeof S.QuantCompare>;
export type Outcome = { ok: boolean; message: string; effect: string; status?: string | null } | null;
export type Raw = string | boolean;

const TOKEN = "RESEARCH_ONLY";
const NA = "n/a";
const TABLE_ROWS = 200;
export const QUANT_NOTE = "RESEARCH_ONLY. Results on synthetic, demo or staged data say nothing about EGX securities; investment "
  + "validation: NOT VALIDATED. This panel offers no orders, recommendations or approvals.";

export const PANEL_LABEL: Record<string, string> = {
  synthetic: "Synthetic (generated, with a seed)", demo: "DEMO data of this home", staged: "Staged research-only closes",
  none: "None (hypothetical inputs only)",
};
export const SYNTH_FIELDS: { name: string; label: string; initial: string; required?: boolean }[] = [
  { name: "seed", label: "Panel seed", initial: "1", required: true },
  { name: "n_assets", label: "Assets", initial: "8", required: true },
  { name: "n_sessions", label: "Sessions", initial: "500", required: true },
  { name: "drift_ann", label: "drift_ann", initial: "" }, { name: "vol_ann", label: "vol_ann", initial: "" },
  { name: "corr", label: "corr", initial: "" }, { name: "momentum", label: "momentum", initial: "" },
  { name: "pairs", label: "pairs", initial: "" }, { name: "pair_half_life", label: "pair_half_life", initial: "" },
  { name: "jump_prob", label: "jump_prob", initial: "" }, { name: "missing_prob", label: "missing_prob", initial: "" },
  { name: "mask_prob", label: "mask_prob", initial: "" },
];
export const HYPOTHETICAL_COSTS = new Set(["borrow_bps_annual", "short_rebate_bps_annual"]);

const DATE = /^\d{4}-\d{2}-\d{2}/;
const COLORS = ["var(--accent)", "var(--t-info)", "var(--good)", "var(--warn)", "var(--t-stage)", "var(--bad)", "var(--text-2)", "var(--down)"];

// ------------------------------------------------------------------------------------------------ formatting
export function fmt(v: unknown): string {
  if (v === null || v === undefined || v === "") return NA;
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return NA;
    return Number.isInteger(v) ? v.toLocaleString("en-US") : v.toLocaleString("en-US", { maximumSignificantDigits: 6 });
  }
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function statusKind(s: string): ChipKind {
  return s === "SUCCEEDED" ? "snap" : s === "FAILED" ? "bad" : "warn";
}

export function originKind(o: string): ChipKind {
  return o === "DEMO" ? "demo" : o === "STAGED_RESEARCH" ? "stage" : o === "HYPOTHETICAL_INPUTS" ? "warn" : "plain";
}

export function StatusChip({ status }: { status: string }) {
  const tone = status === "SUCCEEDED" ? "good" : status === "FAILED" ? "bad" : "warn";
  return <Chip kind={statusKind(status)}><Dot tone={tone} />{status}</Chip>;
}

function SubHead({ children }: { children: ReactNode }) {
  return <p style={{ margin: "8px 0 2px", fontWeight: 600, color: "var(--t-text-2)" }}>{children}</p>;
}

export function Result({ r }: { r: Outcome }) {
  if (!r) return null;
  return (
    <div className={`note ${r.ok ? "good" : "bad"}`} role={r.ok ? "status" : "alert"} style={{ marginTop: 6 }}>
      <Icon name={r.ok ? "check" : "block"} size={14} />
      <div>
        <div>{r.message}</div>
        {r.status ? <div>Status: {r.status}</div> : null}
        {r.effect ? <div className="dim">{r.effect}</div> : null}
      </div>
    </div>
  );
}

export function failure(e: unknown): Outcome {
  return { ok: false, effect: "", message: e instanceof ApiError || e instanceof Error ? e.message : String(e) };
}

// ------------------------------------------------------------------------------------------------ the form
export function initial(p: Param): Raw {
  if (p.kind === "bool") return p.default === true;
  if (Array.isArray(p.default)) return p.default.join(", ");
  return p.default === null || p.default === undefined ? "" : String(p.default);
}

function range(p: Param): string {
  if (p.min != null && p.max != null) return ` (${fmt(p.min)} to ${fmt(p.max)})`;
  if (p.min != null) return ` (${fmt(p.min)} or more)`;
  if (p.max != null) return ` (up to ${fmt(p.max)})`;
  return "";
}

function inRange(p: Param, n: number): boolean {
  return (p.min == null || n >= p.min) && (p.max == null || n <= p.max);
}

/** One parameter from its form text, checked against the spec's kind and bounds (the server checks again). */
function parseParam(p: Param, raw: Raw): { value: unknown } | { error: string } {
  const bad = (m: string) => ({ error: `${p.name}: ${m}` });
  if (p.kind === "bool") return { value: raw === true };
  const t = typeof raw === "string" ? raw : "";
  switch (p.kind) {
    case "choice": {
      const hit = p.choices.find((c) => String(c) === t);
      return hit === undefined ? bad("choose one of the listed values.") : { value: hit };
    }
    case "int": case "float": {
      const n = Number(t);
      if (t.trim() === "" || !Number.isFinite(n) || (p.kind === "int" && !Number.isInteger(n))) {
        return bad(p.kind === "int" ? "enter a whole number." : "enter a number.");
      }
      return inRange(p, n) ? { value: n } : bad(`enter a value${range(p).trim() || " in range"}.`);
    }
    case "list_float": {
      const items = t.split(/[,\s]+/).filter(Boolean).map(Number);
      if (items.some((n) => !Number.isFinite(n))) return bad("enter numbers separated by commas.");
      return items.every((n) => inRange(p, n)) ? { value: items } : bad(`every value must be within${range(p)}.`);
    }
    case "list_str": return { value: t.split(",").map((x) => x.trim()).filter(Boolean) };
    default: return { value: t };
  }
}

export function optionalNumber(name: string, raw: string): { value: number | undefined } | { error: string } {
  if (raw.trim() === "") return { value: undefined };
  const n = Number(raw);
  return Number.isFinite(n) ? { value: n } : { error: `${name}: enter a number or leave it empty.` };
}

/** Every parameter from its form text, checked against the spec's kind and bounds (the server checks again). */
export function parseParams(params: Param[], vals: Record<string, Raw>):
  { value: Record<string, unknown> } | { error: string } {
  const out: Record<string, unknown> = {};
  for (const p of params) {
    const r = parseParam(p, vals[p.name] ?? initial(p));
    if ("error" in r) return r;
    out[p.name] = r.value;
  }
  return { value: out };
}

/** The panel spec from the form text: the synthetic fields, the staged ISIN list, or nothing for demo/none. */
export function buildPanel(kind: string, synth: Record<string, string>, isins: string):
  { panel: Record<string, unknown> } | { error: string } {
  const panel: Record<string, unknown> = { kind };
  if (kind === "synthetic") {
    for (const f of SYNTH_FIELDS) {
      const r = optionalNumber(f.label, synth[f.name] ?? "");
      if ("error" in r) return r;
      if (r.value === undefined) {
        if (f.required) return { error: `${f.label} is required.` };
        continue;
      }
      panel[f.name] = r.value;
    }
  } else if (kind === "staged") {
    const list = isins.split(/[\s,]+/).filter(Boolean);
    if (!list.length) return { error: "Enter at least one ISIN." };
    panel.isins = list;
  }
  return { panel };
}

/** One engine's generated parameter form. Used by the single-method form and by each member of a study, so the two can
 *  never drift apart: the fields, the bounds and the help text all come from the engine's own spec. */
export function ParamGrid({ params, vals, onChange }: {
  params: Param[]; vals: Record<string, Raw>; onChange: (name: string, v: Raw) => void;
}) {
  if (!params.length) return <p className="dim small">This engine has no adjustable parameters.</p>;
  return (
    <div className="grid3">
      {params.map((p) => {
        const v = vals[p.name] ?? initial(p);
        if (p.kind === "bool") {
          return (
            <div key={p.name}>
              <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                <input type="checkbox" checked={v === true} onChange={(e) => onChange(p.name, e.target.checked)} />{p.name}
              </label>
              <span className="dim small">{p.help}</span>
            </div>
          );
        }
        return (
          <div key={p.name}>
            <label className="field">{p.name}{range(p)}
              {p.kind === "choice" ? (
                <select value={String(v)} onChange={(e) => onChange(p.name, e.target.value)}>
                  {p.choices.map((c) => <option key={String(c)} value={String(c)}>{String(c)}</option>)}
                </select>
              ) : p.kind === "int" || p.kind === "float" ? (
                <input type="number" step={p.kind === "int" ? 1 : "any"} {...(p.min != null ? { min: p.min } : {})}
                  {...(p.max != null ? { max: p.max } : {})} value={String(v)} onChange={(e) => onChange(p.name, e.target.value)} />
              ) : (
                <input type="text" value={String(v)} onChange={(e) => onChange(p.name, e.target.value)} />
              )}
            </label>
            <span className="dim small">{p.help}{p.kind.startsWith("list_") ? " (comma-separated)" : ""}</span>
          </div>
        );
      })}
    </div>
  );
}

function EngineForm({ engine, cost_fields, onRan }: { engine: Engine; cost_fields: Engines["cost_fields"]; onRan: (id: string) => void }) {
  const qc = useQueryClient();
  const kinds = engine.available_panels;
  const [vals, setVals] = useState<Record<string, Raw>>(() => Object.fromEntries(engine.params.map((p) => [p.name, initial(p)])));
  const [kind, setKind] = useState(kinds[0] ?? "none");
  const [synth, setSynth] = useState<Record<string, string>>(() => Object.fromEntries(SYNTH_FIELDS.map((f) => [f.name, f.initial])));
  const [isins, setIsins] = useState("");
  const [seed, setSeed] = useState("1");
  const [costs, setCosts] = useState<Record<string, string>>(() =>
    Object.fromEntries(cost_fields.filter((c) => c.name !== "fee_profile").map((c) => [c.name, c.default == null ? "" : String(c.default)])));
  const execQ = useQuery({
    queryKey: ["execution-profiles"],
    queryFn: () => api.executionProfiles(),
    enabled: engine.uses_costs,
    retry: false,
  });
  const [execProfileId, setExecProfileId] = useState<string>("");
  const execProfiles = execQ.data?.data.profiles ?? [];
  const selectedExec = execProfiles.find((p) => p.profile_id === execProfileId) ?? null;
  const execCostBaseline = (name: string): number | null => {
    if (!selectedExec) return null;
    if (name === "spread_bps") return Number(selectedExec.half_spread_bps);
    if (name === "slippage_bps") return Number(selectedExec.slippage_bps);
    if (name === "impact_bps_at_full_volume") return Number(selectedExec.impact_bps_at_full_volume);
    if (name === "short_rebate_bps_annual" || name === "cash_rate_annual") return 0;
    return null;
  };
  const editedExecFields = selectedExec
    ? Object.entries(costs)
        .filter(([k, raw]) => {
          const t = raw.trim();
          const base = execCostBaseline(k);
          if (base === null) return t !== "";
          if (t === "") return false;
          const n = Number(t);
          return Number.isFinite(n) && n !== base;
        })
        .map(([k]) => k)
    : [];
  const applyExecProfile = (pid: string) => {
    setExecProfileId(pid);
    const chosen = execProfiles.find((p) => p.profile_id === pid);
    if (!chosen) return;
    setCosts((prev) => ({
      ...prev,
      ...(Object.prototype.hasOwnProperty.call(prev, "spread_bps") ? { spread_bps: chosen.half_spread_bps } : {}),
      ...(Object.prototype.hasOwnProperty.call(prev, "slippage_bps") ? { slippage_bps: chosen.slippage_bps } : {}),
      ...(Object.prototype.hasOwnProperty.call(prev, "impact_bps_at_full_volume")
        ? { impact_bps_at_full_volume: chosen.impact_bps_at_full_volume }
        : {}),
    }));
  };
  const [problem, setProblem] = useState<string | null>(null);
  const [body, setBody] = useState<S.QuantRunBody | null>(null);
  const [result, setResult] = useState<Outcome>(null);
  const m = useMutation({
    mutationFn: (b: S.QuantRunBody) => api.quantRun(b),
    onSuccess: (r) => {
      setResult(r.data);
      void qc.invalidateQueries({ queryKey: ["quant-experiments"] });
      if (r.data.experiment_id) onRan(r.data.experiment_id);
    },
    onError: (e) => setResult(failure(e)),
    onSettled: () => setBody(null),
  });

  const build = (ev: FormEvent) => {
    ev.preventDefault();
    if (m.isPending) return;
    setBody(null);
    setResult(null);
    const rp = parseParams(engine.params, vals);
    if ("error" in rp) return setProblem(rp.error);
    const rpanel = buildPanel(kind, synth, isins);
    if ("error" in rpanel) return setProblem(rpanel.error);
    const rs = optionalNumber("Run seed", seed);
    if ("error" in rs) return setProblem(rs.error);
    let costBody: Record<string, number | string> | null = null;
    if (engine.uses_costs) {
      costBody = {};
      if (execProfileId) costBody.execution_profile = execProfileId;
      for (const [k, raw] of Object.entries(costs)) {
        const r = optionalNumber(k, raw);
        if ("error" in r) return setProblem(r.error);
        if (r.value !== undefined) {
          const base = execCostBaseline(k);
          if (selectedExec && base !== null && r.value === base) continue;
          costBody[k] = r.value;
        }
      }
    }
    setProblem(null);
    setBody({ engine: engine.name, panel: rpanel.panel, params: rp.value, seed: rs.value ?? null, costs: costBody, confirm: TOKEN });
  };

  const set = (name: string, v: Raw) => setVals({ ...vals, [name]: v });
  return (
    <form className="stack" style={{ gap: 8 }} onSubmit={build} noValidate aria-label="Run an experiment">
      <ParamGrid params={engine.params} vals={vals} onChange={set} />

      <SubHead>Data source</SubHead>
      {kinds.length ? (
        <label className="field">Data source
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            {kinds.map((k) => <option key={k} value={k}>{PANEL_LABEL[k] ?? k}</option>)}
          </select></label>
      ) : <p className="dim">No data source this engine accepts is available here.</p>}
      {kind === "synthetic" ? (
        <>
          <div className="grid3">
            {SYNTH_FIELDS.filter((f) => f.required).map((f) => (
              <label className="field" key={f.name}>{f.label}
                <input type="number" step="any" value={synth[f.name] ?? ""} onChange={(e) => setSynth({ ...synth, [f.name]: e.target.value })} /></label>
            ))}
          </div>
          <details>
            <summary>More synthetic settings (empty: the server's default)</summary>
            <div className="inner grid3">
              {SYNTH_FIELDS.filter((f) => !f.required).map((f) => (
                <label className="field" key={f.name}>{f.label}
                  <input type="number" step="any" value={synth[f.name] ?? ""} onChange={(e) => setSynth({ ...synth, [f.name]: e.target.value })} /></label>
              ))}
            </div>
          </details>
        </>
      ) : null}
      {kind === "staged" ? (
        <label className="field">ISINs (separated by commas or spaces)
          <textarea rows={3} value={isins} onChange={(e) => setIsins(e.target.value)} /></label>
      ) : null}
      {kind === "demo" ? <p className="dim small">Uses the DEMO securities of this home (fictional prices).</p> : null}
      {kind === "none" ? <p className="dim small">HYPOTHETICAL INPUTS: your stated parameters, not market quotes.</p> : null}

      {engine.uses_costs ? (
        <>
          <SubHead>Cost assumptions</SubHead>
          <p className="dim small">
            Fee profile: {selectedExec ? selectedExec.fee_profile : "owner-flat-egp2"}, modeled fees.
            Everything below is an assumption you state, not a market term.
          </p>
          {execProfiles.length > 0 ? (
            <div className="stack" style={{ gap: 4 }}>
              <label className="field">Execution scenario preset (T-100)
                <select value={execProfileId} onChange={(e) => applyExecProfile(e.target.value)}>
                  <option value="">Manual cost inputs below (default)</option>
                  {execProfiles.map((p) => (
                    <option key={p.profile_id} value={p.profile_id}>
                      {p.profile_id} [{p.basis} v{p.version}] — {p.half_spread_bps}/{p.slippage_bps}/{p.impact_bps_at_full_volume} bps, T+{p.settlement_days}
                    </option>
                  ))}
                </select>
              </label>
              {selectedExec ? (
                <span className="dim small">
                  Applied by simulator: {selectedExec.fee_profile}, half-spread{" "}
                  {(costs.spread_bps ?? "").trim() || selectedExec.half_spread_bps} bps, slippage{" "}
                  {(costs.slippage_bps ?? "").trim() || selectedExec.slippage_bps} bps, sqrt impact{" "}
                  {(costs.impact_bps_at_full_volume ?? "").trim() || selectedExec.impact_bps_at_full_volume} bps
                  {editedExecFields.length > 0 ? ` (manual override: ${editedExecFields.join(", ")})` : ""}.{" "}
                  Pinned rule metadata only (not enforced by panel simulators): linear impact {selectedExec.linear_impact_bps} bps,
                  reserve {selectedExec.cash_reserve_pct}%, min trade EGP {selectedExec.min_trade_egp},
                  T+{selectedExec.settlement_days} from {selectedExec.effective_from}.
                </span>
              ) : null}
            </div>
          ) : null}
          <div className="grid3">
            {cost_fields.filter((c) => c.name !== "fee_profile").map((c) => (
              <div key={c.name}>
                <label className="field">{c.name} {HYPOTHETICAL_COSTS.has(c.name) ? "(HYPOTHETICAL)" : "(ASSUMPTION)"}
                  <input type="number" min={0} step="any" value={costs[c.name] ?? ""} onChange={(e) => setCosts({ ...costs, [c.name]: e.target.value })} /></label>
                <span className="dim small">{c.help}</span>
              </div>
            ))}
          </div>
        </>
      ) : null}

      <label className="field">Run seed (empty: none)
        <input type="number" step={1} value={seed} onChange={(e) => setSeed(e.target.value)} /></label>

      {problem ? <p role="alert" className="dim">{problem}</p> : null}
      <div><button className="btn primary" type="submit" disabled={m.isPending || !kinds.length}>Run experiment</button></div>
      {body ? (
        <div className="note" role="group" aria-label="Confirm: run experiment">
          <div>
            <div>Run {engine.title} on {PANEL_LABEL[kind] ?? kind}?</div>
            <div className="dim">Records a reproducible experiment in the separate quant register ({TOKEN}). Places no order and feeds no report.
              Nothing is sent until you confirm.</div>
            <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
              <button type="button" className="btn primary" disabled={m.isPending} onClick={() => m.mutate(body)}>
                {m.isPending ? "Running…" : "Confirm run"}</button>
              <button type="button" className="btn" disabled={m.isPending} onClick={() => setBody(null)}>Cancel</button>
            </div>
          </div>
        </div>
      ) : null}
      <Result r={result} />
    </form>
  );
}

function RunBuilder({ data, onRan }: { data: Engines; onRan: (id: string) => void }) {
  const [name, setName] = useState("");
  const engine = data.engines.find((e) => e.name === name) ?? data.engines[0];
  if (!engine) return <TEmpty title="No engine is registered" />;
  return (
    <div className="stack" style={{ gap: 8 }}>
      <label className="field">Engine
        <select value={engine.name} onChange={(e) => setName(e.target.value)}>
          {data.engines.map((e) => <option key={e.name} value={e.name}>{e.title}</option>)}
        </select></label>
      <p className="dim small">{engine.summary}</p>
      <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }} aria-label="Capability status">
        {data.capability_columns.filter((c) => engine.capability[c] !== undefined).map((c) => {
          const v = engine.capability[c] ?? "";
          return <Chip key={c} kind={v.startsWith("YES") ? "snap" : "warn"} title={`${c}: ${v}`}>{c.replace(/_/g, " ")}: {v}</Chip>;
        })}
      </div>
      <details>
        <summary>Limitations ({engine.limitations.length})</summary>
        <div className="inner"><ul className="points">{engine.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul></div>
      </details>
      <EngineForm key={engine.name} engine={engine} cost_fields={data.cost_fields} onRan={onRan} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the chart
interface Series { name: string; values: (number | null)[] }

function axis(v: number): string {
  return v.toLocaleString("en-US", { maximumSignificantDigits: 4 });
}

/** A multi-series line over dated rows, drawn with the theme's variables. Gaps (null) break the line. */
export function MultiLine({ title, dates, series }: { title: string; dates: string[]; series: Series[] }) {
  const W = 640, H = 230, L = 64, R = 12, T = 10, B = 24;
  const xs = dates.map((d) => Date.parse(d.slice(0, 10)));
  const all = series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  if (!all.length || xs.length < 2) return <p className="dim small">Not enough dated values to draw.</p>;
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const lo = Math.min(...all), hi = Math.max(...all);
  const pad = hi === lo ? Math.abs(hi || 1) * 0.05 : 0;
  const y0 = lo - pad, y1 = hi + pad;
  const px = (x: number) => L + ((x - x0) / (x1 - x0 || 1)) * (W - L - R);
  const py = (y: number) => T + (1 - (y - y0) / (y1 - y0 || 1)) * (H - T - B);
  const path = (s: Series) => {
    let d = "";
    let pen = false;
    s.values.forEach((v, i) => {
      if (v === null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${px(xs[i]!).toFixed(1)} ${py(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };
  const label = `${title}: ${series.length} series, ${dates.length} dates from ${dates[0]} to ${dates[dates.length - 1]}.`;
  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ width: "100%", height: "auto", background: "var(--chart-bg)" }}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={L} x2={W - R} y1={T + f * (H - T - B)} y2={T + f * (H - T - B)} stroke="var(--chart-grid)" />
            <text x={L - 6} y={T + f * (H - T - B) + 3} textAnchor="end" fontSize="10" fill="var(--text-3)">{axis(y1 - f * (y1 - y0))}</text>
          </g>
        ))}
        <text x={L} y={H - 6} fontSize="10" fill="var(--text-3)">{dates[0]}</text>
        <text x={W - R} y={H - 6} textAnchor="end" fontSize="10" fill="var(--text-3)">{dates[dates.length - 1]}</text>
        {series.map((s, i) => <path key={s.name} d={path(s)} fill="none" stroke={COLORS[i % COLORS.length]} strokeWidth="1.6" />)}
      </svg>
      <figcaption style={{ display: "flex", gap: 10, flexWrap: "wrap", fontSize: 11.5 }}>
        {series.map((s, i) => (
          <span key={s.name}><i style={{ display: "inline-block", width: 10, height: 3, marginRight: 4, verticalAlign: "middle",
            background: COLORS[i % COLORS.length] }} />{s.name}</span>
        ))}
      </figcaption>
    </figure>
  );
}

/** A table whose first column is dates and that has numeric columns is drawn as a chart (at most 8 series). */
function chartOf(c: Extract<Content, { kind: "table" }>): { dates: string[]; series: Series[] } | null {
  if (c.rows.length < 2 || c.columns.length < 2) return null;
  const dates = c.rows.map((r) => r[0]);
  if (!dates.every((d) => typeof d === "string" && DATE.test(d))) return null;
  const series: Series[] = [];
  c.columns.forEach((name, j) => {
    if (j === 0) return;
    const col = c.rows.map((r) => r[j]);
    const present = col.filter((v) => v !== null && v !== undefined);
    if (present.length && present.every((v) => typeof v === "number" && Number.isFinite(v))) {
      series.push({ name, values: col.map((v) => (typeof v === "number" ? v : null)) });
    }
  });
  return series.length ? { dates: dates as string[], series: series.slice(0, 8) } : null;
}

function TableArtifact({ id, name, c }: { id: string; name: string; c: Extract<Content, { kind: "table" }> }) {
  const chart = chartOf(c);
  const rows = c.rows.slice(0, TABLE_ROWS).map((r, i) => ({ i, r }));
  const cols: Col<{ i: number; r: unknown[] }>[] = c.columns.map((h, j) => ({
    key: String(j), label: h, num: typeof c.rows[0]?.[j] === "number", render: (x) => fmt(x.r[j]),
  }));
  return (
    <>
      {chart ? <MultiLine title={name} dates={chart.dates} series={chart.series} /> : null}
      <DTable cols={cols} rows={rows} rowKey={(x) => String(x.i)} label={`Table ${name}`} maxHeight={260} />
      <p className="foot">{c.rows_total > TABLE_ROWS ? `Showing the first ${TABLE_ROWS} of ${c.rows_total.toLocaleString("en-US")} rows. `
        : `${c.rows_total} rows. `}{c.truncated ? "The service sent only the first 5,000 rows; export the artifact for all of them. " : ""}
        <a href={api.quantExportUrl(id, name)} download>Export {name} (CSV)</a></p>
    </>
  );
}

// ------------------------------------------------------------------------------------------------ experiments
function DetailView({ d }: { d: Detail }) {
  const e = d.experiment;
  const summary = Object.entries(e.summary);
  return (
    <div>
      <p style={{ margin: "4px 0", fontWeight: 700, fontSize: 14 }}>{e.label}</p>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        <StatusChip status={e.status} /><Chip kind={originKind(e.origin)}>{e.origin}</Chip>
        <span className="dim small"><code>{e.experiment_id}</code> · {e.engine} {e.engine_version} · {stamp(e.created_at_utc)}</span>
      </div>
      {e.error ? <Note tone="bad">{e.error}</Note> : null}

      <SubHead>Summary</SubHead>
      {summary.length ? (
        <dl className="kv-t">{summary.map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{fmt(v)}</dd></Fragment>)}</dl>
      ) : <p className="dim small">{e.status === "SUCCEEDED" ? "The engine stored no summary." : "No result: see the reason above."}</p>}

      <SubHead>Capability status</SubHead>
      <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
        {Object.entries(e.capability).map(([k, v]) => <Chip key={k} kind={v.startsWith("YES") ? "snap" : "warn"}>{k.replace(/_/g, " ")}: {v}</Chip>)}
      </div>
      {e.limitations.length ? (
        <>
          <SubHead>Limitations</SubHead>
          <ul className="points">{e.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </>
      ) : null}
      <details>
        <summary>Parameters and costs</summary>
        <pre style={{ maxHeight: 200, overflow: "auto" }}>{JSON.stringify({ seed: e.seed ?? null, params: e.params, costs: e.costs ?? null }, null, 1)}</pre>
      </details>

      {Object.entries(d.contents).map(([name, c]) => (
        <section key={name} aria-label={`Artifact ${name}`}>
          <SubHead>{name}</SubHead>
          {c.kind === "table" ? <TableArtifact id={e.experiment_id} name={name} c={c} /> : (
            <>
              <pre style={{ maxHeight: 240, overflow: "auto" }}>{JSON.stringify(c.value ?? null, null, 1)}</pre>
              <p className="foot"><a href={api.quantExportUrl(e.experiment_id, name)} download>Export {name} (JSON)</a></p>
            </>
          )}
        </section>
      ))}
    </div>
  );
}

export function DetailBox({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["quant-experiment", id], queryFn: () => api.quantExperiment(id) });
  if (q.isLoading) return <TLoading what="Loading the experiment" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  return <DetailView d={q.data.data} />;
}

function CompareView({ c }: { c: Compared }) {
  const keys = Object.keys(c.metrics);
  return (
    <div>
      {!c.same_engine ? <Note tone="warn" icon="warn">These experiments use different engines: their metrics may not measure the same thing.</Note> : null}
      {!c.same_panel ? <Note tone="warn" icon="warn">These experiments ran on different panels (data): the differences may come from the data, not the settings.</Note> : null}
      <DTable label="Compared metrics" rows={keys} rowKey={(k) => k} empty="No scalar metrics to compare."
        cols={[{ key: "m", label: "Metric", render: (k) => k },
          ...c.experiments.map((e): Col<string> => ({ key: e.experiment_id, label: `${e.engine} ${e.experiment_id.slice(0, 11)}`, num: true,
            render: (k) => fmt(c.metrics[k]?.[e.experiment_id]) }))]} />
      <DTable label="Compared experiments" rows={c.experiments} rowKey={(e) => e.experiment_id}
        cols={[{ key: "i", label: "Experiment", render: (e) => <code>{e.experiment_id}</code> },
          { key: "s", label: "Status", render: (e) => <StatusChip status={e.status} /> },
          { key: "o", label: "Origin", render: (e) => <Chip kind={originKind(e.origin)}>{e.origin}</Chip> },
          { key: "l", label: "Label", cls: "wrap", render: (e) => e.label }]} />
    </div>
  );
}

function CompareBox({ ids }: { ids: string[] }) {
  const q = useQuery({ queryKey: ["quant-compare", ids.join(",")], queryFn: () => api.quantCompare(ids) });
  if (q.isLoading) return <TLoading what="Comparing" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  return <CompareView c={q.data.data} />;
}

function ExperimentList({ rows, selected, onSelect, picked, onPick, comparing, onCompare }: {
  rows: Row[]; selected: string | undefined; onSelect: (id: string) => void; picked: string[]; onPick: (id: string) => void;
  comparing: boolean; onCompare: () => void;
}) {
  const cols: Col<Row>[] = [
    { key: "p", label: "Compare", render: (r) => (
      <input type="checkbox" aria-label={`Compare ${r.experiment_id}`} checked={picked.includes(r.experiment_id)}
        onClick={(e) => e.stopPropagation()} onChange={() => onPick(r.experiment_id)} />) },
    { key: "s", label: "Status", render: (r) => <StatusChip status={r.status} /> },
    { key: "o", label: "Origin", render: (r) => <Chip kind={originKind(r.origin)}>{r.origin}</Chip> },
    { key: "e", label: "Engine", render: (r) => r.engine },
    { key: "i", label: "Experiment", render: (r) => <code>{r.experiment_id}</code> },
    { key: "c", label: "Created", render: (r) => stamp(r.created_at_utc) },
  ];
  const ok = picked.length >= 2 && picked.length <= 6;
  return (
    <>
      <DTable cols={cols} rows={rows} rowKey={(r) => r.experiment_id} onRow={(r) => onSelect(r.experiment_id)} selected={selected}
        label="Saved experiments" empty="No experiment has been recorded yet." />
      <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 6 }}>
        <button type="button" className="btn" disabled={!ok} onClick={onCompare}>{comparing ? "Hide comparison" : "Compare selected"}</button>
        <span className="dim small">{picked.length} selected (2 to 6)</span>
      </div>
    </>
  );
}

// ------------------------------------------------------------------------------------------------ panel
const TABS = ["experiment", "lab"] as const;
type Tab = (typeof TABS)[number];
const TAB_LABEL: Record<Tab, string> = { experiment: "Run an experiment", lab: "Research lab (several methods)" };

/** A tab strip inside the panel. Arrow keys move between the tabs, as the workspace strip does; the selected tab is the
 *  only one in the tab order. */
function SubTabs({ tabs, active, onPick, label }: {
  tabs: { id: Tab; label: string }[]; active: Tab; onPick: (t: Tab) => void; label: string;
}) {
  const move = (e: ReactKeyboardEvent, id: Tab) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const i = tabs.findIndex((t) => t.id === id);
    const n = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length]!;
    onPick(n.id);
    document.getElementById(`q-tab-${n.id}`)?.focus();
  };
  return (
    <div role="tablist" aria-label={label}
      style={{ display: "flex", gap: 2, borderBottom: "1px solid var(--border)", marginBottom: 10 }}>
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" id={`q-tab-${t.id}`} aria-selected={active === t.id}
          aria-controls="q-tabpanel" tabIndex={active === t.id ? 0 : -1} onClick={() => onPick(t.id)}
          onKeyDown={(e) => move(e, t.id)}
          style={{
            border: 0, borderBottom: `2px solid ${active === t.id ? "var(--accent)" : "transparent"}`, background: "transparent",
            color: active === t.id ? "var(--accent)" : "var(--text-2)", padding: "6px 12px", cursor: "pointer",
            fontSize: 12.5, fontWeight: 500, whiteSpace: "nowrap",
          }}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function QuantPanel() {
  const eq = useQuery({ queryKey: ["quant-engines"], queryFn: api.quantEngines });
  const xq = useQuery({ queryKey: ["quant-experiments"], queryFn: api.quantExperiments });
  const [selected, setSelected] = useState<string | undefined>(undefined);
  const [picked, setPicked] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);
  const [tab, setTab] = useState<Tab>("experiment");
  if (eq.isLoading || xq.isLoading) return <TLoading what="Loading the quant workbench" />;
  if (eq.error || !eq.data) return <TError error={eq.error} />;
  if (xq.error || !xq.data) return <TError error={xq.error} />;
  const rows = xq.data.data.experiments;
  const pick = (id: string) => {
    setComparing(false);
    setPicked(picked.includes(id) ? picked.filter((x) => x !== id) : picked.length < 6 ? [...picked, id] : picked);
  };
  return (
    <Pane label="Quant workbench" ctx={<><MetaChip meta={eq.data.meta} /><Chip kind="warn">{TOKEN}</Chip><span>{rows.length} experiments</span></>}>
      <Note tone="warn" icon="warn">{QUANT_NOTE}</Note>
      <SubTabs label="Quant workbench view" active={tab} onPick={setTab} tabs={TABS.map((t) => ({ id: t, label: TAB_LABEL[t] }))} />
      <div id="q-tabpanel" role="tabpanel" aria-labelledby={`q-tab-${tab}`}>
        {/* A declared engine whose module failed to import is absent from the registry; say so instead of showing a
            shorter catalogue than the lab claims to have. */}
        {eq.data.data.unavailable.length > 0 && (
          <Note tone="bad" icon="warn">This installation is missing {eq.data.data.unavailable.length} declared
            method{eq.data.data.unavailable.length > 1 ? "s" : ""}: {" "}
            {eq.data.data.unavailable.map((u) => `${u.engine} (${u.error})`).join("; ")}. Running one of them is
            refused; nothing here was silently removed.</Note>
        )}
        {tab === "lab" ? <ResearchLab data={eq.data.data} /> : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: 16, alignItems: "start" }}>
            <div>
              <h4>Run an experiment</h4>
              <RunBuilder data={eq.data.data} onRan={(id) => { setSelected(id); setComparing(false); }} />
            </div>
            <div>
              <h4>Experiments</h4>
              <ExperimentList rows={rows} selected={selected} onSelect={(id) => { setSelected(id); setComparing(false); }} picked={picked}
                onPick={pick} comparing={comparing} onCompare={() => setComparing(!comparing)} />
              {comparing ? (
                <>
                  <h4>Comparison</h4>
                  <CompareBox ids={picked} />
                </>
              ) : selected ? (
                <>
                  <h4>Experiment</h4>
                  <DetailBox id={selected} />
                </>
              ) : rows.length ? <p className="dim">Select an experiment to see its result.</p> : null}
            </div>
          </div>
        )}
      </div>
    </Pane>
  );
}
