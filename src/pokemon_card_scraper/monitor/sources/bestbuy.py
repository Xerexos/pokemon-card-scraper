"""Best Buy, through the official Products API (https://bestbuyapis.github.io/api-documentation)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..http import PoliteSession
from ..models import Listing

API = "https://api.bestbuy.com/v1/products"
FIELDS = "sku,name,salePrice,url,onlineAvailability,image"


class BestBuySource:
    name = "bestbuy"

    def __init__(self, http: PoliteSession, api_key: str) -> None:
        self.http = http
        self.api_key = api_key

    def search(self, query: str, **_: Any) -> list[Listing]:
        terms = "&".join(f"search={quote(w)}" for w in query.split())
        url = f"{API}(({terms}))"
        resp = self.http.get(url, polite=False, params={
            "apiKey": self.api_key, "format": "json", "show": FIELDS, "pageSize": 50,
        })
        return parse_search(resp.json())


def parse_search(body: dict[str, Any]) -> list[Listing]:
    return [
        Listing(
            source="bestbuy",
            id=str(p["sku"]),
            title=p.get("name", ""),
            url=p.get("url", ""),
            price=p.get("salePrice"),
            in_stock=bool(p.get("onlineAvailability")),
            image=p.get("image"),
        )
        for p in body.get("products", [])
    ]
