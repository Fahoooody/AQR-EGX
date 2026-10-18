"""Read-only probes for the DR-013 review. Synthetic data only; no store, no data/ access."""
import math, random, sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, r"C:/Users/mofah/Desktop/AQR-EGX/src")
from egxlab.staging.core import EgxCalendar, StagedBar
from egxlab.staging.collection import event_drop_tests, basis_from_tests
from egxlab.ops.rules_evidence import quote_numbers, value_in_quote
from egxlab.ops.rules_evidence import norm_text

here = Path(__file__).parent
ca = EgxCalendar.load(here / "cal_a.csv")
cb = EgxCalendar.load(here / "cal_b.csv")
print("P1 fingerprint equal after UNVERIFIED->VERIFIED_OWNER_CAPTURE:", ca.fingerprint() == cb.fingerprint(), ca.verification, cb.verification)
print("P2 has per-row status attr:", [a for a in vars(ca) if 'status' in a or 'verif' in a])
print("P3 2025-12-16 covered:", ca.covers(date(2025, 12, 16)), "is_session:", ca.is_session(date(2025, 12, 16)),
      "sessions_between 2025-12-10..12-20:", len(ca.sessions_between(date(2025, 12, 10), date(2025, 12, 20))))


def series(start, n, jumps, seed=1):
    random.seed(seed)
    d, p, out = start, 100.0, []
    while len(out) < n:
        if d.weekday() not in (4, 5):
            if d in jumps:
                p = p / jumps[d]
            p *= math.exp(random.gauss(0, 0.01))
            out.append(StagedBar(d, f"{p:.4f}"))
        d += timedelta(days=1)
    return out

start = date(2025, 10, 1)
E = date(2025, 12, 17)
bars = series(start, 80, {E: 11 / 10})
ev = lambda d, num, den, **k: {"date": d.isoformat(), "numerator": num, "denominator": den, **k}
print("P4 bonus 1-for-10 as num=11 den=10:", [(t["result"], t["event_ratio"]) for t in event_drop_tests(bars, [ev(E, 11, 10)], ca)])
print("P5 bonus fed as num=1 den=10 (wrong):", [(t["result"]) for t in event_drop_tests(bars, [ev(E, 1, 10)], ca)])
# same-date two action_keys: overlap rule excludes o == ex
print("P6 same date two actions (11/10 and 2/1):", [(t["ex_date"], t["event_ratio"], t["result"], t["reason"]) for t in
      event_drop_tests(bars, [ev(E, 11, 10), ev(E, 2, 1)], ca)])
print("P6b same date duplicate (11/10 twice):", [(t["result"]) for t in event_drop_tests(bars, [ev(E, 11, 10), ev(E, 11, 10)], ca)])
# overlap only among events passed in one call
print("P7 separate calls, 3 days apart:", event_drop_tests(bars, [ev(E, 11, 10)], ca)[0]["result"],
      event_drop_tests(bars, [ev(E + timedelta(days=3), 2, 1)], ca)[0]["result"])
print("P7b one call, 3 days apart:", [t["result"] for t in event_drop_tests(bars, [ev(E, 11, 10), ev(E + timedelta(days=3), 2, 1)], ca)])
# sliding: stated date with no bar (remove E bar): test slides to next bar
bars_noE = [b for b in bars if b.session != E]
r = event_drop_tests(bars_noE, [ev(E, 11, 10)], ca)[0]
print("P8 stated date has no bar -> test slides:", r["ex_date"], r["bar_before"], r["first_bar_on_or_after"], r["result"])
# silently skipped: event on the first bar
print("P9 event on first bar -> output len:", len(event_drop_tests(bars, [ev(bars[0].session, 11, 10)], ca)))
# derived-session asymmetry and existential rule
print("P10 basis_from_tests one DROP_SEEN + one INCONCLUSIVE:", basis_from_tests({"status": "EMPIRICAL_EVENT_EVIDENCE"}, [{"result": "DROP_SEEN"}, {"result": "INCONCLUSIVE"}]))
for q in ["One bonus share for every ten held", "1 bonus share for every 10 shares", "bonus 1:10", "10% bonus shares",
          "سهم مجاني لكل ١٠ أسهم", "distribution of 1 free share for every 4 shares held as of 16/12/2025"]:
    qn = norm_text(q)
    print("P11", repr(q), quote_numbers(qn), {x: value_in_quote(x, qn) for x in ("1", "10", "4", "2025")})
