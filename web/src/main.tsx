import "./styles/tokens.css";
import "./styles.css";
import "./terminal/terminal.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ApiError } from "./api";
import { App } from "./App";
import "./lit/lit.css";
import { applyLang } from "./i18n";
import { applyLook } from "./lit/look";

// Stored records change only when a job or an owner action writes them, so cached reads stay fresh for a minute; a
// failing read is retried once (except 4xx client/contract errors, which will not succeed on retry).
const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      retry: (failureCount, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && failureCount < 1,
      refetchOnWindowFocus: false,
    },
  },
});

applyLook();
applyLang();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
