"""Post every current match to Discord, best first. Run: python -m scraper.digest"""
import json
import os

from curl_cffi import requests

from .run import ROOT, load_env
from .score import evaluate
from .notify import _line


def main():
    load_env()
    c = json.loads((ROOT / "docs" / "criteria.json").read_text())
    db = json.loads((ROOT / "docs" / "listings.json").read_text())
    rows = []
    for l in db["listings"].values():
        if l.get("active") is False:
            continue
        ok, _ = evaluate(l, c)
        if ok:
            rows.append(l)
    rows.sort(key=lambda l: -l["score"])
    hook, site = os.environ["DISCORD_WEBHOOK_URL"], os.environ.get("SITE_URL")
    intro = (f"📋 **Current matches: {len(rows)} homes** (4+ bd, 2+ ba, house/townhouse, near Orange/Silver Metro, "
             f"≤ ${c['stretch_rent']:,}). Best match first. Score is 0–100." + (f"\nFilter them live: {site}" if site else "")
             + "\nHeads up: most are available now; March 1 listings usually appear mid-Jan to Feb, and new ones will post here automatically.")
    requests.post(hook, json={"content": intro}, timeout=30).raise_for_status()
    for i in range(0, len(rows), 10):
        embeds = []
        for l in rows[i:i + 10]:
            head, flags = _line(l)
            embeds.append({"title": f"[{l['score']}] {l.get('address') or l.get('title')}"[:250], "url": l["url"],
                           "description": f"{head}\n{flags}\n_{l['source']}_",
                           "color": 0x2ecc71 if l["score"] >= 75 else 0xf1c40f,
                           **({"thumbnail": {"url": l["photo"]}} if l.get("photo") else {})})
        requests.post(hook, json={"embeds": embeds}, timeout=30).raise_for_status()
    print(f"Posted {len(rows)} matches")


if __name__ == "__main__":
    main()
