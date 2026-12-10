# Pokémon Card Scraper

A starter template for collecting Pokémon TCG card data. It pulls cards from the free [Pokémon TCG API](https://pokemontcg.io) and saves them as JSON or CSV: name, set, rarity, HP, types, artist, image links and TCGplayer market price.

It also includes a **watch bot**. The bot checks stores and marketplaces for the products you list and alerts you on Discord or your phone when something new is listed, comes back in stock or drops in price.

Click **Use this template** on GitHub to start your own copy.

## Windows: the easy way (no coding)

1. **Download `CardBot.exe`**: on GitHub open **Actions** → **desktop-apps** → the newest run with a green ✓ → under **Artifacts**, click **CardBot-windows**. Unzip it to get `CardBot.exe`. If a release exists, you can also download it from **Releases**.

   To make a release that anyone you share the repo with can download: **Releases → Draft a new release**, type a new tag such as `v0.3.0`, and click **Publish**. About ten minutes later, GitHub builds both apps and attaches `CardBot.exe` and `CardBot-mac.zip` to that release by itself.
2. **Double-click it.** Windows may show "Windows protected your PC", because the app isn't signed by a company. Click **More info → Run anyway**.
3. **Follow the setup page** that opens in your browser:
   - **Discord:** how to make a webhook for your alerts channel, with a test-message button.
   - **Email:** Gmail, Outlook, Yahoo or iCloud, with the steps to make an app password and a test button. This is used for Facebook group posts and store restock emails.
   - **Phone notifications:** optional, through the free ntfy app.
   - **Your first search and a dashboard password.** Tick **Start Card Bot when Windows starts** so it runs on its own.
4. Done. Your dashboard opens. If Windows asks whether to allow Card Bot on the network, choose **Allow** (private networks) so your phone can reach it.

**Updates:** when a newer release is published, the dashboard shows **Update available → Install**. One tap downloads it, checks it against GitHub's fingerprint, and restarts Card Bot; your settings and searches stay as they are. The app checks every 12 hours, or tap **Check now** under Settings. While this repository is private, the app needs a read-only GitHub token to see releases: in setup, open **Advanced: GitHub token for updates** and follow the steps there. Updates come only from published releases, so publish a new release (with a higher version number, like `v0.4.0`) whenever you want everyone to get the latest version.

Keep the black **Card Bot** window open; you can minimize it. Closing it, or **Quit Card Bot** at the bottom of the dashboard, stops Card Bot. To change Discord, email or keys later, open the dashboard → **Settings → Change Discord, email & keys**. Your settings are saved in `%APPDATA%\CardBot`.

## Mac: the easy way (no coding)

For Macs with Apple Silicon (M1 and newer). On an Intel Mac, use the Docker or coder setup instead.

1. **Download `CardBot-mac.zip`**: **Actions → desktop-apps →** newest green run **→ CardBot-mac** (or from **Releases**). Double-click to unzip; you get a **Card Bot** folder. Move it to **Applications**.
2. **Double-click `Card Bot.command`** in that folder. The first time, macOS blocks it because the app isn't signed by Apple. Open **System Settings → Privacy & Security**, scroll down to the message about "Card Bot.command", click **Open Anyway** and confirm.
3. A Terminal window opens, and the same **setup page** as on Windows opens in your browser (Discord, email, phone, first search, dashboard password). Tick **Start Card Bot when you log in to your Mac** to have it run in the background after each login.
4. If your Mac asks whether Card Bot may accept incoming connections, click **Allow** so your phone can reach the dashboard.

Keep the Terminal window open (you can minimize it); closing it stops Card Bot. When Card Bot runs in the background after login, stop it with **Quit Card Bot** at the bottom of the dashboard. Settings are saved in `~/Library/Application Support/CardBot`.

## Setup (for coders)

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
| **Store drawings** | Target's and Walmart's drawing emails: an urgent alert when a drawing opens, and when you're picked. You enter yourself (one entry per person). | Sign up for the store's drawing emails with the inbox the bot reads |
| **Store restock emails** | The "back in stock" emails stores send after you tap **Notify me** on a product, read from your inbox | Same email login as Facebook groups |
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

### Phone app

The bot serves a small control panel on port 8080. Open it on your phone and add it to your home screen (Safari: Share → Add to Home Screen; Chrome: ⋮ → Add to Home screen). From there you can:
- add, edit, turn off or delete searches,
- add product pages to watch for restocks, and card shops,
- change how often it checks, pause it, or run a check now,
- see recent alerts and any site that's blocking the bot,
- turn on **every store restock email**: an urgent alert for any "back in stock" email from the stores, even when it doesn't match one of your searches,
- send a test alert,
- add the **recommended searches** in one tap: the current and upcoming drops (30th Celebration, Flowing Fists) with fair max prices. They skip searches you already have, and you can edit or turn off any of them,
- **quick-check** by hand: one button per watched product page, showing the bot's last result next to it, plus one-tap links to each of your searches on Target, Costco, Walmart, Best Buy, Pokémon Center and GameStop (the last two through a Google search limited to that store's site). Pages open in the store's app if it's installed. Items you've tapped turn grey for an hour so you can see where you are in the list. You're the one browsing, so nothing gets blocked.

