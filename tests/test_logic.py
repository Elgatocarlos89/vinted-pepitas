"""Tests offline con un Vinted simulado: python tests/test_logic.py"""
import os, sys, tempfile, random, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import httpx
from app.config import load_config
from app.db import DB
from app.runner import Engine
from app.parse import parse_item
from app.normalize import Matcher
from app.notifier import Notifier


def raw(i, title, price, status="Très bon état"):
    return {"id": i, "title": title, "price": {"amount": str(price), "currency_code": "EUR"},
            "total_item_price": {"amount": f"{price + 0.7 + price * 0.05:.2f}", "currency_code": "EUR"},
            "status": status, "brand_title": "Nintendo", "size_title": "", "url": f"/items/{i}-x",
            "photo": {"url": "http://img"}, "favourite_count": 3, "user": {"login": "bob", "feedback_reputation": 0.96}}


class FakeClient:
    def __init__(self):
        self.catalog = []
    def search(self, niche, page=1, use_price_filter=True):
        items = [r for r in self.catalog if niche["search_text"].split()[0] in r["title"].lower()]
        items = sorted(items, key=lambda r: -r["id"])
        if use_price_filter and niche.get("max_price"):
            items = [r for r in items if float(r["price"]["amount"]) <= niche["max_price"]]
        return items[(page - 1) * 96: page * 96]
    def description(self, _id):
        return "Fonctionne parfaitement"


class FakeLLM:
    available = True
    def __init__(self, verdict): self.verdict = verdict
    def check_item(self, niche, item, model, desc=""):
        return dict(self.verdict, model=model or "gb_color")


class Capture:
    def __init__(self): self.deals, self.texts = [], []
    def deal(self, *a): self.deals.append(a)
    def text(self, m): self.texts.append(m)


def make(verdict=None):
    d = tempfile.mkdtemp()
    os.environ.pop("CONFIG_YAML", None)
    os.environ["CONFIG_PATH"] = os.path.join(d, "config.yaml")
    os.environ["DB_PATH"] = os.path.join(d, "t.db")
    cfg = load_config()
    fc, cap = FakeClient(), Capture()
    llm = FakeLLM(verdict or {"suspected_fake": False, "is_accessory": False, "has_defects": False,
                              "model_mismatch": False, "confidence": 0.9, "reason": "ok"})
    e = Engine(cfg, client=fc, db=DB(cfg["env"]["db_path"]), llm=llm, notifier=cap)
    return cfg, fc, cap, llm, e


def seed(fc):
    random.seed(1)
    for i in range(1, 41):
        fc.catalog.append(raw(i, f"Game Boy Color violet {i}", random.choice([55, 58, 60, 62, 65, 68, 70])))
    fc.catalog.append(raw(99, "Coque game boy color", 5))


