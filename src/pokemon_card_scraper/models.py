"""Flat card record, easy to write to CSV."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any


@dataclass
class Card:
    id: str
    name: str
    supertype: str | None = None
    subtypes: str | None = None
    hp: str | None = None
    types: str | None = None
    rarity: str | None = None
    set_id: str | None = None
    set_name: str | None = None
    number: str | None = None
    artist: str | None = None
    image_small: str | None = None
    image_large: str | None = None
    tcgplayer_url: str | None = None
    market_price: float | None = None

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "Card":
        card_set = data.get("set") or {}
        images = data.get("images") or {}
        tcgplayer = data.get("tcgplayer") or {}
        return cls(
            id=data["id"],
            name=data["name"],
            supertype=data.get("supertype"),
            subtypes=_join(data.get("subtypes")),
            hp=data.get("hp"),
            types=_join(data.get("types")),
            rarity=data.get("rarity"),
            set_id=card_set.get("id"),
            set_name=card_set.get("name"),
            number=data.get("number"),
            artist=data.get("artist"),
            image_small=images.get("small"),
            image_large=images.get("large"),
            tcgplayer_url=tcgplayer.get("url"),
            market_price=_first_market_price(tcgplayer.get("prices") or {}),
        )

    @classmethod
    def field_names(cls) -> list[str]:
        return [f.name for f in fields(cls)]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _join(values: list[str] | None) -> str | None:
    return ", ".join(values) if values else None


def _first_market_price(prices: dict[str, dict[str, Any]]) -> float | None:
    """Return the market price of the first printing that has one (normal, holofoil, ...)."""
    for printing in prices.values():
        market = printing.get("market")
        if market is not None:
            return float(market)
    return None
