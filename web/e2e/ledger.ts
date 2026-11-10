/** T-064: the known-findings ledger (web/e2e/known-a11y.json) and its exact comparison with one scan's axe violations. */
export interface Known { view: string; width: string; rule: string; nodes: number; finding: string }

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
