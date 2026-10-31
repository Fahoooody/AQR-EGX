// @vitest-environment jsdom
// T-023 Acceptance 5. What this screen exists to guarantee, proved on the real component and the real schemas with only
// the network reads replaced: the two status vocabularies are printed apart and are not interchangeable; a
// record_key's "@" never rides in the address (the address carries the thread id, and a key that arrives there is
// reported invalid rather than silently dropped); saving sends only the fields the contract allows and re-reads the
// list to reopen what was written; a save the service refused changes nothing; and a pointer that was never checked
// says "not checked", never "not found".
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UrlState } from "./lib";

const META = {
  api_version: "egx-api/1", mode: "demo", demo: true, origins: ["DEMO", "FIXTURE"], context: "RESEARCH",
  generated_at: "2026-10-31T10:00:00Z", report: null, notes: [],
};
const THREAD = "t_0000000000000001";
const ISIN = "EGS60182C010";
// The service's own words (api/question_view.py SAVED_SENTENCE and SAVED_EFFECT), kept verbatim here so the page is
// measured against what the service actually answers rather than against a paraphrase invented in the test.
const SENTENCE = "It does not validate a strategy, change any gate, or authorise trading.";
const EFFECT = ("Nothing else changed: no report, gate, approval or order was touched and no number was computed. The "
  + "record is listed under Saved questions.");
// What the route puts in ``effect_note`` for every row it serves (api/question_view.py SAVED_SENTENCE).
const SERVED = `Saved as your conclusion. ${SENTENCE}`;

const H = vi.hoisted(() => ({
  list: null as unknown, detail: null as unknown, result: null as unknown,
  listCalls: 0, detailCalls: [] as string[], saveBodies: [] as unknown[],
}));
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return {
    ...real,
    api: {
      ...real.api,
      questions: () => { H.listCalls += 1; return Promise.resolve(H.list); },
      question: (tid: string) => {
        H.detailCalls.push(tid);
        return H.detail instanceof Error ? Promise.reject(H.detail) : Promise.resolve(H.detail);
      },
      saveQuestion: (body: unknown) => { H.saveBodies.push(body); return Promise.resolve(H.result); },
    },
  };
});

import { ApiError } from "./api";
import { parseUrl, toSearch } from "./lib";
import { envelope, SavedQuestionList, SavedQuestionRow } from "./schemas";
import { SavedQuestionsSection } from "./pages/SavedQuestions";

const refRow = (over: Record<string, unknown> = {}) => ({
  ref_kind: "report", ref_id: "rep_1", ref_digest: "d".repeat(64), pointer_status: "RESOLVED", pointer_note: "", ...over,
});

const row = (over: Record<string, unknown> = {}) => ({
  thread_id: THREAD, record_key: `${THREAD}@r1`, revision: 1, amends: null,
  question: "Does the FX carry idea still hold after the devaluation?", as_of_session: "2026-01-05",
  conclusion: "Not on this lens: the session range is too short to say.", disposition: "OPEN", disposition_reason: "",
  origin: "DEMO", recorded_at: "2026-10-31T10:00:00+00:00",
  security_id: null, security_label: null, join_status: null, join_note: "", effect_note: SERVED, refs: [], ...over,
});

const listEnvelope = (questions: unknown[], excluded_other_origin = 0) => ({
  meta: META, data: { questions, excluded_other_origin },
});

const detailEnvelope = (head: Record<string, unknown>, history: Record<string, unknown>[] = []) => ({
  meta: META, data: { question: head, history: history.length ? history : [head] },
});

const saved = (message: string) => ({ meta: META, data: { ok: true, message, effect: EFFECT } });

const patches: { patch: Partial<UrlState>; push: boolean | undefined }[] = [];

function Harness({ initial }: { initial: UrlState }) {
  const [url, setUrl] = useState<UrlState>(initial);
  return (
    <SavedQuestionsSection url={url} mode="demo"
      go={(patch, push) => { patches.push({ patch, push }); setUrl((u) => ({ ...u, ...patch })); }} />
  );
}

