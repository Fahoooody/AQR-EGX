// The ML workbench: a DEMO research panel. The owner builds a versioned dataset, runs an approved model with bounded
// parameters and reads the stored results and failure reasons. Every model, parameter and bound comes from the server's
// catalogue; the panel has no free-text path, script, code or model-name input and sends only the documented body keys.
// A metric that could not be computed arrives as null with a reason: it is shown as "unavailable" plus that reason,
// never as 0 or blank. Nothing here feeds a report, a strategy, a gate or an order.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useState, type FormEvent, type ReactNode } from "react";
import type { z } from "zod";
import { api, ApiError } from "../../api";
import { day, stamp, UNAVAILABLE } from "../../lib";
import type * as S from "../../schemas";
import { Icon, Note } from "../../ui";
import { Chip, type Col, Dot, DTable, MetaChip, Metrics, Pane, TEmpty, TError, TLoading } from "../kit";

type Workbench = z.infer<typeof S.MlWorkbench>;
type Dataset = z.infer<typeof S.MlDataset>;
type Model = z.infer<typeof S.MlModel>;
type Param = z.infer<typeof S.MlParam>;
type Metric = z.infer<typeof S.MlMetrics>;
type Comparison = z.infer<typeof S.MlComparison>;
type Score = z.infer<typeof S.MlScore>;
type Fold = z.infer<typeof S.MlFold>;
type RunRow = z.infer<typeof S.MlRunRow>;
type RunDetail = z.infer<typeof S.MlRunDetail>;
type Rec = Record<string, unknown>;
type Outcome = { ok: boolean; message: string; effect: string; status?: string | null } | null;

const MINUS = "−";
const NA_METRIC = "unavailable";

export const DEMO_NOTE = "DEMO research only. A direction probability is not a price forecast or an instruction; no result feeds "
  + "reports, strategies, gates or orders. Investment validation: NOT VALIDATED.";

