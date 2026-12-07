"""Small client for the Pokémon TCG API (https://docs.pokemontcg.io)."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from typing import Any

import requests

from .models import Card

API_URL = "https://api.pokemontcg.io/v2"
RETRY_STATUSES = {429, 500, 502, 503, 504}


class PokemonTCGClient:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = API_URL,
        timeout: float = 30.0,
        max_retries: int = 4,
        delay: float = 0.2,
        session: requests.Session | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.delay = delay  # pause between pages, to be polite
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = "pokemon-card-scraper/0.1"
        api_key = api_key or os.environ.get("POKEMONTCG_API_KEY")
        if api_key:
            self.session.headers["X-Api-Key"] = api_key

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        for attempt in range(self.max_retries + 1):
            resp = self.session.get(url, params=params, timeout=self.timeout)
            if resp.status_code not in RETRY_STATUSES or attempt == self.max_retries:
                resp.raise_for_status()
                return resp.json()
            wait = float(resp.headers.get("Retry-After", 2**attempt))
            time.sleep(wait)
        raise RuntimeError("unreachable")

    def iter_cards(
        self,
        query: str | None = None,
        *,
        page_size: int = 250,
        limit: int | None = None,
        order_by: str | None = None,
    ) -> Iterator[Card]:
        """Yield cards matching a search query, e.g. ``name:charizard`` or ``set.id:base1``.

        Query syntax: https://docs.pokemontcg.io/api-reference/cards/search-cards
        """
        if limit is not None:
            page_size = max(1, min(page_size, limit))
        page = 1
        seen = 0
        while True:
            params: dict[str, Any] = {"page": page, "pageSize": page_size}
            if query:
                params["q"] = query
            if order_by:
                params["orderBy"] = order_by
            payload = self._get("cards", params)
            data = payload.get("data", [])
            for item in data:
                yield Card.from_api(item)
                seen += 1
                if limit is not None and seen >= limit:
                    return
            total = payload.get("totalCount", 0)
            if not data or page * page_size >= total:
                return
            page += 1
            time.sleep(self.delay)

    def get_card(self, card_id: str) -> Card:
        return Card.from_api(self._get(f"cards/{card_id}")["data"])

    def list_sets(self) -> list[dict[str, Any]]:
        return self._get("sets", {"pageSize": 250, "orderBy": "releaseDate"})["data"]
