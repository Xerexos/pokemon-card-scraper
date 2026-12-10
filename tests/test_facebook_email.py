from email.message import EmailMessage

from pokemon_card_scraper.monitor.config import Config, Watch
from pokemon_card_scraper.monitor.runner import Bot, matches
from pokemon_card_scraper.monitor.sources.facebook_email import FacebookEmailSource, parse_message


def make_email(subject, text=None, html=None, msg_id="<1@facebookmail.com>"):
    msg = EmailMessage()
    msg["From"] = "Facebook <notification@facebookmail.com>"
    msg["Subject"] = subject
    msg["Message-ID"] = msg_id
    if text is not None:
        msg.set_content(text)
    if html is not None:
        if text is None:
            msg.set_content(html, subtype="html")
        else:
            msg.add_alternative(html, subtype="html")
    return msg


PLAIN = make_email(
    "Ash Ketchum posted in Pokémon TCG Deals",
    "Ash Ketchum posted in Pokémon TCG Deals\n\n"
    "Prismatic Evolutions ETB sealed, $65 shipped or local pickup\n\n"
    "https://www.facebook.com/groups/123456/permalink/789/\n\n"
    "Unsubscribe\nThis message was sent to you@example.com.\n",
)


def test_parse_plain_email():
    item = parse_message(PLAIN)
    assert item.price == 65.0
    assert item.seller == "Pokémon TCG Deals"
    assert item.url == "https://www.facebook.com/groups/123456/permalink/789/"
    assert "Prismatic Evolutions ETB sealed" in item.title
    assert "unsubscribe" not in item.title.lower()


def test_parse_html_only_email():
    msg = make_email("New post in Card Collectors",
                     html='<html><style>p{}</style><p>Misty: Surging Sparks booster box <b>$1,150</b> case</p>'
                          '<a href="https://www.facebook.com/groups/42/posts/9">View</a></html>')
    item = parse_message(msg)
    assert item.price == 1150.0 and item.seller == "Card Collectors"
    assert "Surging Sparks booster box" in item.title


class FakeIMAP:
    def __init__(self, messages):
        self.messages = messages  # uid -> EmailMessage
        self.readonly = None
        self.commands = []

    def login(self, user, password):
        pass

    def select(self, folder, readonly=False):
        self.readonly = readonly
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        self.commands.append((cmd, args))
        if cmd == "SEARCH":
            return "OK", [" ".join(str(u) for u in self.messages).encode()]
        uid = int(args[0])
        return "OK", [(b"1 (BODY[] {n})", self.messages[uid].as_bytes()), b")"]

    def logout(self):
        pass


def test_source_reads_only_new_mail_and_never_marks_read():
    box = {5: PLAIN}
    imap = FakeIMAP(box)
    src = FacebookEmailSource("imap.test", "u", "p", connect=lambda host: imap)
    assert len(src.search("x")) == 1
    assert imap.readonly is True
    assert all("PEEK" in a[1] for c, a in imap.commands if c == "FETCH")
    src.reset()
    assert src.search("x") == []  # uid 5 already read
    box[6] = make_email("Brock posted in Pokémon TCG Deals", "ETB for $60", msg_id="<2@x>")
    src.reset()
    assert [i.id for i in src.search("x")] == ["<2@x>"]


def test_group_filter():
    src = FacebookEmailSource("imap.test", "u", "p", group_names=["other group"],
                              connect=lambda host: FakeIMAP({1: PLAIN}))
    assert src.search("x") == []


def test_watch_rules_on_posts():
    item = parse_message(PLAIN)
    assert matches(item, Watch(name="w", query="etb", require=["etb"], max_price=70))
    assert not matches(item, Watch(name="w", query="etb", max_price=50))
    assert matches(item, Watch(name="w", query="*"))
    wtb = parse_message(make_email("Gary posted in Pokémon TCG Deals", "WTB ETB under $50"))
    assert not matches(wtb, Watch(name="w", query="etb", exclude=["wtb"]))


def test_bot_alerts_on_new_post(tmp_path):
    box = {1: PLAIN}
    conf = Config(watches=[Watch(name="FB", query="etb", sources=["facebook_email"])], product_pages=[],
                  shopify_stores=[], state_file=str(tmp_path / "s.db"))
    sent = []

    class Collect:
        def send(self, item, reason, watch):
            sent.append((item.id, reason, watch))

    bot = Bot(conf, notifier=Collect())
    bot.sources["facebook_email"] = [FacebookEmailSource("h", "u", "p", connect=lambda h: FakeIMAP(box))]
    bot.run_once()  # first check only records
    box[2] = make_email("Brock posted in Pokémon TCG Deals", "Selling ETB $55", msg_id="<new@x>")
    bot.run_once()
    assert sent == [("<new@x>", "new", "FB")]


def test_from_query_for_several_senders():
    from pokemon_card_scraper.monitor.sources.facebook_email import from_query
    assert from_query(["a.com"]) == 'FROM "a.com"'
    assert from_query(["a.com", "b.com", "c.com"]) == 'OR FROM "a.com" (OR FROM "b.com" (FROM "c.com"))'


