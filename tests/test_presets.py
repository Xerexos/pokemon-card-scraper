import re

import yaml

from pokemon_card_scraper import desktop
from pokemon_card_scraper.monitor.config import Watch
from pokemon_card_scraper.monitor.models import Listing
from pokemon_card_scraper.monitor.presets import PRESETS, missing_from
from pokemon_card_scraper.monitor.runner import matches


def by_name(name):
    return next(w for w in PRESETS if w.name == name)


def item(title, price):
    return Listing(source="ebay", id=title, title=title, url="u", price=price, in_stock=True)


def test_preset_matching():
    etb = by_name("30th Celebration ETB")
    pc = by_name("30th Celebration Pokémon Center ETB")
    assert matches(item("Pokemon TCG 30th Celebration Elite Trainer Box Sealed", 52), etb)
    assert matches(item("Pokémon 30th Celebration ETB NEW", 49.99), etb)
    assert not matches(item("Pokémon 30th Celebration ETB NEW", 80), etb)  # over max
    assert not matches(item("30th Celebration Pokémon Center ETB", 60), etb)  # that's the other search
    assert matches(item("30th Celebration Pokémon Center Elite Trainer Box", 60), pc)
    assert not matches(item("30th Celebration ETB EMPTY box", 10), etb)
    assert not matches(item("Japanese 30th Celebration ETB", 40), etb)
    bb = by_name("Flowing Fists Booster Box")
    assert matches(item("Mega Evolution Flowing Fists Booster Display 36 packs", 165), bb)
    assert not matches(item("Flowing Fists Booster Bundle Box", 28), bb)
    upc = by_name("30th Celebration Ultra-Premium Collection")
    assert matches(item("Pokemon 30th Celebration Ultra-Premium Collection", 185), upc)


def test_missing_from_skips_existing():
    have = [Watch(name="30th celebration etb", query="x")]
    names = [w.name for w in missing_from(have)]
    assert "30th Celebration ETB" not in names and len(names) == len(PRESETS) - 1


def test_dashboard_button(tmp_path):
    from test_web import login, make

    bot, client = make(tmp_path)
    csrf = login(client)
    assert f"Add {len(PRESETS)} recommended searches" in client.get("/").get_data(as_text=True)
    client.post("/presets", data={"csrf": csrf})
    assert len(bot.config.watches) == 1 + len(PRESETS)
    page = client.get("/").get_data(as_text=True)
    assert "recommended search" not in page.split("<h2>Product pages")[0].split("<h2>Searches</h2>")[1]
    client.post("/presets", data={"csrf": csrf})
    assert len(bot.config.watches) == 1 + len(PRESETS)  # no duplicates
    saved = yaml.safe_load((tmp_path / "watches.yaml").read_text())
    assert any(w["name"] == "Flowing Fists ETB" and w["max_price"] == 55 for w in saved["watches"])


def test_wizard_checkbox(tmp_path):
    app = desktop.create_setup_app(tmp_path, lambda: None, 8080)
    app.config["TESTING"] = True
    client = app.test_client()
    page = client.get("/setup").get_data(as_text=True)
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    client.post("/setup", data={"csrf": csrf, "web_password": "longenough", "presets": "on",
                                "search_name": "Surging Sparks Booster Box", "search_price": "150"})
    names = [w["name"] for w in yaml.safe_load((tmp_path / "data" / "watches.yaml").read_text())["watches"]]
    assert names[0] == "Surging Sparks Booster Box" and len(names) == 1 + len(PRESETS)
    assert desktop.add_presets(tmp_path) == 0  # running again adds nothing
