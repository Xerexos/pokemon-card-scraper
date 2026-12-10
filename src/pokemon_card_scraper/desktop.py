"""Card Bot for Windows: a setup wizard in the browser, then the bot and its dashboard.

Double-click CardBot.exe. The first time, a browser tab opens with the setup wizard.
After that it starts the bot straight away. Keep the Card Bot window open; closing it stops
Card Bot. Settings live in %APPDATA%\\CardBot (Mac: ~/Library/Application Support/CardBot).
"""

from __future__ import annotations

import argparse
import imaplib
import logging
import os
import secrets
import socket
import sys
import threading
import time
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

import requests
import yaml
from flask import Flask, jsonify, redirect, render_template_string, request, session, url_for
from werkzeug.serving import make_server

from .monitor.notify import Notifier
from .monitor.web import BASE, add_icon_routes, create_app, secret_key

log = logging.getLogger("cardbot")
DEFAULT_PORT = 8080
ENV_KEYS = ("WEB_PASSWORD", "DISCORD_WEBHOOK_URL", "DISCORD_URGENT_MENTION", "NTFY_TOPIC", "EMAIL_IMAP_HOST",
            "EMAIL_USERNAME", "EMAIL_APP_PASSWORD", "EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET", "BESTBUY_API_KEY",
            "UPDATE_GITHUB_TOKEN")

PROVIDERS = {
    "gmail": ("Gmail", "imap.gmail.com", "https://myaccount.google.com/apppasswords",
              "Turn on 2-Step Verification for your Google account first. Then open App passwords, "
              "type “Card Bot” as the name, and copy the 16-letter password it shows."),
    "outlook": ("Outlook / Hotmail", "outlook.office365.com", "https://account.microsoft.com/security",
                "Microsoft may not allow app passwords on personal Outlook.com accounts. "
                "If the test below fails, use a Gmail address instead."),
    "yahoo": ("Yahoo", "imap.mail.yahoo.com", "https://login.yahoo.com/account/security",
              "Open Account security, choose “Generate app password”, name it “Card Bot” and copy it."),
    "icloud": ("iCloud", "imap.mail.me.com", "https://account.apple.com",
               "Sign in, open Sign-In and Security → App-Specific Passwords, create one called “Card Bot” and copy it."),
    "other": ("Other", "", "", "Ask your email provider for its IMAP server and how to make an app password."),
}

CONFIG_TEMPLATE = """# Made by the Card Bot setup wizard. Keys and passwords live in .env next to this file.
# Searches, product pages and shops are edited in the dashboard (data/watches.yaml).
interval_minutes: 10
request_gap_seconds: 3
request_gap_max_seconds: 8
respect_robots_txt: true

alerts:
  discord_webhook: ${DISCORD_WEBHOOK_URL}
  discord_urgent_mention: ${DISCORD_URGENT_MENTION}
  ntfy_topic: ${NTFY_TOPIC}
  urgent_restocks: true

ebay:
  client_id: ${EBAY_CLIENT_ID}
  client_secret: ${EBAY_CLIENT_SECRET}

bestbuy:
  api_key: ${BESTBUY_API_KEY}

facebook_email:
  imap_host: ${EMAIL_IMAP_HOST}
  username: ${EMAIL_USERNAME}
  password: ${EMAIL_APP_PASSWORD}
  lookback_days: 2

watches: []
"""

