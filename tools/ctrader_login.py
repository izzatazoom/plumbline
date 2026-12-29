"""Signs Plumbline in to cTrader with a VIEW-ONLY key. You log in on cTrader's own page; Plumbline never sees your password.

First put CTRADER_CLIENT_ID and CTRADER_CLIENT_SECRET in .env, and add http://localhost:8767/ as a redirect address of your app at openapi.ctrader.com.
"""
import os, sys, webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine.data import ctrader as C

BACK = "http://localhost:8767/"


def main():
    load_dotenv(ROOT / ".env")
    who, key = ((os.environ.get(k) or "").strip() for k in ("CTRADER_CLIENT_ID", "CTRADER_CLIENT_SECRET"))
    if not who or not key:
        raise SystemExit("Put CTRADER_CLIENT_ID and CTRADER_CLIENT_SECRET in the .env file first.")
    got = []

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            code = parse_qs(urlparse(self.path).query).get("code")
            self.send_response(200 if code else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if code:
                got.append(code[0])
                self.wfile.write("<h2>Done. You can close this page.</h2>".encode())

        def log_message(self, *a):
            pass

    url = "https://id.ctrader.com/my/settings/openapi/grantingaccess/?" + urlencode(dict(client_id=who, redirect_uri=BACK, scope="accounts", product="web"))
    with HTTPServer(("127.0.0.1", 8767), Page) as s:
        print("Opening cTrader in your browser. Log in, tick your DEMO account and allow access.\nIf nothing opens, go to:\n" + url, flush=True)
        webbrowser.open(url)
        while not got:
            s.handle_request()
    try:
        r = httpx.get("https://openapi.ctrader.com/apps/token", params=dict(grant_type="authorization_code", code=got[0], redirect_uri=BACK, client_id=who, client_secret=key), timeout=30)
        x = r.json()
    except (httpx.HTTPError, ValueError):
        raise SystemExit("Could not reach cTrader. Run this again.") from None
    if not x.get("accessToken"):
        raise SystemExit(f"cTrader did not accept the sign-in: {x.get('description') or x.get('errorCode') or r.status_code}")
    C.save_token(x)
    print("Signed in, view only. Next: python -m engine.data.ctrader")


if __name__ == "__main__":
    main()
