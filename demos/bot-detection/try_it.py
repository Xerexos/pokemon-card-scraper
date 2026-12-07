"""Visit the toy store several ways and show which layer stops each one."""

from __future__ import annotations

import requests

URL = "http://127.0.0.1:5055/product"
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
NO_PROXY = {"http": None, "https": None}


def show(label: str, resp) -> None:
    layer = resp.headers.get("X-Demo-Layer")
    result = f"BLOCKED at layer {layer}: {resp.headers.get('X-Demo-Reason')}" if layer else "gets the product page"
    print(f"{label:<44} HTTP {resp.status_code}  {result}")


def main() -> None:
    s = requests.Session()
    s.trust_env = False

    show("1. Honest bot label (our bot)", s.get(URL, headers={"User-Agent": "pokemon-card-scraper/0.2 (stock watcher)"}))
    show("2. Same bot, Chrome label swapped in", s.get(URL, headers={"User-Agent": CHROME}))

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        resp = page.goto(URL)
        page.wait_for_load_state("networkidle")
        resp = page.reload()
        show("3. Real browser run by a script (headless)", resp)
        print("\n   Now that real browser reloads 25 times in a few seconds:")
        last = None
        for _ in range(25):
            last = page.reload()
        show("4. Same browser, checking too fast", last)
        browser.close()


if __name__ == "__main__":
    main()
