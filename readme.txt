===============================================================================
 INDIA DISASTER EARLY WARNING SYSTEM
 AI-based real-time disaster intelligence and early warning for India
===============================================================================

CONTENTS
  1. What this project is
  2. What has been implemented
  3. Hazards covered and how each is detected
  4. Live data APIs used
  5. How and where data is stored
  6. How the system works (data flow)
  7. The AI / ML components
  8. The risk engine and warning levels
  9. The dashboard (frontend)
 10. Backend REST API
 11. Project files
 12. How to run
 13. Configuration
 14. Known limitations


-------------------------------------------------------------------------------
1. WHAT THIS PROJECT IS
-------------------------------------------------------------------------------
A web application that collects live weather, earthquake, flood, ocean,
fire, air-quality, official-warning and news data for India. It analyses the
data with a rule-based risk engine plus machine-learning models and shows the
results on a live dashboard.

It answers three questions:
  - Which disasters are happening or likely in the next 5 days?
  - Where, and how serious? (IMD-style Green / Yellow / Orange / Red levels)
  - What should people do? (NDMA-based safety advice with each alert)

Technology (100% open source):
  - Backend : Python 3, Flask, requests, numpy, scikit-learn
  - Frontend: HTML, CSS, JavaScript, Leaflet (maps), Chart.js (charts)
  - Data    : free public APIs; none require a paid account or API key
              (NASA FIRMS fire hotspots optionally use a free key)
  - Database: none needed (see section 5)


-------------------------------------------------------------------------------
2. WHAT HAS BEEN IMPLEMENTED
-------------------------------------------------------------------------------
Backend (Python / Flask)
  [x] Live data collection from 10 public data services (13 feeds)
  [x] Background scheduler: each feed refreshes on its own interval
      (every 2 minutes for earthquakes, up to every 24 hours for normals)
  [x] Automatic retry and faster re-try after a feed fails
  [x] Health tracking for every data source (last success, errors, timing)
  [x] Multi-hazard risk engine: 20 hazard types x 55 locations in India
  [x] River flood outlook for 18 major river stations
  [x] Sea-state (wave) outlook for 11 coastal sea zones
  [x] Earthquake shaking estimate at each city + tsunami threat scan
  [x] Drought analysis: 90-day rainfall vs a 6-year historical normal
  [x] Fusion of official warnings (IMD/CWC/INCOIS via NDMA SACHET)
  [x] AI news classifier (hazard type, impact severity, affected state)
  [x] AI anomaly detector (Isolation Forest) that flags unusual weather
      in forecast days before it happens
  [x] Auto-generated plain-English situation briefing
  [x] Alert list with safety advice per hazard
  [x] REST API (JSON) + Server-Sent Events (live push to browser)

Frontend (HTML / CSS / JS)
  [x] Clean, light, tabbed dashboard: Overview, Map, My City, Alerts,
      Earthquakes, News, Data & AI
  [x] Live updates without page reload (Server-Sent Events) with a
      2-minute polling fallback
  [x] Interactive map: cities, earthquakes, river stations, global events
  [x] City view: current weather, 5-day risks with advice, 7-day charts
  [x] Browser notifications and pop-up toasts for new red warnings
  [x] News search and hazard filters
  [x] Mobile-friendly responsive layout