SETUP = """<h1>Card Bot setup</h1>
<p class="muted" id="progress"></p>
{% if error %}<div class="flash" style="border-color:var(--warn)">{{ error }}</div>{% endif %}
<form method="post" id="wizard"><input type="hidden" name="csrf" value="{{ csrf }}">

<section class="card step">
<h2 style="margin-top:0">Welcome 👋</h2>
<p>Card Bot watches stores, eBay and your Facebook groups for the Pokémon cards you want, and messages you when
something shows up.</p>
<p>This takes about 5 minutes. You can skip any step and come back later from the dashboard
(Settings → “Change Discord, email &amp; keys”).</p>
</section>

<section class="card step">
<h2 style="margin-top:0">1. Discord alerts</h2>
<p>Card Bot posts alerts into a Discord channel you pick. It can't read your messages or sign in as you.</p>
<ol class="muted">
<li>Open Discord and go to your server. No server? Click <b>+</b> on the left → <b>Create My Own</b>.</li>
<li>Hover the channel for alerts, click the ⚙ gear (<b>Edit Channel</b>).</li>
<li>Go to <b>Integrations</b> → <b>Webhooks</b> → <b>New Webhook</b>.</li>
<li>Click <b>Copy Webhook URL</b> and paste it below.</li>
</ol>
<label>Webhook URL</label>
<input name="discord_webhook" autocomplete="off" placeholder="{{ 'Connected ✓ (leave blank to keep)' if have.DISCORD_WEBHOOK_URL else 'https://discord.com/api/webhooks/…' }}">
<div class="checks"><label><input type="checkbox" name="discord_here" {{ 'checked' if have.DISCORD_URGENT_MENTION or first_run }}> Ping @here when something is back in stock</label></div>
<div class="actions"><button type="button" class="plain" data-test="discord">Send a test message</button></div>
<div class="result" id="r-discord"></div>
</section>

<section class="card step">
<h2 style="margin-top:0">2. Email (Facebook groups and store restocks)</h2>
<p>Card Bot reads two kinds of email in your inbox: Facebook's “new post” emails from your groups, and stores'
“back in stock” emails. It only reads. It never sends, deletes or marks anything as read.</p>
<label>Email provider</label>
<select name="provider" id="provider">{% for key, p in providers.items() %}
<option value="{{ key }}" {{ 'selected' if key == provider }}>{{ p[0] }}</option>{% endfor %}</select>
<div id="other-host" style="display:none"><label>IMAP server</label><input name="imap_host" value="{{ imap_host }}" placeholder="imap.example.com"></div>
<label>Email address</label><input name="email" type="email" autocomplete="off" value="{{ email }}" placeholder="you@gmail.com">
<label>App password (not your normal password)</label>
<input name="app_password" type="password" autocomplete="new-password" placeholder="{{ 'Saved ✓ (leave blank to keep)' if have.EMAIL_APP_PASSWORD else 'abcd efgh ijkl mnop' }}">
{% for key, p in providers.items() %}<p class="muted help" data-provider="{{ key }}" style="display:none">{{ p[3] }}
{% if p[2] %}<br><a href="{{ p[2] }}" target="_blank" rel="noopener">Open {{ p[0] }} app passwords ›</a>{% endif %}</p>{% endfor %}
<details class="muted"><summary>How do I get Facebook group posts by email?</summary>
<p>In each group: tap the 🔔 bell → <b>All posts</b>. Then in Facebook: Settings → Notifications → Groups → turn on <b>Email</b>.</p></details>
<details class="muted"><summary>How do I get store restock emails?</summary>
<p>On a Target, Costco, Walmart, Best Buy, Pokémon Center or GameStop product that's sold out, tap
<b>Notify me</b> (or “Email me when available”).</p></details>
<div class="actions"><button type="button" class="plain" data-test="email">Test my email</button></div>
<div class="result" id="r-email"></div>
</section>

<section class="card step">
<h2 style="margin-top:0">3. Phone notifications (optional)</h2>
<p>Get alerts as phone notifications too, with the free <b>ntfy</b> app. Restocks arrive as urgent alerts.</p>
<div class="checks"><label><input type="checkbox" name="use_ntfy" {{ 'checked' if have.NTFY_TOPIC or first_run }}> Send alerts to my phone</label></div>
<ol class="muted">
<li>Install <b>ntfy</b> from the App Store or Google Play.</li>
<li>Tap <b>+</b> and type this topic name exactly: <b style="color:var(--ink)">{{ topic }}</b></li>
<li>Tap the button below; a notification should arrive.</li>
</ol>
<input type="hidden" name="topic" value="{{ topic }}">
<div class="actions"><button type="button" class="plain" data-test="ntfy">Send a test notification</button></div>
<div class="result" id="r-ntfy"></div>
</section>

<section class="card step">
<h2 style="margin-top:0">4. What are you looking for?</h2>
<p>Add your first search. You can add more, and change this one, from the dashboard.</p>
<label>Product</label><input name="search_name" placeholder="Prismatic Evolutions Elite Trainer Box">
<label>Most you'd pay ($)</label><input name="search_price" inputmode="decimal" placeholder="60">
<div class="checks"><label><input type="checkbox" name="presets" {{ 'checked' if first_run }}> Also add the recommended searches for
30th Celebration and Flowing Fists, with fair max prices</label></div>
</section>

<section class="card step">
<h2 style="margin-top:0">5. Finish</h2>
<label>Dashboard password</label>
<input name="web_password" value="{{ web_password }}" autocomplete="off">
<p class="muted">You'll use this to open the dashboard on your phone. Write it down.</p>
{% if autostart_label %}<div class="checks"><label><input type="checkbox" name="autostart" {{ 'checked' if autostart }}> {{ autostart_label }}</label></div>{% endif %}
<details><summary>Advanced: eBay and Best Buy keys (optional)</summary>
<p class="muted">Free keys make eBay and Best Buy searches work. Get them at
<a href="https://developer.ebay.com" target="_blank" rel="noopener">developer.ebay.com</a> (Production keyset) and
<a href="https://developer.bestbuy.com" target="_blank" rel="noopener">developer.bestbuy.com</a>.</p>
<label>eBay Client ID (App ID)</label><input name="ebay_id" autocomplete="off" placeholder="{{ 'Saved ✓' if have.EBAY_CLIENT_ID else '' }}">
<label>eBay Client Secret (Cert ID)</label><input name="ebay_secret" type="password" autocomplete="new-password" placeholder="{{ 'Saved ✓' if have.EBAY_CLIENT_SECRET else '' }}">
<label>Best Buy API key</label><input name="bestbuy_key" autocomplete="off" placeholder="{{ 'Saved ✓' if have.BESTBUY_API_KEY else '' }}">
</details>
<details><summary>Advanced: GitHub token for updates (only if the Card Bot repository is private)</summary>
<p class="muted">Card Bot updates itself from its GitHub releases. If that repository is private, it needs a read-only token:
<a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">create a fine-grained token</a>,
choose <b>Only select repositories</b> → the Card Bot repository, set <b>Contents</b> to <b>Read-only</b>, and paste it here.</p>
<label>GitHub token</label><input name="update_token" type="password" autocomplete="new-password" placeholder="{{ 'Saved ✓' if have.UPDATE_GITHUB_TOKEN else 'github_pat_…' }}">
</details>
</section>

<div class="actions">
<button type="button" class="plain" id="back">‹ Back</button>
<button type="button" id="next">Next ›</button>
<button type="submit" id="finish" style="display:none">Finish setup</button>
</div>
</form>
<style>.result{margin-top:8px;font-size:15px}.result.ok{color:var(--ok)}.result.bad{color:var(--warn)}ol{padding-left:20px}</style>
<script>
(function(){
  var steps=[].slice.call(document.querySelectorAll(".step")), i=0;
  var back=document.getElementById("back"), next=document.getElementById("next"), fin=document.getElementById("finish");
  function show(){
    steps.forEach(function(s,k){ s.style.display = k===i ? "" : "none"; });
    back.style.visibility = i ? "visible" : "hidden";
    next.style.display = i < steps.length-1 ? "" : "none";
    fin.style.display = i === steps.length-1 ? "" : "none";
    next.textContent = i === 0 ? "Start ›" : "Next ›";
    document.getElementById("progress").textContent = i ? "Step " + i + " of " + (steps.length-1) : "";
    window.scrollTo(0,0);
  }
  back.onclick=function(){ if(i>0){i--;show();} };
  next.onclick=function(){ if(i<steps.length-1){i++;show();} };
  var prov=document.getElementById("provider");
  function help(){
    document.querySelectorAll(".help").forEach(function(p){ p.style.display = p.dataset.provider===prov.value ? "" : "none"; });
    document.getElementById("other-host").style.display = prov.value==="other" ? "" : "none";
  }
  prov.onchange=help; help();
  document.querySelectorAll("[data-test]").forEach(function(b){
    b.onclick=function(){
      var out=document.getElementById("r-"+b.dataset.test);
      out.className="result"; out.textContent="Testing…"; b.disabled=true;
      fetch("{{ url_for('setup_test', what='WHAT') }}".replace("WHAT", b.dataset.test),
            {method:"POST", body:new FormData(document.getElementById("wizard"))})
        .then(function(r){ return r.json(); })
        .then(function(j){ out.className="result "+(j.ok?"ok":"bad"); out.textContent=(j.ok?"✓ ":"✗ ")+j.message; })
        .catch(function(){ out.className="result bad"; out.textContent="✗ Couldn't reach Card Bot. Is the Card Bot window still open?"; })
        .finally(function(){ b.disabled=false; });
    };
  });
  {% if error %}i = steps.length-1;{% endif %}
  show();
})();
</script>"""

