"""CLI: python -m app [run|once|crawl|stats|unmatched|test-alert|test-email|digest|test-ia|test-vinted]"""
import argparse
import logging
import os
import sys
import time

from .config import load_config
from .db import DB
from .normalize import Matcher
from .pricing import reference


def main():
    ap = argparse.ArgumentParser(prog="python -m app")
    ap.add_argument("cmd", choices=["run", "once", "crawl", "stats", "unmatched",
                                    "test-alert", "test-email", "digest", "test-telegram", "test-ia", "test-vinted"])
    ap.add_argument("--niche", help="limitar a un nicho")
    ap.add_argument("--minutes", type=float, default=0, help="modo once: minutos de sondeo en bucle (0 = una pasada)")
    a = ap.parse_args()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    niches = [n for n in cfg["niches"] if not a.niche or n["name"] == a.niche]

    if a.cmd == "run":
        from .runner import Engine
        Engine(cfg).run_forever()

    elif a.cmd == "once":
        from .runner import Engine
        Engine(cfg).run_once(a.minutes)

    elif a.cmd == "crawl":
        from .runner import Engine
        e = Engine(cfg)
        for n in niches:
            print(n["name"], e.ref_crawl(n))
        e.db.close()

    elif a.cmd == "stats":
        db = DB(cfg["env"]["db_path"])
        for n in niches:
            tot = db.c.execute("SELECT COUNT(*) c, SUM(gone_at IS NOT NULL) g, SUM(model IS NULL) u, SUM(excluded) x "
                               "FROM listings WHERE niche=?", (n["name"],)).fetchone()
            print(f"\n== {n['name']}: {tot['c']} anuncios | {tot['g'] or 0} desaparecidos | "
                  f"{tot['u'] or 0} sin modelo | {tot['x'] or 0} excluidos")
            print(f"{'modelo':<14}{'estado':<8}{'n':>5}{'vend.':>7}{'P25':>9}{'P50':>9}  fuente")
            for m in n["models"]:
                for cond in ("new", "used", "fair"):
                    r = reference(db, n["name"], m["key"], cond, {**n["rules"], "min_comparables": 1})
                    if r:
                        print(f"{m['key']:<14}{cond:<8}{r['n']:>5}{r['n_sold']:>7}{r['p25']:>9.2f}{r['p50']:>9.2f}  {r['source']}")
            last = db.get_meta(f"ref_crawl:{n['name']}")
            if last:
                print(f"último rastreo: hace {(time.time() - float(last)) / 3600:.1f} h")

    elif a.cmd == "unmatched":
        db = DB(cfg["env"]["db_path"])
        for n in niches:
            print(f"\n== {n['name']}: títulos SIN modelo (añade aliases o exclude_words)")
            for r in db.c.execute("SELECT title, price FROM listings WHERE niche=? AND model IS NULL AND excluded=0 "
                                  "ORDER BY first_seen DESC LIMIT 40", (n["name"],)):
                print(f"  {r['price']:>7} | {r['title']}")

    elif a.cmd in ("test-alert", "test-telegram"):
        from .notifier import Notifier
        nt = Notifier(cfg)
        nt.text("🧪 Prueba de Vinted Pepitas: si lees esto, las alertas funcionan.")
        print("Canales configurados:", nt.channels or "ninguno (solo logs)")

    elif a.cmd == "test-email":
        from .notifier import Notifier
        nt = Notifier(cfg)
        ok = nt.email("Vinted Pepitas · prueba", "Si lees esto, el email funciona. 👍")
        print("Email enviado a", nt.email_to if ok else "NADA: revisa NOTIFY_EMAIL / NTFY_TOPIC (o límite diario)")

    elif a.cmd == "digest":
        from .runner import Engine
        e = Engine(cfg)
        e._daily_summary(force=True)
        e.db.close()

    elif a.cmd == "test-ia":
        from .llm import LLM
        llm = LLM(cfg, DB(cfg["env"]["db_path"]))
        print(llm.ask([{"role": "user", "content": 'Responde solo este JSON: {"ok": true}'}]) or "SIN RESPUESTA: revisa claves")

    elif a.cmd == "test-vinted":
        from .fetcher import VintedClient
        from .parse import parse_item
        c = VintedClient(cfg)
        n = niches[0]
        items = c.search(n)
        m = Matcher(n)
        print(f"{len(items)} anuncios recibidos para '{n['search_text']}'")
        for raw in items[:10]:
            it = parse_item(raw, cfg["vinted"]["domain"])
            print(f"  {it['price']:>7} | total {it['total_price']} | {it['cond']:<5} | modelo={m.match(it['title'])} | {it['title'][:60]}")
        if not items:
            sys.exit(1)


if __name__ == "__main__":
    main()