def test_parse_and_match():
    it = parse_item(raw(1, "Console GameBoy Advance SP rouge", 50), "https://www.vinted.fr")
    assert it["price"] == 50 and it["cond"] == "used" and it["url"].startswith("https://www.vinted.fr/items/1")
    cfg = load_config(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config.example.yaml"))
    m = Matcher(cfg["niches"][0])
    assert m.match("Console GameBoy Advance SP rouge") == "gba_sp"
    assert m.match("Game boy advance") == "gba"
    assert m.match("Nintendo GBC jaune") == "gb_color"
    assert m.is_excluded("Coque pour game boy color")
    m2 = Matcher(cfg["niches"][1])
    assert m2.match("Olympus MJU II noir") == "mju_ii"
    assert m2.match("Olympus mju-ii zoom 80") == "mju_zoom"


def test_full_flow():
    cfg, fc, cap, llm, e = make()
    seed(fc)
    n = cfg["niches"][0]
    e.warmup()
    assert not cap.deals
    fc.catalog += [raw(200, "Game Boy Color jaune", 30), raw(201, "Game Boy Color bleu", 60), raw(202, "Coque game boy color", 2)]
    e.poll(n)
    assert [d[1]["id"] for d in cap.deals] == [200]
    assert cap.deals[0][4]["margin"] >= 0.30
    e.poll(n)
    assert len(cap.deals) == 1
    fc.catalog = [r for r in fc.catalog if r["id"] != 201] + [raw(201, "Game Boy Color bleu", 28)]
    e.poll(n)
    assert [d[1]["id"] for d in cap.deals] == [200, 201]


def test_gone_detection():
    cfg, fc, cap, llm, e = make()
    seed(fc)
    n = cfg["niches"][0]
    e.ref_crawl(n)
    fc.catalog = [r for r in fc.catalog if r["id"] > 10]
    e.ref_crawl(n); e.ref_crawl(n)
    assert e.db.c.execute("SELECT COUNT(*) FROM listings WHERE gone_at IS NOT NULL").fetchone()[0] == 10


def test_llm_blocks_fake():
    cfg, fc, cap, llm, e = make({"suspected_fake": True, "reason": "réplica"})
    seed(fc)
    n = cfg["niches"][0]
    e.warmup()
    fc.catalog.append(raw(300, "Game Boy Color", 25))
    e.poll(n)
    assert not cap.deals and e.db.get(n["name"], 300)["flagged"] == "suspected_fake"


def test_run_once_persists():
    cfg, fc, cap, llm, e = make()
    seed(fc)
    e.run_once(0)
    assert not cap.deals
    fc.catalog.append(raw(500, "Game Boy Color", 28))
    e2 = Engine(cfg, client=fc, db=DB(cfg["env"]["db_path"]), llm=llm, notifier=cap)
    e2.run_once(0)
    assert [d[1]["id"] for d in cap.deals] == [500]


def test_notifier_channels():
    os.environ.update(NTFY_TOPIC="t123", DISCORD_WEBHOOK_URL="https://discord.test/wh")
    sent = []
    def h(req):
        sent.append((str(req.url), json.loads(req.content)))
        return httpx.Response(200)
    n = Notifier({"env": {"dry_run": False, "telegram_token": "", "telegram_chat": ""}})
    n.http = httpx.Client(transport=httpx.MockTransport(h))
    item = {"currency": "EUR", "price": 30, "title": "Game Boy Color", "status_raw": "Très bon état", "cond": "used",
            "brand": "Nintendo", "size": "", "fav": 3, "seller": "bob", "seller_rating": 4.8,
            "url": "https://www.vinted.fr/items/1", "photo": "http://img"}
    n.deal("gameboy", item, "gb_color", {"p50": 62, "p25": 58, "n": 40, "source": "anuncios"},
           {"margin": 0.58, "cost": 36.2, "resale": 57.04, "profit": 20.84}, {"confidence": 0.9, "reason": "ok"})
    assert n.channels == ["ntfy", "discord"]
    assert sent[0][0] == "https://ntfy.sh/" and sent[0][1]["topic"] == "t123" and sent[0][1]["click"] == item["url"]
    assert sent[1][1]["embeds"][0]["url"] == item["url"]
    os.environ.pop("NTFY_TOPIC"); os.environ.pop("DISCORD_WEBHOOK_URL")



def test_email_and_digest():
    os.environ.update(NTFY_TOPIC="t123", NOTIFY_EMAIL="x@proton.me", EMAIL_MODE="digest")
    sent = []
    def h(req):
        sent.append(json.loads(req.content)); return httpx.Response(200)
    cfg, fc, cap, llm, e = make()
    n = Notifier(cfg); n.http = httpx.Client(transport=httpx.MockTransport(h))
    e.notify = n
    seed(fc); e.warmup()
    fc.catalog += [raw(600, "Game Boy Color", 28), raw(601, "Game Boy Color", 41)]
    e.poll(cfg["niches"][0])
    sent.clear()
    e._daily_summary(force=True)
    mails = [m for m in sent if m.get("email")]
    assert len(mails) == 1 and "x@proton.me" == mails[0]["email"]
    assert "PEPITAS ENVIADAS" in mails[0]["message"] and "/items/600" in mails[0]["message"]
    assert "CASI PEPITAS" in mails[0]["message"] and "/items/601" in mails[0]["message"]
    assert any(not m.get("email") for m in sent)          # aviso push corto
    for k in ("NTFY_TOPIC", "NOTIFY_EMAIL", "EMAIL_MODE"): os.environ.pop(k)


if __name__ == "__main__":
    import logging; logging.disable(logging.CRITICAL)
    for f in [test_parse_and_match, test_full_flow, test_gone_detection, test_llm_blocks_fake,
              test_run_once_persists, test_notifier_channels, test_email_and_digest]:
        f(); print("OK", f.__name__)
