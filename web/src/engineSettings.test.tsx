// @vitest-environment jsdom
// Engine settings card (T-059): the fee profiles a run can use, read only. What is asserted is what a reader sees: the
// terms in plain words with units (never a float-rounded percentage, never a zero for a term that is not set), the
// identity a result is bound to, the default marker, where each profile can be used, and that nothing edits a profile.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "SYSTEM",
  generated_at: "2026-11-09T00:00:00Z", report: null, notes: [] };
const REPLAY = { supported: true, note: "Applied per executed order ID by replay, research runs and daily reports." };
const REFUSED = { supported: false, note: "Refused by the quant panel simulators, which apply only a fixed per-order fee; use replay or a research run." };
const EXCLUDED = ["EGX fee", "stamp duty"];

function profile(id: string, kind: string, status: string, description: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  return { profile_id: id, kind, status, label: `${id} label`, identity: `${id}@0123456789abcdef`, is_configured_default: false,
    requires_context: [] as string[], description: { profile_id: id, kind, status, ...description },
    usable_in: { replay: REPLAY, quant_panel: kind === "flat_per_order" ? { supported: true, note: "fixed fee" } : REFUSED }, ...extra };
}

const DATA = {
  profiles: [
    profile("owner-flat-egp2", "flat_per_order", "OWNER_MODEL", { currency: "EGP", fixed_per_order: "2.00", excluded: EXCLUDED },
      { is_configured_default: true }),
    profile("scenario-pct-1.1", "scenario", "SCENARIO", { currency: "EGP", fixed_per_order: null, buy_rate: "0.011",
      sell_rate: "0.0125", min_per_order: null, max_per_order: "500", effective_from: "2026-11-07", version: "1", excluded: EXCLUDED }),
    profile("egx-broker-schedule", "rule_schedule", "RULEBOOK", { currency: null, required: ["COMMISSION:brokerage", "TAX"] },
      { requires_context: ["broker", "plan"] }),
  ],
  configured_profile: "owner-flat-egp2", configured_known: true,
  configured_note: "This home's daily report and its strategy checks use owner-flat-egp2.",
  editable: false, edit_note: "Profiles are read-only here. Today a profile changes only by editing config/fee_profiles.json.",
};

const ok = () => Promise.resolve({ meta: META, data: DATA } as unknown);
const feeProfiles = vi.fn(ok);
const HOME_ID = "home-id-a";
const sessionOk = () => Promise.resolve({ meta: META, data: { home_id: HOME_ID, mode: "demo", token: "t" } } as unknown);
const session = vi.fn(sessionOk);
const saveFeeProfile = vi.fn((_body: unknown, _home: string) =>
  Promise.resolve({ meta: META, data: { ok: true, message: "Saved home-broker-a version 2.", effect: "SCENARIO ASSUMPTION saved." } } as unknown));
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api, feeProfiles: () => feeProfiles(), session: () => session(),
    saveFeeProfile: (b: unknown, h: string) => saveFeeProfile(b, h) } };
});

import { FeeProfiles } from "./schemas";
import { BLANK, bodyOf, cmpDecimal, draftOf, FeeProfilesSection, fractionToPercent, percentToFraction, plainDecimal } from "./pages/EngineSettings";

afterEach(() => {
  cleanup(); feeProfiles.mockReset(); feeProfiles.mockImplementation(ok); session.mockReset();
  session.mockImplementation(sessionOk); saveFeeProfile.mockClear();
});

function show() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <FeeProfilesSection />
  </QueryClientProvider>);
}

function card(id: string) {
  return screen.getByRole("article", { name: id });
}

describe("fractionToPercent", () => {
  it("moves the decimal point on the string, with no binary rounding", () => {
    expect(fractionToPercent("0.011")).toBe("1.1");            // 0.011 * 100 in floating point is 1.0999999999999999
    expect(fractionToPercent("0.0125")).toBe("1.25");
    expect(fractionToPercent("0.1")).toBe("10");
    expect(fractionToPercent("0")).toBe("0");
    expect(fractionToPercent("1")).toBe("100");
    expect(fractionToPercent("0.10")).toBe("10");
    expect(fractionToPercent("00.5")).toBe("50");
    for (const odd of ["abc", ".5", "-0.01", "1e-3", "1E-7", ""]) expect(fractionToPercent(odd)).toBeNull();
  });
});

