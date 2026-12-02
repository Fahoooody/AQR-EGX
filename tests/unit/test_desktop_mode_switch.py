from argparse import Namespace
from uuid import uuid4

import pytest

from egxlab import cli
from egxlab.config import Settings
from egxlab.db.store import Store
from egxlab.ops import demo


def test_desktop_demo_does_not_reseed_or_delete_existing_homes(tmp_path, monkeypatch):
    settings = Settings(home=tmp_path / "demo")
    real = tmp_path / "real"
    real.mkdir()
    (real / "keep.txt").write_text("recorded", encoding="utf-8")

    def build(staged, *, fresh):
        assert staged.home != settings.home
        assert not fresh
        return Store.open(staged.db_path)

    def replay(store, staged, *, replay_sessions):
        assert replay_sessions == 3
        staged.reports_dir.mkdir(parents=True)
        (staged.reports_dir / "seeded.txt").write_text("fictional", encoding="utf-8")

    monkeypatch.setattr(demo, "build", build)
    monkeypatch.setattr(demo, "replay", replay)
    demo.initialize_desktop(settings)
    assert settings.db_path.is_file()
    assert (settings.reports_dir / "seeded.txt").read_text(encoding="utf-8") == "fictional"
    (settings.home / "keep.txt").write_text("my demo", encoding="utf-8")
    demo.initialize_desktop(settings)
    assert (settings.home / "keep.txt").read_text(encoding="utf-8") == "my demo"
    assert (real / "keep.txt").read_text(encoding="utf-8") == "recorded"

    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "keep.txt").write_text("unrelated", encoding="utf-8")
    with pytest.raises(ValueError, match="already exists"):
        demo.initialize_desktop(Settings(home=occupied))
    assert (occupied / "keep.txt").read_text(encoding="utf-8") == "unrelated"


def test_failed_desktop_seed_can_be_retried_without_a_partial_home(tmp_path, monkeypatch):
    settings = Settings(home=tmp_path / "demo")
    monkeypatch.setattr(demo, "build", lambda staged, **kw: Store.open(staged.db_path))

    def interrupted(*args, **kwargs):
        raise RuntimeError("interrupted seed")

    monkeypatch.setattr(demo, "replay", interrupted)
    with pytest.raises(RuntimeError, match="interrupted seed"):
        demo.initialize_desktop(settings)
    assert not settings.home.exists()

    monkeypatch.setattr(demo, "replay", lambda *args, **kwargs: None)
    demo.initialize_desktop(settings)
    assert settings.db_path.is_file()


@pytest.mark.parametrize("mode,other_home,linked_collector", [
    ("real", False, False),
    ("demo", True, False),
    ("demo", False, True),
])
def test_desktop_demo_refuses_a_wrong_home_or_real_sources(tmp_path, monkeypatch, mode, other_home, linked_collector):
    demo_home = tmp_path / "demo"
    active_home = tmp_path / "real" if other_home else demo_home
    monkeypatch.setenv("AQR_DESKTOP_LAUNCH_ID", uuid4().hex)
    monkeypatch.setenv("AQR_DESKTOP_DEMO_HOME", str(demo_home))
    monkeypatch.setattr(cli, "_settings", lambda a: Settings(home=active_home, mode=mode))
    args = Namespace(home=str(active_home), collector_root=str(tmp_path / "collector") if linked_collector else None)
    with pytest.raises(SystemExit, match="its own home without Real data"):
        cli.cmd_app(args)
    assert not active_home.exists()