DONE = """<h1>All set! 🎉</h1>
<div class="card">
<p>Card Bot is starting. It checks for your cards every 10 minutes while it's running. To stop it, close the
Card Bot window, or use <b>Quit Card Bot</b> at the bottom of the dashboard.</p>
<p><b>Dashboard password:</b> <code style="font-size:18px">{{ password }}</code><br><span class="muted">Write it down.</span></p>
<p><b>On your phone</b> (same Wi-Fi): open <a href="{{ phone_url }}">{{ phone_url }}</a>, sign in, then
<i>Share → Add to Home Screen</i> (iPhone) or <i>⋮ → Add to Home screen</i> (Android).</p>
<p class="muted">{% if mac %}If your Mac asks whether to allow Card Bot to accept incoming connections, choose <b>Allow</b>,
so your phone can reach it.{% else %}If Windows asks whether to allow Card Bot on the network, choose <b>Allow</b> for private networks,
so your phone can reach it.{% endif %}</p>
<p id="wait" class="muted">Opening your dashboard…</p>
</div>
<script>
setTimeout(function poll(){
  fetch("/setup/status", {cache:"no-store"}).then(function(r){ return r.json(); })
    .then(function(j){ if(j.running) location.href="/"; else setTimeout(poll, 1000); })
    .catch(function(){ setTimeout(poll, 1000); });
}, 2500);
</script>"""


