import json

from pokemon_card_scraper.monitor import config as cfg
from pokemon_card_scraper.monitor.config import Config, ProductPage, Watch
from pokemon_card_scraper.monitor.models import Blocked, Listing
from pokemon_card_scraper.monitor.runner import Bot, matches
from pokemon_card_scraper.monitor.sources import bestbuy, ebay, shopify
from pokemon_card_scraper.monitor.sources.product_page import parse_page
from pokemon_card_scraper.monitor.state import State

WATCH = Watch(name="ETB", query="prismatic evolutions elite trainer box",
              require=["prismatic", "elite trainer box"], exclude=["empty"], max_price=90)


def listing(**kw):
    base = dict(source="ebay", id="1", title="Pokémon Prismatic Evolutions Elite Trainer Box Sealed",
                url="https://x/1", price=70.0, in_stock=True)
    return Listing(**{**base, **kw})


def test_matches_filters():
    assert matches(listing(), WATCH)
    assert not matches(listing(title="Prismatic Evolutions Elite Trainer Box EMPTY"), WATCH)
    assert not matches(listing(price=120.0), WATCH)
    assert not matches(listing(title="Surging Sparks Elite Trainer Box"), WATCH)


def test_state_reasons(tmp_path):
    st = State(tmp_path / "s.db")
    assert st.update(listing()) == "new"
    assert st.update(listing()) is None
    assert st.update(listing(in_stock=False)) is None
    assert st.update(listing()) == "restock"
    assert st.update(listing(price=60.0)) == "price drop"


def test_ebay_parse():
    body = {"itemSummaries": [{"itemId": "v1|123|0", "title": "ETB", "itemWebUrl": "https://ebay/1",
                               "price": {"value": "64.99", "currency": "USD"},
                               "image": {"imageUrl": "i.jpg"}, "seller": {"username": "bob"}}]}
    [item] = ebay.parse_search(body)
    assert item.price == 64.99 and item.seller == "bob" and item.in_stock


def test_bestbuy_parse():
    body = {"products": [{"sku": 6606082, "name": "ETB", "salePrice": 49.99, "url": "u", "onlineAvailability": False}]}
    [item] = bestbuy.parse_search(body)
    assert item.id == "6606082" and not item.in_stock


def test_shopify_parse():
    body = {"products": [{"id": 9, "title": "Prismatic Evolutions Elite Trainer Box", "handle": "pe-etb",
                          "vendor": "Pokemon", "images": [{"src": "a.png"}],
                          "variants": [{"price": "59.99", "available": False}, {"price": "64.99", "available": True}]}]}
    [item] = shopify.parse_products(body, "https://shop.test", "shopify:shop.test")
    assert item.in_stock and item.price == 64.99 and item.url == "https://shop.test/products/pe-etb"


def test_product_page_jsonld():
    data = {"@context": "https://schema.org", "@graph": [
        {"@type": "BreadcrumbList"},
        {"@type": "Product", "name": "Prismatic Evolutions ETB", "image": ["a.jpg"],
         "offers": {"@type": "Offer", "price": "49.99", "availability": "https://schema.org/InStock"}}]}
    page = f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'
    item = parse_page(page, "https://www.walmart.com/ip/123")
    assert item.in_stock and item.price == 49.99 and item.source == "page:walmart.com"

    data["@graph"][1]["offers"]["availability"] = "http://schema.org/OutOfStock"
    page = f'<script type="application/ld+json">{json.dumps(data)}</script>'
    assert not parse_page(page, "https://www.walmart.com/ip/123").in_stock


def test_product_page_meta_fallback_and_unknown():
    page = ('<meta property="og:title" content="Booster Bundle">'
            '<meta property="product:availability" content="in stock">'
            '<meta property="product:price:amount" content="26.94">')
    item = parse_page(page, "https://shop.test/p/1")
    assert item.in_stock and item.price == 26.94 and item.title == "Booster Bundle"
    assert parse_page("<html>loading...</html>", "https://shop.test/p/2") is None


class FakeSource:
    name = "ebay"

    def __init__(self, results):
        self.results = results

    def search(self, query, **_):
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class Collect:
    def __init__(self):
        self.sent = []

    def send(self, item, reason, watch):
        self.sent.append((item.id, reason))


def test_bot_seeds_then_alerts_and_survives_blocks(tmp_path):
    conf = Config(watches=[WATCH], product_pages=[], shopify_stores=[], state_file=str(tmp_path / "s.db"))
    out = Collect()
    bot = Bot(conf, notifier=out)
    bot.sources["ebay"] = [FakeSource([
        [listing(id="1")],                       # first check: saved silently
        [listing(id="1"), listing(id="2")],      # new listing 2 → alert
        Blocked("HTTP 403"),                     # blocked: logged, no crash
    ])]
    assert bot.run_once() == 0
    assert bot.run_once() == 1 and out.sent == [("2", "new")]
    assert bot.run_once() == 0
    assert bot.run_once() == 0  # still paused, source not called again


def test_bot_product_page(tmp_path):
    conf = Config(watches=[], product_pages=[ProductPage(url="https://t/p/1", name="Target ETB")],
                  shopify_stores=[], state_file=str(tmp_path / "s.db"))
    out = Collect()
    bot = Bot(conf, notifier=out)
    stock = iter([False, True])
    bot.pages.check = lambda url, name: listing(source="page:t", id=url, in_stock=next(stock))
    bot.run_once()
    bot.run_once()  # not due yet: the page has its own schedule
    bot._next_page_check.clear()
    bot.run_once()
    assert out.sent == [("https://t/p/1", "restock")]


