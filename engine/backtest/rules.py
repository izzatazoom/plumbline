"""Pass rules, fixed on 2026-12-27 before any strategy was tested. Do not edit after seeing results."""
LOCK_SHARE = 0.20
MIN_TRADES = 100
BOOT_LOW = 5.0            # lower end of a 90% range = 5th percentile
RANDOM_PCT = 95.0
RANDOM_RUNS = 1000
BEST_SHARE_REMOVED = 0.02
BEST_MIN_REMOVED = 5
QUARTERS_POSITIVE = 0.5
DSR_MIN = 0.95

TEXT = [
    ("trades", "Enough trades", f"at least {MIN_TRADES} on locked data"),
    ("profit", "Profitable after costs", "average result per trade above 0"),
    ("luck", "Unlikely to be luck", "low end of the 90% range above 0"),
    ("random", "Beats random entries", "better than 95 of 100 random runs"),
    ("few", "Not a few lucky trades", "still positive without the best 2%, and half the quarters positive"),
    ("costs", "Survives worse costs", "positive with 1.5x spread and 2x slippage"),
    ("tries", "Survives the many-tries adjustment", "at least 95% after counting every variation tried"),
]


def verdict(p, beats_random_average):
    if all(p.values()):
        return "Passed"
    if p["trades"] and p["profit"] and beats_random_average:
        return "Weak"
    return "Failed"
