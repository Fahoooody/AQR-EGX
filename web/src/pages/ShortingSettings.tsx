// Opt-in competition short-selling profiles & hypothetical long-only vs short comparison (T-101).
// Real-market shorting stays blocked (UNVERIFIED_EGX_SHORT_RULES) pending Rule 7 amendment and primary broker tariffs.
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type FormEvent, type RefObject } from "react";
import { api } from "../api";
import type { ShortingProfileBody, TShortCompareOut, TShortingProfiles } from "../schemas";
import { ErrorBox, Loading, Note, Pill, Section } from "../ui";

type ShortProfile = TShortingProfiles["profiles"][number];

const SAVE_KEY = ["shorting-profile-save"];
const DECIMAL = /^\d+(?:\.\d+)?$/;
const HOME_PREFIX = "home-short-";
const STRATEGY_OPTIONS = ["pairs", "factors", "hedge"] as const;

interface ShortDraft {
  suffix: string;
  label: string;
  enabled: boolean;
  effectiveFrom: string;
  annualBorrowBps: string;
  shortRebateBps: string;
  locateFeeEgp: string;
  initialCashMarginPct: string;
  maintenanceCoveragePct: string;
  cureDays: string;
  maxShortExposurePct: string;
  maxSinglePositionPct: string;
  uptickRuleRequired: boolean;
  dividendMultiplier: string;
  eligibleStrategies: string[];
}

export const BLANK_SHORT_DRAFT: ShortDraft = {
  suffix: "",
  label: "",
  enabled: true,
  effectiveFrom: "2026-11-19",
  annualBorrowBps: "350",
  shortRebateBps: "0",
  locateFeeEgp: "25",
  initialCashMarginPct: "50",
  maintenanceCoveragePct: "140",
  cureDays: "2",
  maxShortExposurePct: "30",
  maxSinglePositionPct: "10",
  uptickRuleRequired: true,
  dividendMultiplier: "1",
  eligibleStrategies: ["pairs", "factors", "hedge"],
};

export function draftFromShortProfile(p: ShortProfile): ShortDraft {
  return {
    suffix: p.profile_id.startsWith(HOME_PREFIX) ? p.profile_id.slice(HOME_PREFIX.length) : `${p.profile_id}-copy`,
    label: p.label.replace(/^HYPOTHETICAL(?:\s+COMPETITION)?:\s*/i, ""),
    enabled: p.enabled,
    effectiveFrom: p.effective_from,
    annualBorrowBps: p.annual_borrow_bps ?? "350",
    shortRebateBps: p.short_rebate_bps_annual,
    locateFeeEgp: p.locate_fee_egp,
    initialCashMarginPct: p.initial_cash_margin_pct,
    maintenanceCoveragePct: p.maintenance_coverage_pct,
    cureDays: String(p.cure_days),
    maxShortExposurePct: p.max_short_exposure_pct,
    maxSinglePositionPct: p.max_single_position_pct,
    uptickRuleRequired: p.uptick_rule_required,
    dividendMultiplier: p.dividend_in_lieu_multiplier,
    eligibleStrategies: p.eligible_strategies.length ? [...p.eligible_strategies] : ["pairs"],
  };
}

export function buildShortBody(d: ShortDraft): { body: ShortingProfileBody } | { refusal: string } {
  const suffix = d.suffix.trim();
  const profileId = `${HOME_PREFIX}${suffix}`;
  if (!/^[a-z0-9][a-z0-9.-]{0,40}$/.test(suffix)) {
    return {
      refusal: `Name the profile after "${HOME_PREFIX}" using lowercase letters, digits, '.' or '-' (1..41 chars).`,
    };
  }
  const label = d.label.trim();
  if (!label || label.length > 200) {
    return { refusal: "Describe the shorting profile in the label (1..200 chars)." };
  }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(d.effectiveFrom.trim())) {
    return { refusal: "Choose a valid effective date (YYYY-MM-DD)." };
  }
  const nums: [keyof ShortDraft, string][] = [
    ["annualBorrowBps", "Annual borrow (bps)"],
    ["shortRebateBps", "Short rebate (bps)"],
    ["locateFeeEgp", "Locate fee (EGP)"],
    ["initialCashMarginPct", "Initial cash margin (%)"],
    ["maintenanceCoveragePct", "Maintenance coverage (%)"],
    ["maxShortExposurePct", "Max short exposure (%)"],
    ["maxSinglePositionPct", "Max single position (%)"],
    ["dividendMultiplier", "Dividend-in-lieu multiplier"],
  ];
  for (const [k, name] of nums) {
    if (!DECIMAL.test(String(d[k]).trim())) return { refusal: `${name} must be a non-negative decimal number.` };
  }
  if (d.enabled && 100 + Number(d.initialCashMarginPct) <= Number(d.maintenanceCoveragePct)) {
    return { refusal: "Initial total coverage (100% + cash margin %) must exceed maintenance coverage (%)." };
  }
  if (!/^(?:[0-9]|10)$/.test(d.cureDays.trim())) {
    return { refusal: "Cure days must be an integer 0..10." };
  }
  if (d.enabled && !d.eligibleStrategies.length) {
    return { refusal: "Select at least one eligible research strategy (pairs, factors, hedge)." };
  }
  return {
    body: {
      profile_id: profileId,
      label,
      enabled: d.enabled,
      effective_from: d.effectiveFrom.trim(),
      annual_borrow_bps: d.enabled ? d.annualBorrowBps.trim() : null,
      short_rebate_bps_annual: d.shortRebateBps.trim(),
      locate_fee_egp: d.locateFeeEgp.trim(),
      initial_cash_margin_pct: d.initialCashMarginPct.trim(),
      maintenance_coverage_pct: d.maintenanceCoveragePct.trim(),
      cure_days: Number(d.cureDays.trim()),
      max_short_exposure_pct: d.maxShortExposurePct.trim(),
      max_single_position_pct: d.maxSinglePositionPct.trim(),
      uptick_rule_required: d.uptickRuleRequired,
      dividend_in_lieu_multiplier: d.dividendMultiplier.trim(),
      eligible_strategies: d.enabled ? d.eligibleStrategies : [],
    },
  };
}

