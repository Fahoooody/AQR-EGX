// The research lab: a study runs several methods on ONE data source and adds a joint analysis (DR-014). A preset is the
// saved, named selection; a study is the record of actually running it. Everything on this screen comes from the server's
// payload — which methods ran, which refused and why, what data they shared, which declared dependency was satisfied,
// where comparable metrics agree or disagree in sign, and which members are correlated evidence rather than independent
// confirmation. Nothing here averages two methods into one number, ranks them, or turns a synthetic run into market
// evidence. The single-method workbench stays exactly as it was, one tab away.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useRef, useState, type ReactNode } from "react";
import type { z } from "zod";
import { api } from "../../api";
import { stamp } from "../../lib";
import type * as S from "../../schemas";
import { Icon, Note } from "../../ui";
import { Chip, type ChipKind, type Col, DTable, MetaChip, TEmpty, TError, TLoading } from "../kit";
import {
  buildPanel, DetailBox, failure, fmt, HYPOTHETICAL_COSTS, initial, optionalNumber, PANEL_LABEL, ParamGrid, parseParams,
  Result, StatusChip, SYNTH_FIELDS, type Outcome, type Raw,
} from "./quant";

type Engines = z.infer<typeof S.QuantEngines>;
type Engine = z.infer<typeof S.QuantEngine>;
type Preset = z.infer<typeof S.QuantPresetRow>;
type StudyRow = z.infer<typeof S.QuantStudyRow>;
type Study = z.infer<typeof S.QuantStudyDetail>["study"];
type Joint = z.infer<typeof S.QuantJoint>;
type Comparison = z.infer<typeof S.QuantComparison>;

const TOKEN = "RESEARCH_ONLY";
const MAX_MEMBERS = 12;
const LAB_NOTE = "RESEARCH_ONLY. A study runs several methods on one data source and reports where they agree, disagree "
  + "or say nothing. It never reduces them to one figure and it validates nothing: investment validation: NOT VALIDATED.";

// ------------------------------------------------------------------------------------------------ small pieces
function SubHead({ children }: { children: ReactNode }) {
  return <p style={{ margin: "10px 0 2px", fontWeight: 600, color: "var(--t-text-2)" }}>{children}</p>;
}

function Section({ title, children, label }: { title: string; children: ReactNode; label?: string }) {
  return (
    <section aria-label={label ?? title} style={{ marginTop: 12 }}>
      <SubHead>{title}</SubHead>
      {children}
    </section>
  );
}

function Points({ items, empty }: { items: string[]; empty: string }) {
  if (!items.length) return <p className="dim small">{empty}</p>;
  return <ul className="points">{items.map((t, i) => <li key={i}>{t}</li>)}</ul>;
}

/** A verdict is the server's classification, never the browser's: an unknown value stays unknown. */
function verdictKind(v: string): ChipKind {
  return v === "DISAGREE_SIGN" ? "warn" : v === "AGREE_SIGN" ? "snap" : "plain";
}

function Verdict({ v }: { v: string }) {
  return <Chip kind={verdictKind(v)}>{v.replace(/_/g, " ")}</Chip>;
}

function originChips(origin: Joint["panel"]["origin"]) {
  if (origin === null || origin === undefined) return <span className="dim small">origin not recorded</span>;
  const list = Array.isArray(origin) ? origin : [origin];
  if (!list.length) return <span className="dim small">origin not recorded</span>;
  return (
    <span style={{ display: "inline-flex", gap: 4, flexWrap: "wrap" }}>
      {list.map((o) => <Chip key={o} kind={o === "DEMO" ? "demo" : o === "STAGED_RESEARCH" ? "stage" : o === "SYNTHETIC" ? "plain" : "warn"}>{o}</Chip>)}
    </span>
  );
}

function Ports({ label, ports, tone }: { label: string; ports: string[]; tone?: ChipKind }) {
  if (!ports.length) return null;
  return (
    <span style={{ display: "inline-flex", gap: 4, flexWrap: "wrap", alignItems: "center" }}>
      <span className="dim small">{label}</span>
      {ports.map((p) => <Chip key={p} kind={tone}>{p}</Chip>)}
    </span>
  );
}

