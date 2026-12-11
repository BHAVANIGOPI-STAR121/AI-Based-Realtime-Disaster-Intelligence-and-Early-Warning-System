# India Disaster Intelligence & Early Warning System

An open-source, AI-assisted, real-time multi-hazard monitoring and early-warning dashboard for India.
Python Flask backend + HTML/CSS/JS frontend (Leaflet + Chart.js). It uses only free, open data APIs,
and none of them needs a key (NASA FIRMS fire hotspots are optional).

## Quick start

```bash
pip install -r requirements.txt
python app.py
# open http://localhost:5000
```

The first full data load takes about 20–40 seconds. After that, the page updates live through Server-Sent Events.

Optional settings (environment variables):

| Variable | Purpose |
|---|---|
| `FIRMS_MAP_KEY` | Free NASA FIRMS key (https://firms.modaps.eosdis.nasa.gov/api/map_key/) for satellite fire hotspots |
| `PORT` / `HOST` | Server bind (default `0.0.0.0:5000`) |
| `DATA_DIR` | Cache folder for climatology normals (default `./data`) |

## Hazards covered (20)

| Hazard | Mode | How it is computed |
|---|---|---|
| Thunderstorm & lightning | Forecast | Model weather code (95/96/99), CAPE, gusts |
| Heavy rainfall | Forecast | 24 h rain vs IMD categories (64.5 / 115.6 / 204.5 mm) |
| Cloudburst | Risk prediction | Peak hourly rain intensity, amplified in hills |
| Cyclone | Forecast / tracking | GDACS / JTWC tropical-cyclone tracks + model wind and rain signature on coasts + NASA EONET storms |
| Strong wind / squall | Forecast | Gusts vs IMD wind classes |
| High waves / storm surge | Forecast | Open-Meteo marine wave height (INCOIS high-wave thresholds) |
| Heatwave | Forecast | Tmax by terrain (plains / coast / hills) + heat index |
| Cold wave | Forecast | Tmin by terrain |
| Heavy snowfall | Forecast | Daily snowfall |
| Avalanche | Risk prediction | 3-day snow load + warming (Himalaya) + official SACHET avalanche bulletins |
| Dense fog | Forecast | Hourly visibility (< 200 m dense, < 50 m very dense) |
| Dust storm | Forecast | CAMS dust concentration + gusts |
| Severe air pollution | Forecast | CPCB NAQI from CAMS PM2.5 / PM10 |
| Flood | Risk prediction | GloFAS river discharge vs 30-day baseline (18 major rivers) + 72 h rain + GDACS floods |
| Landslide | Risk prediction | 72 h rain × terrain susceptibility × soil moisture |
| Earthquake | Real-time detection | USGS feed every 2 min; estimated shaking intensity (MMI) at each city |
| Tsunami | Early warning / detection | M ≥ 6.5 shallow oceanic quakes in the Indian Ocean → travel-time estimate to coasts |
| Forest fire | Risk prediction / detection | Fire-weather index (temperature, humidity, wind, dry days) + NASA EONET / FIRMS hotspots |
| Drought | Long-term forecasting | 90-day rain departure vs a 6-year ERA5 normal (IMD deficiency classes) + water balance |
| Volcanic activity | Detection | GDACS / EONET (e.g. Barren Island) |

Scores run from 0 to 100 and map to the IMD colour levels: green < 25 ≤ yellow (watch) < 50 ≤ orange (alert) < 75 ≤ red (warning).

## AI / ML components (scikit-learn)

* **Risk fusion engine:** fuzzy membership functions combine forecast, observations and event feeds into hazard scores and a composite multi-hazard index per location, plus a national index.
* **Anomaly early warning:** one Isolation Forest per location, trained on 92 days of detrended weather. It scores *forecast* days, so it flags unusual conditions before they happen.
* **News intelligence:** a hybrid TF-IDF + logistic-regression classifier with a hazard lexicon. It sorts headlines into hazard types and extracts the affected state and an impact severity (deaths, red alerts, evacuations).
* **Official alert parsing:** NDMA SACHET CAP alerts (IMD, CWC, INCOIS, SDMAs) are classified and fused into the location scores when they name a monitored place.
* **Situation briefing:** a natural-language summary generated from the fused picture.

## Data sources

Open-Meteo (forecast, air quality, marine, GloFAS flood, ERA5 archive) · USGS Earthquake Hazards ·
GDACS · NASA EONET · NASA FIRMS (optional) · NDMA SACHET CAP feed · Google News RSS · OpenStreetMap tiles.

## API

| Endpoint | Description |
|---|---|
| `GET /api/overview` | KPIs, hazard summaries, alerts, locations, rivers, marine, anomalies, briefing |
| `GET /api/location/<id>` | Full scores, 7-day forecast and anomalies for one location |
| `GET /api/earthquakes` | Regional quakes (7 d) + tsunami-source scan |
| `GET /api/news?hazard=` | AI-classified news |
| `GET /api/official` | Official CAP alerts (NDMA SACHET) |
| `GET /api/events` | GDACS, EONET, FIRMS |
| `GET /api/sources` | Health of every data source |
| `GET /api/stream` | Server-Sent Events push on every update |
| `POST /api/refresh` | Force-refresh all (or `{"sources": [...]}`) sources |

## Customising

* Add or remove monitored places in `config.py` → `LOCATIONS` (tags control which hazards apply).
* Add river gauges in `RIVER_POINTS`, and coastal sea points in `MARINE_POINTS`.
* Tune refresh rates in `INTERVALS` (the Open-Meteo free tier allows about 10,000 calls per day).
* Thresholds live in `services/engine.py`.

## Project layout

```
app.py                 Flask app + REST API + SSE
config.py              locations, rivers, marine points, hazards, intervals
services/fetchers.py   live data clients
services/engine.py     multi-hazard risk engine
services/ai.py         ML: news classifier, anomaly detector, briefing
services/scheduler.py  background polling scheduler
services/store.py      thread-safe state store
templates/index.html   dashboard
static/css, static/js  frontend
```

> **Disclaimer:** this is a decision-support tool. Model-based scores are not official warnings.
> Always follow IMD, NDMA, INCOIS, CWC and local authorities. Emergency: 112.
