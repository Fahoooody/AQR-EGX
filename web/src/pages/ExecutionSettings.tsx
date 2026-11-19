// Execution scenario & trading-rule profiles (T-100): dated SCENARIO / FIXTURE assumptions covering half-spread,
// slippage, market impact (sqrt and linear), cash reserve %, minimum trade EGP, settlement days (T+N), and linked fee profile.
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type FormEvent, type RefObject } from "react";
import { api } from "../api";
import type { ExecutionProfileBody, TExecutionProfiles } from "../schemas";
import { ErrorBox, Loading, Note, Pill, Section } from "../ui";

type ExecProfile = TExecutionProfiles["profiles"][number];

const SAVE_KEY = ["execution-profile-save"];
const DECIMAL = /^\d+(?:\.\d+)?$/;
const HOME_PREFIX = "home-exec-";

interface ExecDraft {
  suffix: string;
  label: string;
  basis: "SCENARIO" | "FIXTURE";
  effectiveFrom: string;
  feeProfile: string;
  halfSpreadBps: string;
  slippageBps: string;
  impactBps: string;
  linearImpactBps: string;
  cashReservePct: string;
  minTradeEgp: string;
  settlementDays: string;
}

export const BLANK_EXEC_DRAFT: ExecDraft = {
  suffix: "",
  label: "",
  basis: "SCENARIO",
  effectiveFrom: "2026-11-19",
  feeProfile: "owner-flat-egp2",
  halfSpreadBps: "10",
  slippageBps: "5",
  impactBps: "25",
  linearImpactBps: "0",
  cashReservePct: "5",
  minTradeEgp: "500",
  settlementDays: "2",
};

export function draftFromExecutionProfile(p: ExecProfile): ExecDraft {
  return {
    suffix: p.profile_id.startsWith(HOME_PREFIX) ? p.profile_id.slice(HOME_PREFIX.length) : `${p.profile_id}-copy`,
    label: p.label.replace(/^(SCENARIO|FIXTURE):\s*/i, ""),
    basis: p.basis === "FIXTURE" ? "FIXTURE" : "SCENARIO",
    effectiveFrom: p.effective_from,
    feeProfile: p.fee_profile,
    halfSpreadBps: p.half_spread_bps,
    slippageBps: p.slippage_bps,
    impactBps: p.impact_bps_at_full_volume,
    linearImpactBps: p.linear_impact_bps,
    cashReservePct: p.cash_reserve_pct,
    minTradeEgp: p.min_trade_egp,
    settlementDays: String(p.settlement_days),
  };
}

export function buildExecutionBody(d: ExecDraft): { body: ExecutionProfileBody } | { refusal: string } {
  const suffix = d.suffix.trim();
  const profileId = `${HOME_PREFIX}${suffix}`;
  if (!/^[a-z0-9][a-z0-9.-]{0,41}$/.test(suffix)) {
    return {
      refusal: `Name the scenario after "${HOME_PREFIX}" using lowercase letters, digits, '.' or '-' (1..42 characters).`,
    };
  }
  const label = d.label.trim();
  if (!label || label.length > 200) {
    return { refusal: "Describe the execution scenario in the label (1..200 characters)." };
  }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(d.effectiveFrom.trim())) {
    return { refusal: "Choose a valid effective date (YYYY-MM-DD)." };
  }
  const feeProfile = d.feeProfile.trim();
  if (!feeProfile) {
    return { refusal: "Specify a linked fee_profile ID (e.g. owner-flat-egp2)." };
  }
  const numFields: [keyof ExecDraft, string][] = [
    ["halfSpreadBps", "Half-spread (bps)"],
    ["slippageBps", "Slippage (bps)"],
    ["impactBps", "Sqrt market impact at 100% ADV (bps)"],
    ["linearImpactBps", "Linear impact (bps)"],
    ["cashReservePct", "Cash reserve (%)"],
    ["minTradeEgp", "Minimum trade (EGP)"],
  ];
  for (const [k, name] of numFields) {
    const raw = String(d[k]).trim();
    if (!DECIMAL.test(raw)) return { refusal: `${name} must be a non-negative decimal number.` };
  }
  if (Number(d.cashReservePct) >= 100) {
    return { refusal: "Cash reserve (%) must be strictly below 100%." };
  }
  const sett = d.settlementDays.trim();
  if (!/^[0-5]$/.test(sett)) {
    return { refusal: "Settlement days (T+N) must be a whole integer between 0 and 5." };
  }
  return {
    body: {
      profile_id: profileId,
      label,
      basis: d.basis,
      effective_from: d.effectiveFrom.trim(),
      fee_profile: feeProfile,
      half_spread_bps: d.halfSpreadBps.trim(),
      slippage_bps: d.slippageBps.trim(),
      impact_bps_at_full_volume: d.impactBps.trim(),
      linear_impact_bps: d.linearImpactBps.trim(),
      cash_reserve_pct: d.cashReservePct.trim(),
      min_trade_egp: d.minTradeEgp.trim(),
      settlement_days: Number(sett),
    },
  };
}

