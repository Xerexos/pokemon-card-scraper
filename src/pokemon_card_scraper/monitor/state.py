"""Remembers what the bot has seen, so it only alerts on changes."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .models import Listing

PRICE_DROP = 0.95  # alert when the price falls at least 5%


class State:
    def __init__(self, path: str | Path = "state.db") -> None:
        self.db = sqlite3.connect(str(path))
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS listings (
                key TEXT PRIMARY KEY, title TEXT, price REAL, in_stock INTEGER,
                first_seen REAL, last_seen REAL
            );
            CREATE TABLE IF NOT EXISTS seeded (scope TEXT PRIMARY KEY);
        """)

    def is_seeded(self, scope: str) -> bool:
        return self.db.execute("SELECT 1 FROM seeded WHERE scope = ?", (scope,)).fetchone() is not None

    def mark_seeded(self, scope: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO seeded VALUES (?)", (scope,))
        self.db.commit()

    def update(self, listing: Listing) -> str | None:
        """Save the listing and return why it is worth an alert ("new", "restock", "price drop"), or None."""
        now = time.time()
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
