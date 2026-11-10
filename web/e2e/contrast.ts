/** T-069: measured text contrast for nodes axe leaves "incomplete" (gradients, images, overlaps).
 *  Pure helpers: colour parsing, WCAG 2 luminance and ratio, alpha compositing and the large-text threshold; then the
 *  in-page measurement that uses them. */
import type { Page } from "@playwright/test";

export type RGBA = [r: number, g: number, b: number, a: number];

/** Parses a computed CSS colour: `rgb()`, `rgba()` (comma or space syntax) and `color(srgb r g b / a)`, which Chromium
 *  uses for `color-mix()` results. Anything else returns null, so the node is reported as unmeasurable, never guessed. */
export function parseColor(css: string): RGBA | null {
  const s = css.trim().toLowerCase();
  let m = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)$/.exec(s);
  if (m) return [Number(m[1]), Number(m[2]), Number(m[3]), alpha(m[4])];
  m = /^color\(srgb\s+([\d.e+-]+)\s+([\d.e+-]+)\s+([\d.e+-]+)(?:\s*\/\s*([\d.]+%?))?\s*\)$/.exec(s);
  if (m) return [Number(m[1]) * 255, Number(m[2]) * 255, Number(m[3]) * 255, alpha(m[4])];
  return null;
}

function alpha(a: string | undefined): number {
  if (a === undefined) return 1;
  return a.endsWith("%") ? Number(a.slice(0, -1)) / 100 : Number(a);
}

/** WCAG 2 relative luminance of an opaque sRGB colour (channels 0-255). */
export function luminance([r, g, b]: readonly number[]): number {
  const lin = (c: number) => { const v = c / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

/** WCAG 2 contrast ratio of two opaque colours, from 1 to 21. */
export function ratio(a: readonly number[], b: readonly number[]): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** Source-over compositing of a translucent foreground on an opaque background. */
export function composite(fg: RGBA, bg: readonly number[]): [number, number, number] {
  const a = fg[3];
  return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a)];
}

/** WCAG 2 AA minimum for text: 3:1 for large text (at least 24 px, or 18.66 px (14 pt) at weight 700 or more), else 4.5:1.
 *  Same rule as axe-core's color-contrast check. */
export function required(fontPx: number, weight: number): number {
  return fontPx >= 24 || (fontPx >= 18.66 && weight >= 700) ? 3 : 4.5;
}

export interface Measured { min: number; worstBg: [number, number, number]; pixels: number }

/** The lowest ratio of the (alpha-composited) text colour against every background pixel behind the text.
 *  `bg` holds opaque 0xRRGGBB values with their pixel counts. */
