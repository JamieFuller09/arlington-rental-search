"""Rule-based filtering and scoring. No AI needed."""
import re
from datetime import date, datetime

from .geo import nearest_station, walk_min

PARKING_RE = re.compile(r"garage|driveway|off[- ]street|parking (space|pad|spot)|carport|private parking", re.I)
STREET_ONLY_RE = re.compile(r"street parking only|on[- ]street only", re.I)
LAUNDRY_RE = re.compile(r"washer|w/d|laundry|dryer", re.I)
YARD_RE = re.compile(r"back ?yard|fenced yard|yard|garden|lawn", re.I)
PORCH_RE = re.compile(r"porch|deck|patio", re.I)


def _has(flag, regex, text):
    """True if confirmed, False if explicitly ruled out, None if unknown."""
    if flag is not None:
        return flag
    return True if regex.search(text or "") else None


def evaluate(l, c):
    """Return (passes_hard_filters, score 0-100, reasons list). Mutates l with derived fields."""
    reasons, notes = [], []
    text = " ".join(str(x) for x in [l.get("description"), l.get("parking"), l.get("laundry"),
                                     l.get("outdoor"), l.get("title")] if x)

    if l.get("lat") and l.get("lon"):
        st = nearest_station(l["lat"], l["lon"], c.get("lines"))
        l["station"], l["walk_min"] = st[0], round(st[1], 1)
        a = c["anchor"]
        l["walk_to_anchor_min"] = round(walk_min((l["lat"], l["lon"]), (a["lat"], a["lon"])), 1)

    price = l.get("price") or 0
    hard = []
    if (l.get("beds") or 0) < c["min_beds"]:
        hard.append("too few beds")
    if (l.get("baths") or 0) < c["min_baths"]:
        hard.append("too few baths")
    if not price or price > c["stretch_rent"]:
        hard.append("over stretch budget")
    if l.get("home_type") and l["home_type"] not in c["home_types"]:
        hard.append("not a house/townhouse")
    wm = l.get("walk_min")
    if wm is None or wm > c["max_walk_min"] + c["walk_leeway_min"]:
        hard.append("too far from Metro")

    parking = False if STREET_ONLY_RE.search(text) else _has(l.get("has_parking"), PARKING_RE, text)
    laundry = _has(l.get("has_laundry"), LAUNDRY_RE, text)
    l["has_yard"] = bool(YARD_RE.search(text))
    l["has_porch"] = bool(PORCH_RE.search(text))
    for key, val, need in (("parking", parking, c["require_parking"]), ("laundry", laundry, c["require_laundry"])):
        if need and val is False:
            hard.append(f"no {key}")
        elif need and val is None:
            notes.append(f"{key} not confirmed")
    l["parking_ok"], l["laundry_ok"] = parking, laundry

    # Score
    s = 50.0
    if price:
        if price <= c["ideal_rent"]:
            s += 20
        elif price <= c["max_rent"]:
            s += 20 * (c["max_rent"] - price) / max(1, c["max_rent"] - c["ideal_rent"])
        else:
            s -= 15
    if wm is not None:
        s += max(-15, 15 - wm)  # +15 at 0 min, 0 at 15 min
    if l.get("walk_to_anchor_min") is not None and l["walk_to_anchor_min"] <= 12:
        s += 5
        reasons.append("near Clarendon")
    if c.get("prefer_house") and l.get("home_type") == "house":
        s += 5
    s += {True: 5, None: -5, False: -15}[parking]
    s += {True: 5, None: -5, False: -15}[laundry]
    if c.get("want_yard") and l["has_yard"]:
        s += 4
        reasons.append("yard")
    if c.get("want_porch") and l["has_porch"]:
        s += 3
        reasons.append("porch/deck")
    area_hit = [a for a in c.get("favorite_areas", []) if a.lower() in text.lower()]
    if area_hit:
        s += 4
        reasons.append(area_hit[0])
    av = l.get("available")
    if av:
        try:
            d = datetime.fromisoformat(av).date()
            target = date.fromisoformat(c["move_in_target"])
            if abs((d - target).days) <= c["move_in_window_days"]:
                s += 10
                reasons.append(f"available {d:%b} {d.day}")
        except ValueError:
            pass
    l["score"] = round(max(0, min(100, s)))
    l["hard_fail"] = hard
    l["notes"] = notes
    l["reasons"] = reasons
    return not hard, l["score"]
