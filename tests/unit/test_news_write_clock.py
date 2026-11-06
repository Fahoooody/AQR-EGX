"""The write clock itself: the instant production reads, the bound it sets, and the edge of the test pin.

The suite's news tests run against a pinned clock (``tests/conftest.py``), which is what lets a synthetic history
be bounded by the test's own calendar rather than by today's date. That pin has two costs the review named
(G3-1), and both are paid here rather than in the pinned suites: nothing ever ran the real
``records.write_clock()``, so a production stamp that stopped working (W1: the function returns ``None``) or froze
at an old date (W2) survived every control; and the pin applied to every test in the repository, which pulled
``newsdoc`` into suites that never touch it.

Everything here is synthetic material in a temporary home. The real-clock tests assert against windows —
``C.utcnow()`` read before and after the write — never an exact instant and never a sleep, because the only thing
a real clock lets a test know is that the write happened between two readings of it.
"""
from __future__ import annotations

import ast
import inspect
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab import library as L
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.newsdoc import capture as cap
from egxlab.newsdoc import export as X
from egxlab.newsdoc import intake as I
from egxlab.newsdoc import records
from egxlab.newsdoc.records import AttemptOutcome, FetchAttempt
from tests.conftest import NEWS_TEST_PREFIX, WRITE_EPOCH, Unpinned, is_news_test

CAIRO = timezone(timedelta(hours=2))
T0 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
URL = "https://example.invalid/bulletin/1"
KEY = "egx-bulletin-clock"
GRANT = dict(granted_by="synthetic test harness", retention_basis="synthetic test material")

PAGE_A = b"<html><body><h1>Q1 results</h1><p>Net profit was EGP 1,234 million.</p></body></html>"
PAGE_B = b"<html><body><h1>Q1 results (corrected)</h1><p>Net profit was EGP 1,254 million.</p></body></html>"

# What a test module has to contain before it is a news test, and therefore before the pin may be installed for it.
NEEDLE = re.compile(r"newsdoc|newsdelivery")


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s
    s.close()


def deliver(st, s, body, *, at, predecessor=None, reason=None, key=KEY, url=URL):
    """One promotable delivery, declared as arriving whenever the test says and claimed against the chain.

    The declared instants are deliberately in the past while the writes land today, because that is the only
    arrangement in which a view is bounded by the write clock rather than by what the delivery said:
    ``usable_at`` is the later of the two, so an old page handed over now is a row this system has *just* learned
    about. A revision names the version it revises (``expected_predecessor``), since no clock a caller declares
    authorises moving a document, and gives the reason the library asks a restatement for.
    """
    kw = dict(GRANT)
    if predecessor:
        kw["expected_predecessor"] = predecessor
    if reason:
        kw["revision_reason"] = reason
    return cap.capture(s, st, source_id="fixture:egx-beta", url=url, body=body, requested_at=at,
                       responded_at=at + timedelta(seconds=2), run_id="run-clock", status=200,
                       headers={"content-type": "text/html"}, doc_key=key, **kw)


def row(at: datetime, *, outcome: AttemptOutcome = AttemptOutcome.ROBOTS_DISALLOWED) -> FetchAttempt:
    """An attempt row built by hand, with no persistence instant — the shape ``record_attempt`` is asked about."""
    return FetchAttempt(attempt_id=FetchAttempt.make_id(source_id="fixture:egx-beta", url=URL, requested_at=at,
                                                        content_sha=None),
                        run_id="run-clock", source_id="fixture:egx-beta", origin=C.Origin.DEMO, url=URL,
                        requested_at=at, outcome=outcome)


# --------------------------------------------------------------------- the clock production actually reads
def test_the_write_clock_production_reads_reports_the_instant_this_system_is_writing(home, clock):
    """W1 and W2 at their source: the function itself, with nothing pinned underneath it.

    A pin cannot prove the thing a pin replaces, so this test hands the clock back and asks what it says. It has
    to be an aware UTC instant lying between two readings of ``C.utcnow()`` — W1 fails the comparison outright,
    W2 fails the lower bound — and it has to move forward between two calls, because a clock that reports one
    frozen instant bounds nothing.
    """
    st, s = home
    before = C.utcnow()
    reported = clock.production()
    after = C.utcnow()

    assert clock.real is True and reported == clock.now
    assert reported.tzinfo is not None and reported.utcoffset() == timedelta(0)
    assert before <= reported <= after, f"the write clock reported {reported}, outside {before}..{after}"

    again = records.write_clock()
    assert again >= reported, "two reads of the production clock do not go backwards"
    assert again <= C.utcnow()

    assert clock.epoch() == WRITE_EPOCH and clock.real is False
    assert records.write_clock() == WRITE_EPOCH, "the pin is back on, so the rest of the suite is not at today's mercy"


