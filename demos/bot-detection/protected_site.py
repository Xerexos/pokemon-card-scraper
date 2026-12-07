"""A toy "store" with layered bot protection, to see what each layer catches.

A simplified model of what big retailers use. Real services (Akamai, HUMAN, DataDome...)
add much more: TLS/HTTP2 fingerprints, IP reputation, mouse and scroll behaviour,
headless-browser detection and machine-learning scores across millions of visitors.

    python protected_site.py      # serves http://127.0.0.1:5055/product
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

from flask import Flask, make_response, request

app = Flask(__name__)
SECRET = secrets.token_bytes(16)
RATE_LIMIT = 20  # requests per minute per visitor
hits: dict[str, deque] = defaultdict(deque)

BOT_WORDS = ("bot", "crawl", "spider", "scraper", "python-requests", "curl", "wget", "httpx", "headless")


def block(layer: str, why: str, status: int = 403):
    resp = make_response(f"<h1>Access denied</h1><p>Layer {layer}: {why}</p>", status)
    resp.headers["X-Demo-Layer"] = layer
    resp.headers["X-Demo-Reason"] = why
    return resp


def token_for(ip: str) -> str:
    return hmac.new(SECRET, ip.encode(), hashlib.sha256).hexdigest()


@app.get("/product")
def product():
    ip = request.remote_addr or "?"
    ua = request.headers.get("User-Agent", "")

    # Layer 4 (checked first so it counts everything): too many requests
    now = time.time()
    q = hits[ip]
    q.append(now)
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) > RATE_LIMIT:
        return block("4 rate limit", f"{len(q)} requests in the last minute (limit {RATE_LIMIT})", 429)

    # Layer 1: the label itself
    if not ua or any(w in ua.lower() for w in BOT_WORDS):
        return block("1 user-agent", f"User-Agent says it's a bot: {ua[:60]!r}")

    # Layer 2: does the rest of the request look like the browser the label claims?
    if "Chrome/" in ua:
        missing = [h for h in ("Sec-Ch-Ua", "Sec-Fetch-Mode", "Sec-Fetch-Dest", "Accept-Language")
                   if h not in request.headers]
        if missing:
            return block("2 header check", f"claims to be Chrome but lacks headers Chrome always sends: {', '.join(missing)}")
        if "Mozilla/5.0" not in ua or "text/html" not in request.headers.get("Accept", ""):
            return block("2 header check", "Accept header doesn't match a browser page load")

    # Layer 3: JavaScript challenge. Only something that runs JavaScript gets the cookie.
    if request.cookies.get("demo_js") != token_for(ip):
        token = token_for(ip)
        page = f"""<html><body><p>Checking your browser…</p><script>
          document.cookie = "demo_js=" + "{token[::-1]}".split("").reverse().join("") + "; path=/";
          location.reload();
        </script></body></html>"""
        resp = make_response(page, 403)
        resp.headers["X-Demo-Layer"] = "3 javascript challenge"
        resp.headers["X-Demo-Reason"] = "no proof that JavaScript ran"
        return resp

    return """<html><head><script type="application/ld+json">
      {"@type":"Product","name":"Demo Elite Trainer Box",
       "offers":{"price":"49.99","availability":"https://schema.org/InStock"}}
    </script></head><body><h1>Demo Elite Trainer Box</h1><p>$49.99 · In stock</p></body></html>"""


if __name__ == "__main__":
    app.run(port=5055)