function ExecProfileCard({
  p,
  isDefault,
  onEdit,
  busy,
}: {
  p: ExecProfile;
  isDefault: boolean;
  onEdit?: (p: ExecProfile) => void;
  busy: boolean;
}) {
  const pillTone = p.basis === "FIXTURE" ? "warn" : "info";
  return (
    <article className="card stack" style={{ gap: 8 }} aria-label={`Execution scenario ${p.profile_id}`}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
        <div className="stack" style={{ gap: 2, minWidth: 0 }}>
          <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <strong className="mono">{p.profile_id}</strong>
            <Pill tone={pillTone}>{p.basis}</Pill>
            <Pill tone="neutral">{p.source === "home" ? `Home v${p.versions ?? p.version}` : `Shipped v${p.version}`}</Pill>
            {isDefault ? <Pill tone="good">Default scenario</Pill> : null}
          </div>
          <span className="small">{p.label}</span>
        </div>
        {onEdit ? (
          <button type="button" className="btn" disabled={busy} onClick={() => onEdit(p)}>
            {p.source === "home" ? "Edit / new version" : "Copy to home-exec-*"}
          </button>
        ) : null}
      </div>

      <dl className="grid3 small" style={{ margin: 0, gap: 6 }}>
        <div><dt className="dim">Half-spread</dt><dd className="mono">{p.half_spread_bps} bps</dd></div>
        <div><dt className="dim">Slippage</dt><dd className="mono">{p.slippage_bps} bps</dd></div>
        <div><dt className="dim">Impact (sqrt / linear @ 100% ADV)</dt><dd className="mono">{p.impact_bps_at_full_volume} / {p.linear_impact_bps} bps</dd></div>
        <div><dt className="dim">Cash reserve / Min order</dt><dd className="mono">{p.cash_reserve_pct}% / EGP {p.min_trade_egp}</dd></div>
        <div><dt className="dim">Settlement / Effective from</dt><dd className="mono">T+{p.settlement_days} · {p.effective_from}</dd></div>
        <div><dt className="dim">Linked fee profile</dt><dd className="mono">{p.fee_profile}</dd></div>
      </dl>

      <div className="tiny dim" style={{ overflowWrap: "anywhere" }}>
        Result identity: <code className="mono">{p.identity}</code> · {p.provenance}
      </div>
    </article>
  );
}

