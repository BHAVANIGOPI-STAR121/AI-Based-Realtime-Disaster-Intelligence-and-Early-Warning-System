"""
AI / ML layer (fully open source: scikit-learn + numpy).

1. NewsClassifier  - hybrid TF-IDF + logistic-regression model with a hazard
                     lexicon; classifies headlines into hazard types and
                     estimates impact severity + affected state.
2. AnomalyDetector - Isolation Forest per location trained on the last ~92
                     days of detrended weather, scoring recent AND forecast
                     days, so unusual conditions are flagged before they occur.
3. Situation briefing - natural-language summary generated from the fused
                     risk picture.
"""
import logging
import re
from datetime import datetime, timezone

import numpy as np

from config import HAZARD_BY_ID, INDIAN_STATES, LOCATIONS

log = logging.getLogger(__name__)

try:
    from sklearn.ensemble import IsolationForest
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    SKLEARN = True
except ImportError:  # pragma: no cover
    SKLEARN = False
    log.warning("scikit-learn not installed: falling back to lexicon-only AI")

# ---------------------------------------------------------------------------
# Hazard lexicon (also used for NDMA SACHET CAP alert text)
# ---------------------------------------------------------------------------
LEXICON = {
    "tsunami": ["tsunami", "tidal wave", "incois"],
    "earthquake": ["earthquake", "quake", "tremor", "seismic", "richter", "magnitude", "aftershock", "ncs"],
    "cyclone": ["cyclone", "cyclonic", "depression over", "deep depression", "low pressure area", "typhoon",
                "landfall", "storm surge"],
    "flood": ["flood", "flooding", "inundat", "waterlog", "river level", "danger mark", "embankment", "breach",
              "deluge", "submerged", "cwc", "flash flood"],
    "landslide": ["landslide", "landslip", "mudslide", "debris flow", "rockfall", "land subsidence", "sinking"],
    "cloudburst": ["cloudburst", "cloud burst"],
    "heavy_rain": ["heavy rain", "heavy rainfall", "very heavy", "extremely heavy", "downpour", "torrential",
                   "rainfall", "monsoon", "showers"],
    "thunderstorm": ["thunderstorm", "lightning", "thunder", "hailstorm", "hail", "squall", "nowcast", "gusty winds"],
    "heatwave": ["heatwave", "heat wave", "heat stroke", "heatstroke", "scorching", "sunstroke", "hot and humid",
                 "warm night", "severe heat"],
    "coldwave": ["cold wave", "coldwave", "cold day", "frost", "chill", "freezing", "ground frost", "sub-zero",
                 "minimum temperature"],
    "snowfall": ["snowfall", "snow", "blizzard"],
    "avalanche": ["avalanche"],
    "fog": ["fog", "visibility", "smog"],
    "dust_storm": ["dust storm", "duststorm", "sandstorm", "dust raising"],
    "air_pollution": ["air quality", "aqi", "pollution", "pm2.5", "grap", "stubble"],
    "forest_fire": ["forest fire", "wildfire", "bushfire", "jungle fire", "fire alert"],
    "drought": ["drought", "dry spell", "water crisis", "rainfall deficit", "crop failure", "water scarcity"],
    "volcano": ["volcano", "volcanic", "eruption", "barren island"],
    "strong_wind": ["strong wind", "high wind", "gale", "windstorm"],
    "storm_surge": ["high wave", "swell", "rough sea", "sea condition", "fishermen", "kallakkadal", "coastal erosion"],
}

