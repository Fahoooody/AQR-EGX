// @vitest-environment jsdom
// The owner entry form lifecycle, driven through the real component (only the network call is replaced):
// success locks the form, an explicit new entry gets a new submission id, a lost response is retried with the same id,
// and a refusal leaves the form editable.
import { QueryClient, type QueryClientConfig, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const action = vi.fn();
let ledgerFails = false;
// the reads behind the two portfolio views (simple page and terminal panel); each resolves from the constants below
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return {
    ...real,
    api: {
      ...real.api,
      action: (...a: unknown[]) => action(...a),
      session: () => Promise.resolve(SESSION),
      portfolio: () => Promise.resolve(PORTFOLIO),
      securities: () => Promise.resolve(SECURITIES),
      ledger: () => (ledgerFails ? Promise.reject(new Error("The ledger could not be read.")) : Promise.resolve(LEDGER)),
      equity: () => Promise.resolve({ meta: META, data: [] }),
      riskProfiles: () => Promise.resolve({ meta: META, data: { profiles: [], change_note: "" } }),
    },
  };
});

import { ApiError } from "./api";
import { setJournalStore } from "./pendingJournal";
import { MemoryJournal } from "./testing/journalStore";
import { CorrectionForm, resetEntryStateForTests, TradeForm } from "./entryForms";
import { PortfolioPage } from "./pages/Portfolio";
import type { TLedger, TReportRef } from "./schemas";
import { TermCtx, type TermValue } from "./terminal/context";
import { EntryPanel } from "./terminal/panels/portfolio";

const SECS = [{ id: "DEMO-FXA", label: "FXA · Fixture Alpha" }];
const META = { api_version: "egx-api/1", mode: "real", demo: false, origins: [], context: "REPORT_SNAPSHOT",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
// an OLDER report than today (8 October 2026 in Cairo), to show that its date is not borrowed for new entries
const REPORT = { report_id: "rep_1", as_of_session: "2026-10-06", issued_at: "2026-10-06T17:33:00Z", origin: "REAL",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null, is_latest: false } as TReportRef;
const PORTFOLIO = { meta: META, data: { book: { equity: "1000", available_cash: "1000", holdings_value: "0", cash_settled: "1000",
  pending_net: "0", receivables: "0", realized_pnl: "0", fees_total: "0", positions: 0, warnings: [] },
  positions: [], proposal: [], constraints: [], cost_model_label: "", practice: null, profile: {}, entries_note: "" } };
const SECURITIES = { meta: META, data: { total: 1, securities: [{ security_id: "DEMO-FXA", ticker: "FXA", name_en: "Fixture Alpha",
  name_ar: null, display_name: "Fixture Alpha", action: "ABSTAIN", action_label: "No recommendation", action_explain: "", price: null,
  currency: "EGP", price_session: null, price_status: "NONE", held_shares: null, net_opportunity: null, forecast_available: false,
  risk_level: null, reasons: [] }] } };
const LEDGER = { meta: META, data: { rows: [], correctable: [{ event_id: "fill_1", label: "Bought 10 FXA on 2026-10-01" }],
  account_id: "acct", note: "" } };
const SESSION = { meta: META, data: { token: "t", mode: "real", home_name: "test", home_id: "f".repeat(32), config_id: "",
  version: "1", write_actions: [] } };
/** A query client that already knows the session: the forms wait for it, since it names the production home their
 *  recovery copies belong to (pendingJournal.ts). */
function seeded(opts?: QueryClientConfig) {
  const qc = new QueryClient(opts);
  qc.setQueryData(["session"], SESSION);
  return qc;
}
const ok = (msg = "Recorded BUY fill: own:fill:1.") => ({ meta: {}, data: { ok: true, message: msg, effect: "No order was placed." } });

function mount() {
  const qc = seeded({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={qc}><TradeForm secs={SECS} today="2025-08-18" /></QueryClientProvider>);
}

async function fill(u: ReturnType<typeof userEvent.setup>) {
  await u.selectOptions(await screen.findByLabelText("Security"), "DEMO-FXA");   // the form shows once the journal is read
  await u.type(screen.getByLabelText("Quantity (shares)"), "10");
  await u.type(screen.getByLabelText("Price per share (EGP)"), "50.5");
}

const sid = (call: number) => (action.mock.calls[call]![1] as { submission_id: string }).submission_id;

beforeEach(() => { action.mockReset(); ledgerFails = false; resetEntryStateForTests(); localStorage.clear(); setJournalStore(new MemoryJournal()); });   // braces: not a teardown hook
afterEach(cleanup);

describe("trade entry form", () => {
  it("locks after a success, so another click cannot record a second copy", async () => {
    const u = userEvent.setup();
    action.mockResolvedValue(ok());
    mount();
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/Recorded BUY fill/);
    expect(action).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("button", { name: "Record this trade" })).toBeNull();
    expect(screen.getByLabelText("Quantity (shares)").matches(":disabled")).toBe(true);           // locked via its fieldset
    expect((screen.getByLabelText("Quantity (shares)") as HTMLInputElement).value).toBe("10");   // what was saved stays visible
    expect(action).toHaveBeenCalledTimes(1);
  });

  it("records an intentionally identical later trade only through an explicit new entry with a new id", async () => {
    const u = userEvent.setup();
    action.mockResolvedValue(ok());
    mount();
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await u.click(await screen.findByRole("button", { name: "Record another entry" }));
    expect((screen.getByLabelText("Quantity (shares)") as HTMLInputElement).value).toBe("");     // cleared
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await waitFor(() => expect(action).toHaveBeenCalledTimes(2));
    expect(sid(1)).not.toBe(sid(0));
  });

  it("retries a lost response with the same submission id", async () => {
    const u = userEvent.setup();
    action.mockRejectedValueOnce(new ApiError(0, "offline", "Not sent: the local service is not reachable."))
      .mockResolvedValueOnce(ok("Already recorded (same submission): own:fill:1. Nothing was duplicated."));
    mount();
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/outcome is unknown/);
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(action).toHaveBeenCalledTimes(2);
    expect(sid(1)).toBe(sid(0));
  });

  it("keeps the form editable after a refusal (nothing was written)", async () => {
    const u = userEvent.setup();
    action.mockResolvedValueOnce({ meta: {}, data: { ok: false, message: "Refused: short selling is not supported.", effect: "" } });
    mount();
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/short selling/);
    expect(screen.getByLabelText("Quantity (shares)").matches(":disabled")).toBe(false);
    expect(screen.getByRole("button", { name: "Record this trade" })).toBeTruthy();
  });
});

