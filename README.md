# Pokémon Card Scraper

A starter template for collecting Pokémon TCG card data. It pulls cards from the free [Pokémon TCG API](https://pokemontcg.io) and saves them as JSON or CSV: name, set, rarity, HP, types, artist, image links and TCGplayer market price.

It also includes a **watch bot**. The bot checks stores and marketplaces for the products you list and alerts you on Discord or your phone when something new is listed, comes back in stock or drops in price.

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

## Watch bot

### What it checks

| Where | How | What you need |
| --- | --- | --- |
| **eBay** | Official Browse API: newest Buy It Now listings under your max price | Free keys from [developer.ebay.com](https://developer.ebay.com) |
| **Best Buy** | Official Products API: online availability and price | Free key from [developer.bestbuy.com](https://developer.bestbuy.com) |
| **Distributors and card shops on Shopify** | Each store's public catalogue feed (`/products.json`) | The store's web address |
| **Facebook groups** | Facebook's own notification emails for new group posts, read from your inbox (read-only). Nothing logs into Facebook. | Email notifications turned on, plus an email app password |
| **Target, Walmart, Costco, Pokémon Center, GameStop and other stores** | Product pages you choose: the bot reads the stock and price data the page publishes for search engines | The product page's URL |

Alerts go to the console, a **Discord** channel (webhook) and/or your **phone** through the free [ntfy](https://ntfy.sh) app.

The bot alerts when:
- a new matching listing appears (search sources),
- a product comes back in stock,
- a price drops by 5% or more.

On the first check of each search, the bot saves what's already listed without alerting, so you don't get flooded.

### Set up

```bash
pip install -e .
cp config.example.yaml config.yaml   # your searches, product pages and stores
cp .env.example .env                 # your keys and alert settings
pokemon-card-scraper watch --once    # one check, to test
pokemon-card-scraper watch           # keep checking every interval_minutes
```

Before adding a product page, test it:

```bash
pokemon-card-scraper check-page "https://www.walmart.com/ip/..."
```

It prints the product, its stock and its price. If it says no product data was found or that it was blocked, the bot can't watch that page.

### Facebook groups (via email)

1. In each group, click the bell icon and choose **All posts**.
2. In Facebook, go to **Settings → Notifications → Groups** and turn on **Email**.
3. For Gmail, create an **App Password**: Google Account → Security → 2-Step Verification → App passwords. Put your address and that password in `.env` as `EMAIL_USERNAME` and `EMAIL_APP_PASSWORD`. Other providers: set `imap_host` in `config.yaml`.
4. Add a watch with `sources: [facebook_email]`, or use `query: "*"` to get every new post read out to you.

The bot opens your inbox **read-only**, so emails aren't marked as read, moved or deleted. A price like `$65` in the post is used for `max_price`, and posts with no price still come through. Tip: add `wtb`, `iso` and `looking for` to `exclude` to skip want-to-buy posts.

### Run it all the time with Docker

On any always-on computer or small server with Docker installed:

```bash
cp config.example.yaml config.yaml   # edit your watches
cp .env.example .env                 # fill in keys and alerts
docker compose up -d --build         # start in the background; restarts after reboots
docker compose logs -f               # watch what it's doing
```

The bot's memory (`state.db`) lives in the `bot-state` Docker volume, so restarts don't trigger repeat alerts. After you edit `config.yaml`, run `docker compose restart`. After pulling new code, run `docker compose up -d --build`.

### Limits, plainly

- **Facebook is read through email only.** The bot never logs into Facebook. It reads the post emails Facebook already sends you, so it only sees groups you're in and posts Facebook emails you about. Marketplace isn't covered: use its saved-search alerts in the Facebook app.
- **Big retailers protect their sites from bots.** Costco and Target especially may block plain requests, or only fill in stock with JavaScript. When a site blocks the bot, it logs the reason, pauses that site for 30 minutes and keeps checking everything else. It doesn't try to get around bot protection. Best Buy and eBay are reliable because they have official APIs. For the others, check the page with `check-page` first.
- **Be polite.** The bot identifies itself, follows `robots.txt`, and waits at least `request_gap_seconds` between requests to the same site. Keep `interval_minutes` at 5 or more: checking faster gets you blocked and doesn't help much.
- This bot only alerts you. It doesn't add items to a cart or buy anything.

## Layout

| File | What it does |
| --- | --- |
| `src/pokemon_card_scraper/client.py` | API client: paging, retries on 429/5xx, optional API key |
| `src/pokemon_card_scraper/models.py` | `Card`, the flat record saved to disk. Add fields here. |
| `src/pokemon_card_scraper/export.py` | JSON and CSV writers |
| `src/pokemon_card_scraper/cli.py` | Command line interface |
| `src/pokemon_card_scraper/monitor/sources/` | Watch bot sources: `ebay.py`, `bestbuy.py`, `shopify.py`, `product_page.py` |
| `src/pokemon_card_scraper/monitor/runner.py` | Filters listings, decides what to alert on, runs the loop |
| `src/pokemon_card_scraper/monitor/state.py` | SQLite memory of what has been seen (`state.db`) |
| `src/pokemon_card_scraper/monitor/notify.py` | Console, Discord and ntfy alerts |
| `config.example.yaml` | Example watch list |
| `tests/` | Offline tests, run with `pytest` |

## Ideas for extending

- Add a new store as a class in `monitor/sources/` with a `name` and a `search(query, **kwargs)` method that returns `Listing`s, then register it in `runner.py`. If it reads a website, check the site's terms of service first.
- Save to SQLite to track prices over time.
- Download card images with the `image_large` URLs.
