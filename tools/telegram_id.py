"""Finds your Telegram chat ID after you send your bot any message. Run: .venv\\Scripts\\python tools\\telegram_id.py"""
import os
from pathlib import Path
import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
tok = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
if not tok:
    raise SystemExit("Put TELEGRAM_BOT_TOKEN in the .env file first.")
try:
    r = httpx.get(f"https://api.telegram.org/bot{tok}/getUpdates", timeout=15)
except httpx.HTTPError:
    raise SystemExit("Could not reach Telegram. Check your internet connection.")
if r.status_code != 200:
    raise SystemExit("Telegram did not accept the token. Check it for missing characters.")
ids = {m["chat"]["id"]: m["chat"].get("first_name", "") for u in r.json()["result"] for m in [u.get("message")] if m}
if not ids:
    raise SystemExit("No message found. Open your bot in Telegram, press Start, send 'hi', then run this again.")
for i, n in ids.items():
    print(f"TELEGRAM_CHAT_ID={i}    ({n})")
