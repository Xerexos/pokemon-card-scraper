# Pokémon Card Scraper

A starter template for collecting Pokémon TCG card data. It pulls cards from the free [Pokémon TCG API](https://pokemontcg.io) and saves them as JSON or CSV: name, set, rarity, HP, types, artist, image links and TCGplayer market price.

Click **Use this template** on GitHub to start your own copy.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

An API key is optional, but without one you get fewer requests per day. Get a free key at [dev.pokemontcg.io](https://dev.pokemontcg.io) and set it:

```bash
export POKEMONTCG_API_KEY=your-key   # see .env.example
```

## Usage

```bash
# Every Charizard card, as JSON
pokemon-card-scraper cards -q "name:charizard" -o output/charizard.json

# The whole Base Set, as CSV, in card-number order
pokemon-card-scraper cards -q "set.id:base1" --order-by number -o output/base1.csv

# First 50 cards rarer than common
pokemon-card-scraper cards -q '-rarity:Common' -n 50 -o output/sample.csv

# List set ids
pokemon-card-scraper sets
```

The query syntax is documented at [docs.pokemontcg.io](https://docs.pokemontcg.io/api-reference/cards/search-cards).

From Python:

```python
from pokemon_card_scraper import PokemonTCGClient

client = PokemonTCGClient()
for card in client.iter_cards("name:pikachu rarity:Promo", limit=10):
    print(card.name, card.set_name, card.market_price)
```

## Layout

| File | What it does |
| --- | --- |
| `src/pokemon_card_scraper/client.py` | API client: paging, retries on 429/5xx, optional API key |
| `src/pokemon_card_scraper/models.py` | `Card`, the flat record saved to disk. Add fields here. |
| `src/pokemon_card_scraper/export.py` | JSON and CSV writers |
| `src/pokemon_card_scraper/cli.py` | Command line interface |
| `tests/` | Offline tests, run with `pytest` |

## Ideas for extending

- Add a new data source (for example a price site) as another client that also yields `Card`. If you scrape a website, read its terms of service and `robots.txt` first, and keep the request delay.
- Save to SQLite to track prices over time.
- Download card images with the `image_large` URLs.