def test_a_historic_delivery_written_under_the_real_clock_is_bounded_by_that_write(home, clock):
    """The bound, on the production clock: a page dated 2026-11-03 handed over today is not on the record yet.

    This is the case a pin cannot show at all. Under the pin the write instant is 1970, so the declared instant
    always dominates and every cutoff behaves as though the clock never existed; hand the clock back and the
    write is the later of the two, which is exactly the promise ``usable_from`` makes. A stamp that went missing
    (W1) or froze at an old date (W2) leaves the row bounded only by its declared 2026-11-03 date, so it appears
    in a view taken *at that declared instant* — a view this system, having written the page today, must keep
    empty. The windows around the write are asserted where an order is the question, and never as a cutoff.
    """
    st, s = home
    before = C.utcnow()
    clock.production()
    res = deliver(st, s, PAGE_A, at=T0)
    after = C.utcnow()

    assert res.version is not None and res.attempt.persisted_at is not None
    assert before <= res.attempt.persisted_at <= after, "the writer read the system's own clock, not the delivery's"
    assert res.attempt.usable_at == res.attempt.persisted_at, "today's write, not the declared date, is the first view"
    assert X.snapshot(s, T0)["counts"]["documents"] == 0, \
        "the page's own declared instant is not the bound: the write landed after it, on the clock this system read"
    assert X.snapshot(s, after)["counts"]["documents"] == 1, "and a view taken after the write can show it"
    # The cutoff is the declared instant, not ``before``. A real clock advances in ticks (Windows: milliseconds), so
    # a write can land on the same tick as the reading taken just before it; a test that demanded absence at
    # ``before`` would then pass or fail on scheduler luck — a sleep would only hide that, not fix it. Absence at
    # T0 is determinate, and still fails both mutants: with no stamp, or a stamp frozen at 1970, the row is bounded
    # only by T0 itself and would appear in the view taken there.


def test_the_order_the_writes_happened_in_is_the_order_the_views_show_under_the_real_clock(home, clock):
    """Ordering under the real clock, with the declared order pointed the other way on purpose.

    The second delivery declares an *earlier* instant than the first and names the version it revises, so the
    chain authorises it while every clock the caller declares says it came first. What decides the history is the
    order this system wrote in: non-decreasing ``persisted_at``, non-decreasing ``usable_at``, versions recorded
    in that order. Both mutants invert what a view sees — with no stamp, or a stamp frozen behind the declared
    dates, the second delivery reads as the older row and a view at its own declared instant already holds it.
    """
    st, s = home
    clock.production()
    first = deliver(st, s, PAGE_A, at=T0)
    head = L.versions(s, KEY)[0]
    second = deliver(st, s, PAGE_B, at=T0 - timedelta(hours=1), predecessor=head.version_id,
                     reason="the corrected bulletin supersedes the first")

    assert second.version.version == 2, "a claimed revision registers whatever its declared instant says"
    assert first.attempt.requested_at > second.attempt.requested_at, "the declared order really is the reverse"
    rows = {a.attempt_id: a for a in s.query(FetchAttempt)}
    a1, a2 = rows[first.attempt.attempt_id], rows[second.attempt.attempt_id]
    assert a1.persisted_at is not None and a2.persisted_at is not None
    assert a1.persisted_at <= a2.persisted_at, "the writes happened in this order"
    assert a1.usable_at <= a2.usable_at, "and that is the order a view has to place them in"

    vs = L.versions(s, KEY)
    assert [v.version for v in vs] == [1, 2]
    assert vs[0].recorded_at <= vs[1].recorded_at
    assert X.snapshot(s, second.attempt.requested_at)["counts"]["documents"] == 0, \
        "no document existed at either declared instant; both arrived with the writes"


