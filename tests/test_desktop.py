import imaplib
import re

import yaml

from pokemon_card_scraper import desktop
from pokemon_card_scraper.monitor import config as cfg


def setup_client(tmp_path, finished):
    app = desktop.create_setup_app(tmp_path, lambda: finished.append(True), 8080)
    app.config["TESTING"] = True
    return app.test_client()


def csrf_of(page):
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def test_first_run_only_shows_setup(tmp_path):
    client = setup_client(tmp_path, [])
    assert client.get("/").headers["Location"].endswith("/setup")
    page = client.get("/setup").get_data(as_text=True)
    assert "Card Bot setup" in page and "Copy Webhook URL" in page
    assert client.get("/setup/status").json == {"running": False}


def test_finish_writes_settings(tmp_path, monkeypatch):
    finished = []
    client = setup_client(tmp_path, finished)
    page = client.get("/setup").get_data(as_text=True)
    topic = re.search(r'name="topic" value="([^"]+)"', page).group(1)
    r = client.post("/setup", data={
        "csrf": csrf_of(page), "discord_webhook": "https://discord.com/api/webhooks/1/abc", "discord_here": "on",
        "provider": "gmail", "email": "me@gmail.com", "app_password": "abcd efgh ijkl mnop",
        "use_ntfy": "on", "topic": topic, "search_name": "Prismatic Evolutions Elite Trainer Box",
        "search_price": "$60", "web_password": "pass: #word123", "ebay_id": "", "bestbuy_key": "bb1"})
    assert "All set" in r.get_data(as_text=True) and finished == [True]

    env = desktop.read_env(tmp_path / ".env")
    assert env["EMAIL_IMAP_HOST"] == "imap.gmail.com" and env["EMAIL_APP_PASSWORD"] == "abcdefghijklmnop"
    assert env["DISCORD_URGENT_MENTION"] == "@here" and env["NTFY_TOPIC"] == topic
    assert env["WEB_PASSWORD"] == "pass: #word123" and env["BESTBUY_API_KEY"] == "bb1"
    assert "EBAY_CLIENT_ID" not in env

    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("WATCHES_FILE", str(tmp_path / "data" / "watches.yaml"))
    conf = cfg.load(tmp_path / "config.yaml")
    assert conf.alerts["discord_webhook"] == "https://discord.com/api/webhooks/1/abc"
    assert conf.facebook_email["password"] == "abcdefghijklmnop" and conf.ebay["client_id"] is None
    assert conf.watches[0].name == "Prismatic Evolutions Elite Trainer Box" and conf.watches[0].max_price == 60


def test_validation_messages(tmp_path):
    client = setup_client(tmp_path, [])
    csrf = csrf_of(client.get("/setup").get_data(as_text=True))
    bad = client.post("/setup", data={"csrf": csrf, "discord_webhook": "https://example.com/x", "web_password": "longenough"})
    assert "look right (step 1)" in bad.get_data(as_text=True)
    half = client.post("/setup", data={"csrf": csrf, "provider": "gmail", "email": "me@gmail.com", "web_password": "longenough"})
    assert "fill in the address and the app password" in half.get_data(as_text=True)
    short = client.post("/setup", data={"csrf": csrf, "web_password": "short"})
    assert "at least 8" in short.get_data(as_text=True)
    assert not (tmp_path / ".env").exists()
    assert "out of date" in client.post("/setup", data={"web_password": "longenough"}).get_data(as_text=True)


def test_blank_fields_keep_saved_values(tmp_path):
    desktop.write_env(tmp_path / ".env", {"WEB_PASSWORD": "oldpassword", "EMAIL_IMAP_HOST": "imap.gmail.com",
                                          "EMAIL_USERNAME": "me@gmail.com", "EMAIL_APP_PASSWORD": "secret1",
                                          "DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/9/z"})
    client = setup_client(tmp_path, [])
    page = client.get("/setup").get_data(as_text=True)
    assert "secret1" not in page and "Saved ✓" in page and "Connected ✓" in page
    client.post("/setup", data={"csrf": csrf_of(page), "provider": "gmail", "email": "me@gmail.com",
                                "web_password": "oldpassword"})
    env = desktop.read_env(tmp_path / ".env")
    assert env["EMAIL_APP_PASSWORD"] == "secret1" and env["DISCORD_WEBHOOK_URL"].endswith("/9/z")


