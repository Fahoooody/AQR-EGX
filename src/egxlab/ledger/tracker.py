"""Canonical Decimal Portfolio Tracker & outside-Git runtime persistence (Audit A03, A05).

Uses ``decimal.Decimal`` for every monetary quantity, cost basis, fee, realized P&L, and cash balance.
Validates strictly against:
- non-positive or non-finite quantities, prices, cash, or negative fees;
- overselling (``SELL`` shares exceeding held shares raises ``OversellError``);
- insufficient settled cash (``BUY`` / ``WITHDRAWAL`` exceeding cash raises ``InsufficientCashError``);
- duplicate transaction IDs or identical idempotent re-submissions (``DuplicateTransactionError``).

Persists the full append-only trade/event journal without truncation to a runtime path outside Git
(``<home>/portfolio_tracker.json`` in real mode, ``<home>/demo_portfolio_tracker.json`` in demo mode),
migrating legacy ``aer/config/holdings.json`` non-destructively on first real-mode load.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Iterator, Literal

from egxlab.api import contracts as A
from egxlab.config import ROOT, Settings
from egxlab.execution.fee_simulator import order_fee
from egxlab.execution.fees import CostProfileError, cost_model
from egxlab.execution.rules import RuleBook

ZERO = Decimal("0")
Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
_TICKER_RE = re.compile(r"^[A-Z0-9._-]{1,24}$")
VALID_EVENT_SIDES = frozenset({"BUY", "SELL", "DEPOSIT", "WITHDRAWAL", "DIVIDEND", "SPLIT"})
_TRACKER_LOCK = threading.RLock()


@contextmanager
def _tracker_file_lock(path: Path, timeout_s: float = 5.0) -> Iterator[None]:
    """Serialize read-modify-write access to ``portfolio_tracker.json`` across threads and processes."""
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _TRACKER_LOCK:
        fd: int | None = None
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                break
            except FileExistsError:
                try:
                    if time.time() - lock_path.stat().st_mtime > 30.0:
                        lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"timed out acquiring portfolio tracker lock: {lock_path}") from None
                time.sleep(0.02)
        try:
            yield
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                lock_path.unlink(missing_ok=True)
            except OSError:
                pass


class TrackerValidationError(ValueError):
    """Invalid input to portfolio tracker (mapped cleanly to HTTP 400)."""


class TrackerFileError(TrackerValidationError):
    """The tracker file exists but cannot be read; nothing is shown or saved over it."""


class OversellError(TrackerValidationError):
    """Attempted to sell more shares than currently held."""


class InsufficientCashError(TrackerValidationError):
    """Attempted a cash outflow exceeding available settled cash."""


class DuplicateTransactionError(TrackerValidationError):
    """Transaction ID or identical timestamped transaction was already recorded."""


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Q2, rounding=ROUND_HALF_UP)


def _q4(val: Decimal) -> Decimal:
    return val.quantize(Q4, rounding=ROUND_HALF_UP)


def _dec(raw: Any, name: str, *, allow_zero: bool = True, allow_negative: bool = False) -> Decimal:
    if isinstance(raw, bool) or raw is None:
        raise TrackerValidationError(f"{name} must be a finite number, got {raw!r}.")
    try:
        d = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise TrackerValidationError(f"{name} is not a valid decimal number ({raw!r}).") from exc
    if not d.is_finite():
        raise TrackerValidationError(f"{name} must be finite, got {raw!r}.")
    if not allow_negative and d < ZERO:
        raise TrackerValidationError(f"{name} cannot be negative (got {d}).")
    if not allow_zero and d == ZERO:
        raise TrackerValidationError(f"{name} must be greater than zero.")
    return d


def _pos_int(raw: Any, name: str) -> int:
    if isinstance(raw, bool) or raw is None:
        raise TrackerValidationError(f"{name} must be a whole integer > 0.")
    d = _dec(raw, name, allow_zero=False, allow_negative=False)
    if d != d.to_integral_value():
        raise TrackerValidationError(f"{name} must be a whole integer count of shares (got {d}).")
    val = int(d)
    if val <= 0:
        raise TrackerValidationError(f"{name} must be greater than zero.")
    return val


def _norm_ticker(raw: str | None) -> str:
    tkr = str(raw or "").strip().upper()
    if not tkr or not _TICKER_RE.fullmatch(tkr):
        raise TrackerValidationError(f"Invalid ticker symbol {raw!r}.")
    return tkr


def default_portfolio_path(
    *,
    settings: Settings | None = None,
    mode: Literal["demo", "real"] | None = None,
    home_dir: Path | None = None,
    explicit: Path | None = None,
) -> Path:
    """Resolve the runtime portfolio tracker JSON path strictly outside Git-tracked files."""
    eff_mode = settings.mode if settings is not None else (mode or "real")
    if explicit is not None:
        return Path(explicit)
    if eff_mode == "real":
        env_override = (os.environ.get("EGXLAB_PORTFOLIO_PATH") or "").strip()
        if env_override:
            return Path(env_override)
    eff_home = settings.home if settings is not None else home_dir
    if eff_home is not None:
        fname = "demo_portfolio_tracker.json" if eff_mode != "real" else "portfolio_tracker.json"
        return Path(eff_home) / fname
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".egx_quant_lab")) / "EGXQuantLab"
    return base / ("demo_portfolio_tracker.json" if eff_mode != "real" else "portfolio_tracker.json")


def maybe_migrate_legacy_portfolio(
    target_path: Path,
    *,
    mode: Literal["demo", "real"] = "real",
    legacy_path: Path | None = None,
) -> bool:
    """Copy legacy ``aer/config/holdings.json`` non-destructively into runtime ``target_path`` on first real load."""
    if mode != "real" or target_path.exists():
        return False
    src = Path(legacy_path) if legacy_path is not None else (ROOT / "aer" / "config" / "holdings.json")
    if not src.is_file():
        return False
    try:
        src_res = src.resolve()
        if src_res == target_path.resolve():
            return False
        raw = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return False
    except Exception:
        return False
    migrated = {
        **raw,
        "migrated_from": str(src),
        "migrated_at": datetime.now(timezone.utc).isoformat(),
    }
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = target_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(migrated, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target_path)
    return True


def _compute_order_fee(
    *,
    side: str,
    notional: Decimal,
    fee_profile_id: str | None,
    hold: str = "T1",
    trade_date: date | None = None,
    store: Any = None,
) -> tuple[Decimal, str]:
    pid = (fee_profile_id or "").strip()
    if not pid:
        return ZERO, "none"
    if pid in ("egx-statutory", "statutory"):
        bd = order_fee(notional, hold if hold in ("T0", "T1") else "T1")
        return _q2(bd["TOTAL"]), "egx-statutory"
    try:
        model = cost_model(pid, RuleBook([]), store=store)
        bd = model.costs(side, Decimal("1"), notional, trade_date or date.today())
        return _q2(bd.total), pid
    except (CostProfileError, Exception) as exc:
        raise TrackerValidationError(f"Unsupported fee profile {pid!r}: {exc}") from exc


def _norm_fp_num(val: Any) -> str:
    d = _dec(val if val is not None else 0, "fp", allow_zero=True, allow_negative=True)
    return "0" if d == 0 else format(d.normalize(), "f")


def _content_fingerprint(item: dict[str, Any]) -> str:
    """Deterministic content fingerprint independent of ``tx_id`` and derived fields."""
    ts = str(item.get("ts") or "").strip()
    if not ts:
        return ""
    side = str(item.get("side") or "").strip().upper()
    cd = _norm_fp_num(item.get("cash_delta")) if (side in ("DEPOSIT", "WITHDRAWAL", "DIVIDEND") and item.get("cash_delta") is not None) else ""
    core = "|".join([
        ts,
        str(item.get("ticker") or "").strip().upper(),
        side,
        str(item.get("shares") or 0),
        _norm_fp_num(item.get("price") or 0),
        _norm_fp_num(item.get("fees") if item.get("fees") is not None else 0),
        cd,
        str(item.get("note") or "").strip(),
    ])
    return "fp:" + sha256(core.encode("utf-8")).hexdigest()[:24]


def _parse_trades(raw_trades: Any) -> list[A.TrackerFill]:
    trades: list[A.TrackerFill] = []
    if not isinstance(raw_trades, list):
        return trades
    for item in raw_trades:
        if not isinstance(item, dict):
            continue
        try:
            trades.append(A.TrackerFill(**item))
        except Exception:
            continue
    return trades


def _read_state(path: Path) -> dict[str, Any]:
    """The stored tracker document. An unreadable file is refused, never treated as an empty portfolio."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise TrackerFileError(
            f"The portfolio tracker file cannot be read ({type(exc).__name__}). It was left unchanged: {path}. "
            "Repair it or restore a backup before saving."
        ) from exc
    if not isinstance(doc, dict):
        raise TrackerFileError(f"The portfolio tracker file does not hold a portfolio. It was left unchanged: {path}.")
    return doc


