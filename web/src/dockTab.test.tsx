// @vitest-environment jsdom
// T-067: panel tabs hold no control, and a panel is closed from its group's header instead.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { IDockviewHeaderActionsProps, IDockviewPanelHeaderProps } from "dockview-react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PanelTab } from "./dockTab";
import { CloseActive } from "./pages/Workspace";

afterEach(() => cleanup());

const noop = { dispose: () => undefined };

describe("PanelTab", () => {
  it("shows the panel title and contains no button or other focusable control", () => {
    const api = {
      title: "Find a security", id: "finder", isPinned: false,
      onDidTitleChange: () => noop, onDidChangePinned: () => noop, onDidActiveChange: () => noop,
      close: vi.fn(),
    };
    const { container } = render(<PanelTab {...({ api, containerApi: {}, params: {} } as unknown as IDockviewPanelHeaderProps)} />);
    expect(container.textContent).toContain("Find a security");
    expect(container.querySelector("button, a[href], input, select, textarea, [role=button], [tabindex]")).toBeNull();
  });
});

describe("Advanced workspace: CloseActive", () => {
  const props = (activePanel: unknown) => ({ activePanel } as unknown as IDockviewHeaderActionsProps);

  it("closes the group's active panel, named after it, by keyboard-reachable button", () => {
    const close = vi.fn();
    render(<CloseActive {...props({ id: "finder", title: "Find a security", api: { close } })} />);
    const btn = screen.getByRole("button", { name: "Close Find a security" });
    expect(btn.getAttribute("type")).toBe("button");
    fireEvent.click(btn);
    expect(close).toHaveBeenCalledTimes(1);
  });

  it("renders nothing for a group with no active panel", () => {
    const { container } = render(<CloseActive {...props(undefined)} />);
    expect(container.innerHTML).toBe("");
  });
});
