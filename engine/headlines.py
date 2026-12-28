"""Free news headlines, used only to suggest why a price moved. Titles are outside text: shown as plain words, never acted on."""
import email.utils, html, re, time
import xml.etree.ElementTree as ET

FEEDS = {"XAUUSD": ["https://news.google.com/rss/search?q=gold+price+(Fed+OR+dollar+OR+yields+OR+war+OR+tariff)+when:1d&hl=en-US&gl=US&ceid=US:en"],
         "NAS100": ["https://news.google.com/rss/search?q=(Nasdaq+OR+%22stock+futures%22+OR+%22Wall+Street%22)+when:1d&hl=en-US&gl=US&ceid=US:en"]}
BOTH = "https://www.fxstreet.com/rss/news"
ABOUT = {"XAUUSD": r"\bgold\b|xau|bullion|precious metal", "NAS100": r"nasdaq|stock futures|wall street|tech stocks|s&p 500|us stocks"}
WHY = r"\bfed\b|fomc|powell|rate|yield|dollar|inflation|cpi|pce|payroll|jobs|tariff|war|attack|ceasefire|missile|sanction|china|chip|nvidia|earnings|selloff|sell-off|plunge|crash|surge|tumble|slump"
SKIP = r"\b(1[0-9]|2[0-4])k\b|karat|carat|rupee|delhi|mumbai|chennai|dubai|pakistan|philippines|malaysia:|price in (india|saudi|united arab)|rates? today|forecast 20|to buy now|should you|here's how|motley"


def parse(xml, now, source=""):
    out = []
    if b"<!DOCTYPE" in xml[:2000] or b"<!ENTITY" in xml[:2000]:
        return out
    for i in ET.fromstring(xml).iter("item"):
        title, when = (i.findtext("title") or "").strip(), i.findtext("pubDate")
        try:
            t = email.utils.parsedate_to_datetime(when).timestamp()
        except (TypeError, ValueError):
            continue
        src = (i.findtext("source") or source).strip()
        title = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]|https?://\S+|<[^>]+>", " ", html.unescape(title)))
        if src and title.endswith(" - " + src):
            title = title[:-len(src) - 3]
        if title and t <= now + 60:
            out.append(dict(t=int(t), title=title.strip()[:140], source=src[:40]))
    return out


def pick(rows, sym, now, hours=3, n=3):
    """The newest relevant headlines, most explanatory first, without repeats."""
    good = [r for r in rows if now - r["t"] <= hours * 3600 and re.search(ABOUT[sym], r["title"], re.I) and not re.search(SKIP, r["title"], re.I)]
    good.sort(key=lambda r: (not re.search(WHY, r["title"], re.I), -r["t"]))
    out, seen = [], []
    for r in good:
        w = set(re.findall(r"[a-z]{4,}", r["title"].lower()))
        if all(len(w & s) < 0.6 * max(1, min(len(w), len(s))) for s in seen):
            seen.append(w)
            out.append(r)
        if len(out) == n:
            break
    return out


def recent(sym, now=None):
    """Returns (headlines, ok). ok is False when no feed could be read."""
    import httpx
    now, rows, ok = now or time.time(), [], False
    for u in FEEDS[sym] + [BOTH]:
        try:
            r = httpx.get(u, timeout=8, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            rows += parse(r.content[:3_000_000], now, "FXStreet" if u == BOTH else "")
            ok = True
        except Exception:
            continue
    return pick(rows, sym, now), ok
