"""
Multi-hazard risk engine.

Fuses forecast fields, observations and event feeds into a 0-100 risk score
per hazard per location (fuzzy piecewise-linear membership functions,
thresholds aligned with IMD / INCOIS / CPCB criteria), maps scores to IMD
colour levels and produces alerts, KPIs and an AI situation briefing.
"""
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np

from config import ADVICE, HAZARDS, HAZARD_BY_ID, LEVELS, LOCATIONS, MARINE_POINTS, RIVER_POINTS
from services.ai import detect_anomalies, generate_briefing
from services.geo import haversine_km, nearest

IST = timezone(timedelta(hours=5, minutes=30))


def ist_today():
    return datetime.now(IST).strftime("%Y-%m-%d")


def interp(x, pts):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return 0.0
    xs, ys = zip(*pts)
    return float(np.interp(x, xs, ys))


def level_of(score):
    lvl = LEVELS[0]
    for l in LEVELS:
        if score >= l["min"]:
            lvl = l
    return lvl["id"]


def day_label(d):
    try:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%a %d %b")
    except (TypeError, ValueError):
        return d or ""


def _v(arr, i, default=None):
    try:
        v = arr[i]
        return default if v is None else v
    except (IndexError, TypeError):
        return default


def _hourly_by_day(hourly, key, agg):
    out = defaultdict(list)
    for t, v in zip(hourly.get("time", []), hourly.get(key, []) or []):
        if v is not None:
            out[t[:10]].append(v)
    return {d: agg(vals) for d, vals in out.items() if vals}


def _r(score, date=None, summary="", source="model"):
    score = int(round(max(0.0, min(100.0, score))))
    return {"score": score, "level": level_of(score), "date": date, "summary": summary, "source": source}


def _best(cands):
    return max(cands, key=lambda c: c["score"]) if cands else _r(0)


# ---------------------------------------------------------------------------
# NAQI (CPCB National Air Quality Index)
# ---------------------------------------------------------------------------
_PM25 = [(0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200), (90, 120, 200, 300), (120, 250, 300, 400), (250, 500, 400, 500)]
_PM10 = [(0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200), (250, 350, 200, 300), (350, 430, 300, 400), (430, 800, 400, 500)]


def _subindex(c, table):
    if c is None:
        return 0
    for lo, hi, ilo, ihi in table:
        if c <= hi:
            return ilo + (c - lo) * (ihi - ilo) / (hi - lo)
    return 500


def naqi(pm25, pm10):
    return int(round(max(_subindex(pm25, _PM25), _subindex(pm10, _PM10))))


