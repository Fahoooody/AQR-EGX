import { expect, test } from "@playwright/test";
import { compareWithLedger, ledgerProblems, type Known } from "./ledger";

// T-064: the ledger comparison's failure paths, proved without a browser.
const E: Known[] = [
  { view: "stock", width: "phone", rule: "select-name", nodes: 1, finding: "selector name" },
  { view: "stock", width: "phone", rule: "nested-interactive", nodes: 2, finding: "nested" },
  { view: "home", width: "phone", rule: "color-contrast", nodes: 1, finding: "other view" },
];
const scan = (pairs: [string, number][]) => compareWithLedger("stock", "phone", new Map(pairs), E);

test.describe("ledger comparison", () => {
  test("an exact match passes, and entries of other views or widths are ignored", () => {
    expect(scan([["select-name", 1], ["nested-interactive", 2]])).toEqual([]);
    expect(compareWithLedger("stock", "desktop", new Map(), E)).toEqual([]);
  });
  test("a rule not in the ledger fails as a new finding", () => {
    expect(scan([["select-name", 1], ["nested-interactive", 2], ["label", 3]])).toEqual(["new finding: label on 3 node(s)"]);
  });
  test("more nodes than the ledger allows fail", () => {
    expect(scan([["select-name", 1], ["nested-interactive", 3]])).toEqual(["nested-interactive: 3 nodes, ledger allows 2"]);
  });
  test("fewer nodes fail until the ledger count is lowered", () => {
    expect(scan([["select-name", 1], ["nested-interactive", 1]]))
      .toEqual(["nested-interactive: 1 nodes, ledger says 2 (partly repaired: lower the ledger count)"]);
  });
  test("entries the check would never compare are refused", () => {
    expect(ledgerProblems(E, ["stock", "home"], ["phone", "desktop"])).toEqual([]);
    const bad: Known[] = [
      { view: "stok", width: "phone", rule: "a", nodes: 1, finding: "" },
      { view: "stock", width: "tablet", rule: "b", nodes: 1, finding: "" },
      { view: "stock", width: "phone", rule: "c", nodes: 0, finding: "" },
      { view: "stock", width: "phone", rule: "d", nodes: 1, finding: "" },
      { view: "stock", width: "phone", rule: "d", nodes: 2, finding: "" },
    ];
    expect(ledgerProblems(bad, ["stock"], ["phone"])).toEqual([
      "stok/phone/a: unknown view", "stock/tablet/b: unknown width",
      "stock/phone/c: nodes must be a whole number of at least 1", "stock/phone/d: duplicate entry",
    ]);
  });
  test("a known rule no longer found fails until it is removed from the ledger", () => {
    expect(scan([["nested-interactive", 2]])).toEqual(["select-name: repaired: remove it from the ledger (selector name)"]);
  });
});
