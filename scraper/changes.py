"""Spot new information on homes already alerted (price drops, new dates, off market...)."""
from datetime import date, datetime

WATCH = ("price", "available", "parking_ok", "laundry_ok", "beds", "baths", "lease")


def tracked(l):
    """Homes we tell the group about: already alerted, matching, and not a repost."""
    return l.get("alerted") and l.get("match") and not l.get("repost_of")


def snapshot(known):
    return {i: {**{f: l.get(f) for f in WATCH}, "active": l.get("active")}
            for i, l in known.items() if tracked(l)}


def _day(iso):
    try:
        d = date.fromisoformat(str(iso)[:10])
        return f"{d:%b} {d.day}"
    except ValueError:
        return str(iso)


def _money(x):
    return f"${int(x):,}"


def _near_target(iso, c):
    try:
        d = date.fromisoformat(str(iso)[:10])
        return abs((d - date.fromisoformat(c["move_in_target"])).days) <= c["move_in_window_days"]
    except (KeyError, ValueError):
        return False


def diff(before, known, c):
    """List of {id, text, ping} for every change on a tracked home since `before` was taken."""
    out = []
    for i, b in before.items():
        l = known.get(i)
        if not l:
            continue
        a = {**{f: l.get(f) for f in WATCH}, "active": l.get("active")}
        lines = []  # (text, ping)
        if b["active"] is not False and a["active"] is False:
            lines.append(("❌ off the market", False))
        elif b["active"] is False and a["active"] is not False:
            lines.append(("↩ back on the market", True))
        if a["active"] is not False:
            if b["price"] and a["price"] and int(a["price"]) != int(b["price"]):
                delta = int(a["price"]) - int(b["price"])
                sign = "−" if delta < 0 else "+"
                lines.append((f"price {_money(b['price'])} → {_money(a['price'])} ({sign}${abs(delta):,})", delta < 0))
            if a["available"] and a["available"] != b["available"]:
                was = _day(b["available"]) if b["available"] else "not listed"
                lines.append((f"available {was} → {_day(a['available'])}", _near_target(a["available"], c)))
            for f, label in (("parking_ok", "parking"), ("laundry_ok", "laundry")):
                if a[f] != b[f] and a[f] is not None:
                    lines.append((f"{label} now {'confirmed' if a[f] else 'ruled out'}", False))
            for f, label in (("beds", "bd"), ("baths", "ba")):
                if a[f] and b[f] and a[f] != b[f]:
                    lines.append((f"{label} {b[f]:g} → {a[f]:g}", False))
            if a["lease"] and b["lease"] and a["lease"] != b["lease"]:  # skip the first time a lease is read
                lines.append((f"lease: {a['lease']}", False))
        for text, ping in lines:
            out.append({"id": i, "text": text, "ping": ping})
    return out


def log_updates(db, changes, now):
    """Keep a short history (for the end-of-day count)."""
    log = db.setdefault("updates_log", [])
    log += [{"at": now, "id": ch["id"], "text": ch["text"]} for ch in changes]
    del log[:-200]


def todays_updates(db):
    out = []
    for u in db.get("updates_log", []):
        try:
            if datetime.fromisoformat(u["at"]).astimezone().date() == date.today():
                out.append(u)
        except (KeyError, ValueError):
            pass
    return out
