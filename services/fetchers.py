"""
Live data fetchers. All sources are free and open; none require an API key
except the optional NASA FIRMS hotspot feed.

  Open-Meteo forecast / air-quality / marine / flood (GloFAS) / archive (ERA5)
  USGS FDSN earthquake service
  GDACS (Global Disaster Alert and Coordination System)
  NASA EONET natural events, NASA FIRMS active fires (optional key)
  NDMA SACHET - India's official CAP alert feed (IMD, CWC, INCOIS, state SDMAs)
  Google News RSS
"""
import csv
import html
import io
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

import config
from config import INDIA_REGION, INDIAN_OCEAN_REGION, LOCATIONS, MARINE_POINTS, RIVER_POINTS
from services.geo import in_box, nearest_location

_session = requests.Session()
_session.headers.update({"User-Agent": config.USER_AGENT})

OM_FORECAST = "https://api.open-meteo.com/v1/forecast"
OM_AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
OM_MARINE = "https://marine-api.open-meteo.com/v1/marine"
OM_FLOOD = "https://flood-api.open-meteo.com/v1/flood"
OM_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------
def _get(url, params=None, retries=2, timeout=None):
    last = None
    for attempt in range(retries + 1):
        try:
            r = _session.get(url, params=params, timeout=timeout or config.HTTP_TIMEOUT)
            if r.status_code == 429:
                raise RuntimeError("rate limited (HTTP 429)")
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise last


def get_json(url, params=None, **kw):
    return _get(url, params, **kw).json()


def get_text(url, params=None, **kw):
    r = _get(url, params, **kw)
    r.encoding = r.encoding or "utf-8"
    return r.text


def _chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _open_meteo_multi(url, points, params, chunk=25):
    """Query Open-Meteo for many coordinates at once; returns {point_id: response}."""
    out = {}
    for group in _chunks(points, chunk):
        p = dict(params)
        p["latitude"] = ",".join(str(x["lat"]) for x in group)
        p["longitude"] = ",".join(str(x["lon"]) for x in group)
        data = get_json(url, p)
        if isinstance(data, dict):
            data = [data]
        for pt, d in zip(group, data):
            out[pt["id"]] = d
    return out


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Weather (Open-Meteo)
# ---------------------------------------------------------------------------
def fetch_weather():
    params = {
        "timezone": "Asia/Kolkata",
        "past_days": 2,
        "forecast_days": 7,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,"
                   "wind_speed_10m,wind_gusts_10m,cloud_cover",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,precipitation_sum,"
                 "snowfall_sum,precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max,"
                 "et0_fao_evapotranspiration,relative_humidity_2m_min",
        "hourly": "precipitation,cape,visibility,soil_moisture_0_to_1cm",
    }
    return _open_meteo_multi(OM_FORECAST, LOCATIONS, params)


def fetch_air():
    params = {
        "timezone": "Asia/Kolkata",
        "forecast_days": 3,
        "current": "pm2_5,pm10,us_aqi,dust",
        "hourly": "pm2_5,pm10,dust",
    }
    return _open_meteo_multi(OM_AIR, LOCATIONS, params)


def fetch_marine():
    params = {"timezone": "Asia/Kolkata", "forecast_days": 7,
              "daily": "wave_height_max,swell_wave_height_max,wave_period_max"}
    return _open_meteo_multi(OM_MARINE, MARINE_POINTS, params)


def fetch_flood():
    params = {"daily": "river_discharge", "past_days": 30, "forecast_days": 10}
    return _open_meteo_multi(OM_FLOOD, RIVER_POINTS, params)


HISTORY_VARS = ["temperature_2m_max", "temperature_2m_min", "precipitation_sum", "et0_fao_evapotranspiration"]


