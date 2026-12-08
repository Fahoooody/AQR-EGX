"""Embedded Gemini 4 Hydrogen ("Jarvis") full-app controller for EGX Quant Lab.

Uses the Gemini Interactions API v1 (``POST /v1/interactions``) with ``model="gemini-4-hydrogen"``
and typed local tool declarations when ``GEMINI_API_KEY`` or ``GOOGLE_API_KEY`` is configured.
When unkeyed, falls back cleanly to a deterministic local command router so UI navigation,
theme toggles, system inspection, market lookup, quant inspection, and dry-run collection checks
still work offline with zero errors.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time
from typing import Any, Callable

import httpx

from egxlab.api import aer_view as AER
from egxlab.api import contracts as A
from egxlab.api import enrichment_view as EV
from egxlab.api import lakehouse_view as LAKE
from egxlab.api import status as STATUS
from egxlab.api.catch_up import collection_catch_up
from egxlab.api.market_view import MarketService
from egxlab.api.quant_view import QuantService
from egxlab.api.question_view import Questions
from egxlab.api.service import NotFound, ReadService
from egxlab.api.staging_view import StagingService
from egxlab.config import ROOT, Settings
from egxlab.contracts import utcnow
from egxlab.extract.common import CAIRO

DEFAULT_MODEL = "gemini-4-hydrogen"
DEFAULT_FALLBACK_MODEL = "gemini-flash-latest"
INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1/interactions"
TRANSIENT_HTTP_CODES = frozenset({429, 500, 502, 503, 504})
MAX_TOOL_TURNS = 8
MAX_TOOL_OUTPUT_CHARS = 12_000
MAX_SESSIONS = 32
VALID_VIEWS = ("home", "overview", "stock", "portfolio", "research", "market", "system", "workspace", "terminal")
VALID_THEMES = ("dark", "light", "system")

_SAFE_TOKEN_RE = re.compile(r"[A-Za-z0-9._-]{1,80}")
_ISIN_RE = re.compile(r"\b([A-Z]{2}[A-Z0-9]{9}[0-9])\b")
_PRIVATE_PROMPT_RE = re.compile(
    r"(?:\b("
    r"portfolios?|ledger|cash|positions?|holdings?|balances?|fills?|accounts?|books?|overview|daily[\s-]+reports?|"
    r"my[\s-]+(?:stocks?|shares?|cost|avg[\s-]?cost|average[\s-]?cost|trades?|fills?|exclusions?|tracker|p&?l|book)|"
    r"in[\s-]+my[\s-]+account|what[\s-]+do[\s-]+i[\s-]+own|how[\s-]+much[\s-]+cash|how[\s-]+many[\s-]+shares|"
    r"cost[\s-]+basis|realized|unrealized|p&?l|profit[\s-]+(?:or|and)[\s-]+loss|"
    r"rebalanc(?:e|ing)|daily[\s-]+brief|action[\s-]+brief|risk[\s-]+alerts?|watchlist|"
    r"deposits?|withdrawals?|trade[\s-]+journal|tracker[\s-]+performance|net[\s-]+worth|bought|sold"
    r")\b|(?:"
    r"محفظ[ةه]|رصيد|أسهمي|اسهمي|صفق[ةه]|تداولاتي|الدفتر|إيداع|ايداع|سحب|توزيعاتي|حسابي|تكلفتي|ربح|خسار[ةه]"
    r"))",
    re.I,
)
_SAFE_UI_CONTEXT_KEYS = frozenset({"view", "theme", "mode", "stock", "report", "market", "series", "anchor"})
_LOCAL_PATH_RE = re.compile(
    r"(?:[A-Za-z]:(?:\\\\|/|\\)[^\s\"'}\]]+(?: [^\s\"'}\]]+(?=[\\/]|\.[A-Za-z0-9]{1,8}\b))*|"
    r"/Users/[^\s\"'}\]]+|/home/[^\s\"'}\]]+|\\\\[A-Za-z0-9._-]+\\[^\s\"'}\]]+)"
)


def _sanitize_ui_context(ui_context: dict[str, Any] | None) -> dict[str, str]:
    """Allowlist navigation keys and scrub local paths / numeric balances before any cloud Gemini request."""
    if not isinstance(ui_context, dict):
        return {}
    clean: dict[str, str] = {}
    for k in sorted(_SAFE_UI_CONTEXT_KEYS):
        v = ui_context.get(k)
        if isinstance(v, str):
            raw = v.strip()
            if not raw:
                continue
            if re.match(r"^[A-Za-z]:[\\/]|^/|^\\\\", raw):
                clean[k] = "[redacted-path]"
            else:
                clean[k] = _LOCAL_PATH_RE.sub("[redacted-path]", raw)[:80]
    return clean


def _scrub_private_outbound(text: str) -> str:
    """Scrub Windows/POSIX filesystem paths from text sent to external Gemini unless opted in."""
    if _allow_private_cloud():
        return text
    return _LOCAL_PATH_RE.sub("[local-path-redacted]", text)


def _allow_private_cloud() -> bool:
    return (os.environ.get("EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD") or "").strip().lower() in {"1", "true", "yes", "on"}


def _allow_cloud_store() -> bool:
    return (os.environ.get("EGXLAB_HYDROGEN_STORE_INTERACTIONS") or "").strip().lower() in {"1", "true", "yes", "on"}


class HydrogenUpstreamError(RuntimeError):
    """Raised when the upstream Gemini Interactions request fails."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _resolve_model() -> str:
    return (os.environ.get("EGXLAB_HYDROGEN_MODEL") or "").strip() or DEFAULT_MODEL


def _resolve_fallback_model() -> str | None:
    val = (os.environ.get("EGXLAB_HYDROGEN_FALLBACK_MODEL") or "").strip()
    if val.lower() in {"none", "off", "false", "0"}:
        return None
    if val:
        return val
    primary = _resolve_model()
    return DEFAULT_FALLBACK_MODEL if DEFAULT_FALLBACK_MODEL != primary else None


def _resolve_api_key() -> tuple[str | None, str | None]:
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = (os.environ.get(name) or "").strip()
        if val:
            return val, name
    return None, None