function mount(initial: UrlState) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><Harness initial={initial} /></QueryClientProvider>);
}

const theForm = async () => await screen.findByRole("form", { name: /Save a question/i });

beforeEach(() => {
  patches.length = 0;
  H.listCalls = 0;
  H.detailCalls.length = 0;
  H.saveBodies.length = 0;
  H.list = listEnvelope([]);
  H.detail = detailEnvelope(row());
  H.result = saved(`Recorded as ${THREAD}@r1. ${SENTENCE}`);
});

afterEach(cleanup);

describe("the q address key", () => {
  it("keeps a thread id, refuses a record key, and never writes an empty q", () => {
    expect(parseUrl(`?view=research&q=${THREAD}`)).toEqual({ view: "research", q: THREAD });
    // a record key (t_…@r2) cannot ride in the address: ID excludes "@" (lib.ts), so it is named, not dropped
    expect(parseUrl(`?view=research&q=${THREAD}%40r2`)).toEqual({ view: "research", invalid: ["q"] });
    expect(toSearch({ view: "research" })).toBe("?view=research");
    expect(parseUrl("?q=")).toEqual({ view: "overview" });
    expect(parseUrl(toSearch({ view: "research", ws: "research", q: THREAD }))).toEqual({
      view: "research", ws: "research", q: THREAD,
    });
  });
});

describe("the served shapes", () => {
  it("keeps join and pointer as two fields that are not interchangeable", () => {
    expect(SavedQuestionRow.safeParse(row()).success).toBe(true);
    expect(SavedQuestionRow.safeParse(row({ join_status: null })).success).toBe(true);          // join may be absent
    expect(SavedQuestionRow.safeParse(row({ join_status: "NOT_FOUND" })).success).toBe(false);   // a pointer word
    expect(SavedQuestionRow.safeParse(row({ refs: [refRow({ pointer_status: "JOINED" })] })).success).toBe(false);
    expect(SavedQuestionRow.safeParse(row({ refs: [{ ...refRow(), pointer_status: undefined }] })).success).toBe(false);
    expect(envelope(SavedQuestionList).safeParse(listEnvelope([row()])).success).toBe(true);
  });
});