# Seed training corpus (headline-style text) for the TF-IDF model.
SEED = {
    "earthquake": ["Earthquake of magnitude 4.5 jolts Assam, tremors felt in Guwahati",
                   "Mild tremors felt in Delhi NCR after quake in Nepal",
                   "Magnitude 5.2 earthquake strikes Andaman Sea, no tsunami threat",
                   "Strong earthquake hits Ladakh, residents rush out of homes",
                   "NCS reports quake of 3.8 magnitude in Uttarakhand",
                   "Aftershocks continue to rattle Manipur after strong quake"],
    "flood": ["Flood situation grim in Assam as Brahmaputra flows above danger mark",
              "Bihar floods: Kosi breaches embankment, thousands displaced",
              "Flash floods wash away bridge in Himachal",
              "Villages inundated as river swells after heavy rain in Kerala",
              "Waterlogging and flooding cripple Mumbai local trains",
              "CWC issues severe flood situation alert for Godavari"],
    "cyclone": ["Cyclone set to make landfall on Odisha coast, IMD issues red alert",
                "Depression over Bay of Bengal likely to intensify into cyclonic storm",
                "Low pressure area forms over Arabian Sea, may become cyclone",
                "Severe cyclonic storm to cross Andhra coast tonight",
                "Fishermen warned as cyclone approaches Tamil Nadu"],
    "heavy_rain": ["IMD predicts heavy to very heavy rainfall in Kerala, orange alert issued",
                   "Heavy rain lashes Chennai, schools shut",
                   "Extremely heavy rainfall likely over Konkan coast",
                   "Monsoon intensifies, torrential downpour in Mumbai",
                   "Incessant rain disrupts normal life in Bengaluru"],
    "landslide": ["Landslide blocks Jammu-Srinagar highway, vehicles stranded",
                  "Massive landslide in Wayanad buries houses, rescue ops on",
                  "Landslides cut off roads in Uttarakhand after rain",
                  "Rockfall and debris flow hit Sikkim villages",
                  "Joshimath land subsidence: cracks widen in houses"],
    "cloudburst": ["Cloudburst in Kullu triggers flash floods", "Cloudburst hits Chamoli, several missing",
                   "Cloud burst near Amarnath cave, pilgrims evacuated"],
    "thunderstorm": ["Lightning strikes kill farmers in Bihar during thunderstorm",
                     "Thunderstorm with hail and gusty winds lashes Delhi",
                     "IMD nowcast warns of thunderstorm and lightning in Odisha",
                     "Hailstorm damages crops in Madhya Pradesh"],
    "heatwave": ["Heatwave grips Rajasthan, mercury touches 47 degrees",
                 "Severe heat wave conditions to continue in Uttar Pradesh",
                 "Heatstroke deaths reported in Odisha amid scorching heat",
                 "IMD issues red alert for heatwave in Delhi"],
    "coldwave": ["Cold wave tightens grip on Punjab and Haryana", "Delhi shivers as minimum temperature drops to 3 degrees",
                 "Ground frost and cold day conditions in Rajasthan", "Severe cold wave in north India, schools closed"],
    "snowfall": ["Heavy snowfall cuts off Srinagar-Leh highway", "Fresh snowfall in Himachal, tourists stranded",
                 "Snow blankets Gulmarg and Kedarnath"],
    "avalanche": ["Avalanche warning issued for Kupwara and Baramulla", "Avalanche hits army post in Ladakh",
                  "Medium danger avalanche likely in Lahaul Spiti"],
    "fog": ["Dense fog disrupts flights at Delhi airport", "Trains delayed due to dense fog in north India",
            "Visibility drops to zero as fog blankets Punjab"],
    "dust_storm": ["Dust storm sweeps Rajasthan, visibility drops", "Sandstorm hits Delhi NCR, flights diverted"],
    "air_pollution": ["Delhi air quality turns severe, AQI crosses 450", "GRAP stage 4 imposed as pollution worsens",
                      "Stubble burning pushes AQI to very poor"],
    "forest_fire": ["Forest fire rages in Uttarakhand hills", "Wildfire in Similipal forest spreads",
                    "Forest fires reported in Himachal, IAF helicopters deployed"],
    "drought": ["Drought declared in Marathwada districts", "Rainfall deficit worsens drought in Karnataka",
                "Water crisis deepens as reservoirs dry up"],
    "tsunami": ["INCOIS issues tsunami warning after strong undersea quake",
                "No tsunami threat to India, says INCOIS", "Tsunami alert for Andaman and Nicobar islands"],
    "volcano": ["Barren Island volcano shows fresh eruption activity", "Volcanic ash advisory issued"],
    "other": ["Stock markets close higher on IT gains", "Cricket team wins series", "Government announces new policy",
              "Election results declared", "Film box office collection", "Startup raises funding",
              "Disaster management authority holds mock drill", "Minister reviews preparedness meeting"],
}