It's password protected (`WEB_PASSWORD` in `.env`). Changes are saved in `data/watches.yaml` and take effect at the next check. Once you've saved something in the app, the app's list replaces the `watches`, `product_pages` and `shopify_stores` from `config.yaml`.

Alerts themselves arrive through the **ntfy** app (or Discord). The installer picks a private ntfy topic for you.

### Urgent restock alerts

Restocks (an item back in stock or newly in stock, a store's "back in stock" email, a new in-stock listing at Best Buy or a card shop) are sent as **urgent** ntfy alerts and marked 🚨. New eBay listings, Facebook posts and price drops stay normal. Set `urgent_restocks: false` in `config.yaml` to turn this off. To also ping your Discord channel, set `discord_urgent_mention: "@here"`.

Set up your phone once, then tap **Send urgent test** in the app to check:
- **Android:** in the ntfy app, open your topic → ⋮ → **Notification settings**. Urgent alerts already vibrate long and pop up. To have them sound in Do Not Disturb, go to Android Settings → Notifications → Do Not Disturb → Apps, and add ntfy.
- **iPhone:** urgent alerts are "time-sensitive". In Settings → Notifications → ntfy, turn on **Time Sensitive Notifications**, and allow ntfy in each Focus mode you use (Settings → Focus → *mode* → Apps). The ring/silent switch still mutes the sound; only the banner and vibration come through.

**Keep the app off the open internet.** Don't forward port 8080 on your router. To reach it away from home, use [Tailscale](https://tailscale.com) (free): install it on the server and your phone, then open `http://<tailscale-ip>:8080`.

### Install on Proxmox

**1. Create the container.** In the Proxmox web UI, open your node's **Shell** and run:

```bash
curl -fsSLO https://raw.githubusercontent.com/Xerexos/pokemon-card-scraper/main/deploy/proxmox/create-lxc.sh
TAILSCALE=1 bash create-lxc.sh
```

The repository is private, so that download needs a token. Simplest: copy and paste the script from GitHub into a file on the host instead. The script creates a small Debian 12 container (1 CPU, 1 GB RAM, 8 GB disk, starts on boot) with Docker installed. Settings like `STORAGE=local-zfs` or `BRIDGE=vmbr1` can go before `bash`. Leave out `TAILSCALE=1` if you only need the app at home.

**2. Install the bot.** The script prints the next steps:

```bash
pct enter <container-id>
git clone https://github.com/Xerexos/pokemon-card-scraper.git /opt/card-bot
bash /opt/card-bot/deploy/install.sh
```

Since the repo is private, git asks for a username and password. Use your GitHub username and a [fine-grained token](https://github.com/settings/personal-access-tokens/new) with read-only **Contents** access to this repo as the password.

`install.sh` creates `.env` with a random app password and ntfy topic, builds the bot and starts it. It ends by printing the app address, the password and the ntfy topic.

**3. Finish setup.** Add whichever keys you use to `/opt/card-bot/.env` (eBay, Best Buy, email for Facebook groups, Discord), then run `docker compose up -d` in `/opt/card-bot`. With Tailscale, also run `tailscale up` and sign in.

**Updating:** `cd /opt/card-bot && git pull && docker compose up -d --build`. Your settings and `data/` are kept.

### Run with Docker anywhere else

```bash
cp config.example.yaml config.yaml && cp .env.example .env   # set WEB_PASSWORD at least
mkdir -p data && sudo chown 1000:1000 data
docker compose up -d --build
```

### Limits, plainly

- **Facebook is read through email only.** The bot never logs into Facebook. It reads the post emails Facebook already sends you, so it only sees groups you're in and posts Facebook emails you about. Marketplace isn't covered: use its saved-search alerts in the Facebook app.
- **Pokémon Center waiting room.** If a watched Pokémon Center page (or any store using a Queue-it waiting room) puts the bot in its queue, you get an urgent alert that a drop may be live, at most once an hour per store. The bot doesn't join or wait in the queue; that part is up to you.
- **Target, Costco, Pokémon Center and GameStop, carefully.** Product pages on these stores are checked every 45 minutes by default and never more often than every 30. Each page runs on its own slightly varied schedule, with a random 3–8 second gap between requests. If a store blocks the bot, it pauses that whole store for 1 hour, then 3, then 9, up to 24, and sends you a notification. Keep it to a handful of items per store. Their terms of use don't allow automated access, so this is at your own risk. The most reliable option is still the store's own **Notify me when it's back** button combined with **Store restock emails** above.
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
