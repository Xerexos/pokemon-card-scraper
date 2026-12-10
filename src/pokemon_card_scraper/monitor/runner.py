"""One check of every watch and product page, and the loop that repeats it."""

from __future__ import annotations

import imaplib
import logging
import random
import threading
import time
import unicodedata
from urllib.parse import urlsplit

import requests

from .config import Config, Watch
from .http import PoliteSession
from .models import Blocked, Listing, WaitingRoom
from .notify import Notifier
from .sources import BestBuySource, EbaySource, FacebookEmailSource, ProductPageSource, ShopifySource
from .state import State

log = logging.getLogger(__name__)
BLOCK_BACKOFF = 30 * 60  # first pause after a source blocks us; triples each time, up to a day
MAX_BACKOFF = 24 * 3600
# Stores with heavy bot protection: checked slowly, paused longer when they push back.
SLOW_STORES = {"target.com": 45, "costco.com": 45, "pokemoncenter.com": 45, "gamestop.com": 45,
               "walmart.com": 30}
WAITING_ROOM_REPEAT = 60 * 60  # tell you about a waiting room at most once an hour per store
SLOW_STORE_MIN = 30  # minutes; never check these more often
DEFAULT_STORE_SENDERS = ["target.com", "costco.com", "walmart.com", "bestbuy.com", "pokemoncenter.com", "gamestop.com"]


DRAWING_WORDS = ("drawing", "raffle", "lottery", "selected to purchase", "chance to buy", "chance to purchase")
WON_WORDS = ("you've been selected", "you have been selected", "you were selected", "you’ve been selected",
             "you won", "you're a winner", "you’re a winner", "congratulations")
LOST_WORDS = ("not selected", "weren't selected", "were not selected", "weren’t selected", "better luck",
              "drawing has ended", "drawing is closed", "drawing has closed")
OPEN_WORDS = ("enter", "entry", "entries", "now open", "is open", "sign up", "register", "opens", "starts")


def drawing_kind(listing: Listing) -> str | None:
    """Is this store email about a drawing? "drawing won", "drawing open" or None."""
    text = normalize(listing.title)  # also turns curly apostrophes into plain text
    if not any(w in text for w in DRAWING_WORDS):
        return None
    if any(normalize(w) in text for w in LOST_WORDS):
        return None
    if any(normalize(w) in text for w in WON_WORDS):
        return "drawing won"
    if any(w in text for w in OPEN_WORDS):
        return "drawing open"
    return None


RESTOCK_WORDS = ("back in stock", "it's back", "its back", "is back", "are back", "now available", "available now",
                 "restock", "in stock now", "now in stock", "available to order", "available for purchase",
                 "ready to order", "you asked us to let you know")
NOT_RESTOCK = ("out of stock", "sold out", "no longer available", "unavailable")


def is_restock_email(listing: Listing) -> bool:
    text = normalize(listing.title)
    return (any(w in text for w in RESTOCK_WORDS) and not any(w in text for w in NOT_RESTOCK)
            and drawing_kind(listing) is None)


def friendly_error(exc: Exception) -> str:
    """A short reason for the phone app; the full error stays in the logs."""
    if isinstance(exc, requests.Timeout):
        return "timed out"
    if isinstance(exc, requests.ConnectionError):
        return "couldn't connect (check the server's internet or VPN)"
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        return f"the site answered HTTP {exc.response.status_code}"
    if isinstance(exc, imaplib.IMAP4.error):
        return f"email login or search failed: {str(exc)[:80]}"
    return str(exc)[:120]


def _store_link(name: str) -> str | None:
    """Link for an alert: "pokemoncenter.com" → its homepage, "shopify:shop.com" → https://shop.com."""
    if name.startswith("shopify:"):
        return "https://" + name.split(":", 1)[1]
    return f"https://www.{name}" if "." in name and ":" not in name else None


def store_of(url: str) -> str:
    host = urlsplit(url).netloc.lower().removeprefix("www.")
    return ".".join(host.split(".")[-2:])


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(text.lower().split())


def _has(title: str, term: str) -> bool:
    """term can list alternatives: "elite trainer box|etb" matches either."""
    return any(normalize(alt) in title for alt in term.split("|") if alt.strip())


def matches(listing: Listing, watch: Watch) -> bool:
    title = normalize(listing.title)
    if watch.require:
        required = watch.require
    elif watch.query.strip() == "*":
        required = []  # match everything
    else:
        required = watch.query.split()
    if not all(_has(title, word) for word in required):
        return False
    if any(_has(title, word) for word in watch.exclude):
        return False
    if watch.max_price is not None and listing.price is not None and listing.price > watch.max_price:
        return False
    return True