-------------------------------------------------------------------------------
3. HAZARDS COVERED (20) AND HOW EACH IS DETECTED
-------------------------------------------------------------------------------
 Hazard                  Mode                     Method / inputs
 ----------------------  -----------------------  ----------------------------------
 Thunderstorm/Lightning  Forecast                 Weather code 95/96/99, CAPE
                                                  (atmospheric instability), gusts
 Heavy rainfall          Forecast                 24 h rain vs IMD classes:
                                                  64.5 / 115.6 / 204.5 mm
 Cloudburst              Risk prediction          Peak hourly rain intensity,
                                                  stronger weight in hills
 Cyclone                 Forecast / tracking      GDACS cyclone alerts + coastal
                                                  wind/rain signature + NASA EONET
 Strong wind / squall    Forecast                 Gust speed vs IMD wind classes
 High waves/storm surge  Forecast                 Wave height (INCOIS high-wave
                                                  thresholds) + cyclone proximity
 Heatwave                Forecast                 Max temperature by terrain
                                                  (plains/coast/hills) + heat index
 Cold wave               Forecast                 Min temperature by terrain
 Heavy snowfall          Forecast                 Daily snowfall (cm)
 Avalanche               Risk prediction          3-day snow load + warming in the
                                                  Himalaya + official bulletins
 Dense fog               Forecast                 Hourly visibility (<200 m dense,
                                                  <50 m very dense)
 Dust storm              Forecast                 Dust concentration + wind gusts
 Severe air pollution    Forecast                 India NAQI computed from PM2.5
                                                  and PM10 (CPCB breakpoints)
 Flood                   Risk prediction          River discharge vs 30-day baseline
                                                  (GloFAS), 72 h rain, GDACS floods
 Landslide               Risk prediction          72 h rain x terrain susceptibility
                                                  x soil moisture
 Earthquake              Real-time detection      USGS events; shaking intensity
                                                  (MMI) estimated at each city
 Tsunami                 Early warning/detection  M6.5+ shallow undersea quakes in
                                                  the Indian Ocean; wave arrival
                                                  time estimated for each coast
 Forest fire             Risk prediction/detect.  Fire-weather index (temperature,
                                                  humidity, wind, dry days) + NASA
                                                  EONET / FIRMS satellite hotspots
 Drought                 Long-term forecasting    90-day rain departure from normal
                                                  (IMD deficiency classes) + water
                                                  balance (rain minus evaporation)
 Volcanic activity       Detection                GDACS / NASA EONET (e.g. Barren
                                                  Island)


-------------------------------------------------------------------------------
4. LIVE DATA APIs USED
-------------------------------------------------------------------------------
All APIs are free and public. Refresh intervals are set in config.py.

 #  API / Feed                          Endpoint                                               Used for                                 Refresh
 -- ----------------------------------  -----------------------------------------------------  ---------------------------------------  --------
 1  Open-Meteo Forecast                 https://api.open-meteo.com/v1/forecast                 Current weather + 7-day forecast:        1 hour
                                                                                               temperature, rain, snow, wind, gusts,
                                                                                               humidity, CAPE, visibility, soil
                                                                                               moisture, evapotranspiration
 2  Open-Meteo Air Quality (CAMS)       https://air-quality-api.open-meteo.com/v1/air-quality  PM2.5, PM10, dust, AQI (3-day)          1 hour
 3  Open-Meteo Marine                   https://marine-api.open-meteo.com/v1/marine            Wave / swell height, 7 days             3 hours
 4  Open-Meteo Flood (GloFAS)           https://flood-api.open-meteo.com/v1/flood              River discharge: past 30 + next 10 days 6 hours
 5  Open-Meteo Historical (ERA5)        https://archive-api.open-meteo.com/v1/archive          (a) last 92 days of weather             6 hours
                                                                                               (b) same 90-day window in the past      24 hours
                                                                                                   6 years = rainfall "normal"         (cached weekly)
 6  USGS Earthquake Catalog (FDSN)      https://earthquake.usgs.gov/fdsnws/event/1/query       (a) M2.5+ quakes, India region, 7 days  2 minutes
                                                                                               (b) M6+ quakes, Indian Ocean, 48 h      3 minutes
                                                                                                   (tsunami scan)
 7  GDACS (UN/EU Global Disaster Alert) https://www.gdacs.org/gdacsapi/api/events/             Cyclones, floods, quakes, volcanoes,    10 minutes
                                        geteventlist/SEARCH                                    droughts, wildfires near India
 8  NASA EONET                          https://eonet.gsfc.nasa.gov/api/v3/events              Wildfires, storms, volcanoes (open      15 minutes
                                                                                               events, 30 days)
 9  NASA FIRMS (optional, free key)     https://firms.modaps.eosdis.nasa.gov/api/area/csv/...  VIIRS satellite fire hotspots, 24 h     30 minutes
 10 NDMA SACHET (official CAP feed)     https://sachet.ndma.gov.in/cap_public_website/rss/     Official warnings from IMD, CWC,        5 minutes
                                        rss_india.xml                                          INCOIS and state authorities
 11 Google News RSS                     https://news.google.com/rss/search                     Disaster news for India (4 queries)     10 minutes

 Map background: OpenStreetMap tiles (https://tile.openstreetmap.org)
 Frontend libraries (loaded from CDN): Leaflet 1.9.4, Chart.js 4.4.1, Inter font

 Monitoring network (defined in config.py):
  - 55 locations covering every major region: metros, coasts, Himalaya,
    North-East hills, Western Ghats, deserts, drought belts, forests
  - 18 river stations: Brahmaputra, Ganga, Yamuna, Kosi, Teesta, Barak,
    Sutlej, Damodar, Mahanadi, Godavari, Krishna, Cauvery, Periyar,
    Narmada, Tapi
  - 11 sea zones: Saurashtra, Mumbai, Konkan-Goa, Kerala, Lakshadweep,
    Gulf of Mannar, Chennai, Andhra, Odisha, North Bay of Bengal, Andaman Sea

 Open-Meteo requests send many locations in one call (up to 25 at a time)
 to stay well inside the free limit of about 10,000 calls per day.


-------------------------------------------------------------------------------
5. HOW AND WHERE DATA IS STORED
-------------------------------------------------------------------------------
There is NO database. The system holds data in three places:

 a) SERVER MEMORY (main storage) - services/store.py
    A thread-safe Python object ("Store") holds, while the server runs:
      - raw      : the latest response of every feed, keyed by feed name
                   (weather, air, marine, flood, history, climatology,
                    earthquakes, tsunami, gdacs, eonet, fires, sachet, news)
      - analysis : the latest computed result (scores, alerts, KPIs,
                   hazards, anomalies, briefing)
      - sources  : health of each feed (ok/error, last success, item count,
                   duration in ms)
      - version  : a counter that goes up after every recompute; the
                   live-update stream uses it to tell browsers to reload
    Each new fetch replaces the old data, so no history piles up. When the
    server restarts, memory is empty and everything is fetched again
    (about 20-40 seconds).

 b) DISK CACHE - data/ folder
    Only one file type is written to disk:
      data/climatology_<YEAR>-W<WEEK>.json
    It holds 6 years of historical rainfall totals per location (the
    "normal" used for drought). Normals barely change, so the file is
    reused for the whole week. Older weekly files are deleted
    automatically. The folder is created on first run. Change it with the
    DATA_DIR environment variable.

 c) USER'S BROWSER
    - localStorage key "city" remembers the city chosen in "My City".
    - Alerts already seen are kept in memory for the page session (so
      the same warning does not pop up twice).

 Why no database? The system shows the current situation and refreshes
 constantly, so keeping data in memory is simple and fast. To keep history
 (trend analysis, archives), add a database such as SQLite or PostgreSQL.
 The place to hook it in is _run() in services/scheduler.py.


