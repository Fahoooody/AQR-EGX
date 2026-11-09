// @vitest-environment jsdom
// Engine settings card (T-059): the fee profiles a run can use, read only. What is asserted is what a reader sees: the
// terms in plain words with units (never a float-rounded percentage, never a zero for a term that is not set), the
// identity a result is bound to, the default marker, where each profile can be used, and that nothing edits a profile.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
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
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api, feeProfiles: () => feeProfiles() } };
});

import { FeeProfiles } from "./schemas";
import { FeeProfilesSection, fractionToPercent } from "./pages/EngineSettings";

afterEach(() => { cleanup(); feeProfiles.mockReset(); feeProfiles.mockImplementation(ok); });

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
