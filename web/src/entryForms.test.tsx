// @vitest-environment jsdom
// The owner entry form lifecycle, driven through the real component (only the network call is replaced):
// success locks the form, an explicit new entry gets a new submission id, a lost response is retried with the same id,
// and a refusal leaves the form editable.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const action = vi.fn();
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return { ...real, api: { ...real.api, action: (...a: unknown[]) => action(...a) } };
});

import { ApiError } from "./api";
import { TradeForm } from "./entryForms";

const SECS = [{ id: "DEMO-FXA", label: "FXA · Fixture Alpha" }];
const ok = (msg = "Recorded BUY fill: own:fill:1.") => ({ meta: {}, data: { ok: true, message: msg, effect: "No order was placed." } });

function mount() {
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={qc}><TradeForm secs={SECS} today="2025-08-18" /></QueryClientProvider>);
}

async function fill(u: ReturnType<typeof userEvent.setup>) {
  await u.selectOptions(screen.getByLabelText("Security"), "DEMO-FXA");
  await u.type(screen.getByLabelText("Quantity (shares)"), "10");
  await u.type(screen.getByLabelText("Price per share (EGP)"), "50.5");
}

const sid = (call: number) => (action.mock.calls[call]![1] as { submission_id: string }).submission_id;

beforeEach(() => action.mockReset());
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
