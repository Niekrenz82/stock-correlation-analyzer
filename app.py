"""Local web server for the Stock Correlation Analyzer.

Run:  python app.py   then open http://127.0.0.1:5000
"""
import logging
import re

from flask import Flask, jsonify, request, send_from_directory

from analysis import AnalysisError, analyze

logging.basicConfig(level=logging.INFO)
app = Flask(__name__, static_folder="static")


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.post("/api/analyze")
def api_analyze():
    body = request.get_json(silent=True) or {}
    raw = body.get("tickers", "")
    tickers = raw if isinstance(raw, list) else re.split(r"[\s,;]+", str(raw))
    try:
        return jsonify(analyze(tickers, body.get("period", "1y")))
    except AnalysisError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:  # unexpected (network, Yahoo changes, ...)
        app.logger.exception("analysis failed")
        return jsonify({"error": f"Unexpected error: {exc}"}), 500


if __name__ == "__main__":
    print("\n  Stock Correlation Analyzer running at http://127.0.0.1:5000\n")
    app.run(host="127.0.0.1", port=5000, debug=False)