def test_email_test_messages():
    class Fake:
        def __init__(self, host, timeout=None):
            pass

        def login(self, u, p):
            if p != "good":
                raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")

        def select(self, *a, **k):
            return "OK", [b"1"]

        def uid(self, *a):
            return "OK", [b"1 2 3"]

        def logout(self):
            pass

    ok, msg = desktop.test_email("imap.gmail.com", "me@gmail.com", "good", connect=Fake)
    assert ok and "Found 3 Facebook emails" in msg
    ok, msg = desktop.test_email("imap.gmail.com", "me@gmail.com", "bad", connect=Fake)
    assert not ok and "app password" in msg
    assert not desktop.test_discord("https://example.com/hook")[0]


def test_first_search_appends(tmp_path):
    desktop.add_first_search(tmp_path, "Surging Sparks Booster Box", 150.0)
    desktop.add_first_search(tmp_path, "Journey Together ETB", None)
    data = yaml.safe_load((tmp_path / "data" / "watches.yaml").read_text())
    assert [w["name"] for w in data["watches"]] == ["Surging Sparks Booster Box", "Journey Together ETB"]
    assert data["watches"][0]["query"] == "surging sparks booster box"


def test_readable_password():
    pw = desktop.readable_password()
    assert re.fullmatch(r"[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}", pw) and not set(pw) & set("01loi")


def test_mac_autostart_plist(tmp_path, monkeypatch):
    import plistlib
    monkeypatch.setattr(desktop, "_system", lambda: "mac")
    monkeypatch.setattr(desktop.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("CARDBOT_HOME", str(tmp_path / "home"))
    assert "log in to your Mac" in desktop.autostart_label()
    desktop.set_autostart(True)
    plist = plistlib.loads((tmp_path / "Library" / "LaunchAgents" / "com.cardbot.app.plist").read_bytes())
    assert plist["RunAtLoad"] and plist["ProgramArguments"][-1] == "--no-browser"
    desktop.set_autostart(False)
    assert not (tmp_path / "Library" / "LaunchAgents" / "com.cardbot.app.plist").exists()


def test_windows_autostart_file(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "_system", lambda: "windows")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(desktop.sys, "frozen", True, raising=False)
    monkeypatch.setattr(desktop.sys, "executable", r"C:\Program Files\Card Bot\CardBot.exe")
    desktop.set_autostart(True)
    data = desktop.startup_file().read_bytes()
    assert data == b'@echo off\r\nstart "Card Bot" /min "C:\\Program Files\\Card Bot\\CardBot.exe" --no-browser\r\n'


def test_quit_button(tmp_path):
    from pokemon_card_scraper.monitor.config import Config
    from pokemon_card_scraper.monitor.runner import Bot
    from pokemon_card_scraper.monitor.web import create_app

    conf = Config(watches=[], product_pages=[], shopify_stores=[], state_file=str(tmp_path / "data" / "s.db"),
                  watches_file=str(tmp_path / "data" / "w.yaml"))
    quits = []
    app = create_app(Bot(conf), "password123", extend=lambda a: desktop.add_setup_routes(
        a, tmp_path, lambda: None, 8080, on_quit=lambda: quits.append(1)))
    app.config["TESTING"] = True
    client = app.test_client()
    assert client.post("/setup/quit").status_code == 302 and not quits  # not signed in
    client.post("/login", data={"password": "password123"})
    page = client.get("/").get_data(as_text=True)
    assert "Quit Card Bot" in page and "Change Discord, email" in page
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert "Card Bot stopped" in client.post("/setup/quit", data={"csrf": csrf}).get_data(as_text=True)
    assert quits == [1]
