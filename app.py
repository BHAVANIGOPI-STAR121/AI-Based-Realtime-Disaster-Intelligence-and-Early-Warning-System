"""
India Disaster Intelligence & Early Warning System
Flask API + dashboard.   Run:  python app.py   then open http://localhost:5000
"""
import json
import logging
import os

from flask import Flask, Response, abort, jsonify, render_template, request, stream_with_context

import config
from config import HAZARDS, LEVELS, LOCATION_BY_ID
from services import scheduler
from services.engine import day_label, ist_today
from services.store import store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = Flask(__name__)
app.json.sort_keys = False


@app.route("/")
def index():
    return render_template("index.html")


@app.get("/api/overview")
def overview():
    a = store.get_analysis()
    if not a:
        return jsonify({"ready": False, "version": store.version, "sources": store.get_sources()})
    slim_locs = [{k: v for k, v in l.items() if k != "scores"} | {
        "scores": {h: {"score": s["score"], "level": s["level"]} for h, s in l["scores"].items()}}
        for l in a["locations"]]
    return jsonify({"ready": True, "version": store.version, "updated_at": store.updated_at,
                    **{k: v for k, v in a.items() if k != "locations"}, "locations": slim_locs})


@app.get("/api/location/<loc_id>")
def location(loc_id):
    loc = LOCATION_BY_ID.get(loc_id)
    if not loc:
        abort(404)
    a = store.get_analysis() or {}
    computed = next((l for l in a.get("locations", []) if l["id"] == loc_id), None)
    w = (store.get_raw("weather") or {}).get(loc_id) or {}
    d = w.get("daily") or {}
    today = ist_today()
    keys = ["temperature_2m_max", "temperature_2m_min", "precipitation_sum", "snowfall_sum",
            "wind_gusts_10m_max", "precipitation_probability_max", "weather_code"]
    forecast = []
    for i, t in enumerate(d.get("time") or []):
        if t < today:
            continue
        forecast.append({"date": t, "label": day_label(t), **{k: (d.get(k) or [None] * (i + 1))[i] for k in keys}})
    anomalies = [x for x in a.get("anomalies", []) if x["location_id"] == loc_id]
    return jsonify({"location": loc, "computed": computed, "forecast": forecast, "anomalies": anomalies})


@app.get("/api/river/<rid>")
def river(rid):
    r = getattr(store, "rivers_full", {}).get(rid)
    if not r:
        abort(404)
    return jsonify(r)


@app.get("/api/earthquakes")
def earthquakes():
    return jsonify({"earthquakes": store.get_raw("earthquakes") or [], "tsunami": store.get_raw("tsunami") or []})


@app.get("/api/news")
def news():
    items = store.get_raw("news") or []
    hz = request.args.get("hazard")
    if hz:
        items = [n for n in items if n["hazard"] == hz]
    return jsonify(items)


@app.get("/api/official")
def official():
    return jsonify(store.get_raw("sachet") or [])


@app.get("/api/events")
def events():
    fires = store.get_raw("fires") or []
    return jsonify({"gdacs": store.get_raw("gdacs") or [], "eonet": store.get_raw("eonet") or [],
                    "fires": fires[:1500], "fires_total": len(fires)})


@app.get("/api/meta")
def meta():
    return jsonify({"hazards": HAZARDS, "levels": LEVELS, "advice": config.ADVICE,
                    "firms_enabled": bool(config.FIRMS_MAP_KEY), "intervals": config.INTERVALS})


@app.get("/api/sources")
def sources():
    return jsonify(store.get_sources())


@app.post("/api/refresh")
def refresh():
    body = request.get_json(silent=True) or {}
    scheduler.trigger(body.get("sources"))
    return jsonify({"ok": True})


@app.get("/api/stream")
def stream():
    """Server-Sent Events: pushes a message whenever the risk picture changes."""
    def gen():
        known = -1
        yield "retry: 5000\n\n"
        while True:
            v = store.wait_for_version(known, timeout=20)
            if v != known:
                known = v
                payload = {"version": v, "updated_at": store.updated_at}
                yield f"event: update\ndata: {json.dumps(payload)}\n\n"
            else:
                yield ": keep-alive\n\n"

    return Response(stream_with_context(gen()), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def main():
    scheduler.start()
    scheduler.trigger()
    app.run(host=config.HOST, port=config.PORT, threaded=True, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
