"""Remembers what the bot has seen, so it only alerts on changes."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from .models import Listing

PRICE_DROP = 0.95  # alert when the price falls at least 5%


class State:
    def __init__(self, path: str | Path = "state.db") -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.RLock()  # the bot loop and the web app share this connection
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS listings (
                key TEXT PRIMARY KEY, title TEXT, price REAL, in_stock INTEGER,
                first_seen REAL, last_seen REAL
            );
            CREATE TABLE IF NOT EXISTS seeded (scope TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS alerts (
                ts REAL, watch TEXT, reason TEXT, title TEXT, url TEXT, price REAL, source TEXT
            );
        """)

    def add_alert(self, listing: Listing, reason: str, watch: str) -> None:
        with self.lock:
            self.db.execute("INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (time.time(), watch, reason, listing.title, listing.url, listing.price, listing.source))
            self.db.execute("DELETE FROM alerts WHERE ts < ?", (time.time() - 30 * 86400,))
            self.db.commit()

    def recent_alerts(self, limit: int = 50) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT ts, watch, reason, title, url, price, source FROM alerts "
                                   "ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        keys = ("ts", "watch", "reason", "title", "url", "price", "source")
        return [dict(zip(keys, r)) for r in rows]

    def is_seeded(self, scope: str) -> bool:
        with self.lock:
            return self.db.execute("SELECT 1 FROM seeded WHERE scope = ?", (scope,)).fetchone() is not None

    def mark_seeded(self, scope: str) -> None:
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO seeded VALUES (?)", (scope,))
            self.db.commit()

    def update(self, listing: Listing) -> str | None:
        """Save the listing and return why it is worth an alert ("new", "restock", "price drop"), or None."""
        now = time.time()
        with self.lock:
            row = self.db.execute("SELECT price, in_stock FROM listings WHERE key = ?", (listing.key,)).fetchone()
            self.db.execute(
                """INSERT INTO listings VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET title = excluded.title, price = excluded.price,
                   in_stock = excluded.in_stock, last_seen = excluded.last_seen""",
                (listing.key, listing.title, listing.price, int(listing.in_stock), now, now),
            )
            self.db.commit()
        if not listing.in_stock:
            return None
        if row is None:
            return "new"
        old_price, was_in_stock = row
        if not was_in_stock:
            return "restock"
        if old_price and listing.price is not None and listing.price <= old_price * PRICE_DROP:
            return "price drop"
        return None