def naqi_category(aqi):
    for lim, name in [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"), (400, "Very Poor")]:
        if aqi <= lim:
            return name
    return "Severe"


# ---------------------------------------------------------------------------
# River (GloFAS) assessment
# ---------------------------------------------------------------------------
def assess_rivers(flood_raw, today):
    out = []
    for rp in RIVER_POINTS:
        d = (flood_raw or {}).get(rp["id"], {}).get("daily") or {}
        times, q = d.get("time") or [], d.get("river_discharge") or []
        past = [v for t, v in zip(times, q) if v is not None and t < today]
        fut = [(t, v) for t, v in zip(times, q) if v is not None and t >= today][:7]
        if len(past) < 5 or not fut:
            continue
        base = float(np.median(past)) or 0.01
        peak_t, peak = max(fut, key=lambda x: x[1])
        now_v = fut[0][1]
        ratio = peak / base
        score = interp(ratio, [(1.0, 0), (1.5, 15), (2.0, 30), (3.0, 50), (5.0, 72), (8.0, 90), (12.0, 100)])
        if peak < 50:  # tiny flows: not meaningful
            score *= 0.3
        trend = "rising" if peak > now_v * 1.15 else "falling" if fut[-1][1] < now_v * 0.85 else "steady"
        out.append({**rp, "score": int(round(score)), "level": level_of(score), "ratio": round(ratio, 2),
                    "current": round(now_v, 1), "peak": round(peak, 1), "peak_date": peak_t, "baseline": round(base, 1),
                    "trend": trend,
                    "series": {"time": times, "discharge": q}})
    return out


def assess_marine(marine_raw, today):
    out = {}
    for mp in MARINE_POINTS:
        d = (marine_raw or {}).get(mp["id"], {}).get("daily") or {}
        cands = []
        for i, t in enumerate(d.get("time") or []):
            if t < today:
                continue
            wh = _v(d.get("wave_height_max"), i)
            if wh is None:
                continue
            s = interp(wh, [(0, 0), (2.0, 10), (2.5, 25), (3.5, 45), (4.5, 62), (6, 80), (8, 100)])
            cands.append(_r(s, t, f"waves up to {wh:.1f} m ({mp['name']}) on {day_label(t)}"))
        best = _best(cands[:5])
        out[mp["id"]] = {**mp, **best,
                         "wave_max": max([v for v in (d.get("wave_height_max") or []) if v is not None], default=None)}
    return out


# ---------------------------------------------------------------------------
# Per-location assessment
# ---------------------------------------------------------------------------
def _terrain(loc):
    t = loc["tags"]
    if "himalaya" in t:
        return "himalaya"
    if "hills" in t:
        return "hills"
    if "coastal" in t:
        return "coastal"
    return "plains"


def assess_location(loc, ctx):
    today = ctx["today"]
    w = ctx["weather"].get(loc["id"]) or {}
    d = w.get("daily") or {}
    hrs = w.get("hourly") or {}
    times = d.get("time") or []
    idx = [i for i, t in enumerate(times) if t >= today][:5]
    terrain = _terrain(loc)
    tags = loc["tags"]
    S = {}

    if times:
        hp_max = _hourly_by_day(hrs, "precipitation", max)
        cape_max = _hourly_by_day(hrs, "cape", max)
        # 2nd-lowest hour: a single pessimistic model hour should not trigger fog
        vis_min = _hourly_by_day(hrs, "visibility", lambda v: sorted(v)[1] if len(v) > 1 else v[0])
        sm_mean = _hourly_by_day(hrs, "soil_moisture_0_to_1cm", lambda v: sum(v) / len(v))
        P = [_v(d.get("precipitation_sum"), i, 0.0) for i in range(len(times))]

        c = defaultdict(list)
        for i in idx:
            t = times[i]
            dl = day_label(t)
            p = P[i]
            tmax = _v(d.get("temperature_2m_max"), i)
            tmin = _v(d.get("temperature_2m_min"), i)
            app = _v(d.get("apparent_temperature_max"), i)
            gust = _v(d.get("wind_gusts_10m_max"), i, 0)
            wind = _v(d.get("wind_speed_10m_max"), i, 0)
            code = _v(d.get("weather_code"), i, 0)
            snow = _v(d.get("snowfall_sum"), i, 0)
            rhmin = _v(d.get("relative_humidity_2m_min"), i, 50)
            acc3 = sum(P[max(0, i - 2): i + 1])

            # Thunderstorm & lightning
            cape = cape_max.get(t, 0)
            code_s = {95: 55, 96: 75, 99: 85}.get(int(code), 0)
            cape_s = interp(cape, [(0, 0), (500, 10), (1000, 30), (2000, 55), (3000, 75), (4000, 92)])
            if p < 0.5:
                cape_s *= 0.5
            ts = max(code_s, cape_s) + (10 if gust >= 60 and max(code_s, cape_s) > 20 else 0)
            c["thunderstorm"].append(_r(ts, t, f"{'thunderstorm forecast' if code_s else 'convective instability'}, "
                                                f"CAPE {cape:.0f} J/kg, gusts {gust:.0f} km/h on {dl}"))

            # Heavy rain (IMD 24h categories)
            hr = interp(p, [(0, 0), (20, 8), (40, 20), (64.5, 35), (115.5, 55), (204.5, 80), (300, 100)])
            cat = ("extremely heavy" if p >= 204.5 else "very heavy" if p >= 115.6 else "heavy" if p >= 64.5
                   else "moderate" if p >= 15.6 else "light")
            c["heavy_rain"].append(_r(hr, t, f"{p:.0f} mm ({cat}) on {dl}"))

            # Cloudburst (extreme hourly intensity, amplified in mountains)
            hmax = hp_max.get(t, 0)
            cb = interp(hmax, [(0, 0), (15, 10), (30, 35), (50, 60), (75, 80), (100, 100)])
            cb *= 1.0 if terrain in ("hills", "himalaya") else 0.5
            c["cloudburst"].append(_r(cb, t, f"peak intensity {hmax:.0f} mm/h on {dl}"))

            # Strong wind / squall
            sw = interp(gust, [(0, 0), (40, 10), (50, 25), (62, 45), (75, 55), (88, 65), (118, 82), (165, 100)])
            c["strong_wind"].append(_r(sw, t, f"gusts {gust:.0f} km/h on {dl}"))

            # Cyclone signature (coastal): sustained winds + rain
            if "coastal" in tags:
                cy = interp(wind, [(30, 0), (50, 30), (62, 50), (89, 70), (118, 88), (166, 100)])
                cy *= min(1.0, 0.5 + p / 100)
                c["cyclone"].append(_r(cy, t, f"sustained winds {wind:.0f} km/h with {p:.0f} mm rain on {dl}"))

            # Heatwave (terrain dependent, IMD absolute criteria) + heat index
            if tmax is not None:
                curve = {"plains": [(38, 0), (40, 22), (42, 35), (45, 60), (47, 80), (49, 100)],
                         "coastal": [(35, 0), (37, 25), (39, 45), (41, 70), (43, 90)],
                         "hills": [(30, 0), (33, 25), (36, 50), (38, 75), (40, 95)],
                         "himalaya": [(25, 0), (30, 30), (33, 55), (36, 80)]}[terrain]
                hw = interp(tmax, curve)
                if app is not None:
                    hw = max(hw, interp(app, [(40, 0), (46, 35), (52, 60), (58, 85), (62, 100)]))
                c["heatwave"].append(_r(hw, t, f"max {tmax:.1f}°C (feels {app if app is not None else tmax:.0f}°C) on {dl}"))

            # Cold wave
            if tmin is not None:
                curve = {"plains": [(-2, 100), (0, 92), (2, 80), (4, 62), (7, 35), (10, 15), (12, 0)],
                         "coastal": [(4, 80), (8, 50), (12, 20), (15, 0)],
                         "hills": [(-15, 100), (-10, 82), (-5, 55), (-2, 35), (0, 20), (3, 0)],
                         "himalaya": [(-25, 100), (-20, 75), (-15, 50), (-10, 25), (-5, 0)]}[terrain]
                c["coldwave"].append(_r(interp(tmin, curve), t, f"min {tmin:.1f}°C on {dl}"))

            # Snowfall (cm)
            if snow:
                sn = interp(snow, [(0, 0), (2, 20), (5, 40), (15, 65), (30, 85), (50, 100)])
                c["snowfall"].append(_r(sn, t, f"{snow:.1f} cm snow on {dl}"))

            # Avalanche (himalaya): 3-day snow load + warming
            if terrain == "himalaya":
                snow3 = sum(_v(d.get("snowfall_sum"), j, 0) for j in range(max(0, i - 2), i + 1))
                av = interp(snow3, [(0, 0), (10, 25), (25, 50), (50, 75), (80, 100)])
                if av > 0 and tmax is not None and tmax > 2:
                    av += 10
                c["avalanche"].append(_r(av, t, f"{snow3:.0f} cm fresh snow in 3 days, max {tmax}°C on {dl}"))

            # Fog
            if t in vis_min:
                vm = vis_min[t]
                fg = interp(vm, [(0, 100), (50, 85), (200, 60), (500, 30), (1000, 10), (2000, 0)])
                c["fog"].append(_r(fg, t, f"visibility down to {vm:.0f} m on {dl}"))

            # Flood (local accumulation)
            fl = interp(acc3, [(0, 0), (75, 15), (150, 40), (250, 65), (400, 90)])
            if "urban" in tags:
                fl *= 1.1
            c["flood"].append(_r(fl, t, f"{acc3:.0f} mm rain in 72 h ending {dl}"))

            # Landslide (rain-triggered, susceptibility weighted)
            prone = 1.0 if "landslide" in tags else 0.6 if terrain in ("hills", "himalaya") else 0.12
            ls = interp(acc3, [(0, 0), (50, 15), (100, 35), (150, 55), (250, 80), (350, 100)]) * prone
            if sm_mean.get(t, 0) >= 0.35:
                ls *= 1.15
            c["landslide"].append(_r(ls, t, f"{acc3:.0f} mm in 72 h, soil moisture "
                                             f"{sm_mean.get(t, 0):.2f} m³/m³ on {dl}"))

            # Forest fire danger (Angström/FWI-inspired)
            if tmax is not None:
                dry = ctx["dry_days"].get(loc["id"], 0) + sum(1 for j in idx if j <= i and P[j] < 2 and j > idx[0])
                fi = (0.30 * interp(tmax, [(20, 0), (30, 30), (38, 70), (44, 100)])
                      + 0.35 * interp(rhmin, [(15, 100), (25, 70), (40, 30), (60, 0)])
                      + 0.15 * interp(wind, [(5, 0), (20, 40), (40, 100)])
                      + 0.20 * interp(dry, [(0, 0), (5, 30), (15, 70), (30, 100)]))
                if p >= 5:
                    fi *= 0.3
                fi *= 1.0 if "forest" in tags else 0.45
                c["forest_fire"].append(_r(fi, t, f"fire weather: {tmax:.0f}°C, RH {rhmin:.0f}%, "
                                                   f"{dry} dry days, wind {wind:.0f} km/h on {dl}"))

        for k, v in c.items():
            S[k] = _best(v)

    # Air quality & dust (Open-Meteo CAMS)
    aq = ctx["air"].get(loc["id"]) or {}
    if aq:
        cur = aq.get("current") or {}
        ah = aq.get("hourly") or {}
        pm25_d = _hourly_by_day(ah, "pm2_5", lambda v: sum(v) / len(v))
        pm10_d = _hourly_by_day(ah, "pm10", lambda v: sum(v) / len(v))
        dust_d = _hourly_by_day(ah, "dust", max)
        cands_aq, cands_dust = [], []
        for t in sorted(pm25_d):
            if t < today:
                continue
            a = naqi(pm25_d.get(t), pm10_d.get(t))
            sc = interp(a, [(100, 0), (200, 25), (300, 52), (400, 76), (500, 100)])
            cands_aq.append(_r(sc, t, f"AQI {a} ({naqi_category(a)}), PM2.5 {pm25_d[t]:.0f} µg/m³ on {day_label(t)}"))
            dmax = dust_d.get(t, 0)
            gust = 0
            if times and t in times:
                gust = _v(d.get("wind_gusts_10m_max"), times.index(t), 0)
            ds = interp(dmax, [(0, 0), (150, 10), (400, 35), (800, 60), (1500, 85), (2500, 100)])
            ds = ds + 10 if (gust >= 40 and ds > 15) else ds * 0.8
            cands_dust.append(_r(ds, t, f"dust {dmax:.0f} µg/m³, gusts {gust:.0f} km/h on {day_label(t)}"))
        S["air_pollution"] = _best(cands_aq)
        S["dust_storm"] = _best(cands_dust)
        ctx["aqi_now"][loc["id"]] = naqi(cur.get("pm2_5"), cur.get("pm10"))

    # Marine (nearest offshore point within 300 km)
    if "coastal" in tags and ctx["marine"]:
        mp, dist = nearest(loc["lat"], loc["lon"], MARINE_POINTS)
        if dist <= 300 and mp["id"] in ctx["marine"]:
            m = ctx["marine"][mp["id"]]
            S["storm_surge"] = _r(m["score"], m["date"], m["summary"])

    # Rivers (nearest GloFAS point within 120 km)
    if ctx["rivers"]:
        rp, dist = nearest(loc["lat"], loc["lon"], ctx["rivers"])
        if dist <= 120:
            rs = rp["score"] * (1.0 if dist <= 50 else 0.75)
            if rs > S.get("flood", _r(0))["score"]:
                S["flood"] = _r(rs, rp["peak_date"], f"{rp['river']} at {rp['name']}: discharge forecast "
                                                     f"{rp['ratio']}× normal ({rp['trend']})", "GloFAS")

    # Drought (90-day rainfall departure vs ERA5 normal)
    dr = ctx["drought"].get(loc["id"])
    if dr:
        S["drought"] = dr

    # Earthquake shaking (last 24 h)
    best_eq = _r(0)
    for q in ctx["quakes24"]:
        if not q.get("mag"):
            continue
        dist = haversine_km(loc["lat"], loc["lon"], q["lat"], q["lon"])
        R = max(5.0, math.hypot(dist, q.get("depth_km") or 10))
        mmi = 1.5 * q["mag"] - 2.7 * math.log10(R) + 1.0
        sc = interp(mmi, [(2.5, 0), (3.5, 15), (4.5, 40), (5.5, 62), (6.5, 82), (7.5, 100)])
        if sc > best_eq["score"]:
            best_eq = _r(sc, q["time"][:10], f"M{q['mag']:.1f} {dist:.0f} km away, est. intensity "
                                              f"{_roman(mmi)} (MMI)", "USGS")
    S["earthquake"] = best_eq

    # Tsunami (coastal)
    if "coastal" in tags:
        best_ts = _r(0)
        for q in ctx["tsunami"]:
            if not q.get("tsunamigenic"):
                continue
            dist = haversine_km(loc["lat"], loc["lon"], q["lat"], q["lon"])
            m = q["mag"]
            sc = (100 if m >= 8 and dist < 3500 else 85 if m >= 7.5 and dist < 2500 else 65 if m >= 7 and dist < 1500
                  else 40 if dist < 800 else 15)
            eta = dist / 700.0
            if sc > best_ts["score"]:
                best_ts = _r(sc, q["time"][:10], f"M{m:.1f} {q['place']} - {dist:.0f} km, first waves could arrive "
                                                  f"~{eta:.1f} h after origin", "USGS")
        S["tsunami"] = best_ts

    # External event feeds near the location
    for ev in ctx["gdacs"]:
        if not ev.get("current") and ev["alert"] == "green":
            continue
        dist = haversine_km(loc["lat"], loc["lon"], ev["lat"], ev["lon"])
        base = {"green": 35, "orange": 65, "red": 88}.get(ev["alert"], 30)
        hz = ev["hazard"]
        if hz == "cyclone" and "coastal" in tags:
            sc = base * (1.0 if dist < 300 else max(0.0, 1 - (dist - 300) / 900))
        elif hz in ("flood", "drought", "forest_fire") and ev.get("india_affected"):
            sc = base * (1.0 if dist < 250 else max(0.0, 1 - (dist - 250) / 500))
        elif hz == "volcano":
            sc = base * (1.0 if dist < 400 else 0)
        else:
            continue
        if sc > S.get(hz, _r(0))["score"]:
            S[hz] = _r(sc, (ev.get("to") or "")[:10], f"GDACS {ev['alert']} alert: {ev['name']} ({dist:.0f} km)", "GDACS")

    for ev in ctx["eonet"]:
        hz = ev["hazard"]
        if hz not in ("forest_fire", "volcano", "cyclone"):
            continue
        dist = haversine_km(loc["lat"], loc["lon"], ev["lat"], ev["lon"])
        lim = {"forest_fire": 75, "volcano": 400, "cyclone": 500}[hz]
        if dist <= lim:
            sc = 55 if hz != "cyclone" else 50
            if sc > S.get(hz, _r(0))["score"]:
                S[hz] = _r(sc, (ev.get("date") or "")[:10], f"NASA EONET: {ev['title']} ({dist:.0f} km)", "NASA EONET")

    if ctx["fires"]:
        n = sum(1 for f in ctx["fires"] if abs(f["lat"] - loc["lat"]) < 0.6 and abs(f["lon"] - loc["lon"]) < 0.6
                and haversine_km(loc["lat"], loc["lon"], f["lat"], f["lon"]) <= 50)
        if n:
            sc = 45 + min(40, 8 * n)
            if sc > S.get("forest_fire", _r(0))["score"]:
                S["forest_fire"] = _r(sc, today, f"{n} satellite fire hotspot(s) within 50 km (VIIRS, 24 h)", "NASA FIRMS")

    # Official CAP alerts mentioning this location
    short = loc["name"].split(" (")[0]
    for a in ctx["sachet"]:
        if a["hazard"] in HAZARD_BY_ID and re.search(r"\b" + re.escape(short) + r"\b", a["title"], re.I):
            if a["severity"] > S.get(a["hazard"], _r(0))["score"]:
                S[a["hazard"]] = _r(a["severity"], a["time"][:10], "Official: " + a["title"][:160], "NDMA SACHET")

    for h in HAZARDS:
        S.setdefault(h["id"], _r(0))
    return S


def _roman(mmi):
    n = max(1, min(12, int(round(mmi))))
    return ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"][n - 1]


def assess_drought(history, clim, today):
    out, dry_days = {}, {}
    totals = (clim or {}).get("totals") or {}
    for loc in LOCATIONS:
        h = (history.get(loc["id"]) or {}).get("daily") or {}
        times = h.get("time") or []
        pr = h.get("precipitation_sum") or []
        et = h.get("et0_fao_evapotranspiration") or []
        past = [(t, p, e) for t, p, e in zip(times, pr, et) if t < today]
        if not past:
            continue
        last90 = past[-90:]
        valid = [p for _, p, _ in last90 if p is not None]
        if len(valid) < 60:
            continue
        P = sum(valid) * len(last90) / len(valid)
        et_valid = [e for _, _, e in last90 if e is not None]
        PET = sum(et_valid) * len(last90) / max(1, len(et_valid))
        # consecutive dry days (precip < 2 mm) up to today
        dd = 0
        for _, p, _ in reversed(past):
            if (p or 0) >= 2:
                break
            dd += 1
        dry_days[loc["id"]] = dd

        normals = totals.get(loc["id"]) or []
        if len(normals) >= 3:
            normal = float(np.mean(normals))
            if normal >= 25:
                dep = (P / normal - 1) * 100
                sc = interp(dep, [(-95, 95), (-80, 80), (-60, 60), (-40, 35), (-20, 10), (0, 0)])
                sc *= min(1.0, normal / 150)  # dry-season normals carry less weight
                sc = min(sc, 70)  # slow-onset hazard: capped at orange ("be prepared")
                cat = ("large deficient" if dep <= -60 else "deficient" if dep <= -20 else "normal" if dep < 20
                       else "excess")
                out[loc["id"]] = _r(sc, today, f"90-day rain {P:.0f} mm vs normal {normal:.0f} mm "
                                               f"({dep:+.0f}%, {cat}); water deficit {max(0, PET - P):.0f} mm",
                                    "ERA5 + forecast")
                continue
            out[loc["id"]] = _r(0, today, f"dry season: 90-day normal only {normal:.0f} mm "
                                          f"(observed {P:.0f} mm)", "ERA5 + forecast")
        elif PET > 0:
            arid = 1 - P / PET
            out[loc["id"]] = _r(interp(arid, [(0.5, 0), (0.8, 15), (0.95, 30)]), today,
                                f"90-day rain {P:.0f} mm vs evapotranspiration {PET:.0f} mm", "water balance")
    return out, dry_days


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
_anom_cache = {"key": None, "val": {}}


def compute(store):
    today = ist_today()
    weather = store.get_raw("weather") or {}
    history = store.get_raw("history") or {}
    quakes = store.get_raw("earthquakes") or []
    tsunami = store.get_raw("tsunami") or []
    gdacs = store.get_raw("gdacs") or []
    eonet = store.get_raw("eonet") or []
    fires = store.get_raw("fires") or []
    sachet = store.get_raw("sachet") or []
    news = store.get_raw("news") or []
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    quakes24 = [q for q in quakes if q["time_ms"] >= now_ms - 86400_000]

    rivers = assess_rivers(store.get_raw("flood"), today)
    marine = assess_marine(store.get_raw("marine"), today)
    drought, dry_days = assess_drought(history, store.get_raw("climatology"), today)

    ctx = {"today": today, "weather": weather, "air": store.get_raw("air") or {}, "marine": marine,
           "rivers": rivers, "drought": drought, "dry_days": dry_days, "quakes24": quakes24,
           "tsunami": tsunami, "gdacs": gdacs, "eonet": eonet, "fires": fires, "sachet": sachet, "aqi_now": {}}

    locations = []
    for loc in LOCATIONS:
        S = assess_location(loc, ctx)
        ranked = sorted(S.items(), key=lambda kv: -kv[1]["score"])
        s = [v["score"] for _, v in ranked]
        # Overall level = worst single hazard (+ a small nudge when several hazards coincide)
        composite = int(round(min(100, s[0] + 0.05 * s[1])))
        if level_of(composite) != level_of(s[0]):
            composite = s[0]
        cur = (weather.get(loc["id"]) or {}).get("current") or {}
        locations.append({
            "id": loc["id"], "name": loc["name"], "state": loc["state"], "lat": loc["lat"], "lon": loc["lon"],
            "tags": loc["tags"], "composite": composite, "level": level_of(composite),
            "top_hazard": ranked[0][0] if s[0] > 0 else None, "scores": S,
            "current": {"temp": cur.get("temperature_2m"), "feels": cur.get("apparent_temperature"),
                        "rh": cur.get("relative_humidity_2m"), "wind": cur.get("wind_speed_10m"),
                        "gust": cur.get("wind_gusts_10m"), "precip": cur.get("precipitation"),
                        "code": cur.get("weather_code"), "aqi": ctx["aqi_now"].get(loc["id"])},
        })

    # Hazard summaries
    hazards = []
    for h in HAZARDS:
        vals = [(l, l["scores"][h["id"]]) for l in locations]
        top_l, top_s = max(vals, key=lambda x: x[1]["score"])
        affected = sum(1 for _, s in vals if s["score"] >= 25)
        hazards.append({**h, "max_score": top_s["score"], "level": top_s["level"], "affected": affected,
                        "top_location": top_l["name"] if top_s["score"] > 0 else None,
                        "top_summary": top_s["summary"] if top_s["score"] > 0 else "",
                        "counts": {lv["id"]: sum(1 for _, s in vals if s["level"] == lv["id"]) for lv in LEVELS}})

    # Alerts
    alerts = []
    for l in locations:
        for hz, s in l["scores"].items():
            if s["score"] >= 50:
                alerts.append({"id": f"{l['id']}:{hz}:{s['date']}", "hazard": hz, "location": l["name"],
                               "location_id": l["id"], "state": l["state"], "lat": l["lat"], "lon": l["lon"],
                               "score": s["score"], "level": s["level"], "summary": s["summary"], "date": s["date"],
                               "source": s["source"], "advice": ADVICE.get(hz, ""), "kind": "location"})
    for q in quakes24:
        if (q["mag"] or 0) >= 4.5:
            sc = int(interp(q["mag"], [(4.5, 50), (5.5, 65), (6.5, 82), (7.5, 100)]))
            alerts.append({"id": f"eq:{q['id']}", "hazard": "earthquake", "location": q["place"],
                           "location_id": q["nearest"]["id"], "state": q["nearest"]["state"], "lat": q["lat"],
                           "lon": q["lon"], "score": sc, "level": level_of(sc),
                           "summary": f"M{q['mag']:.1f}, depth {q['depth_km']:.0f} km, {q['nearest']['distance_km']} km "
                                      f"from {q['nearest']['name']}", "date": q["time"][:10], "source": "USGS",
                           "advice": ADVICE["earthquake"], "kind": "event", "url": q["url"]})
    for q in tsunami:
        if q.get("tsunamigenic"):
            sc = 90 if q["mag"] >= 7.5 else 70 if q["mag"] >= 7 else 55
            alerts.append({"id": f"ts:{q['id']}", "hazard": "tsunami", "location": q["place"], "location_id": None,
                           "state": "", "lat": q["lat"], "lon": q["lon"], "score": sc, "level": level_of(sc),
                           "summary": f"Potentially tsunamigenic M{q['mag']:.1f} quake (depth {q['depth_km']:.0f} km). "
                                      f"Check INCOIS bulletins.", "date": q["time"][:10], "source": "USGS",
                           "advice": ADVICE["tsunami"], "kind": "event", "url": q["url"]})
    for ev in gdacs:
        if ev["alert"] in ("orange", "red") and ev.get("india_affected") and (ev.get("current") or ev["hazard"] == "cyclone"):
            sc = 65 if ev["alert"] == "orange" else 88
            alerts.append({"id": f"gdacs:{ev['id']}", "hazard": ev["hazard"] if ev["hazard"] in HAZARD_BY_ID else "flood",
                           "location": ev["name"], "location_id": None, "state": ev.get("country") or "", "lat": ev["lat"],
                           "lon": ev["lon"], "score": sc, "level": level_of(sc),
                           "summary": ev.get("severity") or ev["name"], "date": (ev.get("to") or "")[:10],
                           "source": "GDACS", "advice": ADVICE.get(ev["hazard"], ""), "kind": "event", "url": ev["url"]})
    for a in sachet:
        if a["severity"] >= 60 and a["hazard"] in HAZARD_BY_ID:
            alerts.append({"id": "cap:" + str(abs(hash(a["title"]))), "hazard": a["hazard"], "location": "Official CAP",
                           "location_id": None, "state": "", "lat": None, "lon": None, "score": a["severity"],
                           "level": level_of(a["severity"]), "summary": a["title"], "date": a["time"][:10],
                           "source": "NDMA SACHET", "advice": ADVICE.get(a["hazard"], ""), "kind": "official",
                           "url": a["url"]})
    alerts.sort(key=lambda a: (-a["score"], a["date"] or ""))
    alerts = alerts[:200]

    comps = sorted((l["composite"] for l in locations), reverse=True)
    national = int(round(0.5 * comps[0] + 0.5 * float(np.mean(comps[:10])))) if comps else 0
    top_loc = max(locations, key=lambda l: l["composite"]) if locations else None
    lvl_count = defaultdict(int)
    for l in locations:
        for s in l["scores"].values():
            lvl_count[s["level"]] += 1
    biggest = max(quakes24, key=lambda q: q["mag"] or 0) if quakes24 else None
    day_ago = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()

    analysis = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "today": today,
        "kpis": {
            "national_index": national, "national_level": level_of(national),
            "red": lvl_count["red"], "orange": lvl_count["orange"], "yellow": lvl_count["yellow"],
            "quakes_24h": len(quakes24), "quakes_7d": len(quakes),
            "max_quake": biggest["mag"] if biggest else None, "max_quake_place": biggest["place"] if biggest else None,
            "top_location": top_loc["name"] if top_loc else None,
            "top_location_score": top_loc["composite"] if top_loc else 0,
            "top_location_hazard": top_loc["top_hazard"] if top_loc else None,
            "official_24h": sum(1 for a in sachet if a["time"] >= day_ago),
            "news_24h": sum(1 for n in news if n["time"] >= day_ago and n["hazard"] != "other"),
            "fires": len(fires),
            "gdacs_active": sum(1 for e in gdacs if e.get("current")),
        },
        "hazards": hazards,
        "locations": locations,
        "alerts": alerts,
        "rivers": [{k: v for k, v in r.items() if k != "series"} for r in rivers],
        "marine": list(marine.values()),
    }
    key = (id(history), id(weather))
    if _anom_cache["key"] != key:
        _anom_cache["key"], _anom_cache["val"] = key, detect_anomalies(history, weather)
    anomalies = _anom_cache["val"]
    analysis["anomalies"] = [{"location_id": lid, "location": next(l["name"] for l in LOCATIONS if l["id"] == lid),
                              **a} for lid, lst in anomalies.items() for a in lst]
    analysis["anomalies"].sort(key=lambda a: -a["score"])
    analysis["briefing"] = generate_briefing(analysis, quakes, sachet, news, anomalies)
    store.rivers_full = {r["id"]: r for r in rivers}
    return analysis