function ShortProfileCard({
  p,
  isDefault,
  onEdit,
  onCompare,
  busy,
}: {
  p: ShortProfile;
  isDefault: boolean;
  onEdit?: (p: ShortProfile) => void;
  onCompare: (pid: string) => void;
  busy: boolean;
}) {
  return (
    <article className="card stack" style={{ gap: 8 }} aria-label={`Shorting profile ${p.profile_id}`}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
        <div className="stack" style={{ gap: 2, minWidth: 0 }}>
          <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            <strong className="mono">{p.profile_id}</strong>
            <Pill tone={p.enabled ? "warn" : "good"}>{p.basis}</Pill>
            <Pill tone="neutral">{p.source === "home" ? `Home v${p.versions ?? p.version}` : `Shipped v${p.version}`}</Pill>
            {isDefault ? <Pill tone="info">Default baseline (long-only)</Pill> : null}
          </div>
          <span className="small">{p.label}</span>
        </div>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <button type="button" className="btn" disabled={busy} onClick={() => onCompare(p.profile_id)}>
            Compare vs no-short (flat cash)
          </button>
          {onEdit ? (
            <button type="button" className="btn" disabled={busy} onClick={() => onEdit(p)}>
              {p.source === "home" ? "Edit / new version" : "Copy to home-short-*"}
            </button>
          ) : null}
        </div>
      </div>

      <dl className="grid3 small" style={{ margin: 0, gap: 6 }}>
        <div><dt className="dim">Borrow / Rebate</dt><dd className="mono">{p.annual_borrow_bps ?? "None"} / {p.short_rebate_bps_annual} bps</dd></div>
        <div><dt className="dim">Margin (cash init / maint)</dt><dd className="mono">{p.initial_cash_margin_pct}% / {p.maintenance_coverage_pct}% (cure {p.cure_days}d)</dd></div>
        <div><dt className="dim">Max short / single / locate</dt><dd className="mono">{p.max_short_exposure_pct}% / {p.max_single_position_pct}% / EGP {p.locate_fee_egp}</dd></div>
        <div><dt className="dim">Uptick / Div-in-lieu</dt><dd className="mono">{p.uptick_rule_required ? "Uptick required" : "No uptick"} · {p.dividend_in_lieu_multiplier}x</dd></div>
        <div><dt className="dim">Eligible strategies</dt><dd className="mono">{p.eligible_strategies.length ? p.eligible_strategies.join(", ") : "None (long-only)"}</dd></div>
        <div><dt className="dim">Real-market gate</dt><dd className="mono">{p.real_market_execution_allowed ? "Allowed" : "BLOCKED"} · {p.effective_from}</dd></div>
      </dl>

      <div className="tiny dim" style={{ overflowWrap: "anywhere" }}>
        Identity: <code className="mono">{p.identity}</code> · {p.rule7_status} · {p.provenance}
      </div>
    </article>
  );
}

