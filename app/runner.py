"""Orquestación: sondeo de novedades, rastreo de referencia, evaluación y alertas."""
import json
import logging
import time

from .db import DB
from .fetcher import VintedClient, VintedBlocked
from .llm import LLM
from .normalize import Matcher
from .notifier import Notifier
from .parse import parse_item
from .pricing import reference
from .scorer import evaluate, prefilter_price

log = logging.getLogger(__name__)


class Engine:
    def __init__(self, cfg, client=None, db=None, llm=None, notifier=None):
        self.cfg = cfg
        self.db = db or DB(cfg["env"]["db_path"])
        self.client = client or VintedClient(cfg)
        self.llm = llm or LLM(cfg, self.db)
        self.notify = notifier or Notifier(cfg)
        self.matchers = {n["name"]: Matcher(n) for n in cfg["niches"]}
        self.failures = 0
        self.stats = {"new": 0, "alerts": 0, "llm": 0}

    # ------------------------------------------------------------ ingest
    def _ingest(self, niche, raw, now=None):
        item = parse_item(raw, self.cfg["vinted"]["domain"])
        m = self.matchers[niche["name"]]
        item["excluded"] = 1 if m.is_excluded(item["title"]) else 0
        key = m.match(item["title"])
        item["model"], item["model_src"] = key, ("rules" if key else None)
        status, prev = self.db.upsert(niche["name"], item, now=now)
        if prev is not None:
            if prev["model"]:
                item["model"], item["model_src"] = prev["model"], prev["model_src"]
            elif key:  # nuevos aliases añadidos en config
                self.db.set_fields(niche["name"], item["id"], model=key, model_src="rules")
            if item["excluded"] != prev["excluded"]:
                self.db.set_fields(niche["name"], item["id"], excluded=item["excluded"])
        return item, status, prev

    # ------------------------------------------------------------ rastreo de referencia
    def ref_crawl(self, niche):
        name = niche["name"]
        v = self.cfg["vinted"]
        seen, complete, total = set(), False, 0
        for page in range(1, int(v["ref_max_pages"]) + 1):
            items = self.client.search(niche, page=page, use_price_filter=False)
            for raw in items:
                it, _, _ = self._ingest(niche, raw)
                seen.add(it["id"])
            total += len(items)
            if len(items) < int(v["per_page"]) * 0.5:
                complete = True
                break
        gone = 0
        if complete:
            gone = self.db.mark_missing(name, seen, int(v["gone_after_missed_crawls"]))
        else:
            log.warning("[%s] rastreo incompleto (límite de %s páginas): no se marcan vendidos. "
                        "Afina search_text/catalog_ids o sube ref_max_pages.", name, v["ref_max_pages"])
        self.db.set_meta(f"ref_crawl:{name}", time.time())
        log.info("[%s] rastreo referencia: %s anuncios, completo=%s, nuevos 'vendidos'=%s", name, total, complete, gone)
        return {"total": total, "complete": complete, "gone": gone}

    # ------------------------------------------------------------ evaluación
    def _size_key(self, niche, item):
        return item["size"] if niche.get("key_by_size") and item["size"] else None

    def evaluate_item(self, niche, item):
        rules, costs = niche["rules"], self.cfg["costs"]
        name = niche["name"]
        if item["excluded"] or not item.get("price"):
            return None
        model = item["model"]

        # Sin modelo por reglas: solo gastamos IA si el precio es bajo frente a los P50 del nicho
        if not model:
            refs = [reference(self.db, name, m["key"], item["cond"], rules, exclude_id=item["id"])
                    for m in niche["models"]]
            refs = [r for r in refs if r]
            if not refs or item["price"] > max(prefilter_price(r["p50"], rules, costs) for r in refs):
                return None
            verdict = self.llm.check_item(niche, item, None)
            self.stats["llm"] += 1
            keys = [m["key"] for m in niche["models"]]
            if not verdict or verdict.get("model") not in keys:
                return None
            model = verdict["model"]
            self.db.set_fields(name, item["id"], model=model, model_src="llm")

        ref = reference(self.db, name, model, item["cond"], rules, exclude_id=item["id"],
                        size=self._size_key(niche, item))
        ev = evaluate(item, ref, rules, costs)
        if not ev:
            return None
        self.db.set_fields(name, item["id"], last_margin=ev["margin"])
        if not ev["ok"]:
            return None

        verdict = None
        if self.llm.available:
            cached = self.db.llm_cache_get(name, item["id"])
            if cached:
                verdict = json.loads(cached)
            else:
                desc = self.client.description(item["id"]) if self.cfg["llm"]["fetch_description"] else ""
                verdict = self.llm.check_item(niche, item, model, desc)
                self.stats["llm"] += 1
            if verdict:
                blocked = [k for k in self.cfg["llm"]["block_on"] if verdict.get(k)]
                if blocked:
                    self.db.set_fields(name, item["id"], flagged=",".join(blocked))
                    log.info("[%s] %s descartado por IA: %s", name, item["id"], blocked)
                    return None
        return {"model": model, "ref": ref, "ev": ev, "verdict": verdict}

    def _maybe_alert(self, niche, item, status, prev):
        if prev is not None and prev["alerted"] and status != "price_drop":
            return
        res = self.evaluate_item(niche, item)
        if not res:
            return
        self.notify.deal(niche["name"], item, res["model"], res["ref"], res["ev"], res["verdict"])
        self.db.set_fields(niche["name"], item["id"], alerted=1, alerted_at=time.time())
        self.stats["alerts"] += 1
        log.info("[%s] ALERTA %s +%.0f%% %s", niche["name"], item["id"], res["ev"]["margin"] * 100, item["url"])

    # ------------------------------------------------------------ sondeo de novedades
    def poll(self, niche):
        items = self.client.search(niche, page=1, use_price_filter=True)
        for raw in items:
            item, status, prev = self._ingest(niche, raw)
            if status == "new":
                self.stats["new"] += 1
            if status in ("new", "price_drop"):
                row = self.db.get(niche["name"], item["id"])
                item["model"], item["excluded"] = row["model"], row["excluded"]
                if row["flagged"]:
                    continue
                self._maybe_alert(niche, item, status, prev)

    # ------------------------------------------------------------ comunes
    def warmup(self):
        for n in self.cfg["niches"]:
            if not self.db.get_meta(f"ref_crawl:{n['name']}"):
                log.warning("[%s] primer arranque: construyendo base de precios (sin alertas)...", n["name"])
                self.ref_crawl(n)

    def _due_ref(self, niche):
        last = float(self.db.get_meta(f"ref_crawl:{niche['name']}", 0) or 0)
        return time.time() - last > self.cfg["vinted"]["ref_crawl_every_hours"] * 3600

    def _daily_summary(self, force=False):
        """Resumen diario a partir de DIGEST_HOUR (hora local, TZ_NAME)."""
        import datetime as dt
        import os
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(os.getenv("TZ_NAME", "Europe/Paris"))
        now_l = dt.datetime.now(tz)
        today = now_l.date().isoformat()
        hour = int(os.getenv("DIGEST_HOUR", "20") or 20)
        if not force and (now_l.hour < hour or self.db.get_meta("last_digest") == today):
            return
        since = time.time() - 86400
        q = self.db.c.execute
        new = q("SELECT COUNT(*) FROM listings WHERE first_seen>?", (since,)).fetchone()[0]
        gone = q("SELECT COUNT(*) FROM listings WHERE gone_at>?", (since,)).fetchone()[0]
        alerts = q("SELECT niche, model, title, price, last_margin, url FROM listings WHERE alerted_at>? "
                   "ORDER BY last_margin DESC", (since,)).fetchall()
        min_m = min(n["rules"]["min_margin"] for n in self.cfg["niches"])
        near = q("SELECT niche, model, title, price, last_margin, url FROM listings WHERE first_seen>? "
                 "AND alerted=0 AND flagged IS NULL AND last_margin>=? AND last_margin<? "
                 "ORDER BY last_margin DESC LIMIT 5", (since, min_m - 0.15, min_m)).fetchall()
        fl = q("SELECT COUNT(*) FROM listings WHERE first_seen>? AND flagged IS NOT NULL", (since,)).fetchone()[0]

        def fmt(r):
            return f"• +{(r['last_margin'] or 0)*100:.0f}% · {r['price']:.2f}€ · {r['niche']}/{r['model']} · {r['title'][:60]}\n  {r['url']}"

        lines = [f"📋 Últimas 24 h: {len(alerts)} pepitas · {new} anuncios nuevos · {gone} desaparecidos (≈vendidos) · "
                 f"{fl} descartados por IA · {self.db.llm_used_today()} llamadas IA", ""]
        lines.append("🔥 PEPITAS ENVIADAS" if alerts else "🔥 Sin pepitas hoy.")
        lines += [fmt(r) for r in alerts[:15]]
        if near:
            lines += ["", f"👀 CASI PEPITAS (margen entre {max(0,(min_m-0.15))*100:.0f} % y {min_m*100:.0f} %, por si negocias)"]
            lines += [fmt(r) for r in near]
        self.notify.digest(f"Vinted Pepitas · resumen {today}", "\n".join(lines))
        self.db.set_meta("last_digest", today)

    # ------------------------------------------------------------ modo servidor (bucle infinito)
    def run_forever(self):
        self.notify.text("✅ Vinted Pepitas arrancado: " + ", ".join(n["name"] for n in self.cfg["niches"]))
        while True:
            try:
                self.warmup()
                for n in self.cfg["niches"]:
                    self.poll(n)
                    if self._due_ref(n):
                        self.ref_crawl(n)
                self.failures = 0
                self._daily_summary()
            except VintedBlocked as e:
                self.failures += 1
                wait = min(60 * 2 ** (self.failures - 1), 1800)
                log.warning("Vinted rechazó la petición (%s). Reintento en %ss. Detalle: %s", self.failures, wait, e)
                if self.failures == 3:
                    self.notify.text(f"⚠️ Vinted bloquea las peticiones (3 fallos seguidos). Sigo reintentando cada {wait // 60} min.")
                time.sleep(wait)
                continue
            except Exception:  # noqa: BLE001
                log.exception("Error inesperado")
                time.sleep(60)
                continue
            time.sleep(self.cfg["vinted"]["poll_interval_sec"])

    # ------------------------------------------------------------ modo "una pasada" (GitHub Actions)
    def run_once(self, minutes=0.0):
        start = time.time()
        interval = self.cfg["vinted"]["poll_interval_sec"]
        try:
            self.warmup()
            while True:
                for n in self.cfg["niches"]:
                    self.poll(n)
                    if self._due_ref(n):
                        self.ref_crawl(n)
                if time.time() - start + interval > minutes * 60:
                    break
                time.sleep(interval)
            self.db.set_meta("failures", 0)
        except VintedBlocked as e:
            f = int(self.db.get_meta("failures", 0) or 0) + 1
            self.db.set_meta("failures", f)
            log.warning("Vinted rechazó la petición (%s ejecuciones seguidas): %s", f, e)
            if f == 3:
                self.notify.text("⚠️ Vinted bloquea las peticiones desde GitHub (3 ejecuciones seguidas). "
                                 "Si sigue así, la IP de GitHub está bloqueada: pasa al modo servidor.")
        finally:
            self._daily_summary()
            self.db.close()
        log.warning("Pasada terminada en %.0fs: %s nuevos, %s alertas", time.time() - start,
                    self.stats["new"], self.stats["alerts"])