_SEVERITY_PATTERNS = [
    (re.compile(r"\b(\d{1,4})\s+(?:people\s+)?(?:dead|killed|died|deaths|bodies|lives)\b", re.I), "deaths"),
    (re.compile(r"\b(?:death toll|toll)\s+(?:rises|climbs|mounts)?\s*(?:to\s+)?(\d{1,4})", re.I), "deaths"),
]
_SEVERITY_WORDS = [
    (re.compile(r"\bred alert\b|\bextremely heavy\b|\bsevere\b|\bsuper cyclone\b|\bdevastat", re.I), 35),
    (re.compile(r"\borange alert\b|\bvery heavy\b|\bevacuat|\bndrf\b|\bsdrf\b|\brescue\b|\bmissing\b|\bstranded\b", re.I), 22),
    (re.compile(r"\bdead\b|\bkilled\b|\bdeaths?\b|\bdied\b|\bcasualt", re.I), 25),
    (re.compile(r"\byellow alert\b|\bwarning\b|\balert\b|\bdisrupt|\bdamage", re.I), 10),
    (re.compile(r"\bno (?:tsunami )?threat\b|\bmock drill\b|\breview(?:s|ed)? preparedness\b", re.I), -30),
]


def _lexicon_scores(text):
    t = text.lower()
    scores = {}
    for hz, words in LEXICON.items():
        s = sum(1.0 + 0.4 * w.count(" ") for w in words if w in t)
        if s:
            scores[hz] = s
    return scores


def _severity(text):
    sev = 0
    deaths = 0
    for pat, _ in _SEVERITY_PATTERNS:
        for m in pat.finditer(text):
            try:
                deaths = max(deaths, int(m.group(1)))
            except (ValueError, IndexError):
                pass
    if deaths:
        sev += min(45, 15 + deaths * 2)
    for pat, w in _SEVERITY_WORDS:
        if pat.search(text):
            sev += w
    return int(max(0, min(100, sev))), deaths


def _extract_state(text):
    for s in INDIAN_STATES:
        if s.lower() in text.lower():
            return s
    for loc in LOCATIONS:
        name = loc["name"].split(" (")[0]
        if re.search(r"\b" + re.escape(name) + r"\b", text, re.I):
            return loc["state"]
    return None


class NewsClassifier:
    def __init__(self):
        self.model = None
        self.vec = None
        if SKLEARN:
            texts, labels = [], []
            for label, examples in SEED.items():
                for e in examples:
                    texts.append(e)
                    labels.append(label)
                # lexicon phrases as extra weak examples
                for w in LEXICON.get(label, []):
                    texts.append(w)
                    labels.append(label)
            self.vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, analyzer="word")
            X = self.vec.fit_transform(texts)
            self.model = LogisticRegression(max_iter=2000, C=8.0)
            self.model.fit(X, labels)

    def predict(self, text):
        lex = _lexicon_scores(text)
        probs = {}
        if self.model is not None:
            p = self.model.predict_proba(self.vec.transform([text]))[0]
            probs = dict(zip(self.model.classes_, p))
        # Fuse: ML probability + normalised lexicon evidence
        lex_total = sum(lex.values()) or 1.0
        combined = {}
        for hz in set(probs) | set(lex):
            combined[hz] = 0.55 * probs.get(hz, 0.0) + 0.45 * (lex.get(hz, 0.0) / lex_total)
        if not combined:
            return "other", 0.0
        best = max(combined, key=combined.get)
        if best != "other" and not lex and probs.get(best, 0) < 0.25:
            return "other", round(combined.get("other", 0.0), 2)
        return best, round(min(1.0, combined[best] * 1.3), 2)


_news_model = None


def get_news_model():
    global _news_model
    if _news_model is None:
        _news_model = NewsClassifier()
    return _news_model