describe("the Saved questions section", () => {
  it("lists each thread head with its question and join state", async () => {
    H.list = listEnvelope([row(), row({
      thread_id: "t_0000000000000002", record_key: "t_0000000000000002@r1",
      question: "Is the pairs screen still selecting anything?", join_status: "NOT_A_KEY",
      join_note: "Only an exact 12-character key joins a security; a ticker or a name stays your text.",
    })]);
    mount({ view: "research" });
    expect(await screen.findByText(/FX carry idea/)).toBeTruthy();
    expect(await screen.findByText(/pairs screen/)).toBeTruthy();
    expect(screen.getAllByText("Not a key")).toHaveLength(1);      // only the row that carries it
  });

  it("prints the join and the pointer checks of one record in two separate badges", async () => {
    H.detail = detailEnvelope(row({
      security_id: "SEC_A", security_label: "Alumni Phone", join_status: "JOINED",
      join_note: "Joined from the exact 12-character key you typed.",
      refs: [refRow(), refRow({ ref_kind: "quant", ref_id: "qexp_1", pointer_status: "NOT_CHECKED",
        pointer_note: "This pointer was not checked because no quant home is configured." })],
    }));
    mount({ view: "research", q: THREAD });
    const join = await screen.findByRole("group", { name: /Security join/i });
    const refs = screen.getByRole("group", { name: /Stored pointers/i });
    expect(within(join).getByText("Joined")).toBeTruthy();
    expect(within(join).getByText("Alumni Phone")).toBeTruthy();
    expect(within(refs).getByText("Resolved")).toBeTruthy();
    expect(within(refs).getByText("Not checked")).toBeTruthy();
    // neither vocabulary leaks into the other's line
    expect(within(join).queryByText(/Resolved|Not found|Not checked/)).toBeNull();
    expect(within(refs).queryByText(/Joined|Ambiguous|Not a key/)).toBeNull();
    // every badge says which vocabulary it belongs to
    expect(within(join).getByText("join")).toBeTruthy();
    expect(within(refs).getAllByText("check")).toHaveLength(2);
  });

  it("says a pointer that pinned nothing pins nothing, without repeating the word", async () => {
    // The live render of a free-text or missing pointer printed "· pinned nothing pinned": the fallback string carried
    // the word the sentence already supplies. The copy is part of what the owner reads, so it is asserted here.
    H.detail = detailEnvelope(row({
      refs: [refRow({ ref_kind: "security", ref_id: "FXA", ref_digest: "", pointer_status: "NOT_CHECKED",
        pointer_note: "Free text, not a resolved identity: nothing was looked up here." })],
    }));
    mount({ view: "research", q: THREAD });
    const refs = await screen.findByRole("group", { name: /Stored pointers/i });
    // "· pinned " and the digest are separate nodes, so the sentence is read off the line the way the browser renders it.
    const li = within(refs).getByText("FXA").closest("li");
    expect(li?.textContent).toMatch(/pinned nothing/);
    expect(li?.textContent).not.toMatch(/nothing pinned/);
  });

  it("says there is no security line rather than inventing a fourth join value", async () => {
    H.detail = detailEnvelope(row());
    mount({ view: "research", q: THREAD });
    const join = await screen.findByRole("group", { name: /Security join/i });
    expect(within(join).getByText(/no security line/i)).toBeTruthy();
    expect(join.querySelectorAll(".pill")).toHaveLength(0);
  });

  it("shows the conclusion, the disposition with its reason, the effect sentence and every revision", async () => {
    const r2 = row({ record_key: `${THREAD}@r2`, revision: 2, amends: `${THREAD}@r1`, disposition: "ABANDONED",
      disposition_reason: "The lens was the wrong one.", conclusion: "Dropped: nothing here answers it.",
      recorded_at: "2026-10-31T11:00:00+00:00" });
    H.detail = detailEnvelope(r2, [row(), r2]);
    mount({ view: "research", q: THREAD });
    await screen.findByRole("list", { name: /Revisions/i });
    // the head prints once as the record and once more inside its own history line: both are the stored text
    expect(screen.getAllByText(/Dropped: nothing here answers it\./)).toHaveLength(2);
    const disp = screen.getByRole("group", { name: /Where the question stands/i });
    expect(within(disp).getByText("Abandoned")).toBeTruthy();
    expect(within(disp).getByText(/The lens was the wrong one\./)).toBeTruthy();
    expect(screen.getByText(new RegExp(`Saved as your conclusion\\. ${SENTENCE}`))).toBeTruthy();
    const hist = screen.getByRole("list", { name: /Revisions/i });
    expect(within(hist).getAllByText("Open")).toHaveLength(1);
    // @r1 is printed twice: as its own revision and as the key @r2 amends
    expect(screen.getAllByText(`${THREAD}@r1`)).toHaveLength(2);
    expect(screen.getAllByText(`${THREAD}@r2`)).toHaveLength(1);
  });

  it("prints the sentence the service sent and keeps no copy of its own", async () => {
    // The page used to hold its own literal of the R-36 sentence, so route and page could drift apart unnoticed. Serving
    // different words proves what is on screen comes from the payload: a page printing its own copy would fail here.
    H.detail = detailEnvelope(row({ effect_note: "The service's words, and only the service's." }));
    mount({ view: "research", q: THREAD });
    expect(await screen.findByText("The service's words, and only the service's.")).toBeTruthy();
    expect(screen.queryByText(/Saved as your conclusion\./)).toBeNull();
  });

  it("refuses a row whose sentence is missing or blank rather than printing an empty note", () => {
    // Serving the sentence is only single authorship if a row that cannot say it is loud. Both shapes fail this schema —
    // absent and empty — and api.ts turns a failed safeParse into a visible "unexpected shape (effect_note)" error naming
    // the field (api.ts:30-33) instead of rendering a blank Note. The empty case is the one the service's own min_length
    // already refuses: the page is the second lock, not the only one, and it refuses it because a blank note is silent.
    const stripped: Record<string, unknown> = { ...row() };
    delete stripped.effect_note;
    expect(() => SavedQuestionRow.parse(stripped)).toThrow();
    expect(() => SavedQuestionRow.parse({ ...row(), effect_note: "" })).toThrow();
    expect(SavedQuestionRow.parse(row()).effect_note).toBe(SERVED);
  });

  it("shows a record key as text and never as a link", async () => {
    H.detail = detailEnvelope(row(), [row(), row({ record_key: `${THREAD}@r2`, revision: 2, amends: `${THREAD}@r1` })]);
    mount({ view: "research", q: THREAD });
    await screen.findByText(`${THREAD}@r2`);
    for (const a of screen.getAllByRole("link")) expect(a.getAttribute("href")).not.toContain("@");
  });

  it("names the condition when nothing is saved and links elsewhere", async () => {
    H.list = listEnvelope([]);
    mount({ view: "research" });
    const title = await screen.findByRole("heading", { name: /Nothing saved yet/i });
    const card = title.closest(".empty") as HTMLElement;
    expect(within(card).getAllByRole("link").length).toBeGreaterThanOrEqual(2);
    expect(card.textContent).toMatch(/form below/i);
  });

  it("counts the records it left out because they belong to another data origin", async () => {
    H.list = listEnvelope([row()], 3);
    mount({ view: "research" });
    expect(await screen.findByText(/3 .*another data origin/i)).toBeTruthy();
  });

  it("reports an address that is not a valid identifier and loads no record for it", async () => {
    H.list = listEnvelope([row()]);
    mount({ view: "research", invalid: ["q"] });
    expect(await screen.findByText(/not a valid identifier/i)).toBeTruthy();
    expect(await screen.findByText(/FX carry idea/)).toBeTruthy();
    expect(H.detailCalls).toEqual([]);
  });

  it("shows the service's own words for a thread that is not stored here", async () => {
    H.list = listEnvelope([row()]);
    H.detail = new ApiError(404, "not_found", "question thread t_9999999999999999 is not stored in this home");
    mount({ view: "research", q: "t_9999999999999999" });
    expect(await screen.findByText(/not stored in this home/i)).toBeTruthy();
    expect(await screen.findByText(/FX carry idea/)).toBeTruthy();     // the list still works
  });

  it("puts the thread in the address when a question is picked", async () => {
    H.list = listEnvelope([row()]);
    mount({ view: "research" });
    const link = await screen.findByRole("link", { name: /FX carry idea/i });
    expect(link.getAttribute("href")).toContain(`q=${THREAD}`);
    fireEvent.click(link);
    expect(patches.at(-1)?.patch).toEqual({ q: THREAD });
    expect(patches.at(-1)?.push).toBe(true);
  });
});

