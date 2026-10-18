import sys
sys.path.insert(0, r"C:/Users/mofah/Desktop/AQR-EGX/src")
exec(open("probe.py", encoding="utf-8").read().split("start = date(2025, 10, 1)")[0].split("here = Path")[0])
from pathlib import Path
from dataclasses import replace
here = Path(".")
ca = EgxCalendar.load(here / "cal_a.csv")
import math, random
def series(start, n, jumps, seed=1):
    random.seed(seed); d, p, out = start, 100.0, []
    while len(out) < n:
        if d.weekday() not in (4, 5):
            if d in jumps: p = p / jumps[d]
            p *= math.exp(random.gauss(0, 0.01)); out.append(StagedBar(d, f"{p:.4f}"))
        d += timedelta(days=1)
    return out
E = date(2025, 12, 17)
ev = lambda d, num, den: {"date": d.isoformat(), "numerator": num, "denominator": den}
bars = series(date(2025, 10, 1), 80, {E: 1.03 * 1.03})
print("Q1 two same-date keys 103/100 each, true move 1.0609:", [(t["result"], t["z_as_traded"], t["z_continuous"]) for t in event_drop_tests(bars, [ev(E, 103, 100), ev(E, 103, 100)], ca)])
bars2 = series(date(2025, 10, 1), 80, {E: 1.06})
print("Q2 one real 6% action entered twice under two keys (103/100 and 106/100):", [(t["event_ratio"], t["result"]) for t in event_drop_tests(bars2, [ev(E, 103, 100), ev(E, 106, 100)], ca)])
# stale bar on stated E: close carried forward, zero volume
b = series(date(2025, 10, 1), 80, {})
i = [k for k, x in enumerate(b) if x.session == E][0]
b[i] = replace(b[i], close=b[i-1].close, volume="0")
print("Q3 stale zero-volume bar on stated session, real action not visible:", event_drop_tests(b, [ev(E, 11, 10)], ca)[0]["result"])
