// Synthetic demo entry for the readiness view (not part of the application build). It mounts the real panel against local
// fixtures so the layout, the dark and light themes and the narrow-screen rules can be inspected without a service, a
// review home or real data. It renders under StrictMode, exactly like the application entry, so a component that only
// works when React renders it once is caught here too. The banner is deliberately loud: nothing on this page is evidence
// or a real capture.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "../styles.css";
import "../terminal/terminal.css";
import "./demo.css";
import { TermCtx, type TermValue } from "../terminal/context";
import { CandidatesPanel } from "../terminal/panels/candidates";
import { installStub, type Scenario } from "./stub";

const SCENARIOS: { id: Scenario; label: string }[] = [
  { id: "loaded", label: "Histories loaded" },
  { id: "empty", label: "Nothing staged" },
  { id: "loading", label: "Loading" },
  { id: "error", label: "Service error" },
];

function Demo() {
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [scenario, setScenario] = useState<Scenario>("loaded");

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  const value: TermValue = useMemo(() => ({
    mode: "real", theme, url: { view: "system" }, go: () => undefined, report: undefined, rid: undefined,
    staging: true, openPanel: () => undefined,
  }), [theme]);

  const qc = useMemo(() => {
    installStub(scenario);
    return new QueryClient({ defaultOptions: { queries: { retry: false } } });
  }, [scenario]);

  return (
    <div className="term demo-shell">
      <div className="demo-bar">
        <strong>SYNTHETIC DEMO</strong>
        <span>Invented securities and statuses. No real home, capture or provider is involved.</span>
        <label>Scenario
          <select value={scenario} onChange={(e) => setScenario(e.target.value as Scenario)}>
            {SCENARIOS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        </label>
        <label>Theme
          <select value={theme} onChange={(e) => setTheme(e.target.value as "dark" | "light")}>
            <option value="dark">Dark</option>
            <option value="light">Light</option>
          </select>
        </label>
      </div>
      <div className="tw demo-panel">
        <QueryClientProvider client={qc}>
          <TermCtx.Provider value={value}>
            <CandidatesPanel key={scenario} />
          </TermCtx.Provider>
        </QueryClientProvider>
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><Demo /></StrictMode>);
