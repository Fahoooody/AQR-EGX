/** T-064: the known-findings ledger (web/e2e/known-a11y.json) and its exact comparison with one scan's axe violations. */
export interface Known { view: string; width: string; rule: string; nodes: number; finding: string }

/** Refuses a ledger entry for a view or width the check does not scan, a duplicate entry, or a count below one:
 *  such entries would never be compared and would silently hide a finding. */
export function ledgerProblems(entries: Known[], views: readonly string[], widths: readonly string[]): string[] {
  const problems: string[] = [];
  const seen = new Set<string>();
  for (const e of entries) {
    const key = `${e.view}/${e.width}/${e.rule}`;
    if (!views.includes(e.view)) problems.push(`${key}: unknown view`);
    if (!widths.includes(e.width)) problems.push(`${key}: unknown width`);
    if (!Number.isInteger(e.nodes) || e.nodes < 1) problems.push(`${key}: nodes must be a whole number of at least 1`);
    if (seen.has(key)) problems.push(`${key}: duplicate entry`);
    seen.add(key);
  }
  return problems;
}

/** Every difference is a failure with its reason named: a new rule, more nodes, fewer nodes, or a rule gone. */
export function compareWithLedger(view: string, width: string, found: Map<string, number>, entries: Known[]): string[] {
  const problems: string[] = [];
  const known = entries.filter((e) => e.view === view && e.width === width);
  for (const [rule, nodes] of found) {
    const k = known.find((e) => e.rule === rule);
    if (!k) problems.push(`new finding: ${rule} on ${nodes} node(s)`);
    else if (nodes > k.nodes) problems.push(`${rule}: ${nodes} nodes, ledger allows ${k.nodes}`);
    else if (nodes < k.nodes) problems.push(`${rule}: ${nodes} nodes, ledger says ${k.nodes} (partly repaired: lower the ledger count)`);
  }
  for (const k of known) if (!found.has(k.rule)) problems.push(`${k.rule}: repaired: remove it from the ledger (${k.finding})`);
  return problems;
}