def _alert_pct(val: Any, default: float) -> float:
    if val is None:
        return default
    d = _dec(val, "alert threshold", allow_zero=False, allow_negative=False)
    clamped = min(Decimal("50"), max(Decimal("1"), d))
    return float(_q2(clamped))


def load_portfolio(
    path: Path,
    *,
    mode: Literal["demo", "real"] = "real",
    legacy_path: Path | None = None,
) -> A.ScannerPortfolioOut:
    """Read complete portfolio tracker state (all journal rows preserved, Decimal precision)."""
    maybe_migrate_legacy_portfolio(path, mode=mode, legacy_path=legacy_path)
    if not path.is_file():
        return A.ScannerPortfolioOut(ok=True, message="No portfolio tracker file yet.", storage_path=str(path))
    d = _read_state(path)

    raw_pos = d.get("positions") or {}
    clean_pos: dict[str, int] = {}
    for k, v in raw_pos.items():
        tkr = str(k).strip().upper()
        if not tkr or v is None:
            continue
        try:
            q = int(Decimal(str(v)))
        except Exception:
            continue
        if q > 0:
            clean_pos[tkr] = q

    raw_costs = d.get("avg_costs") or {}
    clean_costs: dict[str, float] = {}
    for k, v in raw_costs.items():
        tkr = str(k).strip().upper()
        if tkr in clean_pos and v is not None:
            try:
                cd = Decimal(str(v))
                if cd.is_finite() and cd > ZERO:
                    clean_costs[tkr] = float(_q4(cd))
            except Exception:
                continue

    try:
        cash = float(_q2(max(ZERO, _dec(d.get("cash_egp", "0"), "cash_egp", allow_zero=True))))
    except TrackerValidationError:
        cash = 0.0
    excl = sorted({str(x).strip().upper() for x in (d.get("excluded_tickers") or []) if str(x).strip()})
    try:
        realized = float(_q2(_dec(d.get("realized_pnl_egp", "0"), "realized_pnl_egp", allow_negative=True)))
    except TrackerValidationError:
        realized = 0.0
    try:
        fees_tot = float(_q2(max(ZERO, _dec(d.get("total_fees_egp", "0"), "total_fees_egp"))))
    except TrackerValidationError:
        fees_tot = 0.0
    try:
        divs_tot = float(_q2(max(ZERO, _dec(d.get("dividends_received_egp", "0"), "dividends_received_egp"))))
    except TrackerValidationError:
        divs_tot = 0.0

    trades = _parse_trades(d.get("trades") or [])
    try:
        dd_alert = _alert_pct(d.get("alert_drawdown_52w_pct"), 12.0)
    except TrackerValidationError:
        dd_alert = 12.0
    try:
        sl_alert = _alert_pct(d.get("alert_stop_loss_pct"), 10.0)
    except TrackerValidationError:
        sl_alert = 10.0

    return A.ScannerPortfolioOut(
        ok=True,
        message=f"{len(clean_pos)} tracked positions · {len(excl)} excluded · {len(trades)} journal entries",
        positions=clean_pos,
        cash_egp=cash,
        excluded_tickers=excl,
        avg_costs=clean_costs,
        realized_pnl_egp=realized,
        total_fees_egp=fees_tot,
        dividends_received_egp=divs_tot,
        trades=trades,
        alert_drawdown_52w_pct=dd_alert,
        alert_stop_loss_pct=sl_alert,
        fee_profile_id=str(d.get("fee_profile_id") or "") or None,
        storage_path=str(path),
    )