function ExecutionForm({
  draft,
  setDraft,
  homeId,
  formRef,
  loaded,
}: {
  draft: ExecDraft;
  setDraft: (fn: (prev: ExecDraft) => ExecDraft) => void;
  homeId: string | undefined;
  formRef: RefObject<HTMLFormElement | null>;
  loaded: number;
}) {
  const qc = useQueryClient();
  const [answer, setAnswer] = useState<{ ok: boolean; message: string; effect: string } | null>(null);
  const save = useMutation({
    mutationKey: SAVE_KEY,
    mutationFn: (body: ExecutionProfileBody) => api.saveExecutionProfile(body, homeId ?? ""),
    onMutate: () => setAnswer(null),
    onSuccess: (r) => {
      setAnswer(r.data);
      if (r.data.ok) void qc.invalidateQueries({ queryKey: ["execution-profiles"] });
    },
  });
  const { reset } = save;
  useEffect(() => { setAnswer(null); reset(); }, [loaded, reset]);

  const built = buildExecutionBody(draft);
  const canSend = "body" in built && !!homeId && !save.isPending;
  const set = (k: keyof ExecDraft) => (e: { target: { value: string } }) => {
    const v = e.target.value;
    setDraft((prev) => ({ ...prev, [k]: v }));
    setAnswer(null);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (canSend && "body" in built) save.mutate(built.body);
  };
  const errId = useId();

  return (
    <form ref={formRef} className="card stack" style={{ gap: 8 }} aria-label="Save an execution scenario for this home" onSubmit={submit}>
      <h3 style={{ margin: 0 }}>Save an execution scenario ({HOME_PREFIX}*)</h3>
      <p className="small" style={{ margin: 0 }}>
        Quant panel simulators directly apply <strong>fee_profile</strong>, <strong>half-spread</strong>,{" "}
        <strong>slippage</strong>, and <strong>sqrt impact</strong>; <strong>linear impact</strong>,{" "}
        <strong>cash reserve %</strong>, <strong>minimum order EGP</strong>, <strong>T+N settlement</strong>, and{" "}
        <strong>effective_from</strong> are pinned onto the immutable scenario identity as metadata only (panel simulators do not enforce them yet).
      </p>
      <fieldset className="stack" disabled={save.isPending} style={{ gap: 8, border: 0, padding: 0, margin: 0, minWidth: 0 }}>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
          <label className="field">
            Scenario name (after {HOME_PREFIX})
            <input value={draft.suffix} maxLength={42} spellCheck={false} autoCapitalize="off" placeholder="bluechip"
              onChange={set("suffix")} />
          </label>
          <label className="field">
            Basis
            <select value={draft.basis} onChange={set("basis")}>
              <option value="SCENARIO">SCENARIO (what-if assumption)</option>
              <option value="FIXTURE">FIXTURE (synthetic test fixture)</option>
            </select>
          </label>
          <label className="field">
            Effective from
            <input type="date" value={draft.effectiveFrom} onChange={set("effectiveFrom")} />
          </label>
        </div>

        <label className="field">
          Label
          <input value={draft.label} maxLength={200} dir="auto" placeholder="Large-cap scenario: 10 bps spread, 5 bps slippage"
            onChange={set("label")} />
        </label>

        <div className="grid3" style={{ gap: 8 }}>
          <label className="field">Half-spread (bps)<input value={draft.halfSpreadBps} inputMode="decimal" onChange={set("halfSpreadBps")} /></label>
          <label className="field">Slippage (bps)<input value={draft.slippageBps} inputMode="decimal" onChange={set("slippageBps")} /></label>
          <label className="field">Sqrt impact @ 100% ADV (bps)<input value={draft.impactBps} inputMode="decimal" onChange={set("impactBps")} /></label>
          <label className="field">Linear impact (bps)<input value={draft.linearImpactBps} inputMode="decimal" onChange={set("linearImpactBps")} /></label>
          <label className="field">Cash reserve (%)<input value={draft.cashReservePct} inputMode="decimal" onChange={set("cashReservePct")} /></label>
          <label className="field">Min order (EGP)<input value={draft.minTradeEgp} inputMode="decimal" onChange={set("minTradeEgp")} /></label>
          <label className="field">Settlement days (T+0..5)<input value={draft.settlementDays} inputMode="numeric" onChange={set("settlementDays")} /></label>
          <label className="field">Linked fee profile ID<input value={draft.feeProfile} spellCheck={false} onChange={set("feeProfile")} /></label>
        </div>
      </fieldset>

      {"refusal" in built ? <div id={errId}><Note tone="warn">{built.refusal}</Note></div> : null}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="submit" className="btn primary" disabled={!canSend} aria-describedby={"refusal" in built ? errId : undefined}>
          {save.isPending ? "Saving…" : "Save execution scenario"}
        </button>
        <button type="button" className="btn" disabled={save.isPending} onClick={() => { setDraft(() => BLANK_EXEC_DRAFT); setAnswer(null); }}>
          Reset form
        </button>
      </div>
      {save.error ? <ErrorBox error={save.error} /> : null}
      <div role="status" aria-live="polite">
        {answer?.ok ? (
          <Note tone="good">
            {answer.message}{answer.effect ? <><br /><span className="small">{answer.effect}</span></> : null}
          </Note>
        ) : null}
      </div>
      {answer && !answer.ok ? <Note tone="warn">{answer.message}</Note> : null}
    </form>
  );
}

export function ExecutionSettingsSection() {
  const q = useQuery({ queryKey: ["execution-profiles"], queryFn: () => api.executionProfiles() });
  const session = useQuery({ queryKey: ["session"], queryFn: () => api.session(), staleTime: Infinity });
  const saving = useIsMutating({ mutationKey: SAVE_KEY }) > 0;
  const [draft, setDraft] = useState<ExecDraft>(BLANK_EXEC_DRAFT);
  const [loaded, setLoaded] = useState(0);
  const formRef = useRef<HTMLFormElement | null>(null);

  const edit = (p: ExecProfile) => {
    setDraft(() => draftFromExecutionProfile(p));
    setLoaded((n) => n + 1);
    formRef.current?.scrollIntoView?.({ block: "start" });
    formRef.current?.querySelector("input")?.focus();
  };

  return (
    <Section title="Engine settings: execution & trading-rule scenarios" id="sys-execution">
      <p className="small" style={{ margin: 0 }}>
        Dated execution-cost and trading-rule scenarios (spread, slippage, impact, cash reserves, minimum trade size, and T+N
        settlement). These are scenario or fixture assumptions—never verified exchange fill guarantees—and saving a change
        appends a new version without rewriting older experiment records.
      </p>
      {q.isLoading ? (
        <Loading what="Loading execution scenarios" />
      ) : q.error || !q.data ? (
        <ErrorBox error={q.error} />
      ) : (
        <>
          <div className="stack" style={{ gap: 10 }}>
            {q.data.data.profiles.map((p) => (
              <ExecProfileCard
                key={p.profile_id}
                p={p}
                isDefault={p.profile_id === q.data.data.default_profile}
                onEdit={q.data.data.editable ? edit : undefined}
                busy={saving}
              />
            ))}
          </div>
          <Note tone="info">{q.data.data.edit_note}</Note>
          {q.data.data.editable ? (
            <ExecutionForm
              draft={draft}
              setDraft={setDraft}
              homeId={session.data?.data.home_id}
              formRef={formRef}
              loaded={loaded}
            />
          ) : null}
        </>
      )}
    </Section>
  );
}