def test_config_load(tmp_path, monkeypatch):
    monkeypatch.setenv("BESTBUY_API_KEY", "abc")
    (tmp_path / "c.yaml").write_text(
        "bestbuy:\n  api_key: ${BESTBUY_API_KEY}\nebay:\n  client_id: ${MISSING_VAR}\n"
        "watches:\n  - name: a\n    query: b\n", encoding="utf-8")
    conf = cfg.load(tmp_path / "c.yaml")
    assert conf.bestbuy["api_key"] == "abc" and conf.ebay["client_id"] is None
    assert conf.watches[0].sources == ["ebay", "bestbuy", "shopify", "facebook_email", "store_email"]


def test_state_file_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_FILE", "/data/state/state.db")
    (tmp_path / "c.yaml").write_text("state_file: other.db\n", encoding="utf-8")
    assert cfg.load(tmp_path / "c.yaml").state_file == "/data/state/state.db"


def test_slow_store_schedule_and_backoff(tmp_path, monkeypatch):
    from pokemon_card_scraper.monitor import runner

    pages = [ProductPage(url="https://www.target.com/p/a/-/A-1"),
             ProductPage(url="https://www.target.com/p/b/-/A-2", every_minutes=5),
             ProductPage(url="https://www.costco.com/x.product.1.html", every_minutes=60),
             ProductPage(url="https://shop.test/p/1")]
    conf = Config(watches=[], product_pages=pages, shopify_stores=[], state_file=str(tmp_path / "s.db"))
    msgs = []

    class Note:
        def send(self, *a):
            pass

        def send_text(self, title, body, url=None, image=None, tag=""):
            msgs.append(title)

    bot = Bot(conf, notifier=Note())
    assert [bot.page_every(p) for p in pages] == [45, 30, 60, 10]
    assert bot.page_every(ProductPage(url="https://www.gamestop.com/toys-games/trading-cards/products/x/1.html")) == 45

    calls = []

    def blocked(url, name):
        calls.append(url)
        raise Blocked("HTTP 403")

    bot.pages.check = blocked
    bot.run_once()
    # first Target page blocked → the second Target page is skipped this round
    assert calls == ["https://www.target.com/p/a/-/A-1", "https://www.costco.com/x.product.1.html", "https://shop.test/p/1"]
    assert msgs[0] == "target.com is blocking the bot"
    first = bot._blocked_until["target.com"] - runner.time.time()
    assert 3500 < first <= 3600  # slow stores start at 1 hour

    bot._blocked_until.clear()
    bot._next_page_check.clear()
    bot.run_once()
    second = bot._blocked_until["target.com"] - runner.time.time()
    assert 3 * 3600 - 100 < second <= 3 * 3600  # then 3 hours
    assert "paused for 3 h" in bot.problems["target.com"]


def test_pokemon_center_slow_and_waiting_room(tmp_path):
    from pokemon_card_scraper.monitor.models import WaitingRoom

    page = ProductPage(url="https://www.pokemoncenter.com/product/191-85953/surging-sparks-pc-etb", name="PC ETB")
    conf = Config(watches=[], product_pages=[page], shopify_stores=[], state_file=str(tmp_path / "s.db"))
    msgs = []

    class Note:
        def send(self, *a):
            pass

        def send_text(self, title, body, url=None, image=None, tag="", urgent=False):
            msgs.append((title, urgent))

    bot = Bot(conf, notifier=Note())
    assert bot.page_every(page) == 45

    def queue(url, name):
        raise WaitingRoom("pokemoncenter.com has its waiting room up")

    bot.pages.check = queue
    bot.run_once()
    assert msgs == [("🚨 pokemoncenter.com waiting room is up", True)]
    assert bot.page_status[page.url] == "waiting room is up (a drop may be live)"
    assert "pokemoncenter.com" not in bot._blocked_until  # not treated as a block

    bot._next_page_check.clear()
    bot.run_once()
    assert len(msgs) == 1  # no repeat within the hour


def test_waiting_room_detected_from_redirect():
    import pytest
    from pokemon_card_scraper.monitor.http import PoliteSession
    from pokemon_card_scraper.monitor.models import WaitingRoom

    class Resp:
        url = "https://pokemon.queue-it.net/?c=pokemon&e=drop"
        status_code = 200
        headers = {"Content-Type": "text/html"}
        text = "<html>You are now in line</html>"

    http = PoliteSession(min_gap=0, check_robots=False)
    http.session.get = lambda url, **kw: Resp()
    with pytest.raises(WaitingRoom):
        http.get("https://www.pokemoncenter.com/product/1")


def test_config_values_with_yaml_characters(tmp_path, monkeypatch):
    monkeypatch.setenv("EMAIL_APP_PASSWORD", 'ab: "c" #d')
    (tmp_path / "c.yaml").write_text("facebook_email:\n  password: ${EMAIL_APP_PASSWORD}\n", encoding="utf-8")
    assert cfg.load(tmp_path / "c.yaml").facebook_email["password"] == 'ab: "c" #d'
