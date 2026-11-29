// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";
import { HydrogenAgent } from "./shell/HydrogenAgent";
import { ErrorBoundary } from "./ui";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("HydrogenAgent drawer & ErrorBoundary recovery", () => {
  it("loads agent status, sends commands, renders traces, and dispatches UI actions", async () => {
    vi.spyOn(api, "agentStatus").mockResolvedValue({
      meta: {
        api_version: "egx-api/1",
        mode: "real",
        demo: false,
        origins: ["REAL"],
        context: "SESSION",
        generated_at: "2026-11-29T13:00:00Z",
        report: null,
        notes: [],
      },
      data: {
        agent_name: "Hydrogen",
        model: "gemini-4-hydrogen",
        mode: "gemini",
        gemini_configured: true,
        key_source: "GEMINI_API_KEY",
        app_mode: "real",
        private_cloud_tools_enabled: false,
        tools: [
          { name: "navigate_app", category: "ui", description: "Navigate", mutates_state: false, local_only: false },
          { name: "set_theme", category: "ui", description: "Theme", mutates_state: false, local_only: false },
        ],
      },
    });
    const chatSpy = vi.spyOn(api, "agentChat").mockResolvedValue({
      meta: {
        api_version: "egx-api/1",
        mode: "real",
        demo: false,
        origins: ["REAL"],
        context: "RESEARCH",
        generated_at: "2026-11-29T13:00:01Z",
        report: null,
        notes: [],
      },
      data: {
        ok: true,
        session_id: "sess_123",
        model: "gemini-4-hydrogen",
        mode: "gemini",
        reply: "Opened Research and switched to dark theme.",
        interaction_id: "int_1",
        tool_traces: [
          { tool: "navigate_app", arguments: { view: "research" }, ok: true, summary: "view=research", duration_ms: 4 },
        ],
        ui_actions: [
          { kind: "navigate", label: "Open research", params: { view: "research", anchor: "rs-enrichment" } },
          { kind: "set_theme", label: "Theme: dark", params: { theme: "dark" } },
        ],
      },
    });

    const onUiAction = vi.fn();
    wrap(
      <HydrogenAgent
        open={true}
        onClose={vi.fn()}
        uiContext={{ view: "home" }}
        onUiAction={onUiAction}
      />,
    );

    expect(await screen.findByText(/gemini-4-hydrogen · LIVE/i)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Command for Hydrogen"), {
      target: { value: "Open research and dark theme" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(chatSpy).toHaveBeenCalledWith({
        message: "Open research and dark theme",
        session_id: null,
        confirm_live_quota: false,
        ui_context: { view: "home" },
      });
    });

    expect(await screen.findByText("Opened Research and switched to dark theme.")).toBeTruthy();
    expect(screen.getByText(/navigate_app \(4ms\) · view=research/)).toBeTruthy();
    expect(screen.getByText("UI: Open research")).toBeTruthy();
    expect(onUiAction).toHaveBeenCalledTimes(2);
    expect(onUiAction).toHaveBeenNthCalledWith(1, {
      kind: "navigate",
      label: "Open research",
      params: { view: "research", anchor: "rs-enrichment" },
    });
  });

  it("resets ErrorBoundary automatically when resetKey changes", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    function Boom({ broken }: { broken: boolean }) {
      if (broken) throw new Error("Panel crashed");
      return <div>Recovered view</div>;
    }

    const { rerender } = render(
      <ErrorBoundary resetKey="research::">
        <Boom broken={true} />
      </ErrorBoundary>,
    );
    expect(screen.getByText("This screen encountered an unexpected error.")).toBeTruthy();

    rerender(
      <ErrorBoundary resetKey="system::">
        <Boom broken={false} />
      </ErrorBoundary>,
    );
    expect(screen.getByText("Recovered view")).toBeTruthy();
    spy.mockRestore();
  });
});