// ------------------------------------------------------------------------------------------------ export
function csvCell(v: unknown): string {
  const s = v === null || v === undefined ? "" : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** The comparisons as a long-format CSV: one row per (metric, method), each carrying that method's own value. */
export function comparisonsCsv(cs: Comparison[]): string {
  const head = ["metric", "directional", "verdict", "note", "families", "engine", "experiment_id", "value"];
  const rows: string[][] = [];
  for (const c of cs) {
    for (const v of c.values) {
      rows.push([c.metric, String(c.directional), c.verdict, c.note, c.families.join("|"), v.engine,
        v.experiment_id ?? "", v.value === null || v.value === undefined ? "" : String(v.value)]);
    }
  }
  return [head, ...rows].map((r) => r.map(csvCell).join(",")).join("\n") + "\n";
}

function save(name: string, text: string, type: string): string | null {
  try {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    return null;
  } catch (e) {
    return e instanceof Error ? e.message : String(e);
  }
}

// ------------------------------------------------------------------------------------------------ the joint report
function PanelBlock({ j }: { j: Joint }) {
  return (
    <Section title="The shared panel">
      {j.panel.consistent ? (
        <Note tone="good" icon="check">Every member that ran used the same data: {j.panel.note}</Note>
      ) : (
        <Note tone="bad" icon="warn">
          <strong>MEMBERS RAN ON DIFFERENT PANELS.</strong> {j.panel.note}. Any difference between their numbers may come
          from the data rather than from the methods, so this study compares nothing cleanly.
        </Note>
      )}
      <dl className="kv-t" style={{ marginTop: 6 }}>
        <dt>Origin</dt><dd>{originChips(j.panel.origin)}</dd>
        <dt>Panel digest{j.panel.digests.length === 1 ? "" : "s"}</dt>
        <dd>{j.panel.digests.length
          ? <>{j.panel.digests.map((d) => <div key={d}><code>{d}</code></div>)}</>
          : <span className="dim">none recorded: no member produced a panel digest</span>}</dd>
        <dt>Digests</dt><dd>{j.panel.digests.length} (a single digest means one panel)</dd>
      </dl>
    </Section>
  );
}

function RanTable({ run, onOpen }: { run: Joint["methods_run"]; onOpen: (id: string) => void }) {
  const rows = run.filter((m) => m.experiment_id);
  const cols: Col<Joint["methods_run"][number]>[] = [
    { key: "m", label: "#", num: true, render: (m) => String(m.member) },
    { key: "t", label: "Method", cls: "wrap", render: (m) => <>{m.title || m.engine} <span className="dim small">{m.engine}</span></> },
    { key: "f", label: "Family", render: (m) => <Chip>{m.family}</Chip> },
    { key: "e", label: "Evidence state", render: (m) => <Chip kind={m.evidence === "SYNTHETIC_ONLY" ? "warn" : "plain"}>{m.evidence}</Chip> },
    { key: "x", label: "Experiment", render: (m) => <code>{m.experiment_id}</code> },
  ];
  return (
    <>
      <DTable cols={cols} rows={rows} rowKey={(m) => String(m.member)} label="Methods that ran" maxHeight={240}
        empty="No method ran: this study produced no result of its own."
        onRow={(m) => { if (m.experiment_id) onOpen(m.experiment_id); }} />
      {rows.length ? <p className="foot">Select a method to open its own experiment: summary, curves, tables and exports.</p> : null}
    </>
  );
}

function NotRunTable({ not }: { not: Joint["methods_not_run"] }) {
  const cols: Col<Joint["methods_not_run"][number]>[] = [
    { key: "m", label: "#", num: true, render: (m) => String(m.member) },
    { key: "e", label: "Method", cls: "wrap", render: (m) => <>{m.label || m.engine} <span className="dim small">{m.engine}</span></> },
    { key: "s", label: "Status", render: (m) => <StatusChip status={m.status} /> },
    { key: "r", label: "Why it did not run", cls: "wrap", render: (m) => m.reason ?? <span className="dim">no reason recorded</span> },
    { key: "p", label: "Question therefore unanswered", cls: "wrap", render: (m) => m.purpose || <span className="dim">not stated</span> },
  ];
  return <DTable cols={cols} rows={not} rowKey={(m) => String(m.member)} label="Methods that did not run" maxHeight={240} />;
}

function DependencyTable({ deps }: { deps: Joint["output_dependencies"] }) {
  const cols: Col<Joint["output_dependencies"][number]>[] = [
    { key: "f", label: "From", cls: "wrap", render: (d) => <>{d.from_engine} <span className="dim small">#{d.from_member}</span></> },
    { key: "p", label: "Port", render: (d) => <code>{d.port}</code> },
    { key: "t", label: "To", cls: "wrap", render: (d) => <>{d.to_engine} <span className="dim small">#{d.to_member}</span></> },
    { key: "d", label: "Edge", render: (d) => <Chip>{d.declared ? "declared" : "inferred"}</Chip> },
    { key: "s", label: "Satisfied", render: (d) => (d.satisfied
      ? <Chip kind="snap"><Icon name="check" size={11} />yes</Chip>
      : <Chip kind="bad"><Icon name="block" size={11} />no</Chip>) },
  ];
  return <DTable cols={cols} rows={deps} rowKey={(d) => `${d.from_member}-${d.to_member}-${d.port}`}
    label="Output dependencies" maxHeight={240} />;
}

function ComparisonTable({ cs }: { cs: Comparison[] }) {
  const cols: Col<Comparison>[] = [
    { key: "m", label: "Metric", cls: "wrap", render: (c) => <>{c.metric}{c.directional ? null : <span className="dim small"> (not directional)</span>}</> },
    {
      key: "v", label: "Value per method", cls: "wrap", render: (c) => (
        <ul style={{ margin: 0, paddingLeft: 16 }}>
          {c.values.map((v) => (
            <li key={`${v.engine}:${v.experiment_id ?? ""}`}>
              {v.engine}: <strong>{fmt(v.value)}</strong>
            </li>
          ))}
        </ul>
      ),
    },
    { key: "f", label: "Families", cls: "wrap", render: (c) => <>{c.families.map((f) => <Chip key={f}>{f}</Chip>)}</> },
    { key: "k", label: "Verdict", render: (c) => <Verdict v={c.verdict} /> },
    { key: "n", label: "Note", cls: "wrap", render: (c) => c.note },
  ];
  return <DTable cols={cols} rows={cs} rowKey={(c) => c.metric} label="Comparable metrics" maxHeight={320} />;
}

function StudyView({ study }: { study: Study }) {
  const j = study.joint;
  const [open, setOpen] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const doExport = (name: string, text: string, type: string) => setExportError(save(name, text, type));

  return (
    <div>
      <p style={{ margin: "4px 0", fontWeight: 700, fontSize: 14 }}>{study.name}</p>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        <Chip kind="warn">{TOKEN}</Chip>
        <Chip kind="plain">{j.methods_run.length} ran</Chip>
        <Chip kind={j.methods_not_run.length ? "warn" : "plain"}>{j.methods_not_run.length} did not run</Chip>
        <span className="dim small"><code>{study.study_id}</code> · {stamp(study.created_at_utc)} · preset{" "}
          <code>{study.preset_id ?? "none"}</code> · revision <code>{study.code_revision}</code></span>
      </div>
      <p className="dim small">Joint report {j.version || "(unversioned)"}. A study is a record of research on the data
        named below; it is not a validated result and says nothing about EGX securities.</p>

      <Section title={`Which methods ran, and which did not`}>
        {j.methods_not_run.length ? (
          <Note tone="warn" icon="warn">
            <strong>{j.methods_not_run.length} of {j.methods_run.length + j.methods_not_run.length} methods did not
              run.</strong> Their questions are unanswered by this study. Nothing on this screen is evidence for them, and
            the list below gives the reason for each one.
          </Note>
        ) : <Note tone="good" icon="check">Every member of this preset ran.</Note>}
        <SubHead>Ran ({j.methods_run.length})</SubHead>
        <RanTable run={j.methods_run} onOpen={setOpen} />
        <SubHead>Did not run ({j.methods_not_run.length})</SubHead>
        {j.methods_not_run.length ? <NotRunTable not={j.methods_not_run} />
          : <p className="dim small">No member was refused, failed or skipped.</p>}
      </Section>

      {open ? (
        <Section title="The selected method's own experiment">
          <DetailBox id={open} />
        </Section>
      ) : null}

      <PanelBlock j={j} />

      <Section title="Output dependencies">
        <p className="dim small">A method may consume an earlier method&rsquo;s named output. An edge the server inferred
          from a <code>produces</code>/<code>requires</code> pair is marked as inferred.</p>
        {j.output_dependencies.length
          ? <DependencyTable deps={j.output_dependencies} />
          : <p className="dim small">No method in this study consumes another&rsquo;s output: every member ran on the
            panel alone.</p>}
      </Section>

      <Section title="Comparable metrics" label="Comparisons">
        <p className="dim small">Only metrics the engines themselves declare comparable are shown. Every value below is the
          method&rsquo;s own measurement; the methods are not ranked, and no single figure stands in for them.</p>
        {j.comparisons.length ? <ComparisonTable cs={j.comparisons} /> : (
          <p className="dim small">Nothing is comparable in this study: the methods that ran share no metric with the same
            meaning and units, or fewer than two of them reported one.</p>
        )}
      </Section>

      <Section title="Correlated evidence: these are not independent">
        {j.correlated_evidence.length ? (
          <ul className="points">
            {j.correlated_evidence.map((c, i) => (
              <li key={i}>
                <span style={{ display: "inline-flex", gap: 4, flexWrap: "wrap", marginRight: 6 }}>
                  {c.engines.map((e) => <Chip key={e} kind="warn">{e}</Chip>)}
                </span>
                {c.reason}
              </li>
            ))}
          </ul>
        ) : <p className="dim small">No two members share a method family or a declared dependency: the server reports no
          correlated pair.</p>}
      </Section>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 16, marginTop: 12 }}>
        <section aria-label="Supported conclusions">
          <SubHead>What this study supports ({j.supported_conclusions.length})</SubHead>
          <Points items={j.supported_conclusions} empty="Nothing: this study supports no conclusion from the rules it applies." />
        </section>
        <section aria-label="Unanswered questions">
          <SubHead>What it leaves unanswered ({j.unanswered_questions.length})</SubHead>
          <Points items={j.unanswered_questions} empty="No question was left open by the rules this study applies." />
        </section>
      </div>

      <Section title="Evidence states of the methods that ran">
        {Object.keys(j.evidence_states).length ? (
          <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
            {Object.entries(j.evidence_states).map(([k, n]) => (
              <Chip key={k} kind={k === "SYNTHETIC_ONLY" ? "warn" : "plain"}>{k}: {n} method{n === 1 ? "" : "s"}</Chip>
            ))}
          </div>
        ) : <p className="dim small">No member ran, so no evidence state applies.</p>}
        <p className="dim small">Each state is a separate claim and none implies the next; nothing here reaches investment
          validation.</p>
      </Section>

      <details style={{ marginTop: 10 }}>
        <summary>Shared assumptions of this study</summary>
        <div className="inner">
          <p className="dim small">{j.shared_assumptions?.note ?? "not recorded"}</p>
          <dl className="kv-t">
            <dt>Preset seed</dt><dd>{fmt(j.shared_assumptions?.preset_seed)}</dd>
            {Object.entries(j.shared_assumptions?.costs ?? {}).map(([k, v]) => (
              <Fragment key={k}><dt>{k}</dt><dd>{fmt(v)}</dd></Fragment>
            ))}
          </dl>
          {j.shared_assumptions?.costs ? null : <p className="dim small">No cost assumptions were recorded for this preset.</p>}
        </div>
      </details>

      <details style={{ marginTop: 6 }}>
        <summary>Rules this report follows ({j.rules.length})</summary>
        <div className="inner"><ul className="points">{j.rules.map((r, i) => <li key={i}>{r}</li>)}</ul></div>
      </details>

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10 }}>
        <button type="button" className="btn" onClick={() => doExport(`${study.study_id}_joint.json`, JSON.stringify(j, null, 2), "application/json")}>
          Export the joint report (JSON)</button>
        <button type="button" className="btn" disabled={!j.comparisons.length}
          onClick={() => doExport(`${study.study_id}_comparisons.csv`, comparisonsCsv(j.comparisons), "text/csv")}>
          Export the comparisons (CSV)</button>
      </div>
      {exportError ? <p role="alert" className="dim">The file could not be prepared here: {exportError}</p> : null}
      <p className="foot">Both files are generated in this page from the report already on screen: nothing is fetched
        again and no new record is written.</p>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ reading a study
function StudyBox({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["quant-study", id], queryFn: () => api.quantStudy(id) });
  if (q.isLoading) return <TLoading what="Loading the study" />;
  if (q.error || !q.data) return <TError error={q.error} />;
  return (
    <>
      {q.isFetching ? <p className="dim small" role="status" aria-live="polite">Refreshing the study…</p> : null}
      <StudyView study={q.data.data.study} />
    </>
  );
}

