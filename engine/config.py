"""Paths and fixed market facts. Broker-specific values are defaults only: MT5 overrides them when connected."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CANDLES = DATA / "candles"
RAW = DATA / "raw"
REPORTS = ROOT / "reports"
for _p in (DATA, CANDLES, RAW, REPORTS):
    _p.mkdir(parents=True, exist_ok=True)

GOLD, NAS = "XAUUSD", "NAS100"
MARKETS = (GOLD, NAS)

TF_MIN = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}
ALL_TF = ("M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN")
ENTRY_TFS = ("M5", "M15", "M30", "H1")

# Contract facts used until MT5 supplies the real ones. `verified` turns True only when read from MT5.
CONTRACT = {
    GOLD: dict(name="Gold", contract_size=100.0, tick_size=0.01, tick_value=1.0, min_lot=0.01, lot_step=0.01,
               digits=2, commission_per_lot=7.0, round_step=50.0, verified=False,
               note="Assumed: 100 oz per lot, 0.01 minimum lot, $7 round-trip commission (Pepperstone Razor)."),
    NAS: dict(name="Nasdaq", contract_size=1.0, tick_size=0.1, tick_value=0.1, min_lot=0.1, lot_step=0.1,
              digits=1, commission_per_lot=0.0, round_step=250.0, verified=False,
              note="Assumed: $1 per point per lot, 0.1 minimum lot, no commission. Check in MT5 > Specification."),
}
# Slippage per side, in price units.
SLIPPAGE = {GOLD: 0.05, NAS: 0.75}
