"""One scan: fetch sources -> filter/score -> save listings -> alert on new matches.

Run:  python -m scraper.run            (normal)
      python -m scraper.run --no-alert (refresh data without pinging Discord)
"""
import json
import os
import sys
import time
import traceback
from datetime import date, datetime, timezone
from pathlib import Path

from .geo import meters
from .score import evaluate
from .sources import craigslist, zillow
from . import changes, notify

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {"zillow": zillow, "craigslist": craigslist}
SOURCE_LABEL = {"zillow": "Zillow", "craigslist": "Craigslist"}  # value of listing["source"]
MISSES_TO_REMOVE = 2  # successful scans in a row a home must be missing from before it's marked off market
DETAILS_MAX_AGE_H = 20  # re-read each alerted home's page about once a day to catch new info


def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def _local_date(iso):
    """UTC ISO timestamp (e.g. 2026-12-18T17:30+00:00) -> local calendar date, or None."""
    try:
        return datetime.fromisoformat(iso).astimezone().date()
    except (TypeError, ValueError):
        return None


def _norm(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def find_repost(l, known):
    """Id of an already-alerted listing that `l` duplicates (e.g. a Craigslist repost), else None.
    Duplicate = same normalized title and price, or within 60 m with the same beds."""
    title = _norm(l.get("title"))
    for oid, o in known.items():
        if oid == l["id"] or not o.get("alerted"):
            continue
        if title and title == _norm(o.get("title")) and l.get("price") == o.get("price"):
            return oid
        if (l.get("lat") and l.get("lon") and o.get("lat") and o.get("lon") and l.get("beds") == o.get("beds")
                and meters((l["lat"], l["lon"]), (o["lat"], o["lon"])) <= 60):
            return oid
    return None


def _hours_since(iso):
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() / 3600
    except (TypeError, ValueError):
        return float("inf")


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
    before = changes.snapshot(known)  # to report new info on homes already alerted
    # listings per source that were on the market before this run (to spot a partial/blocked scan)
    prev_active = {}
    for l in known.values():
        if l.get("active") is not False:
            prev_active[l["source"]] = prev_active.get(l["source"], 0) + 1

    for name, mod in SOURCES.items():
        try:
            results, sess = mod.search(c)
            prev = prev_active.get(SOURCE_LABEL[name], 0)
            if prev >= 4 and len(results) < 0.5 * prev:
                status[name] = f"partial ({len(results)} of ~{prev}): not counting missing homes"
            else:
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
                l["details_checked"] = now
            l["last_seen"] = now
            ok, _ = evaluate(l, c)
            l["match"] = ok
            if not old and ok:
                dup = find_repost(l, known)
                if dup:
                    l["repost_of"], l["alerted"] = dup, True
                    print(f"skipped repost: {l.get('address') or l.get('title')} = {dup}")
            known[l["id"]] = l
            if ok and not l.get("repost_of") and (not old or not old.get("alerted")):
                new_matches.append(l)
        # refresh details of alerted homes seen in this scan about once a day (new dates, parking...)
        for l in [x for x in known.values() if x["source"] == SOURCE_LABEL[name] and x.get("last_seen") == now
                  and changes.tracked(x) and _hours_since(x.get("details_checked")) >= DETAILS_MAX_AGE_H]:
            try:
                mod.details(l, sess)
                l.pop("detail_error", None)
            except Exception as e:
                l["detail_error"] = str(e)[:120]
            l["details_checked"] = now
            time.sleep(2)
        if hasattr(sess, "close"):
            sess.close()

    # re-score everything (criteria may have changed) and mark stale listings
    # A home is marked off market only after it's missing from MISSES_TO_REMOVE full, successful
    # scans of its source in a row. Failed or partial scans don't count against it.
    counted = {SOURCE_LABEL[k] for k, v in status.items() if v.startswith("ok")}
    for l in known.values():
        l["match"], _ = evaluate(l, c)
        if l.get("last_seen") == now:
            l["misses"], l["active"] = 0, True
            l.pop("off_market_since", None)  # back on the market (already alerted, so no re-alert)
        elif l["source"] in counted:
            l["misses"] = l.get("misses", 0) + 1
            if l["misses"] >= MISSES_TO_REMOVE and l.get("active") is not False:
                l["active"], l["off_market_since"] = False, now
        l.setdefault("active", True)
    # homes that start matching because the criteria changed get alerted once too
    queued = {l["id"] for l in new_matches}
    new_matches += [l for l in known.values()
                    if l["match"] and l["active"] is not False and not l.get("alerted") and not l.get("repost_of")
                    and l["id"] not in queued]

    queued = {l["id"] for l in new_matches}
    updates = [ch for ch in changes.diff(before, known, c) if ch["id"] not in queued]

    db.update({"updated": now, "status": status, "listings": known})
    db_path.write_text(json.dumps(db, indent=1, default=str))
    print(json.dumps(status), f"{len(new_matches)} new matches, {len(updates)} updates")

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
    if updates and "--no-alert" not in sys.argv and not first_run:
        try:
            notify.updates(updates, known, os.environ.get("SITE_URL"))
            changes.log_updates(db, updates, now)
        except Exception as e:
            print(f"updates failed: {e.__class__.__name__}: {e}")
    for l in new_matches:
        known[l["id"]]["alerted"] = True
    db["initialized"] = True
    db_path.write_text(json.dumps(db, indent=1, default=str))
    if "--end-of-day" in sys.argv:
        todays = sorted((l for l in known.values() if l.get("match") and not l.get("repost_of") and l.get("active") is not False and _local_date(l.get("first_seen")) == date.today()),
                        key=lambda l: -l.get("score", 0))
        print(f"end of day: {len(todays)} new matches today")
        if "--no-alert" not in sys.argv:
            try:
                notify.daily_summary(todays, status, os.environ.get("SITE_URL"), changes.todays_updates(db))
            except Exception as e:
                print(f"daily summary failed: {e.__class__.__name__}: {e}")
    if all(not v.startswith(("ok", "partial")) for v in status.values()):
        sys.exit("All sources failed")


if __name__ == "__main__":
    main()
