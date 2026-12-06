"""The local web application: the ``egx-api/1`` JSON API plus the built browser interface (``web/dist``).

Local-only by construction:

* the server binds to 127.0.0.1 (``egxlab app``); requests whose Host is not ``127.0.0.1`` or ``localhost`` are refused,
  which also defeats DNS rebinding;
* reads open a read-only store handle per request; no request can choose a home, a path or a mode;
* writes (recording trades and cash already made at the broker, corrections, owner approval) must be JSON, come from this
  application's own origin and carry the per-launch session token; they call the existing controlled actions, which
  open a writer only for the action and are idempotent per submission id. Approval eligibility is re-checked on the
  server at the moment of the action;
* no CORS headers are sent, and every response carries a strict Content-Security-Policy (no inline or remote scripts), so
  stored text such as news is always displayed as text.

Nothing here places an order, starts a collection or calls a model.
"""
from __future__ import annotations

import json
import logging
import math
import re
import secrets
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from egxlab import contracts as C
from egxlab.agents.hydrogen import HydrogenService
from egxlab.api import aer_view as AER
from egxlab.api import contracts as A
from egxlab.api import enrichment_view as EV
from egxlab.api import lakehouse_view as LAKE
from egxlab.api import layouts as LAY
from egxlab.api import status as STATUS
from egxlab.api.question_view import SAVED_EFFECT, Questions
from egxlab.api.quant_view import Conflict, QuantService
from egxlab.api.service import NotFound, ReadService, config_identity, home_identity, home_name
from egxlab.api.staging_view import DEFAULT_CANDIDATE_PACKAGE, StagingService
from egxlab.api.catch_up import NOTES as CATCH_UP_NOTES, collection_catch_up
from egxlab.api.market_view import MarketService, SnapshotInvalid
from egxlab.config import ROOT, Settings, load_settings
from egxlab.execution import shorting as SH
from egxlab.extract.common import CAIRO

log = logging.getLogger("egxlab.api")
DIST = ROOT / "web" / "dist"
MAX_BODY = 128_000
# 'wasm-unsafe-eval' lets the bundled Perspective grids compile their WebAssembly (no JavaScript eval); worker-src allows its
# same-origin blob worker, built from the bundled package. Nothing from outside the origin is ever loaded.
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
WRITE_ACTIONS = ["record-fill", "record-cash", "record-correction", "approve-strategy", "save-layout", "ml-build-dataset",
                 "ml-run", "ml-tune", "candidate", "quant-run", "quant-preset-save", "quant-study-run", "save-question",
                 "fee-profile-save", "execution-profile-save", "shorting-profile-save", "short-compare", "numeric-fact-verify",
                 "agent-chat", "agent-reset", "aer-sync", "scanner-portfolio", "eod-refresh"]
FEE_PROFILE_EFFECT = ("SCENARIO ASSUMPTION saved in this home: runs that name this profile from now on use the new "
                      "version; results already recorded keep the version they ran with. Not a verified fee schedule, "
                      "and it changes no ledger entry.")
EXECUTION_PROFILE_EFFECT = ("EXECUTION SCENARIO saved in this home: runs selecting this profile bind to the new "
                            "version; prior saved experiments retain their recorded assumptions.")
SHORTING_PROFILE_EFFECT = ("HYPOTHETICAL COMPETITION ASSUMPTION saved in this home: default paths stay long-only; "
                           "real-market shorting remains blocked (UNVERIFIED_EGX_SHORT_RULES).")
CANDIDATE_EFFECT = ("RESEARCH_ONLY: the staged histories feed no report, recommendation, portfolio value, order or "
                    "backtest. Price basis stays UNKNOWN.")
ML_EFFECT = ("DEMO research record only: it feeds no report, strategy, gate, recommendation or order. Not investment "
             "validation.")
LIMIT_SHARES = Decimal(1_000_000_000)          # plausibility bounds for owner entries (not trading limits)
LIMIT_PRICE = Decimal(10_000_000)
LIMIT_AMOUNT = Decimal(10_000_000_000)
EARLIEST = date(1990, 1, 1)
ENTRY_EFFECT = "Shown in the history now; included in the totals after the next daily report. No order was placed."