def fetch_history():
    """
    Last ~92 days (drought water balance + AI anomaly training data).
    ERA5 archive is the primary source; its last few days lag, so gaps are
    filled from the forecast model's past_days analysis.
    """
    today = date.today()
    start = today - timedelta(days=92)
    archive = _open_meteo_multi(OM_ARCHIVE, LOCATIONS, {
        "timezone": "Asia/Kolkata", "start_date": start.isoformat(),
        "end_date": (today - timedelta(days=1)).isoformat(), "daily": ",".join(HISTORY_VARS)})
    recent = _open_meteo_multi(OM_FORECAST, LOCATIONS, {
        "timezone": "Asia/Kolkata", "past_days": 14, "forecast_days": 1, "daily": ",".join(HISTORY_VARS)})
    out = {}
    for loc in LOCATIONS:
        a = (archive.get(loc["id"]) or {}).get("daily") or {}
        r = (recent.get(loc["id"]) or {}).get("daily") or {}
        rmap = {t: i for i, t in enumerate(r.get("time") or [])}
        merged = {"time": list(a.get("time") or [])}
        for var in HISTORY_VARS:
            vals = list(a.get(var) or [None] * len(merged["time"]))
            for i, t in enumerate(merged["time"]):
                if vals[i] is None and t in rmap:
                    vals[i] = (r.get(var) or [None] * len(rmap))[rmap[t]]
            merged[var] = vals
        out[loc["id"]] = {"daily": merged}
    return out


def fetch_climatology(years=6):
    """
    Precipitation for the same 90-day calendar window in previous years
    (ERA5 archive), used as the 'normal' for drought departure.
    Cached on disk for a week because normals barely move.
    """
    today = date.today()
    week_key = today.strftime("%G-W%V")
    os.makedirs(config.DATA_DIR, exist_ok=True)
    cache_file = os.path.join(config.DATA_DIR, f"climatology_{week_key}.json")
    if os.path.exists(cache_file):
        with open(cache_file, "r", encoding="utf-8") as f:
            return json.load(f)

    end = today - timedelta(days=1)
    start = end - timedelta(days=89)
    totals = {l["id"]: [] for l in LOCATIONS}
    for k in range(1, years + 1):
        try:
            s, e = start.replace(year=start.year - k), end.replace(year=end.year - k)
        except ValueError:  # 29 Feb
            s, e = (start - timedelta(days=1)).replace(year=start.year - k), (end - timedelta(days=1)).replace(year=end.year - k)
        res = _open_meteo_multi(OM_ARCHIVE, LOCATIONS, {
            "start_date": s.isoformat(), "end_date": e.isoformat(),
            "daily": "precipitation_sum", "timezone": "Asia/Kolkata"})
        for lid, d in res.items():
            vals = [v for v in d.get("daily", {}).get("precipitation_sum", []) if v is not None]
            if vals:
                totals[lid].append(round(sum(vals), 1))
    out = {"window_days": 90, "years": years, "totals": totals, "generated": _iso(datetime.now(timezone.utc))}
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(out, f)
    # clean old cache files
    for fn in os.listdir(config.DATA_DIR):
        if fn.startswith("climatology_") and fn != os.path.basename(cache_file):
            try:
                os.remove(os.path.join(config.DATA_DIR, fn))
            except OSError:
                pass
    return out


# ---------------------------------------------------------------------------
# Earthquakes / tsunami (USGS)
# ---------------------------------------------------------------------------
USGS = "https://earthquake.usgs.gov/fdsnws/event/1/query"
_OCEAN_WORDS = re.compile(r"\b(sea|ocean|bay|gulf|islands?|coast|ridge|strait|trench|off)\b", re.I)


def _norm_quake(f):
    p, g = f["properties"], f["geometry"]["coordinates"]
    lon, lat, depth = g[0], g[1], g[2] if len(g) > 2 else None
    return {
        "id": f["id"],
        "mag": p.get("mag"),
        "mag_type": p.get("magType"),
        "place": p.get("place") or "Unknown",
        "time": _iso(datetime.fromtimestamp(p["time"] / 1000, timezone.utc)),
        "time_ms": p["time"],
        "lat": lat, "lon": lon, "depth_km": depth,
        "url": p.get("url"),
        "tsunami_flag": bool(p.get("tsunami")),
        "felt": p.get("felt"),
        "pager": p.get("alert"),
        "sig": p.get("sig"),
        "nearest": nearest_location(lat, lon),
    }


def fetch_earthquakes():
    start = datetime.now(timezone.utc) - timedelta(days=7)
    data = get_json(USGS, {
        "format": "geojson", "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
        "minlatitude": INDIA_REGION["min_lat"], "maxlatitude": INDIA_REGION["max_lat"],
        "minlongitude": INDIA_REGION["min_lon"], "maxlongitude": INDIA_REGION["max_lon"],
        "minmagnitude": 2.5, "orderby": "time", "limit": 500,
    })
    return [_norm_quake(f) for f in data.get("features", [])]


