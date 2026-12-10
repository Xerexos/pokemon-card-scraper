"""Phone-friendly control panel for the watch bot. Add it to your home screen like an app.

Password-protected (WEB_PASSWORD). Keep it on your home network or behind Tailscale;
don't forward its port to the internet.
"""

from __future__ import annotations

import hmac
import os
import secrets
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

from flask import Flask, abort, redirect, render_template_string, request, session, url_for

from .config import ProductPage, Watch
from .models import Listing
from .runner import Bot

SOURCES = {"ebay": "eBay", "bestbuy": "Best Buy", "shopify": "Card shops", "facebook_email": "Facebook groups",
           "store_email": "Store restock emails"}

# Store search pages for the quick-check list. You open these yourself on your phone.
STORE_SEARCH = {
    "Target": "https://www.target.com/s?searchTerm={q}",
    "Costco": "https://www.costco.com/CatalogSearch?keyword={q}",
    "Walmart": "https://www.walmart.com/search?q={q}",
    "Best Buy": "https://www.bestbuy.com/site/searchpage.jsp?st={q}",
    # Search results limited to one site (these stores' own search link formats aren't confirmed)
    "Pokémon Center": "https://www.google.com/search?q=site%3Apokemoncenter.com+{q}",
    "GameStop": "https://www.google.com/search?q=site%3Agamestop.com+{q}",
}

