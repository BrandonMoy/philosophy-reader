from pathlib import Path

import pytest

from philreader import config as cfg


def test_default_data_dir_uses_platformdirs(monkeypatch):
    calls = {}

    def fake_user_data_dir(appname, appauthor=None, roaming=False, **kw):
        calls["args"] = (appname, appauthor, roaming)
        return r"C:\Users\someone\AppData\Local\PhilosophyReader"

    monkeypatch.setattr(cfg.platformdirs, "user_data_dir", fake_user_data_dir)
    path = cfg.default_data_dir()
    assert calls["args"] == ("PhilosophyReader", False, False)
    assert path == Path(r"C:\Users\someone\AppData\Local\PhilosophyReader")


def test_config_paths(tmp_path):
    c = cfg.Config(data_dir=tmp_path)
    assert c.db_path == tmp_path / "app.db"
    assert c.originals_dir == tmp_path / "originals"
    assert c.pages_dir == tmp_path / "pages"
    assert c.port == cfg.DEFAULT_PORT == 8765
    assert c.host == "127.0.0.1"


def test_long_path_helper_prefix_only_over_240():
    short = Path("C:/short/path")
    assert cfg.long_path(short) == short
    long = Path("C:/" + "a" * 250)
    lp = cfg.long_path(long)
    assert str(lp).startswith("\\\\?\\")
    # Idempotent
    assert cfg.long_path(lp) == lp


def test_files_under_long_non_ascii_path(data_dir):
    assert "Phänomenologie des Geistes" in str(data_dir)
    assert " " in str(data_dir)
    assert len(str(data_dir)) > 260
    target = cfg.long_path(data_dir / "originals" / "Phänomenologie des Geistes.pdf")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"%PDF-1.4 test")
    assert target.read_bytes() == b"%PDF-1.4 test"
    c = cfg.Config(data_dir=data_dir)
    c.ensure_dirs()
    assert cfg.long_path(c.originals_dir).is_dir()
    assert cfg.long_path(c.pages_dir).is_dir()


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "::", "example.com"])
def test_non_loopback_bind_refused(host):
    with pytest.raises(ValueError):
        cfg.check_bind_host(host)


def test_loopback_bind_allowed():
    cfg.check_bind_host("127.0.0.1")
