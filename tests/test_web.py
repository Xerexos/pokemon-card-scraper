import re

import yaml

from pokemon_card_scraper.monitor.config import Config, Watch, load
from pokemon_card_scraper.monitor.models import Listing
from pokemon_card_scraper.monitor.runner import Bot
from pokemon_card_scraper.monitor.web import create_app


class Collect:
    def __init__(self):
        self.sent = []

    def send(self, item, reason, watch):
        self.sent.append((item.title, reason, watch))


def make(tmp_path):
    conf = Config(watches=[Watch(name="ETB", query="etb")], product_pages=[], shopify_stores=[],
                  state_file=str(tmp_path / "state" / "state.db"), watches_file=str(tmp_path / "watches.yaml"))
    bot = Bot(conf, notifier=Collect())
    app = create_app(bot, "correct horse")
    app.config["TESTING"] = True
    return bot, app.test_client()


def login(client):
    client.post("/login", data={"password": "correct horse"})
    page = client.get("/").get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def test_requires_login(tmp_path):
    _, client = make(tmp_path)
    assert client.get("/").status_code == 302
    client.post("/login", data={"password": "nope"})
    assert client.get("/").status_code == 302
    assert client.get("/manifest.webmanifest").status_code == 200


def test_rejects_post_without_csrf(tmp_path):
    _, client = make(tmp_path)
    login(client)
    assert client.post("/check").status_code == 400


def test_add_edit_delete_search_and_reload(tmp_path):
    bot, client = make(tmp_path)
    csrf = login(client)
    r = client.post("/search/new", data={"csrf": csrf, "name": "Surging Sparks BB", "query": "surging sparks booster box",
                                         "require": "surging sparks, booster box", "exclude": "empty, case",
                                         "max_price": "$180", "sources": ["ebay", "shopify"], "enabled": "on"})
    assert r.status_code == 302
    w = bot.config.watches[1]
    assert w.require == ["surging sparks", "booster box"] and w.max_price == 180 and w.sources == ["ebay", "shopify"]
    saved = yaml.safe_load((tmp_path / "watches.yaml").read_text())
    assert saved["watches"][1]["name"] == "Surging Sparks BB"

    client.post("/search/0", data={"csrf": csrf, "name": "ETB", "query": "etb", "sources": ["ebay"]})
    assert bot.config.watches[0].enabled is False  # unchecked box turns it off

    client.post("/search/0/delete", data={"csrf": csrf})
    assert [w.name for w in bot.config.watches] == ["Surging Sparks BB"]

    (tmp_path / "config.yaml").write_text("watches: []\n", encoding="utf-8")
    import os
    os.environ["WATCHES_FILE"] = str(tmp_path / "watches.yaml")
    try:
        reloaded = load(tmp_path / "config.yaml")
    finally:
        del os.environ["WATCHES_FILE"]
    assert [w.name for w in reloaded.watches] == ["Surging Sparks BB"]


def test_pages_stores_settings_and_alerts(tmp_path):
    bot, client = make(tmp_path)
    csrf = login(client)
    client.post("/pages", data={"csrf": csrf, "url": "https://www.walmart.com/ip/1", "name": "Walmart bundle", "max_price": "30"})
    client.post("/stores", data={"csrf": csrf, "url": "https://shop.test/"})
    client.post("/settings", data={"csrf": csrf, "interval": "1", "paused": "on"})
    assert bot.config.product_pages[0].max_price == 30
    assert bot.config.shopify_stores == ["https://shop.test"] and len(bot.sources["shopify"]) == 1
    assert bot.config.interval_minutes == 2.0 and bot.config.paused

    client.post("/test-alert", data={"csrf": csrf})
    assert bot.notifier.sent[0][0] == "Test alert from Card Bot"

    bot._alert(Listing(source="ebay", id="9", title="Prismatic ETB", url="https://e/9", price=60.0, in_stock=True), "new", "ETB")
    page = client.get("/").get_data(as_text=True)
    assert "Prismatic ETB" in page and "Paused" in page and "Walmart bundle" in page


def test_output_is_escaped(tmp_path):
    bot, client = make(tmp_path)
    csrf = login(client)
    client.post("/search/new", data={"csrf": csrf, "name": "<script>x</script>", "query": "q", "sources": ["ebay"]})
    page = client.get("/").get_data(as_text=True)
    assert "<script>x</script>" not in page and "&lt;script&gt;" in page


def test_quick_check_list(tmp_path):
    from pokemon_card_scraper.monitor.config import ProductPage

    bot, client = make(tmp_path)
    bot.config.watches = [Watch(name="PE ETB", query="prismatic evolutions etb", max_price=60),
                          Watch(name="All FB posts", query="*", sources=["facebook_email"]),
                          Watch(name="FB only", query="etb", sources=["facebook_email"])]
    bot.config.product_pages = [ProductPage(url="https://www.target.com/p/x/-/A-1", name="Target ETB"),
                                ProductPage(url="https://www.costco.com/y.html", name="Off", enabled=False)]
    bot.page_status["https://www.target.com/p/x/-/A-1"] = "out of stock"
    login(client)
    page = client.get("/").get_data(as_text=True)
    assert "Quick check" in page
    assert 'href="https://www.target.com/p/x/-/A-1"' in page and "bot: out of stock" in page
    assert "Off" not in page.split("<h2>Searches</h2>")[0]  # disabled pages left out
    assert "https://www.target.com/s?searchTerm=prismatic+evolutions+etb" in page
    assert "https://www.costco.com/CatalogSearch?keyword=prismatic+evolutions+etb" in page
    assert "https://www.google.com/search?q=site%3Apokemoncenter.com+prismatic+evolutions+etb" in page
    assert "https://www.google.com/search?q=site%3Agamestop.com+prismatic+evolutions+etb" in page
    assert "All FB posts" not in page.split("<h2>Searches</h2>")[0]  # Facebook-only searches skipped
    assert "FB only" not in page.split("<h2>Searches</h2>")[0]


def test_no_quick_check_when_nothing_to_check(tmp_path):
    bot, client = make(tmp_path)
    bot.config.watches = []
    login(client)
    assert "Quick check" not in client.get("/").get_data(as_text=True)


def test_urgent_test_alert_button(tmp_path):
    bot, client = make(tmp_path)
    csrf = login(client)
    client.post("/test-alert", data={"csrf": csrf, "urgent": "1"})
    assert bot.notifier.sent[-1][1] == "restock"
