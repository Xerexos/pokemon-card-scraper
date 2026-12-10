from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Listing:
    source: str  # "ebay", "bestbuy", "shopify:store.com", "page:walmart.com"
    id: str  # unique within the source
    title: str
    url: str
    price: float | None
    in_stock: bool
    currency: str = "USD"
    image: str | None = None
    seller: str | None = None

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"


class WaitingRoom(Exception):
    """The store put us in a virtual waiting room (queue). Usually means a drop is live."""


class Blocked(Exception):
    """The site refused us (bot protection, rate limit or robots.txt)."""
