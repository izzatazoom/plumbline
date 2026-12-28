"""Causal building blocks. Value at index i uses only candles 0..i, all closed.

Everything either uses a finite window or forgets its start quickly, so the live engine (which loads a
recent slice) gets the same answer as the backtest (which loads years).
"""
import numpy as np
from numba import njit

NA = np.int8(9)  # "unavailable"


@njit(cache=True)
def ema(x, n):
    a, out, e, k = 2.0 / (n + 1), np.full(len(x), np.nan), 0.0, 0
    for i in range(len(x)):
        if np.isnan(x[i]):
            continue
        e = x[i] if k == 0 else e + a * (x[i] - e)
        k += 1
        if k >= n:
            out[i] = e
    return out


@njit(cache=True)
def sma(x, n):
    out = np.full(len(x), np.nan)
    for i in range(n - 1, len(x)):   # summed fresh each time so the result never depends on where history starts
        s = 0.0
        for j in range(i - n + 1, i + 1):
            s += x[j]
        out[i] = s / n
    return out


@njit(cache=True)
def atr(h, l, c, n):
    out, e = np.full(len(c), np.nan), 0.0
    for i in range(len(c)):
        tr = h[i] - l[i] if i == 0 else max(h[i], c[i - 1]) - min(l[i], c[i - 1])
        e = tr if i == 0 else e + (tr - e) / n
        if i >= n:
            out[i] = e
    return out


@njit(cache=True)
def rsi(c, n):
    out, u, d = np.full(len(c), np.nan), 0.0, 0.0
    for i in range(1, len(c)):
        x = c[i] - c[i - 1]
        u += (max(x, 0.0) - u) / n
        d += (max(-x, 0.0) - d) / n
        if i >= n:
            out[i] = 50.0 if u + d == 0 else 100.0 * u / (u + d)
    return out


@njit(cache=True)
def adx(h, l, c, n):
    m = len(c)
    out, dirn = np.full(m, np.nan), np.zeros(m)
    tr = p = q = a = 0.0
    for i in range(1, m):
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        t = max(h[i], c[i - 1]) - min(l[i], c[i - 1])
        tr += (t - tr) / n
        p += ((up if up > dn and up > 0 else 0.0) - p) / n
        q += ((dn if dn > up and dn > 0 else 0.0) - q) / n
        s = p + q
        dx = 100.0 * abs(p - q) / s if s > 0 else 0.0
        a += (dx - a) / n
        if i >= 3 * n:
            out[i] = a
            dirn[i] = np.sign(p - q)
    return out, dirn


@njit(cache=True)
def efficiency(c, n):
    out = np.full(len(c), np.nan)
    for i in range(n, len(c)):
        s = 0.0
        for j in range(i - n + 1, i + 1):
            s += abs(c[j] - c[j - 1])
        out[i] = abs(c[i] - c[i - n]) / s if s > 0 else 0.0
    return out


@njit(cache=True)
def stoch(h, l, c, n):
    k = np.full(len(c), np.nan)
    for i in range(n + 2, len(c)):
        s = 0.0
        for g in range(3):
            hh, ll = -np.inf, np.inf
            for j in range(i - g - n + 1, i - g + 1):
                hh, ll = max(hh, h[j]), min(ll, l[j])
            s += (c[i - g] - ll) / (hh - ll) if hh > ll else 0.5
        k[i] = 100.0 * s / 3
    return k


@njit(cache=True)
def swings(h, l, k):
    """Last two swing highs/lows known at each candle. A swing at j is only known at j + k."""
    n = len(h)
    H1 = np.full(n, -1, np.int64)
    H2 = np.full(n, -1, np.int64)
    L1 = np.full(n, -1, np.int64)
    L2 = np.full(n, -1, np.int64)
    a = b = c = d = -1
    for i in range(n):
        j = i - k
        if j >= k:
            top = bot = True
            for g in range(j - k, j + k + 1):
                if g == j:
                    continue
                if h[g] > h[j] or (h[g] == h[j] and g < j):
                    top = False
                if l[g] < l[j] or (l[g] == l[j] and g < j):
                    bot = False
            if top:
                b, a = a, j
            if bot:
                d, c = c, j
        H1[i], H2[i], L1[i], L2[i] = a, b, c, d
    return H1, H2, L1, L2


