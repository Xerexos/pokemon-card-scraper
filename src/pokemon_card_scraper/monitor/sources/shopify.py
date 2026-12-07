"""Any Shopify store (many card distributors and hobby shops), through its public /products.json feed."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from ..http import PoliteSession
from ..models import Listing


class ShopifySource:
    def __init__(self, http: PoliteSession, store_url: str, max_pages: int = 4) -> None:
        self.http = http
        self.base = store_url.rstrip("/")
        self.host = urlsplit(self.base).netloc
        self.name = f"shopify:{self.host}"
        self.max_pages = max_pages
        self._cache: list[Listing] | None = None

    def all_products(self) -> list[Listing]:
        """Fetch the store's catalogue once per check; every watch filters the same list."""
        if self._cache is None:
            out: list[Listing] = []
            for page in range(1, self.max_pages + 1):
                body = self.http.get(f"{self.base}/products.json", params={"limit": 250, "page": page}).json()
                products = body.get("products", [])
                out += parse_products(body, self.base, self.name)
                if len(products) < 250:
                    break
            self._cache = out
        return self._cache

    def reset(self) -> None:
        self._cache = None

    def search(self, query: str, **_: Any) -> list[Listing]:
        return self.all_products()  # the runner filters by the watch's words


def parse_products(body: dict[str, Any], base: str, source: str) -> list[Listing]:
    out = []
    for p in body.get("products", []):
        variants = p.get("variants") or []
        available = [v for v in variants if v.get("available")]
        priced = available or variants
        prices = [float(v["price"]) for v in priced if v.get("price") not in (None, "")]
        images = p.get("images") or []
        out.append(Listing(
            source=source,
            id=str(p["id"]),
            title=p.get("title", ""),
            url=f"{base}/products/{p.get('handle', '')}",
            price=min(prices) if prices else None,
            in_stock=bool(available),
            image=images[0].get("src") if images else None,
            seller=p.get("vendor"),
        ))
    return out