// ------------------------------------------------------------------------------------------------ running a preset
function RunStudy({ presetId, label, count, onRan }: {
  presetId: string; label: string; count: number; onRan: (id: string) => void;
}) {
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [result, setResult] = useState<Outcome>(null);
  const m = useMutation({
    mutationFn: (b: S.QuantStudyBody) => api.quantStudyRun(b),
    onSuccess: (r) => {
      setResult(r.data);
      void qc.invalidateQueries({ queryKey: ["quant-studies"] });
      void qc.invalidateQueries({ queryKey: ["quant-experiments"] });
      if (r.data.study_id) onRan(r.data.study_id);
    },
    onError: (e) => setResult(failure(e)),
    onSettled: () => setConfirming(false),
  });
  return (
    <div>
      <button type="button" className="btn primary" disabled={m.isPending || confirming} onClick={() => { setResult(null); setConfirming(true); }}>
        {m.isPending ? "Running the study…" : "Run this study"}
      </button>
      {m.isPending ? <div style={{ marginTop: 6 }}><TLoading what={`Running ${count} method${count === 1 ? "" : "s"}`} /></div> : null}
      {confirming && !m.isPending ? (
        <div className="note" role="group" aria-label="Confirm: run study" style={{ marginTop: 6 }}>
          <div>
            <div>Run <strong>{label}</strong> ({count} method{count === 1 ? "" : "s"})?</div>
            <div className="dim">Every member becomes its own recorded experiment and one joint report is added to the
              separate quant register ({TOKEN}). Places no order and feeds no report. Nothing is sent until you confirm.</div>
            <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
              <button type="button" className="btn primary" onClick={() => m.mutate({ preset_id: presetId, confirm: TOKEN })}>
                Confirm run</button>
              <button type="button" className="btn" onClick={() => setConfirming(false)}>Cancel</button>
            </div>
          </div>
        </div>
      ) : null}
      <Result r={result} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ building a study
interface Compat { engine: Engine; missing: string[]; optionalMissing: string[]; panelOk: boolean; assetsOk: boolean }

/** Which selected methods could actually run, computed from the engines' own declared ports and accepted data sources.
 *  It decides what to WARN about, never what to hide: an incompatible method stays on screen with its reason. */
export function compatibility(engines: Engine[], kind: string, nAssets: number | null): Compat[] {
  const producers = new Map<string, string[]>();
  for (const e of engines) for (const p of e.produces) producers.set(p, [...(producers.get(p) ?? []), e.name]);
  const fed = (p: string, self: string) => (producers.get(p) ?? []).some((n) => n !== self);
  return engines.map((e) => ({
    engine: e,
    missing: e.requires.filter((p) => !fed(p, e.name)),
    optionalMissing: e.optional_requires.filter((p) => !fed(p, e.name)),
    panelOk: e.panel_kinds.includes(kind),
    assetsOk: kind !== "synthetic" || nAssets === null || nAssets >= e.min_assets,
  }));
}

function StudyBuilder({ data, onSaved, onRan }: {
  data: Engines; onSaved: (id: string, name: string) => void; onRan: (id: string) => void;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [kind, setKind] = useState(data.available_panels[0] ?? "synthetic");
  const [synth, setSynth] = useState<Record<string, string>>(() => Object.fromEntries(SYNTH_FIELDS.map((f) => [f.name, f.initial])));
  const [isins, setIsins] = useState("");
  const [on, setOn] = useState<Record<string, boolean>>({});
  const [vals, setVals] = useState<Record<string, Record<string, Raw>>>(() =>
    Object.fromEntries(data.engines.map((e) => [e.name, Object.fromEntries(e.params.map((p) => [p.name, initial(p)]))])));
  const [seeds, setSeeds] = useState<Record<string, string>>({});
  const [costs, setCosts] = useState<Record<string, string>>(() =>
    Object.fromEntries(data.cost_fields.filter((c) => c.name !== "fee_profile")
      .map((c) => [c.name, c.default == null ? "" : String(c.default)])));
  const [seed, setSeed] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [body, setBody] = useState<S.QuantPresetBody | null>(null);
  const [saved, setSaved] = useState<{ id: string; name: string; new: boolean; sig: string } | null>(null);
  const [result, setResult] = useState<Outcome>(null);
  const builtSig = useRef("");

  const chosen = data.engines.filter((e) => on[e.name]);
  const assetsRaw = optionalNumber("Assets", synth.n_assets ?? "");
  const nAssets = "value" in assetsRaw ? (assetsRaw.value ?? null) : null;
  const compat = compatibility(chosen, kind, kind === "synthetic" ? nAssets : null);
  const blocked = compat.filter((c) => c.missing.length || !c.panelOk || !c.assetsOk);
  const usesCosts = chosen.some((e) => e.uses_costs);
  // The selection as it stands on screen. A preset may only be run while it still describes what is shown.
  const currentSig = JSON.stringify({ name: name.trim(), description, kind, synth, isins, on, vals, seeds, costs, seed });

  const m = useMutation({
    mutationFn: (b: S.QuantPresetBody) => api.quantPresetSave(b),
    onSuccess: (r) => {
      setResult(r.data);
      void qc.invalidateQueries({ queryKey: ["quant-presets"] });
      if (r.data.preset_id) {
        setSaved({ id: r.data.preset_id, name: name.trim(), new: r.data.new !== false, sig: builtSig.current });
        onSaved(r.data.preset_id, name.trim());
      }
    },
    onError: (e) => setResult(failure(e)),
    onSettled: () => setBody(null),
  });

  const toggle = (e: Engine) => {
    const next = { ...on, [e.name]: !on[e.name] };
    setOn(next);
    setSaved(null);
    setResult(null);
  };

  const build = () => {
    setBody(null);
    setResult(null);
    setSaved(null);
    const trimmed = name.trim();
    if (!trimmed) return setProblem("Give the preset a name (1-120 characters).");
    if (!chosen.length) return setProblem("Select at least one method: a study needs 1 to 12.");
    const rpanel = buildPanel(kind, synth, isins);
    if ("error" in rpanel) return setProblem(rpanel.error);
    const members: S.QuantPresetBody["members"] = [];
    for (const e of chosen) {
      const rp = parseParams(e.params, vals[e.name] ?? {});
      if ("error" in rp) return setProblem(`${e.title}: ${rp.error}`);
      const rs = optionalNumber(`${e.title} seed`, seeds[e.name] ?? "");
      if ("error" in rs) return setProblem(rs.error);
      members.push({ engine: e.name, params: rp.value, seed: rs.value ?? null });
    }
    const rs = optionalNumber("Study seed", seed);
    if ("error" in rs) return setProblem(rs.error);
    let costBody: Record<string, number> | null = null;
    if (usesCosts) {
      costBody = {};
      for (const [k, raw] of Object.entries(costs)) {
        const r = optionalNumber(k, raw);
        if ("error" in r) return setProblem(r.error);
        if (r.value !== undefined) costBody[k] = r.value;
      }
    }
    setProblem(null);
    const b: S.QuantPresetBody = {
      name: trimmed, description, panel: rpanel.panel, members, feeds: [], costs: costBody, seed: rs.value ?? null,
      confirm: TOKEN,
    };
    builtSig.current = currentSig;
    setBody(b);
  };

  const stale = saved !== null && saved.sig !== currentSig;

  return (
    <div className="stack" style={{ gap: 8 }}>
      <label className="field">Preset name (required)
        <input type="text" value={name} maxLength={120} onChange={(e) => { setName(e.target.value); setSaved(null); }} /></label>
      <label className="field">Description (optional)
        <input type="text" value={description} maxLength={2000} onChange={(e) => setDescription(e.target.value)} /></label>

      <SubHead>Data source (one for the whole study)</SubHead>
      <label className="field">Data source
        <select value={kind} onChange={(e) => { setKind(e.target.value); setSaved(null); }}>
          {data.available_panels.map((k) => <option key={k} value={k}>{PANEL_LABEL[k] ?? k}</option>)}
        </select></label>
      {kind === "synthetic" ? (
        <>
          <div className="grid3">
            {SYNTH_FIELDS.filter((f) => f.required).map((f) => (
              <label className="field" key={f.name}>{f.label}
                <input type="number" step="any" value={synth[f.name] ?? ""} onChange={(e) => setSynth({ ...synth, [f.name]: e.target.value })} /></label>
            ))}
          </div>
          <details>
            <summary>More synthetic settings (empty: the server&rsquo;s default)</summary>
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
          <textarea rows={3} value={isins} onChange={(e) => { setIsins(e.target.value); setSaved(null); }} /></label>
      ) : null}
      {kind === "demo" ? <p className="dim small">Uses the DEMO securities of this home (fictional prices).</p> : null}
      {kind === "none" ? <p className="dim small">HYPOTHETICAL INPUTS: your stated parameters, not market quotes.</p> : null}

      <SubHead>Methods ({chosen.length} of {data.engines.length} selected, at most {MAX_MEMBERS})</SubHead>
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        {data.engines.map((e) => {
          const c = compat.find((x) => x.engine.name === e.name);
          const isOn = !!on[e.name];
          const canAdd = isOn || chosen.length < MAX_MEMBERS;
          return (
            <div key={e.name} style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
              <input type="checkbox" id={`q-member-${e.name}`} checked={isOn} disabled={!canAdd} onChange={() => toggle(e)}
                aria-describedby={`q-member-${e.name}-what`} />
              <div style={{ minWidth: 0 }}>
                <label htmlFor={`q-member-${e.name}`} style={{ fontWeight: 600 }}>{e.title}</label>{" "}
                <span className="dim small">{e.name} · {e.family}</span>
                <div id={`q-member-${e.name}-what`} className="dim small">{e.purpose || e.summary}</div>
                {isOn && c ? (
                  <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 2 }}>
                    <Chip kind={e.evidence === "SYNTHETIC_ONLY" ? "warn" : "plain"}>{e.evidence}</Chip>
                    {e.requires.length ? <Ports label="requires" ports={e.requires} tone={c.missing.length ? "bad" : "snap"} /> : null}
                    {e.optional_requires.length ? <Ports label="optional" ports={e.optional_requires} tone="plain" /> : null}
                    {e.produces.length ? <Ports label="produces" ports={e.produces} tone="plain" /> : null}
                  </div>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>

      <SubHead>Can these run together?</SubHead>
      {!chosen.length ? <p className="dim small">Select methods above to see what they need from each other.</p> : (
        <>
          {blocked.length ? (
            <Note tone="bad" icon="block">
              <strong>{blocked.length} of {chosen.length} selected methods cannot run as the study stands.</strong> They stay
              in the preset and the study will record them as not run, but do not expect a result from them.
              <ul className="points">
                {blocked.map((c) => (
                  <li key={c.engine.name}>
                    <strong>{c.engine.title}</strong>:{" "}
                    {c.missing.length ? <>nothing selected produces <code>{c.missing.join(", ")}</code>, which it requires. </> : null}
                    {!c.panelOk ? <>it does not accept the {PANEL_LABEL[kind] ?? kind} data source (it accepts{" "}
                      {c.engine.panel_kinds.map((k) => PANEL_LABEL[k] ?? k).join(", ")}). </> : null}
                    {!c.assetsOk ? <>it needs at least {c.engine.min_assets} assets and the panel has {fmt(nAssets)}. </> : null}
                  </li>
                ))}
              </ul>
            </Note>
          ) : <Note tone="good" icon="check">Every selected method can run: each required port is produced by another
            selected method and each accepts this data source.</Note>}
          {compat.some((c) => c.optionalMissing.length) ? (
            <p className="dim small">Optional inputs not supplied by this selection:{" "}
              {compat.flatMap((c) => c.optionalMissing.map((p) => `${c.engine.name} ${p}`)).join(", ")}. Those methods fall
              back to their own internal estimate, which the joint report records.</p>
          ) : null}
        </>
      )}

      {chosen.length ? (
        <>
          <SubHead>Parameters, one form per method</SubHead>
          {chosen.map((e) => (
            <section key={e.name} aria-label={`Parameters for ${e.title}`}>
              <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                <strong>{e.title}</strong><Chip>{e.family}</Chip>
                <span className="dim small">{e.purpose || e.summary}</span>
              </div>
              {e.timing ? <p className="dim small">Timing: {e.timing}</p> : null}
              <ParamGrid params={e.params} vals={vals[e.name] ?? {}} onChange={(n, v) => setVals({ ...vals, [e.name]: { ...(vals[e.name] ?? {}), [n]: v } })} />
              <label className="field" style={{ maxWidth: 220 }}>{e.title} seed (empty: the study seed)
                <input type="number" step={1} value={seeds[e.name] ?? ""} onChange={(ev) => setSeeds({ ...seeds, [e.name]: ev.target.value })} /></label>
              <details>
                <summary>Limitations ({e.limitations.length})</summary>
                <div className="inner"><ul className="points">{e.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul></div>
              </details>
            </section>
          ))}
        </>
      ) : null}

      {usesCosts ? (
        <>
          <SubHead>Cost assumptions (shared by every member)</SubHead>
          <p className="dim small">Fee profile: owner-flat-egp2, modeled fees (EGP 2 per executed order; not a verified
            all-in fee). Everything below is an assumption you state, not a market term.</p>
          <div className="grid3">
            {data.cost_fields.filter((c) => c.name !== "fee_profile").map((c) => (
              <div key={c.name}>
                <label className="field">{c.name} {HYPOTHETICAL_COSTS.has(c.name) ? "(HYPOTHETICAL)" : "(ASSUMPTION)"}
                  <input type="number" min={0} step="any" value={costs[c.name] ?? ""} onChange={(e) => setCosts({ ...costs, [c.name]: e.target.value })} /></label>
                <span className="dim small">{c.help}</span>
              </div>
            ))}
          </div>
        </>
      ) : null}

      <label className="field" style={{ maxWidth: 220 }}>Study seed (empty: none)
        <input type="number" step={1} value={seed} onChange={(e) => setSeed(e.target.value)} /></label>

      {problem ? <p role="alert" className="dim">{problem}</p> : null}
      <div>
        <button type="button" className="btn primary" disabled={m.isPending} onClick={build}>Save preset</button>
      </div>

      {body && !m.isPending ? (
        <div className="note" role="group" aria-label="Confirm: save preset">
          <div>
            <div>Save <strong>{body.name}</strong> with {body.members.length} method{body.members.length === 1 ? "" : "s"} as a
              preset?</div>
            <div className="dim">A preset is data — the data source, the methods, their parameters and seeds. Nothing
              executable is stored and no method runs ({TOKEN}). Nothing is sent until you confirm.</div>
            <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
              <button type="button" className="btn primary" onClick={() => m.mutate(body)}>Confirm save</button>
              <button type="button" className="btn" onClick={() => setBody(null)}>Cancel</button>
            </div>
          </div>
        </div>
      ) : null}
      <Result r={result} />

      {saved ? (
        <div className="note good" role="status">
          <Icon name="check" size={14} />
          <div>
            <div>{saved.new ? "Preset saved" : "Preset already saved (the same selection)"}: <code>{saved.id}</code></div>
            <div className="dim">{saved.new ? "New preset."
              : "This exact selection was already stored; the record was not duplicated."}</div>
          </div>
        </div>
      ) : null}
      {stale ? (
        <Note tone="warn" icon="warn">The selection has changed since it was saved. Save again before running, so the
          study you run is the one on this screen.</Note>
      ) : null}

      {saved ? (
        <>
          <SubHead>Run it</SubHead>
          <RunStudy presetId={saved.id} label={saved.name} count={chosen.length} onRan={onRan} />
        </>
      ) : (
        <p className="dim small">Save the preset first, then run it. A study always runs a saved preset, so the record
          names exactly the selection that produced it.</p>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ presets and studies
function PresetBox({ preset, onRan }: { preset: Preset; onRan: (id: string) => void }) {
  const cols: Col<Preset["members"][number]>[] = [
    { key: "e", label: "Method", render: (m) => <>{m.label || m.engine} <span className="dim small">{m.engine}</span></> },
    { key: "s", label: "Member seed", num: true, render: (m) => fmt(m.seed) },
    { key: "p", label: "Parameters", cls: "wrap", render: (m) => <code style={{ wordBreak: "break-all" }}>{JSON.stringify(m.params)}</code> },
  ];
  return (
    <div>
      <p style={{ margin: "4px 0", fontWeight: 700, fontSize: 14 }}>{preset.name}</p>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
        <Chip>{preset.members.length} method{preset.members.length === 1 ? "" : "s"}</Chip>
        <Chip kind="stage">{PANEL_LABEL[String(preset.panel.kind ?? "none")] ?? String(preset.panel.kind ?? "none")}</Chip>
        <span className="dim small"><code>{preset.preset_id}</code> · {stamp(preset.created_at_utc)}</span>
      </div>
      {preset.description ? <p className="dim small">{preset.description}</p> : null}
      <SubHead>Methods in this preset</SubHead>
      <DTable cols={cols} rows={preset.members} rowKey={(m) => m.engine} label="Methods in this preset" maxHeight={200} />
      <p className="foot">Feeds: {preset.feeds.length
        ? preset.feeds.map((f) => `${String(f.from)} → ${String(f.to)} on ${String(f.port)}`).join("; ")
        : "none declared (the server infers any edge a produces port implies)"}. Study seed: {fmt(preset.seed)}.
        Costs: {preset.costs ? Object.keys(preset.costs).join(", ") || "none" : "none"}.</p>
      <RunStudy presetId={preset.preset_id} label={preset.name} count={preset.members.length} onRan={onRan} />
    </div>
  );
}

function StudyList({ rows, selected, onSelect }: { rows: StudyRow[]; selected?: string; onSelect: (id: string) => void }) {
  const cols: Col<StudyRow>[] = [
    { key: "n", label: "Study", cls: "wrap", render: (r) => <>{r.name} <span className="dim small"><code>{r.study_id}</code></span></> },
    { key: "c", label: "Created", render: (r) => stamp(r.created_at_utc) },
    { key: "r", label: "Ran", num: true, render: (r) => String(r.n_run) },
    { key: "x", label: "Did not run", num: true, render: (r) => (r.n_not_run
      ? <Chip kind="warn">{r.n_not_run}</Chip> : <span>0</span>) },
    { key: "p", label: "Panel", render: (r) => (r.panel_consistent === false
      ? <Chip kind="bad"><Icon name="warn" size={11} />different panels</Chip>
      : r.panel_consistent === true ? <Chip kind="snap">one panel</Chip> : <span className="dim">not recorded</span>) },
  ];
  return <DTable cols={cols} rows={rows} rowKey={(r) => r.study_id} onRow={(r) => onSelect(r.study_id)} selected={selected}
    label="Saved studies" maxHeight={220} empty="No study has been run yet." />;
}

// ------------------------------------------------------------------------------------------------ the lab
export function ResearchLab({ data }: { data: Engines }) {
  const pq = useQuery({ queryKey: ["quant-presets"], queryFn: api.quantPresets });
  const sq = useQuery({ queryKey: ["quant-studies"], queryFn: api.quantStudies });
  const [presetId, setPresetId] = useState<string | undefined>(undefined);
  const [studyId, setStudyId] = useState<string | undefined>(undefined);
  const presets = pq.data?.data.presets ?? [];
  const studies = sq.data?.data.studies ?? [];
  const preset = presets.find((p) => p.preset_id === presetId);

  const presetCols: Col<Preset>[] = [
    { key: "n", label: "Preset", cls: "wrap", render: (p) => <>{p.name} <span className="dim small"><code>{p.preset_id}</code></span></> },
    { key: "m", label: "Methods", num: true, render: (p) => String(p.members.length) },
    { key: "d", label: "Data", render: (p) => <Chip kind="stage">{String(p.panel.kind ?? "none")}</Chip> },
    { key: "c", label: "Created", render: (p) => stamp(p.created_at_utc) },
  ];

  return (
    <div>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", margin: "8px 0" }}>
        <MetaChip meta={pq.data?.meta} />
        <Chip kind="warn">{TOKEN}</Chip>
        <span className="dim small">{presets.length} preset{presets.length === 1 ? "" : "s"} · {studies.length} stud
          {studies.length === 1 ? "y" : "ies"}</span>
      </div>
      <Note tone="warn" icon="warn">{LAB_NOTE}</Note>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(360px, 1fr))", gap: 16, alignItems: "start", marginTop: 10 }}>
        <div>
          <h4>Build a study</h4>
          <StudyBuilder data={data} onSaved={(id) => { setPresetId(id); void pq.refetch(); }}
            onRan={(id) => { setStudyId(id); void sq.refetch(); }} />
        </div>
        <div>
          <h4>Saved presets</h4>
          {pq.isLoading ? <TLoading what="Loading the presets" /> : pq.error || !pq.data ? <TError error={pq.error} /> : (
            <>
              {presets.length ? (
                <DTable cols={presetCols} rows={presets} rowKey={(p) => p.preset_id} onRow={(p) => setPresetId(p.preset_id)}
                  selected={presetId} label="Saved presets" maxHeight={220} />
              ) : <TEmpty title="No preset has been saved yet">Build a selection on the left, name it and save it. A saved
                preset can be reopened and re-run at any time.</TEmpty>}
              {pq.isFetching ? <p className="dim small" role="status" aria-live="polite">Refreshing the presets…</p> : null}
              {preset ? (
                <>
                  <h4>Preset</h4>
                  <PresetBox preset={preset} onRan={(id) => { setStudyId(id); void sq.refetch(); }} />
                </>
              ) : presets.length ? <p className="dim small">Select a preset to see its methods and run it.</p> : null}
            </>
          )}

          <h4 style={{ marginTop: 16 }}>Studies</h4>
          {sq.isLoading ? <TLoading what="Loading the studies" /> : sq.error || !sq.data ? <TError error={sq.error} /> : (
            <>
              {studies.length ? (
                <StudyList rows={studies} selected={studyId} onSelect={setStudyId} />
              ) : <TEmpty title="No study has been run yet">A study runs a saved preset and adds a joint report: which
                methods ran, which refused, what they shared and where they agree.</TEmpty>}
              {sq.isFetching ? <p className="dim small" role="status" aria-live="polite">Refreshing the studies…</p> : null}
            </>
          )}
        </div>
      </div>
      {studyId ? (
        <div style={{ marginTop: 16 }}>
          <h4>The joint analysis</h4>
          <StudyBox id={studyId} />
        </div>
      ) : studies.length ? <p className="dim" style={{ marginTop: 12 }}>Select a study to read its joint analysis.</p> : null}
    </div>
  );
}