-------------------------------------------------------------------------------
6. HOW THE SYSTEM WORKS (DATA FLOW)
-------------------------------------------------------------------------------

   [Public APIs] --> fetchers.py --> store.raw --> engine.py --> store.analysis
                      (scheduler       (memory)    (risk + AI)     (memory)
                       threads)                                       |
                                                                      v
   [Browser] <-- /api/stream (SSE "update") <-- version bumps --------+
       |
       +--> GET /api/overview, /api/location/<id>, /api/news ... --> renders UI

 Step by step:
  1. app.py starts Flask and the background scheduler.
  2. The scheduler checks every 2 seconds which feeds are due and runs them
     in a pool of 6 worker threads.
  3. Each fetcher downloads and cleans its data (fetchers.py) and saves it
     in store.raw. News is classified by the AI model at this stage.
  4. After every fetch, the risk engine (engine.py) recomputes the whole
     picture: per-location hazard scores, levels, alerts, rivers, sea
     state, drought, anomalies (cached until weather data changes) and the
     briefing.
  5. The new analysis is saved and the version number goes up.
  6. Every open browser is connected to /api/stream (Server-Sent Events)
     and gets an "update" message. It then downloads fresh JSON and
     redraws. If the stream is blocked, the page polls every 2 minutes.
  7. New red warnings appear as pop-ups and, if enabled, as browser
     notifications.


