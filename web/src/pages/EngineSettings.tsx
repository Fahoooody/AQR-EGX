// Engine settings (T-059): the modeled-fee profiles a run can use, as the server describes them (T-058). Every term is
// read from the profile's own description, the dict its identity hashes; nothing is re-derived, and a term a profile does
// not set is shown as "Not set", never as zero. No profile is called verified. Shipped profiles are read only; this
// home's own SCENARIO profiles (source "home", T-060) are created and edited with the form below (T-061), each save a new
// version with a new identity, sent through the service, which decides.
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useId, useRef, useState, type FormEvent, type RefObject } from "react";
import { api } from "../api";
import type { FeeProfileBody, TFeeProfiles } from "../schemas";
import { ErrorBox, Loading, Note, Pill, Section } from "../ui";

type Profile = TFeeProfiles["profiles"][number];

// What the fee engine does with a term a profile leaves out (execution/fees.py ScenarioOrderFee.charge): an unset amount or
// rate adds nothing and an unset maximum means no cap. Said in words, never shown as a zero figure.
const NOT_SET = "Not set (adds nothing)";
const NO_CAP = "Not set (no cap)";
const NOT_STATED = "Not stated";

const STATUS: Record<string, { text: string; tone: "info" | "neutral" | "warn" }> = {
  OWNER_MODEL: { text: "Owner's modeling assumption (not a verified tariff)", tone: "info" },
  SCENARIO: { text: "Scenario assumption (not a verified tariff)", tone: "info" },
  RULEBOOK: { text: "Rule schedule: priced from usable rules, blocks when one is missing", tone: "neutral" },
};

const PATHS: [key: string, label: string][] = [["replay", "Replay, research runs and daily reports"], ["quant_panel", "Quant panel simulators"]];

/** "0.011" -> "1.1": moves the decimal point two places on the string itself, so no binary rounding enters a figure. */
export function fractionToPercent(s: string): string | null {
  const m = /^(\d+)(?:\.(\d+))?$/.exec(s.trim());
  if (!m) return null;
  const frac = (m[2] ?? "").padEnd(2, "0");
  const whole = (m[1] + frac.slice(0, 2)).replace(/^0+(?=\d)/, "");
  const rest = frac.slice(2).replace(/0+$/, "");
  return rest ? `${whole}.${rest}` : whole;
}

/** "1.1" (percent) -> "0.011" (fraction): the inverse of fractionToPercent, on the string, so no binary rounding enters
 * the value that is stored. Null for anything that is not a plain non-negative decimal. */
export function percentToFraction(s: string): string | null {
  const m = /^(\d+)(?:\.(\d+))?$/.exec(s.trim());
  if (!m) return null;
  const whole = (m[1] ?? "").padStart(3, "0");
  const intPart = whole.slice(0, -2).replace(/^0+(?=\d)/, "");
  const frac = (whole.slice(-2) + (m[2] ?? "")).replace(/0+$/, "");
  return frac ? `${intPart}.${frac}` : intPart;
}

const DECIMAL = /^\d+(?:\.\d+)?$/;

/** "1E-7" -> "0.0000001", "1.5E+2" -> "150": the service describes a stored Decimal with str(), which can use an exponent;
 * the form wants plain digits. String shifting only; anything else is returned unchanged. */
export function plainDecimal(s: string): string {
  const m = /^(\d+)(?:\.(\d+))?[eE]([+-]?\d+)$/.exec(s.trim());
  if (!m) return s;
  const digits = (m[1] ?? "") + (m[2] ?? "");
  const point = (m[1] ?? "").length + Number(m[3]);
  const padded = point <= 0 ? "0".repeat(1 - point) + digits : digits.padEnd(point, "0");
  const at = Math.max(point, 1);
  const intPart = padded.slice(0, at).replace(/^0+(?=\d)/, "");
  const frac = padded.slice(at).replace(/0+$/, "");
  return frac ? `${intPart}.${frac}` : intPart;
}

const MAX_TERM = 32;                                 // the service's limit for one term (api/contracts.py FeeProfileIn)

/** Compares two plain non-negative decimal strings exactly (no float). */
export function cmpDecimal(a: string, b: string): number {
  const [ai = "", af = ""] = a.split(".");
  const [bi = "", bf = ""] = b.split(".");
  const x = ai.replace(/^0+/, ""), y = bi.replace(/^0+/, "");
  if (x.length !== y.length) return x.length < y.length ? -1 : 1;
  if (x !== y) return x < y ? -1 : 1;
  const n = Math.max(af.length, bf.length);
  const p = af.padEnd(n, "0"), q = bf.padEnd(n, "0");
  return p === q ? 0 : p < q ? -1 : 1;
}

