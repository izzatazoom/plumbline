"""Trading sessions, each defined in its own local time so daylight saving is handled."""
import numpy as np
from .timeutil import NY, LDN, TKY, to_wall, wall_to_utc, trading_day

ASIA, LONDON, NEWYORK = 0, 1, 2
NAMES = {ASIA: "Asia", LONDON: "London", NEWYORK: "New York", -1: "Between sessions"}
# local start / end in minutes after midnight
HOURS = {ASIA: (TKY, 9 * 60, 15 * 60), LONDON: (LDN, 8 * 60, 16 * 60 + 30), NEWYORK: (NY, 9 * 60 + 30, 16 * 60)}
FLAT_NY = 16 * 60 + 10      # every trade is closed by 16:10 New York: nothing is held overnight
LAST_ENTRY_NY = 15 * 60     # no new signals after 15:00 New York


def label(t):
    """Session of each moment. London hands over to New York when New York opens."""
    t = np.asarray(t, dtype=np.int64)
    out = np.full(len(t), -1, dtype=np.int64)
    for k in (ASIA, LONDON, NEWYORK):
        tz, a, b = HOURS[k]
        w = to_wall(t, tz)
        m, dow = (w % 86400) // 60, (w // 86400 + 3) % 7
        out[(m >= a) & (m < b) & (dow < 5)] = k
    return out


def session_ids(t):
    """(id unique to each session occurrence or -1, kind, start time UTC)."""
    t = np.asarray(t, dtype=np.int64)
    k = label(t)
    sid, start = np.full(len(t), -1, dtype=np.int64), np.zeros(len(t), dtype=np.int64)
    for s in (ASIA, LONDON, NEWYORK):
        i = np.flatnonzero(k == s)
        if len(i) == 0:
            continue
        tz, a, _ = HOURS[s]
        day = to_wall(t[i], tz) // 86400
        ud, inv = np.unique(day, return_inverse=True)
        sid[i] = day * 3 + s
        start[i] = wall_to_utc(ud * 86400 + a * 60, tz)[inv]
    return sid, k, start


def flat_time(t):
    """Moment (UTC) by which a trade opened at t must be closed."""
    ud, inv = np.unique(trading_day(t), return_inverse=True)
    # server day d ends 17:00 New York on calendar date d
    return wall_to_utc(ud * 86400 + FLAT_NY * 60, NY)[inv]


def can_enter(t):
    w = to_wall(t, NY)
    m = (w % 86400) // 60
    return (label(t) >= 0) & ((m < LAST_ENTRY_NY) | (m >= 18 * 60))