-------------------------------------------------------------------------------
7. THE AI / ML COMPONENTS (services/ai.py)
-------------------------------------------------------------------------------
 a) News classifier (hybrid NLP model)
    - TF-IDF text features (words and word pairs) + Logistic Regression
      (scikit-learn), trained at startup on a built-in set of example
      headlines for each hazard plus a "not a disaster" class.
    - Combined with a hazard keyword lexicon (55% model, 45% keywords) for
      robust results.
    - Output for each headline: hazard type, confidence, impact severity
      (0-100, from death counts, "red alert", evacuation, NDRF, ...) and
      the Indian state mentioned.
    - The same lexicon classifies official SACHET warnings into hazards
      and severity (e.g. "red", "very heavy", "medium danger").

 b) Weather anomaly detector (early warning)
    - One Isolation Forest model per location (100 trees).
    - Trained on the last ~92 days of max temperature, min temperature and
      rainfall. The seasonal trend is removed with a linear fit first.
    - Scores the FORECAST days, so it flags unusual conditions (sudden
      cold, unusual heat, abnormal rain) before they happen and explains
      which variable is abnormal and by how much.

 c) Situation briefing (text generation)
    - Builds a plain-English summary from the analysis: overall index,
      top threats, active hazards, seismic activity, official alerts,
      media trends and the strongest anomaly.

 d) Risk fusion (services/engine.py)
    - Fuzzy (piecewise-linear) membership functions turn raw values into
      0-100 risk scores and merge many sources: model forecasts,
      observations, global event feeds, satellite detections and official
      warnings.


-------------------------------------------------------------------------------
8. THE RISK ENGINE AND WARNING LEVELS (services/engine.py)
-------------------------------------------------------------------------------
 - For every location, every hazard is scored 0-100 for each of the next
   5 days. The worst day is kept, with its date and a short reason
   (e.g. "142 mm (very heavy) on Tue 08 Dec").
 - Thresholds follow Indian criteria where they exist: IMD rainfall
   classes, IMD wind classes, heat/cold wave temperatures, CPCB NAQI, INCOIS
   wave heights, IMD rainfall deficiency classes.
 - Thresholds differ by terrain (plains, coast, hills, Himalaya) using
   tags on each location in config.py.
 - Extra signals raise a score when relevant: GDACS events nearby, NASA
   fire hotspots within 50 km, EONET events, and official SACHET warnings
   that name the location.
 - Drought is capped at Orange because it builds up slowly.

 Levels (IMD colour code):
    0-24   Green   Normal    - no action
   25-49   Yellow  Watch     - be aware
   50-74   Orange  Alert     - be prepared
   75-100  Red     Warning   - take action

 - A location's overall level = its worst single hazard.
 - National risk index = 50% of the worst location + 50% of the average
   of the 10 worst locations.
 - Alerts are created for every location/hazard at Orange or Red, for
   earthquakes of M4.5+ in the last 24 h, for possible tsunami sources,
   for GDACS orange/red events affecting India, and for official
   warnings of Orange severity or higher.


-------------------------------------------------------------------------------
9. THE DASHBOARD (templates/index.html, static/css/style.css, static/js/app.js)
-------------------------------------------------------------------------------
 Overview    - Headline + national risk gauge, counts of warnings / alerts /
               watches / earthquakes today, "Needs attention now" (top 5
               alerts with "What to do") and "Hazards right now" (active
               hazards; hazards with no risk listed on one line).
 Map         - OpenStreetMap with colour-coded cities (choose a hazard or
               "worst hazard"), earthquakes, river stations and GDACS
               events. Click a marker for details.
 My City     - Choose a city: current temperature, feels-like, humidity,
               wind, air quality, risks for the next 5 days with advice,
               and 7-day temperature and rainfall charts.
 Alerts      - Full alert list; filters for Warnings, Alerts, Official.
 Earthquakes - Tsunami status banner + table of quakes (7 days).
 News        - AI-tagged news with search and hazard filters, plus the
               official warnings list (IMD / NDMA).
 Data & AI   - AI situation summary, unusual-weather list, river levels,
               sea conditions, global events and data-source health.

 Header: live connection status, last update time, "Notify me" (browser
 notifications) and "Refresh" (forces all feeds to update now).