# --------------------------------------------------------------------- the one public row writer (G3-3)
def test_the_row_writer_stamps_a_row_that_arrives_without_an_instant(home, clock):
    """``record_attempt`` is the row underneath ``capture``, and an omission must not become an unbounded row.

    No delivery entry point takes a persistence parameter, so nothing a normal caller reaches can bring its own
    write instant; this writer is reached only by code that is *being* the writer, which is why it reads the clock
    for a row that arrived without one rather than writing a row no cutoff can bound. Under the deliberately
    unstamped fixture state — a store from before the field existed — there is no clock to read, and the row stays
    exactly as it came: that is the population ``persistence.unbounded`` counts, and inventing an instant for it
    would be the same overclaim in a different coat.
    """
    st, s = home
    before = C.utcnow()
    clock.production()
    fresh = row(T0)
    assert fresh.persisted_at is None
    assert cap.record_attempt(s, fresh) is True
    held = s.get(FetchAttempt, fresh.attempt_id)
    assert before <= held.persisted_at <= C.utcnow(), "the writer supplied the instant the caller left out"
    assert held.usable_at == held.persisted_at, "and the view is bound by it, not by the date on the page"

    clock.unstamped()
    legacy = row(T0 - timedelta(days=1))
    cap.record_attempt(s, legacy)
    assert s.get(FetchAttempt, legacy.attempt_id).persisted_at is None, \
        "with no clock to read the row is written as it came, not stamped with a guess"


def test_no_delivery_entry_point_lets_a_caller_name_the_persistence_instant():
    """The public contract, checked rather than asserted in prose: no fetch or intake signature carries a clock.

    ``capture``, ``intake_file`` and ``intake_dir`` take the instants a source is said to have answered at, and
    nothing else; the persistence instant is read inside the writer. A parameter named for it appearing on any of
    these signatures would make the sentence in ``records.write_clock``'s docstring — "no writer takes it from a
    caller" — false on the route every caller uses, so this fails the moment someone adds one.
    """
    for fn in (cap.capture, I.intake_file, I.intake_dir):
        params = sorted(inspect.signature(fn).parameters)
        offending = [p for p in params if "persist" in p or "written" in p or "recorded" in p]
        assert offending == [], f"{fn.__qualname__} would let a caller bring its own write instant: {offending}"


# --------------------------------------------------------------------- the edge of the pin (owner condition 1)
def test_the_clock_pin_is_installed_for_news_tests_and_for_nobody_else():
    """The owner's first condition on ``tests/conftest.py``: the pin is a news-suite thing, not a suite thing.

    Three properties are read from the source, because none is visible from inside a single test run: the root
    conftest must not import ``newsdoc`` at module scope (that import is what pulled the package into every one of
    the 3,700 tests); no test module that reaches into newsdoc may sit outside the naming the fixture gates on; and
    nothing outside the package may import it at all, because a wired call site would be exercised by a suite this
    pin no longer touches — the indirect consumer the owner asked to be checked before narrowing. The runtime half is
    that a test which is not a news test is handed an object that refuses to move a clock it never patched, rather
    than a silent no-op that would leave a later news test believing it had a lever.
    """
    tests_dir = Path(__file__).resolve().parents[1]
    tree = ast.parse((tests_dir / "conftest.py").read_text(encoding="utf-8"))
    pulled = [f"{n.module}:{n.lineno}" for n in tree.body
              if isinstance(n, (ast.Import, ast.ImportFrom)) and _mentions_newsdoc(n)]
    assert pulled == [], f"the root conftest imports newsdoc at module scope: {pulled}"

    strays = []
    for file in sorted(tests_dir.rglob("*.py")):
        if file.name in ("conftest.py", "newsdelivery.py"):
            continue
        if NEEDLE.search(file.read_text(encoding="utf-8")) and not file.name.startswith(NEWS_TEST_PREFIX):
            strays.append(str(file.relative_to(tests_dir)))
    assert strays == [], f"test modules outside the {NEWS_TEST_PREFIX}* naming reach into newsdoc: {strays}"

    # The narrowing is only safe while nothing outside the package writes these rows from a code path a
    # differently-named suite exercises. Today `newsdoc` has no call site, so this is a tripwire, not a description.
    src_root = Path(cap.__file__).resolve().parents[2]      # …/src, with newsdoc at src/egxlab/newsdoc
    newsdoc_dir = src_root / "egxlab" / "newsdoc"
    wired = []
    for file in sorted(p for p in src_root.rglob("*.py") if newsdoc_dir not in p.parents):
        hits = [f"{file.relative_to(src_root)}:{n.lineno}" for n in ast.parse(file.read_text(encoding="utf-8")).body
                if isinstance(n, (ast.Import, ast.ImportFrom)) and _mentions_newsdoc(n)]
        wired.extend(hits)
    assert wired == [], (f"something outside newsdoc imports it, so its tests are not named {NEWS_TEST_PREFIX}* and "
                         f"this pin does not reach them: {wired}. Either name that suite accordingly or have it stamp "
                         "the rows it writes itself — do not widen this fixture back to the whole repository")

    assert is_news_test(f"tests/unit/{NEWS_TEST_PREFIX}capture.py::test_x")
    assert not is_news_test("tests/unit/test_registry_status_order.py::test_y")
    assert not is_news_test("tests/invariants/test_bars_asof_instants.py::test_z")

    unpinned = Unpinned()
    assert unpinned.real is True and unpinned.now is None, "no patch means the production clock is still the one running"
    for move, args in (("at", (WRITE_EPOCH,)), ("advance", (timedelta(hours=1),)),
                       ("unstamped", ()), ("epoch", ())):
        with pytest.raises(AssertionError, match="not named"):
            getattr(unpinned, move)(*args)
    assert unpinned.production() >= C.utcnow() - timedelta(minutes=5), "and the real clock is what it reports"


