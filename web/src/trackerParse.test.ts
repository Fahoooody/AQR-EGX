import { describe, expect, it } from "vitest";
import { parseAmount, parsePositions } from "./trackerParse";

describe("tracker input", () => {
  it("reads plain rows, CSV rows, headers, comments and the app's own export", () => {
    const r = parsePositions("ticker,shares,avg_cost\n# note\nCOMI 500 92.5\nETEL,300,41.0\nSWDY, 10,\nEAST\t20\t30.5 EGP\nORAS 5 200 EGP\n");
    expect(r.errors).toEqual([]);
    expect(r.positions).toEqual({ COMI: 500, ETEL: 300, SWDY: 10, EAST: 20, ORAS: 5 });
    expect(r.avg_costs).toEqual({ COMI: 92.5, ETEL: 41, EAST: 30.5, ORAS: 200 });
  });

  it.each(["COMI 1,500 92.5", "COMI,1,500,92.5", "COMI 10.5", "COMI", "COMI 500 abc", "COMI -5", "CO/MI 5", "COMI 5\nCOMI 6"])(
    "refuses %j instead of guessing", (text) => {
      expect(parsePositions(text).errors).toHaveLength(1);
    });

  it("reads cash with or without thousands separators and refuses the rest", () => {
    expect(["10000", "10,000", " 1,234,567.89 ", "0"].map(parseAmount)).toEqual([10000, 10000, 1234567.89, 0]);
    expect(["", "10,00", "abc", "-5", "1.2.3", "10 000"].map(parseAmount)).toEqual([null, null, null, null, null, null]);
  });
});