def fetch_tsunami_sources():
    """Large shallow quakes anywhere in the Indian Ocean in the last 48 h."""
    start = datetime.now(timezone.utc) - timedelta(hours=48)
    data = get_json(USGS, {
        "format": "geojson", "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
        "minlatitude": INDIAN_OCEAN_REGION["min_lat"], "maxlatitude": INDIAN_OCEAN_REGION["max_lat"],
        "minlongitude": INDIAN_OCEAN_REGION["min_lon"], "maxlongitude": INDIAN_OCEAN_REGION["max_lon"],
        "minmagnitude": 6.0, "orderby": "time",
    })
    out = []
    for f in data.get("features", []):
        q = _norm_quake(f)
        oceanic = bool(_OCEAN_WORDS.search(q["place"]))
        q["oceanic"] = oceanic
        q["tsunamigenic"] = bool(q["tsunami_flag"] or (q["mag"] and q["mag"] >= 6.5 and oceanic
                                                     and (q["depth_km"] or 0) <= 100))
        out.append(q)
    return out


# ---------------------------------------------------------------------------
# GDACS
# ---------------------------------------------------------------------------
GDACS = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH"
GDACS_TYPES = {"TC": "cyclone", "EQ": "earthquake", "FL": "flood", "VO": "volcano", "DR": "drought", "WF": "forest_fire"}
GDACS_BOX = {"min_lat": -10.0, "max_lat": 40.0, "min_lon": 55.0, "max_lon": 105.0}


def fetch_gdacs():
    today = date.today()
    data = get_json(GDACS, {
        "eventlist": "TC;EQ;FL;VO;DR;WF",
        "fromDate": (today - timedelta(days=21)).isoformat(),
        "toDate": (today + timedelta(days=1)).isoformat(),
        "alertlevel": "green;orange;red",
    })
    out = []
    for f in data.get("features", []):
        p = f.get("properties", {})
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        lon, lat = coords[0], coords[1]
        affected = [c.get("iso3") for c in (p.get("affectedcountries") or [])]
        if lat is None:
            continue
        if not ("IND" in affected or p.get("iso3") == "IND" or in_box(lat, lon, GDACS_BOX)):
            continue
        sev = p.get("severitydata") or {}
        out.append({
            "id": f"{p.get('eventtype')}{p.get('eventid')}",
            "type": p.get("eventtype"),
            "hazard": GDACS_TYPES.get(p.get("eventtype"), "other"),
            "name": p.get("name"),
            "alert": (p.get("alertlevel") or "green").lower(),
            "country": p.get("country"),
            "india_affected": "IND" in affected or p.get("iso3") == "IND",
            "lat": lat, "lon": lon,
            "from": p.get("fromdate"), "to": p.get("todate"),
            "current": str(p.get("iscurrent")).lower() == "true",
            "severity": sev.get("severitytext"),
            "severity_value": sev.get("severity"),
            "url": (p.get("url") or {}).get("report"),
            "icon": p.get("icon"),
        })
    out.sort(key=lambda e: e.get("to") or "", reverse=True)
    return out


# ---------------------------------------------------------------------------
# NASA EONET + FIRMS
# ---------------------------------------------------------------------------
EONET = "https://eonet.gsfc.nasa.gov/api/v3/events"
EONET_MAP = {"wildfires": "forest_fire", "severeStorms": "cyclone", "volcanoes": "volcano", "floods": "flood",
             "landslides": "landslide", "earthquakes": "earthquake", "drought": "drought", "snow": "snowfall",
             "dustHaze": "dust_storm", "seaLakeIce": "other", "tempExtremes": "heatwave"}


def fetch_eonet():
    data = get_json(EONET, {"status": "open", "days": 30, "bbox": "60,40,100,0"})
    out = []
    for e in data.get("events", []):
        geoms = e.get("geometry") or []
        if not geoms:
            continue
        g = geoms[-1]
        c = g.get("coordinates")
        if g.get("type") != "Point" or not c:
            continue
        cat = (e.get("categories") or [{}])[0].get("id", "other")
        out.append({
            "id": e.get("id"), "title": e.get("title"), "category": cat,
            "hazard": EONET_MAP.get(cat, "other"),
            "lat": c[1], "lon": c[0], "date": g.get("date"),
            "url": (e.get("sources") or [{}])[0].get("url") or e.get("link"),
        })
    return out