describe("fee profiles card", () => {
  it("parses the server's shape", () => {
    expect(FeeProfiles.safeParse(DATA).success).toBe(true);
  });

  it("shows each profile's terms with units and never turns a missing term into zero", async () => {
    show();
    const pct = within(await screen.findByRole("article", { name: "scenario-pct-1.1" }));
    expect(pct.getByText("1.1% of executed trade value")).toBeTruthy();
    expect(pct.getByText("1.25% of executed trade value")).toBeTruthy();
    expect(pct.getByText("EGP 500 per executed order")).toBeTruthy();
    expect(pct.getAllByText("Not set (adds nothing)").length).toBe(2);       // fixed amount and minimum
    expect(pct.getByText("2026-11-07")).toBeTruthy();
    expect(pct.queryByText(/EGP 0\b/)).toBeNull();
    const flat = within(card("owner-flat-egp2"));
    expect(flat.getByText("EGP 2.00 per executed order")).toBeTruthy();
    expect(flat.getByText(/EGX fee, stamp duty \(excluded by the profile, not evidence they are zero\)/)).toBeTruthy();
    const sched = within(card("egx-broker-schedule"));
    expect(sched.getByText("COMMISSION:brokerage, TAX")).toBeTruthy();
    expect(sched.getByText("broker, plan")).toBeTruthy();
  });

  it("shows the identity, the default marker and where each profile can be used", async () => {
    show();
    const flat = within(await screen.findByRole("article", { name: "owner-flat-egp2" }));
    expect(flat.getByText("owner-flat-egp2@0123456789abcdef")).toBeTruthy();
    expect(flat.getByText("Default for this home's daily report")).toBeTruthy();
    expect(within(card("scenario-pct-1.1")).queryByText("Default for this home's daily report")).toBeNull();
    const pct = within(card("scenario-pct-1.1"));
    expect(pct.getByText("Quant panel simulators: not supported")).toBeTruthy();
    expect(pct.getByText("Replay, research runs and daily reports: usable")).toBeTruthy();
    expect(pct.getByText(/use replay or a research run/)).toBeTruthy();
  });

  it("never calls a profile verified, and offers no control that edits or selects one", async () => {
    const { container } = show();
    await screen.findByRole("article", { name: "owner-flat-egp2" });
    expect(screen.getAllByText(/not a verified tariff/).length).toBe(2);
    // every "verified" on the card is the negation "not a verified tariff" (any case)
    const text = container.textContent ?? "";
    expect((text.match(/verified/gi) ?? []).length).toBe((text.match(/not a verified tariff/gi) ?? []).length);
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(container.querySelectorAll("input, select, textarea")).toHaveLength(0);
    expect(screen.getByText(/config\/fee_profiles\.json/)).toBeTruthy();
  });

  it("warns when the configured profile is unknown", async () => {
    const note = "This home is configured with 'gone', which is not a known fee profile: the daily report refuses to start.";
    feeProfiles.mockImplementation(() => Promise.resolve({ meta: META, data: { ...DATA, configured_profile: "gone",
      configured_known: false, configured_note: note, profiles: DATA.profiles.map((p) => ({ ...p, is_configured_default: false })) } }));
    show();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(note);
    expect(screen.queryByText("Default for this home's daily report")).toBeNull();
  });

  it("review: an unset maximum reads as no cap, an unread rate keeps its unit, unknown status and run paths are shown", async () => {
    const odd = profile("odd profile", "scenario", "NEW_STATUS", { currency: "EGP", fixed_per_order: "1", buy_rate: "1E-7",
      sell_rate: null, min_per_order: null, max_per_order: null, effective_from: null, version: null },
      { usable_in: { replay: REPLAY, quant_panel: REFUSED, future_path: { supported: false, note: "added later" } } });
    feeProfiles.mockImplementation(() => Promise.resolve({ meta: META, data: { ...DATA, profiles: [odd] } }));
    show();
    const c = within(await screen.findByRole("article", { name: "odd profile" }));    // a name with a space still labels it
    expect(c.getByText("Not set (no cap)")).toBeTruthy();
    expect(c.getByText("1E-7 (as a fraction of executed trade value)")).toBeTruthy();
    expect(c.getAllByText("Not stated").length).toBe(2);                     // effective date and version
    expect(c.getByText("NEW_STATUS (status not described here)")).toBeTruthy();
    expect(c.getByText("future_path: not supported")).toBeTruthy();
  });

  it("shows a contained error when the read fails", async () => {
    feeProfiles.mockImplementation(() => Promise.reject(new Error("The local service answered 500.")));
    show();
    expect((await screen.findByRole("alert")).textContent).toContain("This part could not be shown.");
    expect(screen.getByRole("heading", { name: "Engine settings: fee profiles" })).toBeTruthy();
  });
});

