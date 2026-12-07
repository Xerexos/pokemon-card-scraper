import csv
import json

from pokemon_card_scraper import Card, PokemonTCGClient
from pokemon_card_scraper.export import write

SAMPLE = {
    "id": "base1-4",
    "name": "Charizard",
    "supertype": "Pokémon",
    "subtypes": ["Stage 2"],
    "hp": "120",
    "types": ["Fire"],
    "rarity": "Rare Holo",
    "set": {"id": "base1", "name": "Base"},
    "number": "4",
    "artist": "Mitsuhiro Arita",
    "images": {"small": "s.png", "large": "l.png"},
    "tcgplayer": {"url": "https://example.test", "prices": {"holofoil": {"market": 350.5}}},
}


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.headers = {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, pages):
        self.pages = pages
        self.headers = {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        return FakeResponse(self.pages[params["page"] - 1])


def test_card_from_api_flattens_fields():
    card = Card.from_api(SAMPLE)
    assert card.set_name == "Base"
    assert card.types == "Fire"
    assert card.market_price == 350.5


def test_iter_cards_pages_and_limits():
    pages = [
        {"data": [SAMPLE, SAMPLE], "totalCount": 3},
        {"data": [SAMPLE], "totalCount": 3},
    ]
    session = FakeSession(pages)
    client = PokemonTCGClient(session=session, delay=0)
    assert len(list(client.iter_cards("name:charizard", page_size=2))) == 3
    assert session.calls[0]["q"] == "name:charizard"

    session = FakeSession(pages)
    client = PokemonTCGClient(session=session, delay=0)
    assert len(list(client.iter_cards(page_size=2, limit=1))) == 1
    assert len(session.calls) == 1


def test_write_csv_and_json(tmp_path):
    cards = [Card.from_api(SAMPLE)]
    assert write(cards, tmp_path / "out.csv") == 1
    rows = list(csv.DictReader((tmp_path / "out.csv").open(encoding="utf-8")))
    assert rows[0]["name"] == "Charizard"

    assert write(cards, tmp_path / "out.json") == 1
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))[0]["id"] == "base1-4"