// ------------------------------------------------------------------------------------------------ formatting
function asNum(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function fx(v: number, digits = 4): string {
  return v.toFixed(digits).replace("-", MINUS);
}

function whole(v: unknown): string {
  const n = asNum(v);
  return n === null ? UNAVAILABLE : n.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

function text(v: unknown): string {
  if (v === null || v === undefined || v === "") return UNAVAILABLE;
  return typeof v === "object" ? JSON.stringify(v) : String(v);
}

function ts(s: string | null | undefined): string {
  if (!s) return UNAVAILABLE;
  return stamp(s.includes("T") ? s : s.replace(" ", "T"));
}

function range(a: string | null | undefined, b: string | null | undefined): string {
  if (!a && !b) return UNAVAILABLE;
  return `${a ? day(a) : UNAVAILABLE} to ${b ? day(b) : UNAVAILABLE}`;
}

/** The server's reason for a missing value, looked up under the first key that has one. */
function why(u: Rec | null | undefined, ...keys: string[]): string | undefined {
  for (const k of keys) {
    const v = u?.[k];
    if (typeof v === "string" && v.trim() !== "") return v;
  }
  return undefined;
}

/** A stored score to four decimals; a null one reads "unavailable" with the reason the server gave (never 0 or blank). */
function Val({ v, reason, inline = true }: { v: number | null | undefined; reason?: string | undefined; inline?: boolean }) {
  if (v === null || v === undefined) {
    const t = reason ? `${NA_METRIC} (${reason})` : NA_METRIC;
    return <span className="dim" title={reason}>{inline ? t : NA_METRIC}</span>;
  }
  return <>{fx(v)}</>;
}

/** Whole-number entry: from the server's JSON-schema type, else (type missing) from a whole-number default. */
function wholeOnly(p: Param): boolean {
  return p.type ? p.type === "integer" : Number.isInteger(Number(p.default));
}

function params(p: Rec | undefined): string {
  const e = Object.entries(p ?? {});
  return e.length ? e.map(([k, v]) => `${k}=${String(v)}`).join(", ") : "none";
}

function StatusMark({ status }: { status: string }) {
  const tone = status === "COMPLETED" ? "good" : status === "FAILED" ? "bad" : status === "INTERRUPTED" || status === "IN_PROGRESS" ? "warn" : "none";
  return <><Dot tone={tone} />{status}</>;
}

function SubHead({ children }: { children: ReactNode }) {
  return <p style={{ margin: "8px 0 2px", fontWeight: 600, color: "var(--t-text-2)" }}>{children}</p>;
}

function Result({ r }: { r: Outcome }) {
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

function failure(e: unknown): Outcome {
  return { ok: false, effect: "", message: e instanceof ApiError || e instanceof Error ? e.message : String(e) };
}

// -------------------------------------------------------------- T-042 field presentation (T-049)
// These values are read, never recomputed. The backend defines what a look is; the UI only explains it.
type MaybeNum = number | null | undefined;
type Exposure = z.infer<typeof S.MlResearchExposure>;

/** An absent or legacy field is an unknown record, never a measured zero. */
function Count({ v }: { v: MaybeNum }) {
  return v === null || v === undefined ? <span className="dim">Not recorded</span> : <>{whole(v)}</>;
}
function countText(v: MaybeNum): string {
  return v === null || v === undefined ? "Not recorded" : whole(v);
}
function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}
function sessionNoun(n: number): string {
  return n === 1 ? "session" : "sessions";
}

/** Ids stay in <code> so a researcher can copy them, but live inside a disclosure. */
function IdList({ ids }: { ids: string[] | null | undefined }) {
  if (!ids?.length) return <span className="dim">None recorded</span>;
  return <>{ids.map((id, i) => <Fragment key={id}>{i ? " " : null}<code className="ml-id">{id}</code></Fragment>)}</>;
}

function ExposureEntry({ e }: { e: Exposure }) {
  const n = e.sessions;
  const measure = e.unknown
    ? "exposure could not be determined (the dataset's artifact is missing or modified); treat this holdout as possibly exposed"
    : n === null || n === undefined
      ? "the number of exposed sessions was not recorded"
      : e.upper_bound
        ? `up to ${n} holdout ${sessionNoun(n)} were scored (upper bound: a contributing run had no completed result, so its planned folds were counted)`
        : `${n} holdout ${sessionNoun(n)} were scored (exact, from completed results)`;
  return (
    <div className="ml-exposure">
      <p>Dataset <code className="ml-id">{e.dataset_id}</code>: {measure}.</p>
      <details>
        <summary>Provenance ids</summary>
        <div className="inner">
          <dl className="kv-t">
            <dt>Research runs</dt><dd><IdList ids={e.run_ids} /></dd>
            <dt>Tunings</dt><dd><IdList ids={e.tuning_ids} /></dd>
          </dl>
        </div>
      </details>
    </div>
  );
}

function ExposureList({
  exposure,
  supplied,
  notSuppliedText = "This endpoint does not return research_exposure. The tuning's notes below carry any exposure warning.",
}: {
  exposure: Exposure[] | null | undefined;
  supplied: boolean;
  notSuppliedText?: string;
}) {
  if (!supplied) {
    return <p className="dim small">{notSuppliedText}</p>;
  }
  if (exposure === null || exposure === undefined) {
    return <p className="dim small">Research exposure was not recorded for this dataset (a legacy record). That is unknown, not zero.</p>;
  }
  if (!exposure.length) {
    return <p className="dim small">No research exposure was recorded. That is a record, not proof of independence.</p>;
  }
  return <>{exposure.map((e) => <ExposureEntry key={e.dataset_id} e={e} />)}</>;
}

/** The compact headline plus the full explanation behind one native, keyboard-operable disclosure. */
function LookCounts({ id, own, shared, compatibility, exposure, exposureSupplied, notSuppliedText, overlaps }: {
  id: string; own: MaybeNum; shared: MaybeNum; compatibility: MaybeNum;
  exposure: Exposure[] | null | undefined; exposureSupplied: boolean; notSuppliedText?: string;
  overlaps?: (Rec | null | undefined)[] | null | undefined;
}) {
  const exposureCount = !exposureSupplied
    ? <span className="dim">Not supplied here</span>
    : exposure === null || exposure === undefined
      ? <span className="dim">Not recorded</span>
      : exposure.length ? <>{plural(exposure.length, "dataset")}</> : <>None recorded</>;
  return (
    <section className="ml-interpret" aria-label={`Holdout use and research exposure for ${id}`}>
      <Metrics items={[
        { label: "This dataset's holdout looks", value: <Count v={own} /> },
        { label: "Overlap-aware holdout looks", value: <Count v={shared} />, sub: "own + overlapping datasets" },
        { label: "Research exposure", value: exposureCount },
      ]} />
      <p className="dim small">Shared looks include this dataset's looks plus looks on other datasets whose holdout sessions overlap it. Research exposure is separate and is not a holdout look.</p>
      <details className="ml-interpret-detail">
        <summary>What these counts mean, and provenance</summary>
        <div className="inner">
          <dl className="kv-t">
            <dt>Own looks</dt><dd>Attempts that evaluated this dataset's holdout.</dd>
            <dt>Overlap-aware (shared) looks</dt><dd>Own looks plus the own looks of other datasets of the same origin whose holdout sessions overlap this one. These are two views of one count, not numbers to add.</dd>
            <dt>holdout_looks (compatibility)</dt><dd><Count v={compatibility} /> — the current API returns the overlap-aware value under this older key, kept for readers built before the split.</dd>
            <dt>Research exposure (separate)</dt><dd>Sessions inside this holdout scored by research runs or tunings on another dataset. Recorded separately, never counted as a look; exact or a documented upper bound.</dd>
          </dl>
          <SubHead>Research exposure of this holdout (not holdout looks)</SubHead>
          <ExposureList exposure={exposure} supplied={exposureSupplied} notSuppliedText={notSuppliedText} />
          {overlaps?.length ? (
            <>
              <SubHead>Examined overlapping holdouts</SubHead>
              <DTable label={`Examined overlapping holdouts for ${id}`} rows={overlaps.filter((o): o is Rec => !!o)}
                rowKey={(o) => text(o.dataset_id)} empty="None recorded."
                cols={[
                  { key: "d", label: "Dataset", render: (o) => <code className="ml-id">{text(o.dataset_id)}</code> },
                  { key: "w", label: "Holdout window", render: (o) => range(o.holdout_start as string | undefined, o.data_end as string | undefined) },
                  { key: "l", label: "Own looks", num: true, render: (o) => <Count v={asNum(o.looks)} /> },
                ]} />
            </>
          ) : null}
          <p className="foot">A recorded zero does not prove that this holdout is untouched. A research-exposure warning does not invalidate a strategy. Passing software tests does not establish investment performance.</p>
        </div>
      </details>
    </section>
  );
}

/** Stored warnings / tuning notes, verbatim. An empty list is a record, not an all-clear. */
function InterpretationNotes({ items }: { items: (string | null | undefined)[] | null | undefined }) {
  const notes = (items ?? []).filter((n): n is string => typeof n === "string" && n.trim() !== "");
  return (
    <>
      <SubHead>Warnings and notes that affect interpretation</SubHead>
      {notes.length
        ? notes.map((n, i) => <Note key={i} tone="warn">{n}</Note>)
        : <p className="dim small">No warnings or notes were stored with this result. That is a record, not proof of independence.</p>}
    </>
  );
}

const RUN_TYPE = {
  research: { label: "Research run", sub: "research folds only; the holdout was not examined", kind: "plain" as const },
  holdout: { label: "Holdout evaluation", sub: "this run examined the holdout and counted as a look", kind: "warn" as const },
  tuning: { label: "Tuning run", sub: "research folds only; the holdout is never examined", kind: "plain" as const },
};

// ------------------------------------------------------------------------------------------------ scores
const SCORES: { key: "accuracy" | "brier" | "log_loss" | "auc"; label: string }[] = [
  { key: "accuracy", label: "Accuracy" }, { key: "brier", label: "Brier score" }, { key: "log_loss", label: "Log loss" }, { key: "auc", label: "AUC" },
];

/** Model against baseline on the same rows, with the server's reason beside every missing value. */
function ScoreTable({ score, label }: { score: Score | null | undefined; label: string }) {
  const m: Metric | null | undefined = score?.model;
  const b: Metric | null | undefined = score?.baseline;
  const c: Comparison | null | undefined = score?.comparison;
  if (!m && !b) return <p className="dim">No scores were stored for this set.</p>;
  const rows = SCORES.map((s) => ({
    ...s,
    model: m?.[s.key], baseline: b?.[s.key], diff: c?.[`${s.key}_difference`] as number | null | undefined,
    mWhy: why(m?.unavailable, s.key), bWhy: why(b?.unavailable, s.key),
    dWhy: why(c?.unavailable, `${s.key}_difference`, s.key) ?? why(m?.unavailable, s.key) ?? why(b?.unavailable, s.key),
  }));
  const cols: Col<(typeof rows)[number]>[] = [
    { key: "k", label: "Score", render: (r) => r.label },
    { key: "m", label: "Model", num: true, cls: "wrap", render: (r) => <Val v={r.model} reason={r.mWhy} /> },
    { key: "b", label: "Baseline", num: true, cls: "wrap", render: (r) => <Val v={r.baseline} reason={r.bWhy} /> },
    { key: "d", label: "Model minus baseline", num: true, cls: "wrap", render: (r) => <Val v={r.diff} reason={r.dWhy} /> },
  ];
  const skill = c?.brier_skill;
  return (
    <>
      <Metrics items={[
        { label: "Rows scored", value: whole(m?.n ?? b?.n) },
        { label: "Up rate", value: m?.up_rate === null || m?.up_rate === undefined ? NA_METRIC : fx(m.up_rate) },
        { label: "Brier skill vs baseline", value: <Val v={skill} reason={why(c?.unavailable, "brier_skill")} inline={false} /> },
      ]} />
      <DTable cols={cols} rows={rows} rowKey={(r) => r.key} label={label} />
      {skill === null || skill === undefined ? <p className="foot">Brier skill: {NA_METRIC}{why(c?.unavailable, "brier_skill") ? ` (${why(c?.unavailable, "brier_skill")})` : ""}</p> : null}
    </>
  );
}

/** The headline of a run in the list: "model / baseline" for each score. */
function Pair({ model, base, reasons }: { model: number | null | undefined; base: number | null | undefined; reasons: [string | undefined, string | undefined] }) {
  return <><Val v={model} reason={reasons[0]} inline={false} /> / <Val v={base} reason={reasons[1]} inline={false} /></>;
}

// ------------------------------------------------------------------------------------------------ build form
const dateOk = /^\d{4}-\d{2}-\d{2}$/;

function BuildForm() {
  const qc = useQueryClient();
  const [horizon, setHorizon] = useState("5");
  const [fraction, setFraction] = useState("0.2");
  const [dataEnd, setDataEnd] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [result, setResult] = useState<Outcome>(null);
  const m = useMutation({
    mutationFn: (b: S.MlBuildBody) => api.mlBuildDataset(b),
    onSuccess: (r) => { setResult(r.data); if (r.data.ok) void qc.invalidateQueries({ queryKey: ["ml"] }); },
    onError: (e) => setResult(failure(e)),
  });
  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    if (m.isPending) return;
    const h = Number(horizon);
    const f = Number(fraction);
    if (horizon.trim() === "" || !Number.isInteger(h) || h < 1 || h > 20) return setProblem("The horizon is a whole number of sessions from 1 to 20.");
    if (fraction.trim() === "" || !Number.isFinite(f) || f < 0.1 || f > 0.4) return setProblem("The holdout fraction is from 0.1 to 0.4.");
    if (dataEnd && !dateOk.test(dataEnd)) return setProblem("The data end is a date (YYYY-MM-DD) or left empty.");
    setProblem(null);
    setResult(null);
    m.mutate({ horizon: h, holdout_fraction: f, data_end: dataEnd || null });
  };
  return (
    <form className="stack" style={{ gap: 8 }} onSubmit={submit} noValidate aria-label="Build a DEMO dataset">
      <div className="grid3">
        <label className="field">Horizon (sessions, 1 to 20)
          <input type="number" min={1} max={20} step={1} value={horizon} onChange={(e) => setHorizon(e.target.value)} /></label>
        <label className="field">Holdout fraction (0.1 to 0.4)
          <input type="number" min={0.1} max={0.4} step={0.05} value={fraction} onChange={(e) => setFraction(e.target.value)} /></label>
        <label className="field">Data end (optional)
          <input type="date" value={dataEnd} onChange={(e) => setDataEnd(e.target.value)} /></label>
      </div>
      {problem ? <p role="alert" className="dim">{problem}</p> : null}
      <div><button className="btn primary" type="submit" disabled={m.isPending}>{m.isPending ? "Building…" : "Build dataset"}</button></div>
      <Result r={result} />
    </form>
  );
}

// ------------------------------------------------------------------------------------------------ datasets
function Counts({ d }: { d: Dataset }) {
  const c = (d.counts ?? {}) as Rec;   // a legacy dataset may have no counts block at all
  return (
    <Metrics items={[
      { label: "Rows", value: whole(c.rows) },
      { label: "Labelled", value: whole(c.labelled) },
      { label: "Unlabelled tail", value: whole(c.unlabelled_tail) },
      { label: "Label excluded", value: whole(c.label_excluded) },
      { label: "Securities", value: whole(c.securities) },
      { label: "Up", value: whole(c.up) },
      { label: "Not up", value: whole(c.not_up) },
      { label: "Research labelled", value: whole(c.research_labelled) },
      { label: "Holdout labelled", value: whole(c.holdout_labelled) },
    ]} />
  );
}

function DatasetBlock({ d, open }: { d: Dataset; open: boolean }) {
  // A legacy dataset may have no exclusions object at all; Object.entries(undefined) would throw.
  const excl = Object.entries((d.exclusions ?? {}) as Rec).map(([reason, n]) => ({ reason, n }));
  const obs = (d.source?.observations ?? []) as Rec[];
  return (
    <details open={open} className="ml-dataset" style={{ border: "1px solid var(--t-divider)", borderRadius: 4, padding: "4px 10px", marginBottom: 8 }}>
      <summary><code>{d.dataset_id}</code> · horizon {d.horizon} · {range(d.first_session, d.data_end)} · holdout from {day(d.holdout_start)}</summary>
      <div className="inner">
        <dl className="kv-t">
          <dt>Horizon</dt><dd>{d.horizon} exchange sessions</dd>
          <dt>Sessions</dt><dd>{range(d.first_session, d.data_end)}</dd>
          <dt>Holdout starts</dt><dd>{day(d.holdout_start)} (fraction {d.holdout_fraction === null || d.holdout_fraction === undefined ? UNAVAILABLE : d.holdout_fraction})</dd>
          <dt>Knowledge cutoff</dt><dd>{ts(d.cutoff)}{d.knowledge ? ` (${d.knowledge})` : ""}</dd>
          <dt>Variations tried</dt><dd>{countText(d.variations)}</dd>
          <dt>Built</dt><dd>{ts(d.built_at)}</dd>
        </dl>
        <Counts d={d} />
        <LookCounts id={d.dataset_id} own={d.holdout_looks_own} shared={d.holdout_looks_shared}
          compatibility={d.holdout_looks} exposure={d.research_exposure} exposureSupplied />
        <SubHead>Exclusions (reason to count)</SubHead>
        <DTable label={`Exclusions of ${d.dataset_id}`} rows={excl} rowKey={(r) => r.reason} empty="No rows were excluded."
          cols={[{ key: "r", label: "Reason", render: (r) => <code>{r.reason}</code> }, { key: "n", label: "Rows", num: true, render: (r) => whole(r.n) }]} />
        <SubHead>DEMO source</SubHead>
        <DTable label={`Source of ${d.dataset_id}`} rows={obs} rowKey={(r) => text(r.observation_id)} empty="No source observation is recorded."
          cols={[
            { key: "g", label: "Generator", render: (r) => text(r.generator) },
            { key: "s", label: "Seed", num: true, render: (r) => whole(r.seed) },
            { key: "n", label: "Sessions", num: true, render: (r) => whole(r.sessions) },
            { key: "o", label: "Observation id", render: (r) => <code>{text(r.observation_id)}</code> },
          ]} />
      </div>
    </details>
  );
}

// ------------------------------------------------------------------------------------------------ run form
function initial(p: Param): string {
  return p.default === null || p.default === undefined ? "" : String(p.default);
}

function RunForm({ wb, onRan }: { wb: Workbench; onRan: (runId: string) => void }) {
  const qc = useQueryClient();
  const [datasetId, setDatasetId] = useState("");
  const [modelId, setModelId] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [folds, setFolds] = useState("4");
  const [minTrain, setMinTrain] = useState("200");
  const [holdout, setHoldoutState] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [result, setResult] = useState<Outcome>(null);
  const model: Model | undefined = wb.catalogue.find((c) => c.model_id === modelId) ?? wb.catalogue[0];
  const dataset = wb.datasets.find((d) => d.dataset_id === datasetId) ?? wb.datasets[0];
  const m = useMutation({
    mutationFn: (b: S.MlRunBody) => api.mlRunModel(b),
    onSuccess: (r) => {
      setResult(r.data);
      void qc.invalidateQueries({ queryKey: ["ml"] });
      if (r.data.run_id) { void qc.invalidateQueries({ queryKey: ["ml-run", r.data.run_id] }); onRan(r.data.run_id); }
    },
    onError: (e) => setResult(failure(e)),
  });
  if (!model || !dataset) {
    return <p className="dim">{wb.datasets.length ? "The server lists no approved model." : "Build a dataset first; a run needs one."}</p>;
  }
  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    if (m.isPending) return;
    const out: Record<string, number | string> = {};
    for (const p of model.params) {
      const raw = values[p.name] ?? initial(p);
      if (p.choices?.length) {
        const hit = p.choices.find((c) => String(c) === raw);
        if (hit === undefined) return setProblem(`${p.name}: choose one of the listed values.`);
        out[p.name] = hit;
        continue;
      }
      const n = Number(raw);
      // a parameter whose default is a whole number takes whole numbers; a decimal default allows decimals
      const whole = wholeOnly(p);
      const kind = whole ? "a whole number" : "a number";
      if (raw.trim() === "" || !Number.isFinite(n) || (whole && !Number.isInteger(n))) return setProblem(`${p.name}: enter ${kind}.`);
      if ((p.minimum !== null && p.minimum !== undefined && n < p.minimum) || (p.maximum !== null && p.maximum !== undefined && n > p.maximum)) {
        return setProblem(`${p.name}: enter ${kind} from ${p.minimum ?? "the lower bound"} to ${p.maximum ?? "the upper bound"}.`);
      }
      out[p.name] = n;
    }
    const nf = Number(folds);
    const mt = Number(minTrain);
    if (!Number.isInteger(nf) || nf < 2 || nf > 8) return setProblem("Folds: a whole number from 2 to 8.");
    if (!Number.isInteger(mt) || mt < 50 || mt > 5000) return setProblem("Minimum training rows: a whole number from 50 to 5000.");
    setProblem(null);
    setResult(null);
    m.mutate({ dataset_id: dataset.dataset_id, model_id: model.model_id, params: out, n_folds: nf, min_train_rows: mt, examine_holdout: holdout });
  };
  return (
    <form className="stack" style={{ gap: 8 }} onSubmit={submit} noValidate aria-label="Run a model">
      <div className="grid3">
        <label className="field">Dataset
          <select value={dataset.dataset_id} onChange={(e) => setDatasetId(e.target.value)}>
            {wb.datasets.map((d) => <option key={d.dataset_id} value={d.dataset_id}>{d.dataset_id} (horizon {d.horizon})</option>)}
          </select></label>
        <label className="field">Model
          <select value={model.model_id} onChange={(e) => { setModelId(e.target.value); setValues({}); }}>
            {wb.catalogue.map((c) => <option key={c.model_id} value={c.model_id}>{c.title}</option>)}
          </select></label>
        <label className="field">Folds (2 to 8)
          <input type="number" min={2} max={8} step={1} value={folds} onChange={(e) => setFolds(e.target.value)} /></label>
        <label className="field">Minimum training rows (50 to 5000)
          <input type="number" min={50} max={5000} step={1} value={minTrain} onChange={(e) => setMinTrain(e.target.value)} /></label>
      </div>
      <p className="dim small">{model.kind === "BASELINE" ? "Baseline: " : "Candidate: "}{model.describe}</p>
      {model.params.length ? (
        <div className="grid3">
          {model.params.map((p) => {
            const v = values[p.name] ?? initial(p);
            const set = (x: string) => setValues({ ...values, [p.name]: x });
            return p.choices?.length ? (
              <label className="field" key={`${model.model_id}.${p.name}`}>{p.name}
                <select value={v} onChange={(e) => set(e.target.value)}>
                  {p.choices.map((c) => <option key={String(c)} value={String(c)}>{String(c)}</option>)}
                </select></label>
            ) : (
              <label className="field" key={`${model.model_id}.${p.name}`}>{p.name}{p.minimum !== null && p.minimum !== undefined && p.maximum !== null && p.maximum !== undefined ? ` (${p.minimum} to ${p.maximum})` : ""}
                <input type="number" step={wholeOnly(p) ? 1 : "any"} {...(p.minimum !== null && p.minimum !== undefined ? { min: p.minimum } : {})}
                  {...(p.maximum !== null && p.maximum !== undefined ? { max: p.maximum } : {})} value={v} onChange={(e) => set(e.target.value)} /></label>
            );
          })}
        </div>
      ) : <p className="dim small">This model has no adjustable parameters.</p>}
      <div>
        <label className="field" style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <input type="checkbox" checked={holdout} aria-describedby="ml-holdout-note" onChange={(e) => setHoldoutState(e.target.checked)} />
          Examine the holdout
        </label>
        <span id="ml-holdout-note" className="dim small">Each look is counted; after the first look the holdout is no longer untouched.</span>
        <p className="dim small">Overlap-aware looks and research exposure are explained beside each dataset; neither is inferred from a zero here.</p>
      </div>
      {problem ? <p role="alert" className="dim">{problem}</p> : null}
      <div><button className="btn primary" type="submit" disabled={m.isPending}>{m.isPending ? "Running…" : "Run model"}</button></div>
      <Result r={result} />
    </form>
  );
}

