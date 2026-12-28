# Strategies

Every method the engine can use, with its exact rule. The code is in `engine/pipeline.py`. All rules use closed candles only.
How each one did in the test is in `reports/backtest_report.html`.

**About the sources.** "Read" means the source was opened while building this. "Reference" means a standard book or paper that is widely cited but was not re-read here, so treat the wording as ours.

**Short words used below.** ATR: average candle size over 14 candles. Swing: a high or low with three lower highs (or higher lows) on each side, known only three candles later. "Trend" methods get double weight when the market trends, "bounce" methods get double weight when it moves sideways.

## 1. Trend

| Method | Exact buy rule (sell is the mirror) | Suits | Known weakness | Source |
|---|---|---|---|---|
| Moving averages | 20 EMA above 50 EMA and the close above the 50 EMA | Trends | Late, and wrong often in sideways markets | Brock, Lakonishok, LeBaron (1992), reference |
| Trend strength (ADX) | ADX(14) above 22 with +DI above −DI | Trends | Lags at turns | Wilder (1978), reference |
| Higher-timeframe direction | Last closed H1 above its 50 average **and** last closed H4 above its 30 average | Trends | Late at turns | Moskowitz, Ooi, Pedersen (2012), reference |
| Trend line | Line through the last two rising swing lows, close above it and within 6 ATR | Trends | Two points make a weak line | Common practice, no strong evidence found |
| Opening range breakout | Close above the high of the session's first 30 minutes (or first candle, if longer) | Trend days | Many false breaks | Zarattini and Aziz (2023), reference |

## 2. Momentum

| Method | Exact buy rule | Suits | Known weakness | Source |
|---|---|---|---|---|
| RSI | RSI(14) above 55 | Trends | Buys late in long moves | Wilder (1978), reference |
| MACD | Histogram (12, 26, 9) above zero and rising | Trends | Noisy on small candles | Appel, reference |
| Stochastic turn | Stochastic(14) crosses up through 20, valid for 4 candles | Sideways | Fails in strong trends | Lane, reference |
| RSI divergence | New lower swing low in price, RSI at least 2 points higher, earlier RSI under 40, valid for 6 candles | Turns | Can repeat many times before price turns | Common practice, weak evidence |
| Break of the day's normal range | During New York, close above the opening price plus the average distance price usually moves by that time of day (14 days) | Trend days | Published for US stock index funds, not gold | Zarattini, Aziz, Barbon (2024), "Beat the Market", read |

## 3. Smart money

No independent study showing that these work was found. They earn a vote only through the test.

| Method | Exact buy rule | Suits | Known weakness |
|---|---|---|---|
| Structure break / change of character | Close above the last confirmed swing high within the last 24 candles | Trends | Same information as a breakout |
| Order block | Price returns to the last falling candle before an upward structure break and closes back above it, valid for 4 candles | Pullbacks | Many versions exist, so easy to fool yourself |
| Fair value gap | A three-candle gap of at least 0.25 ATR, still open, less than 100 candles old. Price dips in and closes back above | Pullbacks | Gaps are common, most mean little |

## 4. Liquidity

| Method | Exact buy rule | Suits | Known weakness | Source |
|---|---|---|---|---|
| Sweep of yesterday's low | Price trades below yesterday's low and closes back above it, valid for 6 candles | Sideways | Strong trends keep going | Osler (2003, 2005) on stop orders near obvious levels, reference |
| Sweep of last session's low | Same, using the last finished session | Sideways | Same | Same |
| Sweep of equal lows | Two swing lows within 0.15 ATR, then the same poke and return | Sideways | Rare | Common practice |

## 5. Volume

Gold and Nasdaq CFDs have no true traded volume. This uses **tick volume**, the number of price changes, and the app says so.

| Method | Exact buy rule | Suits | Known weakness | Source |
|---|---|---|---|---|
| VWAP side | Close above the day's volume-weighted average price | Trends | Flips often on quiet days | Common institutional benchmark |
| Unusual tick volume | Over 1.5 times normal for that time of day, on a strong rising candle, valid for 3 candles | Breakouts | Differs between brokers | Common practice |
| Outside yesterday's value area | Close above the price area that held 70% of yesterday's tick volume | Trends | Built from tick volume | Steidlmayer's Market Profile, reference |

## 6. Related markets

| Method | Exact buy rule | For | Known weakness |
|---|---|---|---|
| US dollar | The dollar index's 20 EMA is below its 50 EMA on M15. Unavailable when older than 30 minutes | Gold | The link changes over the years. The World Gold Council has noted it weakening (read) |
| US 10-year yield | Yesterday's yield is below its 5-day average. Unavailable at night and when older than 4.5 days | Both | Daily data only |
| Apple and Nvidia | Both closed above their 10-day average. Votes only in New York hours | Nasdaq | Daily data only |

## How votes become a signal
1. **Big direction**: month against its 6-month average, week against 10 weeks, day against 20 days. The majority wins. H1 or H4 must confirm.
2. **Group vote**: the methods in a group vote together, weighted by market type (trending, sideways, unusually volatile).
3. **Grade**: only groups that helped on tuning data count. A+ is all of them (four or more), A is all but one, B is at least three and a majority. The grade drops one step when a key level is less than 1R away.
4. **Stop**: beyond the last 10 candles plus 0.2 ATR, never closer than the tested minimum.
5. **Targets**: half at 1R and the rest at 3R or 4R, or everything at 2R. Tuning data chose.
6. **No signal** 30 minutes around high-impact US news, after 15:00 New York, or if yesterday's or last week's high or low is less than 1R ahead.

## Not testable here
| Idea | Why not |
|---|---|
| Order flow, footprint charts, order book depth | Needs exchange data that a CFD broker does not have |
| True volume profile | Same reason |
| Options "gamma" levels | No free history |
| Elliott waves, harmonic patterns, Wyckoff phases | Two people draw them differently, so there is no single rule to test |
| News mood or social media | No reliable, time-stamped free history |
| Silver or VIX as a minute-by-minute vote | Not added, to keep the number of variations small |

## The reference project
[roan-maverick/Opus-5.6-Trader](https://github.com/roan-maverick/Opus-5.6-Trader) (MIT, © 2026 roan-maverick) was read as reference material. Its look inspired the risk and reward boxes, the price tags and the corner panel. No code was copied, and its scoring was not used.