function str(v: unknown): string | null {
  return typeof v === "string" && v !== "" ? v : null;
}

function money(d: Record<string, unknown>, key: string, unit: string, unset = NOT_SET): string {
  const v = str(d[key]);
  const ccy = str(d.currency) ?? "";
  return v === null ? unset : `${ccy} ${v} ${unit}`.trim();
}

function rate(d: Record<string, unknown>, key: string): string {
  const v = str(d[key]);
  if (v === null) return NOT_SET;
  const pct = fractionToPercent(v);
  // a form the converter does not read (e.g. "1E-7") is shown as given, with its unit, never re-computed
  return pct === null ? `${v} (as a fraction of executed trade value)` : `${pct}% of executed trade value`;
}

function terms(p: Profile): [string, string][] {
  const d = p.description;
  if (p.kind === "rule_schedule") {
    const req = Array.isArray(d.required) ? (d.required as unknown[]).map(String) : [];
    return [["Priced from", "RuleBook cost rules"], ["Required components", req.length ? req.join(", ") : "Default cost rules"],
      ...(p.requires_context.length ? [["Needs from owner settings", p.requires_context.join(", ")] as [string, string]] : [])];
  }
  const rows: [string, string][] = [["Fixed amount", money(d, "fixed_per_order", "per executed order")]];
  if (p.kind === "scenario") {
    rows.push(["Buy", rate(d, "buy_rate")], ["Sell", rate(d, "sell_rate")],
      ["Minimum", money(d, "min_per_order", "per executed order")],
      ["Maximum", money(d, "max_per_order", "per executed order", NO_CAP)],
      ["Effective from", str(d.effective_from) ?? NOT_STATED], ["Version", str(d.version) ?? NOT_STATED]);
  }
  return rows;
}