class Bot:
    def __init__(self, config: Config, state: State | None = None, notifier: Notifier | None = None,
                 http: PoliteSession | None = None) -> None:
        self.config = config
        self.http = http or PoliteSession(min_gap=config.request_gap_seconds, max_gap=config.request_gap_max_seconds,
                                          check_robots=config.respect_robots_txt)
        self.state = state or State(config.state_file)
        alerts = config.alerts or {}
        self.notifier = notifier or Notifier(alerts.get("discord_webhook"), alerts.get("ntfy_topic"),
                                             alerts.get("ntfy_server") or "https://ntfy.sh",
                                             urgent_restocks=alerts.get("urgent_restocks", True) is not False,
                                             discord_urgent_mention=alerts.get("discord_urgent_mention"))
        self.sources: dict[str, list] = {"ebay": [], "bestbuy": [], "shopify": [], "facebook_email": [], "store_email": []}
        if config.ebay.get("client_id") and config.ebay.get("client_secret"):
            self.sources["ebay"].append(EbaySource(self.http, config.ebay["client_id"], config.ebay["client_secret"]))
        else:
            log.info("eBay is off: set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET to turn it on")
        if config.bestbuy.get("api_key"):
            self.sources["bestbuy"].append(BestBuySource(self.http, config.bestbuy["api_key"]))
        else:
            log.info("Best Buy is off: set BESTBUY_API_KEY to turn it on")
        self._set_stores(config.shopify_stores)
        fb = config.facebook_email or {}
        if fb.get("username") and fb.get("password"):
            self.sources["facebook_email"].append(FacebookEmailSource(
                fb.get("imap_host") or "imap.gmail.com", fb["username"], fb["password"],
                folder=fb.get("folder") or "INBOX",
                from_contains=fb.get("from_contains") or "facebookmail.com",
                lookback_days=int(fb.get("lookback_days") or 2),
                group_names=fb.get("group_names") or [],
            ))
            store = config.store_email or {}
            if store.get("enabled", True):
                self.sources["store_email"].append(FacebookEmailSource(
                    fb.get("imap_host") or "imap.gmail.com", fb["username"], fb["password"],
                    folder=fb.get("folder") or "INBOX", name="store_email",
                    from_contains=store.get("senders") or DEFAULT_STORE_SENDERS,
                    lookback_days=int(fb.get("lookback_days") or 2),
                ))
        else:
            log.info("Email reader is off: set EMAIL_USERNAME and EMAIL_APP_PASSWORD to turn it on")
        self.pages = ProductPageSource(self.http)
        self._blocked_until: dict[str, float] = {}
        self._block_count: dict[str, int] = {}
        self._waiting_room_seen: dict[str, float] = {}
        self._next_page_check: dict[str, float] = {}
        self.page_status: dict[str, str] = {}  # url → last result, shown in the phone app
        self.problems: dict[str, str] = {}  # source → last error, shown in the phone app
        self.last_run: float | None = None
        self.last_alerts = 0
        self.running = False
        self._wake = threading.Event()
        self._force = False
        self.edit_lock = threading.Lock()

    def _set_stores(self, urls: list[str]) -> None:
        old = {s.base: s for s in self.sources.get("shopify", [])}
        self.sources["shopify"] = [old.get(u.rstrip("/")) or ShopifySource(self.http, u) for u in urls]

    @property
    def enabled_sources(self) -> dict[str, bool]:
        return {kind: bool(found) for kind, found in self.sources.items()}

    def save(self) -> None:
        """Write the watch lists after the phone app changed them, and pick up store changes."""
        from .config import save_watches

        save_watches(self.config)
        self._set_stores(self.config.shopify_stores)

    def check_now(self) -> None:
        self._force = True
        self._wake.set()

    def _alert(self, listing: Listing, reason: str, watch: str) -> None:
        self.notifier.send(listing, reason, watch)
        self.state.add_alert(listing, reason, watch)

    def _fetch(self, name: str, call):
        if time.time() < self._blocked_until.get(name, 0):
            return None
        try:
            result = call()
            self.problems.pop(name, None)
            self._block_count.pop(name, None)
            return result
        except WaitingRoom as exc:
            now = time.time()
            self.problems[name] = "waiting room is up (a drop may be live)"
            if now - self._waiting_room_seen.get(name, 0) > WAITING_ROOM_REPEAT:
                self._waiting_room_seen[name] = now
                send_text = getattr(self.notifier, "send_text", None)
                if send_text:
                    send_text(f"🚨 {name} waiting room is up",
                              f"{exc}. A drop may be live: open the store now and join the queue.",
                              url=_store_link(name), tag="rotating_light", urgent=True)
            return None
        except Blocked as exc:
            count = self._block_count.get(name, 0) + 1
            self._block_count[name] = count
            base = 2 * BLOCK_BACKOFF if name in SLOW_STORES else BLOCK_BACKOFF
            pause = min(MAX_BACKOFF, base * 3 ** (count - 1))
            self._blocked_until[name] = time.time() + pause
            hours = f"{pause / 3600:g} h" if pause >= 3600 else f"{pause // 60:g} min"
            log.warning("%s blocked us (%s); pausing it for %s", name, exc, hours)
            self.problems[name] = f"blocked ({exc}); paused for {hours}"
            send_text = getattr(self.notifier, "send_text", None)
            if send_text:
                send_text(f"{name} is blocking the bot", f"{exc}. Paused {name} for {hours}. "
                          "If this keeps happening, turn on the store's own \"Notify me\" emails instead.",
                          tag="warning")
        except (requests.RequestException, OSError, imaplib.IMAP4.error, ValueError, KeyError) as exc:
            log.warning("%s failed: %s", name, exc)
            self.problems[name] = friendly_error(exc)
        return None

    def run_once(self) -> int:
        sent = 0
        self.running = True
        for source in self.sources["shopify"] + self.sources["facebook_email"] + self.sources["store_email"]:
            source.reset()
        self._emails_handled: set[str] = set()
        if (self.config.store_email or {}).get("drawing_alerts", True):
            sent += self._check_drawings()
        for watch in [w for w in self.config.watches if w.enabled]:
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
                        if listing.source == "store_email":
                            self._emails_handled.add(listing.id)
                        if reason and not first_run:
                            self._alert(listing, reason, watch.name)
                            sent += 1
                    if first_run:
                        self.state.mark_seeded(scope)
                        log.info("%s on %s: first check, saved %d listings without alerting",
                                 watch.name, source.name, sum(matches(item, watch) for item in found))
        if self.config.all_store_restocks:
            sent += self._check_all_restock_emails()
        for page in [p for p in self.config.product_pages if p.enabled]:
            now = time.time()
            if now < self._next_page_check.get(page.url, 0):
                continue
            store = store_of(page.url)
            if now < self._blocked_until.get(store, 0):
                continue
            # next check: the page's schedule, varied ±20% so pages don't all line up
            self._next_page_check[page.url] = now + self.page_every(page) * 60 * random.uniform(0.8, 1.2)
            listing = self._fetch(store, lambda: self.pages.check(page.url, page.name))
            if listing is None:
                if self.problems.get(store, "").startswith("waiting room"):
                    self.page_status[page.url] = "waiting room is up (a drop may be live)"
                elif store in self._block_count:
                    self.page_status[page.url] = "store is blocking the bot"
                elif store in self.problems:
                    self.page_status[page.url] = "couldn't reach the store (see the ⚠ note above)"
                else:
                    self.page_status[page.url] = "couldn't read stock (page may need JavaScript)"
                    log.warning("could not read stock on %s (the page may need JavaScript)", page.url)
                continue
            price = f" · ${listing.price:,.2f}" if listing.price is not None else ""
            self.page_status[page.url] = ("in stock" if listing.in_stock else "out of stock") + price
            if page.max_price is not None and listing.price is not None and listing.price > page.max_price:
                self.state.update(listing)
                continue
            reason = self.state.update(listing)
            if reason:
                self._alert(listing, "in stock" if reason == "new" else reason, page.name or listing.title)
                sent += 1
        self.running = False
        self.last_run = time.time()
        self.last_alerts = sent
        return sent

    def _check_drawings(self) -> int:
        """Alert on store drawing emails (open / you won), whatever your searches are."""
        sent = 0
        for source in self.sources["store_email"]:
            found = self._fetch(source.name, lambda: source.search("*"))
            for listing in found or []:
                kind = drawing_kind(listing)
                if not kind:
                    continue
                store = (listing.seller or "store").split(".")[0].title()
                marker = Listing(source="drawing", id=listing.id, title=listing.title, url=listing.url,
                                 price=listing.price, in_stock=True, seller=listing.seller)
                if self.state.update(marker) == "new":  # once per email
                    self._alert(marker, kind, f"{store} drawing")
                    sent += 1
        return sent

    def _check_all_restock_emails(self) -> int:
        """Every store "back in stock" email, even if no search matches it (Settings switch)."""
        sent = 0
        for source in self.sources["store_email"]:
            found = self._fetch(source.name, lambda: source.search("*"))
            if found is None:
                continue
            first_run = not self.state.is_seeded("all-store-restocks")
            for listing in found:
                if listing.id in self._emails_handled or not is_restock_email(listing):
                    continue
                store = (listing.seller or "store").split(".")[0].title()
                marker = Listing(source="restock_email", id=listing.id, title=listing.title, url=listing.url,
                                 price=listing.price, in_stock=True, seller=listing.seller)
                if self.state.update(marker) == "new" and not first_run:
                    self._alert(marker, "restock", f"{store} restock email")
                    sent += 1
            self.state.mark_seeded("all-store-restocks")
        return sent

    def page_every(self, page) -> float:
        """Minutes between checks of one product page."""
        slow = SLOW_STORES.get(store_of(page.url))
        every = page.every_minutes or slow or self.config.interval_minutes
        return max(every, SLOW_STORE_MIN) if slow else max(every, self.config.interval_minutes)

    def next_page_check(self, page) -> float | None:
        return self._next_page_check.get(page.url)

    def run_forever(self, stop: threading.Event | None = None) -> None:
        stop = stop or threading.Event()
        while not stop.is_set():
            started = time.time()
            if self.config.paused and not self._force:
                log.info("paused; not checking")
            else:
                try:
                    sent = self.run_once()
                    log.info("check done: %d alert(s); next in %g min", sent, self.config.interval_minutes)
                except Exception:  # noqa: BLE001 - keep the bot alive whatever one check does
                    self.running = False
                    log.exception("check failed")
            self._force = False
            self._wake.wait(max(1.0, self.config.interval_minutes * 60 - (time.time() - started)))
            self._wake.clear()