def analyse_news(items):
    model = get_news_model()
    out = []
    for it in items:
        hz, conf = model.predict(it["title"])
        sev, deaths = _severity(it["title"])
        it.update({"hazard": hz, "confidence": conf, "severity": sev, "deaths": deaths,
                   "state": _extract_state(it["title"])})
        out.append(it)
    return out


def classify_alert_text(text):
    """Classify an official alert sentence: (hazard_id, severity 0-100)."""
    lex = _lexicon_scores(text)
    # Specific hazards beat generic ones when both are mentioned
    priority = ["tsunami", "avalanche", "cloudburst", "cyclone", "landslide", "flood", "dust_storm", "fog",
                "thunderstorm", "heatwave", "coldwave", "snowfall", "heavy_rain", "storm_surge", "forest_fire",
                "air_pollution", "earthquake", "drought", "strong_wind", "volcano"]
    hz = next((h for h in priority if h in lex), "other")
    t = text.lower()
    if re.search(r"\bred\b|extremely heavy|high danger|severe cyclon|very severe", t):
        sev = 85
    elif re.search(r"\borange\b|very heavy|medium danger|severe|dense fog", t):
        sev = 60
    elif re.search(r"\byellow\b|low danger|moderate|likely|isolated", t):
        sev = 35
    else:
        sev = 45
    return hz, sev


# ---------------------------------------------------------------------------
# Anomaly detection (Isolation Forest)
# ---------------------------------------------------------------------------
FEATURES = ["tmax", "tmin", "precip"]


def _series(daily, key):
    return np.array([np.nan if v is None else float(v) for v in daily.get(key, [])], dtype=float)


def detect_anomalies(history, weather):
    """
    history: {loc_id: open-meteo daily response (92 days)}
    weather: {loc_id: open-meteo forecast response}
    Returns {loc_id: [anomaly, ...]} for anomalous recent or forecast days.
    """
    if not SKLEARN or not history:
        return {}
    results = {}
    for loc in LOCATIONS:
        h = (history.get(loc["id"]) or {}).get("daily")
        if not h:
            continue
        tmax, tmin, pr = _series(h, "temperature_2m_max"), _series(h, "temperature_2m_min"), _series(h, "precipitation_sum")
        n = min(len(tmax), len(tmin), len(pr))
        if n < 40:
            continue
        X = np.column_stack([tmax[:n], tmin[:n], np.log1p(np.nan_to_num(pr[:n]))])
        ok = ~np.isnan(X).any(axis=1)
        if ok.sum() < 40:
            continue
        idx = np.arange(n)
        # Detrend temperatures (seasonal drift) with a linear fit
        trends = []
        for j in range(2):
            coef = np.polyfit(idx[ok], X[ok, j], 1)
            trends.append(coef)
            X[:, j] = X[:, j] - np.polyval(coef, idx)
        train = X[ok]
        mu, sd = train.mean(axis=0), train.std(axis=0) + 1e-6
        model = IsolationForest(n_estimators=100, contamination=0.05, random_state=42)
        model.fit((train - mu) / sd)

        # Candidate days: forecast days from the weather feed (today .. +6)
        w = (weather.get(loc["id"]) or {}).get("daily") or {}
        dates = w.get("time") or []
        ftmax, ftmin, fpr = _series(w, "temperature_2m_max"), _series(w, "temperature_2m_min"), _series(w, "precipitation_sum")
        today = datetime.now().strftime("%Y-%m-%d")
        anomalies = []
        for k, d in enumerate(dates):
            if d < today or k >= len(ftmax):
                continue
            if np.isnan(ftmax[k]) or np.isnan(ftmin[k]):
                continue
            offset = (datetime.strptime(d, "%Y-%m-%d") - datetime.strptime(h["time"][0], "%Y-%m-%d")).days
            x = np.array([ftmax[k] - np.polyval(trends[0], offset),
                          ftmin[k] - np.polyval(trends[1], offset),
                          np.log1p(0 if np.isnan(fpr[k]) else fpr[k])])
            z = (x - mu) / sd
            score = float(model.decision_function(z.reshape(1, -1))[0])
            if score < -0.06 and abs(z).max() >= 2.5:
                j = int(np.argmax(np.abs(z)))
                direction = "above" if z[j] > 0 else "below"
                labels = {0: "maximum temperature", 1: "minimum temperature", 2: "rainfall"}
                if j < 2:
                    expected = np.polyval(trends[j], offset)
                    actual = ftmax[k] if j == 0 else ftmin[k]
                    detail = f"{labels[j]} {actual:.1f}°C vs expected {expected:.1f}°C ({actual - expected:+.1f}°C)"
                else:
                    detail = f"rainfall {fpr[k]:.0f} mm, far {direction} recent pattern"
                anomalies.append({
                    "date": d, "score": round(-score, 3), "feature": FEATURES[j], "direction": direction,
                    "z": round(float(z[j]), 2), "detail": detail,
                })
        if anomalies:
            results[loc["id"]] = sorted(anomalies, key=lambda a: -a["score"])[:3]
    return results