def save_portfolio(
    payload: A.ScannerPortfolioIn,
    path: Path,
    *,
    mode: Literal["demo", "real"] = "real",
    legacy_path: Path | None = None,
    store: Any = None,
) -> A.ScannerPortfolioOut:
    """Validate and atomically persist portfolio state or apply a fill/cash-flow/corporate-action event."""
    with _tracker_file_lock(path):
        return _save_portfolio_locked(payload, path, mode=mode, legacy_path=legacy_path, store=store)


def _save_portfolio_locked(
    payload: A.ScannerPortfolioIn,
    path: Path,
    *,
    mode: Literal["demo", "real"] = "real",
    legacy_path: Path | None = None,
    store: Any = None,
) -> A.ScannerPortfolioOut:
    maybe_migrate_legacy_portfolio(path, mode=mode, legacy_path=legacy_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = _read_state(path) if path.is_file() else {}

    if payload.fee_profile_id is not None:
        fee_profile = payload.fee_profile_id.strip() or None
    else:
        fee_profile = (existing.get("fee_profile_id") or "").strip() or None

    if payload.log_fill is not None:
        fill = payload.log_fill
        side = str(fill.side or "").strip().upper()
        if side not in VALID_EVENT_SIDES:
            raise TrackerValidationError(f"Unsupported event side {fill.side!r}.")

        # Build existing Decimal state from disk (or payload bootstrap if file is brand new)
        src_pos = existing.get("positions") if "positions" in existing else payload.positions
        src_costs = existing.get("avg_costs") if "avg_costs" in existing else payload.avg_costs
        clean_pos: dict[str, int] = {}
        for k, v in (src_pos or {}).items():
            tkr_k = _norm_ticker(k)
            q_d = _dec(v, f"positions[{tkr_k}]", allow_zero=True)
            if q_d != q_d.to_integral_value():
                raise TrackerValidationError(f"positions[{tkr_k}] must be a whole integer, got {q_d}.")
            q_k = int(q_d)
            if q_k > 0:
                clean_pos[tkr_k] = q_k
        clean_costs: dict[str, Decimal] = {}
        for k, v in (src_costs or {}).items():
            tkr_k = _norm_ticker(k)
            if tkr_k in clean_pos and v is not None:
                c_k = _dec(v, f"avg_costs[{tkr_k}]", allow_zero=False)
                clean_costs[tkr_k] = _q4(c_k)

        cash = _dec(existing.get("cash_egp", payload.cash_egp), "cash_egp", allow_zero=True)
        realized = _dec(existing.get("realized_pnl_egp", "0"), "realized_pnl_egp", allow_zero=True, allow_negative=True)
        fees_tot = _dec(existing.get("total_fees_egp", "0"), "total_fees_egp", allow_zero=True)
        divs_tot = _dec(existing.get("dividends_received_egp", "0"), "dividends_received_egp", allow_zero=True)
        existing_trades = list(existing.get("trades") or [])
        excl = sorted({_norm_ticker(x) for x in (existing.get("excluded_tickers") or payload.excluded_tickers) if str(x).strip()})
        dd_alert = _alert_pct(existing.get("alert_drawdown_52w_pct"), 12.0)
        sl_alert = _alert_pct(existing.get("alert_stop_loss_pct"), 10.0)

        # Resolve fee profile & derived fields BEFORE fingerprint duplicate check so resolved fees/cash_delta match stored rows
        tx_id_clean = str(fill.tx_id).strip() if fill.tx_id else None
        seen_ids = {str(t.get("tx_id")).strip() for t in existing_trades if isinstance(t, dict) and t.get("tx_id")}
        seen_fps = {_content_fingerprint(t) for t in existing_trades if isinstance(t, dict)} - {""}
        if tx_id_clean and tx_id_clean in seen_ids:
            raise DuplicateTransactionError(f"Duplicate transaction id {tx_id_clean!r} already recorded.")

        eff_fill_profile = (fill.fee_profile_id if fill.fee_profile_id is not None else fee_profile) or None
        eff_fill_profile = eff_fill_profile.strip() or None if isinstance(eff_fill_profile, str) else None

        rz: Decimal | None = None
        cash_delta: Decimal = ZERO
        ts_val = (fill.ts or "").strip() or datetime.now(timezone.utc).isoformat()

        if side in ("BUY", "SELL"):
            tkr = _norm_ticker(fill.ticker)
            shares = _pos_int(fill.shares, "shares")
            price = _dec(fill.price, "price", allow_zero=False)
            notional = Decimal(shares) * price
            if fill.fees is not None:
                fill_fees = _dec(fill.fees, "fees", allow_zero=True)
                fee_basis = "explicit"
            else:
                try:
                    eff_trade_d = datetime.fromisoformat(ts_val.replace("Z", "+00:00")).date()
                except Exception:
                    eff_trade_d = date.today()
                fill_fees, fee_basis = _compute_order_fee(
                    side=side,
                    notional=notional,
                    fee_profile_id=eff_fill_profile,
                    trade_date=eff_trade_d,
                    store=store,
                )

            if not tx_id_clean:
                probe_fp = _content_fingerprint({
                    "ts": fill.ts, "ticker": tkr, "side": side, "shares": shares,
                    "price": float(price), "fees": float(fill_fees), "note": fill.note,
                })
                if probe_fp and probe_fp in seen_fps:
                    raise DuplicateTransactionError("Duplicate identical timestamped transaction already recorded.")

            old_q = clean_pos.get(tkr, 0)
            old_c = clean_costs.get(tkr)

            if side == "BUY":
                required_cash = notional + fill_fees
                if required_cash > cash:
                    raise InsufficientCashError(
                        f"Insufficient cash for BUY {shares} {tkr}: needs {required_cash:.2f} EGP (notional {notional:.2f} + fees {fill_fees:.2f}), available cash is {cash:.2f} EGP."
                    )
                new_q = old_q + shares
                prev_val = (Decimal(old_q) * old_c) if (old_c is not None and old_q > 0) else ZERO
                clean_pos[tkr] = new_q
                clean_costs[tkr] = _q4((prev_val + notional + fill_fees) / Decimal(new_q))
                cash = _q2(cash - required_cash)
                cash_delta = -_q2(required_cash)
                fees_tot = _q2(fees_tot + fill_fees)
            else:  # SELL
                if shares > old_q:
                    raise OversellError(
                        f"Cannot sell {shares} shares of {tkr}: only {old_q} shares currently held (short selling is disabled)."
                    )
                proceeds_net = notional - fill_fees
                if cash + proceeds_net < ZERO:
                    raise InsufficientCashError(
                        f"SELL proceeds net of fees ({proceeds_net:.2f} EGP) plus cash ({cash:.2f} EGP) would result in negative cash."
                    )
                if old_c is not None:
                    rz = _q2((price - old_c) * Decimal(shares) - fill_fees)
                    realized = _q2(realized + rz)
                new_q = old_q - shares
                if new_q > 0:
                    clean_pos[tkr] = new_q
                else:
                    clean_pos.pop(tkr, None)
                    clean_costs.pop(tkr, None)
                cash = _q2(cash + proceeds_net)
                cash_delta = _q2(proceeds_net)
                fees_tot = _q2(fees_tot + fill_fees)

            entry_obj = A.TrackerFill(
                tx_id=tx_id_clean,
                ts=ts_val,
                ticker=tkr,
                side=side,  # type: ignore[arg-type]
                shares=shares,
                price=float(price),
                fees=float(fill_fees),
                realized_pnl=float(rz) if rz is not None else None,
                cash_delta=float(cash_delta),
                fee_profile_id=fee_basis,
                note=fill.note,
            )
        elif side in ("DEPOSIT", "WITHDRAWAL", "DIVIDEND"):
            amt = _dec(
                fill.cash_delta if fill.cash_delta is not None else (Decimal(_pos_int(fill.shares, "shares")) * _dec(fill.price, "amount", allow_zero=False)),
                f"{side} amount",
                allow_zero=False,
            )
            fill_fees = _dec(fill.fees if fill.fees is not None else "0", "fees", allow_zero=True)
            tkr = _norm_ticker(fill.ticker) if fill.ticker and fill.ticker.strip().upper() != "CASH" else "CASH"
            if side == "WITHDRAWAL":
                total_out = amt + fill_fees
                resolved_cd = -_q2(total_out)
            else:
                net_in = amt - fill_fees
                if net_in < ZERO and (side == "DIVIDEND" or cash + net_in < ZERO):
                    raise InsufficientCashError(
                        f"Fees ({fill_fees:.2f} EGP) exceed {side.lower()} amount ({amt:.2f} EGP)."
                    )
                resolved_cd = _q2(net_in)

            if not tx_id_clean:
                probe_fp = _content_fingerprint({
                    "ts": fill.ts, "ticker": tkr, "side": side, "shares": max(1, int(fill.shares or 1)),
                    "price": float(_q4(amt)), "fees": float(fill_fees), "cash_delta": float(resolved_cd), "note": fill.note,
                })
                if probe_fp and probe_fp in seen_fps:
                    raise DuplicateTransactionError("Duplicate identical timestamped transaction already recorded.")

            if side == "WITHDRAWAL":
                total_out = amt + fill_fees
                if total_out > cash:
                    raise InsufficientCashError(
                        f"Insufficient cash for withdrawal: requested {total_out:.2f} EGP, available cash is {cash:.2f} EGP."
                    )
                cash = _q2(cash - total_out)
                cash_delta = resolved_cd
            else:
                cash = _q2(cash + resolved_cd)
                cash_delta = resolved_cd
                if side == "DIVIDEND":
                    divs_tot = _q2(divs_tot + resolved_cd)
            fees_tot = _q2(fees_tot + fill_fees)
            entry_obj = A.TrackerFill(
                tx_id=tx_id_clean,
                ts=ts_val,
                ticker=tkr,
                side=side,  # type: ignore[arg-type]
                shares=max(1, int(fill.shares or 1)),
                price=float(_q4(amt)),
                fees=float(fill_fees),
                realized_pnl=None,
                cash_delta=float(cash_delta),
                note=fill.note,
            )
        else:  # SPLIT
            tkr = _norm_ticker(fill.ticker)
            ratio = _dec(fill.price, "split ratio", allow_zero=False)
            old_q = clean_pos.get(tkr, 0)
            if old_q <= 0:
                raise TrackerValidationError(f"Cannot apply SPLIT to {tkr}: no shares held.")
            new_q_dec = Decimal(old_q) * ratio
            if new_q_dec != new_q_dec.to_integral_value() or new_q_dec <= ZERO:
                raise TrackerValidationError(f"SPLIT ratio {ratio} on {old_q} {tkr} yields non-integer shares {new_q_dec}.")
            if not tx_id_clean:
                probe_fp = _content_fingerprint({
                    "ts": fill.ts, "ticker": tkr, "side": side, "shares": int(new_q_dec),
                    "price": float(ratio), "fees": 0.0, "note": fill.note or f"Split factor {ratio}",
                })
                if probe_fp and probe_fp in seen_fps:
                    raise DuplicateTransactionError("Duplicate identical timestamped transaction already recorded.")
            clean_pos[tkr] = int(new_q_dec)
            if tkr in clean_costs:
                clean_costs[tkr] = _q4(clean_costs[tkr] / ratio)
            entry_obj = A.TrackerFill(
                tx_id=tx_id_clean,
                ts=ts_val,
                ticker=tkr,
                side="SPLIT",
                shares=int(new_q_dec),
                price=float(ratio),
                fees=0.0,
                realized_pnl=None,
                cash_delta=0.0,
                note=fill.note or f"Split factor {ratio}",
            )

        trades_dicts = existing_trades + [entry_obj.model_dump()]
    else:
        # Manual save (validate every field strictly via Decimal). A field the caller did not send keeps its stored value.
        sent = payload.model_fields_set

        def field(name: str, default: Any) -> Any:
            return getattr(payload, name) if name in sent else existing.get(name, default)

        clean_pos = {}
        for k, v in (field("positions", {}) or {}).items():
            tkr_k = _norm_ticker(k)
            q_d = _dec(v, f"positions[{tkr_k}]", allow_zero=True)
            if q_d != q_d.to_integral_value():
                raise TrackerValidationError(f"positions[{tkr_k}] must be a whole integer, got {q_d}.")
            q_i = int(q_d)
            if q_i > 0:
                clean_pos[tkr_k] = q_i

        prev_costs = existing.get("avg_costs") or {}
        clean_costs = {}
        for k, v in {**prev_costs, **(payload.avg_costs or {})}.items():
            tkr_k = _norm_ticker(k)
            if tkr_k in clean_pos and v is not None:
                clean_costs[tkr_k] = _q4(_dec(v, f"avg_costs[{tkr_k}]", allow_zero=False))

        cash = _q2(_dec(field("cash_egp", "0"), "cash_egp", allow_zero=True))
        excl = sorted({_norm_ticker(x) for x in (field("excluded_tickers", []) or []) if str(x).strip()})
        realized = _q2(_dec(existing.get("realized_pnl_egp", "0"), "realized_pnl_egp", allow_zero=True, allow_negative=True))
        fees_tot = _q2(_dec(existing.get("total_fees_egp", "0"), "total_fees_egp", allow_zero=True))
        divs_tot = _q2(_dec(existing.get("dividends_received_egp", "0"), "dividends_received_egp", allow_zero=True))
        trades_dicts = list(existing.get("trades") or [])  # NEVER truncate journal!
        dd_alert = _alert_pct(field("alert_drawdown_52w_pct", None), 12.0)
        sl_alert = _alert_pct(field("alert_stop_loss_pct", None), 10.0)
        existing["manual_adjustment_at"] = datetime.now(timezone.utc).isoformat()

    clean_costs_out = {k: float(v) for k, v in clean_costs.items()}
    merged = {
        **existing,
        "portfolio": sorted(clean_pos),
        "watchlist": existing.get("watchlist") or [],
        "positions": clean_pos,
        "avg_costs": clean_costs_out,
        "cash_egp": float(cash),
        "excluded_tickers": excl,
        "realized_pnl_egp": float(realized),
        "total_fees_egp": float(fees_tot),
        "dividends_received_egp": float(divs_tot),
        "trades": trades_dicts,
        "alert_drawdown_52w_pct": dd_alert,
        "alert_stop_loss_pct": sl_alert,
        "fee_profile_id": fee_profile,
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)

    parsed_trades = _parse_trades(trades_dicts)
    return A.ScannerPortfolioOut(
        ok=True,
        message=f"Saved {len(clean_pos)} positions, {float(cash):,.2f} EGP cash, {len(excl)} excluded tickers ({len(parsed_trades)} journal entries).",
        positions=clean_pos,
        cash_egp=float(cash),
        excluded_tickers=excl,
        avg_costs=clean_costs_out,
        realized_pnl_egp=float(realized),
        total_fees_egp=float(fees_tot),
        dividends_received_egp=float(divs_tot),
        trades=parsed_trades,
        alert_drawdown_52w_pct=dd_alert,
        alert_stop_loss_pct=sl_alert,
        fee_profile_id=fee_profile,
        storage_path=str(path),
    )


__all__ = [
    "DuplicateTransactionError",
    "InsufficientCashError",
    "OversellError",
    "TrackerFileError",
    "TrackerValidationError",
    "VALID_EVENT_SIDES",
    "default_portfolio_path",
    "load_portfolio",
    "maybe_migrate_legacy_portfolio",
    "save_portfolio",
]