function ProfileCard({ p, onEdit, busy = false }: { p: Profile; onEdit?: ((p: Profile) => void) | undefined; busy?: boolean }) {
  const headId = useId();
  const st = STATUS[p.status] ?? { text: `${p.status} (status not described here)`, tone: "neutral" as const };
  const excluded = Array.isArray(p.description.excluded) ? (p.description.excluded as unknown[]).map(String) : [];
  // known run paths first with plain labels, then any path the server adds, under its own key (never silently dropped)
  const paths: [string, string][] = [...PATHS.filter(([k]) => k in p.usable_in),
    ...Object.keys(p.usable_in).filter((k) => !PATHS.some(([pk]) => pk === k)).map((k) => [k, k] as [string, string])];
  return (
    <article className="card stack" style={{ gap: 8 }} aria-labelledby={headId} data-profile={p.profile_id}>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
        <h3 id={headId} style={{ margin: 0 }}>{p.profile_id}</h3>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          {p.source === "home"
            ? <Pill tone="neutral">Saved in this home{p.versions ? ` · ${p.versions} ${p.versions === 1 ? "version" : "versions"}` : ""}</Pill>
            : null}
          {p.is_configured_default ? <Pill tone="neutral" icon="check">Default for this home's daily report</Pill> : null}
          <Pill tone={st.tone}>{st.text}</Pill>
        </div>
      </div>
      <p className="small" style={{ margin: 0 }}>{p.label}</p>
      {/* the house two-column term grid (styles.css .kv): dt/dd must be its direct children; it stacks on phones */}
      <dl className="kv" style={{ margin: 0 }}>
        {terms(p).map(([k, v]) => (
          <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>
        ))}
        {excluded.length ? (
          <><dt>Not included</dt>
            <dd className="small" style={{ fontWeight: 400 }}>{excluded.join(", ")} (excluded by the profile, not evidence they are zero)</dd></>
        ) : null}
        <dt>Result identity</dt>
        <dd><code>{p.identity}</code></dd>
      </dl>
      <ul className="points" aria-label={`Where ${p.profile_id} can be used`}>
        {paths.map(([key, label]) => {
          const u = p.usable_in[key];
          if (!u) return null;                        // keys come from the object itself; this only satisfies the type
          return (
            <li key={key}>
              {u.supported ? <Pill tone="good">{label}: usable</Pill> : <Pill tone="neutral" icon="block">{label}: not supported</Pill>}
              <span className="small"> {u.note}</span>
            </li>
          );
        })}
      </ul>
      {onEdit && p.source === "home" ? (
        <div className="row">
          {/* not while a save is in flight: its answer would land on the newly loaded profile */}
          <button type="button" className="btn" disabled={busy} onClick={() => onEdit(p)}>Edit {p.profile_id}</button>
        </div>
      ) : null}
    </article>
  );
}

// ------------------------------------------------------------------------------------------ the edit form (T-061)
export interface Draft {
  suffix: string; label: string; currency: string; fixed: string; buyPct: string; sellPct: string;
  min: string; max: string; effective: string; excluded: string[];
}
export const BLANK: Draft = { suffix: "", label: "", currency: "EGP", fixed: "", buyPct: "", sellPct: "", min: "", max: "",
  effective: "", excluded: [] };
const HOME_PREFIX = "home-";
const SAVE_KEY = ["fee-profile-save"];
const SUFFIX = /^[a-z0-9][a-z0-9.-]{0,46}$/;          // the service's id rule (52 characters with the prefix)

/** The saved description back into the form. The service prefixes a label with "SCENARIO: "; that prefix is its own, so
 * it is taken off here and an unchanged resave adds no version. */
export function draftOf(p: Profile): Draft {
  const d = p.description;
  const num = (k: string) => { const v = str(d[k]); return v === null ? "" : plainDecimal(v); };
  const pct = (k: string) => { const v = num(k); return v === "" ? "" : fractionToPercent(v) ?? v; };
  return {
    suffix: p.profile_id.startsWith(HOME_PREFIX) ? p.profile_id.slice(HOME_PREFIX.length) : p.profile_id,
    // known limit: a label the owner typed as "SCENARIO: X" comes back as "X", so its unchanged resave is a new version
    label: (str(d.label) ?? p.label).replace(/^SCENARIO: /, ""), currency: str(d.currency) ?? "EGP",
    fixed: num("fixed_per_order"), buyPct: pct("buy_rate"), sellPct: pct("sell_rate"),
    min: num("min_per_order"), max: num("max_per_order"), effective: str(d.effective_from) ?? "",
    excluded: Array.isArray(d.excluded) ? (d.excluded as unknown[]).map(String) : [],
  };
}

/** The body the form would send, or the first reason it will not. The same rules the service applies (execution/fees.py
 * save_user_fee_profile), asked here so a bad profile is not sent only to be refused; the service still decides. */
export function bodyOf(f: Draft): { body: FeeProfileBody } | { refusal: string } {
  const suffix = f.suffix.trim();
  if (!SUFFIX.test(suffix)) {
    return { refusal: "The name after home- must start with a lowercase letter or digit and use only lowercase letters, digits, '.' or '-' (at most 47 characters)." };
  }
  if (!f.label.trim()) return { refusal: "Give the profile a label that says what it models." };
  const currency = f.currency.trim().toUpperCase();
  if (!/^[A-Z]{3}$/.test(currency)) return { refusal: "Currency must be a three-letter code such as EGP." };
  if (!f.effective) return { refusal: "Choose the date the profile applies from." };
  const body: FeeProfileBody = { profile_id: HOME_PREFIX + suffix, label: f.label.trim(), currency, effective_from: f.effective };
  const amounts = [["fixed_per_order", f.fixed, "Fixed amount"], ["min_per_order", f.min, "Minimum"],
    ["max_per_order", f.max, "Maximum"]] as const;
  for (const [k, raw, name] of amounts) {
    const v = raw.trim();
    if (!v) continue;
    if (!DECIMAL.test(v)) return { refusal: `${name} must be a plain number such as 5 or 2.50.` };
    body[k] = v;
  }
  const rates = [["buy_rate", f.buyPct, "Buy"], ["sell_rate", f.sellPct, "Sell"]] as const;
  for (const [k, raw, name] of rates) {
    const v = raw.trim();
    if (!v) continue;
    const frac = percentToFraction(v);
    if (frac === null) return { refusal: `${name} must be a plain percentage such as 0.15.` };
    if (cmpDecimal(v, "100") >= 0) return { refusal: `${name} must be below 100%.` };
    body[k] = frac;
  }
  const charges = [body.fixed_per_order, body.buy_rate, body.sell_rate, body.min_per_order]
    .some((v) => v !== undefined && /[1-9]/.test(v));
  if (!charges) {
    return { refusal: "Set at least one fee above zero (fixed amount, buy, sell or minimum). A zero-cost profile is not accepted: it would make results look free of fees." };
  }
  if (body.max_per_order !== undefined && !/[1-9]/.test(body.max_per_order)) {
    return { refusal: "The maximum must be above zero: a zero cap would make every order free. Leave it empty for no cap." };
  }
  if (body.max_per_order !== undefined && cmpDecimal(body.max_per_order, body.min_per_order ?? "0") < 0) {
    return { refusal: "The maximum cannot be below the minimum." };
  }
  const long = (["fixed_per_order", "buy_rate", "sell_rate", "min_per_order", "max_per_order"] as const)
    .find((k) => (body[k] ?? "").length > MAX_TERM);
  if (long) return { refusal: `${long} has more than ${MAX_TERM} characters once stored; use fewer decimal places.` };
  if (f.excluded.length) body.excluded = f.excluded;
  return { body };
}

function ProfileForm({ draft, setDraft, homeId, formRef, loaded }: {
  draft: Draft; setDraft: (f: (d: Draft) => Draft) => void; homeId: string | undefined;
  formRef: RefObject<HTMLFormElement | null>; loaded: number;
}) {
  const qc = useQueryClient();
  const [answer, setAnswer] = useState<{ ok: boolean; message: string; effect: string } | null>(null);
  const hintId = useId();
  const save = useMutation({
    mutationKey: SAVE_KEY,
    mutationFn: (body: FeeProfileBody) => api.saveFeeProfile(body, homeId ?? ""),
    onMutate: () => setAnswer(null),
    onSuccess: (r) => {
      setAnswer(r.data);
      if (r.data.ok) void qc.invalidateQueries({ queryKey: ["fee-profiles"] });   // a refusal wrote nothing: no re-read
    },
  });
  const { reset } = save;
  // a profile opened with Edit starts clean: an earlier save's answer belongs to what was in the form then
  useEffect(() => { setAnswer(null); reset(); }, [loaded, reset]);
  const untouched = JSON.stringify(draft) === JSON.stringify(BLANK);
  const built = bodyOf(draft);
  const canSend = "body" in built && !!homeId && !save.isPending;
  const set = (k: Exclude<keyof Draft, "excluded">) => (e: { target: { value: string } }) => {
    const v = e.target.value;
    setDraft((d) => ({ ...d, [k]: v }));
    setAnswer(null);                                   // an answer describes the terms that were sent, not these
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (canSend && "body" in built) save.mutate(built.body);
  };
  const unit = draft.currency.trim().toUpperCase() || "currency";
  return (
    <form ref={formRef} className="stack" style={{ gap: 8 }} aria-label="Save a scenario fee profile for this home" onSubmit={submit}>
      <h3 style={{ margin: 0 }}>Save a scenario fee profile for this home</h3>
      <p className="small" style={{ margin: 0 }}>
        A scenario is your assumption about what trading costs, not a verified fee schedule. Saving a new name creates a
        profile; saving changed terms under an existing name adds a new version with a new result identity. Runs that
        name it use the newest version from then on; results already recorded keep the version they ran with.
      </p>
      {/* the terms are locked while a save is in flight, so its answer always describes what is in the form */}
      <fieldset className="stack" disabled={save.isPending} style={{ gap: 8, border: 0, padding: 0, margin: 0, minWidth: 0 }}>
      <label className="field">
        Profile name (after home-)
        <input value={draft.suffix} maxLength={47} spellCheck={false} autoCapitalize="off" placeholder="broker-a"
          onChange={set("suffix")} />
      </label>
      <label className="field">
        Label: what it models
        <input value={draft.label} maxLength={200} dir="auto" placeholder="Broker A: 0.15% each side, minimum EGP 5"
          onChange={set("label")} />
      </label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
        <label className="field">
          Currency
          <input value={draft.currency} maxLength={3} size={4} autoCapitalize="characters" onChange={set("currency")} />
        </label>
        <label className="field">
          Applies from
          <input type="date" value={draft.effective} onChange={set("effective")} />
        </label>
      </div>
      <fieldset className="stack" style={{ gap: 8 }}>
        <legend className="tiny">Fees per executed order. Leave a term empty when the profile does not charge it.</legend>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
          <label className="field">
            Fixed amount ({unit} per order)
            <input value={draft.fixed} inputMode="decimal" placeholder="e.g. 2" onChange={set("fixed")} />
          </label>
          <label className="field">
            Buy (% of trade value)
            <input value={draft.buyPct} inputMode="decimal" placeholder="e.g. 0.15" onChange={set("buyPct")} />
          </label>
          <label className="field">
            Sell (% of trade value)
            <input value={draft.sellPct} inputMode="decimal" placeholder="e.g. 0.15" onChange={set("sellPct")} />
          </label>
          <label className="field">
            Minimum ({unit} per order)
            <input value={draft.min} inputMode="decimal" placeholder="e.g. 5" onChange={set("min")} />
          </label>
          <label className="field">
            Maximum ({unit} per order, empty: no cap)
            <input value={draft.max} inputMode="decimal" placeholder="no cap" onChange={set("max")} />
          </label>
        </div>
      </fieldset>
      </fieldset>
      {draft.excluded.length ? (
        <p className="small" style={{ margin: 0 }}>
          Kept as saved: {draft.excluded.join(", ")} (excluded by the profile, not evidence they are zero).
        </p>
      ) : null}
      {/* a hint, not an alert: it changes on every keystroke, so it is tied to the save button instead of announced */}
      <p id={hintId} className="small" style={{ margin: 0 }}>
        {untouched ? "Fill in a name, a label, the date it applies from and at least one fee."
          : "refusal" in built ? <><strong>Not ready to save:</strong> {built.refusal}</>
          : <>Will send: <code>{Object.entries(built.body).filter(([k]) => k !== "excluded")
              .map(([k, v]) => `${k}=${String(v)}`).join("  ")}</code></>}
      </p>
      {!homeId ? <Note tone="warn">Waiting for the local service's session before anything can be saved.</Note> : null}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button type="submit" className="btn primary" disabled={!canSend} aria-describedby={hintId}>
          {save.isPending ? "Saving…" : "Save scenario profile"}
        </button>
        <button type="button" className="btn" disabled={save.isPending}
          onClick={() => { setDraft(() => BLANK); setAnswer(null); reset(); }}>Clear form</button>
      </div>
      {save.error ? <ErrorBox error={save.error} /> : null}
      {/* a saved answer is announced politely; a refusal is a warn Note, already an alert, so it stays outside the
          status region and is announced once */}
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

export function FeeProfilesSection() {
  const q = useQuery({ queryKey: ["fee-profiles"], queryFn: () => api.feeProfiles() });
  // staleTime Infinity, as App.tsx and entryForms.tsx: the home this page was opened for must not move under a draft
  const session = useQuery({ queryKey: ["session"], queryFn: () => api.session(), staleTime: Infinity });
  const saving = useIsMutating({ mutationKey: SAVE_KEY }) > 0;
  const [draft, setDraft] = useState<Draft>(BLANK);
  const [loaded, setLoaded] = useState(0);
  const formRef = useRef<HTMLFormElement | null>(null);
  const edit = (p: Profile) => {
    setDraft(() => draftOf(p));
    setLoaded((n) => n + 1);
    formRef.current?.scrollIntoView?.({ block: "start" });
    formRef.current?.querySelector("input")?.focus();
  };
  return (
    <Section title="Engine settings: fee profiles" id="sys-engine">
      <p className="small" style={{ margin: 0 }}>
        The modeled order fees a run can use. A saved result keeps the identity of the profile it ran with, so editing a
        profile later never changes an earlier result.
      </p>
      {q.isLoading ? <Loading what="Loading fee profiles" /> : q.error || !q.data ? <ErrorBox error={q.error} /> : (() => {
        const d = q.data.data;
        return (
          <>
            {d.configured_known
              ? <p className="small" style={{ margin: 0 }}>{d.configured_note}</p>
              : <Note tone="warn">{d.configured_note}</Note>}
            <div className="stack" style={{ gap: 10 }}>
              {d.profiles.map((p) => <ProfileCard key={p.profile_id} p={p} onEdit={d.editable ? edit : undefined} busy={saving} />)}
            </div>
            <Note tone="info">{d.edit_note}</Note>
            {d.editable
              ? <ProfileForm draft={draft} setDraft={setDraft} homeId={session.data?.data.home_id} formRef={formRef}
                loaded={loaded} />
              : null}
          </>
        );
      })()}
    </Section>
  );
}
