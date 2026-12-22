"""Optional local-only push notifications (Telegram Bot / SMTP email) for the daily EOD brief."""
from __future__ import annotations

import json
import os
import smtplib
import ssl
import urllib.error
import urllib.request
from collections.abc import Mapping
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from egxlab.api import contracts as A

DEFAULT_NOTIFY_ENV_PATH = Path.home() / "AppData" / "Local" / "AQR Lab" / "notify.env"


def load_local_notify_env(env_path: Path | None = None) -> dict[str, str]:
    """Read optional KEY=VALUE lines from local AppData notify.env without overriding os.environ."""
    p = Path(env_path) if env_path is not None else DEFAULT_NOTIFY_ENV_PATH
    out = dict(os.environ)
    if not p.is_file():
        return out
    try:
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            key = k.strip()
            val = v.strip().strip('"').strip("'")
            if key and key not in out:
                out[key] = val
    except OSError:
        pass
    return out


def format_brief_digest(brief: A.DailyActionBrief) -> str:
    """Format a compact multi-line plain-text summary suitable for Telegram or email."""
    sma = f"{brief.regime_bm_sma_dist_pct}%" if brief.regime_bm_sma_dist_pct is not None else "n/a"
    brd = f"{brief.regime_breadth_126_pct}%" if brief.regime_breadth_126_pct is not None else "n/a"
    lines = [
        f"EGX Quant Lab EOD ({brief.as_of_date}) [RESEARCH_ONLY]",
        f"Regime: {brief.regime_note} | 10M SMA {sma} | Breadth {brd}",
    ]
    if brief.risk_alerts:
        lines.append("Risk Alerts:")
        lines.extend(f"- {a}" for a in brief.risk_alerts[:6])
    else:
        lines.append("Risk Alerts: None")
    if brief.rebalance_orders:
        lines.append("Top Orders:")
        for o in brief.rebalance_orders[:6]:
            lines.append(
                f"- {o.action} {o.delta_shares:+} {o.ticker} @ {o.close} ({o.trade_notional_egp:,.0f} EGP · {o.shariah_proxy})"
            )
    else:
        lines.append("Top Orders: None above threshold")
    return "\n".join(lines)


def send_telegram_digest(
    text: str,
    *,
    bot_token: str,
    chat_id: str,
    opener: Any | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """POST digest text to Telegram Bot API; never leaks bot_token in status or errors."""
    tok = bot_token.strip()
    cid = chat_id.strip()
    if not tok or not cid:
        return {"ok": False, "status": "skipped", "error": "missing token or chat_id"}
    url = f"https://api.telegram.org/bot{tok}/sendMessage"
    body = json.dumps({"chat_id": cid, "text": text[:3900], "disable_web_page_preview": True}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    fn = opener or urllib.request.urlopen
    try:
        with fn(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        parsed = json.loads(raw) if raw else {}
        ok = bool(parsed.get("ok", True))
        return {"ok": ok, "status": "sent" if ok else "failed"}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": "failed", "error": f"Telegram HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "status": "failed", "error": f"Telegram {type(exc).__name__}"}


def send_email_digest(
    subject: str,
    text: str,
    *,
    host: str,
    port: int,
    user: str,
    password: str,
    to_addr: str,
    from_addr: str | None = None,
    smtp_cls: Any | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Send UTF-8 plain-text digest via STARTTLS or SMTPS without exposing credentials."""
    h = host.strip()
    to_clean = to_addr.strip()
    if not h or not to_clean:
        return {"ok": False, "status": "skipped", "error": "missing SMTP host or recipient"}
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = (from_addr or user or to_clean).strip()
    msg["To"] = to_clean
    msg.set_content(text)
    cls = smtp_cls or (smtplib.SMTP_SSL if port == 465 else smtplib.SMTP)
    tls = ssl.create_default_context()              # checks the server's certificate and name before the password is sent
    try:
        with cls(h, port, timeout=timeout, **({"context": tls} if port == 465 else {})) as srv:
            if port != 465:
                srv.starttls(context=tls)
            if user.strip() and password:
                srv.login(user.strip(), password)
            srv.send_message(msg)
        return {"ok": True, "status": "sent"}
    except Exception as exc:
        return {"ok": False, "status": "failed", "error": f"SMTP {type(exc).__name__}"}


def dispatch_text(
    subject: str,
    text: str,
    *,
    env: Mapping[str, str] | None = None,
    env_path: Path | None = None,
    telegram_opener: Any | None = None,
    smtp_cls: Any | None = None,
) -> dict[str, Any]:
    """Send one message to every configured channel (phone, email); unconfigured channels report skipped."""
    cfg = dict(env) if env is not None else load_local_notify_env(env_path)
    results: dict[str, Any] = {}

    tg_tok = (cfg.get("EGXLAB_TELEGRAM_BOT_TOKEN") or "").strip()
    tg_chat = (cfg.get("EGXLAB_TELEGRAM_CHAT_ID") or "").strip()
    if tg_tok and tg_chat:
        results["telegram"] = send_telegram_digest(
            text, bot_token=tg_tok, chat_id=tg_chat, opener=telegram_opener,
        )
    else:
        results["telegram"] = {"ok": False, "status": "skipped"}

    smtp_host = (cfg.get("EGXLAB_SMTP_HOST") or "").strip()
    smtp_to = (cfg.get("EGXLAB_SMTP_TO") or "").strip()
    if smtp_host and smtp_to:
        try:
            port = int((cfg.get("EGXLAB_SMTP_PORT") or "587").strip())
        except ValueError:
            port = 587
        results["email"] = send_email_digest(
            subject,
            text,
            host=smtp_host,
            port=port,
            user=(cfg.get("EGXLAB_SMTP_USER") or "").strip(),
            password=(cfg.get("EGXLAB_SMTP_PASS") or ""),
            to_addr=smtp_to,
            from_addr=(cfg.get("EGXLAB_SMTP_FROM") or "").strip() or None,
            smtp_cls=smtp_cls,
        )
    else:
        results["email"] = {"ok": False, "status": "skipped"}

    return results


def dispatch_daily_brief_notifications(brief: A.DailyActionBrief, **channels: Any) -> dict[str, Any]:
    return dispatch_text(f"EGX Quant Lab EOD Brief ({brief.as_of_date})", format_brief_digest(brief), **channels)


__all__ = [
    "DEFAULT_NOTIFY_ENV_PATH",
    "dispatch_text",
    "dispatch_daily_brief_notifications",
    "format_brief_digest",
    "load_local_notify_env",
    "send_email_digest",
    "send_telegram_digest",
]
