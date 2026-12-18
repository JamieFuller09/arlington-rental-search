"""Metro stations and walking-time estimates."""
import math

# Arlington-area Metro stations (lat, lon, lines)
STATIONS = {
    "Rosslyn": (38.8964, -77.0712, {"orange", "silver", "blue"}),
    "Court House": (38.8909, -77.0846, {"orange", "silver"}),
    "Clarendon": (38.8867, -77.0954, {"orange", "silver"}),
    "Virginia Square": (38.8829, -77.1030, {"orange", "silver"}),
    "Ballston": (38.8821, -77.1117, {"orange", "silver"}),
    "East Falls Church": (38.8859, -77.1568, {"orange", "silver"}),
    "Arlington Cemetery": (38.8843, -77.0632, {"blue"}),
    "Pentagon": (38.8691, -77.0538, {"blue", "yellow"}),
    "Pentagon City": (38.8630, -77.0597, {"blue", "yellow"}),
    "Crystal City": (38.8580, -77.0511, {"blue", "yellow"}),
}

WALK_M_PER_MIN = 80      # ~3 mph
DETOUR = 1.3             # street grid vs straight line


def meters(a, b):
    r = 6371000
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def walk_min(a, b):
    return meters(a, b) * DETOUR / WALK_M_PER_MIN


def nearest_station(lat, lon, lines=None):
    best = None
    for name, (slat, slon, slines) in STATIONS.items():
        if lines and not (slines & set(lines)):
            continue
        m = walk_min((lat, lon), (slat, slon))
        if best is None or m < best[1]:
            best = (name, m)
    return best
