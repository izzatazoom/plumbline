# Plumbline

A research and charting system for gold (XAUUSD) and the Nasdaq 100. It finds trade setups, explains each one in plain words, and tests honestly whether they work.

**The result so far: they do not, reliably.** The gold strategy failed its test. The Nasdaq strategy made money on data it had never seen, but then lost on a market it had never seen. The app says so on every screen. It never places a trade.

![A past signal with its plan and reasons](pictures/signal.png)

## Results
Average result per trade, after spread, slippage and commission. 1R is the amount risked.

| Test | Trades | Average | Verdict |
|---|---|---|---|
| Gold, locked data, first price source | 45 | +0.04R | **Failed**: too few trades, and no better than random entries |
| Nasdaq, locked data, first price source | 114 | +0.12R | **Weak**: could be luck |
| Gold, same strategy and period, broker's prices | 47 | −0.01R | **Failed** |
| Nasdaq, same strategy and period, broker's prices | 115 | +0.19R | **Weak**: passed six of seven rules, two of them barely |
| Nasdaq strategy, unchanged, on the S&P 500 | 486 | −0.07R | **Did not hold up** |
| Following the majority of 24 published strategies, gold | 964 | −0.05R | No clear edge |
| Following the majority of 24 published strategies, Nasdaq | 774 | +0.02R | No clear edge |

The broker-price rows cover mostly the same period as the first test, so they are a check, not new proof.

## How it avoids fooling itself
- **The pass rules came first.** Seven rules were written down before any strategy was tested: [PLAN.md](PLAN.md).
- **Locked data.** The most recent 20% was kept away from tuning. A [log](reports/locked_test_ledger.json) records each time it was opened.
- **Walk-forward tuning.** Settings are chosen on past years and scored on the next one.
- **Counting the attempts.** The deflated Sharpe ratio allows for all 1,760 variations tried.
- **A random opponent.** Each strategy must beat 1,000 random-entry runs with the same stops, targets and hours.
- **Luck measured in weeks.** The bootstrap resamples whole weeks, because trades close together are related.
- **No looking ahead.** Tests cut off the future at random points and check that nothing before the cut changes.
- **One engine.** Backtest, live, replay and track record call the same code, and tests check that they match.
- **Losses stay.** The database itself refuses to change or delete a live signal.

## What is inside
| Folder | What it does |
|---|---|
| `engine/` | Indicators, signals, trade simulation, backtest and statistics (Python, NumPy, Numba, Polars) |
| `server/` | Live loop, API, alerts, journal, demo tracking (FastAPI, SQLite) |
| `web/` | Charts, replay, track record, lessons (React, TypeScript, Lightweight Charts). Works on laptop and phone |
| `tests/` | Automatic tests, including the look-ahead and live-equals-backtest checks |
| `reports/` | The results behind the table above |

Good places to start reading: [the signal engine](engine/pipeline.py), [the trade simulator](engine/trade.py), [the statistics](engine/backtest/stats.py), [the look-ahead tests](tests/test_lookahead.py) and [the main decisions](DECISIONS.md).

![24 published strategies voting on gold](pictures/vote.png)

<p><img src="pictures/phone-chart.png" width="260" alt="The chart on a phone"> <img src="pictures/phone-loss.png" width="260" alt="A losing trade, kept on record"></p>

## Run it
Windows, Python 3.12 and Node.js. Double-click `start.bat`, or see [SETUP.md](SETUP.md). Price history is not included, because it belongs to the data providers.

Tests that need no price data:

```powershell
.venv\Scripts\python -m pytest -q
```

The rest skip themselves until prices are downloaded.

## How it was built
I set the goals and the rules, made the decisions, and ran it against a live demo feed.

## What is next
1. Run the unchanged strategies on more markets.
2. If they fail there too, retire them and test a new idea the same way.

## Please note
This is a personal research project, not financial advice. Past results do not predict future ones. No licence is granted for reuse.
Charts by [TradingView Lightweight Charts](https://www.tradingview.com/) (Apache-2.0).