class SecurityHeaders:
    """Pure ASGI middleware: security headers on every response, no-store on the API."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        api = scope.get("path", "").startswith("/api/")

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                extra = {b"content-security-policy": CSP.encode(), b"x-content-type-options": b"nosniff",
                         b"referrer-policy": b"no-referrer", b"x-frame-options": b"DENY",
                         b"cross-origin-opener-policy": b"same-origin", b"cross-origin-resource-policy": b"same-origin"}
                if api:
                    extra[b"cache-control"] = b"no-store"
                names = {h[0].lower() for h in headers}
                headers += [(k, v) for k, v in extra.items() if k not in names]
                message["headers"] = headers
            await send(message)
        await self.app(scope, receive, send_wrapper)


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _ok(model: Any) -> Response:
    return Response(model.model_dump_json(), media_type="application/json")


def create_app(settings: Settings, *, port: int, token: str | None = None, collector_root: Path | None = None,
               staging_home: Path | None = None, bridge_home: Path | None = None, dist: Path | None = None,
               candidate_package: Path | None = None, market_home: Path | None = None,
               instance_id: str | None = None, macro_home: Path | None = None,
               disclosure_home: Path | None = None, enrichment_home: Path | None = None,
               aer_db_path: Path | None = None, aer_holdings_path: Path | None = None) -> Starlette:
    svc = ReadService(settings)
    staging = StagingService(svc, staging_home, bridge_home, collector_root)
    market = MarketService(svc, market_home)
    candidate_package = Path(candidate_package) if candidate_package else DEFAULT_CANDIDATE_PACKAGE
    quant = QuantService(settings, staging_home, enrichment_home=enrichment_home)
    served_config = config_identity(
        settings, staging_home, bridge_home, collector_root, market_home,
        macro_home=macro_home, disclosure_home=disclosure_home, enrichment_home=enrichment_home,
        aer_db_path=aer_db_path,
    )
    server_instance = instance_id or secrets.token_hex(16)
    token = token or secrets.token_urlsafe(32)
    allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    dist = dist or DIST

    def read(fn: Callable[[Request], Any]) -> Callable[[Request], Any]:
        def endpoint(request: Request) -> Response:
            try:
                return _ok(fn(request))
            except NotFound as e:
                return _err(404, "not_found", str(e))
            except Conflict as e:
                return _err(409, "conflict", str(e))
            except SnapshotInvalid as e:
                # A snapshot that violates its own contract is a server-side fault. Returning 400 quoted the schema at the
                # caller and blamed the request for a file the server owns.
                log.error("served snapshot is invalid: %s", e)
                return _err(500, "snapshot_invalid", str(e))
            except ValueError as e:
                return _err(400, "bad_request", str(e))
            except Exception as e:  # noqa: BLE001 - one failing view must not take the application down
                log.exception("read failed: %s", request.url.path)
                return _err(500, "internal", f"This view could not be built ({type(e).__name__}). Other views still work.")
        return endpoint

    def write(model: type[A.Model], fn: Callable[[Request, Any], Any]) -> Callable[[Request], Any]:
        async def endpoint(request: Request) -> Response:
            if request.headers.get("origin") not in allowed_origins:
                return _err(403, "origin", "Write requests are accepted only from this application's own page.")
            given = request.headers.get("x-egx-session", "").encode("latin-1", "replace")   # headers arrive as latin-1
            if not secrets.compare_digest(given, token.encode("ascii")):
                return _err(403, "session", "Missing or wrong session token. Reload the page and try again.")
            if not request.headers.get("content-type", "").startswith("application/json"):
                return _err(415, "content_type", "Send JSON.")
            try:
                declared = int(request.headers.get("content-length") or 0)
            except ValueError:
                return _err(400, "bad_request", "Bad content length.")
            if declared > MAX_BODY:
                return _err(413, "too_large", "Request too large.")
            body = await request.body()
            if len(body) > MAX_BODY:
                return _err(413, "too_large", "Request too large.")
            try:
                payload = model.model_validate_json(body)
            except ValidationError as e:
                return _err(422, "invalid", "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:5]))
            try:
                return _ok(await run_in_threadpool(fn, request, payload))
            except NotFound as e:
                return _err(404, "not_found", str(e))
            except Conflict as e:
                return _err(409, "conflict", str(e))
            except (ValueError, LAY.LayoutError, SH.ShortingRefused) as e:
                return _err(400, "bad_request", str(e))
            except Exception as e:  # noqa: BLE001
                log.exception("write failed: %s", request.url.path)
                return _err(500, "internal", f"Not saved: an unexpected error ({type(e).__name__}). Check the history before "
                                             "trying again; the same submission is never recorded twice.")
        return endpoint

    def qp_int(request: Request, name: str, default: int | None) -> int | None:
        v = request.query_params.get(name)
        if v in (None, ""):
            return default
        if v == "all":
            return None
        try:
            return int(v)
        except ValueError:
            raise ValueError(f"{name} must be a whole number") from None

    def _qp_strict_int(request: Request, name: str, default: int) -> int:
        v = request.query_params.get(name)
        if v in (None, ""):
            return default
        try:
            return int(v)
        except ValueError:
            raise ValueError(f"{name} must be a whole number") from None

    # ------------------------------------------------------------------------------------------ reads
    def session(_: Request) -> A.Envelope[A.Session]:
        return A.Envelope[A.Session](meta=svc.meta("SESSION"),
                                     data=A.Session(token=token, mode=svc.mode, home_name=home_name(settings),
                                                    home_id=home_identity(settings), config_id=served_config,
                                                    instance_id=server_instance,
                                                    version=A.API_VERSION, write_actions=WRITE_ACTIONS))

    def system(request: Request) -> Any:
        rid = request.query_params.get("report")
        if not rid:
            try:
                reps = svc.reports().data.reports
            except NotFound:
                reps = []
            rid = reps[0].report_id if reps else None
        return STATUS.system(svc, rid, collector_root)

    def layout_get(request: Request) -> A.Envelope[A.Layout]:
        name = request.path_params["name"]
        rec = LAY.get(settings.home, svc.mode, name)
        return A.Envelope[A.Layout](meta=svc.meta("PREFERENCES"),
                                    data=A.Layout(name=name, layout=(rec or {}).get("layout"),
                                                  saved_at=(rec or {}).get("saved_at")))

    def export(request: Request) -> Response:
        try:
            body, ctype, name = svc.export(request.path_params["report_id"], request.path_params["fmt"])
        except NotFound as e:
            return _err(404, "not_found", str(e))
        except ValueError as e:
            return _err(400, "bad_request", str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("report export failed: %s", request.url.path)
            return _err(500, "internal", f"Report export failed ({type(e).__name__}).")
        return Response(body, media_type=ctype, headers={"content-disposition": f'attachment; filename="{name}"'})

    def _campaigns(s: Any) -> list[Any]:
        from egxlab.research import campaign as CP
        allowed = {o.value for o in svc.origins}
        return [c for c in s.query(CP.ResearchCampaign) if c.origin.value in allowed]

    def library(_: Request) -> A.Envelope[A.Library]:
        from egxlab import library as LIB
        with svc.store() as s:
            docs = LIB.catalogue(s, settings)
            camps = _campaigns(s)
        allowed = {o.value for o in svc.origins}
        return A.Envelope[A.Library](meta=svc.meta("LIBRARY"), data=A.Library(
            documents=[A.LibraryDoc(**d) for d in docs if d["origin"] in allowed],
            assistant=A.AssistantState(**LIB.assistant_state(settings).model_dump()),
            campaigns=[A.LibraryCampaign(campaign_id=c.campaign_id, title=c.title, research_end=c.policy.research_end,
                                         origin=c.origin.value) for c in camps],
            exclusion_text=LIB.EXCLUSION_TEXT, method_version=LIB.METHOD_VERSION))

    def library_ask(request: Request) -> A.Envelope[A.LibraryAnswer]:
        """Cited passages only. Restrictions are applied before searching; no model is called and nothing is stored."""
        from egxlab import library as LIB
        from egxlab.contracts import utcnow
        from egxlab.extract.common import end_of_day_cairo
        q = (request.query_params.get("q") or "").strip()
        if not q:
            raise ValueError("Type a question or some words to look for.")
        if len(q) > LIB.QUESTION_MAX:
            raise ValueError(f"Keep the question under {LIB.QUESTION_MAX} characters.")
        raw = request.query_params.get("as_of") or ""
        try:
            as_of = end_of_day_cairo(date.fromisoformat(raw)) if raw else utcnow()
        except ValueError:
            raise ValueError("as_of must be a date such as 2026-03-31") from None
        cid = request.query_params.get("campaign") or None
        with svc.store() as s:
            scope = LIB.Scope(as_of=as_of)                     # the home's own origin (DEMO or REAL)
            if cid:
                camp = next((c for c in _campaigns(s) if c.campaign_id == cid), None)
                if camp is None:
                    raise NotFound("No such research campaign in this home.")
                scope = LIB.Scope(as_of=as_of, research_end=camp.policy.research_end, origin=camp.origin)
            ans = LIB.ask(s, settings, q, scope)
        return A.Envelope[A.LibraryAnswer](meta=svc.meta("LIBRARY"),
                                           data=A.LibraryAnswer(**ans.model_dump(), campaign_id=cid))

    def question_list(_: Request) -> A.Envelope[A.SavedQuestionList]:
        return A.Envelope[A.SavedQuestionList](meta=svc.meta("RESEARCH"), data=questions.list_questions())

    def question_detail(request: Request) -> A.Envelope[A.SavedQuestionDetail]:
        tid = request.path_params["thread_id"]
        if not re.fullmatch(r"t_[0-9a-f]{16}", tid):
            raise NotFound("No such question thread in this home.")
        return A.Envelope[A.SavedQuestionDetail](meta=svc.meta("RESEARCH"), data=questions.detail(tid))

    # ------------------------------------------------------------------------------------------ writes
    def _result(ok: bool, msg: str, effect: str) -> A.Envelope[A.ActionResult]:
        return A.Envelope[A.ActionResult](meta=svc.meta("LIVE_RECORDS"), data=A.ActionResult(ok=ok, message=msg, effect=effect))

    def _dec(text: str, *, positive: bool = True) -> Decimal:
        from egxlab.ui.helpers import parse_decimal
        return parse_decimal(text, positive=positive)

    # what the owner records is labelled by the home: DEMO entries in a demo home, MANUAL (owner-entered) in a real one
    entry_origin = C.Origin.DEMO if settings.mode == "demo" else C.Origin.MANUAL
    questions = Questions(svc, quant.home, entry_origin)   # its pointers reach the same second register quant does
    hydrogen = HydrogenService(
        svc=svc,
        settings=settings,
        market=market,
        quant=quant,
        staging=staging,
        questions=questions,
        collector_root=collector_root,
        market_home=market_home,
        macro_home=macro_home,
        disclosure_home=disclosure_home,
        enrichment_home=enrichment_home,
        aer_db_path=aer_db_path,
        aer_holdings_path=aer_holdings_path,
    )

    def _date_problem(d: date, what: str) -> str | None:
        # "the future" is judged by today's date in Cairo (the market's date), not the PC's own date, which can differ
        if d > datetime.now(CAIRO).date():
            return f"the {what} is in the future"
        if d < EARLIEST:
            return f"the {what} is before {EARLIEST.year}"
        return None

    def _fill_problem(trade: date, settle: date | None, q: Decimal, px: Decimal, fees: Decimal) -> str | None:
        if q != q.to_integral_value():
            return "the quantity must be a whole number of shares"
        if q > LIMIT_SHARES:
            return f"the quantity is above {LIMIT_SHARES:,} shares"
        if px > LIMIT_PRICE:
            return f"the price is above {LIMIT_PRICE:,} EGP"
        if fees < 0 or fees > LIMIT_AMOUNT:
            return "the fees must be zero or more and plausible"
        if settle is not None and settle < trade:
            return "the settlement date is before the trade date"
        return _date_problem(trade, "trade date")

    def _in_latest_report(security_id: str):
        """A check for NEW entries only (run inside the writer, after an earlier identical submission was resolved)."""
        def check(store: Any) -> str | None:
            vis, _ = svc._visible(store)
            cards = {c["security_id"] for c in (vis[0].body["cards"] if vis else [])}
            return None if security_id in cards else "that security is not in the latest report of this home"
        return check

    def record_fill(_: Request, p: A.FillIn) -> Any:
        from egxlab.ui import actions
        try:
            q, px, fees = _dec(p.quantity), _dec(p.price), _dec(p.fees or "0", positive=False)
        except ValueError as e:
            return _result(False, f"Not recorded: {e}", "")
        problem = _fill_problem(p.trade_date, p.settlement_date, q, px, fees)
        if problem:
            return _result(False, f"Not recorded: {problem}", "")
        ok, msg = actions.submit_fill(settings.db_path, account_id=settings.account_id, side=p.side, security_id=p.security_id,
                                      trade_date=p.trade_date, quantity=q, price=px, fees=fees,
                                      settlement_date=p.settlement_date, submission_id=p.submission_id, note=p.note,
                                      origin=entry_origin, mode=settings.mode, checks=[_in_latest_report(p.security_id)])
        return _result(ok, msg, ENTRY_EFFECT if ok else "")

    def record_cash(_: Request, p: A.CashIn) -> Any:
        from egxlab.ui import actions
        try:
            amt = _dec(p.amount)
        except ValueError as e:
            return _result(False, f"Not recorded: {e}", "")
        problem = _date_problem(p.on, "date") or (f"the amount is above {LIMIT_AMOUNT:,} EGP" if amt > LIMIT_AMOUNT else None)
        if problem:
            return _result(False, f"Not recorded: {problem}", "")
        ok, msg = actions.submit_cash(settings.db_path, account_id=settings.account_id, kind=p.kind, on=p.on, amount=amt,
                                      submission_id=p.submission_id, security_id=p.security_id or None, note=p.note,
                                      origin=entry_origin, mode=settings.mode,
                                      checks=[_in_latest_report(p.security_id)] if p.security_id else [])
        return _result(ok, msg, ENTRY_EFFECT if ok else "")

    def record_correction(_: Request, p: A.CorrectionIn) -> Any:
        from egxlab.ops.entry import Replacement
        from egxlab.ui import actions
        repl = None
        if p.replacement is not None:
            r = p.replacement
            try:
                q, px, fees = _dec(r.quantity), _dec(r.price), _dec(r.fees or "0", positive=False)
            except ValueError as e:
                return _result(False, f"Not recorded: the replacement entry: {e}", "")
            problem = _fill_problem(r.trade_date, r.settlement_date, q, px, fees)
            if problem:
                return _result(False, f"Not recorded: the replacement entry: {problem}", "")
            repl = Replacement(side=r.side, security_id=r.security_id, trade_date=r.trade_date, quantity=q, price=px,
                               fees=fees, settlement_date=r.settlement_date, note=r.note)
        ok, msg = actions.submit_correction(settings.db_path, account_id=settings.account_id,
                                            corrects_event_id=p.corrects_event_id, on=p.on, reason=p.reason,
                                            submission_id=p.submission_id, origin=entry_origin, mode=settings.mode,
                                            replacement=repl, checks=[_in_latest_report(repl.security_id)] if repl else [])
        effect = ("The corrected entry stays visible and is marked; " + ("its replacement was recorded with it. " if repl else
                  "record the right entry separately. ") + ENTRY_EFFECT)
        return _result(ok, msg, effect if ok else "")

    def approve(_: Request, p: A.ApprovalIn) -> Any:
        from egxlab.ui import actions
        if not p.confirm:
            return _result(False, "Refused: confirm that you have read the checks and approve this strategy yourself.", "")

        def eligibility() -> str | None:          # re-checked on the server, only for a new approval
            pk = next((x for x in STATUS.research(svc).data.packets if x.packet_id == p.packet_id), None)
            if pk is None:
                return "unknown strategy packet."
            return None if pk.approvable else pk.approvable_reason
        ok, msg = actions.submit_approval(settings.db_path, packet_id=p.packet_id, approved_by=p.approved_by,
                                          statement=p.statement, confirmed=True, eligibility=eligibility)
        return _result(ok, msg, ("Approved. The daily report uses a strategy only when the daily lane can run it exactly "
                                 "as it was evaluated; otherwise the report names it as refused, with the reasons. Issued "
                                 "reports do not change. No order was placed.") if ok else "")

    def save_question(_: Request, p: A.SavedQuestionIn) -> Any:
        ok, msg = questions.record(p)
        return A.Envelope[A.ActionResult](meta=svc.meta("RESEARCH"),
                                          data=A.ActionResult(ok=ok, message=msg, effect=SAVED_EFFECT if ok else ""))

    def save_fee_profile(_: Request, p: A.FeeProfileIn) -> Any:
        from egxlab.contracts import utcnow
        from egxlab.ui import actions

        ok, msg = actions.submit_fee_profile(settings.db_path, p.model_dump(mode="json"), saved_at=utcnow())
        return A.Envelope[A.ActionResult](meta=svc.meta("SYSTEM"),
                                          data=A.ActionResult(ok=ok, message=msg, effect=FEE_PROFILE_EFFECT if ok else ""))

    def save_execution_profile(_: Request, p: A.ExecutionProfileIn) -> Any:
        from egxlab.contracts import utcnow
        from egxlab.ui import actions

        ok, msg = actions.submit_execution_profile(settings.db_path, p.model_dump(mode="json"), saved_at=utcnow())
        return A.Envelope[A.ActionResult](meta=svc.meta("SYSTEM"),
                                          data=A.ActionResult(ok=ok, message=msg, effect=EXECUTION_PROFILE_EFFECT if ok else ""))

    def save_shorting_profile(_: Request, p: A.ShortingProfileIn) -> Any:
        from egxlab.contracts import utcnow
        from egxlab.ui import actions

        ok, msg = actions.submit_shorting_profile(settings.db_path, p.model_dump(mode="json"), saved_at=utcnow())
        return A.Envelope[A.ActionResult](meta=svc.meta("SYSTEM"),
                                          data=A.ActionResult(ok=ok, message=msg, effect=SHORTING_PROFILE_EFFECT if ok else ""))

    def compare_shorting(_: Request, p: A.ShortCompareIn) -> Any:
        return svc.compare_shorting(p)

    def verify_numeric_fact(_: Request, p: A.NumericFactVerifyIn) -> Any:
        from egxlab.ui import actions

        ok, msg = actions.submit_numeric_fact_verification(
            settings.db_path,
            fact_id=p.fact_id,
            checker_id=p.checker_id,
            verified_value=p.verified_value,
            verified_currency=p.verified_currency,
            verified_unit_multiplier=p.verified_unit_multiplier,
            verified_sign=p.verified_sign,
            verified_period_end=p.verified_period_end,
            verified_reporting_basis=p.verified_reporting_basis,
            confirmed=p.confirmed,
            allowed_origins=svc.origins,
        )
        effect = ("CONFIRMED: source-verified disclosure figure recorded in immutable Store; "
                  "exportable up to its observed_ts without mutating prior revisions." if ok else "")
        return A.Envelope[A.ActionResult](meta=svc.meta("RESEARCH"),
                                          data=A.ActionResult(ok=ok, message=msg, effect=effect))

    def save_layout(request: Request, p: A.LayoutIn) -> Any:
        name = request.path_params["name"]
        rec = LAY.put(settings.home, svc.mode, name, p.layout)
        return A.Envelope[A.Layout](meta=svc.meta("PREFERENCES"), data=A.Layout(name=name, layout=p.layout,
                                                                               saved_at=rec["saved_at"]))

    # ---------------------------------------------------------------------- research workbench (DR-010, DEMO only)
    def ml_overview(_: Request) -> A.Envelope[A.MLWorkbench]:
        from egxlab.research.ml import models as M
        from egxlab.research.ml import tuning as TU
        from egxlab.research.ml import workbench as W
        with svc.store() as s:
            data = {**W.overview(s, svc.mode, home=settings.home), "tunings": TU.tunings(s)}
        kinds = {mid: {k: v.get("type") for k, v in spec["params"].model_json_schema().get("properties", {}).items()}
                 for mid, spec in M.CATALOGUE.items()}           # "integer" | "number" | "string": the GUI's decimal entry
        data["catalogue"] = [{**c, "params": [{**p, "type": kinds[c["model_id"]].get(p["name"])} for p in c["params"]]}
                             for c in data["catalogue"]]
        return A.Envelope[A.MLWorkbench](meta=svc.meta("RESEARCH"), data=A.MLWorkbench(**data))

    def ml_run_detail(request: Request) -> A.Envelope[A.MLRunDetail]:
        from egxlab.research.ml import workbench as W
        rid = request.path_params["run_id"]
        if not re.fullmatch(r"mlr_[0-9a-f]{20}", rid):
            raise NotFound("No such workbench run in this home.")
        with svc.store() as s:
            data = W.run_detail(s, rid, home=settings.home, mode=svc.mode)
        if data is None:
            raise NotFound("No such workbench run in this home.")
        return A.Envelope[A.MLRunDetail](meta=svc.meta("RESEARCH"), data=A.MLRunDetail(**data))

    def ml_tuning_detail(request: Request) -> A.Envelope[A.MLTuningDetail]:
        from egxlab.research.ml import tuning as TU
        tid = request.path_params["tuning_id"]
        if not re.fullmatch(r"mlt_[0-9a-f]{20}", tid):
            raise NotFound("No such workbench tuning in this home.")
        with svc.store() as s:
            data = TU.tuning_detail(s, tid)
        if data is None:
            raise NotFound("No such workbench tuning in this home.")
        return A.Envelope[A.MLTuningDetail](meta=svc.meta("RESEARCH"), data=A.MLTuningDetail(**data))

    def _ml(go: Callable[[Any], tuple[bool, str]], got: dict[str, Any]) -> A.Envelope[A.MLActionResult]:
        from egxlab.research.ml import workbench as W
        from egxlab.ui.actions import _with_writer
        if settings.mode != "demo":                     # refused before the writer lock is taken
            ok, msg = False, f"Refused: {W.PILOT_ONLY}"
        else:
            ok, msg = _with_writer(settings.db_path, go)
        return A.Envelope[A.MLActionResult](meta=svc.meta("RESEARCH"), data=A.MLActionResult(
            ok=ok, message=msg, effect=ML_EFFECT if ok else "", **got))

    def ml_build_dataset(_: Request, p: A.MLDatasetIn) -> Any:
        from egxlab.research.ml import workbench as W
        got: dict[str, Any] = {}

        def go(s: Any) -> tuple[bool, str]:
            ds, new = W.build_dataset(s, settings.home, settings.mode, horizon=p.horizon,
                                      holdout_fraction=p.holdout_fraction, data_end=p.data_end)
            got["dataset_id"] = ds.dataset_id
            what = (f"{ds.counts['labelled']} labelled rows of {ds.counts['securities']} DEMO securities, "
                    f"{ds.first_session} to {ds.data_end}, holdout from {ds.holdout_start}")
            return True, (f"Built dataset {ds.dataset_id}: {what}." if new else
                          f"Already built (same data and settings): {ds.dataset_id}. Nothing was duplicated.")
        return _ml(go, got)

    def ml_run(_: Request, p: A.MLRunIn) -> Any:
        from egxlab.research.ml import workbench as W
        got: dict[str, Any] = {}

        def go(s: Any) -> tuple[bool, str]:
            spec, res, new = W.run(s, settings.home, settings.mode, dataset_id=p.dataset_id, model_id=p.model_id,
                                   params=dict(p.params), n_folds=p.n_folds, min_train_rows=p.min_train_rows,
                                   examine_holdout=p.examine_holdout)
            got.update(run_id=spec.run_id, status=res.status)
            if not new:
                return True, f"Already completed (same inputs, settings and implementation): {spec.run_id}. Not recomputed."
            said = list(res.warnings)                   # holdout runs: the look counted, earlier or overlapping looks, exposure
            if spec.holdout is None:                    # a research run: which holdouts it scored sessions of
                ds = s.get(W.MLDataset, p.dataset_id)
                exposed = W.exposed_holdouts(s, ds, settings.home, settings.mode, {spec.run_id}) if ds else []
                if exposed:
                    said.append(W.exposure_note(exposed, "this run's research folds"))
            tail = (" " + " ".join(said)) if said else ""
            if res.status == "FAILED":
                return False, f"Run {spec.run_id} failed and was recorded as FAILED: {res.error}{tail}"
            return True, f"Run {spec.run_id} completed ({res.summary.get('folds_evaluated', 0)} folds evaluated).{tail}"
        return _ml(go, got)

    def ml_tune(_: Request, p: A.MLTuneIn) -> Any:
        from egxlab.research.ml import tuning as TU
        got: dict[str, Any] = {}

        def go(s: Any) -> tuple[bool, str]:
            spec, res, new = TU.tune(s, settings.home, settings.mode, dataset_id=p.dataset_id, model_id=p.model_id,
                                     grid=p.grid, n_folds=p.n_folds, min_train_rows=p.min_train_rows,
                                     objective=p.objective)
            got.update(tuning_id=spec.tuning_id, status=res.status)
            if not new:
                return True, f"Already completed (same grid, settings and implementation): {spec.tuning_id}. Not recomputed."
            pick = (f"candidate {res.selected['candidate_index']} selected" if res.selected else "nothing selected")
            warned = [n for n in res.notes if n.startswith(("WARNING", "RESEARCH EXPOSURE", "SELECTION BIAS"))]   # in plain words
            tail = (" " + " ".join(warned)) if warned else ""
            return res.status == "COMPLETED", (f"Tuning {spec.tuning_id} {res.status.lower()}: {res.n_trials} trials, "
                                               f"{pick}. The holdout was not examined.{tail}")
        return _ml(go, got)

    # ------------------------------------------------------------- quant workbench (DR-011, separate register)
    def quant_compare(request: Request) -> Any:
        return A.Envelope[A.QuantCompare](meta=svc.meta("RESEARCH"), data=quant.compare(
            [x for x in (request.query_params.get("ids") or "").split(",") if x]))

    def quant_export(request: Request) -> Response:
        try:
            body, ctype, name = quant.export(request.path_params["experiment_id"], request.path_params["artifact"])
        except NotFound as e:
            return _err(404, "not_found", str(e))
        except Conflict as e:
            return _err(409, "conflict", str(e))
        except ValueError as e:
            return _err(400, "bad_request", str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("quant export failed: %s", request.url.path)
            return _err(500, "internal", f"Experiment export failed ({type(e).__name__}).")
        return Response(body, media_type=ctype, headers={"content-disposition": f'attachment; filename="{name}"'})

    def lake(fn: Callable[[Request], Any]) -> Callable[[Request], Any]:
        """Lakehouse reads (T-149 B18): 503 without a lakehouse home, 404 for a view outside the allow-list."""
        def endpoint(request: Request) -> Response:
            try:
                return fn(request)
            except LAKE.Unavailable as e:
                return _err(503, "lakehouse_unavailable", str(e))
            except NotFound as e:
                return _err(404, "not_found", str(e))
            except ValueError as e:
                return _err(400, "bad_request", str(e))
            except Exception as e:  # noqa: BLE001 - one failing view must not take the application down
                log.exception("lakehouse read failed: %s", request.url.path)
                return _err(500, "internal", f"This view could not be built ({type(e).__name__}). Other views still work.")
        return endpoint

    def lake_table(request: Request) -> Response:
        t, snap = LAKE.table(
            request.path_params["name"], dict(request.query_params), viewer=True,
            mode=settings.mode, home_dir=settings.home,
        )
        return Response(LAKE.arrow_bytes(t), media_type=LAKE.ARROW, headers={"x-research-label": LAKE.LABEL, "x-lakehouse-snapshot": snap})

    def lake_export(request: Request) -> Response:
        name, fmt = request.path_params["name"], request.query_params.get("format", "csv")
        t, snap = LAKE.table(
            name, dict(request.query_params), viewer=False,
            mode=settings.mode, home_dir=settings.home,
        )
        return Response(LAKE.export_bytes(t, fmt), media_type=LAKE.FORMATS[fmt], headers={
            "content-disposition": f'attachment; filename="{name}.{fmt}"', "x-research-label": LAKE.LABEL, "x-lakehouse-snapshot": snap})

    def lake_alpha(request: Request) -> Response:
        sort = request.query_params.get("sort") or "mf_hrp"
        top_n = _qp_strict_int(request, "top_n", 30)

        def _fopt(name: str, default: float | None = None) -> float | None:
            raw = request.query_params.get(name)
            if raw in (None, ""):
                return default
            try:
                v = float(raw)
            except ValueError:
                raise ValueError(f"{name} must be a number") from None
            if not math.isfinite(v):
                raise ValueError(f"{name} must be a finite number")
            return v

        def _bopt(name: str, default: bool) -> bool:
            raw = request.query_params.get(name)
            if raw in (None, ""):
                return default
            return raw.lower() not in ("0", "false", "no")

        min_adv = _fopt("min_adv_egp", 500_000.0) or 0.0
        capital = _fopt("capital_egp", 100_000.0) or 0.0
        max_sector = _fopt("max_sector_pct", 30.0) or 30.0
        max_pe = _fopt("max_pe")
        min_roe = _fopt("min_roe")
        excl_ins = _bopt("exclude_insider_sell", True)
        excl_thin = _bopt("exclude_thin_adv", True)
        mode = request.query_params.get("mode") or "target"
        min_trade = _fopt("min_trade_egp", 1000.0)
        shariah_only = _bopt("shariah_only", False)
        fee_profile_id = (request.query_params.get("fee_profile_id") or "").strip() or None
        max_adv_pct = _fopt("max_adv_participation_pct")
        max_price_age = _qp_strict_int(request, "max_price_age_sessions", 5) if "max_price_age_sessions" in request.query_params else 5
        cash_buffer_pct = _fopt("cash_buffer_pct", 0.0) or 0.0
        as_of_raw = (request.query_params.get("as_of_date") or "").strip()
        as_of_d = date.fromisoformat(as_of_raw) if as_of_raw else None
        kt_raw = (request.query_params.get("knowledge_ts") or "").strip()
        kt_dt = LAKE._parse_kt_iso(kt_raw) if kt_raw else None
        if kt_raw and kt_dt is None:
            raise ValueError("knowledge_ts must be ISO-8601 timestamp")

        sp = LAKE.load_scanner_portfolio(aer_holdings_path, mode=settings.mode, home_dir=settings.home)
        if fee_profile_id is None and sp.fee_profile_id:
            fee_profile_id = sp.fee_profile_id
        if "exclude_tickers" in request.query_params:
            excl_tickers = [x.strip().upper() for x in (request.query_params.get("exclude_tickers") or "").split(",") if x.strip()]
        else:
            excl_tickers = sp.excluded_tickers

        bk = LAKE.read_ledger_book(svc)
        if bk["has_ledger_events"]:
            eff_pos = bk["positions"]
            eff_cash = float(bk["cash_settled"])
            led_src = "ledger"
            eff_costs = bk["avg_costs"]
            eff_rz = float(bk["realized_pnl_egp"])
            eff_fees = float(bk["fees_paid_egp"])
        elif bk["positions"]:
            eff_pos, eff_cash, led_src = bk["positions"], float(bk["cash_settled"]), "ledger"
            eff_costs, eff_rz, eff_fees = None, 0.0, 0.0
        else:
            eff_pos, eff_cash = sp.positions, sp.cash_egp
            led_src = "scanner_portfolio" if sp.positions else "ledger"
            eff_costs, eff_rz, eff_fees = sp.avg_costs, sp.realized_pnl_egp, sp.total_fees_egp

        data = LAKE.alpha_scanner(
            sort=sort, top_n=top_n, min_adv_egp=min_adv, capital_egp=capital,
            exclude_insider_sell=excl_ins, exclude_thin_adv=excl_thin,
            max_sector_pct=max_sector, max_pe=max_pe, min_roe=min_roe,
            mode=mode, min_trade_egp=1000.0 if min_trade is None else min_trade,
            shariah_only=shariah_only, ledger_positions=eff_pos,
            ledger_cash_egp=eff_cash, ledger_source=led_src,
            exclude_tickers=excl_tickers,
            avg_costs=eff_costs,
            realized_pnl_egp=eff_rz,
            fees_paid_egp=eff_fees,
            alert_drawdown_52w_pct=sp.alert_drawdown_52w_pct,
            alert_stop_loss_pct=sp.alert_stop_loss_pct,
            as_of_date=as_of_d,
            knowledge_ts=kt_dt,
            fee_profile_id=fee_profile_id,
            max_adv_participation_pct=max_adv_pct,
            max_price_age_sessions=max_price_age,
            cash_buffer_pct=cash_buffer_pct,
            aer_db_path=aer_db_path,
            enrichment_home=enrichment_home,
            mode_env=settings.mode,
            home_dir=settings.home,
            holdings_path=aer_holdings_path,
        )
        if request.query_params.get("format") == "csv":
            return Response(LAKE.alpha_csv(data), media_type="text/csv", headers={
                "content-disposition": 'attachment; filename="alpha_hrp_scanner.csv"',
                "x-research-label": LAKE.LABEL, "x-lakehouse-snapshot": data.snapshot_id})
        return _ok(A.Envelope[A.LakehouseAlphaScanner](meta=svc.meta("RESEARCH", notes=[LAKE.LABEL]), data=data))

    def lake_alpha_backtest(request: Request) -> Response:
        sort = request.query_params.get("sort") or "mf_hrp"
        top_n = _qp_strict_int(request, "top_n", 30)
        hedge_mode = request.query_params.get("hedge_mode") or "sma10_50_50"

        def _fbt(name: str, default: float) -> float:
            raw = request.query_params.get(name)
            if raw in (None, ""):
                return default
            try:
                v = float(raw)
            except ValueError:
                raise ValueError(f"{name} must be a number") from None
            if not math.isfinite(v):
                raise ValueError(f"{name} must be a finite number")
            return v

        max_sector = _fbt("max_sector_pct", 30.0)
        min_adv = _fbt("min_adv_egp", 500_000.0)
        rt_bps = _fbt("rt_cost_bps", 100.0)
        shariah_only = (request.query_params.get("shariah_only") or "").lower() not in ("", "0", "false", "no")
        fee_profile_id = (request.query_params.get("fee_profile_id") or "").strip() or None
        slippage_bps = _fbt("slippage_bps", 0.0)
        max_adv_pct = _fbt("max_adv_participation_pct", 10.0)
        capital_egp = _fbt("capital_egp", 1_000_000.0)
        settlement_sessions = _qp_strict_int(request, "settlement_sessions", 2) if "settlement_sessions" in request.query_params else 2
        fill_basis = request.query_params.get("fill_basis") or "next_close"
        sd_raw = (request.query_params.get("start_date") or "").strip()
        ed_raw = (request.query_params.get("end_date") or "").strip()
        start_d = date.fromisoformat(sd_raw) if sd_raw else None
        end_d = date.fromisoformat(ed_raw) if ed_raw else None
        kt_raw = (request.query_params.get("knowledge_ts") or "").strip()
        kt_dt = LAKE._parse_kt_iso(kt_raw) if kt_raw else None
        if kt_raw and kt_dt is None:
            raise ValueError("knowledge_ts must be ISO-8601 timestamp")
        sp = LAKE.load_scanner_portfolio(aer_holdings_path, mode=settings.mode, home_dir=settings.home)
        if "exclude_tickers" in request.query_params:
            excl = [x.strip().upper() for x in (request.query_params.get("exclude_tickers") or "").split(",") if x.strip()]
        else:
            excl = sp.excluded_tickers
        data = LAKE.alpha_backtest(
            sort=sort, top_n=top_n, min_adv_egp=min_adv, max_sector_pct=max_sector,
            shariah_only=shariah_only, hedge_mode=hedge_mode, rt_cost_bps=rt_bps,
            fee_profile_id=fee_profile_id, slippage_bps=slippage_bps,
            max_adv_participation_pct=max_adv_pct, capital_egp=capital_egp,
            settlement_sessions=settlement_sessions, fill_basis=fill_basis,
            start_date=start_d, end_date=end_d, knowledge_ts=kt_dt,
            exclude_tickers=excl, enrichment_home=enrichment_home,
            mode_env=settings.mode, home_dir=settings.home,
        )
        if request.query_params.get("format") == "csv":
            return Response(LAKE.alpha_backtest_csv(data), media_type="text/csv", headers={
                "content-disposition": f'attachment; filename="alpha_backtest_{data.sort}_{data.hedge_mode}.csv"',
                "x-research-label": LAKE.LABEL, "x-lakehouse-snapshot": data.snapshot_id})
        return _ok(A.Envelope[A.LakehouseAlphaBacktest](meta=svc.meta("RESEARCH", notes=[LAKE.LABEL]), data=data))

    def lake_daily_brief(request: Request) -> Response:
        bk = LAKE.read_ledger_book(svc)
        sp = LAKE.load_scanner_portfolio(aer_holdings_path, mode=settings.mode, home_dir=settings.home)
        use_audited = bk["has_ledger_events"] or bool(bk["positions"])
        data = LAKE.generate_daily_brief(
            ledger_positions=bk["positions"] if use_audited else sp.positions,
            ledger_cash_egp=float(bk["cash_settled"]) if use_audited else sp.cash_egp,
            ledger_source="ledger" if use_audited else ("scanner_portfolio" if sp.positions else "ledger"),
            avg_costs=bk["avg_costs"] if bk["has_ledger_events"] else (None if bk["positions"] else sp.avg_costs),
            realized_pnl_egp=float(bk["realized_pnl_egp"]) if bk["has_ledger_events"] else (0.0 if bk["positions"] else sp.realized_pnl_egp),
            fees_paid_egp=float(bk["fees_paid_egp"]) if bk["has_ledger_events"] else (0.0 if bk["positions"] else sp.total_fees_egp),
            enrichment_home=enrichment_home,
            aer_db_path=aer_db_path,
            holdings_path=aer_holdings_path,
            mode_env=settings.mode,
            home_dir=settings.home,
            persist=True,
        )
        if request.query_params.get("format") == "md":
            return Response(data.markdown.encode("utf-8"), media_type="text/markdown; charset=utf-8", headers={
                "content-disposition": f'attachment; filename="daily_action_brief_{data.as_of_date}.md"',
                "x-research-label": LAKE.LABEL, "x-lakehouse-snapshot": data.snapshot_id})
        return _ok(A.Envelope[A.DailyActionBrief](meta=svc.meta("RESEARCH", notes=[LAKE.LABEL]), data=data))

    def lake_tracker_performance(request: Request) -> Response:
        data = LAKE.tracker_performance(
            holdings_path=aer_holdings_path, mode_env=settings.mode, home_dir=settings.home,
        )
        if request.query_params.get("format") == "csv":
            return Response(LAKE.tracker_trades_csv(data), media_type="text/csv", headers={
                "content-disposition": 'attachment; filename="tracker_trades.csv"',
                "x-research-label": LAKE.LABEL})
        return _ok(A.Envelope[A.TrackerPerformanceOut](meta=svc.meta("RESEARCH", notes=[LAKE.LABEL]), data=data))

    def quant_run(_: Request, p: A.QuantRunIn) -> Any:
        return A.Envelope[A.QuantRunResult](meta=svc.meta("RESEARCH"), data=quant.run(p))

    def quant_preset_save(_: Request, p: A.QuantPresetIn) -> Any:
        return A.Envelope[A.QuantPresetSaved](meta=svc.meta("RESEARCH"), data=quant.save_preset(p))

    def quant_study_run(_: Request, p: A.QuantStudyIn) -> Any:
        return A.Envelope[A.QuantStudyRun](meta=svc.meta("RESEARCH"), data=quant.run_study(p))

    def quant_study(request: Request) -> Any:
        return A.Envelope[A.QuantStudyDetail](meta=svc.meta("RESEARCH"),
                                              data=quant.study(request.path_params["study_id"]))

    # --------------------------------------------------------------- price-candidate histories (research only)
    def candidate_action(_: Request, p: A.CandidateActionIn) -> Any:
        """The owner's CLI steps (import, application raw check, reconciliation) on the SEPARATE review home, under its
        writer lock. Refused before any lock when the application is in demo mode, has no review home, the review home is
        the configured home, or (verify-raw) no collector is configured."""
        from egxlab.staging import candidate_integration as CI
        from egxlab.staging import collector_bridge as CB
        from egxlab.staging import price_candidate as PC
        from egxlab.ui.actions import _with_writer

        def result(ok: bool, msg: str, summary: dict[str, Any] | None = None) -> A.Envelope[A.CandidateActionResult]:
            return A.Envelope[A.CandidateActionResult](
                meta=svc.meta("STAGING_DESCRIPTIVE"),
                data=A.CandidateActionResult(ok=ok, message=msg, effect=CANDIDATE_EFFECT if ok else "", summary=summary))
        if settings.mode != "real":
            return result(False, "Refused: candidate histories are real research-only data, so they are not offered in demo mode.")
        if staging_home is None:
            return result(False, "Refused: no review home is configured (start the app with --staging-home).")
        if Path(staging_home).resolve() == Path(settings.home).resolve():
            return result(False, "Refused: the review home must be a separate folder, not the configured home.")
        if p.action == "verify-raw" and collector_root is None:
            return result(False, "Refused: verify-raw needs a collector (start the app with --collector-root).")
        db = load_settings(None, mode="real", home=Path(staging_home)).db_path

        def go(s: Any) -> tuple[bool, str]:
            try:
                if p.action == "import":
                    out = PC.import_candidates(s, candidate_package)
                    msg = f"Imported: {out['staged_new']} new, {out['unchanged']} unchanged" + (
                        " (idempotent)" if not out["staged_new"] else "")
                elif p.action == "verify-raw":
                    out = CI.verify_raw_evidence(s, collector_root)
                    other = {}
                    for r in out["results"]:
                        if r["status"] != "VERIFIED":
                            other[r["status"]] = other.get(r["status"], 0) + 1
                    msg = f"Raw check: {out['checked']} checked, {out['verified']} VERIFIED" + "".join(
                        f", {n} {k}" for k, n in sorted(other.items()))
                else:
                    out = CI.reconcile_sources(s)
                    msg = (f"Reconciliation: {out['pairs']} pairs compared, {out['new_records']} new records"
                           + "".join(f", {n} {k}" for k, n in sorted(out["by_status"].items())))
            except PC.CandidateRefused as e:
                return False, f"Refused (nothing written): {e.code}: {e.detail}"
            except (PermissionError, FileNotFoundError, CB.CollectorSchemaError, CB.BridgeEnvironmentError) as e:
                return False, f"Refused (nothing written): {e}"
            got["summary"] = json.loads(json.dumps(out, default=str))
            return True, msg
        got: dict[str, Any] = {}
        ok, msg = _with_writer(db, go)
        return result(ok, msg, got.get("summary") if ok else None)

    # ------------------------------------------------------------------------------------------ interface files
    def spa(request: Request) -> Response:
        index = dist / "index.html"
        if not index.exists():
            return Response("<!doctype html><title>EGX Quant Lab</title><p>The interface has not been built. Run "
                            "<code>npm ci</code> and <code>npm run build</code> in the <code>web</code> folder.</p>",
                            media_type="text/html", status_code=503)
        return FileResponse(index, headers={"cache-control": "no-cache"})

    R = Route
    routes = [
        R("/api/v1/session", read(session)),
        R("/api/v1/reports", read(lambda r: svc.reports())),
        R("/api/v1/reports/{report_id}/overview", read(lambda r: svc.overview(r.path_params["report_id"]))),
        R("/api/v1/reports/{report_id}/securities", read(lambda r: svc.securities(r.path_params["report_id"]))),
        R("/api/v1/reports/{report_id}/securities/{security_id}",
          read(lambda r: svc.security(r.path_params["report_id"], r.path_params["security_id"]))),
        R("/api/v1/reports/{report_id}/securities/{security_id}/prices",
          read(lambda r: svc.prices(r.path_params["report_id"], r.path_params["security_id"], qp_int(r, "n", 250) or 2000))),
        R("/api/v1/reports/{report_id}/portfolio", read(lambda r: svc.portfolio(r.path_params["report_id"]))),
        R("/api/v1/reports/{report_id}/export.{fmt}", export),
        R("/api/v1/portfolio/history", read(lambda r: svc.equity_history())),
        R("/api/v1/ledger", read(lambda r: svc.ledger())),
        R("/api/v1/risk-profiles", read(lambda r: svc.risk_profiles(r.query_params.get("report")))),
        R("/api/v1/engine-settings/fee-profiles", read(lambda r: svc.fee_profiles())),
        R("/api/v1/engine-settings/execution-profiles", read(lambda r: svc.execution_profiles())),
        R("/api/v1/engine-settings/shorting-profiles", read(lambda r: svc.shorting_profiles())),
        R("/api/v1/engine-settings/run-pins", read(lambda r: svc.run_pins())),
        R("/api/v1/engine-settings/fee-estimate", read(lambda r: svc.fee_estimate(
            broker=r.query_params.get("broker"), plan=r.query_params.get("plan"),
            trade_date=r.query_params.get("trade_date"), side=r.query_params.get("side"),
            fills=r.query_params.get("fills"), source=r.query_params.get("source")))),
        R("/api/v1/research", read(lambda r: STATUS.research(svc))),
        R("/api/v1/research/paper-readiness", read(lambda r: svc.paper_readiness())),
        R("/api/v1/research/scorecards", read(lambda r: svc.scorecards(
            as_of=r.query_params.get("as_of"), scorecard_id=r.query_params.get("scorecard_id")))),
        R("/api/v1/research/numeric-facts", read(lambda r: svc.numeric_facts(
            as_of=r.query_params.get("as_of"), security_id=r.query_params.get("security_id")))),
        R("/api/v1/research/macro", read(lambda r: EV.macro_overview(svc, macro_home))),
        R("/api/v1/research/disclosures", read(lambda r: EV.disclosures_overview(
            svc, disclosure_home, tag=r.query_params.get("tag"), limit=_qp_strict_int(r, "limit", 50)))),
        R("/api/v1/research/reconciliation", read(lambda r: EV.reconciliation_overview(svc, enrichment_home))),
        R("/api/v1/research/corporate-actions", read(lambda r: EV.corporate_actions_overview(
            svc,
            enrichment_home,
            ticker=r.query_params.get("ticker"),
            source=r.query_params.get("source"),
            section=r.query_params.get("section"),
            limit=_qp_strict_int(r, "limit", 50),
        ))),
        R("/api/v1/research/fundamentals", read(lambda r: EV.fundamentals_overview(
            svc,
            enrichment_home,
            q=r.query_params.get("q"),
            limit=_qp_strict_int(r, "limit", 50),
        ))),
        R("/api/v1/research/admission-readiness", read(lambda r: EV.admission_readiness_overview(
            svc,
            enrichment_home,
            status=r.query_params.get("status"),
            limit=_qp_strict_int(r, "limit", 250),
        ))),
        R("/api/v1/health", lambda _r: JSONResponse({
            "status": "ok",
            "mode": svc.mode,
            "version": A.API_VERSION,
            "home_id": home_identity(settings),
            "config_id": served_config,
        })),
        R("/api/v1/research/aer", read(lambda r: AER.aer_overview(
            svc,
            aer_db_path=aer_db_path,
            holdings_path=aer_holdings_path,
        ))),
        R("/api/v1/aer/overview", read(lambda r: AER.aer_overview(
            svc,
            aer_db_path=aer_db_path,
            holdings_path=aer_holdings_path,
        ))),
        R("/api/v1/actions/aer-sync", write(AER.AerSyncIn, lambda _r, p: AER.run_aer_sync(
            svc, p, aer_db_path=aer_db_path,
        )), methods=["POST"]),
        R("/api/v1/aer/sync", write(AER.AerSyncIn, lambda _r, p: AER.run_aer_sync(
            svc, p, aer_db_path=aer_db_path,
        )), methods=["POST"]),
        R("/api/v1/research/scanner-portfolio", read(lambda _r: A.Envelope[A.ScannerPortfolioOut](
            meta=svc.meta("RESEARCH"), data=LAKE.load_scanner_portfolio(aer_holdings_path, mode=settings.mode, home_dir=settings.home),
        ))),
        R("/api/v1/actions/scanner-portfolio", write(A.ScannerPortfolioIn, lambda _r, p: A.Envelope[A.ScannerPortfolioOut](
            meta=svc.meta("RESEARCH"), data=LAKE.save_scanner_portfolio(p, aer_holdings_path, mode=settings.mode, home_dir=settings.home),
        )), methods=["POST"]),
        R("/api/v1/questions", read(question_list)),
        R("/api/v1/questions/{thread_id}", read(question_detail)),
        R("/api/v1/system", read(system)),
        R("/api/v1/system/freshness", read(lambda r: STATUS.freshness(svc, qp_int(r, "window", 60)))),
        R("/api/v1/staging/summary", read(lambda r: staging.summary())),
        R("/api/v1/staging/series", read(lambda r: staging.series_list())),
        R("/api/v1/staging/series/{series_id}", read(lambda r: staging.series(r.path_params["series_id"]))),
        R("/api/v1/staging/bridge", read(lambda r: staging.bridge())),
        R("/api/v1/staging/candidates", read(lambda r: staging.candidates())),
        R("/api/v1/staging/candidates/{series_id}", read(lambda r: staging.candidate(r.path_params["series_id"]))),
        R("/api/v1/market/status", read(lambda r: market.status())),
        R("/api/v1/market/pulse", read(lambda r: market.pulse())),
        R("/api/v1/market/securities", read(lambda r: market.securities(r.query_params.get("q"),
                                                                        qp_int(r, "limit", 200) or 200,
                                                                        qp_int(r, "offset", 0) or 0))),
        R("/api/v1/market/securities/{isin}", read(lambda r: market.security(r.path_params["isin"]))),
        R("/api/v1/market/securities/{isin}/history",
          read(lambda r: market.history(r.path_params["isin"], qp_int(r, "n", 0) or None))),
        R("/api/v1/collection/catch-up", read(lambda r: A.Envelope[A.CollectionCatchUp](
            meta=svc.meta("MARKET_DATA", notes=CATCH_UP_NOTES),
            data=collection_catch_up(collector_root if svc.mode == "real" else None)))),
        R("/api/v1/library", read(library)),
        R("/api/v1/library/ask", read(library_ask)),
        R("/api/v1/layouts/{name}", read(layout_get), methods=["GET"]),
        R("/api/v1/layouts/{name}", write(A.LayoutIn, save_layout), methods=["PUT"]),
        R("/api/v1/actions/record-fill", write(A.FillIn, record_fill), methods=["POST"]),
        R("/api/v1/actions/record-cash", write(A.CashIn, record_cash), methods=["POST"]),
        R("/api/v1/actions/record-correction", write(A.CorrectionIn, record_correction), methods=["POST"]),
        R("/api/v1/actions/approve-strategy", write(A.ApprovalIn, approve), methods=["POST"]),
        R("/api/v1/actions/save-question", write(A.SavedQuestionIn, save_question), methods=["POST"]),
        R("/api/v1/actions/fee-profile-save", write(A.FeeProfileIn, save_fee_profile), methods=["POST"]),
        R("/api/v1/actions/execution-profile-save", write(A.ExecutionProfileIn, save_execution_profile), methods=["POST"]),
        R("/api/v1/actions/shorting-profile-save", write(A.ShortingProfileIn, save_shorting_profile), methods=["POST"]),
        R("/api/v1/research/short-compare", write(A.ShortCompareIn, compare_shorting), methods=["POST"]),
        R("/api/v1/actions/numeric-fact-verify", write(A.NumericFactVerifyIn, verify_numeric_fact), methods=["POST"]),
        R("/api/v1/ml", read(ml_overview)),
        R("/api/v1/ml/runs/{run_id}", read(ml_run_detail)),
        R("/api/v1/actions/ml-build-dataset", write(A.MLDatasetIn, ml_build_dataset), methods=["POST"]),
        R("/api/v1/ml/tunings/{tuning_id}", read(ml_tuning_detail)),
        R("/api/v1/actions/ml-run", write(A.MLRunIn, ml_run), methods=["POST"]),
        R("/api/v1/actions/ml-tune", write(A.MLTuneIn, ml_tune), methods=["POST"]),
        R("/api/v1/lakehouse/status", lake(lambda r: _ok(A.Envelope[A.LakehouseStatus](
            meta=svc.meta("RESEARCH", notes=[LAKE.LABEL]), data=LAKE.status(mode=settings.mode, home_dir=settings.home))))),
        R("/api/v1/lakehouse/table/{name}", lake(lake_table)),
        R("/api/v1/lakehouse/export/{name}", lake(lake_export)),
        R("/api/v1/lakehouse/alpha-scanner", lake(lake_alpha)),
        R("/api/v1/lakehouse/alpha-backtest", lake(lake_alpha_backtest)),
        R("/api/v1/research/daily-brief", lake(lake_daily_brief)),
        R("/api/v1/research/tracker-performance", lake(lake_tracker_performance)),
        R("/api/v1/actions/eod-refresh", write(A.EodRefreshIn, lambda _r, _p: A.Envelope[A.EodRefreshOut](
            meta=svc.meta("RESEARCH"), data=LAKE.run_eod_refresh(
                enrichment_home=enrichment_home, aer_db_path=aer_db_path, holdings_path=aer_holdings_path,
                mode_env=settings.mode, home_dir=settings.home,
            ),
        )), methods=["POST"]),
        R("/api/v1/quant/engines", read(lambda r: A.Envelope[A.QuantEngines](meta=svc.meta("RESEARCH"), data=quant.engines()))),
        R("/api/v1/quant/experiments",
          read(lambda r: A.Envelope[A.QuantExperimentList](meta=svc.meta("RESEARCH"), data=quant.experiments()))),
        R("/api/v1/quant/experiments/{experiment_id}",
          read(lambda r: A.Envelope[A.QuantExperimentDetail](meta=svc.meta("RESEARCH"),
                                                              data=quant.detail(r.path_params["experiment_id"])))),
        R("/api/v1/quant/experiments/{experiment_id}/export/{artifact}", quant_export),
        R("/api/v1/quant/compare", read(quant_compare)),
        R("/api/v1/quant/presets",
          read(lambda r: A.Envelope[A.QuantPresetList](meta=svc.meta("RESEARCH"), data=quant.presets()))),
        R("/api/v1/quant/studies",
          read(lambda r: A.Envelope[A.QuantStudyList](meta=svc.meta("RESEARCH"), data=quant.studies()))),
        R("/api/v1/quant/studies/{study_id}", read(quant_study)),
        R("/api/v1/actions/quant-run", write(A.QuantRunIn, quant_run), methods=["POST"]),
        R("/api/v1/actions/quant-preset-save", write(A.QuantPresetIn, quant_preset_save), methods=["POST"]),
        R("/api/v1/actions/quant-study-run", write(A.QuantStudyIn, quant_study_run), methods=["POST"]),
        R("/api/v1/actions/candidate", write(A.CandidateActionIn, candidate_action), methods=["POST"]),
        R("/api/v1/agent/status", read(lambda r: A.Envelope[A.HydrogenStatus](
            meta=svc.meta("SESSION"), data=hydrogen.status()))),
        R("/api/v1/agent/chat", write(A.HydrogenChatIn, lambda _r, p: A.Envelope[A.HydrogenChatOut](
            meta=svc.meta("RESEARCH"), data=hydrogen.chat(p))), methods=["POST"]),
        R("/api/v1/agent/reset", write(A.HydrogenResetIn, lambda _r, p: A.Envelope[A.HydrogenResetOut](
            meta=svc.meta("SESSION"), data=hydrogen.reset(p.session_id))), methods=["POST"]),
        R("/api/{rest:path}", lambda r: _err(404, "not_found", "No such API endpoint."), methods=["GET", "POST", "PUT", "DELETE"]),
    ]
    if (dist / "assets").is_dir():
        routes.append(Mount("/assets", app=StaticFiles(directory=dist / "assets"), name="assets"))
    routes += [R("/", spa), R("/{rest:path}", spa)]
    app = Starlette(routes=routes, middleware=[
        Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]),
        Middleware(SecurityHeaders)])
    app.state.token = token
    app.state.service = svc
    app.state.hydrogen = hydrogen
    return app


__all__ = ["create_app", "CSP", "DIST"]