UPDATING = """<h1>Updating Card Bot</h1>
<div class="card"><p>Downloading version {{ new }}. Card Bot restarts by itself; your settings and searches stay as they are.</p>
<p id="msg" class="muted">This usually takes under a minute…</p></div>
<script>
var tries = 0;
setTimeout(function poll(){
  tries++;
  fetch("/setup/status", {cache:"no-store"}).then(function(r){ return r.json(); })
    .then(function(j){ if (j.version !== "{{ old }}") location.href = "/"; else setTimeout(poll, 2000); })
    .catch(function(){ setTimeout(poll, 2000); });
  if (tries === 60) document.getElementById("msg").textContent =
    "This is taking a while. If the Card Bot window closed, open Card Bot again.";
}, 3000);
</script>"""


# ---------- files ----------

def home_dir() -> Path:
    if os.environ.get("CARDBOT_HOME"):
        return Path(os.environ["CARDBOT_HOME"])
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home()) / "CardBot"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CardBot"
    return Path.home() / ".cardbot"


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def write_env(path: Path, values: dict[str, str]) -> None:
    lines = ["# Card Bot settings, written by the setup wizard. Keep this file private."]
    lines += [f"{k}={values[k]}" for k in ENV_KEYS if values.get(k)]
    lines += [f"{k}={v}" for k, v in values.items() if k not in ENV_KEYS and v]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(path)
    try:
        path.chmod(0o600)
    except OSError:
        pass


def add_first_search(home: Path, name: str, max_price: float | None) -> None:
    path = home / "data" / "watches.yaml"
    data = {"interval_minutes": 10, "paused": False, "watches": [], "product_pages": [], "shopify_stores": []}
    if path.exists():
        data.update(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    data["watches"] = list(data.get("watches") or []) + [{
        "name": name, "query": name.lower(), "require": [], "max_price": max_price,
        "exclude": ["empty", "wtb", "iso", "looking for", "code card", "proxy", "custom"],
        "sources": ["ebay", "bestbuy", "shopify", "facebook_email", "store_email"], "enabled": True,
    }]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Managed by the phone app.\n" + yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
                    encoding="utf-8")


