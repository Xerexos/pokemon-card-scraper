"""Write cards to JSON or CSV."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from pathlib import Path

from .models import Card


def write_json(cards: Iterable[Card], path: Path) -> int:
    rows = [c.to_dict() for c in cards]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(rows)


def write_csv(cards: Iterable[Card], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=Card.field_names())
        writer.writeheader()
        for card in cards:
            writer.writerow(card.to_dict())
            count += 1
    return count


def write(cards: Iterable[Card], path: Path) -> int:
    if path.suffix.lower() == ".csv":
        return write_csv(cards, path)
    return write_json(cards, path)