def test_store_restock_email():
    msg = make_email("It's back! Pokémon Prismatic Evolutions Booster Bundle",
                     "Good news! An item you wanted is back in stock.\n"
                     "Pokémon Trading Card Game: Scarlet & Violet Prismatic Evolutions Booster Bundle $26.99\n"
                     "https://www.target.com/p/pokemon-prismatic-evolutions-booster-bundle/-/A-93954446\n"
                     "https://www.target.com/unsubscribe?x=1\n")
    msg.replace_header("From", "Target <guest@em.target.com>")
    item = parse_message(msg, "store_email")
    assert item.source == "store_email" and item.seller == "target.com"
    assert item.price == 26.99 and item.url.endswith("A-93954446")
    assert matches(item, Watch(name="w", query="prismatic", require=["prismatic", "booster bundle"]))


def test_drawing_alerts(tmp_path):
    from pokemon_card_scraper.monitor.runner import drawing_kind
    from pokemon_card_scraper.monitor.models import Listing

    def mail(subject, body=""):
        return Listing(source="store_email", id=subject, title=f"{subject} — {body}", url="https://www.target.com/x",
                       price=None, in_stock=True, seller="target.com")

    assert drawing_kind(mail("Enter now: Pokémon TCG drawing is open", "Entries close Friday at 10am CT")) == "drawing open"
    assert drawing_kind(mail("You've been selected!", "You won the Pokémon drawing. Buy within 48 hours.")) == "drawing won"
    assert drawing_kind(mail("Drawing results", "Unfortunately you were not selected this time.")) is None
    assert drawing_kind(mail("Weekly deals on toys", "Save 20% on Pokémon plush")) is None

    box = {1: make_email("Enter the Pokémon drawing now", "The Target drawing is open. One entry per guest.\n"
                         "https://www.target.com/drawing", msg_id="<d1@x>"),
           2: make_email("Your order shipped", "Tracking inside", msg_id="<o1@x>")}
    for m in box.values():
        m.replace_header("From", "Target <guest@em.target.com>")
    conf = Config(watches=[], product_pages=[], shopify_stores=[], state_file=str(tmp_path / "s.db"))
    sent = []

    class Collect:
        def send(self, item, reason, watch):
            sent.append((reason, watch, item.url))

    bot = Bot(conf, notifier=Collect())
    bot.sources["store_email"] = [FacebookEmailSource("h", "u", "p", name="store_email", from_contains=["target.com"],
                                                      connect=lambda h: FakeIMAP(box))]
    bot.run_once()
    bot.run_once()  # same email: no repeat
    assert sent == [("drawing open", "Target drawing", "https://www.target.com/drawing")]


def test_all_store_restocks_switch(tmp_path):
    from pokemon_card_scraper.monitor.runner import is_restock_email
    from pokemon_card_scraper.monitor.models import Listing

    def lst(subject):
        return Listing(source="store_email", id=subject, title=subject, url="u", price=None, in_stock=True)

    assert is_restock_email(lst("It's back! Pokémon Surging Sparks Booster Bundle"))
    assert is_restock_email(lst("Good news: an item you wanted is back in stock"))
    assert not is_restock_email(lst("Sorry, Pokémon ETB is sold out"))
    assert not is_restock_email(lst("Enter the Pokémon drawing now — entries open"))
    assert not is_restock_email(lst("Your order has shipped"))

    def target(subject, body, mid):
        m = make_email(subject, body, msg_id=mid)
        m.replace_header("From", "Target <guest@em.target.com>")
        return m

    box = {1: target("It's back: Pokémon Mini Tin", "Back in stock now $9.99 https://www.target.com/p/a", "<old@x>")}
    conf = Config(watches=[Watch(name="Surging Sparks BB", query="surging sparks", require=["surging sparks"],
                                 sources=["store_email"])],
                  product_pages=[], shopify_stores=[], state_file=str(tmp_path / "s.db"), all_store_restocks=True)
    sent = []

    class Collect:
        def send(self, item, reason, watch):
            sent.append((reason, watch, item.title.split(" — ")[0]))

    bot = Bot(conf, notifier=Collect())
    bot.sources["store_email"] = [FacebookEmailSource("h", "u", "p", name="store_email", from_contains=["target.com"],
                                                      connect=lambda h: FakeIMAP(box))]
    bot.run_once()  # first check: records the email already there
    assert sent == []
    box[2] = target("It's back: Pokémon 30th Celebration ex Box", "Now available $21.99", "<a@x>")
    box[3] = target("It's back: Surging Sparks Booster Bundle", "Back in stock $26.94", "<b@x>")
    bot.run_once()
    assert ("restock", "Target restock email", "It's back: Pokémon 30th Celebration ex Box") in sent
    # the Surging Sparks email matched a search, so it alerts once through that search, not twice
    assert [s for s in sent if "Surging" in s[2]] == [("new", "Surging Sparks BB", "It's back: Surging Sparks Booster Bundle")]

    conf.all_store_restocks = False
    box[4] = target("It's back: Journey Together ETB", "Back in stock", "<c@x>")
    bot.run_once()
    assert not any("Journey" in s[2] for s in sent)


def test_switch_saved_from_dashboard(tmp_path):
    import re
    import yaml
    from test_web import login, make as make_web

    bot, client = make_web(tmp_path)
    csrf = login(client)
    client.post("/settings", data={"csrf": csrf, "interval": "10", "all_store_restocks": "on"})
    assert bot.config.all_store_restocks
    assert yaml.safe_load((tmp_path / "watches.yaml").read_text())["all_store_restocks"] is True
    assert re.search(r'name="all_store_restocks" checked', client.get("/").get_data(as_text=True))