// ------------------------------------------------------------------------------------------------ bounded tuning
const OBJECTIVES = ["brier", "log_loss", "auc"] as const;
const MAX_GRID_KEYS = 4;
const MAX_GRID_VALUES = 6;
const MAX_CANDIDATES = 12;

/** The values typed for one catalogue parameter: each must be one of its listed choices or a number within its bounds. */
function gridValues(p: Param, raw: string): (number | string)[] | string {
  const parts = raw.split(",").map((x) => x.trim()).filter((x) => x !== "");
  if (parts.length > MAX_GRID_VALUES) return `${p.name}: at most ${MAX_GRID_VALUES} values.`;
  if (p.choices?.length) {
    const hits = parts.map((x) => p.choices!.find((c) => String(c) === x));
    return hits.some((h) => h === undefined) ? `${p.name}: choose from ${p.choices.join(", ")}.` : (hits as (number | string)[]);
  }
  const whole = wholeOnly(p);
  const kind = whole ? "a whole number" : "a number";
  const out: number[] = [];
  for (const x of parts) {
    const n = Number(x);
    if (!Number.isFinite(n) || (whole && !Number.isInteger(n)) || (p.minimum !== null && p.minimum !== undefined && n < p.minimum)
      || (p.maximum !== null && p.maximum !== undefined && n > p.maximum)) {
      return `${p.name}: enter ${kind} from ${p.minimum ?? "the lower bound"} to ${p.maximum ?? "the upper bound"}.`;
    }
    out.push(n);
  }
  return out;
}