def test_a_news_test_that_parametrizes_clock_is_refused_at_collection():
    """The guard that makes condition 1 safe, driven over the three item shapes the hook actually sees.

    The autouse ``clock`` fixture is what bounds every synthetic news row. A test that parametrizes a parameter
    named ``clock`` is handed that value instead of the fixture, so the pin stops applying to precisely the test
    that believes it has one — a loss no assertion in that test can see. The hook therefore refuses it at
    collection. It must still leave the same parameter alone outside the news suite, where
    ``tests/invariants/test_bars_asof_instants.py`` uses the name for a bar-assembly clock, and it must not reach
    for a nodeid that the deselection path's stub items do not carry: the first version of this guard did exactly
    that and failed a suite test far from news.
    """
    from tests import conftest as root

    class Item:
        def __init__(self, *, nodeid=None, params=None, marks=()):
            self.marks = set(marks)
            if nodeid is not None:
                self.nodeid = nodeid
            if params is not None:
                self.callspec = type("CallSpec", (), {"params": params})()

        def get_closest_marker(self, name):
            return object() if name in self.marks else None

    class Hook:
        def __init__(self):
            self.reported = []

        def pytest_deselected(self, items):
            self.reported.extend(items)

    class Config:
        def __init__(self):
            self.hook = Hook()

        def getoption(self, name):
            return False

    with pytest.raises(pytest.UsageError, match="parametrizes 'clock'"):
        root.pytest_collection_modifyitems(
            Config(), [Item(nodeid=f"tests/unit/{NEWS_TEST_PREFIX}capture.py::t", params={"clock": "available"})])

    elsewhere = Item(nodeid="tests/invariants/test_bars_asof_instants.py::t", params={"clock": "available"})
    root.pytest_collection_modifyitems(Config(), [elsewhere])
    assert elsewhere.callspec.params == {"clock": "available"}, "a non-news test keeps the parameter it already means"

    bare = Item(marks=("live_data",))       # the deselection shape: no nodeid, no callspec, nothing to shadow
    items = [bare]
    root.pytest_collection_modifyitems(Config(), items)
    assert items == [], "the guard must not interrupt the deselection this hook also performs"


def _mentions_newsdoc(node: ast.AST) -> bool:
    if isinstance(node, ast.ImportFrom):
        return "newsdoc" in (node.module or "") or any("newsdoc" in (a.name or "") for a in node.names)
    if isinstance(node, ast.Import):
        return any("newsdoc" in (a.name or "") for a in node.names)
    return False
