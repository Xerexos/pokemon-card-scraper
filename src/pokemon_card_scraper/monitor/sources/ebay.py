"""eBay, through the official Browse API (https://developer.ebay.com/api-docs/buy/browse)."""

from __future__ import annotations

import time
from typing import Any

from ..http import PoliteSession
from ..models import Listing

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
SCOPE = "https://api.ebay.com/oauth/api_scope"


class EbaySource:
    name = "ebay"

    def __init__(self, http: PoliteSession, client_id: str, client_secret: str,
                 marketplace: str = "EBAY_US", buy_it_now_only: bool = True) -> None:
        self.http = http
        self.client_id = client_id
        self.client_secret = client_secret
        self.marketplace = marketplace
        self.buy_it_now_only = buy_it_now_only
        self._token: str | None = None
        self._token_expires = 0.0

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_expires - 60:
            return self._token
        resp = self.http.post(
            TOKEN_URL,
            auth=(self.client_id, self.client_secret),
            data={"grant_type": "client_credentials", "scope": SCOPE},
        )
        body = resp.json()
        self._token = body["access_token"]
        self._token_expires = time.time() + int(body.get("expires_in", 7200))
        return self._token

    def search(self, query: str, max_price: float | None = None, category_ids: str | None = None) -> list[Listing]:
        filters = []
        if self.buy_it_now_only:
            filters.append("buyingOptions:{FIXED_PRICE}")
        if max_price is not None:
            filters += [f"price:[..{max_price}]", "priceCurrency:USD"]
        params: dict[str, Any] = {"q": query, "limit": 50, "sort": "newlyListed"}
        if filters:
            params["filter"] = ",".join(filters)
        if category_ids:
            params["category_ids"] = category_ids
        resp = self.http.get(
            SEARCH_URL,
            polite=False,
            params=params,
            headers={"Authorization": f"Bearer {self._get_token()}", "X-EBAY-C-MARKETPLACE-ID": self.marketplace},
        )
        return parse_search(resp.json())


def parse_search(body: dict[str, Any]) -> list[Listing]:
    out = []
    for item in body.get("itemSummaries", []):
        price = item.get("price") or {}
        out.append(Listing(
            source="ebay",
            id=item["itemId"],
            title=item.get("title", ""),
            url=item.get("itemWebUrl", ""),
            price=float(price["value"]) if "value" in price else None,
            currency=price.get("currency", "USD"),
            in_stock=True,  # search only returns live listings
            image=(item.get("image") or {}).get("imageUrl"),
            seller=(item.get("seller") or {}).get("username"),
        ))
    return out