function TuneForm({ wb, onTuned }: { wb: Workbench; onTuned: (id: string) => void }) {
  const qc = useQueryClient();
  const [datasetId, setDatasetId] = useState("");
  const [modelId, setModelId] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [objective, setObjective] = useState<(typeof OBJECTIVES)[number]>("brier");
  const [folds, setFolds] = useState("4");
  const [minTrain, setMinTrain] = useState("200");
  const [problem, setProblem] = useState<string | null>(null);
  const [result, setResult] = useState<Outcome>(null);
  const models = wb.catalogue.filter((c) => c.kind === "CANDIDATE");
  const model: Model | undefined = models.find((c) => c.model_id === modelId) ?? models[0];
  const dataset = wb.datasets.find((d) => d.dataset_id === datasetId) ?? wb.datasets[0];
  const m = useMutation({
    mutationFn: (b: S.MlTuneBody) => api.mlTune(b),
    onSuccess: (r) => {
      setResult(r.data);
      void qc.invalidateQueries({ queryKey: ["ml"] });
      if (r.data.tuning_id) { void qc.invalidateQueries({ queryKey: ["ml-tuning", r.data.tuning_id] }); onTuned(r.data.tuning_id); }
    },
    onError: (e) => setResult(failure(e)),
  });
  if (!model || !dataset) {
    return <p className="dim">{wb.datasets.length ? "The server lists no tunable model." : "Build a dataset first; tuning needs one."}</p>;
  }
  const tunable = model.params.filter((p) => p.name !== "seed");           // tuning over seeds only mines noise
  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    if (m.isPending) return;
    const grid: Record<string, (number | string)[]> = {};
    for (const p of tunable) {
      const raw = values[p.name] ?? "";
      if (raw.trim() === "") continue;
      const v = gridValues(p, raw);
      if (typeof v === "string") return setProblem(v);
      if (v.length) grid[p.name] = v;
    }
    const keys = Object.keys(grid);
    if (!keys.length) return setProblem("Enter values for at least one parameter.");
    if (keys.length > MAX_GRID_KEYS) return setProblem(`Tune at most ${MAX_GRID_KEYS} parameters at once.`);
    if (keys.reduce((n, k) => n * grid[k]!.length, 1) > MAX_CANDIDATES) return setProblem(`The grid has at most ${MAX_CANDIDATES} candidates (the product of the value counts).`);
    const nf = Number(folds);
    const mt = Number(minTrain);
    if (!Number.isInteger(nf) || nf < 2 || nf > 8) return setProblem("Folds: a whole number from 2 to 8.");
    if (!Number.isInteger(mt) || mt < 50 || mt > 5000) return setProblem("Minimum training rows: a whole number from 50 to 5000.");
    setProblem(null);
    setResult(null);
    m.mutate({ dataset_id: dataset.dataset_id, model_id: model.model_id, grid, n_folds: nf, min_train_rows: mt, objective });
  };
  return (
    <form className="stack" style={{ gap: 8 }} onSubmit={submit} noValidate aria-label="Bounded tuning">
      <p className="dim small">Every candidate is an ordinary run on the research folds only; the holdout is never examined. Leave a
        parameter empty to keep its default. The seed is not tuned.</p>
      <p className="dim small">Research folds can still score sessions that lie inside another dataset's holdout. That research exposure
        is recorded in the tuning's notes, separately from holdout looks.</p>
      <div className="grid3">
        <label className="field">Tuning dataset
          <select value={dataset.dataset_id} onChange={(e) => setDatasetId(e.target.value)}>
            {wb.datasets.map((d) => <option key={d.dataset_id} value={d.dataset_id}>{d.dataset_id} (horizon {d.horizon})</option>)}
          </select></label>
        <label className="field">Tuning model
          <select value={model.model_id} onChange={(e) => { setModelId(e.target.value); setValues({}); }}>
            {models.map((c) => <option key={c.model_id} value={c.model_id}>{c.model_id}</option>)}
          </select></label>
        <label className="field">Objective
          <select value={objective} onChange={(e) => setObjective(e.target.value as (typeof OBJECTIVES)[number])}>
            {OBJECTIVES.map((o) => <option key={o} value={o}>{o} ({o === "auc" ? "higher" : "lower"} is better)</option>)}
          </select></label>
        <label className="field">Tuning folds (2 to 8)
          <input type="number" min={2} max={8} step={1} value={folds} onChange={(e) => setFolds(e.target.value)} /></label>
        <label className="field">Tuning minimum training rows (50 to 5000)
          <input type="number" min={50} max={5000} step={1} value={minTrain} onChange={(e) => setMinTrain(e.target.value)} /></label>
      </div>
      <div className="grid3">
        {tunable.map((p) => (
          <label className="field" key={`${model.model_id}.${p.name}`}>
            Grid values: {p.name}{p.choices?.length ? ` (${p.choices.join(", ")})` : p.minimum !== null && p.minimum !== undefined && p.maximum !== null && p.maximum !== undefined ? ` (${p.minimum} to ${p.maximum})` : ""}
            <input type="text" placeholder={`default ${String(p.default)}; comma-separated`} value={values[p.name] ?? ""}
              onChange={(e) => setValues({ ...values, [p.name]: e.target.value })} /></label>
        ))}
      </div>
      <p className="dim small">At most {MAX_GRID_KEYS} parameters, {MAX_GRID_VALUES} values each and {MAX_CANDIDATES} candidates.</p>
      {problem ? <p role="alert" className="dim">{problem}</p> : null}
      <div><button className="btn primary" type="submit" disabled={m.isPending}>{m.isPending ? "Tuning…" : "Run tuning"}</button></div>
      <Result r={result} />
    </form>
  );
}

