import numpy as np, pytest
from engine.config import GOLD, NAS
from engine.data import store, related
from engine import news, trade as TR


def fake_m1(days=260, seed=1, price=2000.0, start="2022-01-03"):
    """Random walk for LOGIC tests only. Never used for any result."""
    rng = np.random.default_rng(seed)
    t0 = np.datetime64(start, "s").astype(np.int64)
    t = np.arange(t0, t0 + days * 86400, 60)
    from engine.timeutil import to_wall, NY
    w = to_wall(t, NY)
    m, dow = (w % 86400) // 60, (w // 86400 + 3) % 7
    open_ = ((m < 1020) | (m >= 1080)) & ~((dow == 4) & (m >= 1020)) & (dow != 5) & ~((dow == 6) & (m < 1080))
    t = t[open_]
    n = len(t)
    drift = np.repeat(rng.normal(0, 3e-6, n // 3000 + 1), 3000)[:n]
    c = price * np.exp(np.cumsum(rng.normal(0, 1.5e-4, n) + drift))
    o = np.r_[price, c[:-1]]
    e = np.abs(rng.normal(0, 1e-4, (2, n))) * price
    return dict(t=t, tc=t + 60, o=o, h=np.maximum(o, c) + e[0], l=np.minimum(o, c) - e[1], c=c,
                v=rng.poisson(60, n).astype(float), sp=np.full(n, 0.35))


@pytest.fixture(scope="session")
def fake():
    return fake_m1()


@pytest.fixture(scope="session", params=[GOLD, NAS])
def real(request):
    s = request.param
    if not store.path(s, "histdata").exists():
        pytest.skip("price history not downloaded")
    a, b = (np.datetime64(x, "s").astype(np.int64) for x in ("2019-06-01", "2021-03-01"))
    return s, store.load_m1(s, start=a, end=b), related.load(s, start=a, end=b)


@pytest.fixture(scope="session")
def ev():
    return news.times()


COST = {GOLD: TR.Cost(0.35, 0.05), NAS: TR.Cost(2.0, 0.75)}