// ------------------------------------------------------------------------------------------------ F2: lost response
// A "server" that commits the first send of a submission but loses the response, and answers a repeat of the same
// submission id with "already recorded" without writing again. `entries` is what actually reached the ledger.
function loseFirstResponse() {
  const entries = new Map<string, unknown>();
  let lost = false;
  action.mockImplementation(async (_kind: string, body: { submission_id: string }) => {
    if (entries.has(body.submission_id)) {
      return ok("Already recorded (same submission): own:correction:1. Nothing was duplicated.");
    }
    entries.set(body.submission_id, body);
    if (!lost) {
      lost = true;
      throw new ApiError(0, "offline", "Not sent: the local service is not reachable.");
    }
    return ok("Recorded correction: own:correction:1.");
  });
  return entries;
}

const ledgerOf = (correctable: { event_id: string; label: string }[]) => ({ correctable }) as unknown as TLedger;
const WITH_TARGET = ledgerOf([{ event_id: "fill_1", label: "Bought 10 FXA on 2026-10-01" }]);
const NO_TARGET = ledgerOf([]);

function mountCorrection(ledger: TLedger) {
  const qc = seeded({ defaultOptions: { mutations: { retry: false } } });
  const form = (l: TLedger) => (
    <QueryClientProvider client={qc}><CorrectionForm ledger={l} secs={SECS} today="2026-10-08" /></QueryClientProvider>
  );
  const view = render(form(ledger));
  return { refresh: (l: TLedger) => view.rerender(form(l)) };
}

async function sendCorrection(u: ReturnType<typeof userEvent.setup>) {
  await u.selectOptions(await screen.findByLabelText("Entry to correct"), "fill_1");
  await u.type(screen.getByLabelText("Why (required)"), "Typed the wrong price");
  await u.click(screen.getByRole("button", { name: "Record correction" }));
  await screen.findByText(/outcome is unknown/);
}