// ------------------------------------------------------------------------------------------- edit form (T-061)
const HOME = profile("home-broker-a", "scenario", "SCENARIO", { label: "SCENARIO: Broker A", currency: "EGP",
  fixed_per_order: null, buy_rate: "0.0015", sell_rate: "0.0015", min_per_order: "5", max_per_order: null,
  effective_from: "2026-11-01", version: "2", excluded: [] }, { source: "home", versions: 2, label: "SCENARIO: Broker A" });
const EDITABLE = { ...DATA, editable: true, edit_note: "Shipped profiles change only in config/fee_profiles.json; home- profiles are saved here.",
  profiles: [...DATA.profiles.map((p) => ({ ...p, source: "shipped", versions: null })), HOME] };
const editable = () => Promise.resolve({ meta: META, data: EDITABLE } as unknown);

function form() {
  return within(screen.getByRole("form", { name: "Save a scenario fee profile for this home" }));
}
function type(label: string | RegExp, value: string) {
  fireEvent.change(form().getByLabelText(label), { target: { value } });
}

describe("percent and decimal strings", () => {
  it("percentToFraction is the exact inverse of fractionToPercent", () => {
    const cases: [string, string][] = [["1.1", "0.011"], ["0.15", "0.0015"], ["100", "1"], ["50", "0.5"], ["0", "0"],
      ["12.5", "0.125"], ["0.001", "0.00001"], ["007", "0.07"], ["1.25", "0.0125"]];
    for (const [pct, frac] of cases) {
      expect(percentToFraction(pct)).toBe(frac);
      expect(fractionToPercent(frac)).toBe(pct.replace(/^0+(?=\d)/, ""));
    }
    for (const odd of ["", "abc", "-1", ".5", "1e2", "1,5"]) expect(percentToFraction(odd)).toBeNull();
  });

  it("plainDecimal reads the service's exponent form back as plain digits (review 6)", () => {
    expect(plainDecimal("1E-7")).toBe("0.0000001");
    expect(plainDecimal("1.5E+2")).toBe("150");
    expect(plainDecimal("2.5E-1")).toBe("0.25");
    expect(plainDecimal("1E+1")).toBe("10");
    expect(plainDecimal("0.0015")).toBe("0.0015");                     // already plain: unchanged
    const d = draftOf(profile("home-tiny", "scenario", "SCENARIO", { label: "Tiny", currency: "EGP", buy_rate: "1E-7",
      fixed_per_order: "2", effective_from: "2026-11-01" }, { source: "home" }) as never);
    expect(d.buyPct).toBe("0.00001");
    expect(bodyOf(d)).toMatchObject({ body: { buy_rate: "0.0000001", fixed_per_order: "2" } });
  });

  it("cmpDecimal compares without floating point", () => {
    expect(cmpDecimal("10", "9.99")).toBe(1);
    expect(cmpDecimal("5", "5.000")).toBe(0);
    expect(cmpDecimal("0.1", "0.10000000000000001")).toBe(-1);
    expect(cmpDecimal("007", "7")).toBe(0);
  });
});

