// @vitest-environment jsdom
// T-049: the ML workbench's capability sentence is directly related copy. It must name only the three approved
// catalogue models (src/egxlab/research/ml/models.py CATALOGUE = base_rate, random_forest, lightgbm) and the actual
// split (expanding-window purged folds, no embargo). Purge/embargo mathematics and policy are untouched here.
import { describe, expect, it } from "vitest";
import { ML_CAPABILITY_COPY } from "./Research";

describe("ML workbench capability copy", () => {
  it("names the approved catalogue and states the split that is actually implemented", () => {
    expect(ML_CAPABILITY_COPY).toMatch(/base rate/i);
    expect(ML_CAPABILITY_COPY).toMatch(/random forest/i);
    expect(ML_CAPABILITY_COPY).toMatch(/gradient-boosted/i);
    expect(ML_CAPABILITY_COPY).toMatch(/expanding-window purged folds/i);
    expect(ML_CAPABILITY_COPY).toMatch(/without an embargo/i);
  });

  it("does not claim unavailable model families, walk-forward with embargo, or investment performance", () => {
    expect(ML_CAPABILITY_COPY).not.toMatch(/linear|ranking|walk-forward/i);
    expect(ML_CAPABILITY_COPY).not.toMatch(/with an embargo\b/i);
    expect(ML_CAPABILITY_COPY).not.toMatch(/profitab|guaranteed return|beat the market/i);
  });
});