export function measure(fg: RGBA, bg: Map<number, number>): Measured | null {
  let min = Infinity;
  let worstBg: [number, number, number] = [0, 0, 0];
  let pixels = 0;
  for (const [rgb, n] of bg) {
    const px: [number, number, number] = [(rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255];
    const r = ratio(composite(fg, px), px);
    pixels += n;
    if (r < min) { min = r; worstBg = px; }
  }
  return pixels ? { min, worstBg, pixels } : null;
}

export const hex = ([r, g, b]: readonly number[]) =>
  "#" + [r, g, b].map((c) => Math.round(c).toString(16).padStart(2, "0")).join("");

export interface NodeResult {
  target: string; status: "pass" | "fail" | "unmeasurable"; reason?: string; ratio?: number; required?: number;
  fg?: string; fg_alpha?: number; worst_bg?: string; font_px?: number; weight?: number; pixels?: number;
}

/** Text hidden everywhere, so a screenshot shows what is around the text: what is behind it and anything painted over
 *  it (a decorative rim, a chart line), all counted as background. Approximate in two ways (review of 445be67, F2): an
 *  overlay painted over the text is sampled instead of what lies under it, and `color: transparent` also hides
 *  decorations drawn in the text colour (currentColor borders, shadows, SVG strokes). */
const HIDE_TEXT = "*, *::before, *::after { color: transparent !important; -webkit-text-fill-color: transparent !important;"
  + " text-shadow: none !important; caret-color: transparent !important; }";

/** Measures each target (a unique CSS selector from axe) against the rendered pixels behind its own text. It changes
 *  the page (text hidden, scrolled), so it runs after every other use of the page. */
export async function measureNodes(page: Page, targets: string[]): Promise<NodeResult[]> {
  const styles = await page.evaluate((sels) => sels.map((sel) => {
    const el = document.querySelector(sel);
    if (!el) return { reason: "element not found" };
    const cs = getComputedStyle(el);
    if (cs.backgroundClip === "text" || cs.getPropertyValue("-webkit-background-clip") === "text") return { reason: "gradient-filled text" };
    let opacity = 1;
    for (let n: Element | null = el; n; n = n.parentElement) opacity *= Number(getComputedStyle(n).opacity);
    return { color: cs.color, fontPx: parseFloat(cs.fontSize), weight: Number(cs.fontWeight) || 400, opacity };
  }), targets);

  await page.addStyleTag({ content: HIDE_TEXT });
  const out: NodeResult[] = [];
  for (let i = 0; i < targets.length; i++) {
    const target = targets[i];
    const st = styles[i];
    if (!("color" in st) || st.color === undefined) { out.push({ target, status: "unmeasurable", reason: st.reason }); continue; }
    const fg = parseColor(st.color);
    if (!fg) { out.push({ target, status: "unmeasurable", reason: `unparsed colour ${st.color}` }); continue; }
    fg[3] *= st.opacity;
    const box = await page.evaluate((sel) => {
      const el = document.querySelector(sel);
      if (!el) return { reason: "element not found" };
      el.scrollIntoView({ block: "center", inline: "nearest" });
      // The area of the node's own text: the client rects of its direct, non-blank text nodes (else the element).
      const rects: DOMRect[] = [];
      for (const n of Array.from(el.childNodes)) {
        if (n.nodeType !== Node.TEXT_NODE || !n.textContent?.trim()) continue;
        const r = document.createRange();
        r.selectNodeContents(n);
        rects.push(...Array.from(r.getClientRects()));
      }
      if (!rects.length) rects.push(el.getBoundingClientRect());
      let x0 = Math.min(...rects.map((r) => r.left)), y0 = Math.min(...rects.map((r) => r.top));
      let x1 = Math.max(...rects.map((r) => r.right)), y1 = Math.max(...rects.map((r) => r.bottom));
      // Cut to the viewport and to every clipping box, the node's own included (an ellipsis clips its text).
      const cut = (l: number, t: number, r: number, b: number) => { x0 = Math.max(x0, l); y0 = Math.max(y0, t); x1 = Math.min(x1, r); y1 = Math.min(y1, b); };
      cut(0, 0, window.innerWidth, window.innerHeight);
      for (let a: Element | null = el; a; a = a.parentElement) {
        const cs = getComputedStyle(a);
        if (cs.overflowX !== "visible" || cs.overflowY !== "visible") { const r = a.getBoundingClientRect(); cut(r.left, r.top, r.right, r.bottom); }
      }
      x0 = Math.ceil(x0); y0 = Math.ceil(y0); x1 = Math.floor(x1); y1 = Math.floor(y1);
      if (x1 - x0 < 1 || y1 - y0 < 1) return { reason: "no visible text box" };
      return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
    }, target);
    if (!("x" in box) || box.x === undefined) { out.push({ target, status: "unmeasurable", reason: box.reason }); continue; }
    const png = await page.screenshot({ clip: { x: box.x, y: box.y, width: box.width!, height: box.height! }, animations: "disabled" });
    const counts = await page.evaluate(async (b64) => {
      const bin = atob(b64);
      const bytes = new Uint8Array(bin.length);
      for (let k = 0; k < bin.length; k++) bytes[k] = bin.charCodeAt(k);
      const img = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
      const c = document.createElement("canvas");
      c.width = img.width; c.height = img.height;
      const ctx = c.getContext("2d")!;
      ctx.drawImage(img, 0, 0);
      const d = ctx.getImageData(0, 0, img.width, img.height).data;
      const m = new Map<number, number>();
      for (let k = 0; k < d.length; k += 4) { const v = (d[k] << 16) | (d[k + 1] << 8) | d[k + 2]; m.set(v, (m.get(v) ?? 0) + 1); }
      return Array.from(m.entries());
    }, png.toString("base64"));
    const res = measure(fg, new Map(counts));
    if (!res) { out.push({ target, status: "unmeasurable", reason: "no pixels" }); continue; }
    const need = required(st.fontPx!, st.weight!);
    out.push({
      target, status: res.min + 1e-9 >= need ? "pass" : "fail", ratio: Math.round(res.min * 100) / 100, required: need,
      fg: hex(fg), fg_alpha: Math.round(fg[3] * 1000) / 1000, worst_bg: hex(res.worstBg), font_px: st.fontPx, weight: st.weight,
      pixels: res.pixels,
    });
  }
  return out;
}
