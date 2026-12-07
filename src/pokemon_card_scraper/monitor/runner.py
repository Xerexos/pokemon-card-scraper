"""One check of every watch and product page, and the loop that repeats it."""

from __future__ import annotations

import imaplib
import logging
import time
import unicodedata

import requests

from .config import Config, Watch
from .http import PoliteSession
from .models import Blocked, Listing
from .notify import Notifier
from .sources import BestBuySource, EbaySource, FacebookEmailSource, ProductPageSource, ShopifySource
from .state import State

log = logging.getLogger(__name__)
BLOCK_BACKOFF = 30 * 60  # skip a source for 30 minutes after it blocks us


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(text.lower().split())


def matches(listing: Listing, watch: Watch) -> bool:
    title = normalize(listing.title)
    if watch.require:
        required = watch.require
    elif watch.query.strip() == "*":
        required = []  # match everything
    else:
        required = watch.query.split()
    if not all(normalize(word) in title for word in required):
        return False
    if any(normalize(word) in title for word in watch.exclude):
        return False
    if watch.max_price is not None and listing.price is not None and listing.price > watch.max_price:
        return False
    return True


class Bot:
    def __init__(self, config: Config, state: State | None = None, notifier: Notifier | None = None,
                 http: PoliteSession | None = None) -> None:
        self.config = config
        self.http = http or PoliteSession(min_gap=config.request_gap_seconds, check_robots=config.respect_robots_txt)
        self.state = state or State(config.state_file)
        alerts = config.alerts or {}
        self.notifier = notifier or Notifier(alerts.get("discord_webhook"), alerts.get("ntfy_topic"),
                                             alerts.get("ntfy_server") or "https://ntfy.sh")
        self.sources: dict[str, list] = {"ebay": [], "bestbuy": [], "shopify": [], "facebook_email": []}
        if config.ebay.get("client_id") and config.ebay.get("client_secret"):
            self.sources["ebay"].append(EbaySource(self.http, config.ebay["client_id"], config.ebay["client_secret"]))
        else:
            log.info("eBay is off: set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET to turn it on")
        if config.bestbuy.get("api_key"):
            self.sources["bestbuy"].append(BestBuySource(self.http, config.bestbuy["api_key"]))
        else:
            log.info("Best Buy is off: set BESTBUY_API_KEY to turn it on")
        self.sources["shopify"] = [ShopifySource(self.http, url) for url in config.shopify_stores]
        fb = config.facebook_email or {}
        if fb.get("username") and fb.get("password"):
            self.sources["facebook_email"].append(FacebookEmailSource(
                fb.get("imap_host") or "imap.gmail.com", fb["username"], fb["password"],
                folder=fb.get("folder") or "INBOX",
                from_contains=fb.get("from_contains") or "facebookmail.com",
                lookback_days=int(fb.get("lookback_days") or 2),
                group_names=fb.get("group_names") or [],
            ))
        else:
            log.info("Facebook email reader is off: set EMAIL_USERNAME and EMAIL_APP_PASSWORD to turn it on")
        self.pages = ProductPageSource(self.http)
        self._blocked_until: dict[str, float] = {}

    def _fetch(self, name: str, call):
        if time.time() < self._blocked_until.get(name, 0):
            return None
        try:
            return call()
        except Blocked as exc:
            log.warning("%s blocked us (%s); pausing it for %d min", name, exc, BLOCK_BACKOFF // 60)
            self._blocked_until[name] = time.time() + BLOCK_BACKOFF
        except (requests.RequestException, OSError, imaplib.IMAP4.error, ValueError, KeyError) as exc:
            log.warning("%s failed: %s", name, exc)
        return None

    def run_once(self) -> int:
        sent = 0
        for source in self.sources["shopify"] + self.sources["facebook_email"]:
            source.reset()
        for watch in self.config.watches:
            for kind in watch.sources:
                for source in self.sources.get(kind, []):
                    kwargs = {"max_price": watch.max_price}
                    if source.name == "ebay" and self.config.ebay.get("category_ids"):
                        kwargs["category_ids"] = str(self.config.ebay["category_ids"])
                    found = self._fetch(source.name, lambda: source.search(watch.query, **kwargs))
                    if found is None:
                        continue
                    scope = f"{watch.name}|{source.name}"
                    first_run = not self.state.is_seeded(scope)
                    for listing in found:
                        if not matches(listing, watch):
                            continue
                        reason = self.state.update(listing)
                        if reason and not first_run:
                            self.notifier.send(listing, reason, watch.name)
                            sent += 1
                    if first_run:
                        self.state.mark_seeded(scope)
                        log.info("%s on %s: first check, saved %d listings without alerting",
                                 watch.name, source.name, sum(matches(item, watch) for item in found))
        for page in self.config.product_pages:
            listing = self._fetch(page.url, lambda: self.pages.check(page.url, page.name))
            if listing is None:
                if time.time() >= self._blocked_until.get(page.url, 0):
                    log.warning("could not read stock on %s (the page may need JavaScript)", page.url)
                continue
            if page.max_price is not None and listing.price is not None and listing.price > page.max_price:
                self.state.update(listing)
                continue
            reason = self.state.update(listing)
            if reason:
                self.notifier.send(listing, "in stock" if reason == "new" else reason, page.name or listing.title)
                sent += 1
        return sent

    def run_forever(self) -> None:
        while True:
            started = time.time()
            sent = self.run_once()
            log.info("check done: %d alert(s); next in %g min", sent, self.config.interval_minutes)
            time.sleep(max(0.0, self.config.interval_minutes * 60 - (time.time() - started)))
