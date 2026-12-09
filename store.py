"""Remembers every proposal and decision in a small local database file (state.db).
This is what makes re-runs safe: a decided proposal is never proposed again."""
import json
import sqlite3
from datetime import datetime, timezone

from config import DB_PATH


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS proposals (
        key TEXT PRIMARY KEY, run_id TEXT, kind TEXT, account_id TEXT, title TEXT, data TEXT,
        status TEXT, created_at TEXT, decided_at TEXT, result TEXT, comment TEXT)""")
    conn.commit()
    return conn


def add_if_new(conn, p, run_id):
    cur = conn.execute(
        "INSERT OR IGNORE INTO proposals (key, run_id, kind, account_id, title, data, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)",
        (p["key"], run_id, p["kind"], p.get("account_id"), p["title"], json.dumps(p, default=str), now()))
    conn.commit()
    return cur.rowcount == 1


def supersede_missing(conn, live_keys):
    """Pending items the latest run no longer produces are out of date, so we retire them."""
    rows = conn.execute("SELECT key FROM proposals WHERE status IN ('pending', 'failed')").fetchall()
    stale = [r["key"] for r in rows if r["key"] not in live_keys]
    for k in stale:
        conn.execute("UPDATE proposals SET status='superseded', decided_at=? WHERE key=?", (now(), k))
    conn.commit()
    return len(stale)


def open_items(conn):
    return conn.execute("SELECT * FROM proposals WHERE status IN ('pending', 'failed') "
                        "ORDER BY kind, title").fetchall()


def decided_items(conn):
    return conn.execute("SELECT * FROM proposals WHERE status NOT IN ('pending', 'failed') "
                        "ORDER BY decided_at DESC").fetchall()


def set_status(conn, key, status, result="", comment=""):
    conn.execute("UPDATE proposals SET status=?, decided_at=?, result=?, comment=? WHERE key=?",
                 (status, now(), result, comment, key))
    conn.commit()


def save_data(conn, key, data):
    conn.execute("UPDATE proposals SET data=? WHERE key=?", (json.dumps(data, default=str), key))
    conn.commit()
