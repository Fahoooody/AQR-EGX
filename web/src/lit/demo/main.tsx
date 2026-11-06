// Synthetic demo of the Lit Instrument primitives (not part of the application build). Every value is invented and typed
// here. Nothing on this page is evidence, a real capture or a computed result.
import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import "../../styles.css";
import "../lit.css";
import { PillBars, ScrubChart, TickGauge } from "../charts";
import { DataTable, Evidence, Figure, LitCard, LitEmpty, LitError, LitLoading, Notice, RegimeTag, Segmented, Status, SyntheticTag } from "../primitives";

const DAYS = Array.from({ length: 40 }, (_, i) => `Day ${i + 1}`);
const LINE = DAYS.map((_, i) => 100 + i * 0.6 + 6 * Math.sin(i / 4));
const BENCH = DAYS.map((_, i) => 100 + i * 0.3);
const GAPPED = LINE.map((v, i) => (i >= 16 && i < 22 ? null : v));
const ROWS = [
  { id: "f1", window: "Jan 2024 to Jun 2024", sessions: "118", ret: "+2.41%", note: "Variant chosen on the training window only; the test window was not used to choose it." },
  { id: "f2", window: "Jul 2024 to Dec 2024", sessions: "121", ret: "−0.87%", note: "Two sessions skipped because no price was stored." },
  { id: "f3", window: "Jan 2025 to Jun 2025", sessions: "119", ret: "0.00%", note: "A recorded zero, printed as zero." },
];
const fmt = (v: number) => v.toFixed(2);

function Demo() {
  const [period, setPeriod] = useState<"1M" | "3M" | "1Y">("3M");
  const [fold, setFold] = useState("f2");
  return (
    <main className="l-page" style={{ maxWidth: 1400, margin: "0 auto", padding: "16px 16px 40px", display: "grid", gap: 14 }}>
      <Notice kind="warn" lead="Synthetic demo.">Every value on this page is invented. No home, service or real data is involved.</Notice>
      <h1 style={{ font: "300 36px/1.1 var(--l-f-disp)" }}>Lit Instrument primitives</h1>
      <Segmented label="Period" value={period} onChange={setPeriod}
        options={[{ value: "1M", label: "1M" }, { value: "3M", label: "3M" }, { value: "1Y", label: "1Y" }]} />
      <div className="l-bento">
        <LitCard surface="recorded" span={7} title="Portfolio value" tags={<><RegimeTag regime="recorded" /><SyntheticTag /></>}>
          <Figure size="hero" label="Total recorded value" value="812,440.18" unit="EGP" period="Example date" basis="Stored report, current prices"
            definition="Holdings at the report prices, plus settled cash and dividends due." />
        </LitCard>
        <LitCard surface="holdout" span={5} title="Holdout state" tags={<><RegimeTag regime="holdout" /><SyntheticTag /></>}>
          <Figure label="Own looks" value="2" unit="looks" period="All runs on this dataset" basis="Counted, not added to shared looks" />
          <Status kind="warn">Exposed by earlier research</Status>
        </LitCard>
        <LitCard surface="simulated" span={4} tile title="Out-of-sample Sharpe" tags={<><RegimeTag regime="simulated" /><SyntheticTag /></>}>
          <Figure label="Annualised" value={null} reason="Withheld: 40 sessions, and the rule needs 120." period="40 sessions" basis="Out of sample, after modelled fees only" />
        </LitCard>
        <LitCard surface="research" span={4} tile title="Research run" tags={<><RegimeTag regime="research" /><SyntheticTag /></>}>
          <Figure label="Skipped folds" value="0" unit="folds" period="This run" basis="A measured zero, not a missing value" />
        </LitCard>
        <LitCard surface="new" span={4} tile title="Changed since previous report" tags={<><RegimeTag regime="new" /><SyntheticTag /></>}>
          <Figure label="New items" value="3" period="Since the previous report" basis="Stored reports compared" />
        </LitCard>
        <LitCard surface="system" span={8} title="Growth of 100" tags={<SyntheticTag />}>
          <ScrubChart label="Growth of 100, strategy against benchmark" x={DAYS} format={fmt} missingReason="No series was stored."
            series={[{ name: "Strategy", values: LINE, tone: "line" }, { name: "Benchmark", values: BENCH, tone: "a", dashed: true }]} />
        </LitCard>
        <LitCard surface="system" span={4} title="Deflated Sharpe" tags={<SyntheticTag />}>
          <TickGauge label="Deflated Sharpe 0.82, requirement 0.90" value={0.82} requirement={0.9}><div className="l-val">0.82</div></TickGauge>
          <p className="l-figmeta">Each tick is 0.02. The longer tick marks the requirement of 0.90.</p>
        </LitCard>
        <LitCard surface="simulated" span={6} title="Return by fold" tags={<><RegimeTag regime="simulated" /><SyntheticTag /></>}>
          <PillBars name="Return by fold" selected={fold} onSelect={setFold} items={[
            { key: "f1", label: "Fold 1", value: 2.41, text: "+2.41%" }, { key: "f2", label: "Fold 2", value: -0.87, text: "−0.87%" },
            { key: "f3", label: "Fold 3", value: 0, text: "0.00%" }, { key: "f4", label: "Fold 4", value: null, text: "" },
          ]} />
        </LitCard>
        <LitCard surface="system" span={6} title="Allocation" tags={<SyntheticTag />}>
          <TickGauge label="Holdings 72%, cash 21%, dividends due 7%" segments={[{ name: "Holdings", share: 0.72, tone: "a" }, { name: "Cash", share: 0.21, tone: "line" }, { name: "Dividends due", share: 0.07, tone: "c" }]} />
          <p className="l-figmeta">Each tick is 2 percentage points of total recorded value.</p>
        </LitCard>
        <LitCard surface="system" span={12} title="A gap in the record" tags={<SyntheticTag />}>
          <ScrubChart label="Strategy with six missing sessions" x={DAYS} format={fmt} missingReason="No series was stored."
            series={[{ name: "Strategy", values: GAPPED, tone: "b" }]} />
        </LitCard>
        <LitCard surface="flat" span={12} title="Detailed table" tags={<SyntheticTag />}>
          <DataTable caption="Folds, simulated, after modelled fees only" empty="No folds were stored." rows={ROWS} rowKey={(r) => r.id} columns={[
            { key: "window", label: "Window", rowHeader: true, render: (r) => r.window },
            { key: "sessions", label: "Sessions", num: true, render: (r) => r.sessions },
            { key: "ret", label: "Return", num: true, render: (r) => r.ret },
            { key: "note", label: "Note", wrap: true, render: (r) => r.note },
          ]} />
          <Evidence summary="How the folds were built"><p>Expanding windows, purged, with no embargo.</p></Evidence>
        </LitCard>
        <div className="l-s4"><LitCard surface="flat" title="Loading"><LitLoading what="Loading stored records" /></LitCard></div>
        <div className="l-s4"><LitEmpty title="No reports yet">Nothing has been stored, so there is nothing to show.</LitEmpty></div>
        <div className="l-s4"><LitError what="The report" reason="The local service did not answer." onRetry={() => undefined} /></div>
      </div>
      <Notice kind="bad" lead="Failed 2 of 6 checks.">Failed checks stay above every figure on a result screen.</Notice>
      <Notice kind="info" lead="Research only.">No result feeds reports, strategies or orders.</Notice>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><Demo /></StrictMode>);
