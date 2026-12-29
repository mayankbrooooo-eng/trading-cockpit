import json
import sqlite3
from datetime import datetime
from flask import Flask, render_template, jsonify, request, send_from_directory, Response
from config import REAL_PAIRS, TIMEFRAMES, DEFAULT_SETTINGS, DB_PATH
from engine import analyze_pair
from journal import init_db, save_signal, update_status, get_signals, get_stats

app = Flask(__name__)
init_db()

# In-memory state for on-demand control
STATE = {
    "scanning": False,
    "settings": {
        "min_score": DEFAULT_SETTINGS["min_score"],
        "cooldown_candles": DEFAULT_SETTINGS["cooldown_candles"],
        "scan_interval_sec": DEFAULT_SETTINGS["scan_interval_sec"],
        "checks": dict(DEFAULT_SETTINGS["checks"]),
    },
    "cooldowns": {},  # "pair_tf" -> last_candle_time
}

@app.route("/")
def index():
    return render_template("index.html", pairs=list(REAL_PAIRS.keys()), timeframes=TIMEFRAMES)

@app.route("/manifest.json")
def manifest():
    return jsonify({
        "name": "Binary Trading Cockpit",
        "short_name": "Cockpit",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#090d16",
        "theme_color": "#090d16",
        "icons": []
    })

@app.route("/sw.js")
def service_worker():
    return send_from_directory(".", "sw.js", mimetype="application/javascript")

@app.route("/api/state", methods=["GET"])
def api_state():
    return jsonify({
        "scanning": STATE["scanning"],
        "settings": STATE["settings"],
        "signals": get_signals(50),
        "stats": get_stats(),
    })

@app.route("/api/toggle_scan", methods=["POST"])
def api_toggle_scan():
    data = request.get_json() or {}
    STATE["scanning"] = bool(data.get("scanning", False))
    return jsonify({"scanning": STATE["scanning"]})

@app.route("/api/settings", methods=["POST"])
def api_settings():
    data = request.get_json() or {}
    if "min_score" in data:
        STATE["settings"]["min_score"] = int(data["min_score"])
    if "checks" in data and isinstance(data["checks"], dict):
        for k, v in data["checks"].items():
            if k in STATE["settings"]["checks"]:
                STATE["settings"]["checks"][k] = bool(v)
    return jsonify({"settings": STATE["settings"]})

@app.route("/api/chart", methods=["GET"])
def api_chart():
    pair = request.args.get("pair", "EUR/USD")
    tf = request.args.get("tf", "1m")
    symbol = REAL_PAIRS.get(pair)
    if not symbol:
        return jsonify({"error": "Invalid pair"}), 400
    res = analyze_pair(pair, symbol, tf, STATE["settings"])
    return jsonify(res["chart"] or {})

@app.route("/api/scan", methods=["POST"])
def api_scan():
    if not STATE["scanning"]:
        return jsonify({"new_signals": []})
    data = request.get_json() or {}
    tf = data.get("tf", "1m")
    new_signals = []

    for pair, symbol in REAL_PAIRS.items():
        res = analyze_pair(pair, symbol, tf, STATE["settings"])
        sig = res.get("signal")
        if sig:
            key = f"{pair}_{tf}"
            if STATE["cooldowns"].get(key) != sig["candle_time"]:
                sig_id = save_signal(sig)
                if sig_id:
                    sig["id"] = sig_id
                    sig["status"] = "PENDING"
                    STATE["cooldowns"][key] = sig["candle_time"]
                    new_signals.append(sig)

    return jsonify({
        "new_signals": new_signals,
        "signals": get_signals(50),
        "stats": get_stats(),
    })

@app.route("/api/outcome", methods=["POST"])
def api_outcome():
    data = request.get_json() or {}
    sig_id = int(data.get("id", 0))
    status = data.get("status", "PENDING")
    update_status(sig_id, status)
    return jsonify({"ok": True, "stats": get_stats(), "signals": get_signals(50)})

@app.route("/api/export", methods=["GET"])
def api_export():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM signals ORDER BY id ASC").fetchall()]
    conn.close()
    payload = json.dumps({"exported_at": datetime.now().isoformat(), "signals": rows}, indent=2)
    return Response(
        payload,
        mimetype="application/json",
        headers={"Content-Disposition": "attachment; filename=trading_journal_backup.json"},
    )

@app.route("/api/import", methods=["POST"])
def api_import():
    data = request.get_json() or {}
    rows = data.get("signals", [])
    imported = 0
    for r in rows:
        sig = {
            "pair": r.get("pair"),
            "timeframe": r.get("timeframe"),
            "direction": r.get("direction"),
            "score": int(r.get("score", 0)),
            "entry_price": float(r.get("entry_price", 0.0)),
            "candle_time": r.get("candle_time"),
            "reasons": r.get("reasons", ""),
        }
        if sig["pair"] and sig["timeframe"] and sig["direction"] and sig["candle_time"]:
            sig_id = save_signal(sig)
            if sig_id and r.get("status") in ("WIN", "LOSS", "DROP", "PENDING"):
                update_status(sig_id, r["status"])
                imported += 1
    return jsonify({"ok": True, "imported": imported, "stats": get_stats(), "signals": get_signals(50)})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=False)
