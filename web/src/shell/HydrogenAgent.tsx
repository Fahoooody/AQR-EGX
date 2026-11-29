import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { THydrogenToolTrace, THydrogenUIAction } from "../schemas";
import "./hydrogen.css";

interface ChatEntry {
  id: string;
  role: "user" | "agent";
  text: string;
  traces?: THydrogenToolTrace[];
  actions?: THydrogenUIAction[];
}

const QUICK_COMMANDS = [
  "System status",
  "Open Research",
  "Show enrichment & macro",
  "Collection catch-up status",
  "List quant engines",
  "Switch to light theme",
];

export interface HydrogenAgentProps {
  open: boolean;
  onClose: () => void;
  uiContext: Record<string, unknown>;
  onUiAction: (action: THydrogenUIAction) => void;
}

export function HydrogenAgent({ open, onClose, uiContext, onUiAction }: HydrogenAgentProps) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [confirmLiveQuota, setConfirmLiveQuota] = useState(false);
  const [draft, setDraft] = useState("");
  const [entries, setEntries] = useState<ChatEntry[]>([
    {
      id: "welcome",
      role: "agent",
      text:
        "Hydrogen ready. Ask me to navigate views, inspect EGX market cards, run RESEARCH_ONLY quant experiments, " +
        "inspect macro/disclosures/reconciliation, or run collection & enrichment.",
    },
  ]);
  const inputRef = useRef<HTMLInputElement>(null);
  const logRef = useRef<HTMLDivElement>(null);

  const statusQuery = useQuery({
    queryKey: ["hydrogen-status"],
    queryFn: api.agentStatus,
    enabled: open,
    staleTime: 30_000,
  });

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [entries.length]);

  const chatMutation = useMutation({
    mutationFn: (message: string) =>
      api.agentChat({
        message,
        session_id: sessionId,
        confirm_live_quota: confirmLiveQuota,
        ui_context: uiContext,
      }),
    onSuccess: (env) => {
      const out = env.data;
      setSessionId(out.session_id);
      for (const act of out.ui_actions) {
        onUiAction(act);
      }
      setEntries((cur) => [
        ...cur,
        {
          id: `agent-${Date.now()}-${cur.length}`,
          role: "agent",
          text: out.reply,
          traces: out.tool_traces,
          actions: out.ui_actions,
        },
      ]);
    },
    onError: (err) => {
      const msg = err instanceof Error ? err.message : String(err);
      setEntries((cur) => [
        ...cur,
        {
          id: `err-${Date.now()}-${cur.length}`,
          role: "agent",
          text: `Command failed: ${msg}`,
        },
      ]);
    },
  });

  const resetMutation = useMutation({
    mutationFn: () => api.agentReset(sessionId),
    onSuccess: (env) => {
      setSessionId(env.data.session_id);
      setEntries([
        {
          id: `reset-${Date.now()}`,
          role: "agent",
          text: env.data.message,
        },
      ]);
    },
  });

  if (!open) return null;

  const st = statusQuery.data?.data;
  const isLive = st?.mode === "gemini";

  const sendMessage = (text: string) => {
    const clean = text.trim();
    if (!clean || chatMutation.isPending) return;
    setDraft("");
    setEntries((cur) => [...cur, { id: `user-${Date.now()}-${cur.length}`, role: "user", text: clean }]);
    chatMutation.mutate(clean);
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    sendMessage(draft);
  };

  return (
    <>
      <div className="hg-backdrop" onClick={onClose} aria-hidden="true" />
      <aside className="hg-drawer" role="dialog" aria-modal="false" aria-label="Hydrogen Jarvis Controller">
        <header className="hg-head">
          <div className="hg-head-title">
            <span className="hg-launcher-dot" aria-hidden="true" />
            <strong>Hydrogen</strong>
            <span className={`hg-badge${isLive ? " live" : ""}`}>
              {st ? `${st.model} · ${isLive ? "LIVE" : "Local Command"}` : "Connecting…"}
            </span>
          </div>
          <div className="hg-head-actions">
            <button
              type="button"
              className="hg-icon-btn"
              disabled={resetMutation.isPending || chatMutation.isPending}
              onClick={() => resetMutation.mutate()}
            >
              Reset
            </button>
            <button type="button" className="hg-icon-btn" aria-label="Close Hydrogen" onClick={onClose}>
              Close
            </button>
          </div>
        </header>

        <div className="hg-chips" aria-label="Quick commands">
          {QUICK_COMMANDS.map((cmd) => (
            <button
              key={cmd}
              type="button"
              className="hg-chip"
              disabled={chatMutation.isPending}
              onClick={() => sendMessage(cmd)}
            >
              {cmd}
            </button>
          ))}
        </div>

        <div ref={logRef} className="hg-log" aria-live="polite">
          {entries.map((entry) => (
            <div key={entry.id} className={`hg-msg ${entry.role}`}>
              <div>{entry.text}</div>
              {(entry.traces?.length || entry.actions?.length) ? (
                <div className="hg-meta-list">
                  {entry.traces?.map((t, i) => (
                    <span
                      key={`${entry.id}-tr-${i}`}
                      className={`hg-trace-pill${t.ok ? "" : " err"}`}
                      title={`${t.tool}: ${t.summary}`}
                    >
                      {t.tool} ({t.duration_ms}ms) · {t.summary}
                    </span>
                  ))}
                  {entry.actions?.map((a, i) => (
                    <span key={`${entry.id}-act-${i}`} className="hg-action-pill">
                      UI: {a.label}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
          ))}
        </div>

        <footer className="hg-foot">
          <label className="hg-quota-opt">
            <input
              type="checkbox"
              checked={confirmLiveQuota}
              onChange={(e) => setConfirmLiveQuota(e.target.checked)}
            />
            <span>Allow live quota collection (EGX / EODHD)</span>
          </label>
          <form className="hg-form" onSubmit={onSubmit}>
            <input
              ref={inputRef}
              className="hg-input"
              type="text"
              placeholder="Ask Hydrogen to inspect, navigate, run quant, or collect…"
              aria-label="Command for Hydrogen"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
            <button type="submit" className="hg-send" disabled={!draft.trim() || chatMutation.isPending}>
              {chatMutation.isPending ? "Running…" : "Send"}
            </button>
          </form>
        </footer>
      </aside>
    </>
  );
}