MAC_AGENT = "com.cardbot.app"


def _system() -> str:
    return "windows" if os.name == "nt" else "mac" if sys.platform == "darwin" else "other"


def autostart_label() -> str | None:
    return {"windows": "Start Card Bot when Windows starts",
            "mac": "Start Card Bot when you log in to your Mac (it runs in the background)"}.get(_system())


def add_presets(home: Path) -> int:
    from dataclasses import asdict

    from .monitor.config import Watch
    from .monitor.presets import missing_from

    path = home / "data" / "watches.yaml"
    data = {"interval_minutes": 10, "paused": False, "watches": [], "product_pages": [], "shopify_stores": []}
    if path.exists():
        data.update(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    current = [Watch(**w) for w in data.get("watches") or []]
    new = missing_from(current)
    data["watches"] = [asdict(w) for w in current + new]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Managed by the phone app.\n" + yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
                    encoding="utf-8")
    return len(new)


def startup_file() -> Path | None:
    system = _system()
    if system == "windows":
        return (Path(os.environ.get("APPDATA") or Path.home()) / "Microsoft" / "Windows" / "Start Menu"
                / "Programs" / "Startup" / "Card Bot.cmd")
    if system == "mac":
        return Path.home() / "Library" / "LaunchAgents" / f"{MAC_AGENT}.plist"
    return None


def _start_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--no-browser"]
    return [sys.executable, "-m", "pokemon_card_scraper.desktop", "--no-browser"]


def set_autostart(enabled: bool) -> None:
    path = startup_file()
    if path is None:
        return
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    command = _start_command()
    if _system() == "windows":
        quoted = " ".join(f'"{part}"' if " " in part or part == command[0] else part for part in command)
        # exact bytes: text mode on Windows would turn \r\n into \r\r\n
        path.write_bytes(f'@echo off\r\nstart "Card Bot" /min {quoted}\r\n'.encode("utf-8"))
    else:
        import plistlib
        log_file = str(home_dir() / "cardbot-background.log")
        path.write_bytes(plistlib.dumps({
            "Label": MAC_AGENT, "ProgramArguments": command, "RunAtLoad": True,
            "StandardOutPath": log_file, "StandardErrorPath": log_file,
        }))


