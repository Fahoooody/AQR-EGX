import { expect, test } from "@playwright/test";
import { composite, hex, measure, parseColor, ratio, required } from "./contrast";

// T-069: the measured-contrast helpers, proved without a browser.
test.describe("measured contrast helpers", () => {
  test("parses the computed colour forms Chromium returns, and refuses others", () => {
    expect(parseColor("rgb(17, 17, 20)")).toEqual([17, 17, 20, 1]);
    expect(parseColor("rgba(255, 255, 255, 0.6)")).toEqual([255, 255, 255, 0.6]);
    expect(parseColor("rgb(10 20 30 / 50%)")).toEqual([10, 20, 30, 0.5]);
    expect(parseColor("color(srgb 1 0 0.5 / 0.25)")).toEqual([255, 0, 127.5, 0.25]);
    expect(parseColor("color(srgb 0.2 0.4 0.6)")?.[3]).toBe(1);
    expect(parseColor("oklch(0.7 0.1 120)")).toBeNull();
    expect(parseColor("transparent")).toBeNull();
  });

  test("WCAG ratio: extremes, a known 4.5:1 boundary pair, and symmetry", () => {
    expect(ratio([255, 255, 255], [0, 0, 0])).toBeCloseTo(21, 5);
    expect(ratio([0x76, 0x76, 0x76], [255, 255, 255])).toBeCloseTo(4.54, 2);
    expect(ratio([0x77, 0x77, 0x77], [255, 255, 255])).toBeLessThan(4.5);
    expect(ratio([1, 2, 3], [200, 100, 50])).toBe(ratio([200, 100, 50], [1, 2, 3]));
  });

  test("composites translucent text over the background", () => {
    expect(composite([255, 255, 255, 0.5], [0, 0, 0])).toEqual([127.5, 127.5, 127.5]);
    expect(composite([10, 20, 30, 1], [200, 200, 200])).toEqual([10, 20, 30]);
    expect(composite([10, 20, 30, 0], [200, 100, 50])).toEqual([200, 100, 50]);
  });

  test("large-text threshold matches WCAG (24 px, or 18.66 px bold)", () => {
    expect(required(24, 400)).toBe(3);
    expect(required(23.9, 400)).toBe(4.5);
    expect(required(18.66, 700)).toBe(3);
    expect(required(18.66, 600)).toBe(4.5);
    expect(required(18, 700)).toBe(4.5);
  });

  test("the measured ratio is the worst background pixel, counting every pixel", () => {
    const bg = new Map([[0x000000, 90], [0x777777, 10]]);
    const m = measure([255, 255, 255, 1], bg)!;
    expect(m.pixels).toBe(100);
    expect(hex(m.worstBg)).toBe("#777777");
    expect(m.min).toBeCloseTo(ratio([255, 255, 255], [0x77, 0x77, 0x77]), 6);
    expect(measure([255, 255, 255, 1], new Map())).toBeNull();
  });
});
