"""
Static configuration: monitoring network, refresh intervals, hazard catalogue.

Everything here can be edited freely - add a city to LOCATIONS and it is
automatically monitored for every applicable hazard.
"""
import os

# ---------------------------------------------------------------------------
# Runtime settings (override with environment variables)
# ---------------------------------------------------------------------------
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "5000"))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(__file__), "data"))

# Optional: free NASA FIRMS key (https://firms.modaps.eosdis.nasa.gov/api/map_key/)
# enables satellite active-fire hotspots. Without it, fire risk is still modelled
# from weather + NASA EONET wildfire events.
FIRMS_MAP_KEY = os.environ.get("FIRMS_MAP_KEY", "").strip()

USER_AGENT = "india-disaster-intel/1.0 (open-source early warning dashboard)"
HTTP_TIMEOUT = 30

# Refresh intervals in seconds. Open-Meteo's free tier allows ~10k calls/day;
# the defaults below stay well under it for the 55-point network.
INTERVALS = {
    "earthquakes": 120,        # USGS real-time feed
    "tsunami": 180,            # USGS large Indian Ocean quakes
    "sachet": 300,             # NDMA SACHET official CAP alerts (IMD/CWC/INCOIS)
    "gdacs": 600,              # GDACS global alerts (cyclones, floods, quakes...)
    "eonet": 900,              # NASA EONET natural events
    "fires": 1800,             # NASA FIRMS hotspots (only with key)
    "news": 600,               # Google News RSS
    "weather": 3600,           # Open-Meteo forecast
    "air": 3600,               # Open-Meteo air quality / dust
    "marine": 3 * 3600,        # Open-Meteo marine (waves)
    "flood": 6 * 3600,         # Open-Meteo GloFAS river discharge
    "history": 6 * 3600,       # 92-day history for drought + AI anomaly model
    "climatology": 24 * 3600,  # multi-year normals for drought (disk cached weekly)
}

# Region boxes
INDIA_REGION = {"min_lat": 0.0, "max_lat": 40.0, "min_lon": 60.0, "max_lon": 100.0}
INDIAN_OCEAN_REGION = {"min_lat": -20.0, "max_lat": 30.0, "min_lon": 40.0, "max_lon": 110.0}

# ---------------------------------------------------------------------------
# Monitoring network
# tags: plains | coastal | hills | himalaya | forest | landslide | urban | desert
# ---------------------------------------------------------------------------
def _loc(id_, name, state, lat, lon, *tags):
    return {"id": id_, "name": name, "state": state, "lat": lat, "lon": lon, "tags": list(tags)}