@njit(cache=True)
def structure(o, h, l, c, H1, L1, look):
    """Break of structure / change of character, plus the order block that launched each break.

    brk[i]: +1/-1 on the candle that closed beyond the last confirmed swing. trend[i]: direction of the last break.
    kind[i]: 1 = continuation (BOS), 2 = reversal (CHoCH). ref[i]: the swing candle that was broken.
    ob_*: most recent still-valid order block for each side (-1 when none).
    """
    n = len(c)
    brk = np.zeros(n, np.int8)
    trend = np.zeros(n, np.int8)
    kind = np.zeros(n, np.int8)
    last, ref = np.full(n, -1, np.int64), np.full(n, -1, np.int64)
    ob_b, ob_s = np.full(n, -1, np.int64), np.full(n, -1, np.int64)
    ob_bk, ob_sk = np.full(n, -1, np.int64), np.full(n, -1, np.int64)
    tr, li, rf, kd = 0, -1, -1, 0
    ub = us = -1          # swings already broken
    bz = sz = bk = sk = -1
    for i in range(n):
        if bz >= 0 and (c[i] < l[bz] or i - bk > 300):
            bz = -1
        if sz >= 0 and (c[i] > h[sz] or i - sk > 300):
            sz = -1
        a, d = H1[i], L1[i]
        if a >= 0 and a != ub and c[i] > h[a]:
            ub = a
            brk[i], kd = 1, (1 if tr == 1 else 2)
            tr, li, rf = 1, i, a
            for j in range(i - 1, max(i - look, 0) - 1, -1):
                if c[j] < o[j]:
                    bz, bk = j, i
                    break
        elif d >= 0 and d != us and c[i] < l[d]:
            us = d
            brk[i], kd = -1, (1 if tr == -1 else 2)
            tr, li, rf = -1, i, d
            for j in range(i - 1, max(i - look, 0) - 1, -1):
                if c[j] > o[j]:
                    sz, sk = j, i
                    break
        trend[i], last[i], ref[i], kind[i] = tr, li, rf, kd
        ob_b[i], ob_s[i], ob_bk[i], ob_sk[i] = bz, sz, bk, sk
    return brk, trend, kind, last, ref, ob_b, ob_s, ob_bk, ob_sk


@njit(cache=True)
def gaps(h, l, c, a, frac, life):
    """Most recent open fair value gap per side; index of the candle that completed it, or -1."""
    n = len(c)
    B, S = np.full(n, -1, np.int64), np.full(n, -1, np.int64)
    b = s = -1
    for i in range(2, n):
        if b >= 0 and (c[i] < h[b - 2] or i - b > life):
            b = -1
        if s >= 0 and (c[i] > l[s - 2] or i - s > life):
            s = -1
        if not np.isnan(a[i]):
            if l[i] - h[i - 2] > frac * a[i]:
                b = i
            if l[i - 2] - h[i] > frac * a[i]:
                s = i
        B[i], S[i] = b, s
    return B, S


@njit(cache=True)
def retest(o, h, l, c, zi, born, up, lo_off, hi_off, lo_src, hi_src, keep):
    """Vote when price returned into a zone and closed back out of it in the zone's direction, for `keep` candles."""
    n = len(c)
    out, at = np.zeros(n, np.int8), np.full(n, -1, np.int64)
    z0 = t0 = -1
    for i in range(n):
        z = zi[i]
        if z >= 0 and i > born[i]:
            bot, top = lo_src[z + lo_off], hi_src[z + hi_off]
            if up and l[i] <= top and c[i] > o[i] and c[i] > (bot + top) / 2:
                z0, t0 = z, i
            if (not up) and h[i] >= bot and c[i] < o[i] and c[i] < (bot + top) / 2:
                z0, t0 = z, i
        if t0 >= 0 and i - t0 < keep and z == z0:
            out[i] = 1 if up else -1
            at[i] = z0
    return out, at


@njit(cache=True)
def sweep(h, l, c, hi, lo, keep):
    """Price pokes through a known level and closes back inside: +1 after a low is swept, -1 after a high."""
    n = len(c)
    out, at = np.zeros(n, np.int8), np.full(n, -1, np.int64)
    d, t0, lv = 0, -1, 0.0
    for i in range(1, n):
        # levels are those known before this candle opened
        if not np.isnan(lo[i - 1]) and l[i] < lo[i - 1] and c[i] > lo[i - 1]:
            d, t0, lv = 1, i, lo[i - 1]
        elif not np.isnan(hi[i - 1]) and h[i] > hi[i - 1] and c[i] < hi[i - 1]:
            d, t0, lv = -1, i, hi[i - 1]
        elif d == 1 and c[i] < lv or d == -1 and c[i] > lv:
            d = 0
        if d != 0 and i - t0 < keep:
            out[i], at[i] = d, t0
    return out, at


@njit(cache=True)
def day_vwap(day, h, l, c, v):
    n = len(c)
    out = np.full(n, np.nan)
    pv = vv = 0.0
    for i in range(n):
        if i == 0 or day[i] != day[i - 1]:
            pv = vv = 0.0
        if not np.isnan(v[i]):
            pv += (h[i] + l[i] + c[i]) / 3 * v[i]
            vv += v[i]
        if vv > 0:
            out[i] = pv / vv
    return out