BASE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#1d2c5e"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Card Bot">
<link rel="manifest" href="{{ url_for('manifest') }}"><link rel="apple-touch-icon" href="{{ url_for('icon') }}">
<title>Card Bot</title><style>
:root{--bg:#f4f5f8;--card:#fff;--ink:#16181d;--muted:#666b78;--line:#dfe2ea;--accent:#1d2c5e;--ok:#1a7f45;--warn:#a4400f}
@media (prefers-color-scheme:dark){:root{--bg:#111318;--card:#1b1e25;--ink:#eceef3;--muted:#9aa0ad;--line:#2c313c;--accent:#8fa7ff;--ok:#4cc483;--warn:#ff9b6b}}
*{box-sizing:border-box}body{margin:0;font:16px/1.45 system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--ink);padding:env(safe-area-inset-top) 0 40px}
main{max-width:640px;margin:0 auto;padding:12px}h1{font-size:22px;margin:8px 4px 12px}h2{font-size:15px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin:22px 4px 8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:10px}
.row{display:flex;gap:8px;align-items:center;justify-content:space-between}.muted{color:var(--muted);font-size:14px}
.ok{color:var(--ok)}.warn{color:var(--warn)}a{color:var(--accent);text-decoration:none}
button,.btn{font:inherit;border:0;border-radius:10px;padding:10px 14px;background:var(--accent);color:#fff;cursor:pointer;display:inline-block}
@media (prefers-color-scheme:dark){button,.btn{color:#111318}}
button.plain{background:transparent;color:var(--accent);border:1px solid var(--line)}button.danger{background:transparent;color:var(--warn);border:1px solid var(--line)}
input,select{font:inherit;width:100%;padding:10px;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--ink)}
label{display:block;margin:10px 0 4px;font-size:14px;color:var(--muted)}.checks label{display:flex;gap:8px;align-items:center;color:var(--ink);margin:6px 0}
.checks input{width:auto}form.inline{display:inline}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.off{opacity:.55}.pill{display:inline-block;margin-bottom:4px;font-size:12px;border:1px solid var(--line);border-radius:99px;padding:1px 8px;margin-right:4px;white-space:nowrap}
.quick a.q{display:flex;justify-content:space-between;gap:8px;align-items:center;padding:12px 14px;margin:6px 0;border:1px solid var(--line);border-radius:12px;color:var(--ink)}
.quick a.q.done{opacity:.45}.quick a.q.done b::before{content:"✓ ";color:var(--ok)}.quick .go{color:var(--accent);white-space:nowrap}
.stores{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}.stores a.q{display:inline-block;margin:0;padding:8px 12px}
details summary{cursor:pointer;color:var(--accent);margin:4px 0}
.flash{background:var(--card);border-left:4px solid var(--ok);padding:10px 12px;border-radius:8px;margin-bottom:10px}
</style></head><body><main>
{% with msgs = get_flashed_messages() %}{% for m in msgs %}<div class="flash">{{ m }}</div>{% endfor %}{% endwith %}
{{ body|safe }}</main></body></html>"""

LOGIN = """<h1>Card Bot</h1><form method="post" class="card"><label>Password</label>
<input type="password" name="password" autocomplete="current-password" autofocus>
<div class="actions"><button>Sign in</button></div></form>"""

HOME = """<h1>Card Bot</h1>
{% if updater and updater.available %}<div class="card" style="border-color:var(--accent)"><div class="row"><div>
<b>Update available: version {{ updater.available.version }}</b>
<div class="muted">Takes about a minute. Your settings and searches stay as they are.</div></div>
<form method="post" action="{{ url_for('setup_update') }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}"><button>Install</button></form></div>
{% if updater.status == 'failed' %}<div class="warn muted" style="margin-top:6px">⚠ Last try failed: {{ updater.error }}</div>{% endif %}</div>{% endif %}
<div class="card"><div class="row"><div>
{% if bot.config.paused %}<b class="warn">Paused</b>{% elif bot.running %}<b class="ok">Checking now…</b>{% else %}<b class="ok">Watching</b>{% endif %}
<div class="muted">Last check: {{ last_run }} · every {{ bot.config.interval_minutes|round(1) }} min</div></div>
<form method="post" action="{{ url_for('check_now') }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}"><button>Check now</button></form></div>
<div class="muted" style="margin-top:8px">{% for k, label in sources.items() %}<span class="pill {{ 'ok' if on[k] else 'muted' }}">{{ '●' if on[k] else '○' }} {{ label }}</span> {% endfor %}</div>
{% for name, msg in bot.problems.items() %}<div class="warn muted" style="margin-top:6px">⚠ {{ name }}: {{ msg }}</div>{% endfor %}
</div>

{% if quick_pages or quick_searches %}
<h2>Quick check <span class="muted" style="text-transform:none;letter-spacing:0">· tap each, you check by hand</span></h2>
<div class="card quick">
{% for p in quick_pages %}<a class="q" href="{{ p.url }}" target="_blank" rel="noopener" data-id="{{ p.url }}">
<span style="min-width:0"><b>{{ p.name or p.store }}</b><div class="muted">{{ p.store }} · bot: {{ p.status }}</div></span><span class="go">Open ›</span></a>
{% endfor %}
{% if quick_searches %}<details {{ 'open' if not quick_pages }}><summary>Search the stores for your searches</summary>
{% for w in quick_searches %}<div style="margin:10px 0 4px"><b>{{ w.name }}</b>{% if w.max_price %} <span class="muted">≤ ${{ '%g' % w.max_price }}</span>{% endif %}</div>
<div class="stores">{% for store, link in w.links %}<a class="q" href="{{ link }}" target="_blank" rel="noopener" data-id="{{ link }}">{{ store }}</a>{% endfor %}</div>
{% endfor %}</details>{% endif %}
<div class="actions"><button class="plain" type="button" id="qreset">Clear ticks</button></div>
</div>
<script>
(function(){
  var KEY="quickcheck", HOUR=3600e3, done={};
  try{done=JSON.parse(localStorage.getItem(KEY)||"{}")}catch(e){}
  var now=Date.now();
  Object.keys(done).forEach(function(k){ if(now-done[k]>HOUR) delete done[k]; });
  function paint(){ document.querySelectorAll(".quick a.q").forEach(function(a){ a.classList.toggle("done", !!done[a.dataset.id]); }); }
  document.querySelectorAll(".quick a.q").forEach(function(a){
    a.addEventListener("click", function(){ done[a.dataset.id]=Date.now(); localStorage.setItem(KEY, JSON.stringify(done)); paint(); });
  });
  document.getElementById("qreset").addEventListener("click", function(){ done={}; localStorage.removeItem(KEY); paint(); });
  paint();
})();
</script>
{% endif %}

<h2>Searches</h2>
{% for w in bot.config.watches %}<a href="{{ url_for('edit_watch', i=loop.index0) }}" class="card" style="display:block;color:inherit">
<div class="row"><b class="{{ '' if w.enabled else 'off' }}">{{ w.name }}</b><span class="muted" style="white-space:nowrap">{{ ('≤ $%g' % w.max_price) if w.max_price else '' }}{{ '' if w.enabled else ' · off' }}</span></div>
<div class="muted">{{ w.query }} · {{ w.sources|map('extract', sources)|join(', ') }}</div></a>
{% else %}<div class="card muted">No searches yet.</div>{% endfor %}
<div class="actions"><a class="btn" href="{{ url_for('edit_watch', i='new') }}">+ Add search</a>
{% if presets_missing %}<form method="post" action="{{ url_for('add_presets') }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}">
<button class="plain">Add {{ presets_missing }} recommended search{{ 'es' if presets_missing != 1 }} ({{ presets_updated }})</button></form>{% endif %}</div>

<h2>Product pages (restock watch)</h2>
{% for p in bot.config.product_pages %}<div class="card"><div class="row"><div style="min-width:0">
<b class="{{ '' if p.enabled else 'off' }}">{{ p.name or 'Product' }}</b>{% if p.max_price %} <span class="muted">≤ ${{ '%g' % p.max_price }}</span>{% endif %}
<div class="muted">{{ page_info[loop.index0] }}</div>
<div class="muted" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap"><a href="{{ p.url }}">{{ p.url }}</a></div></div>
<form method="post" action="{{ url_for('delete_page', i=loop.index0) }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="danger">✕</button></form></div></div>
{% endfor %}
<form method="post" action="{{ url_for('add_page') }}" class="card"><input type="hidden" name="csrf" value="{{ csrf }}">
<label>Name</label><input name="name" placeholder="Walmart – Surging Sparks bundle">
<label>Product page link</label><input name="url" type="url" required placeholder="https://www.walmart.com/ip/...">
<label>Max price (optional)</label><input name="max_price" inputmode="decimal">
<label>Check every (minutes, optional)</label><input name="every" inputmode="decimal" placeholder="Big stores: 45 (min 30)">
<div class="muted">Read-only: the bot never adds to cart or checks out. Tip: also tap the store's own “Notify me” button, and turn on Store restock emails.</div>
<div class="actions"><button>Add page</button></div></form>

<h2>Card shops (Shopify)</h2>
<div class="card">{% for s in bot.config.shopify_stores %}<div class="row" style="margin-bottom:6px"><a href="{{ s }}">{{ s }}</a>
<form method="post" action="{{ url_for('delete_store', i=loop.index0) }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="danger">✕</button></form></div>
{% else %}<div class="muted">No shops yet.</div>{% endfor %}
<form method="post" action="{{ url_for('add_store') }}"><input type="hidden" name="csrf" value="{{ csrf }}">
<label>Shop address</label><input name="url" type="url" required placeholder="https://your-card-shop.com">
<div class="actions"><button>Add shop</button></div></form></div>

<h2>Recent alerts</h2>
{% for a in alerts %}<a class="card" style="display:block;color:inherit" href="{{ a.url }}">
<div class="row"><b>{{ a.watch }}</b><span class="muted">{{ a.when }}</span></div>
<div>{{ a.title[:160] }}</div><div class="muted">{{ a.reason }} · {{ ('$%.2f' % a.price) if a.price is not none else 'no price' }} · {{ a.source }}</div></a>
{% else %}<div class="card muted">No alerts yet.</div>{% endfor %}

<h2>Settings</h2>
{% if has_setup %}<a class="card" style="display:block" href="{{ url_for('setup') }}">Change Discord, email &amp; keys ›</a>{% endif %}
{% if updater and updater.can_update %}<div class="card"><div class="row"><div>Card Bot version {{ updater.current }}
<div class="muted">{% if updater.available %}Version {{ updater.available.version }} is available (see the top of this page).{% elif updater.error %}{{ updater.error }}{% else %}Up to date. Checks every 12 hours.{% endif %}</div></div>
<form method="post" action="{{ url_for('setup_update_check') }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="plain">Check now</button></form></div></div>{% endif %}
<form method="post" action="{{ url_for('settings') }}" class="card"><input type="hidden" name="csrf" value="{{ csrf }}">
<label>Check every (minutes)</label><input name="interval" inputmode="decimal" value="{{ bot.config.interval_minutes|round(1) }}">
<div class="checks"><label><input type="checkbox" name="paused" {{ 'checked' if bot.config.paused }}> Pause the bot</label>
<label><input type="checkbox" name="all_store_restocks" {{ 'checked' if bot.config.all_store_restocks }}> Alert me about every store restock email, even if it doesn't match a search</label></div>
{% if not on.store_email %}<div class="muted">Store restock emails need your email connected{% if has_setup %} (Change Discord, email &amp; keys){% endif %}.</div>{% endif %}
<div class="actions"><button>Save</button></div></form>
<div class="actions"><form method="post" action="{{ url_for('test_alert') }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="plain">Send test alert</button></form>
<form method="post" action="{{ url_for('test_alert') }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="urgent" value="1"><button class="plain">Send urgent test</button></form>
{% if 'setup_quit' in app_endpoints %}<form method="post" action="{{ url_for('setup_quit') }}" class="inline"
 onsubmit="return confirm('Stop Card Bot? It won\'t check for cards until you open it again.')"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="danger">Quit Card Bot</button></form>{% endif %}
<form method="post" action="{{ url_for('logout') }}" class="inline"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="plain">Sign out</button></form></div>"""

EDIT = """<p><a href="{{ url_for('home') }}">‹ Back</a></p><h1>{{ 'New search' if new else w.name }}</h1>
<form method="post" class="card"><input type="hidden" name="csrf" value="{{ csrf }}">
<label>Name</label><input name="name" required value="{{ w.name }}" placeholder="Prismatic Evolutions ETB">
<label>Search words</label><input name="query" required value="{{ w.query }}" placeholder="prismatic evolutions elite trainer box">
<div class="muted">Use * on Facebook groups to get every post.</div>
<label>Title must contain (comma separated; blank = every search word; a|b = either)</label><input name="require" value="{{ w.require|join(', ') }}" placeholder="prismatic, elite trainer box">
<label>Skip if title contains (comma separated)</label><input name="exclude" value="{{ w.exclude|join(', ') }}" placeholder="empty, wtb, iso, code card">
<label>Max price ($)</label><input name="max_price" inputmode="decimal" value="{{ '%g' % w.max_price if w.max_price else '' }}">
<label>Where to look</label><div class="checks">{% for k, label in sources.items() %}
<label><input type="checkbox" name="sources" value="{{ k }}" {{ 'checked' if k in w.sources }}> {{ label }}{% if not on[k] %} <span class="muted">(not set up)</span>{% endif %}</label>{% endfor %}</div>
<div class="checks"><label><input type="checkbox" name="enabled" {{ 'checked' if w.enabled }}> On</label></div>
<div class="actions"><button>Save</button></div></form>
{% if not new %}<form method="post" action="{{ url_for('delete_watch', i=i) }}"><input type="hidden" name="csrf" value="{{ csrf }}">
<button class="danger">Delete this search</button></form>{% endif %}"""

ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="96" fill="#1d2c5e"/>
<circle cx="256" cy="256" r="170" fill="#fff"/><path d="M86 256h340" stroke="#1d2c5e" stroke-width="36"/>
<path d="M86 256a170 170 0 0 1 340 0z" fill="#e3350d"/><circle cx="256" cy="256" r="58" fill="#fff" stroke="#1d2c5e" stroke-width="32"/></svg>"""


def _split(text: str) -> list[str]:
    return [t.strip() for t in (text or "").split(",") if t.strip()]


def _price(text: str) -> float | None:
    text = (text or "").replace("$", "").replace(",", "").strip()
    try:
        return float(text) if text else None
    except ValueError:
        return None


def _ago(ts: float | None) -> str:
    if not ts:
        return "not yet"
    mins = int((time.time() - ts) // 60)
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins} min ago"
    if mins < 1440:
        return f"{mins // 60} h ago"
    return datetime.fromtimestamp(ts).strftime("%b %d")


def _secret_key(state_dir: Path) -> bytes:
    path = state_dir / "web_secret"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(secrets.token_bytes(32))
        path.chmod(0o600)
    return path.read_bytes()


def create_app(bot: Bot, password: str, extend=None) -> Flask:
    app = Flask(__name__)
    app.secret_key = _secret_key(Path(bot.config.state_file).resolve().parent)
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=90 * 86400)
    app.jinja_env.filters["extract"] = lambda key, mapping: mapping.get(key, key)

    def page(body: str, **ctx) -> str:
        ctx.setdefault("csrf", session.get("csrf", ""))
        ctx.update(bot=bot, sources=SOURCES, on=bot.enabled_sources, has_setup="setup" in app.view_functions,
                   app_endpoints=set(app.view_functions), updater=app.config.get("UPDATER"))
        return render_template_string(BASE, body=render_template_string(body, **ctx))

    @app.before_request
    def guard():
        if request.endpoint in ("login", "manifest", "icon", "static", "setup_status"):
            return None
        if not session.get("ok"):
            return redirect(url_for("login"))
        if request.method == "POST" and not hmac.compare_digest(request.form.get("csrf", ""), session.get("csrf", "")):
            abort(400)
        return None

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            time.sleep(0.5)  # slows password guessing
            if hmac.compare_digest(request.form.get("password", "").encode(), password.encode()):
                session.clear()
                session.permanent = True
                session.update(ok=True, csrf=secrets.token_urlsafe(24))
                return redirect(url_for("home"))
            from flask import flash
            flash("Wrong password.")
        return page(LOGIN)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    def home():
        alerts = bot.state.recent_alerts(30)
        for a in alerts:
            a["when"] = _ago(a["ts"])
        info = []
        for p in bot.config.product_pages:
            status = bot.page_status.get(p.url, "not checked yet")
            nxt = bot.next_page_check(p)
            when = "soon" if not nxt or nxt <= time.time() else f"in {max(1, int((nxt - time.time()) // 60))} min"
            info.append(f"{status} · every {bot.page_every(p):g} min · next {when}")
        from .runner import store_of

        quick_pages = [
            {"url": p.url, "name": p.name, "store": store_of(p.url),
             "status": bot.page_status.get(p.url, "not checked yet")}
            for p in bot.config.product_pages if p.enabled
        ]
        quick_searches = [
            {"name": w.name, "max_price": w.max_price,
             "links": [(store, url.format(q=quote_plus(w.query))) for store, url in STORE_SEARCH.items()]}
            for w in bot.config.watches
            if w.enabled and w.query.strip() != "*" and set(w.sources) - {"facebook_email"}
        ]
        from .presets import UPDATED, missing_from

        return page(HOME, alerts=alerts, last_run=_ago(bot.last_run), page_info=info,
                    quick_pages=quick_pages, quick_searches=quick_searches,
                    presets_missing=len(missing_from(bot.config.watches)), presets_updated=UPDATED)

    @app.post("/presets")
    def add_presets():
        from .presets import missing_from

        with bot.edit_lock:
            new = missing_from(bot.config.watches)
            if new:
                bot.config.watches = [*bot.config.watches, *new]
                bot.save()
        return done(f"Added {len(new)} recommended searches with max prices. Edit or turn any off below."
                    if new else "You already have all the recommended searches.")

    def done(message: str):
        from flask import flash
        flash(message)
        return redirect(url_for("home"))

    @app.route("/search/<i>", methods=["GET", "POST"])
    def edit_watch(i: str):
        new = i == "new"
        watches = bot.config.watches
        if not new and (not i.isdigit() or int(i) >= len(watches)):
            abort(404)
        current = Watch(name="", query="", enabled=True) if new else watches[int(i)]
        if request.method == "POST":
            f = request.form
            updated = Watch(
                name=f.get("name", "").strip() or "Search", query=f.get("query", "").strip() or "*",
                require=_split(f.get("require", "")), exclude=_split(f.get("exclude", "")),
                max_price=_price(f.get("max_price", "")),
                sources=[s for s in f.getlist("sources") if s in SOURCES] or list(SOURCES),
                enabled="enabled" in f,
            )
            with bot.edit_lock:
                new_list = list(bot.config.watches)
                if new:
                    new_list.append(updated)
                else:
                    new_list[int(i)] = updated
                bot.config.watches = new_list
                bot.save()
            return done(f"Saved “{updated.name}”. New searches record what's listed now, then alert on changes.")
        return page(EDIT, w=current, new=new, i=i)

    @app.post("/search/<int:i>/delete")
    def delete_watch(i: int):
        with bot.edit_lock:
            new_list = list(bot.config.watches)
            if i < len(new_list):
                gone = new_list.pop(i)
                bot.config.watches = new_list
                bot.save()
                return done(f"Deleted “{gone.name}”.")
        return redirect(url_for("home"))

    @app.post("/pages")
    def add_page():
        url = request.form.get("url", "").strip()
        if not url.startswith(("http://", "https://")):
            return done("That link doesn't look right.")
        with bot.edit_lock:
            bot.config.product_pages = [*bot.config.product_pages, ProductPage(
                url=url, name=request.form.get("name", "").strip() or None,
                max_price=_price(request.form.get("max_price", "")),
                every_minutes=_price(request.form.get("every", "")))]
            bot.save()
        return done("Page added. Tip: if alerts never come, the site may be blocking the bot (see the ⚠ notes).")

    @app.post("/pages/<int:i>/delete")
    def delete_page(i: int):
        with bot.edit_lock:
            pages = list(bot.config.product_pages)
            if i < len(pages):
                pages.pop(i)
                bot.config.product_pages = pages
                bot.save()
        return done("Page removed.")

    @app.post("/stores")
    def add_store():
        url = request.form.get("url", "").strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            return done("That address doesn't look right.")
        with bot.edit_lock:
            if url not in bot.config.shopify_stores:
                bot.config.shopify_stores = [*bot.config.shopify_stores, url]
                bot.save()
        return done("Shop added.")

    @app.post("/stores/<int:i>/delete")
    def delete_store(i: int):
        with bot.edit_lock:
            stores = list(bot.config.shopify_stores)
            if i < len(stores):
                stores.pop(i)
                bot.config.shopify_stores = stores
                bot.save()
        return done("Shop removed.")

    @app.post("/settings")
    def settings():
        interval = _price(request.form.get("interval", ""))
        with bot.edit_lock:
            if interval:
                bot.config.interval_minutes = max(2.0, interval)  # faster than this just gets you blocked
            bot.config.paused = "paused" in request.form
            bot.config.all_store_restocks = "all_store_restocks" in request.form
            bot.save()
        bot._wake.set()  # apply the new interval now
        return done("Paused." if bot.config.paused else "Settings saved.")

    @app.post("/check")
    def check_now():
        bot.check_now()
        return done("Checking now. Refresh in a minute.")

    @app.post("/test-alert")
    def test_alert():
        if request.form.get("urgent"):
            bot.notifier.send(Listing(source="test", id="test", title="Urgent test from Card Bot: this is how restocks arrive",
                                      url=request.host_url, price=None, in_stock=True), "restock", "Test")
            return done("Urgent test sent. If it didn't sound or pop up, check the ntfy app's notification settings.")
        bot.notifier.send(Listing(source="test", id="test", title="Test alert from Card Bot",
                                  url=request.host_url, price=None, in_stock=True), "new", "Test")
        return done("Test alert sent. Check Discord or the ntfy app.")

    add_icon_routes(app)
    if extend:
        extend(app)  # e.g. the Windows app's setup wizard
    return app


def add_icon_routes(app: Flask) -> None:
    @app.get("/manifest.webmanifest")
    def manifest():
        return {"name": "Card Bot", "short_name": "Card Bot", "start_url": "/", "display": "standalone",
                "background_color": "#1d2c5e", "theme_color": "#1d2c5e",
                "icons": [{"src": url_for("icon"), "sizes": "any", "type": "image/svg+xml", "purpose": "any"}]}

    @app.get("/icon.svg")
    def icon():
        return ICON, 200, {"Content-Type": "image/svg+xml", "Cache-Control": "max-age=86400"}


def secret_key(state_dir: Path) -> bytes:
    return _secret_key(state_dir)


def serve(bot: Bot, host: str = "0.0.0.0", port: int = 8080) -> None:
    import threading

    from waitress import serve as waitress_serve

    password = os.environ.get("WEB_PASSWORD", "")
    if len(password) < 8:
        raise SystemExit("Set WEB_PASSWORD (8+ characters) in .env to use the phone app.")
    threading.Thread(target=bot.run_forever, name="bot", daemon=True).start()
    waitress_serve(create_app(bot, password), host=host, port=port, threads=4)