# ---------------------------------------------------------------------------
# Situation briefing (natural language generation)
# ---------------------------------------------------------------------------
def _level_word(score):
    return "high" if score >= 75 else "elevated" if score >= 50 else "moderate" if score >= 25 else "low"


def generate_briefing(analysis, quakes, sachet, news, anomalies):
    now_ist = datetime.now(timezone.utc).astimezone().strftime("%d %b %Y, %H:%M")
    k = analysis["kpis"]
    lines = []
    lines.append(
        f"As of {now_ist}, the national multi-hazard index stands at {k['national_index']}/100 "
        f"({_level_word(k['national_index'])}). {k['red']} red warnings, {k['orange']} orange alerts and "
        f"{k['yellow']} yellow watches are active across {len(LOCATIONS)} monitored locations.")

    top = analysis["alerts"][:4]
    if top:
        parts = [f"{HAZARD_BY_ID[a['hazard']]['name'].lower()} at {a['location']} ({a['summary']})"
                 for a in top if a.get("hazard") in HAZARD_BY_ID]
        if parts:
            lines.append("Top threats: " + "; ".join(parts) + ".")

    hz_rank = sorted(analysis["hazards"], key=lambda h: -h["max_score"])
    active = [h for h in hz_rank if h["max_score"] >= 25][:5]
    if active:
        lines.append("Hazards needing attention: " + ", ".join(
            f"{h['name']} ({h['affected']} location{'s' if h['affected'] != 1 else ''})" for h in active) + ".")
    else:
        lines.append("No significant hazards are forecast for the monitoring network in the next 5 days.")

    day = [q for q in quakes if q["time_ms"] >= (datetime.now(timezone.utc).timestamp() - 86400) * 1000]
    if day:
        big = max(day, key=lambda q: q["mag"] or 0)
        lines.append(f"Seismic: {len(day)} earthquakes of M2.5+ recorded in the region in the last 24 h; strongest "
                     f"M{big['mag']:.1f} {big['place']}.")
    else:
        lines.append("Seismic: no earthquakes of M2.5+ in the region in the last 24 h.")

    if sachet:
        from collections import Counter
        c = Counter(a["hazard"] for a in sachet if a["hazard"] != "other")
        if c:
            lines.append("Official CAP alerts (IMD/CWC/INCOIS via NDMA SACHET) mostly concern " + ", ".join(
                f"{HAZARD_BY_ID[h]['name'].lower()} ({n})" for h, n in c.most_common(3) if h in HAZARD_BY_ID) + ".")

    if news:
        from collections import Counter
        c = Counter(n["hazard"] for n in news if n["hazard"] != "other")
        if c:
            h, n = c.most_common(1)[0]
            if h in HAZARD_BY_ID:
                lines.append(f"Media signal: {HAZARD_BY_ID[h]['name'].lower()} is the most reported hazard "
                             f"({n} recent stories).")

    if anomalies:
        name = {l["id"]: l["name"] for l in LOCATIONS}
        lid, an = max(anomalies.items(), key=lambda kv: kv[1][0]["score"])
        lines.append(f"AI anomaly detector flagged unusual weather at {len(anomalies)} locations; most unusual: "
                     f"{name.get(lid, lid)} on {an[0]['date']} - {an[0]['detail']}.")
    return lines
