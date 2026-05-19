"""
database.py — SQLite handler
Tables:
  movies   — movie queue (pending / posted)
  schedule — post timing config
"""

import sqlite3, json, os
from datetime import datetime

DB_PATH = os.getenv("DB_PATH", "movies.db")

# ── Init ──────────────────────────────────────────────────────────────────────
def init_db():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS movies (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            imdb_id       TEXT UNIQUE,
            title         TEXT,
            year          TEXT,
            genre         TEXT,
            language      TEXT,
            runtime       TEXT,
            imdb_rating   TEXT,
            director      TEXT,
            cast          TEXT,
            plot          TEXT,
            poster_url    TEXT,
            release_date  TEXT,
            links         TEXT,        -- JSON: {"480p":"url","720p":"url",...}
            status        TEXT DEFAULT 'pending',   -- pending | posted
            added_at      TEXT,
            posted_at     TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS schedule (
            id          INTEGER PRIMARY KEY CHECK (id = 1),
            times_json  TEXT DEFAULT '["09:00","21:00"]',  -- list of HH:MM strings
            enabled     INTEGER DEFAULT 1
        )
    """)

    # Default schedule row
    cur.execute("INSERT OR IGNORE INTO schedule (id) VALUES (1)")
    con.commit()
    con.close()

# ── Movie helpers ─────────────────────────────────────────────────────────────
def add_movie(data: dict) -> int:
    """Insert or replace movie. Returns row id."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        INSERT INTO movies
            (imdb_id, title, year, genre, language, runtime,
             imdb_rating, director, cast, plot, poster_url,
             release_date, links, status, added_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(imdb_id) DO UPDATE SET
            links        = excluded.links,
            release_date = excluded.release_date,
            status       = CASE WHEN movies.status='posted' THEN 'posted' ELSE 'pending' END
    """, (
        data["imdb_id"], data["title"], data["year"], data["genre"],
        data["language"], data["runtime"], data["imdb_rating"],
        data["director"], data["cast"], data["plot"], data["poster_url"],
        data["release_date"], json.dumps(data["links"]),
        "pending", datetime.now().isoformat()
    ))
    row_id = cur.lastrowid
    con.commit()
    con.close()
    return row_id

def get_next_pending() -> dict | None:
    """Return oldest pending movie, or None."""
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("SELECT * FROM movies WHERE status='pending' ORDER BY id ASC LIMIT 1")
    row = cur.fetchone()
    con.close()
    if row:
        d = dict(row)
        d["links"] = json.loads(d["links"] or "{}")
        return d
    return None

def mark_posted(movie_id: int):
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "UPDATE movies SET status='posted', posted_at=? WHERE id=?",
        (datetime.now().isoformat(), movie_id)
    )
    con.commit()
    con.close()

def list_pending() -> list[dict]:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("SELECT id,title,year,release_date,links FROM movies WHERE status='pending' ORDER BY id")
    rows = [dict(r) for r in cur.fetchall()]
    con.close()
    for r in rows:
        r["links"] = json.loads(r["links"] or "{}")
    return rows

def list_posted(limit=10) -> list[dict]:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("SELECT id,title,year,posted_at FROM movies WHERE status='posted' ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in cur.fetchall()]
    con.close()
    return rows

def delete_movie(movie_id: int):
    con = sqlite3.connect(DB_PATH)
    con.execute("DELETE FROM movies WHERE id=?", (movie_id,))
    con.commit()
    con.close()

def get_movie_by_id(movie_id: int) -> dict | None:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    cur.execute("SELECT * FROM movies WHERE id=?", (movie_id,))
    row = cur.fetchone()
    con.close()
    if row:
        d = dict(row)
        d["links"] = json.loads(d["links"] or "{}")
        return d
    return None

# ── Schedule helpers ───────────────────────────────────────────────────────────
def get_schedule() -> dict:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    row = dict(con.execute("SELECT * FROM schedule WHERE id=1").fetchone())
    con.close()
    row["times"] = json.loads(row["times_json"])
    return row

def save_schedule(times: list[str], enabled: bool):
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "UPDATE schedule SET times_json=?, enabled=? WHERE id=1",
        (json.dumps(times), int(enabled))
    )
    con.commit()
    con.close()