LOCATIONS = [
    _loc("delhi", "New Delhi", "Delhi", 28.61, 77.21, "plains", "urban"),
    _loc("mumbai", "Mumbai", "Maharashtra", 19.08, 72.88, "coastal", "urban"),
    _loc("kolkata", "Kolkata", "West Bengal", 22.57, 88.36, "coastal", "urban"),
    _loc("chennai", "Chennai", "Tamil Nadu", 13.08, 80.27, "coastal", "urban"),
    _loc("bengaluru", "Bengaluru", "Karnataka", 12.97, 77.59, "plains", "urban"),
    _loc("hyderabad", "Hyderabad", "Telangana", 17.39, 78.49, "plains", "urban"),
    _loc("ahmedabad", "Ahmedabad", "Gujarat", 23.02, 72.57, "plains", "urban"),
    _loc("jaipur", "Jaipur", "Rajasthan", 26.91, 75.79, "plains"),
    _loc("jaisalmer", "Jaisalmer", "Rajasthan", 26.92, 70.91, "plains", "desert"),
    _loc("lucknow", "Lucknow", "Uttar Pradesh", 26.85, 80.95, "plains", "urban"),
    _loc("varanasi", "Varanasi", "Uttar Pradesh", 25.32, 82.97, "plains"),
    _loc("jhansi", "Jhansi (Bundelkhand)", "Uttar Pradesh", 25.45, 78.57, "plains"),
    _loc("patna", "Patna", "Bihar", 25.59, 85.14, "plains"),
    _loc("chandigarh", "Chandigarh", "Chandigarh", 30.73, 76.78, "plains"),
    _loc("amritsar", "Amritsar", "Punjab", 31.63, 74.87, "plains"),
    _loc("bhopal", "Bhopal", "Madhya Pradesh", 23.26, 77.41, "plains"),
    _loc("nagpur", "Nagpur", "Maharashtra", 21.15, 79.09, "plains"),
    _loc("latur", "Latur (Marathwada)", "Maharashtra", 18.40, 76.56, "plains"),
    _loc("raipur", "Raipur", "Chhattisgarh", 21.25, 81.63, "plains", "forest"),
    _loc("ranchi", "Ranchi", "Jharkhand", 23.34, 85.31, "plains", "forest"),
    _loc("anantapur", "Anantapur", "Andhra Pradesh", 14.68, 77.60, "plains"),
    _loc("bhubaneswar", "Bhubaneswar", "Odisha", 20.30, 85.82, "coastal"),
    _loc("puri", "Puri", "Odisha", 19.81, 85.83, "coastal"),
    _loc("baripada", "Similipal (Baripada)", "Odisha", 21.94, 86.73, "plains", "forest"),
    _loc("vizag", "Visakhapatnam", "Andhra Pradesh", 17.69, 83.22, "coastal", "urban"),
    _loc("puducherry", "Puducherry", "Puducherry", 11.94, 79.81, "coastal"),
    _loc("nagapattinam", "Nagapattinam", "Tamil Nadu", 10.77, 79.84, "coastal"),
    _loc("tvm", "Thiruvananthapuram", "Kerala", 8.52, 76.94, "coastal"),
    _loc("kochi", "Kochi", "Kerala", 9.93, 76.27, "coastal", "urban"),
    _loc("idukki", "Idukki", "Kerala", 9.85, 76.97, "hills", "landslide", "forest"),
    _loc("wayanad", "Wayanad", "Kerala", 11.69, 76.13, "hills", "landslide", "forest"),
    _loc("kodagu", "Kodagu (Madikeri)", "Karnataka", 12.42, 75.74, "hills", "landslide", "forest"),
    _loc("mangaluru", "Mangaluru", "Karnataka", 12.91, 74.86, "coastal"),
    _loc("panaji", "Panaji", "Goa", 15.49, 73.83, "coastal"),
    _loc("ratnagiri", "Ratnagiri", "Maharashtra", 16.99, 73.31, "coastal", "landslide"),
    _loc("porbandar", "Porbandar", "Gujarat", 21.64, 69.61, "coastal"),
    _loc("bhuj", "Bhuj (Kutch)", "Gujarat", 23.25, 69.67, "plains", "coastal", "desert"),
    _loc("guwahati", "Guwahati", "Assam", 26.14, 91.74, "plains", "landslide", "urban"),
    _loc("agartala", "Agartala", "Tripura", 23.83, 91.29, "plains"),
    _loc("shillong", "Shillong", "Meghalaya", 25.58, 91.89, "hills", "landslide", "forest"),
    _loc("imphal", "Imphal", "Manipur", 24.82, 93.94, "hills", "landslide", "forest"),
    _loc("aizawl", "Aizawl", "Mizoram", 23.73, 92.72, "hills", "landslide", "forest"),
    _loc("itanagar", "Itanagar", "Arunachal Pradesh", 27.08, 93.61, "hills", "landslide", "forest"),
    _loc("gangtok", "Gangtok", "Sikkim", 27.33, 88.61, "himalaya", "landslide"),
    _loc("darjeeling", "Darjeeling", "West Bengal", 27.04, 88.26, "himalaya", "landslide", "forest"),
    _loc("dehradun", "Dehradun", "Uttarakhand", 30.32, 78.03, "hills", "landslide", "forest"),
    _loc("rudraprayag", "Rudraprayag", "Uttarakhand", 30.28, 78.98, "himalaya", "landslide", "forest"),
    _loc("joshimath", "Joshimath", "Uttarakhand", 30.56, 79.56, "himalaya", "landslide"),
    _loc("shimla", "Shimla", "Himachal Pradesh", 31.10, 77.17, "himalaya", "landslide", "forest"),
    _loc("manali", "Manali", "Himachal Pradesh", 32.24, 77.19, "himalaya", "landslide"),
    _loc("srinagar", "Srinagar", "Jammu & Kashmir", 34.08, 74.80, "himalaya"),
    _loc("gulmarg", "Gulmarg", "Jammu & Kashmir", 34.05, 74.38, "himalaya", "landslide"),
    _loc("leh", "Leh", "Ladakh", 34.15, 77.58, "himalaya"),
    _loc("portblair", "Port Blair", "Andaman & Nicobar", 11.62, 92.73, "coastal", "forest"),
    _loc("kavaratti", "Kavaratti", "Lakshadweep", 10.57, 72.64, "coastal"),
]
LOCATION_BY_ID = {l["id"]: l for l in LOCATIONS}

