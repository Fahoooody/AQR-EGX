// Screener conditions as Perspective filter expressions, and saved screens (browser localStorage only).
// A screen is data, never code: it becomes a `filter` array and a `filter_op` that the viewer applies in its own engine.
export const OPS = ["==", "!=", ">", ">=", "<", "<=", "contains", "begins with", "in", "is null", "is not null"] as const;
export type Op = (typeof OPS)[number];
export interface Condition { column: string; op: Op; value: string }
export type Filter = [string, string, string | number | string[] | null];
export interface Screen { name: string; view: string; isin: string; op: "and" | "or"; conditions: Condition[] }

const NUMERIC = new Set(["integer", "float"]);
const NO_VALUE = new Set<Op>(["is null", "is not null"]);

/** Perspective's `filter` rows from the conditions; `types` maps column to Perspective type (numbers are sent as numbers). */
export function buildFilter(conds: Condition[], types: Record<string, string> = {}): Filter[] {
  return conds.filter((c) => c.column && (NO_VALUE.has(c.op) || c.value.trim() !== "")).map((c): Filter => {
    if (NO_VALUE.has(c.op)) return [c.column, c.op, null];
    if (c.op === "in") return [c.column, "in", c.value.split(",").map((x) => x.trim()).filter(Boolean)];
    const num = NUMERIC.has(types[c.column] ?? "") && Number.isFinite(Number(c.value));
    return [c.column, c.op, num ? Number(c.value) : c.value.trim()];
  });
}

const KEY = "egx-screens";

export function loadScreens(): Screen[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((s) => s && typeof s.name === "string" && Array.isArray(s.conditions)) : [];
  } catch { return []; }
}

export function saveScreen(s: Screen): Screen[] {
  const all = [...loadScreens().filter((x) => x.name !== s.name), s];
  try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { /* storage blocked: the screen is not kept */ }
  return all;
}

export function deleteScreen(name: string): Screen[] {
  const all = loadScreens().filter((x) => x.name !== name);
  try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { /* storage blocked */ }
  return all;
}