describe("correction recovery after a lost response", () => {
  it("still offers the safe resend when the refreshed ledger has no correctable target, and records exactly once", async () => {
    const u = userEvent.setup();
    const entries = loseFirstResponse();
    const m = mountCorrection(WITH_TARGET);
    await sendCorrection(u);
    expect(entries.size).toBe(1);                       // the first send committed; only its response was lost

    m.refresh(NO_TARGET);                               // the ledger refresh: the correction removed the target

    expect(screen.queryByText("No recorded entries to correct yet.")).toBeNull();
    expect(screen.getByText(/outcome is unknown/)).toBeTruthy();
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded \(same submission\)/);

    expect(action).toHaveBeenCalledTimes(2);
    expect(action.mock.calls[1]).toEqual(action.mock.calls[0]);   // same action, same submission id, identical body
    expect(sid(1)).toBe(sid(0));
    expect(entries.size).toBe(1);                       // exactly one financial write overall
  });

  it("keeps showing what was sent, although that entry is no longer in the target list", async () => {
    const u = userEvent.setup();
    loseFirstResponse();
    const m = mountCorrection(WITH_TARGET);
    await sendCorrection(u);
    m.refresh(NO_TARGET);
    expect((screen.getByLabelText("Entry to correct") as HTMLSelectElement).value).toBe("fill_1");
    expect((screen.getByLabelText("Why (required)") as HTMLInputElement).value).toBe("Typed the wrong price");
  });

  it("resends the replacement trade of a lost correction unchanged", async () => {
    const u = userEvent.setup();
    const entries = loseFirstResponse();
    const m = mountCorrection(WITH_TARGET);
    await u.selectOptions(await screen.findByLabelText("Entry to correct"), "fill_1");
    await u.type(screen.getByLabelText("Why (required)"), "Wrong price");
    await u.click(screen.getByRole("checkbox"));
    await u.selectOptions(screen.getByLabelText("Security"), "DEMO-FXA");
    await u.type(screen.getByLabelText("Quantity (shares)"), "10");
    await u.type(screen.getByLabelText("Price per share (EGP)"), "51");
    await u.click(screen.getByRole("button", { name: "Record correction" }));
    await screen.findByText(/outcome is unknown/);
    m.refresh(NO_TARGET);
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(action.mock.calls[1]).toEqual(action.mock.calls[0]);
    expect((action.mock.calls[1]![1] as { replacement: { price: string } }).replacement.price).toBe("51");
    expect(entries.size).toBe(1);
  });

  it("freezes the submitted values while the outcome is unknown, so a retry cannot send different ones", async () => {
    const u = userEvent.setup();
    action.mockRejectedValueOnce(new ApiError(0, "offline", "Not sent: the local service is not reachable."))
      .mockResolvedValueOnce(ok("Already recorded (same submission): own:fill:1. Nothing was duplicated."));
    render(<QueryClientProvider client={seeded()}><TradeForm secs={SECS} today="2025-08-18" /></QueryClientProvider>);
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/outcome is unknown/);
    expect(screen.getByLabelText("Quantity (shares)").matches(":disabled")).toBe(true);
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(action.mock.calls[1]).toEqual(action.mock.calls[0]);
  });

  it("still says there is nothing to correct when no correction exists and no target is available", async () => {
    mountCorrection(NO_TARGET);
    expect(await screen.findByText("No recorded entries to correct yet.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Record correction" })).toBeNull();
  });

  it("still offers a new correction (a new submission id) after the retry is resolved and a target is listed again", async () => {
    const u = userEvent.setup();
    loseFirstResponse();
    const m = mountCorrection(WITH_TARGET);
    await sendCorrection(u);
    m.refresh(NO_TARGET);
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    m.refresh(ledgerOf([{ event_id: "fill_2", label: "Bought 5 FXA on 2026-10-02" }]));
    await u.click(screen.getByRole("button", { name: "Record another entry" }));
    await u.selectOptions(screen.getByLabelText("Entry to correct"), "fill_2");
    await u.type(screen.getByLabelText("Why (required)"), "Wrong day");
    await u.click(screen.getByRole("button", { name: "Record correction" }));
    await waitFor(() => expect(action).toHaveBeenCalledTimes(3));
    expect(sid(2)).not.toBe(sid(0));
  });
});

