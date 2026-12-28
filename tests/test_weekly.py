"""Weekend re-test: switch only when clearly better, keep a log, and be able to go back."""
import json
import numpy as np
import pytest
from engine import pipeline as P, weekly as W


class FakeLab:
    results = {}

    def __init__(self, symbol, tf, source, end):
        self.tc = np.arange(400, dtype=np.int64) * 3 * 86400 + 1_700_000_000

    def trades(self, p, lo, hi):
        r = np.array(FakeLab.results[p.stop_floor])
        return np.arange(len(r)), r


@pytest.fixture
def box(tmp_path, monkeypatch):
    base = json.loads((W.R.PRESETS / "NAS100.json").read_text())
    (tmp_path / "NAS100.json").write_text(json.dumps({**base, "stop_floor": 1.0, "verdict": "Weak"}))
    new = P.Preset(**{**base, "stop_floor": 2.0})
    monkeypatch.setattr(W.R, "PRESETS", tmp_path)
    monkeypatch.setattr(W, "OLD", tmp_path / "previous")
    monkeypatch.setattr(W, "LOG", tmp_path / "log.json")
    monkeypatch.setattr(W.R, "Lab", FakeLab)
    monkeypatch.setattr(W.R.store, "load_m1", lambda *a, **k: {"tc": np.array([1_800_000_000])})

    class Pool:
        def __init__(self, *a): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def map(self, f, jobs): return [("M15", new.to_json(), 1.0)]
    monkeypatch.setattr(W, "ProcessPoolExecutor", Pool)
    return tmp_path


GOOD, FLAT = [1.5, 0.8, -0.4, 1.2] * 15, [1.0, -1.0] * 20
now = lambda box: json.loads((box / "NAS100.json").read_text())


def test_switches_only_when_clearly_better_then_rolls_back(box):
    FakeLab.results = {1.0: FLAT, 2.0: GOOD}
    row = W.retest("NAS100", "histdata")
    assert row["switched"] and now(box)["stop_floor"] == 2.0
    assert now(box)["verdict"] == "Unproven"            # a new version must earn its label again
    W.rollback("NAS100")
    assert now(box)["stop_floor"] == 1.0 and now(box)["verdict"] == "Weak"
    assert len(json.loads((box / "log.json").read_text())) == 2


@pytest.mark.parametrize("new", [FLAT, GOOD[:12], [-0.2] * 40])
def test_keeps_current_when_not_clearly_better(box, new):
    FakeLab.results = {1.0: FLAT, 2.0: new}
    assert not W.retest("NAS100", "histdata")["switched"] and now(box)["stop_floor"] == 1.0


def test_never_switches_during_the_demo_test(box):
    FakeLab.results = {1.0: FLAT, 2.0: GOOD}
    row = W.retest("NAS100", "histdata", frozen=True)
    assert row["clearly_better"] and not row["switched"] and now(box)["stop_floor"] == 1.0
