"""SQLite storage for analysis results."""
import os
os.makedirs("data", exist_ok=True)
import json
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "results.db"


def _conn():
    DB_PATH.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT, field_id TEXT, captured_at TEXT,
            lat REAL, lon REAL,
            health_label TEXT, p_healthy REAL,
            top_symptom TEXT, top_symptom_p REAL,
            pest_count INTEGER, pest_counts_json TEXT,
            needs_inspection INTEGER, analysed_at TEXT)""")


def save_result(r, filename, field_id):
    with _conn() as c:
        c.execute("""INSERT INTO analyses (filename, field_id, captured_at, lat, lon,
                     health_label, p_healthy, top_symptom, top_symptom_p, pest_count,
                     pest_counts_json, needs_inspection, analysed_at)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (filename, field_id, r["captured_at"], r["lat"], r["lon"],
                   r["health_label"], r["p_healthy"], r["top_symptom"], r["top_symptom_p"],
                   r["pest_count"], json.dumps(r["pest_counts"]),
                   int(r["needs_inspection"]), datetime.now().isoformat(timespec="seconds")))


def all_results():
    with _conn() as c:
        return [dict(row) for row in c.execute("SELECT * FROM analyses ORDER BY id DESC")]