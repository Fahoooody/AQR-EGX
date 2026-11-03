"""Source health: a state exists only if the recorded attempts support it, and it is computed as of a
chosen instant so a later failure cannot rewrite what we knew earlier. Synthetic bodies, no network.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.newsdoc import capture as cap
from egxlab.newsdoc import health as H
from egxlab.newsdoc.records import AttemptOutcome, FetchAttempt, SourceHealth, SourceState

CAIRO = timezone(timedelta(hours=2))
T0 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
PAGE = b"<html><body><p>Disclosure listing: 3 items published today.</p></body></html>"
WAF = b"<html><body>Request Rejected. Please contact your administrator and quote supportID: 4242</body></html>"
SHELL = b"<html><head><script>var n = 0;</script></head><body></body></html>"


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s
    s.close()


def _fetch(st, s, source_id, at, *, status=200, body=PAGE, error=None, headers=None, url=None):
    return cap.capture(s, st, source_id=source_id, url=url or f"https://example.invalid/{source_id}", body=body,
                       requested_at=at, run_id="run-1", status=status, error=error,
                       headers=headers or ({"content-type": "text/html"} if body else {}),
                       granted_by="synthetic test harness", retention_basis="synthetic test material")


def _health(s, source_id, as_of, **kw):
    return H.derive(s, source_id=source_id, as_of=as_of, origin=C.Origin.DEMO, **kw)


def test_no_attempts_is_unknown_and_never_a_quiet_healthy(home):
    st, s = home
    h = _health(s, "egx.beta", T0)
    assert h.state is SourceState.UNKNOWN and h.attempts == 0
    assert "absence of evidence is not health" in h.reason
    assert len(s.query(SourceHealth)) == 1
    with pytest.raises(ValueError, match="origin"):
        H.derive(s, source_id="egx.beta", as_of=T0)


def test_every_attempt_returning_content_is_the_only_thing_called_healthy(home):
    st, s = home
    for i in range(3):
        _fetch(st, s, "egx.beta", T0 + timedelta(hours=i))
    h = _health(s, "egx.beta", T0 + timedelta(hours=3))
    assert h.state is SourceState.HEALTHY
    assert h.attempts == 3 and h.by_outcome == {"CONTENT": 3}
    assert h.last_content_at == T0 + timedelta(hours=2)          # the third attempt; no response time was recorded
    assert len(h.basis_attempts) == 3 and all(b.startswith("fa_") for b in h.basis_attempts)
    again = _health(s, "egx.beta", T0 + timedelta(hours=3))
    assert again.health_id == h.health_id and len(s.query(SourceHealth)) == 1     # same evidence, same record


def test_a_waf_page_in_the_window_makes_the_source_degraded_not_healthy(home):
    st, s = home
    _fetch(st, s, "egx.beta", T0)
    _fetch(st, s, "egx.beta", T0 + timedelta(hours=1), body=WAF)
    h = _health(s, "egx.beta", T0 + timedelta(hours=2))
    assert h.state is SourceState.DEGRADED
    assert h.by_outcome == {"CHALLENGE": 1, "CONTENT": 1}
    assert "latest failure CHALLENGE" in h.reason
    assert _fetch(st, s, "egx.beta", T0 + timedelta(hours=3)).outcome is AttemptOutcome.CONTENT
    assert _health(s, "egx.beta", T0 + timedelta(hours=4)).state is SourceState.DEGRADED


@pytest.mark.parametrize("body,status,error,expected", [
    (WAF, 200, None, "CHALLENGE"),
    (b"", None, "robots_disallowed: path excluded by robots.txt", "ROBOTS_DISALLOWED"),
    (PAGE, 403, None, "HTTP_ERROR"),
], ids=["waf-200", "robots", "forbidden"])
def test_refused_access_is_blocked_and_says_what_it_does_not_claim(home, body, status, error, expected):
    st, s = home
    res = _fetch(st, s, "cib.portal", T0, body=body, status=status, error=error)
    assert res.outcome.value == expected
    h = _health(s, "cib.portal", T0 + timedelta(hours=1))
    assert h.state is SourceState.BLOCKED and h.last_content_at is None
    assert "no usable content arrived; the source refused us" in h.reason


def test_an_empty_template_window_is_degraded_because_empty_is_not_working(home):
    st, s = home
    _fetch(st, s, "egx.beta", T0, body=SHELL)
    _fetch(st, s, "egx.beta", T0 + timedelta(hours=1), body=SHELL)
    h = _health(s, "egx.beta", T0 + timedelta(hours=2))
    assert h.state is SourceState.DEGRADED
    assert "may mean nothing was published" in h.reason and "not evidence of a working feed" in h.reason


def test_a_source_that_stopped_publishing_goes_stale_only_once_the_window_is_old_enough(home):
    st, s = home
    _fetch(st, s, "egx.beta", T0)
    _fetch(st, s, "egx.beta", T0 + timedelta(days=9), body=b"", status=None, error="timeout: read timed out")
    soon = _health(s, "egx.beta", T0 + timedelta(hours=12))
    assert soon.state is SourceState.HEALTHY                      # one clean attempt, nothing overdue yet
    late = _health(s, "egx.beta", T0 + timedelta(days=10))
    assert late.state is SourceState.STALE
    assert "stale after" in late.reason and "TIMEOUT" in late.reason


def test_an_attempt_recorded_after_the_instant_is_invisible_to_the_verdict(home):
    st, s = home
    _fetch(st, s, "egx.beta", T0 + timedelta(days=1), body=WAF)
    before = _health(s, "egx.beta", T0)
    assert before.state is SourceState.UNKNOWN and before.attempts == 0
    after = _health(s, "egx.beta", T0 + timedelta(days=2))
    assert after.state is SourceState.BLOCKED and after.attempts == 1
    # the earlier verdict is still the earlier verdict: re-deriving it does not absorb the new failure
    assert _health(s, "egx.beta", T0).state is SourceState.UNKNOWN


def test_one_source_s_failure_does_not_spread_to_another(home):
    st, s = home
    _fetch(st, s, "egx.beta", T0, body=WAF)
    _fetch(st, s, "mubasher.info", T0, body=PAGE)
    assert _health(s, "egx.beta", T0 + timedelta(hours=1)).state is SourceState.BLOCKED
    ok = _health(s, "mubasher.info", T0 + timedelta(hours=1))
    assert ok.state is SourceState.HEALTHY and ok.attempts == 1


def test_health_rows_are_append_only_and_ask_as_of_returns_only_what_was_known(home):
    st, s = home
    _fetch(st, s, "egx.beta", T0)
    early = _health(s, "egx.beta", T0 + timedelta(hours=1))
    _fetch(st, s, "egx.beta", T0 + timedelta(days=2), body=b"", status=None, error="transport_error: tls reset")
    late = _health(s, "egx.beta", T0 + timedelta(days=3))
    assert early.state is SourceState.HEALTHY and late.state is SourceState.DEGRADED
    assert len(s.query(SourceHealth)) == 2
    assert H.latest(s, "egx.beta", as_of=T0 + timedelta(hours=6)).health_id == early.health_id
    assert H.latest(s, "egx.beta", as_of=T0 + timedelta(days=4)).health_id == late.health_id
    assert H.latest(s, "egx.beta", as_of=T0) is None
    tampered = early.model_copy(update={"state": SourceState.BLOCKED})
    with pytest.raises(Exception, match="different content"):
        s.put(tampered, id_field="health_id", as_of=early.as_of.date())


def test_snapshot_reports_a_registered_source_we_have_never_tried_instead_of_dropping_it(home):
    st, s = home
    _fetch(st, s, "egx.beta", T0)
    rows = H.snapshot(s, as_of=T0 + timedelta(hours=1),
                      source_ids=["egx.beta", "fra.portal"], coverage_notes={"fra.portal": "no attempt made from this machine"},
                      origin=C.Origin.DEMO)
    by_id = {r.source_id: r for r in rows}
    assert by_id["egx.beta"].state is SourceState.HEALTHY
    assert by_id["fra.portal"].state is SourceState.UNKNOWN
    assert by_id["fra.portal"].coverage_note == "no attempt made from this machine"
    assert len(s.query(SourceHealth)) == 2


def test_snapshot_defaults_to_every_source_that_has_attempts(home):
    st, s = home
    _fetch(st, s, "egx.beta", T0)
    _fetch(st, s, "cib.portal", T0, body=WAF)
    rows = H.snapshot(s, as_of=T0 + timedelta(hours=1), origin=C.Origin.DEMO)
    assert sorted(r.source_id for r in rows) == ["cib.portal", "egx.beta"]
    assert {r.state for r in rows} == {SourceState.HEALTHY, SourceState.BLOCKED}


def test_decide_is_pure_and_the_attempts_helper_honours_the_window(home):
    st, s = home
    for i in range(4):
        _fetch(st, s, "egx.beta", T0 + timedelta(days=i), body=(WAF if i == 3 else PAGE))
    window = [a.attempt_id for a in H.attempts_for(s, "egx.beta", as_of=T0 + timedelta(days=5),
                                                   window_from=T0 + timedelta(days=2))]
    assert len(window) == 2
    allrows = H.attempts_for(s, "egx.beta", as_of=T0 + timedelta(days=5))
    assert len(allrows) == 4 and [a.requested_at for a in allrows] == sorted(a.requested_at for a in allrows)
    assert H.decide([], as_of=T0)[0] is SourceState.UNKNOWN           # nothing => not healthy
    assert H.decide(allrows, as_of=T0 + timedelta(days=5))[0] is SourceState.DEGRADED   # content did arrive in the window
    assert H.decide(allrows[:1], as_of=T0)[0] is SourceState.HEALTHY