// ------------------------------------------------------------------------------------------------ F3: entry dates
const DEMO_NOTE = /Demo: dates default to the demo report's session/;

function freshClient() {
  return seeded({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
}

function mountPage(mode: "demo" | "real") {
  render(
    <QueryClientProvider client={freshClient()}>
      <PortfolioPage rid="rep_1" report={REPORT} url={{ view: "portfolio" }} go={() => undefined} theme="light" mode={mode} />
    </QueryClientProvider>,
  );
}

function mountPanel(mode: "demo" | "real") {
  const value: TermValue = { mode, theme: "dark", url: { view: "overview" }, go: () => undefined, report: REPORT, rid: "rep_1",
    staging: mode === "real", openPanel: () => undefined };
  render(<QueryClientProvider client={freshClient()}><TermCtx.Provider value={value}><EntryPanel /></TermCtx.Provider></QueryClientProvider>);
}

const val = (label: string) => (screen.getByLabelText(label) as HTMLInputElement).value;

describe("entry dates: new entries default to today in Cairo, not to the selected report's date", () => {
  beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); });   // only the clock; promises and timers stay real
  afterEach(() => { vi.useRealTimers(); });

  it("simple view, real mode: the trade, cash and correction forms start on today's Cairo date", async () => {
    vi.setSystemTime(new Date("2026-10-07T22:30:00Z"));            // 01:30 on 8 October in Cairo (UTC+3)
    const u = userEvent.setup();
    mountPage("real");
    await screen.findByRole("form", { name: "Record a trade" });
    expect(val("Trade date")).toBe("2026-10-08");
    await u.click(screen.getByRole("button", { name: "Cash" }));
    expect(val("Date")).toBe("2026-10-08");
    await u.click(screen.getByRole("button", { name: "Correct an entry" }));
    await screen.findByLabelText("Correction date");
    expect(val("Correction date")).toBe("2026-10-08");
    await u.click(screen.getByRole("checkbox"));                    // the replacement trade's own date
    const corr = within(screen.getByRole("form", { name: "Record a correction" }));   // the other forms stay mounted, hidden
    expect((corr.getByLabelText("Trade date") as HTMLInputElement).value).toBe("2026-10-08");
    expect(screen.queryByText(DEMO_NOTE)).toBeNull();
  });

  it("terminal panel, real mode: the trade, cash and correction forms start on today's Cairo date", async () => {
    vi.setSystemTime(new Date("2026-10-07T22:30:00Z"));
    mountPanel("real");
    await screen.findByLabelText("Correction date");
    expect(val("Trade date")).toBe("2026-10-08");
    expect(val("Date")).toBe("2026-10-08");
    expect(val("Correction date")).toBe("2026-10-08");
    expect(screen.queryByText(DEMO_NOTE)).toBeNull();
  });

  it("uses UTC+2 in winter (31 December 22:30Z is 1 January in Cairo)", async () => {
    vi.setSystemTime(new Date("2026-12-31T22:30:00Z"));
    mountPage("real");
    await screen.findByRole("form", { name: "Record a trade" });
    expect(val("Trade date")).toBe("2027-01-01");
  });

  it("demo mode keeps the demo report's session as the default and says so in the form", async () => {
    vi.setSystemTime(new Date("2026-10-07T22:30:00Z"));
    const u = userEvent.setup();
    mountPage("demo");
    const trade = within(await screen.findByRole("form", { name: "Record a trade" }));   // the other forms stay mounted, hidden
    expect((trade.getByLabelText("Trade date") as HTMLInputElement).value).toBe("2026-10-06");
    expect(trade.getByText(DEMO_NOTE)).toBeTruthy();
    await u.click(screen.getByRole("button", { name: "Cash" }));
    const cash = within(screen.getByRole("form", { name: "Record a cash movement" }));
    expect((cash.getByLabelText("Date") as HTMLInputElement).value).toBe("2026-10-06");
    expect(cash.getByText(DEMO_NOTE)).toBeTruthy();
  });

  it("demo mode in the terminal panel also keeps the demo session and says so", async () => {
    vi.setSystemTime(new Date("2026-10-07T22:30:00Z"));
    mountPanel("demo");
    await screen.findByLabelText("Correction date");
    expect(val("Trade date")).toBe("2026-10-06");
    expect(val("Date")).toBe("2026-10-06");
    expect(val("Correction date")).toBe("2026-10-06");
    expect(screen.getAllByText(DEMO_NOTE).length).toBeGreaterThan(0);
  });

  it("'Record another entry' returns to the current Cairo date, not the report's date", async () => {
    vi.setSystemTime(new Date("2026-10-07T22:30:00Z"));
    action.mockResolvedValue(ok());
    const u = userEvent.setup();
    mountPage("real");
    await screen.findByRole("form", { name: "Record a trade" });
    await fill(u);
    fireEvent.change(screen.getByLabelText("Trade date"), { target: { value: "2026-09-30" } });   // an explicit choice
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/Recorded BUY fill/);
    expect(val("Trade date")).toBe("2026-09-30");                    // what was saved stays as entered
    vi.setSystemTime(new Date("2026-10-08T22:30:00Z"));               // the page was left open past midnight
    await u.click(screen.getByRole("button", { name: "Record another entry" }));
    expect(val("Trade date")).toBe("2026-10-09");                    // today in Cairo at that moment
  });

  it("keeps a date the user typed when the default changes on a re-render", async () => {
    const qc = freshClient();
    const form = (today: string) => <QueryClientProvider client={qc}><TradeForm secs={SECS} today={today} /></QueryClientProvider>;
    const view = render(form("2026-10-08"));
    fireEvent.change(await screen.findByLabelText("Trade date"), { target: { value: "2026-09-30" } });
    view.rerender(form("2026-10-09"));
    expect(val("Trade date")).toBe("2026-09-30");
  });

  it("keeps the date of a pending submission, and resends it, when the default changes on a re-render", async () => {
    action.mockRejectedValueOnce(new ApiError(0, "offline", "Not sent: the local service is not reachable."))
      .mockResolvedValueOnce(ok("Already recorded (same submission): own:fill:1. Nothing was duplicated."));
    const u = userEvent.setup();
    const qc = freshClient();
    const form = (today: string) => <QueryClientProvider client={qc}><TradeForm secs={SECS} today={today} /></QueryClientProvider>;
    const view = render(form("2026-10-08"));
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/outcome is unknown/);
    view.rerender(form("2026-10-09"));
    expect(val("Trade date")).toBe("2026-10-08");
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(action.mock.calls[1]).toEqual(action.mock.calls[0]);
    expect((action.mock.calls[1]![1] as { trade_date: string }).trade_date).toBe("2026-10-08");
  });
});

