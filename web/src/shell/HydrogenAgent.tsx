import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { THydrogenToolTrace, THydrogenUIAction } from "../schemas";
import "./hydrogen.css";

interface ChatEntry {
  id: string;
  role: "user" | "agent";
  text: string;
  failedPrompt?: string;
  traces?: THydrogenToolTrace[];
  actions?: THydrogenUIAction[];
}

const STORAGE_KEY = "egx_hydrogen_state_v1";
const MAX_PERSISTED_ENTRIES = 40;

const DEFAULT_WELCOME: ChatEntry = {
  id: "welcome",
  role: "agent",
  text:
    "Hydrogen ready. Ask me to navigate views, inspect EGX market cards, corporate actions/fundamentals, " +
    "admission readiness, run RESEARCH_ONLY quant experiments, or refresh collection & enrichment.",
};

const QUICK_COMMANDS = [
  "System status",
  "Open Research",
  "Upcoming dividends",
  "Top EGX fundamentals",
  "Admission readiness",
  "Refresh corporate actions",
  "Collection catch-up status",
];

function renderFormattedReply(text: string): ReactNode[] {
  return text.split("\n").map((line, lineIdx, arr) => {
    const tokens = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    return (
      <span key={lineIdx}>
        {tokens.map((tok, i) => {
          if (tok.startsWith("**") && tok.endsWith("**") && tok.length > 4) {
            return <strong key={i}>{tok.slice(2, -2)}</strong>;
          }
          if (tok.startsWith("`") && tok.endsWith("`") && tok.length > 2) {
            return <code key={i}>{tok.slice(1, -1)}</code>;
          }
          return tok;
        })}
        {lineIdx < arr.length - 1 ? "\n" : null}
      </span>
    );
  });
}

function loadPersistedState(): { sessionId: string | null; entries: ChatEntry[] } {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return { sessionId: null, entries: [DEFAULT_WELCOME] };
    const parsed = JSON.parse(raw) as { sessionId?: unknown; entries?: unknown };
    const sid = typeof parsed.sessionId === "string" ? parsed.sessionId : null;
    const rows = Array.isArray(parsed.entries)
      ? parsed.entries.filter(
          (r): r is ChatEntry =>
            typeof r === "object" &&
            r !== null &&
            typeof (r as ChatEntry).id === "string" &&
            typeof (r as ChatEntry).text === "string" &&
            ((r as ChatEntry).role === "user" || (r as ChatEntry).role === "agent") &&
            ((r as ChatEntry).traces === undefined || Array.isArray((r as ChatEntry).traces)) &&
            ((r as ChatEntry).actions === undefined || Array.isArray((r as ChatEntry).actions)),
        )
      : [];
    return { sessionId: sid, entries: rows.length > 0 ? rows.slice(-MAX_PERSISTED_ENTRIES) : [DEFAULT_WELCOME] };
  } catch {
    return { sessionId: null, entries: [DEFAULT_WELCOME] };
  }
}

export interface HydrogenAgentProps {
  open: boolean;
  onClose: () => void;
  uiContext: Record<string, unknown>;
  onUiAction: (action: THydrogenUIAction) => void;
}

export function HydrogenAgent({ open, onClose, uiContext, onUiAction }: HydrogenAgentProps) {
  const initialRef = useRef<{ sessionId: string | null; entries: ChatEntry[] } | null>(null);
  if (initialRef.current === null) {
    initialRef.current = loadPersistedState();
  }
  const [sessionId, setSessionId] = useState<string | null>(initialRef.current.sessionId);
  const [confirmLiveQuota, setConfirmLiveQuota] = useState(false);
  const [draft, setDraft] = useState("");
  const [entries, setEntries] = useState<ChatEntry[]>(initialRef.current.entries);
  const inputRef = useRef<HTMLInputElement>(null);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ sessionId, entries: entries.slice(-MAX_PERSISTED_ENTRIES) }),
      );
    } catch {
      // Ignore quota / unavailable sessionStorage
    }
  }, [sessionId, entries]);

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
    onSuccess: (env, sentMessage) => {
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
          failedPrompt: out.ok ? undefined : sentMessage,
          traces: out.tool_traces,
          actions: out.ui_actions,
        },
      ]);
    },
    onError: (err, sentMessage) => {
      const msg = err instanceof Error ? err.message : String(err);
      setEntries((cur) => [
        ...cur,
        {
          id: `err-${Date.now()}-${cur.length}`,
          role: "agent",
          text: `Command failed: ${msg}`,
          failedPrompt: sentMessage,
        },
      ]);
    },
  });

  const resetMutation = useMutation({
    mutationFn: () => api.agentReset(sessionId),
    onSuccess: (env) => {
      setSessionId(env.data.session_id);
      try {
        window.sessionStorage.removeItem(STORAGE_KEY);
      } catch {
        // Ignore
      }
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
              <div>{entry.role === "agent" ? renderFormattedReply(entry.text) : entry.text}</div>
              {entry.failedPrompt ? (
                <div>
                  <button
                    type="button"
                    className="hg-icon-btn"
                    style={{ marginTop: 6 }}
                    disabled={chatMutation.isPending}
                    onClick={() => sendMessage(entry.failedPrompt!)}
                  >
                    Retry
                  </button>
                </div>
              ) : null}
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