function ShortForm({
  draft,
  setDraft,
  homeId,
  formRef,
  loaded,
}: {
  draft: ShortDraft;
  setDraft: (fn: (prev: ShortDraft) => ShortDraft) => void;
  homeId: string | undefined;
  formRef: RefObject<HTMLFormElement | null>;
  loaded: number;
}) {
  const qc = useQueryClient();
  const [answer, setAnswer] = useState<{ ok: boolean; message: string; effect: string } | null>(null);
  const save = useMutation({
    mutationKey: SAVE_KEY,
    mutationFn: (body: ShortingProfileBody) => api.saveShortingProfile(body, homeId ?? ""),
    onMutate: () => setAnswer(null),
    onSuccess: (r) => {
      setAnswer(r.data);
      if (r.data.ok) void qc.invalidateQueries({ queryKey: ["shorting-profiles"] });
    },
  });
  const { reset } = save;
  useEffect(() => { setAnswer(null); reset(); }, [loaded, reset]);

  const built = buildShortBody(draft);
  const canSend = "body" in built && !!homeId && !save.isPending;
  const set = (k: Exclude<keyof ShortDraft, "enabled" | "uptickRuleRequired" | "eligibleStrategies">) => (e: { target: { value: string } }) => {
    const v = e.target.value;
    setDraft((prev) => ({ ...prev, [k]: v }));
    setAnswer(null);
  };
  const toggleStrat = (s: string) => {
    setDraft((prev) => ({
      ...prev,
      eligibleStrategies: prev.eligibleStrategies.includes(s)
        ? prev.eligibleStrategies.filter((x) => x !== s)
        : [...prev.eligibleStrategies, s],
    }));
    setAnswer(null);
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (canSend && "body" in built) save.mutate(built.body);
  };
  const errId = useId();

  return (
    <form ref={formRef} className="card stack" style={{ gap: 8 }} aria-label="Save opt-in competition shorting profile" onSubmit={submit}>
      <h3 style={{ margin: 0 }}>Save opt-in competition shorting profile ({HOME_PREFIX}*)</h3>
      <fieldset className="stack" disabled={save.isPending} style={{ gap: 8, border: 0, padding: 0, margin: 0, minWidth: 0 }}>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
          <label className="field">
            Profile name (after {HOME_PREFIX})
            <input value={draft.suffix} maxLength={41} spellCheck={false} autoCapitalize="off" placeholder="comp-pairs"
              onChange={set("suffix")} />
          </label>
          <label className="field">
            Effective from
            <input type="date" value={draft.effectiveFrom} onChange={set("effectiveFrom")} />
          </label>
          <label className="row small" style={{ gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={draft.enabled} onChange={(e) => setDraft((p) => ({ ...p, enabled: e.target.checked }))} />
            Hypothetical competition shorting enabled
          </label>
        </div>

        <label className="field">
          Label
          <input value={draft.label} maxLength={200} dir="auto" placeholder="FRA 155 comp pairs (350 bps borrow)" onChange={set("label")} />
        </label>

        <div className="grid3" style={{ gap: 8 }}>
          <label className="field">Annual borrow (bps)<input value={draft.annualBorrowBps} inputMode="decimal" onChange={set("annualBorrowBps")} /></label>
          <label className="field">Short rebate (bps p.a.)<input value={draft.shortRebateBps} inputMode="decimal" onChange={set("shortRebateBps")} /></label>
          <label className="field">Locate fee (EGP)<input value={draft.locateFeeEgp} inputMode="decimal" onChange={set("locateFeeEgp")} /></label>
          <label className="field">Init cash margin (%)<input value={draft.initialCashMarginPct} inputMode="decimal" onChange={set("initialCashMarginPct")} /></label>
          <label className="field">Maint coverage (%)<input value={draft.maintenanceCoveragePct} inputMode="decimal" onChange={set("maintenanceCoveragePct")} /></label>
          <label className="field">Margin cure days (0..10)<input value={draft.cureDays} inputMode="numeric" onChange={set("cureDays")} /></label>
          <label className="field">Max short exposure (%)<input value={draft.maxShortExposurePct} inputMode="decimal" onChange={set("maxShortExposurePct")} /></label>
          <label className="field">Max single position (%)<input value={draft.maxSinglePositionPct} inputMode="decimal" onChange={set("maxSinglePositionPct")} /></label>
          <label className="field">Dividend-in-lieu mult<input value={draft.dividendMultiplier} inputMode="decimal" onChange={set("dividendMultiplier")} /></label>
        </div>

        <div className="row small" style={{ gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <span>Eligible strategies:</span>
          {STRATEGY_OPTIONS.map((s) => (
            <label key={s} className="row" style={{ gap: 4, alignItems: "center" }}>
              <input type="checkbox" checked={draft.eligibleStrategies.includes(s)} onChange={() => toggleStrat(s)} />
              {s}
            </label>
          ))}
          <label className="row" style={{ gap: 4, alignItems: "center" }}>
            <input type="checkbox" checked={draft.uptickRuleRequired}
              onChange={(e) => setDraft((p) => ({ ...p, uptickRuleRequired: e.target.checked }))} />
            Uptick rule required
          </label>
        </div>
      </fieldset>

      {"refusal" in built ? <div id={errId}><Note tone="warn">{built.refusal}</Note></div> : null}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="submit" className="btn primary" disabled={!canSend} aria-describedby={"refusal" in built ? errId : undefined}>
          {save.isPending ? "Saving…" : "Save shorting profile"}
        </button>
      </div>
      {save.error ? <ErrorBox error={save.error} /> : null}
      <div role="status" aria-live="polite">
        {answer?.ok ? (
          <Note tone="good">{answer.message}{answer.effect ? <><br /><span className="small">{answer.effect}</span></> : null}</Note>
        ) : null}
      </div>
      {answer && !answer.ok ? <Note tone="warn">{answer.message}</Note> : null}
    </form>
  );
}

export function ShortingSettingsSection() {
  const q = useQuery({ queryKey: ["shorting-profiles"], queryFn: () => api.shortingProfiles() });
  const session = useQuery({ queryKey: ["session"], queryFn: () => api.session(), staleTime: Infinity });
  const saving = useIsMutating({ mutationKey: SAVE_KEY }) > 0;
  const [draft, setDraft] = useState<ShortDraft>(BLANK_SHORT_DRAFT);
  const [loaded, setLoaded] = useState(0);
  const [cmpResult, setCmpResult] = useState<TShortCompareOut | null>(null);
  const formRef = useRef<HTMLFormElement | null>(null);

  const cmp = useMutation({
    mutationFn: (pid: string) =>
      api.compareShorting({
        profile_id: pid,
        strategy: "pairs",
        initial_equity_egp: "100000",
        sessions: [
          { session_date: "2026-11-02", close_price: "100", target_short_weight: "0.20" },
          { session_date: "2026-11-12", close_price: "92", target_short_weight: "0" },
        ],
      }),
    onSuccess: (r) => setCmpResult(r.data),
  });

  const edit = (p: ShortProfile) => {
    setDraft(() => draftFromShortProfile(p));
    setLoaded((n) => n + 1);
    formRef.current?.scrollIntoView?.({ block: "start" });
    formRef.current?.querySelector("input")?.focus();
  };

  return (
    <Section title="Engine settings: short selling (competition research, Rule 7 gated)" id="sys-shorting">
      <p className="small" style={{ margin: 0 }}>
        Default portfolio, replay, and scorecard workflows stay strictly long-only (`short-disabled-long-only`). Opt-in
        profiles model collateral rules as reported in secondary summaries for FRA Decision 155/2026 (unarchived) under
        hypothetical competition assumptions only; <code>cure_days</code> counts trading sessions.
      </p>
      {q.isLoading ? (
        <Loading what="Loading shorting profiles" />
      ) : q.error || !q.data ? (
        <ErrorBox error={q.error} />
      ) : (
        <>
          <Note tone="warn">{q.data.data.real_market_reason}</Note>
          <div className="stack" style={{ gap: 10 }}>
            {q.data.data.profiles.map((p) => (
              <ShortProfileCard
                key={p.profile_id}
                p={p}
                isDefault={p.profile_id === q.data.data.default_profile}
                onEdit={q.data.data.editable ? edit : undefined}
                onCompare={(pid) => cmp.mutate(pid)}
                busy={saving || cmp.isPending}
              />
            ))}
          </div>
          {cmp.error ? <ErrorBox error={cmp.error} /> : null}
          {cmpResult ? (
            <div className="card stack" style={{ gap: 6 }} aria-label="No-short baseline vs hypothetical short comparison">
              <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                <strong>Side-by-side synthetic check (100,000 EGP, pairs)</strong>
                <Pill tone="warn">{cmpResult.evidence_status}</Pill>
                <Pill tone="neutral">{cmpResult.real_market_execution_allowed ? "REAL" : "REAL BLOCKED"}</Pill>
              </div>
              <p className="small" style={{ margin: 0 }}>{cmpResult.note}</p>
              <div className="small mono">
                No-short (flat cash) net: {(Number(cmpResult.long_only.net_return ?? 0) * 100).toFixed(2)}% ·{" "}
                Short-enabled net: {(Number(cmpResult.short_enabled.net_return ?? 0) * 100).toFixed(2)}% ·{" "}
                Borrow: EGP {String(cmpResult.short_enabled.borrow_cost_egp ?? "0")} ·{" "}
                Forced covers: {String(cmpResult.short_enabled.forced_covers ?? 0)} ·{" "}
                Margin/call blocks: {String(cmpResult.short_enabled.margin_insufficient_blocks ?? 0)}
              </div>
            </div>
          ) : null}
          <Note tone="info">{q.data.data.edit_note}</Note>
          {q.data.data.editable ? (
            <ShortForm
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