describe("a pending submission belongs to the submission, not to the mounted form (review of the F2 repair)", () => {
  it("an unknown outcome survives the form being unmounted and mounted again (page error, navigation)", async () => {
    action.mockRejectedValueOnce(new ApiError(0, "offline", "Not sent: the local service is not reachable."))
      .mockResolvedValueOnce(ok("Already recorded (same submission): own:fill:1. Nothing was duplicated."));
    const u = userEvent.setup();
    mount();
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/outcome is unknown/);
    cleanup();                                                       // the whole form goes away (error state, other page)
    mount();                                                         // and comes back
    expect((screen.getByLabelText("Quantity (shares)") as HTMLInputElement).value).toBe("10");
    expect(screen.getByLabelText("Quantity (shares)").matches(":disabled")).toBe(true);
    await u.click(screen.getByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(action).toHaveBeenCalledTimes(2);
    expect(action.mock.calls[1]).toEqual(action.mock.calls[0]);
  });

  it("a send still in flight when the form is unmounted reports its outcome to the remounted form", async () => {
    let answer!: (v: unknown) => void;
    action.mockImplementationOnce(() => new Promise((res) => { answer = res; }));
    const u = userEvent.setup();
    mount();
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    cleanup();
    mount();
    expect(screen.getByRole("button", { name: "Recording…" })).toBeTruthy();
    answer(ok());
    await screen.findByText(/Recorded BUY fill/);
    expect(screen.getByRole("button", { name: "Record another entry" })).toBeTruthy();
    expect(action).toHaveBeenCalledTimes(1);
  });

  it("terminal panel: a failed ledger refetch keeps the correction form with its frozen submission", async () => {
    const entries = loseFirstResponse();
    const u = userEvent.setup();
    const qc = freshClient();
    const value: TermValue = { mode: "real", theme: "dark", url: { view: "overview" }, go: () => undefined, report: REPORT,
      rid: "rep_1", staging: true, openPanel: () => undefined };
    render(<QueryClientProvider client={qc}><TermCtx.Provider value={value}><EntryPanel /></TermCtx.Provider></QueryClientProvider>);
    await u.click(await screen.findByRole("button", { name: "Correction" }));
    const corr = within(await screen.findByRole("form", { name: "Record a correction" }));
    await u.selectOptions(corr.getByLabelText("Entry to correct"), "fill_1");
    await u.type(corr.getByLabelText("Why (required)"), "typed the wrong quantity");
    await u.click(corr.getByRole("button", { name: "Record correction" }));
    await screen.findByText(/outcome is unknown/);
    ledgerFails = true;
    await qc.invalidateQueries({ queryKey: ["ledger"] });           // the refetch fails
    await u.click(await within(screen.getByRole("form", { name: "Record a correction" })).findByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(entries.size).toBe(1);
  });
});

describe("an unknown outcome survives leaving the form (follow-up to audit F2)", () => {
  const loseThenAlready = () => action
    .mockRejectedValueOnce(new ApiError(0, "offline", "Not sent: the local service is not reachable."))
    .mockResolvedValueOnce(ok("Already recorded (same submission): own:fill:1. Nothing was duplicated."));

  it("simple view: switching to another form and back keeps the frozen submission and its safe resend", async () => {
    loseThenAlready();
    const u = userEvent.setup();
    mountPage("real");
    await screen.findByRole("form", { name: "Record a trade" });
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/outcome is unknown/);
    await u.click(screen.getByRole("button", { name: "Cash" }));
    await u.click(screen.getByRole("button", { name: "Purchase or sale" }));
    await u.click(await screen.findByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(action).toHaveBeenCalledTimes(2);
    expect(action.mock.calls[1]).toEqual(action.mock.calls[0]);
  });

  it("terminal panel: reloading the report's securities keeps the frozen submission and its safe resend", async () => {
    loseThenAlready();
    const u = userEvent.setup();
    const qc = freshClient();
    const panel = (rid: string) => {
      const value: TermValue = { mode: "real", theme: "dark", url: { view: "overview" }, go: () => undefined,
        report: { ...REPORT, report_id: rid }, rid, staging: true, openPanel: () => undefined };
      return <QueryClientProvider client={qc}><TermCtx.Provider value={value}><EntryPanel /></TermCtx.Provider></QueryClientProvider>;
    };
    const view = render(panel("rep_1"));
    await screen.findByRole("form", { name: "Record a trade" });
    await fill(u);
    await u.click(screen.getByRole("button", { name: "Record this trade" }));
    await screen.findByText(/outcome is unknown/);
    view.rerender(panel("rep_2"));                                   // another report: its securities load afresh
    await u.click(await screen.findByRole("button", { name: "Send again (safe)" }));
    await screen.findByText(/Already recorded/);
    expect(action).toHaveBeenCalledTimes(2);
    expect(action.mock.calls[1]).toEqual(action.mock.calls[0]);
  });
});

describe("both portfolio views explain the recovery that was verified (audit R1)", () => {
  for (const [name, mountView] of [["simple view", () => mountPage("real")], ["terminal panel", () => mountPanel("real")]] as const) {
    it(`${name}: an interrupted entry is kept by this browser across reloads and recorded at most once`, async () => {
      mountView();
      const note = (await screen.findAllByText(/Recording is not ordering/))[0]!.closest("div")!.textContent ?? "";
      expect(note).toMatch(/reloaded/);
      expect(note).toMatch(/at most once/);
      expect(note).toMatch(/this browser/);
      expect(note).toMatch(/private window/);
      expect(note).not.toMatch(/never records twice/);
    });
  }
});
