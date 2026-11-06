// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyLook, LOOK_KEY, resolveLook } from "./look";

describe("resolveLook", () => {
  it("is off by default", () => expect(resolveLook("", null)).toBe("current"));
  it("uses a valid stored choice", () => expect(resolveLook("", "lit")).toBe("lit"));
  it("ignores an invalid stored choice", () => expect(resolveLook("", "neon")).toBe("current"));
  it("lets the URL win in both directions", () => {
    expect(resolveLook("?look=lit", null)).toBe("lit");
    expect(resolveLook("?look=current", "lit")).toBe("current");
  });
  it("ignores an invalid URL value", () => expect(resolveLook("?look=neon", "lit")).toBe("lit"));
});

describe("applyLook", () => {
  const root = () => document.documentElement;
  beforeEach(() => { localStorage.clear(); root().removeAttribute("data-look"); window.history.replaceState(null, "", "/"); });
  afterEach(() => vi.restoreAllMocks());

  it("leaves the document unmarked and stores nothing by default", () => {
    expect(applyLook()).toBe("current");
    expect(root().hasAttribute("data-look")).toBe(false);
    expect(localStorage.getItem(LOOK_KEY)).toBeNull();
  });

  it("turns on from the URL and remembers it", () => {
    window.history.replaceState(null, "", "/?look=lit");
    applyLook();
    expect(root().getAttribute("data-look")).toBe("lit");
    window.history.replaceState(null, "", "/");
    applyLook();
    expect(root().getAttribute("data-look")).toBe("lit");
  });

  it("turns back off and removes the attribute", () => {
    localStorage.setItem(LOOK_KEY, "lit");
    applyLook();
    window.history.replaceState(null, "", "/?look=current");
    applyLook();
    expect(root().hasAttribute("data-look")).toBe(false);
    expect(localStorage.getItem(LOOK_KEY)).toBe("current");
  });

  it("does not store an invalid request", () => {
    window.history.replaceState(null, "", "/?look=neon");
    applyLook();
    expect(root().hasAttribute("data-look")).toBe(false);
    expect(localStorage.getItem(LOOK_KEY)).toBeNull();
  });

  it("still works when storage is blocked", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    window.history.replaceState(null, "", "/?look=lit");
    expect(applyLook()).toBe("lit");
    expect(root().getAttribute("data-look")).toBe("lit");
  });
});
