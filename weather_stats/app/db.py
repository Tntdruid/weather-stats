"""SQLite storage: raw sensor samples plus one row per sensor and hour.

The hourly rows come from Home Assistant's long-term statistics when they exist (source 'recorder'), which
reach back as far as Home Assistant has recorded the sensor. Hours the recorder hasn't summed up yet, such as
the current one, are built from the raw samples (source 'samples') and replaced once the recorder has them.
"""
import logging
import sqlite3
import threading
from typing import Iterable, Optional

from config import DB_DIR

log = logging.getLogger("db")

DB_NAME = "weather_stats.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    entity TEXT NOT NULL,
    ts     REAL NOT NULL,   -- unix seconds, UTC
    value  REAL NOT NULL,
    PRIMARY KEY (entity, ts)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS hourly (
    entity TEXT NOT NULL,
    hour   INTEGER NOT NULL,  -- unix seconds at the start of the hour, UTC
    mean   REAL,
    min    REAL,
    max    REAL,
    source TEXT NOT NULL,     -- 'recorder' or 'samples'
    PRIMARY KEY (entity, hour)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

_lock = threading.RLock()
_conn: Optional[sqlite3.Connection] = None
# bumped on every write, so cached statistics know when to recompute
version = 0


def connect() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        DB_DIR.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(DB_DIR / DB_NAME, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA)
        _conn.commit()
    return _conn


def close() -> None:
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None


def _changed() -> None:
    global version
    version += 1


def query(sql: str, params=()) -> list:
    with _lock:
        return [dict(r) for r in connect().execute(sql, params).fetchall()]


def execute(sql: str, params=()) -> None:
    with _lock:
        conn = connect()
        conn.execute(sql, params)
        conn.commit()
        _changed()


def get_meta(key: str, default=None):
    rows = query("SELECT value FROM meta WHERE key=?", (key,))
    return rows[0]["value"] if rows else default


def set_meta(key: str, value) -> None:
    if get_meta(key) == (None if value is None else str(value)):
        return
    execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, None if value is None else str(value)))


def hour_of(ts: float) -> int:
    return int(ts // 3600 * 3600)


def add_samples(entity: str, samples: Iterable[tuple]) -> int:
    """Store (ts, value) samples and refresh the hours they fall in. Returns how many were new."""
    samples = [(float(ts), float(v)) for ts, v in samples]
    if not samples:
        return 0
    with _lock:
        conn = connect()
        before = conn.total_changes
        conn.executemany("INSERT OR IGNORE INTO samples (entity, ts, value) VALUES (?, ?, ?)",
                         [(entity, ts, v) for ts, v in samples])
        added = conn.total_changes - before
        if added:
            for hour in sorted({hour_of(ts) for ts, _ in samples}):
                _rebuild_hour(conn, entity, hour)
            conn.commit()
            _changed()
        return added


def _rebuild_hour(conn, entity: str, hour: int) -> None:
    """Summarise one hour from the samples; the value carried in from the previous hour counts too,
    since a sensor that doesn't change sends nothing."""
    values = [r[0] for r in conn.execute(
        "SELECT value FROM samples WHERE entity=? AND ts>=? AND ts<?", (entity, hour, hour + 3600))]
    carried = conn.execute("SELECT ts, value FROM samples WHERE entity=? AND ts<? ORDER BY ts DESC LIMIT 1",
                           (entity, hour)).fetchone()
    if carried and hour - carried[0] < 6 * 3600:  # older than that, the sensor was probably away
        values.append(carried[1])
    if not values:
        return
    conn.execute(
        """INSERT INTO hourly (entity, hour, mean, min, max, source) VALUES (?, ?, ?, ?, ?, 'samples')
           ON CONFLICT(entity, hour) DO UPDATE SET mean=excluded.mean, min=excluded.min, max=excluded.max
           WHERE hourly.source != 'recorder'""",
        (entity, hour, sum(values) / len(values), min(values), max(values)))


def add_hourly(entity: str, rows: Iterable[tuple]) -> int:
    """Store (hour, mean, min, max) rows from Home Assistant's long-term statistics; they win over samples."""
    rows = [r for r in rows if any(v is not None for v in r[1:])]
    if not rows:
        return 0
    with _lock:
        conn = connect()
        conn.executemany(
            """INSERT INTO hourly (entity, hour, mean, min, max, source) VALUES (?, ?, ?, ?, ?, 'recorder')
               ON CONFLICT(entity, hour) DO UPDATE SET mean=excluded.mean, min=excluded.min, max=excluded.max,
                                                       source='recorder'""",
            [(entity, int(h), mean, lo, hi) for h, mean, lo, hi in rows])
        conn.commit()
        _changed()
        return len(rows)


def last_recorder_hour(entity: str) -> Optional[int]:
    return query("SELECT MAX(hour) AS h FROM hourly WHERE entity=? AND source='recorder'", (entity,))[0]["h"]


def last_sample_ts(entity: str) -> Optional[float]:
    return query("SELECT MAX(ts) AS t FROM samples WHERE entity=?", (entity,))[0]["t"]
