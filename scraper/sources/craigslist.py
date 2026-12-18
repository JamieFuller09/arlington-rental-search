"""Craigslist DC-area 'apts/housing for rent', houses/townhouses/duplexes near the anchor."""
import html as H
import re
from datetime import date, datetime, timedelta

from curl_cffi import requests

SEARCH = "https://www.craigslist.org/search/city/arlington-va"


def search(c):
    s = requests.Session(impersonate="chrome")
    a = c["anchor"]
    params = {"cat": "apa", "lat": a["lat"], "lon": a["lon"], "radius": 3,
              "min_bedrooms": c["min_beds"], "min_bathrooms": c["min_baths"],
              "max_price": c["stretch_rent"], "housing_type": [4, 6, 9]}  # duplex, house, townhouse
    r = s.get(SEARCH, params=params, timeout=30)
    r.raise_for_status()
    out = []
    for m in re.finditer(r'<li class="cl-static-search-result" title="([^"]*)">\s*<a href="([^"]+)">(.*?)</a>', r.text, re.S):
        title, url, inner = H.unescape(m.group(1)), m.group(2), m.group(3)
        price = re.search(r'class="price">\$([\d,]+)', inner)
        loc = re.search(r'class="location">\s*([^<]*)', inner)
        pid = re.search(r"/([A-Za-z0-9_-]+?)(?:\.html)?/?$", url)
        if not pid:
            continue
        out.append({"id": f"craigslist:{pid.group(1)}", "source": "Craigslist", "url": url,
                    "title": title, "address": (loc.group(1).strip() if loc else ""),
                    "price": int(price.group(1).replace(",", "")) if price else None})
    return out, s


def details(listing, s):
    t = s.get(listing["url"], timeout=30).text
    lat = re.search(r'data-latitude="([-\d.]+)"', t)
    lon = re.search(r'data-longitude="([-\d.]+)"', t)
    if lat and lon:
        listing["lat"], listing["lon"] = float(lat.group(1)), float(lon.group(1))
    br = re.search(r"(\d+)BR\s*/\s*([\d.]+)Ba", t, re.I)
    if br:
        listing["beds"], listing["baths"] = int(br.group(1)), float(br.group(2))
    body = re.search(r'<section id="postingbody">(.*?)</section>', t, re.S)
    attrs = " ".join(re.findall(r'<span class="valu">\s*(?:<a[^>]*>)?([^<]+)', t))
    listing["description"] = re.sub(r"<[^>]+>", " ", body.group(1)).strip()[:2000] if body else ""
    listing["parking"] = attrs
    listing["laundry"] = attrs
    low = attrs.lower()
    listing["home_type"] = "house" if "house" in low else "townhouse" if "townhouse" in low else "duplex" if "duplex" in low else None
    if re.search(r"attached garage|detached garage|off-street|carport|private garage", low):
        listing["has_parking"] = True
    elif "street parking" in low:
        listing["has_parking"] = False
    if re.search(r"w/d in unit|w/d hookups|laundry in bldg|laundry on site", low):
        listing["has_laundry"] = True
    elif "no laundry" in low:
        listing["has_laundry"] = False
    if "available-now" in t:
        listing["available"] = date.today().isoformat()
    else:
        av = re.search(r'class="attr important available[^"]*">\s*available\s+(\w{3})\s+(\d{1,2})', t, re.I)
        if av:
            d = datetime.strptime(f"{av.group(1)} {av.group(2)} {date.today().year}", "%b %d %Y").date()
            if d < date.today() - timedelta(days=60):
                d = d.replace(year=d.year + 1)
            listing["available"] = d.isoformat()
