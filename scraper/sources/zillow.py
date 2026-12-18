"""Zillow rentals (also covers HotPads/Trulia, which share Zillow's inventory).

Calls the same JSON endpoints Zillow's own web page uses. Zillow blocks cloud
servers, so this is meant to run from a home computer. It first tries a fast
Chrome-like HTTP client; if Zillow challenges it, it opens a real headless
browser (Microsoft Edge, which every Windows PC has) and makes the same calls
from inside the page.
"""
import json
import re
from datetime import datetime, timezone

from curl_cffi import requests

BASE = "https://www.zillow.com"
START = BASE + "/arlington-va/rentals/"
HOME_TYPE = {"SINGLE_FAMILY": "house", "TOWNHOUSE": "townhouse", "CONDO": "condo",
             "APARTMENT": "apartment", "MULTI_FAMILY": "multi"}


class Blocked(Exception):
    pass


class HttpClient:
    def __init__(self):
        self.s = requests.Session(impersonate="chrome")
        r = self.s.get(START, timeout=30)
        if r.status_code == 403:
            raise Blocked("Zillow returned 403 to the HTTP client")

    def put_json(self, path, body):
        r = self.s.put(BASE + path, json=body, timeout=30, headers={"Referer": START})
        if r.status_code == 403:
            raise Blocked("403 on search")
        r.raise_for_status()
        return r.json()

    def get_text(self, path):
        return self.s.get(BASE + path, timeout=30).text

    def close(self):
        pass


class BrowserClient:
    """Real headless browser. Needs: pip install playwright (uses installed Edge/Chrome)."""

    def __init__(self):
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        last = None
        for channel in ("msedge", "chrome", None):
            try:
                self.browser = self.pw.chromium.launch(channel=channel, headless=True) if channel else self.pw.chromium.launch(headless=True)
                break
            except Exception as e:
                last = e
        else:
            raise last
        self.page = self.browser.new_page()
        self.page.goto(START, wait_until="domcontentloaded", timeout=60000)
        if "px-captcha" in self.page.content():
            raise Blocked("Zillow showed a captcha to the browser")

    def put_json(self, path, body):
        return self.page.evaluate(
            """async ([p, b]) => { const r = await fetch(p, {method: 'PUT', headers: {'content-type': 'application/json'}, body: JSON.stringify(b)});
                 if (!r.ok) throw new Error('HTTP ' + r.status); return await r.json(); }""", [path, body])

    def get_text(self, path):
        return self.page.evaluate("async p => await (await fetch(p)).text()", path)

    def close(self):
        self.browser.close()
        self.pw.stop()


def client():
    try:
        return HttpClient()
    except Blocked:
        return BrowserClient()


def search(c):
    cl = client()
    fs = {
        "fr": {"value": True}, "fsba": {"value": False}, "fsbo": {"value": False},
        "nc": {"value": False}, "cmsn": {"value": False}, "auc": {"value": False},
        "fore": {"value": False}, "beds": {"min": c["min_beds"]}, "baths": {"min": c["min_baths"]},
        "mp": {"max": c["stretch_rent"]},
        "sf": {"value": "house" in c["home_types"]}, "tow": {"value": "townhouse" in c["home_types"]},
        "mf": {"value": False}, "con": {"value": False}, "land": {"value": False},
        "apa": {"value": False}, "manu": {"value": False}, "apco": {"value": False},
    }
    body = {"searchQueryState": {"pagination": {}, "isMapVisible": True, "isListVisible": True,
                                 "mapBounds": c["search_box"], "filterState": fs},
            "wants": {"cat1": ["listResults", "mapResults"], "cat2": ["total"]},
            "requestId": 2, "isDebugRequest": False}
    try:
        sr = cl.put_json("/async-create-search-page-state", body)["cat1"]["searchResults"]
    except Blocked:
        cl.close()
        cl = BrowserClient()
        sr = cl.put_json("/async-create-search-page-state", body)["cat1"]["searchResults"]
    seen, out = set(), []
    for x in (sr.get("listResults") or []) + (sr.get("mapResults") or []):
        zpid = x.get("zpid")
        if not zpid or zpid in seen:
            continue
        seen.add(zpid)
        h = (x.get("hdpData") or {}).get("homeInfo") or {}
        url = x.get("detailUrl") or ""
        if url.startswith("/"):
            url = BASE + url
        out.append({
            "id": f"zillow:{zpid}", "source": "Zillow", "url": url.split("?")[0],
            "address": x.get("address"), "price": h.get("price") or x.get("unformattedPrice"),
            "beds": x.get("beds") or h.get("bedrooms"), "baths": x.get("baths") or h.get("bathrooms"),
            "lat": h.get("latitude") or (x.get("latLong") or {}).get("latitude"),
            "lon": h.get("longitude") or (x.get("latLong") or {}).get("longitude"),
            "home_type": HOME_TYPE.get(h.get("homeType"), (h.get("homeType") or "").lower()),
            "sqft": h.get("livingArea"), "photo": x.get("imgSrc"),
            "days_listed": h.get("daysOnZillow"),
        })
    return out, cl


def details(listing, cl):
    """Fill parking/laundry/outdoor/availability from the listing page."""
    zpid = listing["id"].split(":")[1]
    html = cl.get_text(f"/homedetails/{zpid}_zpid/")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return
    cache = json.loads(m.group(1))["props"]["pageProps"]["componentProps"]["gdpClientCache"]
    cache = json.loads(cache) if isinstance(cache, str) else cache
    p = next(iter(cache.values()))["property"]
    rf = p.get("resoFacts") or {}
    parking = rf.get("parkingFeatures") or []
    listing["parking"] = ", ".join(parking)
    if rf.get("hasGarage") or any(re.search(r"garage|driveway|off street|private|assigned|carport", f, re.I) for f in parking):
        listing["has_parking"] = True
    elif parking and all(re.search(r"on street|street", f, re.I) for f in parking if not re.search(r"open", f, re.I)):
        listing["has_parking"] = False
    listing["laundry"] = ", ".join(rf.get("laundryFeatures") or [])
    if re.search(r"in unit|washer|has laundry|in basement|dryer", listing["laundry"], re.I):
        listing["has_laundry"] = True
    listing["outdoor"] = ", ".join(rf.get("patioAndPorchFeatures") or [])
    listing["description"] = p.get("description") or ""
    listing["lease"] = rf.get("leaseTerm")
    av = p.get("availabilityDate") or rf.get("availabilityDate")
    if isinstance(av, (int, float)):
        listing["available"] = datetime.fromtimestamp(av / 1000, timezone.utc).date().isoformat()
    elif isinstance(av, str):
        listing["available"] = av[:10]
