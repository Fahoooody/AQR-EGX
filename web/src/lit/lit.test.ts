// The look must be inert when off, and must yield to an explicit light theme. Both are read from the stylesheet itself.
import { describe, expect, it } from "vitest";

// Read from disk: this project runs Vitest with `css: false`, which answers a `.css?raw` import with an empty module.
const disk = await import("node:" + "fs");
const css = String(disk.readFileSync(new URL("./lit.css", import.meta.url), "utf8"));

const CLEAN = css.replace(/\/\*[\s\S]*?\*\//g, "");

/** Every style rule as selector plus body, walking into @media and skipping @keyframes. */
function rules(text: string): { selector: string; body: string }[] {
  const out: { selector: string; body: string }[] = [];
  let i = 0;
  while (i < text.length) {
    const open = text.indexOf("{", i);
    if (open < 0) break;
    const selector = text.slice(i, open).trim();
    let depth = 1, j = open + 1;
    while (depth > 0) { const c = text[j++]; if (c === "{") depth++; if (c === "}") depth--; }
    const body = text.slice(open + 1, j - 1);
    if (selector.startsWith("@media")) out.push(...rules(body));
    else if (!selector.startsWith("@keyframes l-")) out.push({ selector, body }); // any other at-rule fails the scope test
    i = j;
  }
  return out;
}

const parts = rules(CLEAN).flatMap((r) => r.selector.split(/,(?![^()]*\))/).map((s) => ({ selector: s.trim(), body: r.body })));

function token(name: string): string {
  const m = new RegExp(`(?:^|[\\s;{])${name}:\\s*(#[0-9a-f]{6})`).exec(CLEAN);
  if (!m?.[1]) throw new Error(`no token ${name}`);
  return m[1];
}
function lum(hex: string): number {
  const c = [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * (c[0] as number) + 0.7152 * (c[1] as number) + 0.0722 * (c[2] as number);
}
function ratio(a: string, b: string): number {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

describe("lit.css scope", () => {
  it("finds a realistic number of rules", () => {
    expect(parts.length).toBeGreaterThan(100);
  });

  it("has no selector that can match while the switch is off", () => {
    const escaped = parts.filter((p) => !p.selector.startsWith(':root[data-look="lit"]') && !/^(button)?\.l-/.test(p.selector));
    expect(escaped.map((p) => p.selector)).toEqual([]);
  });

  it("has no brace-less at-rule that could hide the rule after it", () => {
    expect(CLEAN).not.toMatch(/@(import|charset|layer|namespace)\b/);
  });

  it("re-points anything outside its own --l- tokens only under an explicit dark theme", () => {
    const repoint = parts.filter((p) => /(^|[\s;{])--(?!l-)[a-z0-9-]+\s*:/.test(p.body));
    expect(repoint.length).toBeGreaterThanOrEqual(3);
    for (const p of repoint) expect(p.selector).toContain(':root[data-look="lit"][data-theme="dark"]');
  });

  it("styles nothing of the existing application outside an explicit dark theme", () => {
    const beyondRoot = parts.filter((p) => p.selector.startsWith(":root") && p.selector !== ':root[data-look="lit"]');
    expect(beyondRoot.length).toBeGreaterThanOrEqual(4);
    for (const p of beyondRoot) expect(p.selector).toContain(':root[data-look="lit"][data-theme="dark"]');
  });

  it("does not depend on an absent theme, which script treats as the operating system's choice", () => {
    expect(CLEAN).not.toContain(":not([data-theme");
  });

  it("keeps all motion behind the reduced-motion query", () => {
    const outside = CLEAN.replace(/@media \(prefers-reduced-motion: no-preference\) \{[\s\S]*?\n\}/, "");
    expect(outside).not.toMatch(/\b(transition|animation)\s*:/);
  });
});

describe("lit.css token contrast", () => {
  const pairs: [string, string][] = [];
  for (const fg of ["--text", "--text-2", "--text-3", "--good", "--warn", "--bad", "--demo", "--real"]) for (const bg of ["--surface", "--surface-2", "--neutral-soft", "--bg"]) pairs.push([fg, bg]);
  for (const fg of ["--t-text", "--t-text-2", "--t-text-3", "--t-up", "--t-down", "--t-good", "--t-warn", "--t-bad", "--t-info", "--t-accent"]) for (const bg of ["--t-page", "--t-chrome", "--t-panel", "--t-raise", "--t-hover", "--t-active"]) pairs.push([fg, bg]);
  pairs.push(["--accent-text", "--accent"], ["--t-on-accent", "--t-accent"], ["--t-on-accent", "--t-accent-strong"], ["--demo", "--demo-bg"], ["--real", "--real-bg"]);
  for (const fg of ["--l-ink", "--l-ink-2", "--l-ok", "--l-warn", "--l-bad", "--l-info"]) for (const bg of ["--l-sim-base", "--l-rec-base", "--l-hold-base", "--l-new-base", "--l-sys-base"]) pairs.push([fg, bg]);

  it.each(pairs)("%s on %s meets AA", (fg, bg) => {
    expect(ratio(token(fg), token(bg))).toBeGreaterThanOrEqual(4.5);
  });

  it("measures a known failing pair as failing", () => {
    expect(ratio("#777777", "#808080")).toBeLessThan(1.5);
  });
});