describe("bodyOf asks the service's rules first", () => {
  const base = { ...BLANK, suffix: "broker-a", label: "Broker A", effective: "2026-11-01", buyPct: "0.15" };
  it("builds the exact body, rates as fractions and currency upper-cased", () => {
    expect(bodyOf({ ...base, currency: "egp", sellPct: "0.175", min: "5" })).toEqual({ body: {
      profile_id: "home-broker-a", label: "Broker A", currency: "EGP", effective_from: "2026-11-01",
      buy_rate: "0.0015", sell_rate: "0.00175", min_per_order: "5" } });
  });
  it.each([
    [{ suffix: "Broker" }, "lowercase"], [{ suffix: "a".repeat(48) }, "47"], [{ label: " " }, "label"],
    [{ currency: "EG" }, "three-letter"], [{ effective: "" }, "date"], [{ buyPct: "abc" }, "plain percentage"],
    [{ buyPct: "100" }, "below 100%"], [{ min: "5", max: "4" }, "maximum cannot be below"], [{ fixed: "2,5" }, "plain number"],
    [{ buyPct: "" }, "at least one fee above zero"], [{ buyPct: "0", fixed: "0.00", max: "50" }, "at least one fee above zero"],
    [{ max: "0" }, "maximum must be above zero"], [{ max: "0.00", min: "" }, "maximum must be above zero"],   // review 1
    [{ buyPct: "0." + "1".repeat(31) }, "more than 32 characters"],                                        // review 7
  ])("refuses %o", (change, msg) => {
    const r = bodyOf({ ...base, ...change });
    expect("refusal" in r && r.refusal).toContain(msg);
  });
  it("re-reading a saved profile gives back the same terms, without the service's SCENARIO prefix", () => {
    const d = draftOf(HOME as never);
    expect(d).toMatchObject({ suffix: "broker-a", label: "Broker A", buyPct: "0.15", sellPct: "0.15", min: "5", max: "", effective: "2026-11-01" });
    expect(bodyOf(d)).toEqual({ body: { profile_id: "home-broker-a", label: "Broker A", currency: "EGP",
      effective_from: "2026-11-01", buy_rate: "0.0015", sell_rate: "0.0015", min_per_order: "5" } });
  });
});