def _default_http_post(
    payload: dict[str, Any],
    api_key: str,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    headers = {"x-goog-api-key": api_key, "content-type": "application/json"}
    delays = (0.8, 1.6)
    last_exc: HydrogenUpstreamError | None = None
    for attempt in range(len(delays) + 1):
        try:
            resp = httpx.post(INTERACTIONS_URL, json=payload, headers=headers, timeout=60.0)
        except httpx.HTTPError as exc:
            last_exc = HydrogenUpstreamError(f"Gemini request failed ({type(exc).__name__}).")
            if attempt < len(delays):
                sleep_fn(delays[attempt])
                continue
            raise last_exc from exc
        if resp.status_code in TRANSIENT_HTTP_CODES and attempt < len(delays):
            sleep_fn(delays[attempt])
            continue
        if resp.status_code >= 400:
            detail = ""
            try:
                body = resp.json()
                err = body.get("error") if isinstance(body, dict) else None
                if isinstance(err, dict):
                    detail = str(err.get("message") or err.get("status") or "")[:200]
            except ValueError:
                detail = (resp.text or "")[:200]
            raise HydrogenUpstreamError(
                f"Gemini API returned HTTP {resp.status_code}" + (f": {detail}" if detail else "."),
                status_code=int(resp.status_code),
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise HydrogenUpstreamError("Gemini API returned invalid JSON.") from exc
        if not isinstance(data, dict):
            raise HydrogenUpstreamError("Gemini API returned an unexpected payload type.")
        return data
    assert last_exc is not None
    raise last_exc


def _compact_json(value: Any, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    raw = json.dumps(value, default=str, ensure_ascii=False)
    if len(raw) <= limit:
        return raw
    return raw[: limit - 24] + "... [truncated]"


@dataclass(frozen=True)
class _ToolDef:
    name: str
    description: str
    category: str
    parameters: dict[str, Any]
    mutates_state: bool = False
    local_only: bool = False

    def as_gemini_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }

    def as_spec(self) -> A.HydrogenToolSpec:
        return A.HydrogenToolSpec(
            name=self.name,
            category=self.category,
            description=self.description,
            mutates_state=self.mutates_state,
            local_only=self.local_only,
        )


@dataclass
class _ExecutionContext:
    allow_live_quota: bool
    ui_actions: list[A.HydrogenUIAction]
    is_cloud: bool = False


class HydrogenService:
    """In-app Jarvis orchestrator with typed access to UI navigation, data, research, quant, and collection."""

    def __init__(
        self,
        *,
        svc: ReadService,
        settings: Settings,
        market: MarketService,
        quant: QuantService,
        staging: StagingService,
        questions: Questions,
        collector_root: Path | None = None,
        market_home: Path | None = None,
        macro_home: Path | None = None,
        disclosure_home: Path | None = None,
        enrichment_home: Path | None = None,
        aer_db_path: Path | None = None,
        aer_holdings_path: Path | None = None,
        http_post: Callable[[dict[str, Any], str], dict[str, Any]] | None = None,
    ) -> None:
        self.svc = svc
        self.settings = settings
        self.market = market
        self.quant = quant
        self.staging = staging
        self.questions = questions
        self.collector_root = Path(collector_root) if (collector_root and settings.mode == "real") else None
        self.market_home = Path(market_home) if market_home else None
        self.macro_home = Path(macro_home) if macro_home else None
        self.disclosure_home = Path(disclosure_home) if disclosure_home else None
        self.enrichment_home = Path(enrichment_home) if enrichment_home else None
        self.aer_db_path = Path(aer_db_path) if aer_db_path else None
        self.aer_holdings_path = Path(aer_holdings_path) if aer_holdings_path else None
        self._http_post = http_post
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._tool_defs = self._build_tool_defs()
        self._local_only_tools = frozenset(t.name for t in self._tool_defs if t.local_only)
        self._handlers: dict[str, Callable[[dict[str, Any], _ExecutionContext], dict[str, Any]]] = {
            "navigate_app": self._tool_navigate_app,
            "set_theme": self._tool_set_theme,
            "refresh_ui": self._tool_refresh_ui,
            "get_system_status": self._tool_get_system_status,
            "search_market_securities": self._tool_search_market_securities,
            "get_security_card": self._tool_get_security_card,
            "get_market_pulse": self._tool_get_market_pulse,
            "get_aer_overview": self._tool_get_aer_overview,
            "get_reports_and_overview": self._tool_get_reports_and_overview,
            "get_portfolio_and_ledger": self._tool_get_portfolio_and_ledger,
            "get_tracker_performance": self._tool_get_tracker_performance,
            "get_lakehouse_status": self._tool_get_lakehouse_status,
            "get_research_enrichment": self._tool_get_research_enrichment,
            "get_corporate_actions_and_fundamentals": self._tool_get_corporate_actions_and_fundamentals,
            "get_admission_readiness": self._tool_get_admission_readiness,
            "get_alpha_scanner": self._tool_get_alpha_scanner,
            "get_alpha_backtest": self._tool_get_alpha_backtest,
            "get_daily_brief": self._tool_get_daily_brief,
            "get_scanner_portfolio": self._tool_get_scanner_portfolio,
            "ask_library": self._tool_ask_library,
            "get_ml_status": self._tool_get_ml_status,
            "list_quant_engines": self._tool_list_quant_engines,
            "run_quant_experiment": self._tool_run_quant_experiment,
            "save_research_question": self._tool_save_research_question,
            "get_collection_status": self._tool_get_collection_status,
            "run_data_collection": self._tool_run_data_collection,
            "build_market_snapshot": self._tool_build_market_snapshot,
        }

    # ---------------------------------------------------------------------------------------------- status & session
    def status(self) -> A.HydrogenStatus:
        key, source = _resolve_api_key()
        live_ready = bool(key) or self._http_post is not None
        return A.HydrogenStatus(
            agent_name="Hydrogen",
            model=_resolve_model(),
            mode="gemini" if live_ready else "local_command",
            gemini_configured=live_ready,
            key_source=source or ("injected" if self._http_post is not None else None),
            app_mode=self.settings.mode,
            private_cloud_tools_enabled=_allow_private_cloud(),
            tools=[t.as_spec() for t in self._tool_defs],
        )

    def reset(self, session_id: str | None = None) -> A.HydrogenResetOut:
        new_id = secrets.token_hex(12)
        with self._lock:
            if session_id:
                self._sessions.pop(session_id, None)
            self._sessions[new_id] = {"previous_interaction_id": None, "turns": 0}
            self._sessions.move_to_end(new_id)
            self._trim_sessions_locked()
        return A.HydrogenResetOut(ok=True, session_id=new_id, message="Started a fresh Hydrogen session.")

    def _trim_sessions_locked(self) -> None:
        while len(self._sessions) > MAX_SESSIONS:
            self._sessions.popitem(last=False)

    def _system_instruction(self) -> str:
        return (
            "You are Hydrogen, the embedded Jarvis controller inside EGX Quant Lab.\n"
            f"Current application mode: {self.settings.mode}. Current date: {date.today().isoformat()}.\n"
            "Rules you MUST obey:\n"
            "1. Use your registered tools to inspect system state, market data, reports, research/macro/disclosures/"
            "reconciliation, corporate actions, multi-year dividends, TradingView EGX fundamentals, admission readiness, "
            "quant engines/experiments, UI navigation, theme, offline market snapshot builds, and bounded collection.\n"
            "2. Preserve RESEARCH_ONLY, DEMO, and unverified labels honestly. Never claim canonical price admission, "
            "calendar verification, or order execution — EGX Quant Lab never places trades.\n"
            "3. When the user asks to open/show/navigate to a screen or stock, call navigate_app so the UI moves "
            "immediately.\n"
            "4. For run_data_collection: macro_refresh, enrichment_refresh, and corporate_actions_refresh spend 0 "
            "EGX/EODHD quota; live disclosures_catchup, eodhd_capture, and eodhd_splits only run when dry_run=false "
            "AND the user checked 'Allow live quota collection'.\n"
            "5. build_market_snapshot runs offline from retained collector captures & disclosure ledger (0 external quota) "
            "when dry_run=false in real mode.\n"
            "6. Private portfolio, ledger, cash, positions, and book tools stay strictly local by default; when excluded from "
            "cloud tools, tell the user their private records stay on this machine and can be queried via local commands or "
            "opted in with EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD=1.\n"
            "7. Be crisp, direct, and factual: cite only numbers and identifiers observed in tool results."
        )

    def _cloud_tool_defs(self) -> list[_ToolDef]:
        if _allow_private_cloud():
            return list(self._tool_defs)
        return [t for t in self._tool_defs if not t.local_only]

    # --------------------------------------------------------------------------------------------------- chat driver
    def chat(self, req: A.HydrogenChatIn) -> A.HydrogenChatOut:
        message = req.message.strip()
        if not message:
            raise ValueError("Type a message or command for Hydrogen.")
        sid = (req.session_id or "").strip()
        if not sid or not _SAFE_TOKEN_RE.fullmatch(sid):
            sid = secrets.token_hex(12)
        with self._lock:
            sess = self._sessions.setdefault(sid, {"previous_interaction_id": None, "turns": 0})
            self._sessions.move_to_end(sid)
            prev_id = sess.get("previous_interaction_id")
            self._trim_sessions_locked()

        ctx = _ExecutionContext(allow_live_quota=bool(req.confirm_live_quota), ui_actions=[])
        traces: list[A.HydrogenToolTrace] = []
        key, _ = _resolve_api_key()
        post_fn = self._http_post or (_default_http_post if key else None)
        active_model = _resolve_model()
        allow_private_cloud = _allow_private_cloud()
        private_local_route = (
            post_fn is not None and not allow_private_cloud and bool(_PRIVATE_PROMPT_RE.search(message))
        )

        if post_fn is not None and not private_local_route:
            cloud_ctx = _ExecutionContext(
                allow_live_quota=ctx.allow_live_quota, ui_actions=ctx.ui_actions, is_cloud=True
            )
            reply, new_interaction_id, loop_ok, fallback_reason, active_model = self._run_gemini_loop(
                post_fn=post_fn,
                api_key=key or "",
                model=active_model,
                fallback_model=_resolve_fallback_model(),
                message=message,
                prev_id=prev_id,
                ui_context=req.ui_context,
                ctx=cloud_ctx,
                traces=traces,
            )
            if fallback_reason is not None and not traces:
                local_reply = self._run_local_fallback(
                    message=message, ui_context=req.ui_context, ctx=ctx, traces=traces, include_key_tip=False
                )
                reply = f"[Gemini upstream unavailable ({fallback_reason}); answered via Local Command Mode]\n\n{local_reply}"
                new_interaction_id = prev_id
                loop_ok = True
                mode_used = "local_command"
            else:
                mode_used = "gemini"
        elif private_local_route:
            local_reply = self._run_local_fallback(
                message=message, ui_context=req.ui_context, ctx=ctx, traces=traces, include_key_tip=False
            )
            reply = (
                f"{local_reply}\n\n"
                "Answered locally without contacting Gemini (private portfolio, ledger, and book details "
                "stay on this machine unless EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD=1)."
            )
            new_interaction_id = prev_id
            loop_ok = True
            mode_used = "local_command"
        else:
            reply = self._run_local_fallback(message=message, ui_context=req.ui_context, ctx=ctx, traces=traces)
            new_interaction_id = prev_id
            loop_ok = True
            mode_used = "local_command"

        with self._lock:
            state = self._sessions.setdefault(sid, {"previous_interaction_id": None, "turns": 0})
            self._sessions.move_to_end(sid)
            if loop_ok and mode_used == "gemini" and new_interaction_id:
                state["previous_interaction_id"] = new_interaction_id
            state["turns"] = int(state.get("turns") or 0) + 1
            self._trim_sessions_locked()

        return A.HydrogenChatOut(
            ok=loop_ok,
            session_id=sid,
            model=active_model,
            mode=mode_used,
            reply=reply,
            interaction_id=new_interaction_id if loop_ok else prev_id,
            tool_traces=traces,
            ui_actions=ctx.ui_actions,
        )

    @staticmethod
    def _is_transient_upstream_error(exc: HydrogenUpstreamError) -> bool:
        if exc.status_code in TRANSIENT_HTTP_CODES:
            return True
        msg = str(exc)
        return any(f"HTTP {code}" in msg for code in TRANSIENT_HTTP_CODES) or "failed (" in msg

    def _run_gemini_loop(
        self,
        *,
        post_fn: Callable[[dict[str, Any], str], dict[str, Any]],
        api_key: str,
        model: str,
        fallback_model: str | None,
        message: str,
        prev_id: str | None,
        ui_context: dict[str, Any] | None,
        ctx: _ExecutionContext,
        traces: list[A.HydrogenToolTrace],
    ) -> tuple[str, str | None, bool, str | None, str]:
        tools = [t.as_gemini_tool() for t in self._cloud_tool_defs()]
        system_instruction = self._system_instruction()
        context_prefix = ""
        safe_ctx = _sanitize_ui_context(ui_context)
        if safe_ctx:
            context_prefix = f"[Active UI context: {json.dumps(safe_ctx, default=str)[:400]}]\n"
        user_prompt = _scrub_private_outbound(f"{context_prefix}{message}")
        store_interaction = False if (_allow_private_cloud() and not _allow_cloud_store()) else True
        next_input: Any = user_prompt
        stateless_history: list[dict[str, Any]] = [
            {"type": "user_input", "content": [{"type": "text", "text": user_prompt}]}
        ]
        current_prev = prev_id if store_interaction else None
        current_model = model

        for turn in range(MAX_TOOL_TURNS):
            payload: dict[str, Any] = {
                "model": current_model,
                "system_instruction": system_instruction,
                "tools": tools,
                "input": list(stateless_history) if not store_interaction else next_input,
                "store": store_interaction,
            }
            if not _allow_private_cloud():
                # Strip any filesystem paths from serialized payload before external transmission
                payload = json.loads(_scrub_private_outbound(json.dumps(payload, default=str, ensure_ascii=False)))
            if store_interaction and current_prev:
                payload["previous_interaction_id"] = current_prev
            try:
                resp = post_fn(payload, api_key)
            except HydrogenUpstreamError as exc:
                should_fallback = self._is_transient_upstream_error(exc) or exc.status_code in (400, 404)
                if turn == 0 and fallback_model and fallback_model != current_model and should_fallback:
                    current_model = fallback_model
                    fallback_payload = {**payload, "model": current_model}
                    fallback_payload.pop("previous_interaction_id", None)
                    try:
                        resp = post_fn(fallback_payload, api_key)
                    except HydrogenUpstreamError as exc2:
                        if self._is_transient_upstream_error(exc2):
                            return "", prev_id, False, str(exc2), current_model
                        return f"Gemini upstream error: {exc2}", prev_id, False, None, current_model
                elif turn == 0 and self._is_transient_upstream_error(exc):
                    return "", prev_id, False, str(exc), current_model
                else:
                    return f"Gemini upstream error: {exc}", prev_id, False, None, current_model

            interaction_id = (resp.get("id") if isinstance(resp.get("id"), str) else current_prev) if store_interaction else None
            steps = resp.get("steps") if isinstance(resp.get("steps"), list) else []
            calls = [s for s in steps if isinstance(s, dict) and s.get("type") == "function_call"]

            if not calls:
                text = self._extract_reply_text(resp, steps)
                return text or "Done (no text returned).", interaction_id, True, None, current_model

            result_steps: list[dict[str, Any]] = []
            if not store_interaction:
                stateless_history.extend(s for s in steps if isinstance(s, dict))
            for call in calls:
                name = str(call.get("name") or "")
                call_id = str(call.get("id") or f"call_{len(traces)}")
                args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
                out, ok, dur_ms = self._invoke_tool(name, args, ctx)
                traces.append(A.HydrogenToolTrace(
                    tool=name,
                    arguments=args,
                    ok=ok,
                    summary=_summarize_tool_result(name, out),
                    duration_ms=dur_ms,
                ))
                compact_out = _compact_json(out)
                if store_interaction:
                    result_steps.append({
                        "type": "function_result",
                        "call_id": call_id,
                        "name": name,
                        "result": compact_out,
                        "is_error": not ok,
                    })
                else:
                    stateless_history.append({
                        "type": "function_result",
                        "call_id": call_id,
                        "name": name,
                        "result": [{"type": "text", "text": compact_out}],
                        "is_error": not ok,
                    })
            current_prev = interaction_id
            next_input = result_steps

        return "Reached maximum tool turns (8) before final response.", prev_id, False, None, current_model

    @staticmethod
    def _extract_reply_text(resp: dict[str, Any], steps: list[dict[str, Any]]) -> str:
        if isinstance(resp.get("output_text"), str) and resp["output_text"].strip():
            return resp["output_text"].strip()
        chunks: list[str] = []
        for step in steps:
            if not isinstance(step, dict) or step.get("type") != "model_output":
                continue
            for part in step.get("content") or []:
                if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    chunks.append(part["text"])
        return "\n".join(chunks).strip()

    # ----------------------------------------------------------------------------------------- offline local router
    def _run_local_fallback(
        self,
        *,
        message: str,
        ui_context: dict[str, Any] | None,
        ctx: _ExecutionContext,
        traces: list[A.HydrogenToolTrace],
        include_key_tip: bool = True,
    ) -> str:
        lower = message.lower()
        sections: list[str] = []

        def run(name: str, args: dict[str, Any]) -> dict[str, Any]:
            out, ok, dur_ms = self._invoke_tool(name, args, ctx)
            traces.append(A.HydrogenToolTrace(
                tool=name, arguments=args, ok=ok, summary=_summarize_tool_result(name, out), duration_ms=dur_ms
            ))
            return out

        if "theme" in lower or "dark mode" in lower or "light mode" in lower:
            target_theme = "light" if "light" in lower else "system" if "system" in lower or "auto" in lower else "dark"
            res = run("set_theme", {"theme": target_theme})
            sections.append(f"Switched interface theme to {res.get('theme', target_theme)}.")

        if any(w in lower for w in ("open", "go to", "show ", "navigate", "switch to", "jump")):
            view_map = [
                ("terminal", "terminal"),
                ("workspace", "workspace"),
                ("enrichment", "research"),
                ("macro", "research"),
                ("disclosure", "research"),
                ("research", "research"),
                ("portfolio", "portfolio"),
                ("market", "market"),
                ("system", "system"),
                ("overview", "overview"),
                ("home", "home"),
            ]
            isin_match = _ISIN_RE.search(message.upper())
            if isin_match:
                isin = isin_match.group(1)
                card = run("get_security_card", {"isin": isin})
                run("navigate_app", {"view": "market", "market": isin})
                sections.append(f"Opened Market Data for {isin} ({card.get('name_en') or card.get('ticker') or 'card loaded'}).")
            else:
                for kw, v in view_map:
                    if kw in lower:
                        anchor = "rs-enrichment" if kw in ("enrichment", "macro", "disclosure") else None
                        run("navigate_app", {"view": v, **({"anchor": anchor} if anchor else {})})
                        sections.append(f"Opened {v}" + (f" (#{anchor})" if anchor else "") + ".")
                        break

        if ("status" in lower or "health" in lower or "blocker" in lower) and (
            "catch-up" not in lower and "catch up" not in lower and "collection" not in lower
        ):
            st = run("get_system_status", {})
            sections.append(f"System health: {st.get('health', 'unknown')} (mode {st.get('mode')}, blockers={st.get('blocker_count', 0)}).")

        if "catch-up" in lower or "catch up" in lower or "collection" in lower or "collect" in lower or "refresh" in lower:
            if "refresh enrichment" in lower or "run enrichment" in lower:
                res = run("run_data_collection", {"target": "enrichment_refresh", "dry_run": False})
                sections.append(str(res.get("message") or _compact_json(res, 400)))
            elif "refresh corporate" in lower or "collect corporate" in lower or "refresh fundamental" in lower:
                res = run("run_data_collection", {"target": "corporate_actions_refresh", "dry_run": False})
                sections.append(str(res.get("message") or _compact_json(res, 400)))
            elif "collect split" in lower or "fetch split" in lower or "eodhd split" in lower:
                res = run("run_data_collection", {"target": "eodhd_splits", "dry_run": not ctx.allow_live_quota})
                sections.append(str(res.get("message") or _compact_json(res, 400)))
            elif "refresh macro" in lower or "collect macro" in lower:
                res = run("run_data_collection", {"target": "macro_refresh", "dry_run": False})
                sections.append(str(res.get("message") or _compact_json(res, 400)))
            elif any(w in lower for w in ("collect eodhd", "collect disclosure", "run catch-up", "run catchup")):
                target = "eodhd_capture" if "eodhd" in lower else "disclosures_catchup"
                res = run("run_data_collection", {"target": target, "dry_run": not ctx.allow_live_quota})
                sections.append(str(res.get("message") or _compact_json(res, 400)))
            else:
                cu = run("get_collection_status", {})
                sections.append(f"Collection state: {cu.get('state')} (today_collected={cu.get('today_collected')}, missed_sessions={len(cu.get('missed_sessions') or [])}).")

        if any(w in lower for w in ("enrichment", "macro", "disclosure", "reconcil")):
            sec = run("get_research_enrichment", {"section": "all", "limit": 10})
            macro_cnt = (sec.get("macro") or {}).get("observation_count")
            disc_cnt = (sec.get("disclosures") or {}).get("total_sightings")
            rec_cnt = (sec.get("reconciliation") or {}).get("stocks_compared")
            sections.append(f"Enrichment (RESEARCH_ONLY): macro={macro_cnt}, disclosures={disc_cnt}, reconciled_stocks={rec_cnt}.")

        if any(w in lower for w in ("corporate action", "dividend", "coupon", "split", "fundamental", "p/e", "roe", "earnings", "fouda")):
            ca = run("get_corporate_actions_and_fundamentals", {"limit": 10})
            up_cnt = len(ca.get("upcoming_events") or [])
            off_cnt = len(ca.get("official_actions") or [])
            tv_cnt = (ca.get("fundamentals") or {}).get("row_count")
            sections.append(
                f"Corporate actions & fundamentals (RESEARCH_ONLY): upcoming={up_cnt}, "
                f"official_egx_actions={off_cnt}, fundamentals_stocks={tv_cnt}."
            )

        if "admission" in lower or "readiness" in lower:
            adm = run("get_admission_readiness", {"limit": 20})
            sections.append(
                f"Admission readiness ({adm.get('status')}): {json.dumps(adm.get('counts_by_status') or {})}."
            )

        if "rebuild snapshot" in lower or "build snapshot" in lower or "market build" in lower:
            res = run("build_market_snapshot", {"dry_run": "confirm" not in lower})
            sections.append(str(res.get("message") or _compact_json(res, 400)))

        if "quant" in lower or "engine" in lower:
            q = run("list_quant_engines", {})
            names = [e.get("name") for e in (q.get("engines") or [])]
            sections.append(f"Quant workbench ({len(names)} engines): {', '.join(map(str, names[:8]))}.")

        if any(w in lower for w in ("alpha", "hrp", "rebalance", "shariah", "regime", "scanner")):
            sc = run(
                "get_alpha_scanner",
                {
                    "mode": "rebalance" if "rebalance" in lower else "target",
                    "shariah_only": "shariah" in lower,
                    "top_n": 15,
                },
            )
            if sc.get("ok"):
                top_syms = ", ".join(
                    f"{r['ticker']} ({r['action']} {r['hrp_weight_pct']}%)" for r in (sc.get("rows") or [])[:5]
                )
                sections.append(
                    f"Alpha & HRP Scanner ({sc.get('as_of_date')}, {sc.get('mode')}, "
                    f"10M SMA dist={sc.get('regime_bm_sma_dist_pct')}%, breadth={sc.get('regime_breadth_126_pct')}%): "
                    f"top picks: {top_syms or 'none'}."
                )
            else:
                sections.append(f"Alpha & HRP Scanner unavailable: {sc.get('error')}")

        if any(w in lower for w in ("backtest", "walk-forward", "walk forward", "cagr", "drawdown")):
            bt = run(
                "get_alpha_backtest",
                {
                    "shariah_only": "shariah" in lower,
                    "compare_hedges": ("compare" in lower or "hedge" in lower),
                },
            )
            if bt.get("ok"):
                u = bt.get("usd") or {}
                n = bt.get("nominal") or {}
                msg = (
                    f"Walk-Forward Backtest ({bt.get('start_date')} to {bt.get('end_date')}, "
                    f"hedge={bt.get('hedge_mode')}): USD CAGR {u.get('cagr_pct')}% / Sharpe {u.get('sharpe')} / "
                    f"MaxDD {u.get('max_dd_pct')}%, Nominal CAGR {n.get('cagr_pct')}%, "
                    f"hedged {bt.get('pct_months_hedged')}%."
                )
                if bt.get("hedge_comparison"):
                    cmp_txt = "; ".join(
                        f"{k}: USD CAGR {v['usd_cagr_pct']}% (DD {v['usd_max_dd_pct']}%)"
                        for k, v in bt["hedge_comparison"].items()
                    )
                    msg += f" Hedges: {cmp_txt}."
                sections.append(msg)
            else:
                sections.append(f"Backtest unavailable: {bt.get('error')}")

        if any(w in lower for w in ("daily brief", "action brief", "risk alert")):
            br = run("get_daily_brief", {})
            if br.get("ok"):
                sections.append(
                    f"Daily Action Brief ({br.get('as_of_date')}): {br.get('regime_note')} | "
                    f"{len(br.get('risk_alerts') or [])} risk alerts | "
                    f"{len(br.get('rebalance_orders') or [])} actionable orders."
                )
            else:
                sections.append(f"Daily Action Brief unavailable: {br.get('error')}")

        if any(w in lower for w in ("cost basis", "realized", "scanner portfolio", "my tracker")):
            sp_res = run("get_scanner_portfolio", {})
            sections.append(
                f"Portfolio Tracker (local): {len(sp_res.get('positions') or {})} positions, "
                f"cash={sp_res.get('cash_egp')} EGP, realized_pnl={sp_res.get('realized_pnl_egp')} EGP, "
                f"fees={sp_res.get('total_fees_egp')} EGP."
            )

        if _PRIVATE_PROMPT_RE.search(message) or "overview" in lower:
            if any(
                k in lower
                for k in ("portfolio", "ledger", "cash", "position", "holding", "balance", "fill", "book", "account")
            ):
                pl = run("get_portfolio_and_ledger", {})
                sections.append(
                    f"Portfolio & ledger (local, account={pl.get('account_id')}): "
                    f"cash_egp={pl.get('cash_egp')}, positions={pl.get('positions_count')}, "
                    f"ledger_rows={pl.get('row_count')}."
                )
            if "report" in lower or "overview" in lower or not any(
                k in lower
                for k in ("portfolio", "ledger", "cash", "position", "holding", "balance", "fill", "book", "account")
            ):
                rep = run("get_reports_and_overview", {})
                sections.append(f"Reports available: {rep.get('report_count', 0)}; latest={rep.get('latest_report_id')}.")

        if not sections:
            st = run("get_system_status", {})
            sections.append(
                f"Hydrogen is in Local Command Mode (app mode {st.get('mode')}, health {st.get('health')}). "
                "Try commands like 'system status', 'open research', 'show enrichment', 'collection catch-up', "
                "'list quant engines', 'switch to light mode', or open any ISIN (e.g. 'open EGS38381C017')."
            )

        if include_key_tip:
            sections.append(
                "Tip: Set GEMINI_API_KEY (or GOOGLE_API_KEY) in the environment before starting egxlab app "
                f"to enable full {DEFAULT_MODEL} multi-step autonomous reasoning across all {len(self._tool_defs)} tools."
            )
        return "\n\n".join(sections)

    # ----------------------------------------------------------------------------------------------- tool execution
    def _invoke_tool(
        self, name: str, args: dict[str, Any], ctx: _ExecutionContext
    ) -> tuple[dict[str, Any], bool, int]:
        t0 = time.perf_counter()
        if getattr(ctx, "is_cloud", False) and name in self._local_only_tools and not _allow_private_cloud():
            return (
                {
                    "ok": False,
                    "error": (
                        f"Tool {name!r} is local-only by default (stays local by default to prevent sending private portfolio, "
                        "ledger, brief, or book details to Gemini). Set EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD=1 to opt in."
                    ),
                },
                False,
                0,
            )
        fn = self._handlers.get(name)
        if fn is None:
            return {"ok": False, "error": f"Unknown tool: {name}"}, False, 0
        try:
            out = fn(args or {}, ctx)
            dur = max(0, int((time.perf_counter() - t0) * 1000))
            return out, bool(out.get("ok", True)), dur
        except NotFound as exc:
            dur = max(0, int((time.perf_counter() - t0) * 1000))
            return {"ok": False, "error": str(exc)}, False, dur
        except Exception as exc:  # noqa: BLE001 - tool failures return structured errors to Gemini
            dur = max(0, int((time.perf_counter() - t0) * 1000))
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}, False, dur

    def _tool_navigate_app(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        view = str(args.get("view") or "").strip().lower()
        if view not in VALID_VIEWS:
            return {"ok": False, "error": f"Invalid view {view!r}; expected one of {', '.join(VALID_VIEWS)}."}
        params: dict[str, Any] = {"view": view}
        for key in ("stock", "report", "market", "series", "anchor", "panel", "ws"):
            val = args.get(key)
            if isinstance(val, str) and val.strip():
                params[key] = val.strip()[:80]
        label = f"Open {view}" + (f" ({params.get('market') or params.get('stock') or params.get('anchor')})"
                                  if any(k in params for k in ("market", "stock", "anchor")) else "")
        ctx.ui_actions.append(A.HydrogenUIAction(kind="navigate", label=label, params=params))
        return {"ok": True, "navigated": params}

    def _tool_set_theme(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        theme = str(args.get("theme") or "").strip().lower()
        if theme not in VALID_THEMES:
            return {"ok": False, "error": f"Invalid theme {theme!r}; choose dark, light, or system."}
        ctx.ui_actions.append(A.HydrogenUIAction(kind="set_theme", label=f"Theme: {theme}", params={"theme": theme}))
        return {"ok": True, "theme": theme}

    def _tool_refresh_ui(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        scopes = args.get("scopes")
        clean = [str(s)[:40] for s in scopes] if isinstance(scopes, list) and scopes else ["all"]
        ctx.ui_actions.append(A.HydrogenUIAction(kind="refresh_ui", label="Refresh views", params={"scopes": clean}))
        return {"ok": True, "scopes": clean}

    def _tool_get_system_status(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        if not self.settings.db_path.is_file():
            cu = collection_catch_up(self.collector_root)
            return {
                "ok": True,
                "mode": self.settings.mode,
                "health": "NO_DATABASE",
                "latest_report_id": None,
                "blocker_count": 0,
                "blockers": [],
                "collector_configured": self.collector_root is not None,
                "collection_state": cu.get("state"),
            }
        try:
            reps = self.svc.reports().data.reports
        except NotFound:
            reps = []
        rid = reps[0].report_id if reps else None
        sys_doc = STATUS.system(self.svc, rid, self.collector_root).data
        blockers = [b.model_dump(mode="json") for b in (sys_doc.blockers or [])]
        health = "OK" if (sys_doc.ledger_chain_ok and sys_doc.memory_problems == 0 and not blockers) else "ATTENTION"
        return {
            "ok": True,
            "mode": self.settings.mode,
            "health": health,
            "latest_report_id": rid,
            "blocker_count": len(blockers),
            "blockers": blockers[:10],
            "ledger_chain_ok": sys_doc.ledger_chain_ok,
            "quarantine_open": sys_doc.quarantine_open,
            "memory_problems": sys_doc.memory_problems,
            "collector_configured": bool(sys_doc.collector.configured),
            "ai_enabled": bool(sys_doc.ai.get("enabled")) if isinstance(sys_doc.ai, dict) else False,
            "ai_provider": sys_doc.ai.get("provider") if isinstance(sys_doc.ai, dict) else None,
            "ai_model": sys_doc.ai.get("model") if isinstance(sys_doc.ai, dict) else None,
            "outage_summary": sys_doc.outage_summary,
            "calendar_status": sys_doc.calendar.model_dump(mode="json") if sys_doc.calendar else None,
        }

    def _tool_search_market_securities(self, args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        query = str(args.get("query") or "").strip() or None
        limit = min(max(1, int(args.get("limit") or 20)), 50)
        res = self.market.securities(query, limit, 0).data
        items = [
            {
                "isin": s.isin,
                "ticker": s.ticker,
                "name_en": s.name_en,
                "instrument_type": s.instrument_type,
                "history_available": s.history_available,
                "last_price": str(s.last_price) if s.last_price is not None else None,
                "session_label": str(s.session_label) if s.session_label is not None else None,
            }
            for s in res.rows
        ]
        return {"ok": True, "total": res.total, "returned": res.returned, "items": items}

    def _tool_get_security_card(self, args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        isin = str(args.get("isin") or "").strip().upper()
        if not isin:
            return {"ok": False, "error": "isin is required."}
        n = min(max(1, int(args.get("history_n") or 20)), 250)
        card = self.market.security(isin).data
        tickers = card.provider_tickers or {}
        ticker = tickers.get("egx") or next((v for v in tickers.values() if v), None)
        history_rows = int(card.history.n_rows or 0) if card.history else 0
        hist_rows: list[dict[str, Any]] = []
        try:
            hist = self.market.history(isin, n).data
            hist_rows = [
                {"session": str(r.session), "close": str(r.close) if r.close is not None else None,
                 "volume": str(r.volume) if r.volume is not None else None}
                for r in hist.points[-min(10, len(hist.points)):]
            ]
        except NotFound:
            pass
        return {
            "ok": True,
            "isin": card.isin,
            "ticker": ticker,
            "name_en": card.name_en,
            "name_ar": card.name_ar,
            "instrument_type": card.instrument_type,
            "history_rows": history_rows,
            "recent_closes": hist_rows,
        }

    def _tool_get_reports_and_overview(self, args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        try:
            reps = self.svc.reports().data.reports
        except NotFound:
            return {"ok": True, "report_count": 0, "latest_report_id": None}
        if not reps:
            return {"ok": True, "report_count": 0, "latest_report_id": None}
        wanted = str(args.get("report_id") or "").strip()
        rep = next((r for r in reps if r.report_id == wanted), None) if wanted else reps[0]
        if rep is None:
            raise NotFound(f"No such report {wanted!r}.")
        ov = self.svc.overview(rep.report_id).data
        return {
            "ok": True,
            "report_count": len(reps),
            "latest_report_id": rep.report_id,
            "as_of_session": str(rep.as_of_session),
            "all_blocked": ov.all_blocked,
            "counts": ov.counts.model_dump(mode="json"),
            "book": ov.book.model_dump(mode="json"),
            "opportunities_count": len(ov.opportunities),
            "holdings_need_attention_count": len(ov.holdings_need_attention),
        }

    def _tool_get_portfolio_and_ledger(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        led = self.svc.ledger().data
        latest_port: dict[str, Any] | None = None
        try:
            reps = self.svc.reports().data.reports
            if reps:
                latest_port = self.svc.portfolio(reps[0].report_id).data.model_dump(mode="json")
        except NotFound:
            latest_port = None
        book = latest_port.get("book") if isinstance(latest_port, dict) else None
        positions = latest_port.get("positions") if isinstance(latest_port, dict) else []
        return {
            "ok": True,
            "account_id": led.account_id,
            "row_count": len(led.rows),
            "correctable_count": len(led.correctable),
            "recent_rows": [r.model_dump(mode="json") for r in led.rows[:10]],
            "cash_egp": book.get("available_cash") if isinstance(book, dict) else None,
            "positions_count": len(positions or []),
            "latest_portfolio": latest_port,
        }

    def _tool_get_market_pulse(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        doc = self.market.pulse().data
        return {"ok": True, **doc.model_dump(mode="json")}

    def _tool_get_aer_overview(self, args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        limit = min(max(1, int(args.get("limit") or 20)), 60)
        doc = AER.aer_overview(
            self.svc,
            aer_db_path=self.aer_db_path,
            holdings_path=self.aer_holdings_path,
        ).data
        return {
            "ok": True,
            "status": doc.status,
            "updated_at": doc.updated_at,
            "quotes_count": len(doc.quotes),
            "events_count": len(doc.events),
            "news_count": len(doc.news),
            "quotes": [q.model_dump(mode="json") for q in doc.quotes[:limit]],
            "events": [e.model_dump(mode="json") for e in doc.events[:limit]],
            "news": [n.model_dump(mode="json") for n in doc.news[:limit]],
        }

    def _tool_get_tracker_performance(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        doc = LAKE.tracker_performance(
            holdings_path=self.aer_holdings_path,
            mode_env=self.settings.mode,
            home_dir=self.settings.home,
        )
        return {"ok": True, **doc.model_dump(mode="json")}

    def _tool_get_lakehouse_status(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        doc = LAKE.status(mode=self.settings.mode, home_dir=self.settings.home)
        return {"ok": True, **doc.model_dump(mode="json")}

    def _tool_get_research_enrichment(self, args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        section = str(args.get("section") or "all").strip().lower()
        if section not in ("all", "macro", "disclosures", "reconciliation"):
            return {"ok": False, "error": f"Invalid section {section!r}; expected all, macro, disclosures, or reconciliation."}
        tag = str(args.get("tag") or "").strip() or None
        limit = min(max(1, int(args.get("limit") or 20)), 100)
        out: dict[str, Any] = {"ok": True, "admission": "RESEARCH_ONLY"}
        if section in ("all", "macro"):
            m = EV.macro_overview(self.svc, self.macro_home).data
            out["macro"] = {
                "status": m.status,
                "observation_count": m.observation_count,
                "latest": [r.model_dump(mode="json") for r in m.latest_by_indicator[:12]],
            }
        if section in ("all", "disclosures"):
            d = EV.disclosures_overview(self.svc, self.disclosure_home, tag=tag, limit=limit).data
            out["disclosures"] = {
                "status": d.status,
                "total_sightings": d.total_sightings,
                "counts_by_primary_tag": d.counts_by_primary_tag,
                "samples": [s.model_dump(mode="json") for s in d.samples[:10]],
            }
        if section in ("all", "reconciliation"):
            r = EV.reconciliation_overview(self.svc, self.enrichment_home).data
            conflicts = sorted(
                [s for s in r.stocks if isinstance(s, dict) and int(s.get("conflict_count") or 0) > 0],
                key=lambda x: int(x.get("conflict_count") or 0),
                reverse=True,
            )[:10]
            out["reconciliation"] = {
                "status": r.status,
                "stocks_compared": r.stocks_compared,
                "totals_by_status": r.totals_by_status,
                "top_conflicts": conflicts,
            }
        return out

    def _tool_get_corporate_actions_and_fundamentals(self, args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        raw_ticker = str(args.get("ticker") or "").strip()
        ticker = raw_ticker or None
        norm_ticker = raw_ticker.upper().split(".")[0] if raw_ticker else None
        q = str(args.get("q") or "").strip() or norm_ticker
        section = str(args.get("section") or "all").strip().lower()
        if section not in ("all", "upcoming", "past", "official"):
            return {"ok": False, "error": f"Invalid section {section!r}; expected all, upcoming, past, or official."}
        limit = min(max(1, int(args.get("limit") or 15)), 100)
        ca = EV.corporate_actions_overview(self.svc, self.enrichment_home, ticker=ticker, section=section, limit=limit).data
        fn = EV.fundamentals_overview(self.svc, self.enrichment_home, q=q, limit=limit).data
        return {
            "ok": True,
            "admission": "RESEARCH_ONLY",
            "corporate_actions_status": ca.status,
            "sources": ca.sources,
            "upcoming_events": ca.upcoming_events,
            "past_events": ca.past_events[:limit],
            "official_actions": ca.official_actions[:limit],
            "stockanalysis_summary": ca.stockanalysis_summary,
            "eodhd_splits": ca.eodhd_splits,
            "fundamentals": {
                "status": fn.status,
                "fetched_at_utc": fn.fetched_at_utc,
                "row_count": fn.row_count,
                "filtered_count": fn.filtered_count,
                "rows": fn.rows,
            },
        }

    def _tool_get_admission_readiness(self, args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        status = str(args.get("status") or "").strip() or None
        limit = min(max(1, int(args.get("limit") or 30)), 250)
        adm = EV.admission_readiness_overview(self.svc, self.enrichment_home, status=status, limit=limit).data
        return {
            "ok": True,
            "admission": adm.admission,
            "status": adm.status,
            "calendar_verified": adm.calendar_verified,
            "canonical_admitted": adm.canonical_admitted,
            "snapshot_file": adm.snapshot_file,
            "counts_by_status": adm.counts_by_status,
            "securities": adm.securities,
        }

    def _tool_build_market_snapshot(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        dry_run = bool(args.get("dry_run", True))
        if self.settings.mode != "real":
            return {"ok": False, "dry_run": dry_run, "message": "Refused: offline snapshot builds are disabled in demo mode."}
        if self.collector_root is None or self.market_home is None:
            return {"ok": False, "dry_run": dry_run, "message": "Refused: --collector-root and --market-home are required."}
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "message": (
                    f"Dry run: would rebuild market snapshot offline (0 quota) from {self.collector_root} "
                    f"into {self.market_home} using disclosure ledger {self.disclosure_home}."
                ),
            }
        if not (self.collector_root / "captures").is_dir():
            return {
                "ok": False,
                "dry_run": False,
                "message": f"Refused: no captures directory found under {self.collector_root}.",
            }
        from egxlab.market.build import build as build_market, write_snapshot

        doc = build_market(
            self.collector_root,
            disclosure_home=self.disclosure_home,
            retired_components=("yahoo_price_history", "mubasher"),
        )
        snap_path = write_snapshot(doc, self.market_home)
        outcome = doc.get("outcome") or {}
        publishable = bool(outcome.get("publishable", True))
        if publishable:
            ctx.ui_actions.append(A.HydrogenUIAction(
                kind="refresh_ui", label="Refresh market snapshot", params={"scopes": ["market"]}
            ))
        return {
            "ok": publishable,
            "dry_run": False,
            "snapshot_file": snap_path.name,
            "outcome_state": outcome.get("state"),
            "securities": (doc.get("counts") or {}).get("securities"),
            "message": f"Built snapshot {snap_path.name} offline (outcome={outcome.get('state')}, 0 quota).",
        }

    def _tool_get_alpha_scanner(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        mode = str(args.get("mode") or "target").strip().lower()
        cloud_private_blocked = getattr(ctx, "is_cloud", False) and not _allow_private_cloud()
        if mode == "rebalance" and cloud_private_blocked:
            return {
                "ok": False,
                "error": (
                    "Rebalance diff uses local ledger/tracker holdings and stays local by default. "
                    "Set EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD=1 to opt in, or ask for mode='target'."
                ),
            }
        sort = str(args.get("sort") or "mf_hrp").strip().lower()
        top_n = min(max(5, int(args.get("top_n") or 15)), 50)
        capital_egp = float(args.get("capital_egp") or 100_000.0)
        shariah_only = bool(args.get("shariah_only") or False)
        raw_excl = args.get("exclude_tickers")
        if cloud_private_blocked:
            excl = [str(x).strip().upper() for x in raw_excl if str(x).strip()] if isinstance(raw_excl, list) else []
            eff_pos, eff_cash, led_src = {}, 0.0, "cloud_redacted"
        else:
            sp = LAKE.load_scanner_portfolio(self.aer_holdings_path, mode=self.settings.mode, home_dir=self.settings.home)
            excl = [str(x).strip().upper() for x in raw_excl if str(x).strip()] if isinstance(raw_excl, list) else sp.excluded_tickers
            bk = LAKE.read_ledger_book(self.svc)
            use_audited = bk["has_ledger_events"] or bool(bk["positions"])
            if use_audited:
                eff_pos = bk["positions"]
                eff_cash = float(bk["cash_settled"])
                led_src = "ledger"
                eff_costs = bk["avg_costs"] if bk["has_ledger_events"] else None
                eff_rpnl = float(bk["realized_pnl_egp"]) if bk["has_ledger_events"] else 0.0
                eff_fees = float(bk["fees_paid_egp"]) if bk["has_ledger_events"] else 0.0
            else:
                eff_pos = sp.positions
                eff_cash = sp.cash_egp
                led_src = "scanner_portfolio" if sp.positions else "ledger"
                eff_costs = sp.avg_costs
                eff_rpnl = sp.realized_pnl_egp
                eff_fees = sp.total_fees_egp
        try:
            res = LAKE.alpha_scanner(
                sort=sort,
                top_n=top_n,
                capital_egp=capital_egp,
                shariah_only=shariah_only,
                mode=mode,
                ledger_positions=eff_pos,
                ledger_cash_egp=eff_cash,
                ledger_source=led_src,
                avg_costs=None if cloud_private_blocked else eff_costs,
                realized_pnl_egp=0.0 if cloud_private_blocked else eff_rpnl,
                fees_paid_egp=0.0 if cloud_private_blocked else eff_fees,
                exclude_tickers=excl,
                aer_db_path=self.aer_db_path,
                enrichment_home=self.enrichment_home,
                mode_env=self.settings.mode,
                home_dir=self.settings.home,
                holdings_path=None if cloud_private_blocked else self.aer_holdings_path,
                allow_aer_held_lookup=not cloud_private_blocked,
            )
        except (LAKE.Unavailable, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        return {
            "ok": True,
            "label": res.label,
            "as_of_date": res.as_of_date,
            "mode": res.mode,
            "sort": res.sort,
            "regime_bm_above_10m_sma": res.regime_bm_above_10m_sma,
            "regime_bm_sma_dist_pct": res.regime_bm_sma_dist_pct,
            "regime_breadth_126_pct": res.regime_breadth_126_pct,
            "regime_note": res.regime_note,
            "capital_egp": res.capital_egp,
            "allocated_egp": res.allocated_egp,
            **({} if cloud_private_blocked else {
                "rebalance_buy_egp": res.rebalance_buy_egp,
                "rebalance_sell_egp": res.rebalance_sell_egp,
                "rebalance_fees_egp": res.rebalance_fees_egp,
            }),
            "upcoming_events_count": res.upcoming_events_count,
            "shariah_pass_count": res.shariah_pass_count,
            "rows": [
                {
                    "ticker": r.ticker,
                    "sector": r.sector,
                    "close": r.close,
                    "hrp_weight_pct": r.hrp_weight_pct,
                    "action": r.action,
                    **({} if cloud_private_blocked else {
                        "delta_shares": r.delta_shares,
                        "trade_notional_egp": r.trade_notional_egp,
                    }),
                    "shariah_proxy": r.shariah_proxy,
                    "quality_score_4": r.quality_score_4,
                    "upcoming_event": r.upcoming_event,
                    "flags": [f for f in r.flags if not (cloud_private_blocked and f == "HELD")],
                }
                for r in res.rows[:15]
            ],
        }

    def _tool_get_alpha_backtest(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        sort = str(args.get("sort") or "mf_hrp").strip().lower()
        top_n = min(max(5, int(args.get("top_n") or 30)), 50)
        max_sector_pct = float(args.get("max_sector_pct") or 30.0)
        min_adv_egp = float(args.get("min_adv_egp") if args.get("min_adv_egp") is not None else 500_000.0)
        shariah_only = bool(args.get("shariah_only") or False)
        hedge_mode = str(args.get("hedge_mode") or "sma10_50_50").strip().lower()
        rt_cost_bps = float(args.get("rt_cost_bps") if args.get("rt_cost_bps") is not None else 60.0)
        compare_hedges = bool(args.get("compare_hedges") or False)
        raw_excl = args.get("exclude_tickers")
        if isinstance(raw_excl, list):
            excl = [str(x).strip().upper() for x in raw_excl if str(x).strip()]
        elif getattr(ctx, "is_cloud", False) and not _allow_private_cloud():
            excl = []
        else:
            excl = LAKE.load_scanner_portfolio(self.aer_holdings_path, mode=self.settings.mode, home_dir=self.settings.home).excluded_tickers
        try:
            res = LAKE.alpha_backtest(
                sort=sort,
                top_n=top_n,
                min_adv_egp=min_adv_egp,
                max_sector_pct=max_sector_pct,
                shariah_only=shariah_only,
                hedge_mode=hedge_mode,
                rt_cost_bps=rt_cost_bps,
                exclude_tickers=excl,
                enrichment_home=self.enrichment_home,
                mode_env=self.settings.mode,
                home_dir=self.settings.home,
            )
            cmp_map: dict[str, dict[str, Any]] | None = None
            if compare_hedges:
                cmp_map = {}
                for hm in ("sma10_50_50", "breadth50_tbill", "none"):
                    b = res if hm == hedge_mode else LAKE.alpha_backtest(
                        sort=sort,
                        top_n=top_n,
                        min_adv_egp=min_adv_egp,
                        max_sector_pct=max_sector_pct,
                        shariah_only=shariah_only,
                        hedge_mode=hm,
                        rt_cost_bps=rt_cost_bps,
                        exclude_tickers=excl,
                        enrichment_home=self.enrichment_home,
                        mode_env=self.settings.mode,
                        home_dir=self.settings.home,
                    )
                    cmp_map[hm] = {
                        "usd_cagr_pct": b.usd.cagr_pct,
                        "usd_sharpe": b.usd.sharpe,
                        "usd_max_dd_pct": b.usd.max_dd_pct,
                        "nom_cagr_pct": b.nominal.cagr_pct,
                        "pct_months_hedged": b.pct_months_hedged,
                    }
        except (LAKE.Unavailable, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        out: dict[str, Any] = {
            "ok": True,
            "label": res.label,
            "start_date": res.start_date,
            "end_date": res.end_date,
            "months": res.months,
            "sort": res.sort,
            "top_n": res.top_n,
            "shariah_only": res.shariah_only,
            "hedge_mode": res.hedge_mode,
            "rt_cost_bps": res.rt_cost_bps,
            "avg_monthly_turnover_pct": res.avg_monthly_turnover_pct,
            "pct_months_hedged": res.pct_months_hedged,
            "nominal": res.nominal.model_dump(),
            "real": res.real.model_dump(),
            "usd": res.usd.model_dump(),
            "benchmark_usd": res.benchmark_usd.model_dump(),
            "annual_returns": [r.model_dump() for r in res.annual_returns],
        }
        if cmp_map is not None:
            out["hedge_comparison"] = cmp_map
        return out

    def _tool_get_daily_brief(self, _args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        if getattr(ctx, "is_cloud", False) and not _allow_private_cloud():
            return {
                "ok": False,
                "error": (
                    "Daily Action Brief includes local holdings/risk alerts and stays local by default. "
                    "Set EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD=1 to opt in."
                ),
            }
        sp = LAKE.load_scanner_portfolio(self.aer_holdings_path, mode=self.settings.mode, home_dir=self.settings.home)
        bk = LAKE.read_ledger_book(self.svc)
        use_audited = bk["has_ledger_events"] or bool(bk["positions"])
        try:
            brief = LAKE.generate_daily_brief(
                ledger_positions=bk["positions"] if use_audited else sp.positions,
                ledger_cash_egp=float(bk["cash_settled"]) if use_audited else sp.cash_egp,
                ledger_source="ledger" if use_audited else ("scanner_portfolio" if sp.positions else "ledger"),
                avg_costs=bk["avg_costs"] if bk["has_ledger_events"] else (None if bk["positions"] else sp.avg_costs),
                realized_pnl_egp=float(bk["realized_pnl_egp"]) if bk["has_ledger_events"] else (0.0 if bk["positions"] else sp.realized_pnl_egp),
                fees_paid_egp=float(bk["fees_paid_egp"]) if bk["has_ledger_events"] else (0.0 if bk["positions"] else sp.total_fees_egp),
                enrichment_home=self.enrichment_home,
                aer_db_path=self.aer_db_path,
                holdings_path=self.aer_holdings_path,
                mode_env=self.settings.mode,
                home_dir=self.settings.home,
                persist=False,
            )
        except (LAKE.Unavailable, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        return {
            "ok": True,
            "as_of_date": brief.as_of_date,
            "regime_note": brief.regime_note,
            "regime_bm_sma_dist_pct": brief.regime_bm_sma_dist_pct,
            "regime_breadth_126_pct": brief.regime_breadth_126_pct,
            "tracker_note": brief.tracker_note,
            "tracker_market_value_egp": brief.tracker_market_value_egp,
            "tracker_unrealized_pnl_egp": brief.tracker_unrealized_pnl_egp,
            "risk_alerts": brief.risk_alerts,
            "rebalance_orders": [o.model_dump() for o in brief.rebalance_orders],
            "shariah_picks": [p.model_dump() for p in brief.shariah_picks],
            "file_path": brief.file_path,
        }

    def _tool_get_scanner_portfolio(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        sp = LAKE.load_scanner_portfolio(self.aer_holdings_path, mode=self.settings.mode, home_dir=self.settings.home)
        return {
            "ok": sp.ok,
            "message": sp.message,
            "positions": sp.positions,
            "avg_costs": sp.avg_costs,
            "cash_egp": sp.cash_egp,
            "excluded_tickers": sp.excluded_tickers,
            "realized_pnl_egp": sp.realized_pnl_egp,
            "total_fees_egp": sp.total_fees_egp,
            "recent_trades": [t.model_dump() for t in sp.trades[-10:]],
        }

    def _tool_ask_library(self, args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        from egxlab import library as LIB

        q = str(args.get("query") or "").strip()
        if not q:
            return {"ok": False, "error": "query is required."}
        with self.svc.store() as s:
            ans = LIB.ask(s, self.settings, q, LIB.Scope(as_of=utcnow()))
        return {"ok": True, "data": ans.model_dump(mode="json")}

    def _tool_get_ml_status(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        from egxlab.research.ml import tuning as TU
        from egxlab.research.ml import workbench as W

        with self.svc.store() as s:
            ov = W.overview(s, self.svc.mode, home=self.settings.home)
            tuns = TU.tunings(s)
        return {
            "ok": True,
            "mode": self.settings.mode,
            "datasets": len(ov.get("datasets") or []),
            "runs": len(ov.get("runs") or []),
            "tunings": len(tuns),
        }

    def _tool_list_quant_engines(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        engines = list(self.quant.engines().engines)
        presets = self.quant.presets().presets
        exps = self.quant.experiments().experiments
        return {
            "ok": True,
            "available_panels": self.quant.available_panels(),
            "engines": engines,
            "preset_count": len(presets),
            "experiment_count": len(exps),
            "recent_experiments": exps[:8],
        }

    def _tool_run_quant_experiment(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        engine = str(args.get("engine") or "").strip()
        if not engine:
            return {"ok": False, "error": "engine is required."}
        params = args.get("params") if isinstance(args.get("params"), dict) else {}
        seed = int(args.get("seed") if args.get("seed") is not None else 42)
        if isinstance(args.get("panel"), dict) and args["panel"].get("kind"):
            panel_spec = dict(args["panel"])
        else:
            panel_kind = str(args.get("panel_kind") or "none").strip()
            panel_spec = {"kind": panel_kind}
            if isinstance(args.get("panel_isins"), list):
                panel_spec["isins"] = [str(x) for x in args["panel_isins"]]
        if panel_spec.get("kind") == "synthetic":
            panel_spec.setdefault("seed", seed)
        payload = A.QuantRunIn(
            engine=engine,
            panel=panel_spec,
            params=params,
            seed=seed,
            confirm="RESEARCH_ONLY",
        )
        res = self.quant.run(payload)
        if res.ok:
            ctx.ui_actions.append(A.HydrogenUIAction(
                kind="refresh_ui", label=f"Refresh quant ({res.experiment_id})", params={"scopes": ["quant"]}
            ))
        return {"ok": res.ok, **res.model_dump(mode="json")}

    def _tool_save_research_question(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        question = str(args.get("question") or "").strip()
        conclusion = str(args.get("conclusion") or "").strip()
        if not question or not conclusion:
            return {"ok": False, "error": "Both question and conclusion are required."}
        raw_day = args.get("as_of_session")
        as_of = date.fromisoformat(str(raw_day)) if raw_day else datetime.now(CAIRO).date()
        refs_in = [
            A.RefIn(ref_kind=r["ref_kind"], ref_id=r["ref_id"])
            for r in (args.get("refs") or [])
            if isinstance(r, dict) and r.get("ref_kind") and r.get("ref_id")
        ]
        payload = A.SavedQuestionIn(
            question=question,
            as_of_session=as_of,
            conclusion=conclusion,
            disposition="OPEN",
            disposition_reason="",
            refs=refs_in,
        )
        ok, msg = self.questions.record(payload)
        if ok:
            ctx.ui_actions.append(A.HydrogenUIAction(
                kind="refresh_ui", label="Refresh saved questions", params={"scopes": ["questions"]}
            ))
        return {"ok": ok, "message": msg}

    def _tool_get_collection_status(self, _args: dict[str, Any], _ctx: _ExecutionContext) -> dict[str, Any]:
        doc = collection_catch_up(self.collector_root)
        serialized = json.loads(json.dumps(doc, default=str))
        return {"ok": True, **serialized}

    def _resolve_eodhd_home(self) -> Path:
        assert self.enrichment_home is not None
        for cand in (
            self.enrichment_home / "eodhd",
            self.enrichment_home.parent / "eodhd",
            Path.home() / "AppData" / "Local" / "AQR Lab" / "research" / "EODHD",
        ):
            if cand.is_dir():
                return cand
        return self.enrichment_home

    def _tool_run_data_collection(self, args: dict[str, Any], ctx: _ExecutionContext) -> dict[str, Any]:
        target = str(args.get("target") or "").strip()
        dry_run = bool(args.get("dry_run", True))
        if self.settings.mode != "real":
            return {"ok": False, "target": target, "dry_run": dry_run,
                    "message": "Refused: data collection and enrichment refresh are disabled in demo mode."}

        if target == "macro_refresh":
            if self.macro_home is None:
                return {"ok": False, "target": target, "dry_run": dry_run,
                        "message": "Refused: no --macro-home directory is configured."}
            if dry_run:
                return {"ok": True, "target": target, "dry_run": True,
                        "message": f"Dry run: would refresh World Bank & Open ER macro ledger into {self.macro_home} (0 EGX/EODHD quota)."}
            from egxlab.staging.egypt_macro import collect_egypt_macro

            summary = collect_egypt_macro(self.macro_home)
            ctx.ui_actions.append(A.HydrogenUIAction(
                kind="refresh_ui", label="Refresh macro view", params={"scopes": ["research-macro"]}
            ))
            return {"ok": True, "target": target, "dry_run": False,
                    "message": f"Macro refresh completed ({summary.get('total_inserted', 0)} new rows, 0 EGX/EODHD quota).",
                    "summary": summary}

        if target == "enrichment_refresh":
            if self.market_home is None or self.enrichment_home is None:
                return {"ok": False, "target": target, "dry_run": dry_run,
                        "message": "Refused: --market-home and --enrichment-home are required."}
            eodhd_home = self._resolve_eodhd_home()
            disclosure_home = self.disclosure_home or self.enrichment_home
            if dry_run:
                return {"ok": True, "target": target, "dry_run": True,
                        "message": f"Dry run: would recompute enrichment & admission readiness into {self.enrichment_home} (0 EGX/EODHD quota)."}
            from egxlab.staging.daily_enrichment import run_enrichment

            summary = run_enrichment(
                market_home=self.market_home,
                eodhd_home=eodhd_home,
                disclosure_home=disclosure_home,
                macro_home=self.macro_home or self.enrichment_home,
                out_dir=self.enrichment_home,
                run_macro=False,
            )
            ctx.ui_actions.append(A.HydrogenUIAction(
                kind="refresh_ui", label="Refresh enrichment views", params={"scopes": ["research"]}
            ))
            return {"ok": True, "target": target, "dry_run": False,
                    "message": f"Enrichment refresh complete ({summary.get('reconciliation_stocks', 0)} reconciled stocks, 0 EGX/EODHD quota).",
                    "summary": summary, "counts_by_status": summary.get("admission_counts")}

        if target == "corporate_actions_refresh":
            if self.market_home is None or self.enrichment_home is None:
                return {"ok": False, "target": target, "dry_run": dry_run,
                        "message": "Refused: --market-home and --enrichment-home are required."}
            disclosure_home = self.disclosure_home or self.enrichment_home
            if dry_run:
                return {"ok": True, "target": target, "dry_run": True,
                        "message": f"Dry run: would refresh EGX disclosure actions, FoudaLens calendar, TradingView fundamentals, and StockAnalysis dividends into {self.enrichment_home} (0 EGX/EODHD quota)."}
            from egxlab.staging.corporate_actions import build_corporate_actions_summary

            summary = build_corporate_actions_summary(
                self.enrichment_home,
                disclosure_home=disclosure_home,
                market_home=self.market_home,
                run_network=True,
                stockanalysis_limit=15,
                run_eodhd_splits=False,
            )
            ctx.ui_actions.append(A.HydrogenUIAction(
                kind="refresh_ui", label="Refresh corporate actions & fundamentals", params={"scopes": ["research"]}
            ))
            srcs = summary.get("sources") or {}
            return {
                "ok": True,
                "target": target,
                "dry_run": False,
                "message": (
                    f"Corporate actions & fundamentals refreshed (0 EGX/EODHD quota): "
                    f"upcoming={(srcs.get('foudalens') or {}).get('upcoming_count', 0)}, "
                    f"official={(srcs.get('egx_official_disclosures') or {}).get('action_count', 0)}, "
                    f"fundamentals={(srcs.get('tradingview_fundamentals') or {}).get('row_count', 0)}."
                ),
                "summary": srcs,
            }

        if target == "eodhd_splits":
            if dry_run:
                return {"ok": True, "target": target, "dry_run": True,
                        "message": "Dry run only: eodhd_splits spends up to 2 daily EODHD API calls. Re-run with dry_run=false and 'Allow live quota collection' checked."}
            if not ctx.allow_live_quota:
                return {"ok": False, "target": target, "dry_run": False,
                        "message": "Refused: live eodhd_splits spends EODHD daily quota. Check 'Allow live quota collection' in the Hydrogen drawer first."}
            if self.enrichment_home is None:
                return {"ok": False, "target": target, "dry_run": False,
                        "message": "Refused: --enrichment-home must be configured."}
            from egxlab.staging.corporate_actions import _load_json_if_valid, collect_eodhd_targeted_splits

            recon = _load_json_if_valid(self.enrichment_home / "reconciliation_summary.json")
            res = collect_eodhd_targeted_splits(
                self.enrichment_home,
                recon,
                eodhd_home=self._resolve_eodhd_home(),
                max_calls=2,
            )
            ctx.ui_actions.append(A.HydrogenUIAction(
                kind="refresh_ui", label="Refresh split history", params={"scopes": ["research"]}
            ))
            return {
                "ok": res.get("status") in ("OK", "NO_TARGETS_PENDING"),
                "target": target,
                "dry_run": False,
                "message": f"EODHD targeted splits finished (status={res.get('status')}, requests={res.get('requests', 0)}).",
                "summary": res,
            }

        if target in ("disclosures_catchup", "eodhd_capture"):
            if dry_run:
                return {"ok": True, "target": target, "dry_run": True,
                        "message": f"Dry run only: {target} spends daily external API quota. Re-run with dry_run=false and 'Allow live quota collection' checked to execute."}
            if not ctx.allow_live_quota:
                return {"ok": False, "target": target, "dry_run": False,
                        "message": f"Refused: live {target} spends external daily quota. Check 'Allow live quota collection' in the Hydrogen drawer first."}
            if target == "disclosures_catchup":
                if self.collector_root is None or self.disclosure_home is None:
                    return {"ok": False, "target": target, "dry_run": False,
                            "message": "Refused: --collector-root and --disclosure-home must be configured."}
                from egxlab.staging.scheduled_disclosures import run as run_disclosures

                res = run_disclosures(self.collector_root, self.disclosure_home)
                ctx.ui_actions.append(A.HydrogenUIAction(
                    kind="refresh_ui", label="Refresh disclosures & system", params={"scopes": ["research", "system"]}
                ))
                return {"ok": True, "target": target, "dry_run": False,
                        "message": f"Disclosures catch-up finished (state={res.get('state')}, requests={res.get('requests')}).",
                        "summary": res}

            if self.market_home is None or self.enrichment_home is None:
                return {"ok": False, "target": target, "dry_run": False,
                        "message": "Refused: --market-home and --enrichment-home must be configured."}
            cal = self.settings.raw.get("calendar_path") if isinstance(self.settings.raw, dict) else None
            if isinstance(cal, str) and cal:
                cal_path = Path(cal)
            elif (ROOT / "config" / "egx_calendar.csv").is_file():
                cal_path = ROOT / "config" / "egx_calendar.csv"
            else:
                cal_path = self.market_home / "calendar_egx.json"
            if not cal_path.is_file():
                return {"ok": False, "target": target, "dry_run": False,
                        "message": f"Refused: calendar file not found at {cal_path}."}
            from egxlab.staging.eodhd_capture import report as run_eodhd

            eodhd_state = self._resolve_eodhd_home()
            res = run_eodhd(self.market_home, cal_path, eodhd_state, os.environ.get("EODHD_API_TOKEN"), datetime.now(timezone.utc))
            ctx.ui_actions.append(A.HydrogenUIAction(
                kind="refresh_ui", label="Refresh enrichment", params={"scopes": ["research"]}
            ))
            return {"ok": res.get("state") == "CHECKED", "target": target, "dry_run": False,
                    "message": f"EODHD capture finished (state={res.get('state')}, requests={res.get('requests', 0)}).",
                    "summary": res}

        return {"ok": False, "target": target, "dry_run": dry_run,
                "message": f"Unknown collection target {target!r}. Expected macro_refresh, enrichment_refresh, corporate_actions_refresh, eodhd_splits, disclosures_catchup, or eodhd_capture."}

    # --------------------------------------------------------------------------------------------- tool declarations
    @staticmethod
    def _build_tool_defs() -> list[_ToolDef]:
        return [
            _ToolDef(
                name="navigate_app",
                category="ui",
                description="Navigate the browser UI to a page, optional report, security ISIN/stock, or section anchor.",
                parameters={
                    "type": "object",
                    "properties": {
                        "view": {"type": "string", "enum": list(VALID_VIEWS)},
                        "stock": {"type": "string"},
                        "report": {"type": "string"},
                        "market": {"type": "string", "description": "ISIN to open on the Market data page."},
                        "series": {"type": "string"},
                        "anchor": {"type": "string", "description": "Optional DOM id to scroll to (e.g. rs-enrichment)."},
                        "ws": {"type": "string", "description": "Terminal workspace key (e.g. portfolio, research, market, data)."},
                        "panel": {"type": "string", "description": "Optional terminal panel id."},
                    },
                    "required": ["view"],
                },
            ),
            _ToolDef(
                name="set_theme",
                category="ui",
                description="Switch the application visual theme between dark, light, and system.",
                parameters={
                    "type": "object",
                    "properties": {"theme": {"type": "string", "enum": list(VALID_THEMES)}},
                    "required": ["theme"],
                },
            ),
            _ToolDef(
                name="refresh_ui",
                category="ui",
                description="Refresh cached UI data in the browser after a run or collection.",
                parameters={
                    "type": "object",
                    "properties": {"scopes": {"type": "array", "items": {"type": "string"}}},
                },
            ),
            _ToolDef(
                name="get_system_status",
                category="system",
                description="Inspect system health, data freshness, blockers, collector summary, and AI usage ceilings.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="search_market_securities",
                category="market",
                description="Search captured EGX securities by ticker, Arabic/English name, or ISIN.",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": "integer"},
                    },
                },
            ),
            _ToolDef(
                name="get_security_card",
                category="market",
                description="Fetch metadata and recent official closing prices for a specific security ISIN.",
                parameters={
                    "type": "object",
                    "properties": {
                        "isin": {"type": "string"},
                        "history_n": {"type": "integer"},
                    },
                    "required": ["isin"],
                },
            ),
            _ToolDef(
                name="get_reports_and_overview",
                category="portfolio",
                local_only=True,
                description="List daily reports and summarize positions/status of the latest or requested report.",
                parameters={
                    "type": "object",
                    "properties": {"report_id": {"type": "string"}},
                },
            ),
            _ToolDef(
                name="get_portfolio_and_ledger",
                category="portfolio",
                local_only=True,
                description="Read live ledger cash balance, positions, event count, and latest portfolio view.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="get_research_enrichment",
                category="research",
                description="Read RESEARCH_ONLY macro series, tagged Arabic/English disclosures, and EODHD reconciliation.",
                parameters={
                    "type": "object",
                    "properties": {
                        "section": {"type": "string", "enum": ["all", "macro", "disclosures", "reconciliation"]},
                        "tag": {"type": "string"},
                        "limit": {"type": "integer"},
                    },
                },
            ),
            _ToolDef(
                name="get_corporate_actions_and_fundamentals",
                category="research",
                description="Read RESEARCH_ONLY upcoming FoudaLens events, official EGX corporate actions, StockAnalysis multi-year dividends, EODHD splits, and TradingView EGX fundamentals.",
                parameters={
                    "type": "object",
                    "properties": {
                        "ticker": {"type": "string", "description": "Optional EGX ticker filter (e.g. COMI, MPCI)."},
                        "q": {"type": "string", "description": "Optional fundamentals search by symbol, name, or sector."},
                        "section": {"type": "string", "enum": ["all", "upcoming", "past", "official"]},
                        "limit": {"type": "integer"},
                    },
                },
            ),
            _ToolDef(
                name="get_admission_readiness",
                category="research",
                description="Inspect RESEARCH_ONLY per-security admission readiness (ELIGIBLE_RESEARCH_ONLY, QUARANTINED_CONFLICT, INSUFFICIENT_HISTORY, EXCLUDED_NON_EQUITY).",
                parameters={
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "limit": {"type": "integer"},
                    },
                },
            ),
            _ToolDef(
                name="get_alpha_scanner",
                category="research",
                description="Read RESEARCH_ONLY Alpha & HRP scanner rankings, 10M SMA regime gauge, Rebalance vs Ledger/Tracker diff, TradingView Shariah proxy, and AER dividend/news alerts.",
                parameters={
                    "type": "object",
                    "properties": {
                        "mode": {"type": "string", "enum": ["target", "rebalance"]},
                        "sort": {"type": "string", "enum": ["mf_hrp", "hdlv_hrp"]},
                        "top_n": {"type": "integer"},
                        "capital_egp": {"type": "number"},
                        "shariah_only": {"type": "boolean"},
                        "exclude_tickers": {"type": "array", "items": {"type": "string"}},
                    },
                },
            ),
            _ToolDef(
                name="get_alpha_backtest",
                category="research",
                description="Run RESEARCH_ONLY walk-forward HRP simulation since 2012 in Nominal, Real, and USD with optional hedge-mode comparison and calendar-year breakdown.",
                parameters={
                    "type": "object",
                    "properties": {
                        "sort": {"type": "string", "enum": ["mf_hrp", "hdlv_hrp"]},
                        "top_n": {"type": "integer"},
                        "max_sector_pct": {"type": "number"},
                        "min_adv_egp": {"type": "number"},
                        "shariah_only": {"type": "boolean"},
                        "hedge_mode": {"type": "string", "enum": ["sma10_50_50", "breadth50_tbill", "none"]},
                        "rt_cost_bps": {"type": "number"},
                        "exclude_tickers": {"type": "array", "items": {"type": "string"}},
                        "compare_hedges": {"type": "boolean"},
                    },
                },
            ),
            _ToolDef(
                name="get_market_pulse",
                category="market",
                description="Inspect market breadth, advancing/declining counts, and unusual volume alerts from the market snapshot.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="get_aer_overview",
                category="market",
                description="Read live EGX screener quotes, corporate dividend notices, and classified news from the market live feed.",
                parameters={
                    "type": "object",
                    "properties": {"limit": {"type": "integer"}},
                },
            ),
            _ToolDef(
                name="get_tracker_performance",
                category="portfolio",
                local_only=True,
                description="Compute time-weighted portfolio performance, drawdown, benchmark excess return, and dated ledger cashflows.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="get_lakehouse_status",
                category="research",
                description="Inspect lakehouse research tables, row counts, latest snapshot id, and session date bounds.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="get_daily_brief",
                category="research",
                local_only=True,
                description="Read the generated Daily Action Brief (regime, held risk alerts, actionable rebalance orders, and top Shariah proxy picks).",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="get_scanner_portfolio",
                category="portfolio",
                local_only=True,
                description="Read local Portfolio Tracker positions, weighted average cost basis, settled cash, realized P&L, fees, exclusions, and recent fills.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="ask_library",
                category="research",
                description="Search cited documents in the local EGX Quant Lab research library.",
                parameters={
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            ),
            _ToolDef(
                name="get_ml_status",
                category="research",
                description="Inspect ML workbench dataset, run, and tuning counts.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="list_quant_engines",
                category="quant",
                description="List available RESEARCH_ONLY quant engines, data panels, saved presets, and recent experiments.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="run_quant_experiment",
                category="quant",
                mutates_state=True,
                description="Execute a deterministic RESEARCH_ONLY quant experiment and record it in the quant register.",
                parameters={
                    "type": "object",
                    "properties": {
                        "engine": {"type": "string"},
                        "panel_kind": {"type": "string", "description": "none, synthetic, demo, or staged"},
                        "panel": {"type": "object", "description": "Optional full panel dict (overrides panel_kind)."},
                        "panel_isins": {"type": "array", "items": {"type": "string"}, "description": "ISINs when panel_kind='staged'."},
                        "params": {"type": "object"},
                        "seed": {"type": "integer"},
                    },
                    "required": ["engine"],
                },
            ),
            _ToolDef(
                name="save_research_question",
                category="research",
                mutates_state=True,
                description="Persist a research question and conclusion thread into the local home.",
                parameters={
                    "type": "object",
                    "properties": {
                        "question": {"type": "string"},
                        "conclusion": {"type": "string"},
                        "as_of_session": {"type": "string"},
                    },
                    "required": ["question", "conclusion"],
                },
            ),
            _ToolDef(
                name="get_collection_status",
                category="collection",
                description="Check EGX disclosure/history collection catch-up state and missed sessions.",
                parameters={"type": "object", "properties": {}},
            ),
            _ToolDef(
                name="run_data_collection",
                category="collection",
                mutates_state=True,
                description=(
                    "Refresh macro/enrichment/corporate_actions_refresh (0 EGX/EODHD quota) or run quota-gated "
                    "eodhd_splits / disclosures_catchup / eodhd_capture. Live quota targets require dry_run=false AND user opt-in checkbox."
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "enum": [
                                "macro_refresh",
                                "enrichment_refresh",
                                "corporate_actions_refresh",
                                "eodhd_splits",
                                "disclosures_catchup",
                                "eodhd_capture",
                            ],
                        },
                        "dry_run": {"type": "boolean"},
                    },
                    "required": ["target"],
                },
            ),
            _ToolDef(
                name="build_market_snapshot",
                category="collection",
                mutates_state=True,
                description="Rebuild the Market Data snapshot offline from retained captures & disclosure ledger (0 external quota). Default dry_run=true.",
                parameters={
                    "type": "object",
                    "properties": {
                        "dry_run": {"type": "boolean"},
                    },
                },
            ),
        ]


def _summarize_tool_result(name: str, out: dict[str, Any]) -> str:
    if not out.get("ok", True):
        return str(out.get("error") or out.get("message") or "failed")[:120]
    if name == "navigate_app":
        return f"view={out.get('navigated', {}).get('view')}"
    if name == "set_theme":
        return f"theme={out.get('theme')}"
    if name == "get_system_status":
        return f"health={out.get('health')}, blockers={out.get('blocker_count')}"
    if name == "search_market_securities":
        return f"{len(out.get('items') or [])} matched (total {out.get('total')})"
    if name == "get_security_card":
        return f"{out.get('ticker') or out.get('isin')} ({out.get('history_rows')} bars)"
    if name == "run_quant_experiment":
        return f"{out.get('experiment_id')} ({out.get('status')})"
    if name == "run_data_collection":
        return str(out.get("message") or f"target={out.get('target')}")[:120]
    if name == "get_collection_status":
        return f"state={out.get('state')}"
    if name == "get_corporate_actions_and_fundamentals":
        fund = out.get("fundamentals") or {}
        fund_cnt = fund.get("filtered_count", fund.get("row_count", 0))
        return f"upcoming={len(out.get('upcoming_events') or [])}, official={len(out.get('official_actions') or [])}, fundamentals={fund_cnt}"
    if name == "get_admission_readiness":
        counts = out.get("counts_by_status") or {}
        return f"eligible={counts.get('ELIGIBLE_RESEARCH_ONLY', 0)}, conflict={counts.get('QUARANTINED_CONFLICT', 0)}, listed={len(out.get('securities') or [])}"
    if name == "get_alpha_scanner":
        return f"{out.get('mode', 'target')} · {len(out.get('rows') or [])} rows · 10M={out.get('regime_bm_sma_dist_pct')}%"
    if name == "get_alpha_backtest":
        u = out.get("usd") or {}
        return f"{out.get('hedge_mode', 'sma10_50_50')} · USD CAGR {u.get('cagr_pct')}% · DD {u.get('max_dd_pct')}%"
    if name == "get_daily_brief":
        return f"{out.get('as_of_date', '')} · alerts={len(out.get('risk_alerts') or [])} · orders={len(out.get('rebalance_orders') or [])}"
    if name == "get_scanner_portfolio":
        return f"positions={len(out.get('positions') or {})} · realized={out.get('realized_pnl_egp', 0)}"
    if name == "get_market_pulse":
        return f"equities={out.get('equities', 0)}, adv={out.get('advancing', 0)}, dec={out.get('declining', 0)}"
    if name == "get_aer_overview":
        return f"{out.get('status')} · quotes={out.get('quotes_count', 0)}, events={out.get('events_count', 0)}, news={out.get('news_count', 0)}"
    if name == "get_tracker_performance":
        return f"equity={out.get('total_equity_egp', 0)} · twr={out.get('twrr_pct')}%"
    if name == "get_lakehouse_status":
        return f"{out.get('snapshot_id', 'none')} · {out.get('sessions', 0)} sessions"
    if name == "build_market_snapshot":
        return str(out.get("message") or f"ok={out.get('ok')}")[:120]
    return "ok"


__all__ = ["DEFAULT_MODEL", "HydrogenService", "HydrogenUpstreamError", "INTERACTIONS_URL"]
