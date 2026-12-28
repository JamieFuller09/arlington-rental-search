import os
import re

from curl_cffi import requests

EVERYONE = {"parse": ["everyone"]}  # new-home alerts ping @everyone so phones get notified


def _line(l):
    bits = [f"**${int(l['price']):,}** (${int(l['price']) // 4:,}/person)", f"{l.get('beds')}bd/{l.get('baths')}ba"]
    if l.get("walk_min") is not None:
        bits.append(f"~{round(l['walk_min'])} min to {l['station']}")
    flags = []
    flags.append("parking ✅" if l.get("parking_ok") else "parking ❓")
    flags.append("laundry ✅" if l.get("laundry_ok") else "laundry ❓")
    if l.get("has_yard"):
        flags.append("yard")
    if l.get("has_porch"):
        flags.append("porch/deck")
    if l.get("available"):
        flags.append(f"avail {l['available']}")
    return " · ".join(bits), " · ".join(flags)


def discord(new, site_url=None):
    hook = os.environ.get("DISCORD_WEBHOOK_URL")
    if not hook or not new:
        return
    for i in range(0, len(new), 10):  # Discord allows 10 embeds per message
        embeds = []
        for l in new[i:i + 10]:
            head, flags = _line(l)
            embeds.append({"title": f"[{l['score']}] {l.get('address') or l.get('title')}"[:250],
                           "url": l["url"], "description": f"{head}\n{flags}\n_{l['source']}_",
                           "color": 0x2ecc71 if l["score"] >= 75 else 0xf1c40f,
                           **({"thumbnail": {"url": l["photo"]}} if l.get("photo") else {})})
        content = f"@everyone 🏠 {len(new)} new matching home(s)" + (f" · [all listings]({site_url})" if site_url else "") if i == 0 else None
        requests.post(hook, json={"content": content, "embeds": embeds, "allowed_mentions": EVERYONE},
                      timeout=30).raise_for_status()


def daily_summary(todays, status, site_url=None, todays_updates=()):
    """End-of-day check-in: today's new matches, or 'no new listings today', plus a count of updates."""
    hook = os.environ.get("DISCORD_WEBHOOK_URL")
    if not hook:
        return
    if not todays:
        msg = "🌙 End of day: no new listings today."
    else:
        lines = [f"• ${int(l['price']):,} · {l.get('beds')}bd/{l.get('baths')}ba · {l.get('address') or l.get('title')} — <{l['url']}>"
                 for l in todays[:10]]
        more = f"\n…and {len(todays) - 10} more" if len(todays) > 10 else ""
        msg = f"@everyone 🌙 End of day: {len(todays)} new matching home(s) today\n" + "\n".join(lines) + more
    if todays_updates:
        n = len(todays_updates)
        msg += f"\nAlso {n} update{'s' if n != 1 else ''} today on homes you've seen (posted above)."
    if site_url:
        msg += f"\nAll matches: {site_url}"
    # ping only when there is something new; the quiet "no new listings" check-in doesn't ping
    mentions = EVERYONE if todays else {"parse": []}
    requests.post(hook, json={"content": msg[:1990], "allowed_mentions": mentions}, timeout=30).raise_for_status()


def update_lines(changes, known):
    """One line per change: '• address: text — <url>'."""
    lines = []
    for ch in changes:
        l = known[ch["id"]]
        name = re.sub(r",\s*Arlington,\s*VA\s*\d*$", "", l.get("address") or l.get("title") or "")
        lines.append(f"• {name}: {ch['text']} — <{l['url']}>")
    return lines


def updates(changes, known, site_url=None, post=True):
    """Post '📝 Updates on homes you've seen' (20 lines per message). Pings only for good news.
    Returns the message texts (so they can be checked without posting: post=False)."""
    hook = os.environ.get("DISCORD_WEBHOOK_URL")
    lines = update_lines(changes, known)
    ping = any(ch["ping"] for ch in changes)
    msgs = []
    for i in range(0, len(lines), 20):
        head = ("@everyone " if ping and i == 0 else "") + ("📝 **Updates on homes you've seen**" if i == 0 else "📝 (continued)")
        msg = head + "\n" + "\n".join(lines[i:i + 20])
        if site_url and i + 20 >= len(lines):
            msg += f"\nAll matches: {site_url}"
        msgs.append(msg[:1990])
    if post and hook:
        for i, msg in enumerate(msgs):
            requests.post(hook, json={"content": msg, "allowed_mentions": EVERYONE if ping and i == 0 else {"parse": []}},
                          timeout=30).raise_for_status()
    return msgs


def heartbeat(status, site_url=None):
    """Post a short 'scan ran, nothing new' message."""
    hook = os.environ.get("DISCORD_WEBHOOK_URL")
    if not hook:
        return
    from datetime import datetime
    now = datetime.now()
    when = f"{now:%a %b} {now.day}, {now.hour % 12 or 12}:{now:%M %p}"  # portable (no %-d on Windows)
    src = ", ".join(f"{k} {v}" for k, v in status.items())
    msg = f"🔎 Scan done {when}: no new listings. ({src})"
    if site_url:
        msg += f"\nAll matches: {site_url}"
    requests.post(hook, json={"content": msg}, timeout=30).raise_for_status()
