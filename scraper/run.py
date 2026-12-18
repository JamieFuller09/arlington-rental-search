"""One scan: fetch sources -> filter/score -> save listings -> alert on new matches.

Run:  python -m scraper.run            (normal)
      python -m scraper.run --no-alert (refresh data without pinging Discord)
"""
import json
import os
import sys
import traceback
from datetime import date, datetime, timezone
from pathlib import Path

from .score import evaluate
from .sources import craigslist, zillow
from . import notify

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {"zillow": zillow, "craigslist": craigslist}


def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def _local_date(iso):
    """UTC ISO timestamp (e.g. 2026-12-18T17:30+00:00) -> local calendar date, or None."""
    try:
        return datetime.fromisoformat(iso).astimezone().date()
    except (TypeError, ValueError):
        return None


def load_env():
    """Read KEY=value lines from a local .env file (kept out of git)."""
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main():
    load_env()
    c = load(ROOT / "docs" / "criteria.json", {})
    db_path = ROOT / "docs" / "listings.json"
    db = load(db_path, {"listings": {}})
    known = db["listings"]
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    new_matches, status = [], {}

    for name, mod in SOURCES.items():
        try:
            results, sess = mod.search(c)
            status[name] = f"ok ({len(results)})"
        except Exception as e:  # keep other sources running
            status[name] = f"error: {e.__class__.__name__}: {str(e)[:120]}"
            traceback.print_exc()
            continue
        for l in results:
            old = known.get(l["id"])
            if old and old.get("price") == l.get("price"):
                old["last_seen"] = now
                continue
            if old:  # price changed: keep details, update price
                old.update({k: v for k, v in l.items() if v is not None})
                old["price_changed"] = now
                l = old
            else:
                try:
                    mod.details(l, sess)
                except Exception as e:
                    l["detail_error"] = str(e)[:120]
                l["first_seen"] = now
            l["last_seen"] = now
            ok, _ = evaluate(l, c)
            l["match"] = ok
            known[l["id"]] = l
            if ok and (not old or not old.get("alerted")):
                new_matches.append(l)
        if hasattr(sess, "close"):
            sess.close()

    # re-score everything (criteria may have changed) and mark stale listings
    for l in known.values():
        l["match"], _ = evaluate(l, c)
        l["active"] = l.get("last_seen") == now or l["source"] not in [k for k, v in status.items() if v.startswith("ok")]
    # homes that start matching because the criteria changed get alerted once too
    queued = {l["id"] for l in new_matches}
    new_matches += [l for l in known.values()
                    if l["match"] and l["active"] is not False and not l.get("alerted") and l["id"] not in queued]

    db.update({"updated": now, "status": status, "listings": known})
    db_path.write_text(json.dumps(db, indent=1, default=str))
    print(json.dumps(status), f"{len(new_matches)} new matches")

    first_run = not db.get("initialized")
    if new_matches and "--no-alert" not in sys.argv and not first_run:
        new_matches.sort(key=lambda l: -l["score"])
        notify.discord(new_matches, os.environ.get("SITE_URL"))
    elif ("--no-alert" not in sys.argv and "--end-of-day" not in sys.argv and
          ("--heartbeat" in sys.argv or os.environ.get("HEARTBEAT", "").lower() in ("1", "true", "always"))):
        try:
            notify.heartbeat(status, os.environ.get("SITE_URL"))
        except Exception as e:
            print(f"heartbeat failed: {e.__class__.__name__}: {e}")
    for l in new_matches:
        known[l["id"]]["alerted"] = True
    db["initialized"] = True
    db_path.write_text(json.dumps(db, indent=1, default=str))
    if "--end-of-day" in sys.argv:
        todays = sorted((l for l in known.values() if l.get("match") and _local_date(l.get("first_seen")) == date.today()),
                        key=lambda l: -l.get("score", 0))
        print(f"end of day: {len(todays)} new matches today")
        if "--no-alert" not in sys.argv:
            try:
                notify.daily_summary(todays, status, os.environ.get("SITE_URL"))
            except Exception as e:
                print(f"daily summary failed: {e.__class__.__name__}: {e}")
    if all(not v.startswith("ok") for v in status.values()):
        sys.exit("All sources failed")


if __name__ == "__main__":
    main()