function TuningsTable({ tunings, selected, onSelect }: { tunings: z.infer<typeof S.MlTuningRow>[]; selected: string | undefined; onSelect: (id: string) => void }) {
  const cols: Col<z.infer<typeof S.MlTuningRow>>[] = [
    { key: "id", label: "Tuning", render: (t) => <code>{t.tuning_id}</code> },
    { key: "m", label: "Model", render: (t) => t.model_id },
    { key: "o", label: "Objective", render: (t) => t.objective },
    { key: "n", label: "Trials", num: true, render: (t) => t.n_trials },
    { key: "s", label: "Status", render: (t) => <StatusMark status={t.status} /> },
    { key: "p", label: "Selected parameters", cls: "wrap", render: (t) => (t.selected_params ? params(t.selected_params as Rec) : "none selected") },
    { key: "c", label: "Created", render: (t) => ts(t.created_at) },
  ];
  return (
    <DTable cols={cols} rows={tunings} rowKey={(t) => t.tuning_id} onRow={(t) => onSelect(t.tuning_id)} selected={selected} label="Stored tunings"
      empty="No tuning has been stored yet." />
  );
}

function TuningDetailView({ d }: { d: z.infer<typeof S.MlTuningDetail> }) {
  const latest = d.results[d.results.length - 1];
  const t = d.tuning;
  if (!latest) return <Note tone="warn">No result is stored for this tuning yet.</Note>;
  const chosen = latest.selected?.candidate_index;
  // The additive T-042 keys are the same OWN counts; the saved before/after stay as the compatibility read.
  const before = latest.holdout_looks_own_before ?? latest.holdout_looks_before;
  const after = latest.holdout_looks_own_after ?? latest.holdout_looks_after;
  const cols: Col<z.infer<typeof S.MlTrial>>[] = [
    { key: "i", label: "Candidate", num: true, render: (r) => r.candidate_index },
    { key: "p", label: "Parameters", cls: "wrap", render: (r) => params(r.params as Rec) },
    { key: "s", label: "Status", render: (r) => <StatusMark status={r.status} /> },
    { key: "v", label: `${t.objective} (${t.direction} is better)`, num: true, cls: "wrap",
      render: (r) => <Val v={r.objective_value} reason={r.unavailable_reason ?? undefined} /> },
    { key: "f", label: "Folds evaluated", num: true, render: (r) => whole(r.folds_evaluated) },
    { key: "x", label: "Selected", render: (r) => (r.candidate_index === chosen ? <><Dot tone="good" />Selected</> : "") },
  ];
  return (
    <div>
      <Metrics items={[
        { label: "Run type", value: <Chip kind={RUN_TYPE.tuning.kind}>{RUN_TYPE.tuning.label}</Chip>, sub: RUN_TYPE.tuning.sub },
        { label: "Status", value: <StatusMark status={latest.status} /> },
        { label: "Trials", value: whole(latest.n_trials) },
        { label: "Result", value: `r${latest.number} of ${d.results.length}` },
        { label: "Own looks before / after tuning", value: `${countText(before)} → ${countText(after)}`,
          sub: "saved before/after are own counts" },
        { label: "Research runs on this dataset", value: whole((latest.research_runs_on_dataset as Rec | null | undefined)?.total),
          sub: `${countText(latest.tunings_on_dataset)} tuning(s)` },
      ]} />
      <LookCounts id={t.tuning_id} own={d.holdout_looks_own} shared={d.holdout_looks_shared}
        compatibility={d.holdout_looks} exposure={undefined} exposureSupplied={false}
        overlaps={latest.overlapping_examined_holdouts} />
      <InterpretationNotes items={latest.notes} />
      <p>{latest.selection_reason}</p>
      <DTable cols={cols} rows={latest.trials} rowKey={(r) => String(r.candidate_index)} label="Tuning trials" />
      <SubHead>Declared before any fit</SubHead>
      <dl className="kv-t">
        <dt>Dataset</dt><dd><code>{t.dataset_id}</code></dd>
        <dt>Model</dt><dd>{t.model_id}</dd>
        <dt>Grid</dt><dd>{text(t.grid)}</dd>
        <dt>Selection rule</dt><dd>{t.selection_rule}</dd>
        <dt>Folds</dt><dd>{t.n_folds}</dd>
        <dt>Minimum training rows</dt><dd>{t.min_train_rows}</dd>
      </dl>
    </div>
  );
}

