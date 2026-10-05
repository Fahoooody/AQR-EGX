"""Runs the NARROW replay (egxlab.execution.replay.simulate) on FX-16, which is derived rather than copied from an existing test.
Run with the project venv (it imports egxlab); prints JSON in the same schema as the Qlib observations. Reads fixtures/fx16_*.json."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal as Dec
from pathlib import Path

import pandas as pd

from egxlab import contracts as C
from egxlab.execution.replay import Order, ReplayParams, simulate
from egxlab.execution.rules import RuleBook
from egxlab.ledger.book import SettlementPolicy, rebuild

R, T = C.RuleType, C.LedgerEventType
REC = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)
S = [date(2026, 3, 1), date(2026, 3, 2), date(2026, 3, 3), date(2026, 3, 4), date(2026, 3, 5), date(2026, 3, 8), date(2026, 3, 9), date(2026, 3, 10)]
rule = lambda i, t, v: C.MarketRuleVersion(rule_id=i, rule_type=t, scope="sim", value=v, effective_from=date(2020, 1, 1), origin=C.Origin.FIXTURE)  # noqa: E731
rb = RuleBook([rule("c", R.COMMISSION, {"rate": "0.001", "min": "2"}), rule("x", R.EXCHANGE_FEE, {"rate": "0.0005"}),
               rule("t", R.TAX, {"buy_rate": "0", "sell_rate": "0.001"}), rule("l", R.LOT_SIZE, {"lot": 10}),
               rule("k", R.TICK_SIZE, {"bands": [[None, "0.01"]]}), rule("p", R.PRICE_LIMIT, {"up": "0.2", "down": "0.2"}),
               rule("s", R.SETTLEMENT_LAG_SESSIONS, {"sessions": 2}), rule("m", R.MAX_PARTICIPATION, {"cap": "0.1"})], allow_origins={C.Origin.FIXTURE})
fx = json.loads(next(Path(__file__).with_name("fixtures").glob("fx16_*.json")).read_text())
rows = [dict(security_id="SEC_A", session=date.fromisoformat(s), open=r[0], high=r[1], low=r[2], close=r[3], volume=r[4], value_traded=None)
        for s, r in fx["series"]["SEC_A"].items()]
rows += [dict(security_id="SEC_B", session=s, open=50.0, high=51.0, low=49.0, close=50.0, volume=1e6, value_traded=None) for s in S]
dep = C.LedgerEvent(event_id="dep", lane=C.Lane.PAPER, account_id="paper", event_type=T.CASH_DEPOSIT, event_date=S[0], recorded_at=REC,
                    origin=C.Origin.FIXTURE, amount=Dec(str(fx["initial"]["cash"])))
book = rebuild([dep], S[0], SettlementPolicy.from_rulebook(rb, S))
od = fx["orders"][0]
res = simulate([Order(od["id"], od["stock"], od["side"], date.fromisoformat(od["signal"]), quantity=Dec(str(od["amount"])))], pd.DataFrame(rows), rb, book,
               ReplayParams(participation_cap=Dec("0.1"), origin=C.Origin.FIXTURE, recorded_at=REC))
print(json.dumps(dict(fills=[[f.reference_id, f.event_date.isoformat(), float(f.quantity), float(f.price), float(f.fees)] for f in res.fills],
                      rejections=[[o.order_id, r] for o, r in res.rejections],
                      final=dict(available_cash=float(res.book.available_cash), shares={k: float(v) for k, v in res.book.shares.items()}))))
