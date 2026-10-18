// A fetch stub for the synthetic demo page only. It answers the two readiness endpoints from local fixtures so the panel
// runs its real validation, rendering and error paths without a service, a review home or any network access. Nothing here
// is reachable from the application: `web/readiness-demo.html` is a separate entry that is not part of the build input.
import { CANDIDATE_LIST, candidateDetail, META } from "./fixtures";

export type Scenario = "loaded" | "empty" | "error" | "loading";

const json = (body: unknown, status = 200): Response =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

export function installStub(scenario: Scenario): void {
  window.fetch = (async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
    if (scenario === "loading") return new Promise<Response>(() => undefined);      // stays pending on purpose
    if (scenario === "error") {
      return json({ error: { code: "unavailable", message: "Synthetic demo: the local service is not reachable." } }, 503);
    }
    if (url.includes("/staging/candidates/")) {
      const id = decodeURIComponent(url.split("/staging/candidates/")[1]!.split("?")[0]!);
      return json(candidateDetail(id));
    }
    if (url.includes("/staging/candidates")) {
      return json(scenario === "empty"
        ? { meta: META, data: { ...CANDIDATE_LIST.data, imported: false, histories: [] } }
        : CANDIDATE_LIST);
    }
    return json({ error: { code: "not_found", message: `Synthetic demo: no fixture for ${url}` } }, 404);
  }) as typeof fetch;
}
