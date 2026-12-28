"""Lessons: old data alone never becomes an idea, live data must agree, and every finished setup gets a review."""
import numpy as np
from engine import lessons as L


def rows(n, good, bad, unseen=None, seed=3, regime=(0, 1)):
    g = np.random.default_rng(seed)
    out = []
    for i in range(n):
        k = regime[i % 2]
        out.append(dict(grade="B", session=1, regime=k, dir=1 if (i // 2) % 2 else -1, votes=[1, 1, 1, 0, 9, 9], status="closed",
                        r=float((good if k == 0 else bad) + g.normal(0, 1)), unseen=int(i > n * 0.8) if unseen is None else unseen))
    return out


find = lambda s, n: next(x for x in s if x["name"] == n)


def test_past_alone_is_only_watched():
    assert find(L.study(rows(600, 0.4, -0.3), []), "Sideways market")["state"] == "watching"


def test_live_must_agree_and_be_enough():
    past = rows(600, 0.4, -0.3)
    state = lambda live: find(L.study(past, live), "Sideways market")["state"]
    assert state(rows(40, 0.8, -0.8, 1)) == "watching"         # too few
    assert state(rows(80, 0.8, -0.8, 1)) == "idea"
    assert state(rows(80, -0.8, 0.8, 1)) == "watching"         # live disagrees


def test_noise_and_flips_teach_nothing():
    assert find(L.study(rows(600, 0.0, 0.0), []), "Sideways market")["state"] == "nothing"
    flip = rows(600, 0.9, -0.9, 0) + rows(200, -0.4, 0.4, 1)
    assert find(L.study(flip, []), "Sideways market")["state"] == "nothing"


def test_open_and_skipped_setups_do_not_count():
    x = rows(600, 0.4, -0.3)
    assert L.study(x + [dict(x[0], status=s, r=None) for s in ("open", "expired")], []) == L.study(x, [])


def test_every_result_gets_words():
    lose = lambda x, m1: dict(text="why it lost")
    f = lambda **k: L.review(dict(status="closed", r=0.0, best=0.4) | k, None, lose)
    assert f(status="loss", r=-1.0) == "why it lost" and "2.0R" in f(status="win", r=2.0, best=2.1) and "level" in f() and "no trade" in f(status="expired", r=None)