function TuningDetailBox({ tuningId }: { tuningId: string }) {
  const q = useQuery({ queryKey: ["ml-tuning", tuningId], queryFn: () => api.mlTuning(tuningId) });
  if (q.isLoading) return <TLoading what="Loading the stored tuning" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  return <TuningDetailView d={q.data.data} />;
}

// ------------------------------------------------------------------------------------------------ runs
function RunsTable({ runs, selected, onSelect }: { runs: RunRow[]; selected: string | undefined; onSelect: (id: string) => void }) {
  const cols: Col<RunRow>[] = [
    { key: "id", label: "Run", render: (r) => <code>{r.run_id}</code> },
    { key: "m", label: "Model", render: (r) => r.model_id },
    { key: "p", label: "Parameters", cls: "wrap", render: (r) => params(r.params as Rec) },
    { key: "s", label: "Status", render: (r) => <StatusMark status={r.status} /> },
    { key: "a", label: "Attempts", num: true, render: (r) => r.attempts },
    { key: "f", label: "Folds", num: true, render: (r) => r.folds },
    { key: "h", label: "Holdout examined", render: (r) => (r.holdout_examined ? "Yes" : "No") },
    { key: "t", label: "Run type", render: (r) => (r.holdout_examined ? RUN_TYPE.holdout.label : RUN_TYPE.research.label) },
    ...SCORES.map((s): Col<RunRow> => ({
      key: s.key, label: `${s.label} (model / baseline)`, num: true,
      render: (r) => <Pair model={r.research?.model?.[s.key]} base={r.research?.baseline?.[s.key]}
        reasons={[why(r.research?.model?.unavailable, s.key), why(r.research?.baseline?.unavailable, s.key)]} />,
    })),
    { key: "k", label: "Brier skill", num: true,
      render: (r) => <Val v={r.research?.comparison?.brier_skill} reason={why(r.research?.comparison?.unavailable, "brier_skill")} inline={false} /> },
  ];
  return (
    <DTable cols={cols} rows={runs} rowKey={(r) => r.run_id} onRow={(r) => onSelect(r.run_id)} selected={selected} label="Stored runs"
      empty="No run has been stored yet. Research scores (the pre-holdout folds) are shown here." />
  );
}

