import sqlite3
from datetime import datetime
from config import DB_PATH

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pair TEXT,
            timeframe TEXT,
            direction TEXT,
            score INTEGER,
            entry_price REAL,
            candle_time TEXT,
            reasons TEXT,
            status TEXT DEFAULT 'PENDING',
            created_at TEXT,
            UNIQUE(pair, timeframe, candle_time)
        )
    """)
    conn.commit()
    conn.close()

def save_signal(sig: dict):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute("""
            INSERT INTO signals (pair, timeframe, direction, score, entry_price, candle_time, reasons, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
        """, (
            sig["pair"], sig["timeframe"], sig["direction"], sig["score"],
            sig["entry_price"], sig["candle_time"], sig["reasons"],
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ))
        conn.commit()
        return c.lastrowid
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()

def update_status(sig_id: int, status: str):
    if status not in ("WIN", "LOSS", "DROP", "PENDING"):
        return False
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE signals SET status = ? WHERE id = ?", (status, sig_id))
    conn.commit()
    conn.close()
    return True

def get_signals(limit: int = 50):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    rows = c.execute("SELECT * FROM signals ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_stats():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    rows = c.execute("SELECT pair, timeframe, reasons, status FROM signals").fetchall()
    conn.close()

    def calc(wins, losses):
        total = wins + losses
        return round((wins / total) * 100, 1) if total > 0 else 0.0

    overall = {"WIN": 0, "LOSS": 0, "DROP": 0, "PENDING": 0}
    by_tf, by_pair, by_strat = {}, {}, {}

    for r in rows:
        st = r["status"]
        overall[st] = overall.get(st, 0) + 1
        tf, pair = r["timeframe"], r["pair"]
        by_tf.setdefault(tf, {"WIN": 0, "LOSS": 0})
        by_pair.setdefault(pair, {"WIN": 0, "LOSS": 0})
        if st in ("WIN", "LOSS"):
            by_tf[tf][st] += 1
            by_pair[pair][st] += 1
            for tag in [x.strip() for x in (r["reasons"] or "").split(",") if x.strip()]:
                by_strat.setdefault(tag, {"WIN": 0, "LOSS": 0})
                by_strat[tag][st] += 1

    return {
        "overall": {**overall, "win_rate": calc(overall["WIN"], overall["LOSS"])},
        "by_tf": {k: {**v, "win_rate": calc(v["WIN"], v["LOSS"])} for k, v in by_tf.items()},
        "by_pair": {k: {**v, "win_rate": calc(v["WIN"], v["LOSS"])} for k, v in by_pair.items()},
        "by_strat": {k: {**v, "win_rate": calc(v["WIN"], v["LOSS"])} for k, v in by_strat.items()},
    }