@njit(cache=True)
def rel_volume(slot, v, nslot, n):
    """Tick volume against the average for the same time of day over the last n days (this candle excluded)."""
    buf, cnt = np.zeros((nslot, n)), np.zeros(nslot, np.int64)
    out = np.full(len(v), np.nan)
    for i in range(len(v)):
        if np.isnan(v[i]):
            continue
        s = slot[i]
        if cnt[s] >= n:
            m = 0.0
            for j in range(n):
                m += buf[s, (cnt[s] + j) % n]
            if m > 0:
                out[i] = v[i] / (m / n)
        buf[s, cnt[s] % n] = v[i]
        cnt[s] += 1
    return out


@njit(cache=True)
def value_area(day, h, l, c, v, bins):
    """Yesterday's volume profile: value-area high/low (70% of tick volume) and point of control."""
    n = len(c)
    VH, VL, PC = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    s, a, b, p = 0, np.nan, np.nan, np.nan
    for i in range(n + 1):
        if i == n or (i > 0 and day[i] != day[i - 1]):
            hi, lo, tot = -np.inf, np.inf, 0.0
            for j in range(s, i):
                hi, lo = max(hi, h[j]), min(lo, l[j])
                if not np.isnan(v[j]):
                    tot += v[j]
            a = b = p = np.nan
            if tot > 0 and hi > lo and i - s >= 4:
                w, q = (hi - lo) / bins, np.zeros(bins)
                for j in range(s, i):
                    if not np.isnan(v[j]):
                        q[min(int(((h[j] + l[j] + c[j]) / 3 - lo) / w), bins - 1)] += v[j]
                k = int(np.argmax(q))
                x = y = k
                got = q[k]
                while got < 0.7 * tot and (x > 0 or y < bins - 1):
                    ql = q[x - 1] if x > 0 else -1.0
                    qh = q[y + 1] if y < bins - 1 else -1.0
                    if qh >= ql:
                        y += 1
                        got += q[y]
                    else:
                        x -= 1
                        got += q[x]
                a, b, p = lo + w * (y + 1), lo + w * x, lo + w * (k + 0.5)
            s = i
        if i < n:
            VH[i], VL[i], PC[i] = a, b, p
    return VH, VL, PC


@njit(cache=True)
def opening_range(sid, start, tc, h, l, minutes):
    """High/low of the first `minutes` of each session. Known only once that time has fully passed."""
    n = len(h)
    H, L = np.full(n, np.nan), np.full(n, np.nan)
    a, b, cur, ok = -np.inf, np.inf, -1, False
    for i in range(n):
        if sid[i] < 0:
            cur = -1
            continue
        if sid[i] != cur:
            cur, a, b, ok = sid[i], -np.inf, np.inf, False
        lim = start[i] + minutes * 60
        if tc[i] <= lim:
            a, b = max(a, h[i]), min(b, l[i])
            ok = tc[i] == lim
        elif ok or (a > -np.inf):
            H[i], L[i] = a, b
    return H, L


@njit(cache=True)
def last_session_range(sid, kind, h, l):
    """High/low of the most recently finished session (any), by the candle after it ended."""
    n = len(h)
    H, L, K = np.full(n, np.nan), np.full(n, np.nan), np.full(n, -1, np.int64)
    a, b, cur, ck = np.nan, np.nan, -1, -1
    ph, pl, pk = np.nan, np.nan, -1
    for i in range(n):
        if sid[i] != cur:
            if cur >= 0:
                ph, pl, pk = a, b, ck
            cur, ck = sid[i], kind[i]
            a, b = -np.inf, np.inf
        if cur >= 0:
            a, b = max(a, h[i]), min(b, l[i])
        H[i], L[i], K[i] = ph, pl, pk
    return H, L, K


@njit(cache=True)
def noise_area(day, slot, o, c, active, nslot, n):
    """Zarattini-style noise band: how far price normally strays from the New York open by this time of day."""
    buf, cnt = np.zeros((nslot, n)), np.zeros(nslot, np.int64)
    m = len(c)
    U, D = np.full(m, np.nan), np.full(m, np.nan)
    op, cur = np.nan, -1
    for i in range(m):
        if not active[i]:
            continue
        if day[i] != cur:
            cur, op = day[i], o[i]
        s = slot[i]
        if cnt[s] >= n:
            x = 0.0
            for j in range(n):
                x += buf[s, (cnt[s] + j) % n]
            x /= n
            U[i], D[i] = op * (1 + x), op * (1 - x)
        buf[s, cnt[s] % n] = abs(c[i] / op - 1)
        cnt[s] += 1
    return U, D


def asof(close_times, values, now):
    """Newest value whose candle had already closed at `now`; NaN when there is none."""
    k = np.searchsorted(close_times, now, side="right") - 1
    v = np.asarray(values, float)
    out = np.full(len(now), np.nan)
    ok = k >= 0
    out[ok] = v[k[ok]]
    return out


def asof_index(close_times, now):
    return np.searchsorted(close_times, now, side="right") - 1
