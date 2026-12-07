"""Send alerts to the console, a Discord channel (webhook) and/or a phone (ntfy.sh)."""

from __future__ import annotations

import logging

import requests

from .models import Listing

log = logging.getLogger(__name__)
LABELS = {"new": "New listing", "in stock": "In stock", "restock": "Back in stock", "price drop": "Price drop"}


def describe(listing: Listing, reason: str, watch: str) -> tuple[str, str]:
    price = f"${listing.price:,.2f}" if listing.price is not None else "price unknown"
    title = f"{LABELS.get(reason, reason)}: {watch}"
    if listing.source == "facebook_email":
        where = f"Facebook group {listing.seller}" if listing.seller else "Facebook group"
        body = f"{listing.title}\n{price} · {where}"
    else:
        body = f"{listing.title}\n{price} · {listing.source}" + (f" · seller {listing.seller}" if listing.seller else "")
    return title, body


class Notifier:
    def __init__(self, discord_webhook: str | None = None, ntfy_topic: str | None = None,
                 ntfy_server: str = "https://ntfy.sh") -> None:
        self.discord_webhook = discord_webhook or None
        self.ntfy_url = f"{ntfy_server.rstrip('/')}/{ntfy_topic}" if ntfy_topic else None

    def send(self, listing: Listing, reason: str, watch: str) -> None:
        title, body = describe(listing, reason, watch)
        print(f"\n🔔 {title}\n{body}\n{listing.url}", flush=True)
        if self.discord_webhook:
            embed = {"title": title[:256], "description": body[:4000], "url": listing.url, "color": 0xFFCB05}
            if listing.image:
                embed["thumbnail"] = {"url": listing.image}
            self._post(self.discord_webhook, json={"embeds": [embed]})
        if self.ntfy_url:
            self._post(self.ntfy_url, data=body.encode("utf-8"),
                       headers={"Title": title.encode("utf-8"), "Click": listing.url, "Tags": "rotating_light"})

    @staticmethod
    def _post(url: str, **kwargs) -> None:
        try:
            requests.post(url, timeout=15, **kwargs).raise_for_status()
        except requests.RequestException as exc:
            log.warning("alert failed for %s: %s", url.split("?")[0], exc)
