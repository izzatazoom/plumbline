# Design system

The values live in `web/src/tokens.css`. Screens use those values and nothing else.

- **Colours**: background `#131722`, up `#089981`, down `#F23645`, one accent blue. Green and red mean direction or result, never decoration. Amber means "careful". Text uses slightly lighter green and red so it stays readable.
- **Type**: Inter, with equal-width numbers. Sizes 11, 12, 13, 15, 20, 26. Phones use 14 as the base.
- **Space**: 4, 8, 12, 16, 24, 32. Corners 4 or 6. Borders are one thin line. No gradients, no glow, no emoji.
- **Motion**: 150 to 190 ms, and off when the device asks for less motion.
- **Touch**: every control is at least 40 px on phones.

## Rules for the chart
1. The candles are the hero. Labels look for a spot that covers no candle and never overlap each other. A label with no free spot is left out.
2. At most one active trade and five key levels by default. Older signals fade.
3. The trade's own prices are placed first, then its reasons, then signal labels, then levels, then sessions.
4. The Lightweight Charts logo stays visible (Apache-2.0 licence, TradingView).

## Words
Plain ones: "Big direction: up", "Protected", "Too late, skip". A trading term belongs in the "Learn" text (`web/src/ui/learn.ts`). Never "certain", "guaranteed" or "risk free".