# Major river points for GloFAS discharge forecasts (Open-Meteo Flood API)
RIVER_POINTS = [
    {"id": "brahmaputra_guwahati", "river": "Brahmaputra", "name": "Guwahati", "lat": 26.19, "lon": 91.70},
    {"id": "brahmaputra_dibrugarh", "river": "Brahmaputra", "name": "Dibrugarh", "lat": 27.49, "lon": 94.91},
    {"id": "barak_silchar", "river": "Barak", "name": "Silchar", "lat": 24.83, "lon": 92.79},
    {"id": "teesta_jalpaiguri", "river": "Teesta", "name": "Jalpaiguri", "lat": 26.52, "lon": 88.72},
    {"id": "ganga_varanasi", "river": "Ganga", "name": "Varanasi", "lat": 25.31, "lon": 83.02},
    {"id": "ganga_patna", "river": "Ganga", "name": "Patna", "lat": 25.62, "lon": 85.18},
    {"id": "ganga_farakka", "river": "Ganga", "name": "Farakka", "lat": 24.80, "lon": 87.92},
    {"id": "kosi_birpur", "river": "Kosi", "name": "Birpur", "lat": 26.53, "lon": 87.00},
    {"id": "yamuna_delhi", "river": "Yamuna", "name": "Delhi", "lat": 28.65, "lon": 77.25},
    {"id": "sutlej_ropar", "river": "Sutlej", "name": "Ropar", "lat": 30.97, "lon": 76.52},
    {"id": "damodar_durgapur", "river": "Damodar", "name": "Durgapur", "lat": 23.48, "lon": 87.30},
    {"id": "mahanadi_cuttack", "river": "Mahanadi", "name": "Cuttack", "lat": 20.48, "lon": 85.88},
    {"id": "godavari_rajahmundry", "river": "Godavari", "name": "Rajahmundry", "lat": 17.00, "lon": 81.78},
    {"id": "krishna_vijayawada", "river": "Krishna", "name": "Vijayawada", "lat": 16.51, "lon": 80.61},
    {"id": "cauvery_srirangapatna", "river": "Cauvery", "name": "Srirangapatna", "lat": 12.42, "lon": 76.69},
    {"id": "periyar_aluva", "river": "Periyar", "name": "Aluva", "lat": 10.11, "lon": 76.35},
    {"id": "narmada_bharuch", "river": "Narmada", "name": "Bharuch", "lat": 21.71, "lon": 72.98},
    {"id": "tapi_surat", "river": "Tapi", "name": "Surat", "lat": 21.19, "lon": 72.83},
]

# Offshore points for wave / storm-surge forecasts (Open-Meteo Marine API)
MARINE_POINTS = [
    {"id": "gujarat", "name": "Off Saurashtra coast", "lat": 21.0, "lon": 68.5},
    {"id": "mumbai", "name": "Off Mumbai", "lat": 18.9, "lon": 72.3},
    {"id": "konkan", "name": "Off Konkan-Goa", "lat": 15.3, "lon": 73.2},
    {"id": "kerala", "name": "Off Kerala", "lat": 9.5, "lon": 75.8},
    {"id": "lakshadweep", "name": "Lakshadweep Sea", "lat": 10.5, "lon": 72.3},
    {"id": "mannar", "name": "Gulf of Mannar", "lat": 8.5, "lon": 78.6},
    {"id": "chennai", "name": "Off Chennai", "lat": 13.0, "lon": 80.6},
    {"id": "andhra", "name": "Off Andhra coast", "lat": 17.5, "lon": 83.6},
    {"id": "odisha", "name": "Off Odisha", "lat": 19.8, "lon": 86.3},
    {"id": "bengal", "name": "North Bay of Bengal", "lat": 21.4, "lon": 88.2},
    {"id": "andaman", "name": "Andaman Sea", "lat": 11.5, "lon": 93.0},
]

