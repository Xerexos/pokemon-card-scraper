from pokemon_card_scraper.monitor.models import Listing
from pokemon_card_scraper.monitor.notify import Notifier, is_urgent


def item(source):
    return Listing(source=source, id="1", title="ETB", url="https://x/1", price=50.0, in_stock=True)


def capture(notifier):
    sent = []
    notifier._post = lambda url, **kw: sent.append((url, kw))
    return sent


def test_what_counts_as_urgent():
    assert is_urgent(item("page:target.com"), "restock")
    assert is_urgent(item("page:target.com"), "in stock")
    assert is_urgent(item("bestbuy"), "new")
    assert is_urgent(item("shopify:shop.test"), "new")
    assert is_urgent(item("store_email"), "new")
    assert not is_urgent(item("ebay"), "new")
    assert not is_urgent(item("facebook_email"), "new")
    assert not is_urgent(item("bestbuy"), "price drop")


def test_ntfy_priority_and_discord_mention():
    n = Notifier("https://discord.test/hook", "topic", discord_urgent_mention="@here")
    sent = capture(n)
    n.send(item("page:target.com"), "restock", "Target ETB")
    discord, ntfy = sent
    assert discord[1]["json"]["content"] == "@here"
    msg = ntfy[1]["json"]
    assert ntfy[0] == "https://ntfy.sh/" and msg["topic"] == "topic"
    assert msg["priority"] == 5 and msg["tags"] == ["rotating_light"] and msg["click"] == "https://x/1"
    assert msg["title"].startswith("🚨 ")

    sent.clear()
    n.send(item("ebay"), "new", "ETB")
    discord, ntfy = sent
    assert "content" not in discord[1]["json"]
    assert ntfy[1]["json"]["priority"] == 3


def test_urgent_can_be_turned_off():
    n = Notifier(None, "topic", urgent_restocks=False)
    sent = capture(n)
    n.send(item("page:target.com"), "restock", "Target ETB")
    assert sent[0][1]["json"]["priority"] == 3


def test_drawing_alerts_are_urgent():
    assert is_urgent(item("drawing"), "drawing open") and is_urgent(item("drawing"), "drawing won")
