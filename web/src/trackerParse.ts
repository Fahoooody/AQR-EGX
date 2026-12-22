// The one reader for hand-typed holdings and cash (Portfolio page and Alpha scanner). Unclear input is refused with a
// message and never guessed, because a skipped or misread line would silently change the saved holdings.
const TICKER = /^[A-Z0-9._-]{1,24}$/;
const PLAIN = /^\d+(\.\d+)?$/;
const GROUPED = /^\d{1,3}(,\d{3})+(\.\d+)?$/;

/** A plain or thousands-grouped amount ("10000", "10,000.50"); null when it is anything else. */
export function parseAmount(raw: string): number | null {
  const s = raw.trim();
  return PLAIN.test(s) || GROUPED.test(s) ? Number(s.replace(/,/g, "")) : null;
}

export interface ParsedPositions { positions: Record<string, number>; avg_costs: Record<string, number>; errors: string[] }

export function parsePositions(text: string): ParsedPositions {
  const out: ParsedPositions = { positions: {}, avg_costs: {}, errors: [] };
  text.split(/\r?\n/).forEach((raw, i) => {
    const line = raw.trim();
    if (!line || line.startsWith("#")) return;
    const bad = (why: string) => { out.errors.push(`Line ${i + 1} ("${line}"): ${why}`); };
    // The separator is whatever follows the ticker, so a comma inside a number is never taken for a column break.
    const csv = /^[^\s,;\t]+\s*[,;\t]/.test(line);
    const parts = csv ? line.split(/[,;\t]/).map((s) => s.trim().replace(/^"(.*)"$/, "$1")) : line.split(/[\s:=@]+/);
    while (parts.length > 1 && (parts[parts.length - 1] === "" || /^EGP$/i.test(parts[parts.length - 1]!))) parts.pop();
    const tkr = parts[0]!.toUpperCase();
    if (/^(TICKER|SYMBOL|ISIN)$/.test(tkr)) return;
    if (!TICKER.test(tkr)) return bad("the ticker is not valid.");
    if (parts.length < 2 || parts.length > 3) return bad("write TICKER SHARES AVG_COST, with no commas inside numbers.");
    const shares = parts[1]!, cost = parts[2]?.replace(/\s*EGP$/i, "");
    if (!/^\d+(\.0+)?$/.test(shares)) return bad(`shares must be a whole number without commas, not "${shares}".`);
    if (cost !== undefined && !(PLAIN.test(cost) && Number(cost) > 0)) return bad(`the average cost must be a number above zero without commas, not "${cost}".`);
    if (tkr in out.positions) return bad(`${tkr} is listed twice.`);
    if (Number(shares) === 0) return;
    out.positions[tkr] = Number(shares);
    if (cost !== undefined) out.avg_costs[tkr] = Number(cost);
  });
  return out;
}
