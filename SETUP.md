# Setup

1. Install Python 3.12 and Node.js on Windows, then double-click `start.bat`. The first run installs everything else and opens http://localhost:8765.
2. For live prices, install the MT5 desktop app and log in to a **demo** account. The connection only reads prices.
   Or use a Pepperstone **cTrader** demo, on Windows or Linux: put the keys of your own cTrader app in `.env`, then run `tools/ctrader_login.py`. A key that is allowed to trade is refused.
3. For phone alerts, copy `.env.example` to `.env` and add your own Telegram bot details. `tools\telegram_id.py` finds the chat ID.
4. For older prices, see `engine/data/histdata.py`. Then run `backtest.bat`. It takes a few minutes.

Never commit `.env`. It is already ignored.
