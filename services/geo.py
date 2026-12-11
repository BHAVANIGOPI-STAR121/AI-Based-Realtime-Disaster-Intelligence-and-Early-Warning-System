"""Geo helpers."""
import math

from config import LOCATIONS


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest(lat, lon, points):
    best, best_d = None, float("inf")
    for p in points:
        d = haversine_km(lat, lon, p["lat"], p["lon"])
        if d < best_d:
            best, best_d = p, d
    return best, best_d


def nearest_location(lat, lon):
    loc, d = nearest(lat, lon, LOCATIONS)
    return {"id": loc["id"], "name": loc["name"], "state": loc["state"], "distance_km": round(d)}


def in_box(lat, lon, box):
    return box["min_lat"] <= lat <= box["max_lat"] and box["min_lon"] <= lon <= box["max_lon"]
