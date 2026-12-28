"""Time zones. Everything inside the system is UTC epoch seconds.

Broker ("server") time for Pepperstone MT5 is New York time + 7 hours, all year, so the trading day
starts at 17:00 New York = 00:00 server. HistData stamps are fixed UTC-5 with no daylight saving.
"""
import numpy as np
import pandas as pd

NY, LDN, TKY, KL = "America/New_York", "Europe/London", "Asia/Tokyo", "Asia/Kuala_Lumpur"


def _offsets(utc_s, tz):
    """Seconds to add to UTC to get local wall time (daylight saving handled), via an hourly lookup."""
    utc_s = np.asarray(utc_s, dtype=np.int64)
    if utc_s.size == 0:
        return np.zeros(0, dtype=np.int64)
    h = utc_s // 3600
    h0 = int(h.min())
    grid = pd.to_datetime(np.arange(h0, int(h.max()) + 1) * 3600, unit="s", utc=True).tz_convert(tz)
    wall = grid.tz_localize(None).as_unit("s").asi8
    off = wall - np.arange(h0, h0 + len(grid)) * 3600
    return off[h - h0]


def to_wall(utc_s, tz):
    """Local wall-clock time as if it were epoch seconds."""
    return np.asarray(utc_s, dtype=np.int64) + _offsets(utc_s, tz)


def wall_to_utc(wall_s, tz):
    """Inverse of to_wall. Ambiguous autumn hour resolves to the first (daylight) occurrence."""
    idx = pd.to_datetime(np.asarray(wall_s, dtype=np.int64), unit="s")
    loc = idx.tz_localize(tz, ambiguous=np.ones(len(idx), dtype=bool), nonexistent="shift_forward")
    return loc.tz_convert("UTC").as_unit("s").asi8


def server_time(utc_s):
    return to_wall(utc_s, NY) + 7 * 3600


def server_to_utc(server_s):
    return wall_to_utc(np.asarray(server_s, dtype=np.int64) - 7 * 3600, NY)


def trading_day(utc_s):
    """Integer id of the broker day (days since epoch in server time)."""
    return server_time(utc_s) // 86400


def est_fixed_to_utc(est_s):
    return np.asarray(est_s, dtype=np.int64) + 5 * 3600
