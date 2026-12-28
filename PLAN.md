# Plan

## Order of work
1. **Prove it**: download and check prices, build the engine, run the automatic backtest, write the verdict.
2. **Build the app**: FastAPI + React chart app, explanations, track record, replay, journal, game plan.
3. **Test it live**: practice alerts, live engine, demo-test tracker, hosting comparison.
4. **Keep it honest**: weekly re-test, change log with rollback, live monitoring.

## Stage 1 pass rules (fixed on 2026-12-27, before any strategy was tested)

Data is split by time. The **most recent 20%** is locked. It is used once, for the final verdict.
Everything is measured in R (1R = the amount risked), after spread, slippage and commission.
Each market is judged separately on the locked data.

| # | Rule | Threshold |
|---|---|---|
| 1 | Enough trades | at least 100 trades on locked data |
| 2 | Profitable after costs | average R per trade above 0 |
| 3 | Unlikely to be luck | lower end of the 90% bootstrap range (whole weeks resampled) above 0 |
| 4 | Beats random entries | average R above the 95th percentile of 1,000 random-entry runs with the same stops, targets, sessions and direction mix |
| 5 | Not a few lucky trades | still positive after removing the best 2% of trades (at least 5), and at least half of the calendar quarters positive |
| 6 | Survives worse costs | still positive with 1.5x spread and 2x slippage |
| 7 | Survives the "many tries" adjustment | deflated Sharpe probability at least 95% on the walk-forward results, counting every variation tried |

- **Passed**: all seven.
- **Weak**: rules 1 and 2 hold, and it beats the *average* random run, but any other rule fails.
- **Failed**: anything else.

Weak and Failed both carry the **"Unproven"** label everywhere in the app.
If a market fails, the strategy is not re-tuned against the locked data. The failure is reported.

## How the tuning works (older 80% only)
- Walk forward: choose settings on past years, test on the next year, roll forward. Only the "next year" results count.
- Small number of settings, each checked across a range. Prefer the middle of a wide good area over a single best number.
- Every variation tried is counted in `reports/variations.json` and used in rule 7.