describe("the edit form", () => {
  it("is shown only when the service says profiles are editable, and only home profiles get an edit control", async () => {
    feeProfiles.mockImplementation(editable);
    show();
    const home = within(await screen.findByRole("article", { name: "home-broker-a" }));
    expect(home.getByText("Saved in this home · 2 versions")).toBeTruthy();
    expect(home.getByRole("button", { name: "Edit home-broker-a" })).toBeTruthy();
    for (const id of ["owner-flat-egp2", "scenario-pct-1.1", "egx-broker-schedule"]) {
      expect(within(card(id)).queryByRole("button")).toBeNull();
      expect(within(card(id)).queryByText(/Saved in this home/)).toBeNull();
    }
    expect(form().getByRole("button", { name: "Save scenario profile" })).toBeTruthy();
  });

  it("Edit fills the form; the exact values are shown and sent to this home", async () => {
    feeProfiles.mockImplementation(editable);
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit home-broker-a" }));
    expect((form().getByLabelText("Buy (% of trade value)") as HTMLInputElement).value).toBe("0.15");
    expect((form().getByLabelText("Label: what it models") as HTMLInputElement).value).toBe("Broker A");
    type("Buy (% of trade value)", "0.2");
    expect(form().getByText(/buy_rate=0\.002 /)).toBeTruthy();
    const save = form().getByRole("button", { name: "Save scenario profile" }) as HTMLButtonElement;
    await vi.waitFor(() => expect(save.disabled).toBe(false));            // enabled once the session is known
    const before = feeProfiles.mock.calls.length;
    fireEvent.click(save);
    await screen.findByText("Saved home-broker-a version 2.");
    expect(saveFeeProfile).toHaveBeenCalledWith({ profile_id: "home-broker-a", label: "Broker A", currency: "EGP",
      effective_from: "2026-11-01", buy_rate: "0.002", sell_rate: "0.0015", min_per_order: "5" }, HOME_ID);
    expect(screen.getByText("SCENARIO ASSUMPTION saved.")).toBeTruthy();
    await vi.waitFor(() => expect(feeProfiles.mock.calls.length).toBeGreaterThan(before));   // the list is read again
    fireEvent.click(screen.getByRole("button", { name: "Edit home-broker-a" }));           // observation 2026-11-10
    await vi.waitFor(() => expect(screen.queryByText("Saved home-broker-a version 2.")).toBeNull());
  });

  it("review 3: typing clears an earlier answer, and Edit and Clear wait while a save is in flight", async () => {
    feeProfiles.mockImplementation(editable);
    let finish: (v: unknown) => void = () => {};
    saveFeeProfile.mockImplementationOnce(() => new Promise((r) => { finish = r; }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit home-broker-a" }));
    const save = form().getByRole("button", { name: "Save scenario profile" }) as HTMLButtonElement;
    await vi.waitFor(() => expect(save.disabled).toBe(false));
    fireEvent.click(save);
    await vi.waitFor(() => expect((screen.getByRole("button", { name: "Edit home-broker-a" }) as HTMLButtonElement).disabled).toBe(true));
    expect((form().getByRole("button", { name: "Clear form" }) as HTMLButtonElement).disabled).toBe(true);
    expect((form().getByLabelText("Minimum (EGP per order)") as HTMLInputElement).matches(":disabled")).toBe(true);
    finish({ meta: META, data: { ok: true, message: "Saved home-broker-a version 3.", effect: "" } });
    expect((await screen.findByRole("status")).textContent).toContain("Saved home-broker-a version 3.");   // announced
    await vi.waitFor(() => expect((screen.getByRole("button", { name: "Edit home-broker-a" }) as HTMLButtonElement).disabled).toBe(false));
    type("Minimum (EGP per order)", "7");
    expect(screen.queryByText("Saved home-broker-a version 3.")).toBeNull();
  });

  it("review 4: the not-ready hint is not an alert and describes the save button", async () => {
    feeProfiles.mockImplementation(editable);
    show();
    await screen.findByRole("article", { name: "home-broker-a" });
    type("Profile name (after home-)", "x");
    expect(screen.queryByRole("alert")).toBeNull();
    const hint = form().getByText(/Not ready to save/).closest("p") as HTMLElement;
    expect(form().getByRole("button", { name: "Save scenario profile" }).getAttribute("aria-describedby")).toBe(hint.id);
  });

  it("an untouched form invites input instead of warning", async () => {
    feeProfiles.mockImplementation(editable);
    show();
    await screen.findByRole("article", { name: "home-broker-a" });
    expect(form().getByText(/Fill in a name, a label/)).toBeTruthy();
    expect(form().queryByText(/Not ready to save/)).toBeNull();
  });

  it("shows a refusal as given and does not re-read the list", async () => {
    feeProfiles.mockImplementation(editable);
    saveFeeProfile.mockImplementationOnce(() => Promise.resolve({ meta: META,
      data: { ok: false, message: "Refused: home-owner-flat-egp2 is a shipped profile.", effect: "" } }));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit home-broker-a" }));
    const save = form().getByRole("button", { name: "Save scenario profile" }) as HTMLButtonElement;
    await vi.waitFor(() => expect(save.disabled).toBe(false));
    const before = feeProfiles.mock.calls.length;
    fireEvent.click(save);
    await screen.findByText("Refused: home-owner-flat-egp2 is a shipped profile.");
    expect(feeProfiles.mock.calls.length).toBe(before);
    // announced once, as an alert, not again by the polite status region (re-review d)
    expect(screen.getByRole("alert").textContent).toContain("Refused: home-owner-flat-egp2");
    expect(screen.getByRole("status").textContent).toBe("");
  });

  it("a zero-cost profile cannot be sent, and says why", async () => {
    feeProfiles.mockImplementation(editable);
    show();
    await screen.findByRole("article", { name: "home-broker-a" });
    type("Profile name (after home-)", "free");
    type("Label: what it models", "Free trading");
    type("Applies from", "2026-11-01");
    type(/^Maximum/, "10");
    expect(form().getByText(/A zero-cost profile is not accepted/)).toBeTruthy();
    expect((form().getByRole("button", { name: "Save scenario profile" }) as HTMLButtonElement).disabled).toBe(true);
    expect(saveFeeProfile).not.toHaveBeenCalled();
  });

  it("nothing is sent before the service's session (and so its home) is known", async () => {
    feeProfiles.mockImplementation(editable);
    session.mockImplementation(() => new Promise(() => {}));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit home-broker-a" }));
    expect(form().getByText(/Waiting for the local service's session/)).toBeTruthy();
    const save = form().getByRole("button", { name: "Save scenario profile" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.click(save);
    expect(saveFeeProfile).not.toHaveBeenCalled();
  });
});
