// Review of the R1 repair: a page opened for one production home must never write to another. After a restart the page
// fetches a new session token from whatever service now answers at this address; if that service serves another home
// (for example real instead of demo on the same port), nothing is sent. Only fetch is replaced; synthetic values.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "SESSION",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
const HOME_A = "a".repeat(32);
const HOME_B = "b".repeat(32);
const posts: unknown[] = [];

function serve(home: string) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/session")) {
      return new Response(JSON.stringify({ meta: META, data: { token: `tok-${home.slice(0, 1)}`, mode: "demo", home_name: "h",
        home_id: home, config_id: "", version: "1", write_actions: [] } }), { status: 200 });
    }
    posts.push({ url, headers: init?.headers, body: init?.body });
    return new Response(JSON.stringify({ meta: META, data: { ok: true, message: "Recorded.", effect: "" } }), { status: 200 });
  }));
}

beforeEach(() => { posts.length = 0; vi.resetModules(); });
afterEach(() => { vi.unstubAllGlobals(); });

describe("a write goes only to the production home the page's entry belongs to", () => {
  it("refuses to send when the service now serves another home, and sends nothing", async () => {
    serve(HOME_B);
    const { api, ApiError } = await import("./api");
    const err = await api.action("record-fill", { quantity: "10" }, HOME_A).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as InstanceType<typeof ApiError>).code).toBe("home_changed");
    expect(posts).toHaveLength(0);
  });

  it("sends when the service serves the expected home (positive control)", async () => {
    serve(HOME_B);
    const { api } = await import("./api");
    const r = await api.action("record-fill", { quantity: "10" }, HOME_B);
    expect(r.data.ok).toBe(true);
    expect(posts).toHaveLength(1);
  });
});
