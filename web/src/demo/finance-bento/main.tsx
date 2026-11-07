// Synthetic demo of the Finance Bento component (not part of the application build). Nothing on this page is a record,
// a result or evidence.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import FinanceBentoDemo from "./demo";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <FinanceBentoDemo />
  </StrictMode>,
);