describe("saving from the form", () => {
  const fill = async (f: HTMLElement) => {
    fireEvent.change(within(f).getByLabelText(/The question, in your own words/i),
      { target: { value: "Did the gap fill?" } });
    fireEvent.change(within(f).getByLabelText(/session this question was asked under/i),
      { target: { value: "2026-01-05" } });
    fireEvent.change(within(f).getByLabelText(/Your conclusion/i),
      { target: { value: "It closed on the second session." } });
  };

  it("sends only the fields the contract allows, with the pointer lines it was given", async () => {
    const u = userEvent.setup();
    mount({ view: "research" });
    const f = await theForm();
    await fill(f);
    await u.selectOptions(within(f).getByLabelText(/Where this question stands/i), "ANSWERED");
    fireEvent.click(within(f).getByRole("button", { name: /Add a pointer/i }));
    const line = within(f).getByRole("group", { name: /Pointer 1/i });
    await u.selectOptions(within(line).getByLabelText(/Kind of record/i), "security");
    fireEvent.change(within(line).getByLabelText(/id or the words you typed/i), { target: { value: ISIN } });
    fireEvent.click(within(f).getByRole("button", { name: /Save this question/i }));
    await waitFor(() => expect(H.saveBodies).toHaveLength(1));
    const body = H.saveBodies[0] as Record<string, unknown>;
    expect(Object.keys(body).sort()).toEqual(
      ["as_of_session", "conclusion", "disposition", "disposition_reason", "question", "refs"]);
    expect(body).toMatchObject({
      question: "Did the gap fill?", as_of_session: "2026-01-05", conclusion: "It closed on the second session.",
      disposition: "ANSWERED", disposition_reason: "", refs: [{ ref_kind: "security", ref_id: ISIN }],
    });
  });

  it("offers exactly the five stored kinds and stops adding at the service's own limit", async () => {
    mount({ view: "research" });
    const f = await theForm();
    fireEvent.click(within(f).getByRole("button", { name: /Add a pointer/i }));
    const line = within(f).getByRole("group", { name: /Pointer 1/i });
    expect(within(line).getAllByRole("option").map((o) => (o as HTMLOptionElement).value))
      .toEqual(["report", "security", "library", "memory", "quant"]);
    const add = within(f).getByRole("button", { name: /Add a pointer/i });
    for (let i = 0; i < 25; i += 1) fireEvent.click(add);
    expect(within(f).getAllByRole("group", { name: /Pointer \d+/i })).toHaveLength(20);
    expect((add as HTMLButtonElement).disabled).toBe(true);
    expect(f.textContent).toMatch(/20 of 20/);
  });

  it("refuses a closed question without a reason before anything is sent", async () => {
    const u = userEvent.setup();
    mount({ view: "research" });
    const f = await theForm();
    await fill(f);
    await u.selectOptions(within(f).getByLabelText(/Where this question stands/i), "ABANDONED");
    fireEvent.click(within(f).getByRole("button", { name: /Save this question/i }));
    expect(await screen.findByText(/Abandoned needs a reason of at least 3 characters/i)).toBeTruthy();
    expect(H.saveBodies).toEqual([]);
    // the limits are the contract's own (api/contracts.py SavedQuestionIn: 200 / 2000 / 500)
    expect((within(f).getByLabelText(/The question, in your own words/i) as HTMLInputElement).maxLength).toBe(200);
    expect((within(f).getByLabelText(/Your conclusion/i) as HTMLTextAreaElement).maxLength).toBe(2000);
    expect((within(f).getByLabelText(/Why it closed/i) as HTMLInputElement).maxLength).toBe(500);
  });

  it("re-reads the list and reopens the thread the service named", async () => {
    mount({ view: "research" });
    const f = await theForm();
    await fill(f);
    const before = H.listCalls;
    fireEvent.click(within(f).getByRole("button", { name: /Save this question/i }));
    H.list = listEnvelope([row({ question: "Did the gap fill?" })]);
    expect(await screen.findByText(new RegExp(`Recorded as ${THREAD}@r1`))).toBeTruthy();
    await waitFor(() => expect(H.listCalls).toBeGreaterThan(before));
    await waitFor(() => expect(patches.at(-1)?.patch).toEqual({ q: THREAD }));
    expect(H.detailCalls).toContain(THREAD);
    expect(await screen.findByText(new RegExp(EFFECT))).toBeTruthy();
  });

  it("shows a refused write and changes neither the address nor the list", async () => {
    mount({ view: "research" });
    const f = await theForm();
    await fill(f);
    H.result = { meta: META, data: { ok: false, effect: "", message: "Refused: the daily job holds the write lock. Nothing was saved." } };
    const before = H.listCalls;
    fireEvent.click(within(f).getByRole("button", { name: /Save this question/i }));
    expect(await screen.findByText(/holds the write lock\. Nothing was saved\./i)).toBeTruthy();
    await new Promise((r) => setTimeout(r, 20));
    expect(H.listCalls).toBe(before);
    expect(patches.filter((p) => p.patch.q !== undefined)).toEqual([]);
  });

  it("states on the form itself what a save does not do", async () => {
    mount({ view: "research" });
    const f = await theForm();
    expect(f.textContent).toMatch(/0 gates touched/);
    expect(f.textContent).toMatch(/authorises a trade/);
  });
});
