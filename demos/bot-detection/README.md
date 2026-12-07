# What a browser User-Agent changes (toy demo)

A local test site with four simplified bot-protection layers, and a script that visits it
in different ways to show which layer stops each one. Nothing here touches a real store.

```bash
pip install flask requests playwright && playwright install chromium
python protected_site.py &     # http://127.0.0.1:5055/product
python try_it.py
```

Result:

| Visit | Stopped by |
| --- | --- |
| 1. Honest bot label | Layer 1: the User-Agent says it's a bot |
| 2. Same bot with a Chrome User-Agent | Layer 2: it claims to be Chrome but lacks headers Chrome always sends |
| 3. Real Chromium run by a script | Layer 1: headless Chromium calls itself `HeadlessChrome` |
| 4. Same browser reloading fast | Layer 4: rate limit (HTTP 429) |

Open `http://127.0.0.1:5055/product` in your own browser: as a person, you get straight through.

**What a real service adds on top:** TLS and HTTP/2 fingerprints (Python's network library
"shakes hands" differently from Chrome, whatever label it sends), IP reputation (data center and
VPN addresses start with a worse score), checks for automation inside the browser, mouse and
scroll behaviour, and scoring across millions of visitors. Changing the User-Agent only changes
one line of the request, and every other layer still sees the rest.
