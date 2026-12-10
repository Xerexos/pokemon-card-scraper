import hashlib
import io
import re
import zipfile

import pytest

from pokemon_card_scraper import updater as up


class Resp:
    def __init__(self, status=200, json=None, content=b""):
        self.status_code, self._json, self.content = status, json, content

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))


class FakeGitHub:
    def __init__(self, release=None, status=200, files=None):
        self.release, self.status, self.files, self.calls = release, status, files or {}, []

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers))
        if url.endswith("/releases/latest"):
            return Resp(self.status, self.release)
        return Resp(content=self.files[url])


def release(tag, name, data, digest=True):
    asset = {"name": name, "url": f"https://api.github.com/assets/{name}", "size": len(data)}
    if digest:
        asset["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
    return {"tag_name": tag, "html_url": "https://github.com/x/y/releases/tag/" + tag, "assets": [asset]}


def make(tmp_path, gh, monkeypatch, system="windows", current="0.3.0", token="tok"):
    monkeypatch.setattr(up, "asset_name", lambda: {"windows": "CardBot.exe", "mac": "CardBot-mac.zip"}[system])
    exe = tmp_path / ("CardBot.exe" if system == "windows" else "CardBot")
    exe.write_bytes(b"old")
    return up.Updater(token=lambda: token, repo="Xerexos/pokemon-card-scraper", current=current,
                      session=gh, executable=str(exe), frozen=True)


def test_versions():
    assert up.version_tuple("v0.10.0") > up.version_tuple("0.9.9")
    assert up.version_tuple("v0.3.0") == up.version_tuple("0.3.0")


def test_finds_newer_release_and_sends_token(tmp_path, monkeypatch):
    gh = FakeGitHub(release("v0.4.0", "CardBot.exe", b"new exe"))
    u = make(tmp_path, gh, monkeypatch)
    found = u.check()
    assert found.version == "0.4.0" and gh.calls[0][1]["Authorization"] == "Bearer tok"
    assert make(tmp_path, FakeGitHub(release("v0.3.0", "CardBot.exe", b"x")), monkeypatch).check() is None


def test_private_repo_without_token_explains(tmp_path, monkeypatch):
    u = make(tmp_path, FakeGitHub(status=404), monkeypatch, token="")
    assert u.check() is None and "private" in u.error
    assert "Authorization" not in u.http.calls[0][1]


def test_download_checks_fingerprint(tmp_path, monkeypatch):
    data = b"new exe"
    rel = release("v0.4.0", "CardBot.exe", data)
    gh = FakeGitHub(rel, files={rel["assets"][0]["url"]: data})
    u = make(tmp_path, gh, monkeypatch)
    u.check()
    new = u.download()
    assert new.name == "CardBot.new.exe" and new.read_bytes() == data
    assert gh.calls[-1][1]["Accept"] == "application/octet-stream"

    gh.files[rel["assets"][0]["url"]] = b"tampered"
    with pytest.raises(RuntimeError, match="fingerprint"):
        u.download()


def test_mac_zip_and_swap(tmp_path, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Card Bot/CardBot", b"new mac binary")
        zf.writestr("Card Bot/Card Bot.command", b"#!/bin/bash")
    data = buf.getvalue()
    rel = release("v0.4.0", "CardBot-mac.zip", data)
    u = make(tmp_path, FakeGitHub(rel, files={rel["assets"][0]["url"]: data}), monkeypatch, system="mac")
    u.check()
    assert u.download().read_bytes() == b"new mac binary"
    execs = []
    monkeypatch.setattr(up.os, "name", "posix")
    monkeypatch.setattr(up.os, "execv", lambda path, args: execs.append(args))
    u.relaunch()
    assert (tmp_path / "CardBot").read_bytes() == b"new mac binary" and execs[0][-1] == "--no-browser"


def test_windows_helper_script(tmp_path, monkeypatch):
    u = make(tmp_path, FakeGitHub(), monkeypatch)
    u.prepared = tmp_path / "CardBot.new.exe"
    script = u.windows_script()
    assert f'move /Y "{u.prepared}" "{u.executable}"' in script
    assert f'start "Card Bot" "{u.executable}" --no-browser' in script and script.endswith('del "%~f0"\r\n')


def test_not_offered_when_running_from_source():
    assert not up.Updater(repo="x/y", frozen=False).can_update
    assert not up.Updater(repo=None, frozen=True).can_update


def test_dashboard_banner_and_install(tmp_path, monkeypatch):
    from pokemon_card_scraper import desktop
    from pokemon_card_scraper.monitor.config import Config
    from pokemon_card_scraper.monitor.runner import Bot
    from pokemon_card_scraper.monitor.web import create_app

    data = b"new exe"
    rel = release("v0.4.0", "CardBot.exe", data)
    u = make(tmp_path, FakeGitHub(rel, files={rel["assets"][0]["url"]: data}), monkeypatch)
    u.check()
    ready = []
    conf = Config(watches=[], product_pages=[], shopify_stores=[], state_file=str(tmp_path / "data" / "s.db"),
                  watches_file=str(tmp_path / "data" / "w.yaml"))
    app = create_app(Bot(conf), "password123", extend=lambda a: desktop.add_setup_routes(
        a, tmp_path, lambda: None, 8080, updater=u, on_update_ready=lambda: ready.append(1)))
    app.config["TESTING"] = True
    client = app.test_client()
    client.post("/login", data={"password": "password123"})
    page = client.get("/").get_data(as_text=True)
    assert "Update available: version 0.4.0" in page and "Card Bot version 0.3.0" in page
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    assert "Updating Card Bot" in client.post("/setup/update", data={"csrf": csrf}).get_data(as_text=True)
    for _ in range(50):
        if ready:
            break
        import time
        time.sleep(0.05)
    assert ready == [1] and u.status == "ready" and u.prepared.read_bytes() == data