def fetch_fires():
    if not config.FIRMS_MAP_KEY:
        return None  # optional source disabled
    url = (f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{config.FIRMS_MAP_KEY}"
           f"/VIIRS_SNPP_NRT/68,6,98,37/1")
    text = get_text(url)
    rows = list(csv.DictReader(io.StringIO(text)))
    out = []
    for r in rows:
        try:
            out.append({"lat": float(r["latitude"]), "lon": float(r["longitude"]),
                        "frp": float(r.get("frp") or 0), "confidence": r.get("confidence"),
                        "date": r.get("acq_date"), "time": r.get("acq_time")})
        except (KeyError, ValueError):
            continue
    out.sort(key=lambda x: x["frp"], reverse=True)
    return out[:3000]


# ---------------------------------------------------------------------------
# NDMA SACHET (official CAP alerts)
# ---------------------------------------------------------------------------
SACHET = "https://sachet.ndma.gov.in/cap_public_website/rss/rss_india.xml"
_SACHET_ITEM = re.compile(
    r'<dd>\s*<a href="([^"]+)">(.*?)</a>\s*</dd>\s*<dt>.*?<span class="comments">(.*?)</span>', re.S)


def fetch_sachet():
    text = get_text(SACHET)
    items = []
    if text.lstrip().startswith("<?xml") or "<rss" in text[:500]:
        root = ET.fromstring(text.encode("utf-8"))
        for it in root.iter("item"):
            items.append((it.findtext("link") or "", it.findtext("title") or "", it.findtext("pubDate") or ""))
    else:
        items = [(m.group(1), m.group(2), m.group(3)) for m in _SACHET_ITEM.finditer(text)]

    from services.ai import classify_alert_text  # local import avoids cycle
    out, seen = [], set()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
    for link, title, pub in items:
        title = html.unescape(re.sub(r"<[^>]+>", "", title)).strip()
        if not title or title in seen:
            continue
        seen.add(title)
        try:
            dt = parsedate_to_datetime(pub.strip())
        except (TypeError, ValueError):
            dt = datetime.now(timezone.utc)
        if dt < cutoff:
            continue
        hazard, severity = classify_alert_text(title)
        out.append({"title": title, "url": html.unescape(link), "time": _iso(dt),
                    "hazard": hazard, "severity": severity, "source": "NDMA SACHET (CAP)"})
    out.sort(key=lambda x: x["time"], reverse=True)
    return out[:250]


# ---------------------------------------------------------------------------
# News (Google News RSS)
# ---------------------------------------------------------------------------
GNEWS = "https://news.google.com/rss/search"
NEWS_QUERIES = [
    '(flood OR cyclone OR earthquake OR landslide OR cloudburst) India when:2d',
    '("heavy rain" OR heatwave OR "cold wave" OR thunderstorm OR lightning) India when:2d',
    '(IMD warning OR "red alert" OR "orange alert" OR NDRF OR NDMA) when:2d',
    '("forest fire" OR drought OR avalanche OR tsunami OR "dense fog" OR "air quality" OR "dust storm") India when:3d',
]


def fetch_news():
    from services.ai import analyse_news  # local import avoids cycle
    items, seen = [], set()
    for q in NEWS_QUERIES:
        try:
            xml_text = get_text(GNEWS, {"q": q, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"}, retries=1)
            root = ET.fromstring(xml_text.encode("utf-8"))
        except Exception:  # noqa: BLE001  one failed query should not kill the feed
            continue
        for it in root.iter("item"):
            title = html.unescape(it.findtext("title") or "").strip()
            source = it.findtext("source") or ""
            if source and title.endswith(" - " + source):
                title = title[: -(len(source) + 3)]
            key = re.sub(r"[^a-z0-9]", "", title.lower())[:80]
            if not title or key in seen:
                continue
            seen.add(key)
            try:
                dt = parsedate_to_datetime(it.findtext("pubDate"))
            except (TypeError, ValueError):
                dt = datetime.now(timezone.utc)
            items.append({"title": title, "url": it.findtext("link"), "source": source, "time": _iso(dt)})
    if not items:
        raise RuntimeError("no news items retrieved")
    items.sort(key=lambda x: x["time"], reverse=True)
    items = items[:200]
    return analyse_news(items)
