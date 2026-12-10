"""Send alerts to the console, a Discord channel (webhook) and/or a phone (ntfy.sh)."""

from __future__ import annotations

import logging

import requests

from .models import Listing

log = logging.getLogger(__name__)
URGENT_REASONS = {"restock", "in stock", "drawing open", "drawing won"}
STORE_SOURCES = ("bestbuy", "shopify:", "page:", "store_email")


def is_urgent(listing: Listing, reason: str) -> bool:
    """Restocks are urgent: they sell out in minutes. Everything else is a normal alert."""
    if reason in URGENT_REASONS:
        return True
    return reason == "new" and listing.source.startswith(STORE_SOURCES)


LABELS = {"drawing open": "Drawing open, enter now", "drawing won": "🎉 You were picked in a drawing",
          "new": "New listing", "in stock": "In stock", "restock": "Back in stock", "price drop": "Price drop"}


def describe(listing: Listing, reason: str, watch: str) -> tuple[str, str]:
    price = f"${listing.price:,.2f}" if listing.price is not None else "price unknown"
    title = f"{LABELS.get(reason, reason)}: {watch}"
    if listing.source == "facebook_email":
        where = f"Facebook group {listing.seller}" if listing.seller else "Facebook group"
        body = f"{listing.title}\n{price} · {where}"
    elif listing.source in ("store_email", "restock_email"):
        body = f"{listing.title}\n{price} · email from {listing.seller or 'store'}"
    else:
        body = f"{listing.title}\n{price} · {listing.source}" + (f" · seller {listing.seller}" if listing.seller else "")
    return title, body


class Notifier:
    def __init__(self, discord_webhook: str | None = None, ntfy_topic: str | None = None,
                 ntfy_server: str = "https://ntfy.sh", urgent_restocks: bool = True,
                 discord_urgent_mention: str | None = None) -> None:
        self.discord_webhook = discord_webhook or None
        self.urgent_restocks = urgent_restocks
        self.discord_urgent_mention = discord_urgent_mention or None
        self.ntfy_server = ntfy_server.rstrip("/")
        self.ntfy_topic = ntfy_topic or None

    def send(self, listing: Listing, reason: str, watch: str) -> None:
        title, body = describe(listing, reason, watch)
        urgent = self.urgent_restocks and is_urgent(listing, reason)
        self.send_text(("🚨 " if urgent else "") + title, body, listing.url, listing.image,
                       tag="rotating_light" if urgent else "bell", urgent=urgent)

    def send_text(self, title: str, body: str, url: str | None = None, image: str | None = None,
                  tag: str = "bell", urgent: bool = False) -> None:
        print(f"\n🔔 {title}\n{body}" + (f"\n{url}" if url else ""), flush=True)
        if self.discord_webhook:
            embed = {"title": title[:256], "description": body[:4000], "color": 0xE3350D if urgent else 0xFFCB05}
            if url:
                embed["url"] = url
            if image:
                embed["thumbnail"] = {"url": image}
            payload = {"embeds": [embed]}
            if urgent and self.discord_urgent_mention:
                payload["content"] = self.discord_urgent_mention
                payload["allowed_mentions"] = {"parse": ["everyone"]}  # needed for @here / @everyone to ping
            self._post(self.discord_webhook, json=payload)
        if self.ntfy_topic:
            # JSON publishing keeps accents and emoji intact. Priority 5 ("urgent"): long vibration
            # and pop-up on Android, time-sensitive on iPhone.
            message = {"topic": self.ntfy_topic, "title": title, "message": body,
                       "tags": [tag], "priority": 5 if urgent else 3}
            if url:
                message["click"] = url
            self._post(self.ntfy_server + "/", json=message)

    @staticmethod
    def _post(url: str, **kwargs) -> None:
        try:
            requests.post(url, timeout=15, **kwargs).raise_for_status()
        except requests.RequestException as exc:
            log.warning("alert failed for %s: %s", url.split("?")[0], exc)
