import sqlite3

from config import DB_PATH


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_db() -> None:
    if not DB_PATH.exists():
        from init_db import main as build
        build(force=True)


def latest_snapshot(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT MAX(snapshot_date) FROM quotes").fetchone()
    return row[0] if row and row[0] else None


def snapshot_month(conn: sqlite3.Connection) -> str:
    latest = latest_snapshot(conn)
    return latest[:7] if latest else "2026-11"


def latest_month(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT MAX(month_key) FROM monthly_index").fetchone()
    return row[0] if row and row[0] else "2026-09"


def meta_value(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT v FROM meta WHERE k = ?", (key,)).fetchone()
    return row[0] if row else default


def shop_coverage(conn: sqlite3.Connection) -> float:
    row = conn.execute("SELECT COUNT(*) n, SUM(usable) u FROM shops").fetchone()
    if not row or not row["n"]:
        return 0.0
    return round((row["u"] or 0) / row["n"], 4)