def readable_password() -> str:
    """Like k7mq-x4tp-w9rz: easy to type on a phone, no 0/O or 1/l/I mix-ups."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # picks the network card; nothing is sent
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


# ---------- wizard ----------

def _price(text: str) -> float | None:
    text = (text or "").replace("$", "").replace(",", "").strip()
    try:
        return float(text) if text else None
    except ValueError:
        return None


def _provider_for(host: str) -> str:
    return next((k for k, p in PROVIDERS.items() if p[1] and p[1] == host), "other" if host else "gmail")


def test_discord(url: str) -> tuple[bool, str]:
    if not url.startswith(("https://discord.com/api/webhooks/", "https://discordapp.com/api/webhooks/")):
        return False, "That isn't a Discord webhook URL. It starts with https://discord.com/api/webhooks/"
    try:
        r = requests.post(url, json={"content": "✅ Card Bot is connected. Alerts will appear in this channel."}, timeout=15)
    except requests.RequestException:
        return False, "Couldn't reach Discord. Check your internet connection."
    if r.status_code in (200, 204):
        return True, "Sent! Check your Discord channel."
    if r.status_code in (401, 404):
        return False, "Discord says this webhook doesn't exist. Copy the URL again from Discord."
    return False, f"Discord answered with an error ({r.status_code})."


def test_ntfy(topic: str) -> tuple[bool, str]:
    try:
        Notifier(ntfy_topic=topic)._post("https://ntfy.sh/", json={
            "topic": topic, "title": "Card Bot", "message": "✅ Card Bot is connected to your phone.", "priority": 3})
        return True, f"Sent to “{topic}”. If nothing arrived, check the topic name in the ntfy app."
    except Exception:  # noqa: BLE001
        return False, "Couldn't reach ntfy.sh. Check your internet connection."


def test_email(host: str, user: str, password: str, connect=imaplib.IMAP4_SSL) -> tuple[bool, str]:
    if not (host and user and password):
        return False, "Fill in the email address and app password first."
    try:
        conn = connect(host, timeout=20)
    except (OSError, imaplib.IMAP4.error):
        return False, f"Couldn't reach {host}. Check the provider (or IMAP server) and your internet."
    try:
        conn.login(user, password)
    except imaplib.IMAP4.error:
        return False, ("The email or app password was rejected. Use an app password, not your normal password, "
                       "and make sure IMAP is allowed for your account.")
    try:
        conn.select("INBOX", readonly=True)
        since = (date.today() - timedelta(days=30)).strftime("%d-%b-%Y")
        _, data = conn.uid("SEARCH", None, f'(SINCE {since} FROM "facebookmail.com")')
        count = len((data[0] or b"").split())
        extra = (f" Found {count} Facebook email{'s' if count != 1 else ''} from the last 30 days."
                 if count else " No Facebook emails yet: turn on group email notifications in Facebook.")
        return True, "Connected." + extra
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


def add_setup_routes(app: Flask, home: Path, on_finish: Callable[[], None], port: int,
                     running: bool = True, on_quit: Callable[[], None] | None = None,
                     updater=None, on_update_ready: Callable[[], None] | None = None) -> None:
    from .updater import VERSION

    env_path = home / ".env"
    app.config["UPDATER"] = updater

    @app.get("/setup/status")
    def setup_status():
        # the "All set" and "Updating" pages wait for the real dashboard / the new version
        return jsonify(running=running, version=VERSION)

    if updater is not None and on_update_ready is not None:
        @app.post("/setup/update")
        def setup_update():
            if not csrf_ok():
                return redirect(url_for("home"))
            if updater.available is None:
                return redirect(url_for("home"))
            updater.install_in_background(on_update_ready)
            return render(UPDATING, old=VERSION, new=updater.available.version)

        @app.post("/setup/update/check")
        def setup_update_check():
            from flask import flash
            if csrf_ok():
                found = updater.check()
                flash(f"Version {found.version} is available." if found
                      else updater.error or f"You have the newest version ({VERSION}).")
            return redirect(url_for("home"))

    def render(body: str, **ctx) -> str:
        return render_template_string(BASE, body=render_template_string(body, **ctx))

    def csrf_ok() -> bool:
        import hmac
        return bool(session.get("csrf")) and hmac.compare_digest(request.form.get("csrf", ""), session["csrf"])

    def form_page(error: str | None = None):
        env = read_env(env_path)
        session.setdefault("csrf", secrets.token_urlsafe(24))
        host = env.get("EMAIL_IMAP_HOST", "")
        topic = env.get("NTFY_TOPIC") or session.setdefault("topic", "card-bot-" + secrets.token_hex(5))
        password = env.get("WEB_PASSWORD") or session.setdefault("new_password", readable_password())
        return render(SETUP, csrf=session["csrf"], error=error, have={k: bool(env.get(k)) for k in ENV_KEYS},
                      first_run=not env_path.exists(), providers=PROVIDERS, provider=_provider_for(host),
                      imap_host=host if _provider_for(host) == "other" else "", email=env.get("EMAIL_USERNAME", ""),
                      topic=topic, web_password=password, autostart_label=autostart_label(),
                      autostart=bool(startup_file() and startup_file().exists()))

    def email_settings(f, env) -> tuple[str, str, str]:
        provider = f.get("provider", "gmail")
        host = f.get("imap_host", "").strip() if provider == "other" else PROVIDERS.get(provider, PROVIDERS["gmail"])[1]
        user = f.get("email", "").strip()
        password = f.get("app_password", "").replace(" ", "").strip() or env.get("EMAIL_APP_PASSWORD", "")
        return host, user, password

    if on_quit:
        @app.post("/setup/quit")
        def setup_quit():
            if not csrf_ok():
                return redirect(url_for("home"))
            on_quit()
            return render("""<h1>Card Bot stopped</h1><div class="card"><p>Card Bot is no longer checking.
            To start it again, open Card Bot on your computer.</p></div>""")

    @app.get("/setup")
    def setup():
        return form_page()

    @app.post("/setup/test/<what>")
    def setup_test(what: str):
        if not csrf_ok():
            return jsonify(ok=False, message="This page is out of date. Reload it and try again.")
        f, env = request.form, read_env(env_path)
        if what == "discord":
            ok, msg = test_discord(f.get("discord_webhook", "").strip() or env.get("DISCORD_WEBHOOK_URL", ""))
        elif what == "ntfy":
            ok, msg = test_ntfy(f.get("topic", "").strip())
        elif what == "email":
            ok, msg = test_email(*email_settings(f, env))
        else:
            return jsonify(ok=False, message="Unknown test."), 404
        return jsonify(ok=ok, message=msg)

    @app.post("/setup")
    def setup_save():
        if not csrf_ok():
            return form_page("This page was out of date, so nothing was saved. Please try again.")
        f, env = request.form, read_env(env_path)

        hook = f.get("discord_webhook", "").strip()
        if hook:
            if not hook.startswith(("https://discord.com/api/webhooks/", "https://discordapp.com/api/webhooks/")):
                return form_page("The Discord webhook URL doesn't look right (step 1). Copy it again from Discord.")
            env["DISCORD_WEBHOOK_URL"] = hook
        if env.get("DISCORD_WEBHOOK_URL") and "discord_here" in f:
            env["DISCORD_URGENT_MENTION"] = "@here"
        else:
            env.pop("DISCORD_URGENT_MENTION", None)

        host, user, password = email_settings(f, env)
        if user or f.get("app_password", "").strip():
            if not (host and user and password):
                return form_page("For email (step 2), fill in the address and the app password, or leave both empty.")
            env.update(EMAIL_IMAP_HOST=host, EMAIL_USERNAME=user, EMAIL_APP_PASSWORD=password)

        if "use_ntfy" in f and f.get("topic", "").strip():
            env["NTFY_TOPIC"] = f["topic"].strip()
        else:
            env.pop("NTFY_TOPIC", None)

        for field, key in (("ebay_id", "EBAY_CLIENT_ID"), ("ebay_secret", "EBAY_CLIENT_SECRET"),
                           ("bestbuy_key", "BESTBUY_API_KEY"), ("update_token", "UPDATE_GITHUB_TOKEN")):
            if f.get(field, "").strip():
                env[key] = f[field].strip()

        web_password = f.get("web_password", "").strip()
        if len(web_password) < 8:
            return form_page("The dashboard password needs at least 8 characters.")
        env["WEB_PASSWORD"] = web_password

        write_env(env_path, env)
        config_path = home / "config.yaml"
        if not config_path.exists():
            config_path.write_text(CONFIG_TEMPLATE, encoding="utf-8")
        if f.get("search_name", "").strip():
            add_first_search(home, f["search_name"].strip(), _price(f.get("search_price", "")))
        if "presets" in f:
            add_presets(home)
        set_autostart("autostart" in f)

        session.update(ok=True, csrf=secrets.token_urlsafe(24))  # signed in on the dashboard after the restart
        session.permanent = True
        on_finish()
        return render(DONE, password=web_password, phone_url=f"http://{lan_ip()}:{port}", mac=_system() == "mac")


def create_setup_app(home: Path, on_finish: Callable[[], None], port: int) -> Flask:
    """First run: only the wizard, only on this computer."""
    app = Flask(__name__)
    app.secret_key = secret_key(home / "data")
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=90 * 86400)
    add_icon_routes(app)
    add_setup_routes(app, home, on_finish, port, running=False)

    @app.before_request
    def only_setup():
        if request.endpoint not in ("setup", "setup_save", "setup_test", "setup_status", "manifest", "icon"):
            return redirect(url_for("setup"))
        return None

    return app


# ---------- running ----------

def _apply_env(env: dict[str, str], previous: set[str]) -> set[str]:
    for key in previous - env.keys():
        os.environ.pop(key, None)
    os.environ.update(env)
    return set(env)


def _banner(port: int, configured: bool) -> None:
    line = "-" * 62
    print(f"\n{line}\n  Card Bot is running. Keep this window open (you can minimize it).")
    if configured:
        print(f"  Dashboard on this computer:   http://localhost:{port}")
        print(f"  On your phone (same Wi-Fi):   http://{lan_ip()}:{port}")
    else:
        print(f"  Finish setup in your browser: http://localhost:{port}/setup")
    print(f"  To stop Card Bot, close this window.\n{line}\n", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="CardBot")
    parser.add_argument("--port", type=int, default=int(os.environ.get("CARDBOT_PORT", DEFAULT_PORT)))
    parser.add_argument("--no-browser", action="store_true", help="don't open the browser on start")
    parser.add_argument("--selftest", action="store_true", help="start, check the setup page answers, exit")
    args = parser.parse_args(argv)

    if args.selftest:
        import tempfile
        os.environ["CARDBOT_HOME"] = tempfile.mkdtemp(prefix="cardbot-selftest-")
        args.port, args.no_browser = 0, True

    home = home_dir()
    (home / "data").mkdir(parents=True, exist_ok=True)
    os.environ["STATE_FILE"] = str(home / "data" / "state.db")
    os.environ["WATCHES_FILE"] = str(home / "data" / "watches.yaml")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M",
                        handlers=[logging.StreamHandler(), logging.FileHandler(home / "cardbot.log", encoding="utf-8")])
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW("Card Bot")
        except Exception:  # noqa: BLE001
            pass

    from .monitor import config as monitor_config
    from .monitor.runner import Bot

    from .updater import Updater

    updater = Updater()
    updater.start_background_checks()

    applied: set[str] = set()
    first = True
    while True:
        env = read_env(home / ".env")
        applied = _apply_env(env, applied)
        configured = bool(env.get("WEB_PASSWORD")) and (home / "config.yaml").exists()
        restart = threading.Event()
        holder: dict = {}

        def on_quit() -> None:
            def later():
                time.sleep(1.0)
                holder["server"].shutdown()
            threading.Thread(target=later, daemon=True).start()

        def on_update_ready() -> None:
            holder["update"] = True
            holder["server"].shutdown()

        def on_finish() -> None:
            def later():
                time.sleep(1.0)  # let the "All set" page reach the browser first
                restart.set()
                holder["server"].shutdown()
            threading.Thread(target=later, daemon=True).start()

        bot = stop = None
        if configured:
            bot = Bot(monitor_config.load(home / "config.yaml"))
            stop = threading.Event()
            threading.Thread(target=bot.run_forever, args=(stop,), name="bot", daemon=True).start()
            app = create_app(bot, env["WEB_PASSWORD"],
                             extend=lambda a: add_setup_routes(a, home, on_finish, args.port, on_quit=on_quit,
                                                               updater=updater, on_update_ready=on_update_ready))
            host = "0.0.0.0"
        else:
            app = create_setup_app(home, on_finish, args.port)
            host = "127.0.0.1"

        try:
            server = make_server(host, args.port, app, threaded=True)
        except OSError:
            print(f"Card Bot is already running (port {args.port} is in use). Opening it in your browser.")
            if not args.no_browser:
                webbrowser.open(f"http://localhost:{args.port}/")
            return 0
        holder["server"] = server
        port = server.server_port

        if args.selftest:
            def check():
                time.sleep(0.5)
                try:
                    ok = "Card Bot setup" in requests.get(f"http://127.0.0.1:{port}/setup", timeout=10,
                                                          proxies={"http": None, "https": None}).text
                except requests.RequestException:
                    ok = False
                holder["selftest"] = ok
                server.shutdown()
            threading.Thread(target=check, daemon=True).start()
        else:
            _banner(port, configured)
            if first and not args.no_browser:
                webbrowser.open(f"http://localhost:{port}/" + ("" if configured else "setup"))

        try:
            server.serve_forever()
        except KeyboardInterrupt:
            restart.clear()
        finally:
            server.server_close()
            if stop:
                stop.set()
                bot._wake.set()

        if args.selftest:
            print("selftest", "ok" if holder.get("selftest") else "FAILED")
            return 0 if holder.get("selftest") else 1
        if holder.get("update"):
            log.info("installing the update and restarting…")
            updater.relaunch()  # Mac: replaces this process; Windows: a helper restarts us after we exit
            return 0
        if not restart.is_set():
            return 0
        first = False
        log.info("restarting with the new settings…")


if __name__ == "__main__":
    raise SystemExit(main())
