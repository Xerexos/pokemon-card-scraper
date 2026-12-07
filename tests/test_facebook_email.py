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