-------------------------------------------------------------------------------
10. BACKEND REST API (app.py)
-------------------------------------------------------------------------------
 GET  /                      Dashboard page
 GET  /api/overview          KPIs, hazards, alerts, locations, rivers, sea
                             state, anomalies, briefing
 GET  /api/location/<id>     One location: all scores, 7-day forecast,
                             anomalies (e.g. /api/location/delhi)
 GET  /api/river/<id>        One river station with its discharge series
 GET  /api/earthquakes       Regional quakes (7 days) + tsunami scan
 GET  /api/news?hazard=<id>  AI-classified news (optional hazard filter)
 GET  /api/official          Official CAP warnings (NDMA SACHET)
 GET  /api/events            GDACS, NASA EONET, NASA FIRMS data
 GET  /api/meta              Hazard list, levels, advice, settings
 GET  /api/sources           Health of each data feed
 GET  /api/stream            Server-Sent Events: "update" on every change
 POST /api/refresh           Refresh all feeds now, or only some:
                             {"sources": ["earthquakes", "weather"]}


-------------------------------------------------------------------------------
11. PROJECT FILES
-------------------------------------------------------------------------------
 app.py                  Flask app, REST API, SSE stream, starts scheduler
 config.py               Settings, 55 locations, 18 rivers, 11 sea zones,
                         hazard list, levels, safety advice, refresh times
 requirements.txt        Python packages
 README.md               Short developer readme
 readme.txt              This document
 services/
   fetchers.py           Clients for all live data APIs
   engine.py             Multi-hazard risk engine, alerts, KPIs
   ai.py                 News classifier, anomaly detector, briefing
   scheduler.py          Background polling scheduler (thread pool)
   store.py              Thread-safe in-memory data store
   geo.py                Distance and nearest-location helpers
 templates/index.html    Dashboard page layout
 static/css/style.css    Styles
 static/js/app.js        Dashboard logic: tabs, map, charts, live updates
 data/                   Created automatically; weekly rainfall-normal cache


-------------------------------------------------------------------------------
12. HOW TO RUN
-------------------------------------------------------------------------------
 Requirements: Python 3.9+ and an internet connection.

   pip install -r requirements.txt
   python app.py

 Then open http://localhost:5000 in a browser. The first data load takes
 about 20-40 seconds; after that everything updates automatically.

 Optional: enable satellite fire hotspots with a free NASA FIRMS key
 (https://firms.modaps.eosdis.nasa.gov/api/map_key/):
   Windows (PowerShell):  $env:FIRMS_MAP_KEY="your_key"; python app.py
   Linux / macOS:         FIRMS_MAP_KEY=your_key python app.py


-------------------------------------------------------------------------------
13. CONFIGURATION (config.py)
-------------------------------------------------------------------------------
 HOST, PORT        Server address (default 0.0.0.0:5000)
 DATA_DIR          Cache folder (default ./data)
 FIRMS_MAP_KEY     Optional NASA FIRMS key
 INTERVALS         Refresh time per feed, in seconds
 LOCATIONS         Monitored places; tags (plains, coastal, hills,
                   himalaya, forest, landslide, urban, desert) decide which
                   hazards and thresholds apply
 RIVER_POINTS      River stations for flood forecasts
 MARINE_POINTS     Sea points for wave forecasts
 HAZARDS, LEVELS,  Hazard list, level boundaries and public safety advice
 ADVICE
 Thresholds for each hazard are in services/engine.py.


-------------------------------------------------------------------------------
14. KNOWN LIMITATIONS
-------------------------------------------------------------------------------
 - Risk scores come from models. They are NOT official warnings. Always
   follow IMD, NDMA, INCOIS, CWC and the district administration.
   Emergency: 112, NDMA helpline: 1078.
 - Thresholds follow IMD/CPCB/INCOIS criteria but have not been tested
   against past disasters. Heatwave and cold wave use absolute
   temperatures, not departures from each city's daily normal.
 - Risk is computed for 55 points, not for every district. Areas between
   points are not covered directly.
 - GloFAS river data uses the nearest model grid cell, which may not lie
   exactly on the river channel.
 - The tsunami scan is an early indicator from earthquake data only. INCOIS
   is the official tsunami warning authority for India.
 - No history is stored (see section 5). Restarting the server reloads
   everything from the APIs.
 - The Flask built-in server is fine for local or small use. For many
   users, run behind a production server/reverse proxy and keep
   buffering off for /api/stream.
 - The free Open-Meteo plan allows about 10,000 calls per day. Adding many
   locations or shortening refresh intervals can exceed it.