function foldCols(planned: (f: Fold) => Rec | undefined): Col<Fold>[] {
  const win = (f: Fold) => {
    const p = planned(f);
    return range(f.test_start ?? (p?.test_start as string | undefined), f.test_end ?? (p?.test_end as string | undefined));
  };
  return [
    { key: "set", label: "Set", render: (f) => f.set },
    { key: "fold", label: "Fold", num: true, render: (f) => f.fold },
    { key: "win", label: "Planned test window", render: win },
    { key: "tr", label: "Train rows", num: true, render: (f) => whole(f.train_rows) },
    { key: "pg", label: "Purged rows", num: true, render: (f) => whole(f.purged_rows) },
    { key: "tf", label: "Train first to last", render: (f) => range(f.train_first, f.train_last) },
    { key: "le", label: "Last label end", render: (f) => day(f.train_last_label_end) },
    { key: "lk", label: "Last label known", render: (f) => ts(f.train_last_label_known) },
    { key: "co", label: "Cutoff", render: (f) => ts(f.train_cutoff ?? (planned(f)?.train_cutoff as string | undefined)) },
    { key: "te", label: "Test rows", num: true, render: (f) => whole(f.test_rows) },
    { key: "un", label: "Unscored rows", num: true, render: (f) => whole(f.test_unscored_rows) },
    { key: "sk", label: "Skipped reason", cls: "wrap", render: (f) => f.skipped || "Not skipped" },
  ];
}

function scoreCols(): Col<Fold>[] {
  return [
    { key: "set", label: "Set", render: (f) => f.set },
    { key: "fold", label: "Fold", num: true, render: (f) => f.fold },
    ...SCORES.map((s): Col<Fold> => ({
      key: s.key, label: `${s.label} (model / baseline)`, num: true,
      render: (f) => (f.skipped && !f.model ? NA_METRIC : <Pair model={f.model?.[s.key]} base={f.baseline?.[s.key]}
        reasons={[why(f.model?.unavailable, s.key), why(f.baseline?.unavailable, s.key)]} />),
    })),
    { key: "ks", label: "Brier skill", num: true, render: (f) => <Val v={f.comparison?.brier_skill} reason={why(f.comparison?.unavailable, "brier_skill")} inline={false} /> },
    { key: "oob", label: "OOB accuracy (diagnostic only, not out-of-sample)", num: true,
      render: (f) => <Val v={asNum(f.diagnostics?.oob_accuracy)} inline={false} /> },
  ];
}