# ---------------------------------------------------------------------------
# Hazard catalogue
# ---------------------------------------------------------------------------
HAZARDS = [
    {"id": "thunderstorm", "name": "Thunderstorm & Lightning", "icon": "⛈️", "group": "Meteorological", "method": "Forecast"},
    {"id": "heavy_rain", "name": "Heavy Rainfall", "icon": "🌧️", "group": "Meteorological", "method": "Forecast"},
    {"id": "cloudburst", "name": "Cloudburst", "icon": "🌩️", "group": "Meteorological", "method": "Risk prediction"},
    {"id": "cyclone", "name": "Cyclone", "icon": "🌀", "group": "Meteorological", "method": "Forecast / Tracking"},
    {"id": "strong_wind", "name": "Strong Wind / Squall", "icon": "💨", "group": "Meteorological", "method": "Forecast"},
    {"id": "storm_surge", "name": "High Waves / Storm Surge", "icon": "🌊", "group": "Oceanographic", "method": "Forecast"},
    {"id": "heatwave", "name": "Heatwave", "icon": "🔥", "group": "Meteorological", "method": "Forecast"},
    {"id": "coldwave", "name": "Cold Wave", "icon": "🥶", "group": "Meteorological", "method": "Forecast"},
    {"id": "snowfall", "name": "Heavy Snowfall", "icon": "❄️", "group": "Meteorological", "method": "Forecast"},
    {"id": "avalanche", "name": "Avalanche", "icon": "🏔️", "group": "Cryospheric", "method": "Risk prediction"},
    {"id": "fog", "name": "Dense Fog", "icon": "🌫️", "group": "Meteorological", "method": "Forecast"},
    {"id": "dust_storm", "name": "Dust Storm", "icon": "🏜️", "group": "Meteorological", "method": "Forecast"},
    {"id": "air_pollution", "name": "Severe Air Pollution", "icon": "😷", "group": "Environmental", "method": "Forecast"},
    {"id": "flood", "name": "Flood", "icon": "🌊", "group": "Hydrological", "method": "Risk prediction"},
    {"id": "landslide", "name": "Landslide", "icon": "⛰️", "group": "Geological", "method": "Risk prediction"},
    {"id": "earthquake", "name": "Earthquake", "icon": "🫨", "group": "Geological", "method": "Real-time detection"},
    {"id": "tsunami", "name": "Tsunami", "icon": "🌊", "group": "Geological", "method": "Early warning / Detection"},
    {"id": "forest_fire", "name": "Forest Fire", "icon": "🌲", "group": "Biological/Environmental", "method": "Risk prediction / Detection"},
    {"id": "drought", "name": "Drought", "icon": "🌵", "group": "Climatological", "method": "Long-term forecasting"},
    {"id": "volcano", "name": "Volcanic Activity", "icon": "🌋", "group": "Geological", "method": "Detection"},
]
HAZARD_BY_ID = {h["id"]: h for h in HAZARDS}

# IMD-style colour-coded levels
LEVELS = [
    {"id": "green", "min": 0, "label": "No warning", "action": "No action"},
    {"id": "yellow", "min": 25, "label": "Watch", "action": "Be aware"},
    {"id": "orange", "min": 50, "label": "Alert", "action": "Be prepared"},
    {"id": "red", "min": 75, "label": "Warning", "action": "Take action"},
]

# Short public guidance shown with alerts (based on NDMA do's & don'ts)
ADVICE = {
    "thunderstorm": "Stay indoors, unplug appliances, avoid trees and open fields; follow the 30-30 lightning rule.",
    "heavy_rain": "Avoid waterlogged roads and underpasses; keep emergency kit ready; follow local traffic advisories.",
    "cloudburst": "Move away from streams and steep slopes in hilly areas; avoid travel on mountain roads.",
    "cyclone": "Follow evacuation orders, secure loose objects, stock water and food, fishermen must not venture to sea.",
    "strong_wind": "Secure loose structures and hoardings; avoid standing under trees or weak walls.",
    "storm_surge": "Fishermen should not venture into sea; stay away from beaches and low-lying coastal areas.",
    "heatwave": "Drink water often, avoid outdoors 12-4 PM, wear light cotton clothes, check on elderly and children.",
    "coldwave": "Wear layered woollens, avoid prolonged exposure, never use coal heaters in closed rooms.",
    "snowfall": "Avoid travel on high passes; keep heating fuel, food and medicines stocked.",
    "avalanche": "Do not venture into avalanche-prone slopes; follow district administration advisories.",
    "fog": "Drive slowly with low-beam fog lights; expect flight and train delays.",
    "dust_storm": "Stay indoors, close windows, use masks; drivers should pull over safely.",
    "air_pollution": "Limit outdoor exertion, use N95 masks, keep windows closed; sensitive groups stay indoors.",
    "flood": "Move to higher ground, switch off electricity, avoid walking or driving through flood water.",
    "landslide": "Avoid hill roads during heavy rain; watch for cracks, tilting trees and sudden muddy streams.",
    "earthquake": "Drop, Cover and Hold On; after shaking stops, move to open ground and expect aftershocks.",
    "tsunami": "Move immediately to high ground or inland; do not wait for official orders if the sea recedes.",
    "forest_fire": "Avoid lighting fires near forests; report smoke to forest department (1926 / local numbers).",
    "drought": "Conserve water, follow agricultural contingency plans and district water advisories.",
    "volcano": "Mariners avoid the vicinity; follow coast guard advisories.",
}

# Indian states / UTs (for location extraction from text)
INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Delhi", "Jammu", "Kashmir", "Ladakh",
    "Puducherry", "Andaman", "Nicobar", "Lakshadweep", "Chandigarh",
]