function RunDetailView({ d }: { d: RunDetail }) {
  const { run, result } = d;
  const impl = Object.entries(run.implementation ?? {});
  const plannedFolds = run.folds as Rec[];
  const planned = (f: Fold): Rec | undefined => (f.set === "holdout" ? (run.holdout as Rec | null | undefined) ?? undefined : plannedFolds.find((p) => p.fold === f.fold));
  const folds = result?.folds ?? [];
  const summary = result?.summary;
  const hasHoldout = !!run.holdout;
  const type = hasHoldout ? RUN_TYPE.holdout : RUN_TYPE.research;
  return (
    <div>
      <Metrics items={[
        { label: "Run type", value: <Chip kind={type.kind}>{type.label}</Chip>, sub: type.sub },
        { label: "Status", value: <StatusMark status={d.status} /> },
        { label: "Model", value: run.model_id },
        { label: "Folds evaluated", value: whole(summary?.folds_evaluated), sub: summary?.folds_skipped ? `${summary.folds_skipped} skipped` : undefined },
        { label: "Threshold", value: run.threshold === null || run.threshold === undefined ? UNAVAILABLE : String(run.threshold) },
      ]} />
      <LookCounts id={run.run_id} own={d.holdout_looks_own} shared={d.holdout_looks_shared}
        compatibility={d.holdout_looks} exposure={d.dataset?.research_exposure} exposureSupplied={!!d.dataset}
        notSuppliedText="The dataset record for this run was not returned, so research exposure is not available here. Check the run's warnings below for any exposure note." />
      <InterpretationNotes items={result?.warnings} />
      {!result ? <Note tone="warn">No result is stored for this run{d.status === "IN_PROGRESS" ? " yet" : ""}. The planned windows are listed below.</Note> : null}
      {result?.error ? <Note tone="bad">The run failed: {result.error}</Note> : null}

      <SubHead>Per-fold windows and training sets</SubHead>
      {folds.length ? (
        <DTable cols={foldCols(planned)} rows={folds} rowKey={(f) => `${f.set}-${f.fold}`} label="Folds" />
      ) : (
        <DTable label="Planned folds" rows={plannedFolds} rowKey={(p) => text(p.fold)} empty="No fold was planned."
          cols={[
            { key: "f", label: "Fold", num: true, render: (p) => text(p.fold) },
            { key: "w", label: "Planned test window", render: (p) => range(p.test_start as string, p.test_end as string) },
            { key: "c", label: "Cutoff", render: (p) => ts(p.train_cutoff as string) },
          ]} />
      )}

      {folds.length ? (
        <>
          <SubHead>Per-fold scores</SubHead>
          <DTable cols={scoreCols()} rows={folds} rowKey={(f) => `s-${f.set}-${f.fold}`} label="Per-fold scores" />
          <p className="foot">Out-of-bag (OOB) accuracy is diagnostic only (not out-of-sample): it describes the trees on their own training period.</p>
        </>
      ) : null}

      <SubHead>Research score (folds before the holdout)</SubHead>
      <ScoreTable score={summary?.research} label="Research scores" />
      {hasHoldout ? (
        <>
          <SubHead>Holdout score</SubHead>
          {summary?.holdout ? <ScoreTable score={summary.holdout} label="Holdout scores" /> : <p className="dim">The holdout was requested but no holdout score is stored.</p>}
        </>
      ) : <p className="dim">The holdout was not examined by this run.</p>}

      <SubHead>Attempts</SubHead>
      <DTable label="Attempts" rows={d.attempts} rowKey={(a) => a.attempt_id} empty="No attempt is recorded."
        cols={[
          { key: "a", label: "Attempt", num: true, render: (a) => a.attempt },
          { key: "s", label: "Status", render: (a) => <StatusMark status={a.status} /> },
          { key: "st", label: "Started", render: (a) => ts(a.started_at) },
          { key: "fi", label: "Finished", render: (a) => ts(a.finished_at) },
          { key: "e", label: "Error", cls: "wrap", render: (a) => a.error || "None" },
        ]} />

      <SubHead>Implementation and parameters</SubHead>
      <dl className="kv-t">
        <dt>Parameters</dt><dd>{params(run.params as Rec)}</dd>
        <dt>Threshold</dt><dd>{run.threshold === null || run.threshold === undefined ? UNAVAILABLE : run.threshold}</dd>
        <dt>Minimum training rows</dt><dd>{whole(run.min_train_rows)}</dd>
        <dt>Features</dt><dd>{run.features.length ? run.features.join(", ") : UNAVAILABLE}</dd>
        <dt>Label</dt><dd>{text((run.label as Rec | null | undefined)?.definition)}</dd>
        {impl.map(([k, v]) => <Fragment key={k}><dt>{k === "code_sha256" ? "Code hash (sha256)" : k}</dt><dd>{k === "code_sha256" ? <code>{v}</code> : v}</dd></Fragment>)}
        <dt>Dataset rows hash (sha256)</dt><dd><code>{text(run.rows_sha256)}</code></dd>
        <dt>Predictions artifact</dt><dd>{text(result?.artifact)}</dd>
        <dt>Artifact sha256</dt><dd><code>{text(result?.artifact_sha256)}</code></dd>
        <dt>Artifact check</dt><dd>{text(d.artifact_check)}</dd>
      </dl>

      {d.limitations.length ? (
        <>
          <SubHead>Limitations</SubHead>
          <ul className="points">{d.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </>
      ) : null}
    </div>
  );
}

function RunDetailBox({ runId }: { runId: string }) {
  const q = useQuery({ queryKey: ["ml-run", runId], queryFn: () => api.mlRun(runId) });
  if (q.isLoading) return <TLoading what="Loading the stored run" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  return <RunDetailView d={q.data.data} />;
}

// ------------------------------------------------------------------------------------------------ panel
export function MlPanel() {
  const q = useQuery({ queryKey: ["ml"], queryFn: api.ml });
  const [runId, setRunId] = useState<string | undefined>(undefined);
  const [tuningId, setTuningId] = useState<string | undefined>(undefined);
  if (q.isLoading) return <TLoading what="Loading the ML workbench" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  const { meta, data: wb } = q.data;
  const notice = <Note tone="warn" icon="warn">{DEMO_NOTE}</Note>;
  if (!wb.available) {
    return (
      <Pane label="ML workbench" ctx={<><MetaChip meta={meta} /><Chip kind="warn">DEMO research only</Chip></>}>
        {notice}
        <TEmpty title="The ML workbench is not available">{wb.refusal ?? "The service gave no reason."}</TEmpty>
      </Pane>
    );
  }
  return (
    <Pane label="ML workbench" ctx={<><MetaChip meta={meta} /><Chip kind="warn">DEMO research only</Chip><span>{wb.datasets.length} datasets · {wb.runs.length} runs</span></>}>
      {notice}

      <h4>Build a dataset</h4>
      <BuildForm />

      <h4>Datasets</h4>
      {wb.datasets.length
        ? wb.datasets.map((d, i) => <DatasetBlock key={d.dataset_id} d={d} open={i === 0} />)
        : <p className="dim">No dataset has been built yet.</p>}

      <h4>Run a model</h4>
      <RunForm wb={wb} onRan={setRunId} />

      <h4>Runs</h4>
      <RunsTable runs={wb.runs} selected={runId} onSelect={setRunId} />

      {runId ? (
        <>
          <h4>Run <code>{runId}</code></h4>
          <RunDetailBox runId={runId} />
        </>
      ) : wb.runs.length ? <p className="dim">Select a run to see its folds, scores and attempts.</p> : null}

      <h4>Bounded tuning</h4>
      <TuneForm wb={wb} onTuned={setTuningId} />
      <TuningsTable tunings={wb.tunings} selected={tuningId} onSelect={setTuningId} />
      {tuningId ? (
        <>
          <h4>Tuning <code>{tuningId}</code></h4>
          <TuningDetailBox tuningId={tuningId} />
        </>
      ) : wb.tunings.length ? <p className="dim">Select a tuning to see its trials.</p> : null}

      <h4>Definitions and limitations</h4>
      <details>
        <summary>What this workbench actually supports</summary>
        <div className="inner">
          <p className="dim small">Only the server's approved catalogue can be run; this panel offers no other model: {wb.catalogue.length
            ? wb.catalogue.map((c) => `${c.title} (${c.model_id})`).join(" · ")
            : "the server lists no approved model"}.</p>
          <p className="dim small">Splits are expanding-window folds over the labelled research sessions. Training rows whose label or
            features were not known at the fold cutoff are purged and counted. No embargo is applied; the embargo default remains a
            separate, open owner decision. Purging and embargo are distinct.</p>
          <p className="dim small">Tuning selects on research folds only and never examines a holdout. DEMO research only: no result
            here is investment validation.</p>
        </div>
      </details>
      <details>
        <summary>Features</summary>
        <div className="inner"><dl className="kv-t">{wb.feature_definitions.map((f) => <Fragment key={f.id}><dt><code>{f.id}</code></dt><dd>{f.definition}</dd></Fragment>)}</dl></div>
      </details>
      <details open>
        <summary>Limitations</summary>
        <div className="inner"><ul className="points">{wb.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul></div>
      </details>
    </Pane>
  );
}
